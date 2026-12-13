// huji-bus app: UI, the 2D laser scene (PixiJS) and the flow of one search.
import { loadSorter, planQuickSort, measureQuickSort, expectedComparisons, SortType } from './engine.js';
import { routeOptions } from './schedule.js';
import { RouteSearch, sameRoutes } from './routes.js';

const CAMPUS = { givat: 'גבעת רם', scopus: 'הר הצופים', ein: 'עין כרם' };
const KEYS = Object.keys(CAMPUS);
const CODE = [
  'void bus_quick_sort(BusLine *start, BusLine *end, SortType t) {',
  '  if (start >= end) return;',
  '  BusLine *pivot = partition(start, end, t);',
  '  if (pivot > start) bus_quick_sort(start, pivot - 1, t);',
  '  bus_quick_sort(pivot + 1, end, t);',
  '}',
  '',
  'BusLine *partition(BusLine *start, BusLine *end, SortType t) {',
  '  BusLine *pivot = end;',
  '  int pivot_key = get_key(pivot, t);   /* duration */',
  '  BusLine *low = start;',
  '  for (BusLine *curr = start; curr < end; curr++) {',
  '    if (get_key(curr, t) < pivot_key) {',
  '      swap_lines(low, curr);',
  '      low++;',
  '    }',
  '  }',
  '  swap_lines(low, pivot);',
  '  return low;',
  '}'
];
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const pad = (x) => String(x).padStart(2, '0');
const hhmm = (m) => pad(Math.floor(m / 60) % 24) + ':' + pad(m % 60);
const stopName = (s) => s.replace(/''/g, '"');
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
// Phones and tablets: fewer routes on screen and lighter graphics, so it stays readable and smooth.
const narrow = () => matchMedia('(max-width: 700px)').matches;
const LITE = matchMedia('(max-width: 900px), (pointer: coarse)').matches;
let DATA = null, SORTER = null, SEARCH = null;
const addr = (i) => '0x' + (SORTER ? SORTER.address(i) : 0x1000 + i * 36).toString(16).toUpperCase();

const st = { from: 'givat', to: 'scopus', day: null, custom: null, running: false, skip: false, speed: 3, items: [], cmp: 0, swp: 0, verified: null, searchOk: null, work: null };

/* ---------- laser sounds, synthesized with Web Audio ---------- */
/* ---------- laser sounds, synthesized with Web Audio ---------- */
const sfx = {
  ctx: null, out: null, on: true,
  init() {
    try {
      if (!this.ctx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return;
        this.ctx = new AC();
        this.out = this.ctx.createGain(); this.out.gain.value = 0.4;
        const comp = this.ctx.createDynamicsCompressor();
        this.out.connect(comp); comp.connect(this.ctx.destination);
      }
      if (this.ctx.state === 'suspended') this.ctx.resume();
    } catch (e) { /* no audio */ }
  },
  ok() { return this.on && !st.skip && this.ctx && this.ctx.state === 'running'; },
  tone(type, f0, f1, dur, vol, delay = 0) {
    const c = this.ctx, t = c.currentTime + delay, o = c.createOscillator(), g = c.createGain();
    o.type = type; o.frequency.setValueAtTime(f0, t); o.frequency.exponentialRampToValueAtTime(f1, t + dur);
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(vol, t + 0.008); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    o.connect(g); g.connect(this.out); o.start(t); o.stop(t + dur + 0.03);
  },
  noise(dur, f0, f1, vol, delay = 0) {
    const c = this.ctx, t = c.currentTime + delay, len = Math.floor(c.sampleRate * dur), buf = c.createBuffer(1, len, c.sampleRate), d = buf.getChannelData(0);
    for (let i = 0; i < len; i++) d[i] = Math.random() * 2 - 1;
    const s = c.createBufferSource(), bp = c.createBiquadFilter(), g = c.createGain();
    s.buffer = buf; bp.type = 'bandpass'; bp.Q.value = 3;
    bp.frequency.setValueAtTime(f0, t); bp.frequency.exponentialRampToValueAtTime(f1, t + dur);
    g.gain.setValueAtTime(vol, t); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    s.connect(bp); bp.connect(g); g.connect(this.out); s.start(t);
  },
  laser(hit) { if (!this.ok()) return; const p = hit ? 1 : 0.62; this.tone('sawtooth', 2400 * p, 160 * p, 0.2, 0.2); this.tone('square', 1200 * p, 80 * p, 0.17, 0.07); },
  swap() { if (!this.ok()) return; this.noise(0.3, 280, 3200, 0.3); this.tone('triangle', 260, 880, 0.22, 0.12); },
  thud() { if (!this.ok()) return; this.tone('sine', 150, 36, 0.38, 0.55); this.noise(0.16, 900, 180, 0.18); },
  fix() { if (!this.ok()) return; this.tone('square', 1320, 1320, 0.06, 0.05); this.tone('square', 1760, 1760, 0.08, 0.045, 0.055); },
  live() { return this.on && this.ctx && this.ctx.state === 'running'; },
  win(delay = 0) { if (!this.live()) return; [523, 659, 784, 1047].forEach((f, i) => this.tone('square', f, f, 0.14, 0.09, delay + i * 0.09)); this.tone('sawtooth', 260, 2600, 0.6, 0.12, delay + 0.36); },
  // the winner celebration: a rising charge, a big boom, then firework crackles
  charge(dur) { if (!this.live()) return; this.tone('sawtooth', 90, 1400, dur, 0.12); this.tone('square', 45, 700, dur, 0.05); this.noise(dur, 200, 5000, 0.14); },
  boom() {
    if (!this.live()) return;
    this.tone('sine', 150, 26, 1.3, 0.95); this.tone('triangle', 95, 30, 0.9, 0.45);
    this.noise(1.1, 2600, 80, 0.85); this.noise(0.25, 6000, 1500, 0.4);
    this.win(0.3);
  },
  pop(delay = 0) { if (!this.live()) return; this.noise(0.35, 3200, 500, 0.32, delay); this.tone('square', 1500 + Math.random() * 900, 220, 0.14, 0.05, delay); }
};


/* ---------- time ---------- */
function today() { const d = new Date(); d.setHours(0, 0, 0, 0); return d; }
function nowMin() { const d = new Date(); return d.getHours() * 60 + d.getMinutes(); }
function depMin() { return st.custom ?? nowMin(); }
const isoDay = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const fmtYmd = (s) => `${s.slice(6, 8)}.${s.slice(4, 6)}.${s.slice(0, 4)}`;

// The routes come from the search in C (c/routes.c). The same search in JavaScript
// (js/schedule.js) runs next to it, and the (i) panel says whether they agree.
function search() {
  const limit = narrow() ? 10 : 16, now = depMin();
  const js = routeOptions(DATA, st.from, st.to, st.day, now, limit);
  if (!SEARCH) { st.searchOk = null; return js; }
  const c = SEARCH.options(st.from, st.to, st.day, now, limit);
  st.searchOk = sameRoutes(c, js);
  return c;
}

function candidates() {
  if (!DATA) return [];
  return search().map((r, i) => ({
    // BusLine fields: name (the route plus its cell number, so every cell is unique),
    // distance (km), duration (minutes from now until you arrive, the sort key),
    // frequency (minutes until the next bus of the same route).
    name: `${r.label}#${i}`, distance: Math.round(r.km), duration: r.total, frequency: r.every,
    ...r
  }));
}
const routeName = (it) => (it.lines.length > 1 ? `${it.lines[0]} ואז ${it.lines[1]}` : 'קו ' + it.lines[0]);
const shortName = (it) => it.lines.join('→');
const badges = (it, cls = 'badge') => it.lines.map((l) => `<span class="${cls}">${esc(l)}</span>`).join('<span class="then">ואז</span>');

/* ---------- panel ---------- */
function chips(el, key) {
  el.innerHTML = KEYS.map((k) => `<button type="button" class="chip" data-k="${k}" aria-pressed="${st[key] === k}" ${key === 'to' && st.from === k ? 'disabled' : ''}>${esc(CAMPUS[k])}</button>`).join('');
}
function renderChips() {
  if (st.from === st.to) st.to = KEYS.find((k) => k !== st.from);
  chips($('from'), 'from');
  chips($('to'), 'to');
}
function renderBoard(done) {
  $('board').innerHTML = st.items.map((it, i) => `
    <div class="row ${done && i === 0 ? 'win' : ''} ${it.hot ? 'hot' : ''}">
      <div class="badges">${badges(it)}</div>
      <div class="t">יוצא <b>${hhmm(it.dep)}</b> (בעוד ${it.wait}′) · מגיע <b>${hhmm(it.arr)}</b><span class="stop">${it.kind === 'transfer' ? 'החלפה ב' + esc(stopName(it.via)) : 'מ' + esc(stopName(it.stop))}${it.next !== null ? ' · הבא ' + hhmm(it.next) : ''}</span></div>
      <div class="tot">${it.total}′<small>${done ? (i === 0 ? 'הכי מהיר' : '#' + (i + 1)) : 'סה״כ'}</small></div>
    </div>`).join('') || `<p class="empty">${esc(emptyText())}</p>`;
}
function emptyText() {
  if (!DATA) return 'טוען את לוחות הזמנים...';
  return `אין אוטובוסים מ${CAMPUS[st.from]} ל${CAMPUS[st.to]} בשעה וחצי הקרובה. בשבת ובלילה אין תחבורה ציבורית. נסו שעה או יום אחרים.`;
}
function renderAnswer(show) {
  const a = $('answer');
  a.classList.toggle('on', show && st.items.length > 0);
  if (!show || !st.items.length) return;
  const w = st.items[0];
  $('ansLine').textContent = routeName(w);
  $('ansSub').textContent = w.kind === 'transfer'
    ? `יוצא ב-${hhmm(w.dep)} (${w.wait ? `בעוד ${w.wait} דק׳` : 'עכשיו'}) מהתחנה ${stopName(w.stop)}. מחליפים ב${stopName(w.via)} ומגיעים ל${CAMPUS[st.to]} ב-${hhmm(w.arr)}. ${w.total} דקות בסך הכול.`
    : `יוצא ב-${hhmm(w.dep)} (${w.wait ? `בעוד ${w.wait} דק׳` : 'עכשיו'}) מהתחנה ${stopName(w.stop)}, ומגיע ל${CAMPUS[st.to]} ב-${hhmm(w.arr)}. ${w.total} דקות בסך הכול.`;
}
// The big card on the stage with the winning route, step by step.
function renderWinCard(show) {
  const card = $('winCard');
  card.hidden = !(show && st.items.length);
  card.classList.remove('pop');
  if (card.hidden) return;
  const w = st.items[0], step = (t, text) => `<li><time>${hhmm(t)}</time><span>${text}</span></li>`;
  $('wcLines').innerHTML = badges(w, 'bb');
  $('wcTotal').textContent = w.total;
  const steps = [step(w.dep, `עולים על קו ${esc(w.lines[0])} ב${esc(stopName(w.stop))} (${w.wait ? `בעוד ${w.wait} דק׳` : 'עכשיו'})`)];
  if (w.kind === 'transfer') {
    const off = w.dep + w.ride1;
    steps.push(step(off, `יורדים ב${esc(stopName(w.off))}` + (w.walk ? ` והולכים ${w.walk} דק׳ ל${esc(stopName(w.via))}` : '')));
    steps.push(step(w.dep2, `עולים על קו ${esc(w.lines[1])}`));
  }
  steps.push(step(w.arr, `מגיעים ל${CAMPUS[st.to]}`));
  $('wcSteps').innerHTML = steps.join('') + (w.next !== null ? `<li class="nx"><time>${hhmm(w.next)}</time><span>פספסתם? הבא יוצא בשעה הזאת</span></li>` : '');
  void card.offsetWidth; card.classList.add('pop');
}
function tick() {
  const d = new Date();
  $('clock').textContent = st.custom === null ? pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds()) : hhmm(st.custom);
  $('clockNote').textContent = st.custom === null && isoDay(st.day) === isoDay(today()) ? 'עכשיו' : 'זמן שבחרתם';
}

/* ---------- info drawer ---------- */
const view = { s: 0, e: 0, low: null, curr: null, pivot: null, line: -1, fixed: new Set() };
function renderDrawer() {
  $('code').innerHTML = CODE.map((c, i) => `<span class="${i === view.line ? 'on' : ''}">${esc(c) || ' '}</span>`).join('');
  $('mem').innerHTML = st.items.map((it, i) => {
    const tags = ['low', 'curr', 'pivot'].filter((p) => view[p] === i).join(' ');
    const cls = view.fixed.has(i) ? 'fx' : (i >= view.s && i <= view.e ? 'seg' : '');
    return `<div class="cell ${cls}">${addr(i)}<b>${esc(shortName(it))}</b>${it.total}′<span class="tg">${tags}</span></div>`;
  }).join('');
  const rows = [['start', view.s], ['end', view.e], ['low', view.low], ['curr', view.curr], ['pivot', view.pivot]];
  $('ptab').innerHTML = rows.map(([k, v]) => `<b>${k}</b><span>${v === null ? '—' : addr(v)}</span><span>${v === null ? '' : 'start + ' + v + (st.items[v] ? '  (' + esc(shortName(st.items[v])) + ')' : '')}</span>`).join('');
  const found = st.searchOk === null ? '' : st.searchOk ? 'חיפוש המסלולים ב-C תאם לגרסת ה-JavaScript. ' : 'נמצא הבדל בין החיפוש ב-C לגרסת ה-JavaScript! ';
  $('verify').textContent = found + (st.verified === null ? 'עוד לא רץ מיון.' : st.verified ? 'כל partition וכל המיון הסופי תואמים בדיוק לקוד ה-C.' : 'נמצא הבדל בין האנימציה לקוד ה-C!');
  $('verify').className = 'vf ' + (st.verified === false || st.searchOk === false ? 'bad' : '');
  renderWork();
}
function renderWork() {
  const w = st.work;
  if (!w) { $('work').innerHTML = '<p>יופיע אחרי שתלחצו על המיון.</p>'; return; }
  const n = w.ours.n, worst = { comparisons: n * (n - 1) / 2, depth: Math.max(0, n - 1) };
  const rows = [
    ['הסדר שעל הלוח (לפי קו)', w.ours, 'var(--mint)'],
    ['לפי שעת יציאה', w.byDep, 'var(--cyan)'],
    ['מערך שכבר ממוין', w.sorted, 'var(--blue)'],
    ['המקרה הגרוע, <bdi dir="ltr">n(n−1)/2</bdi>', worst, 'var(--mag)']
  ];
  const max = Math.max(1, worst.comparisons);
  $('work').innerHTML = rows.map(([label, m, color]) => `<div class="wk"><span>${label}</span>` +
    `<b>${m.comparisons} השוואות · עומק ${m.depth}</b><i style="width:${(100 * m.comparisons / max).toFixed(1)}%;background:${color}"></i></div>`).join('') +
    `<p class="wn"><bdi dir="ltr">n = ${n}</bdi>. בסדר אקראי יוצאות בממוצע ${expectedComparisons(n).toFixed(0)} השוואות. כשיש זמנים שווים, גם מערך ממוין מתפצל קצת, ולכן הוא לא תמיד מגיע למקרה הגרוע.</p>`;
}
function setDrawer(open) {
  $('drawer').classList.toggle('open', open);
  $('drawer').setAttribute('aria-hidden', String(!open));
  $('infoBtn').setAttribute('aria-expanded', String(open));
  if (open) $('closeBtn').focus();
}

function message(ev) {
  const it = st.items, nm = (i) => routeName(it[i]), tm = (i) => it[i].total + '′';
  switch (ev.t) {
    case 'call': return `ממיינים את התאים ${ev.s} עד ${ev.e}`;
    case 'part': return `ה-pivot הוא ${nm(ev.e)} (${tm(ev.e)}). כל מסלול שמגיע לפניו יעבור לפניו.`;
    case 'cmp': return `${nm(ev.curr)} (${tm(ev.curr)}) מול ה-pivot (${tm(ev.pivot)}): ${ev.less ? 'מגיע קודם, עובר קדימה' : 'לא מגיע קודם, נשאר'}`;
    case 'swap': return ev.a === ev.b ? 'low ו-curr מצביעים על אותו תא, ההחלפה לא מזיזה כלום' : `מחליפים בזיכרון את ${nm(ev.a)} ואת ${nm(ev.b)}`;
    case 'pswap': return `ה-pivot ${nm(ev.b)} נכנס למקום הקבוע שלו, תא ${ev.a}`;
    case 'fix': return `${nm(ev.i)} במקום הסופי שלו`;
    case 'done': return `סיימנו: ${st.cmp} השוואות ו-${st.swp} החלפות. ${nm(0)} יביא אותך הכי מהר.`;
  }
  return '';
}

/* ---------- 2D scene: PixiJS + glow and shockwave filters ---------- */
let S = null;
async function initScene() {
  const PIXI = await import('pixi.js');
  const F = await import('pixi-filters');
  const host = $('scene');
  const app = new PIXI.Application();
  await app.init({ resizeTo: host, background: '#1C091B', antialias: !LITE, resolution: Math.min(devicePixelRatio, LITE ? 1.5 : 2), autoDensity: true });
  host.appendChild(app.canvas);
  const C = { cyan: 0x28dad7, mint: 0x60f8cd, blue: 0x2a1dfb, mag: 0xc100c4, line: 0x45224a, muted: 0xc2aec6, white: 0xffffff };

  const bgLayer = new PIXI.Container(), world = new PIXI.Container();
  app.stage.addChild(bgLayer, world);
  const floorLayer = new PIXI.Container(), barLayer = new PIXI.Container(), fxLayer = new PIXI.Container(), ptrLayer = new PIXI.Container();
  world.addChild(floorLayer, barLayer, fxLayer, ptrLayer);
  const grid = new PIXI.Graphics(); bgLayer.addChild(grid);
  const dust = [];
  for (let i = 0; i < 70; i++) {
    const g = new PIXI.Graphics().circle(0, 0, Math.random() * 1.5 + 0.4).fill({ color: i % 3 ? C.mint : C.cyan, alpha: 0.5 });
    g.x = Math.random() * 2000; g.y = Math.random() * 1200;
    dust.push({ g, vx: (Math.random() - 0.5) * 0.15, vy: -Math.random() * 0.25 - 0.05 });
    bgLayer.addChild(g);
  }
  const floor = new PIXI.Graphics(), seg = new PIXI.Graphics(), pivotGlow = new PIXI.Graphics();
  floorLayer.addChild(seg, floor, pivotGlow);
  const addrs = [];

  const bloom = new F.AdvancedBloomFilter({ threshold: 0.32, bloomScale: 1.15, brightness: 1, blur: LITE ? 5 : 7, quality: LITE ? 3 : 6 });
  const rgb = new F.RGBSplitFilter({ red: { x: 0, y: 0 }, green: { x: 0, y: 0 }, blue: { x: 0, y: 0 } });
  let waves = [];
  // The RGB split only runs while the screen shakes: a full-screen filter costs a lot on phones.
  let rgbOn = false;
  const applyFilters = () => { app.stage.filters = [bloom, ...(rgbOn ? [rgb] : []), ...waves.map((w) => w.f)]; };
  app.stage.filterArea = app.screen;
  applyFilters();

  // particles for the winner explosion: sprites that share two small textures
  const dotTex = app.renderer.generateTexture(new PIXI.Graphics().circle(0, 0, 8).fill({ color: 0xffffff }));
  const shardTex = app.renderer.generateTexture(new PIXI.Graphics().rect(0, 0, 16, 4).fill({ color: 0xffffff }));
  const parts = [];
  function emit(x, y, o) {
    for (let i = 0; i < o.count; i++) {
      const sp = new PIXI.Sprite(o.shard ? shardTex : dotTex);
      sp.anchor.set(0.5); sp.blendMode = 'add'; sp.tint = o.colors[i % o.colors.length];
      const a = (o.dir ?? 0) + (Math.random() - 0.5) * (o.spread ?? Math.PI * 2), v = o.speed * (0.3 + Math.random() * 0.9);
      const sc = (o.size ?? 0.5) * (0.5 + Math.random());
      sp.scale.set(sc); sp.position.set(x, y); sp.rotation = a; fxLayer.addChild(sp);
      parts.push({ sp, vx: Math.cos(a) * v, vy: Math.sin(a) * v, g: o.gravity ?? 600, drag: o.drag ?? 1.6, life: 0, max: (o.life ?? 1.2) * (0.6 + Math.random() * 0.6), sc, spin: o.shard ? (Math.random() - 0.5) * 22 : 0 });
    }
  }
  const flash = new PIXI.Graphics(); flash.alpha = 0; app.stage.addChild(flash);
  const winGlow = new PIXI.Graphics(); floorLayer.addChild(winGlow);
  let champ = null, crown = null, emberT = 0;

  let bars = [], n = 0, L = {}, beam = null, shakeAmt = 0, pivotIdx = null;
  const txt = (s, size, color, family, weight) => { const t = new PIXI.Text({ text: s, style: { fontFamily: family, fontSize: size, fill: color, fontWeight: weight } }); t.anchor.set(0.5); return t; };
  function tagBox(label, bg, fg) {
    const c = new PIXI.Container(), t = txt(label, 12, fg, 'JetBrains Mono, monospace', '700');
    const w = t.width + 16, g = new PIXI.Graphics().roundRect(-w / 2, -11, w, 22, 6).fill({ color: bg });
    c.addChild(g, t); c.visible = false; ptrLayer.addChild(c); return c;
  }
  const tags = { low: tagBox('low', C.blue, C.white), curr: tagBox('curr', C.cyan, 0x1c091b), pivot: tagBox('pivot', C.mag, C.white) };

  function metrics() {
    const W = app.screen.width, H = app.screen.height, floorY = H - (W < 600 ? 220 : 190);
    const sw = Math.min(120, (W - 60) / Math.max(n, 1));
    return { W, H, floorY, sw, bw: Math.max(14, sw * 0.5), maxH: Math.max(90, floorY - (W < 600 ? 175 : 150)) };
  }
  const slotX = (i) => L.W / 2 + (i - (n - 1) / 2) * L.sw;
  function drawBackdrop() {
    grid.clear();
    for (let x = (L.W % 44) / 2; x < L.W; x += 44) grid.moveTo(x, 0).lineTo(x, L.H);
    for (let y = L.floorY % 44; y < L.H; y += 44) grid.moveTo(0, y).lineTo(L.W, y);
    grid.stroke({ width: 1, color: C.line, alpha: 0.35 });
    floor.clear().moveTo(0, L.floorY).lineTo(L.W, L.floorY).stroke({ width: 2, color: C.cyan, alpha: 0.9 });
    addrs.forEach((t) => t.destroy()); addrs.length = 0;
    if (L.sw >= 62) for (let i = 0; i < n; i++) { const t = txt(addr(i), 10, C.muted, 'JetBrains Mono, monospace', '400'); t.position.set(slotX(i), L.floorY + 16); floorLayer.addChild(t); addrs.push(t); }
  }
  // A bar is the route's minutes stacked from the floor up, in the order they happen:
  // wait (blue), ride (cyan), and for a transfer: wait at the transfer stop (blue), ride again.
  function drawBar(b) {
    const it = b.item, k = L.maxH / Math.max(1, ...bars.map((x) => x.item.total)), w = L.bw, fixed = b.fixed;
    const rc = fixed ? C.mint : C.cyan, two = it.kind === 'transfer';
    const parts = two ? [['w', it.wait], ['r', it.ride1, 0], ['w', it.xfer], ['r', it.ride2, 1]] : [['w', it.wait], ['r', it.ride1]];
    b.g.clear(); let y = 0;
    for (const [kind, mins, li] of parts) {
      const h = mins * k;
      if (h <= 0) continue;
      if (kind === 'w') b.g.rect(-w / 2, -y - h, w, h).fill({ color: C.blue, alpha: 0.35 }).stroke({ width: 1.5, color: C.blue });
      else b.g.rect(-w / 2, -y - h, w, h).fill({ color: rc, alpha: fixed ? 0.3 : 0.16 }).stroke({ width: 2, color: rc });
      if (two && kind === 'r') { const t = b.inner[li]; t.position.set(0, -y - h / 2); t.visible = h >= 16 && w >= 22; t.style.fill = rc; }
      y += h;
    }
    b.cap.clear().rect(-w / 2, -y - 2, w, 3).fill({ color: C.white });
    b.sub.position.set(0, -y - 16); b.sub.text = L.sw >= 92 && !two ? `${it.wait}+${it.ride}=${it.total}′` : `${it.total}′`; b.sub.visible = L.sw >= 34;
    // Line names read top to bottom in the order you ride them; the second one sits right above its segment.
    // Their size follows the slot width, so neighbours never overlap on a narrow screen.
    const fs = Math.round(Math.max(10, Math.min(20, L.sw * 0.4))), base = b.sub.visible ? 26 : 6;
    b.num.style.fontSize = fs; b.num.style.fill = fixed ? C.mint : C.white;
    b.num.position.set(0, -y - base - (two ? fs * 1.5 + 2 : fs / 2));
    if (b.num2) { b.num2.style.fontSize = fs; b.num2.position.set(0, -y - base - fs / 2); b.num2.style.fill = fixed ? C.mint : C.cyan; }
    b.top = y; b.label = base + (two ? fs * 2 + 2 : fs);
  }
  function layout() {
    L = metrics(); drawBackdrop();
    bars.forEach((b, i) => { b.c.position.set(slotX(i), L.floorY); drawBar(b); });
    if (beam) drawBeam(1);
    placeCrown();
  }
  function build(items) {
    bars.forEach((b) => b.c.destroy({ children: true }));
    if (beam) { beam.destroy(); beam = null; }
    champ = null; winGlow.clear(); if (crown) { crown.destroy(); crown = null; }
    seg.clear(); pivotIdx = null; Object.values(tags).forEach((t) => { t.visible = false; });
    n = items.length;
    bars = items.map((it) => {
      const c = new PIXI.Container(), g = new PIXI.Graphics(), cap = new PIXI.Graphics(), size = n > 8 ? 16 : 20;
      // Each line name is its own text, so Hebrew letters in names like 19א never get reordered.
      const num = txt(it.lines[0], size, C.white, 'Rubik, sans-serif', '900');
      const num2 = it.lines[1] ? txt(it.lines[1], size, C.cyan, 'Rubik, sans-serif', '900') : null;
      const inner = it.lines.map((l) => txt(l, 11, C.cyan, 'Rubik, sans-serif', '700'));
      const sub = txt(`${it.total}′`, 11, C.muted, 'JetBrains Mono, monospace', '400');
      c.addChild(g, ...(it.lines[1] ? inner : []), cap, num, sub, ...(num2 ? [num2] : [])); barLayer.addChild(c);
      return { c, g, cap, num, num2, inner, sub, item: it, fixed: false, top: 0, label: 36 };
    });
    layout();
  }
  app.renderer.on('resize', () => { layout(); pointers(lastEv); });

  const D = (s) => (st.skip || reduced ? 0 : s / st.speed);
  const wait = (s) => new Promise((res) => setTimeout(res, D(s) * 1000));
  const to = (obj, vars) => new Promise((res) => {
    if (!window.gsap || D(vars.duration || 0.3) === 0) { for (const key in vars) if (key in obj) obj[key] = vars[key]; if (vars.onUpdate) vars.onUpdate(); return res(); }
    gsap.to(obj, Object.assign({}, vars, { duration: D(vars.duration || 0.3), onComplete: res }));
  });
  const shake = (a) => { if (!reduced && !st.skip) shakeAmt = Math.max(shakeAmt, a); };
  function wave(x, y, amp, color) {
    if (reduced || st.skip) return;
    const f = new F.ShockwaveFilter({ center: { x, y }, amplitude: amp, wavelength: 110, speed: 700, brightness: 1.2, radius: 380, time: 0 });
    waves.push({ f, t: 0 }); applyFilters();
    const ring = new PIXI.Graphics().circle(0, 0, 20).stroke({ width: 3, color });
    ring.position.set(x, y); ring.blendMode = 'add'; fxLayer.addChild(ring);
    to(ring.scale, { x: 5, y: 5, duration: 0.5, ease: 'power2.out' }); to(ring, { alpha: 0, duration: 0.5 }).then(() => ring.destroy());
  }
  function sparks(x, y, color) {
    if (st.skip) return;
    for (let i = 0; i < 12; i++) {
      const p = new PIXI.Graphics().circle(0, 0, 2.2).fill({ color });
      p.position.set(x, y); p.blendMode = 'add'; fxLayer.addChild(p);
      const a = Math.random() * Math.PI * 2, r = 18 + Math.random() * 30;
      to(p, { x: x + Math.cos(a) * r, y: y + Math.sin(a) * r, alpha: 0, duration: 0.45, ease: 'power2.out' }).then(() => p.destroy());
    }
  }
  function laser(a, b, color, life, width = 3) {
    const g = new PIXI.Graphics(); g.blendMode = 'add'; fxLayer.addChild(g);
    const s = { p: 0, a: 1 };
    const draw = () => {
      const x = a.x + (b.x - a.x) * s.p, y = a.y + (b.y - a.y) * s.p;
      g.clear();
      g.moveTo(a.x, a.y).lineTo(x, y).stroke({ width: width * 5, color, alpha: 0.18 * s.a });
      g.moveTo(a.x, a.y).lineTo(x, y).stroke({ width: width * 2, color, alpha: 0.8 * s.a });
      g.moveTo(a.x, a.y).lineTo(x, y).stroke({ width, color: C.white, alpha: s.a });
      g.circle(a.x, a.y, width * 1.8).fill({ color: C.white, alpha: s.a });
    };
    return (async () => {
      await to(s, { p: 1, duration: 0.16, ease: 'power2.out', onUpdate: draw });
      sparks(b.x, b.y, color);
      await wait(life);
      to(s, { a: 0, duration: 0.22, onUpdate: draw }).then(() => g.destroy());
    })();
  }
  const topOf = (i) => ({ x: bars[i].c.x, y: L.floorY - bars[i].top - 3 });
  let lastEv = null;
  function pointers(ev) {
    lastEv = ev;
    if (!ev) return;
    const live = ev.t !== 'done';
    seg.clear();
    if (live) {
      const x0 = slotX(ev.s) - L.sw / 2 + 4, x1 = slotX(ev.e) + L.sw / 2 - 4;
      seg.rect(x0, L.floorY - L.maxH - 60, x1 - x0, L.maxH + 60).fill({ color: C.cyan, alpha: 0.05 });
      seg.rect(x0, L.floorY + 3, x1 - x0, 4).fill({ color: C.cyan, alpha: 0.7 });
    }
    pivotIdx = live ? ev.pivot : null;
    const rowY = L.W < 600 ? { low: 36, curr: 60, pivot: 84 } : { low: 50, curr: 78, pivot: 106 };
    for (const p of ['low', 'curr', 'pivot']) {
      const v = ev[p], t = tags[p], show = live && v !== null && v !== undefined;
      if (!show) { t.visible = false; continue; }
      const x = slotX(v), y = L.floorY + rowY[p];
      if (!t.visible) { t.position.set(x, y); t.visible = true; } else to(t, { x, y, duration: 0.22, ease: 'power2.out' });
    }
  }
  async function swap(i, j, big) {
    if (i === j) { await to(bars[i].c.scale, { x: 1.12, y: 1.04, duration: 0.05 }); await to(bars[i].c.scale, { x: 1, y: 1, duration: 0.07 }); return; }
    const A = bars[i], B = bars[j], xa = slotX(j), xb = slotX(i);
    big ? sfx.thud() : sfx.swap();
    laser(topOf(i), topOf(j), big ? C.mag : C.blue, 0.2, 2);
    await Promise.all([
      to(A.c, { x: xa, duration: 0.55, ease: 'power3.inOut' }),
      to(B.c, { x: xb, duration: 0.55, ease: 'power3.inOut' }),
      (async () => { await to(A.c, { y: L.floorY - 46, duration: 0.27, ease: 'sine.out' }); await to(A.c, { y: L.floorY, duration: 0.28, ease: 'sine.in' }); })()
    ]);
    bars[i] = B; bars[j] = A;
    shake(big ? 9 : 5);
    wave((xa + xb) / 2, L.floorY - 20, big ? 26 : 14, big ? C.mag : C.blue);
  }
  function fix(i) {
    const b = bars[i]; b.fixed = true; drawBar(b); sfx.fix();
    sparks(b.c.x, L.floorY - b.top, C.mint);
  }
  function drawBeam(p) {
    const b = bars[0], x = b.c.x, y0 = L.floorY - b.top - b.label - 6, h = (y0 + 10) * p;
    beam.clear().rect(x - 9, y0 - h, 18, h).fill({ color: C.mint, alpha: 0.18 }).rect(x - 2.5, y0 - h, 5, h).fill({ color: C.white, alpha: 0.95 });
  }
  // real-time tween for the celebration: it does not follow the speed slider
  const rt = (obj, vars) => new Promise((res) => {
    if (!window.gsap) { for (const key in vars) if (key in obj) obj[key] = vars[key]; return res(); }
    gsap.to(obj, Object.assign({}, vars, { onComplete: res }));
  });
  const sleep = (ms) => new Promise((res) => setTimeout(res, ms));
  const PAL = [C.mint, C.cyan, C.mag, C.blue, C.white];
  function placeCrown() {
    if (!crown || !bars[0]) return;
    const half = crown.baseW / 2 + 14;
    crown.position.set(Math.min(Math.max(bars[0].c.x, half), L.W - half), Math.max(42, L.floorY - bars[0].top - bars[0].label - crown.baseH / 2 - 22));
  }
  function ring(x, y, color, to, dur, width = 4) {
    const r = new PIXI.Graphics().circle(0, 0, 20).stroke({ width, color });
    r.position.set(x, y); r.blendMode = 'add'; fxLayer.addChild(r);
    rt(r.scale, { x: to, y: to, duration: dur, ease: 'expo.out' }); rt(r, { alpha: 0, duration: dur, ease: 'power1.in' }).then(() => r.destroy());
  }
  function firework(x, y, delay) {
    setTimeout(() => {
      if (!champ) return;
      sfx.pop();
      const c = PAL[Math.floor(Math.random() * 4)];
      emit(x, y, { count: LITE ? 24 : 46, colors: [c, C.white, c], speed: 430, gravity: 260, drag: 1.4, life: 1.1, size: 0.32 });
      ring(x, y, c, 4, 0.6, 2);
    }, delay);
  }
  async function winner() {
    const b = bars[0];
    if (reduced) {
      beam = new PIXI.Graphics(); beam.blendMode = 'add'; fxLayer.addChild(beam); drawBeam(1); return;
    }
    const others = bars.slice(1), x = b.c.x, top = () => ({ x: b.c.x, y: L.floorY - b.top * b.c.scale.y - 6 });
    // 1. charge: every other bus fires a laser into the winner, which swells up
    sfx.charge(0.55);
    others.forEach((o) => rt(o.c, { alpha: 0.3, duration: 0.35 }));
    rt(b.c.scale, { x: 1.35, y: 1.12, duration: 0.5, ease: 'back.in(2.2)' });
    shake(3);
    others.forEach((o, i) => setTimeout(() => laser(topOf(bars.indexOf(o)), top(), PAL[i % 4], 0.12, 2.5), i * 32));
    const orb = new PIXI.Graphics().circle(0, 0, 18).fill({ color: C.white }); orb.blendMode = 'add'; orb.scale.set(0.1);
    orb.position.set(top().x, top().y); fxLayer.addChild(orb);
    rt(orb.scale, { x: 1.6, y: 1.6, duration: 0.5, ease: 'power2.in' });
    await sleep(520);
    // 2. boom
    const p = top(); orb.destroy();
    champ = b;
    sfx.boom();
    shakeAmt = 30;
    flash.clear().rect(0, 0, L.W, L.H).fill({ color: 0xffffff }); flash.alpha = 0.9;
    rt(flash, { alpha: 0, duration: 0.55, ease: 'power2.out' });
    bloom.bloomScale = 3.2; bloom.brightness = 1.35;
    rt(bloom, { bloomScale: 1.15, brightness: 1, duration: 1.2, ease: 'power2.out' });
    wave(p.x, p.y, 90, C.mint);
    const f2 = new F.ShockwaveFilter({ center: { x: p.x, y: p.y }, amplitude: 60, wavelength: 220, speed: 1100, brightness: 1.4, radius: 1400, time: 0 });
    waves.push({ f: f2, t: -0.12, max: 1.4 }); applyFilters();
    [C.white, C.mint, C.cyan, C.mag, C.blue].forEach((c, i) => setTimeout(() => ring(p.x, p.y, c, 16 + i * 4, 0.9 + i * 0.1, 6 - i), i * 70));
    emit(p.x, p.y, { count: LITE ? 80 : 170, colors: PAL, speed: 1000, gravity: 520, drag: 1.5, life: 1.6, size: 0.55 });
    emit(p.x, p.y, { count: LITE ? 22 : 46, colors: [C.mint, C.cyan, C.white], speed: 1300, gravity: 700, drag: 1.2, life: 1.4, size: 0.9, shard: true });
    emit(p.x, L.floorY, { count: LITE ? 30 : 60, colors: [C.cyan, C.mint], speed: 650, gravity: 900, drag: 1.8, life: 0.9, size: 0.35, dir: -Math.PI / 2, spread: Math.PI * 0.9 });
    rt(b.c.scale, { x: 1, y: 1, duration: 0.9, ease: 'elastic.out(1.1, 0.35)' });
    others.forEach((o) => rt(o.c, { alpha: 0.55, duration: 1.2, delay: 0.5 }));
    // 3. the beam and the crown
    beam = new PIXI.Graphics(); beam.blendMode = 'add'; fxLayer.addChild(beam);
    const s = { p: 0 };
    rt(s, { p: 1, duration: 0.45, ease: 'power3.out', onUpdate: () => drawBeam(s.p) });
    const cs = L.W < 600 ? 28 : 40;
    crown = new PIXI.Text({ text: 'הכי מהיר', style: { fontFamily: 'Rubik, sans-serif', fontSize: cs, fontWeight: '900', fill: C.mint, stroke: { color: 0x1c091b, width: cs / 6 } } });
    crown.anchor.set(0.5); crown.baseW = crown.width; crown.baseH = crown.height; crown.scale.set(0); ptrLayer.addChild(crown); placeCrown();
    rt(crown.scale, { x: 1, y: 1, duration: 0.8, delay: 0.1, ease: 'elastic.out(1.2, 0.4)' });
    // 4. fireworks keep going while the answer shows up
    for (let i = 0; i < 5; i++) firework(L.W * (0.15 + Math.random() * 0.7), 60 + Math.random() * Math.max(60, L.floorY * 0.4), 380 + i * 260);
    await sleep(650);
  }
  app.ticker.add((tk) => {
    const dt = tk.deltaMS / 1000;
    for (const d of dust) { d.g.x += d.vx; d.g.y += d.vy; if (d.g.y < -5) { d.g.y = L.H + 5; d.g.x = Math.random() * L.W; } }
    if (shakeAmt > 0.15) {
      world.x = (Math.random() - 0.5) * 2 * shakeAmt; world.y = (Math.random() - 0.5) * 2 * shakeAmt;
      if (!rgbOn) { rgbOn = true; applyFilters(); }
      rgb.redX = shakeAmt * 0.5; rgb.blueX = -shakeAmt * 0.5; shakeAmt *= Math.pow(0.86, dt * 60);
    } else if (shakeAmt) { shakeAmt = 0; world.x = 0; world.y = 0; rgb.redX = 0; rgb.blueX = 0; rgbOn = false; applyFilters(); }
    if (waves.length) {
      for (const w of waves) { w.t += dt; w.f.time = Math.max(0, w.t); }
      const before = waves.length; waves = waves.filter((w) => w.t < (w.max || 0.9)); if (waves.length !== before) applyFilters();
    }
    for (let i = parts.length - 1; i >= 0; i--) {
      const q = parts[i]; q.life += dt;
      if (q.life >= q.max) { q.sp.destroy(); parts.splice(i, 1); continue; }
      const k = Math.exp(-q.drag * dt); q.vx *= k; q.vy = q.vy * k + q.g * dt;
      q.sp.x += q.vx * dt; q.sp.y += q.vy * dt; q.sp.rotation += q.spin * dt;
      const f = 1 - q.life / q.max; q.sp.alpha = f; if (!q.spin) q.sp.scale.set(q.sc * (0.35 + 0.65 * f));
    }
    winGlow.clear();
    if (champ && !champ.c.destroyed) {
      const pulse = 0.65 + Math.sin(performance.now() / 160) * 0.35, x = champ.c.x, h = champ.top + 12;
      winGlow.ellipse(x, L.floorY, L.bw * 1.7, 11).fill({ color: C.mint, alpha: 0.55 * pulse });
      winGlow.roundRect(x - L.bw * 0.95, L.floorY - h, L.bw * 1.9, h, 8).fill({ color: C.mint, alpha: 0.1 * pulse });
      emberT += dt;
      const every = LITE ? 0.1 : 0.05;
      while (emberT > every) {
        emberT -= every;
        emit(x + (Math.random() - 0.5) * L.bw, L.floorY - Math.random() * champ.top, { count: 1, colors: [C.mint, C.cyan], speed: 50, gravity: -140, drag: 0.6, life: 1.3, size: 0.22, dir: -Math.PI / 2, spread: 1 });
      }
    }
    pivotGlow.clear();
    if (pivotIdx !== null && bars[pivotIdx]) {
      const pulse = 0.75 + Math.sin(performance.now() / 120) * 0.25;
      pivotGlow.ellipse(bars[pivotIdx].c.x, L.floorY, L.bw * 0.95, 7).fill({ color: C.mag, alpha: pulse });
    }
  });
  async function play(ev) {
    pointers(ev);
    if (ev.t === 'part') { sfx.ok() && sfx.tone('sine', 220, 440, 0.15, 0.08); await wait(0.35); }
    else if (ev.t === 'call') await wait(0.15);
    else if (ev.t === 'cmp') { sfx.laser(ev.less); shake(ev.less ? 2.5 : 1.2); await laser(topOf(ev.curr), topOf(ev.pivot), ev.less ? C.mint : C.mag, 0.18); }
    else if (ev.t === 'swap') await swap(ev.a, ev.b, false);
    else if (ev.t === 'pswap') await swap(ev.a, ev.b, true);
    else if (ev.t === 'fix') { fix(ev.i); await wait(0.2); }
    else if (ev.t === 'done') await winner();
  }
  S = { build, play };
}


/* ---------- flow ---------- */
function refresh() {
  if (st.running) return;
  st.items = candidates();
  st.verified = null;
  st.work = null;
  Object.assign(view, { s: 0, e: Math.max(0, st.items.length - 1), low: null, curr: null, pivot: null, line: -1, fixed: new Set() });
  renderChips(); renderBoard(false); renderAnswer(false); renderWinCard(false); renderDrawer(); tick();
  $('cnt').textContent = '';
  $('go').disabled = !st.items.length;
  $('msg').textContent = !DATA ? 'טוען את לוחות הזמנים...' : st.items.length
    ? `${st.items.length} מסלולים מ${CAMPUS[st.from]} ל${CAMPUS[st.to]}, ישירים ועם החלפה, מסודרים לפי קו. כל עמוד הוא המתנה ונסיעה, ובמסלול עם החלפה גם המתנה ונסיעה שנייה.`
    : 'אין אוטובוסים בשעה וחצי הקרובה.';
  if (S) S.build(st.items);
}
async function run() {
  sfx.init();
  if (st.running || !st.items.length || !SORTER) return;
  refresh();
  st.running = true; st.skip = false; st.cmp = 0; st.swp = 0;
  $('go').disabled = true;
  if (matchMedia('(max-width: 900px)').matches) document.querySelector('.stage').scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' });
  // The same routes in three orders, sorted by the C code: the order on the board,
  // by departure time, and already sorted (the worst case of a last-element pivot).
  const byDep = st.items.slice().sort((a, b) => a.dep - b.dep);
  const work = { ours: measureQuickSort(st.items, SORTER), byDep: measureQuickSort(byDep, SORTER) };
  const plan = planQuickSort(st.items, SORTER, SortType.DURATION);
  work.sorted = measureQuickSort(plan.sorted, SORTER);
  for (const ev of plan.events) {
    if (ev.t === 'cmp') st.cmp++;
    if ((ev.t === 'swap' || ev.t === 'pswap') && ev.a !== ev.b) st.swp++;
    if (ev.verified === false) st.verified = false;
    Object.assign(view, { s: ev.s, e: ev.e, low: ev.low, curr: ev.curr, pivot: ev.pivot, line: ev.line });
    $('msg').textContent = message(ev);
    $('cnt').textContent = `השוואות ${st.cmp} · החלפות ${st.swp}` + (ev.t === 'fix' && ev.verified !== undefined ? (ev.verified ? ' · partition תואם ל-C' : ' · partition לא תואם ל-C!') : '');
    st.items.forEach((x, i) => { x.hot = ev.t === 'cmp' && (i === ev.curr || i === ev.pivot); });
    renderBoard(false); renderDrawer();
    if (ev.t === 'done') st.skip = false;
    if (S) await S.play(ev);
    if (ev.t === 'swap' || ev.t === 'pswap') { const t = st.items[ev.a]; st.items[ev.a] = st.items[ev.b]; st.items[ev.b] = t; }
    if (ev.t === 'fix') view.fixed.add(ev.i);
  }
  st.verified = plan.ok;
  st.work = work;
  st.items.forEach((x) => { x.hot = false; });
  renderBoard(true); renderAnswer(true); renderWinCard(true); renderDrawer();
  st.running = false; $('go').disabled = false;
}

$('from').addEventListener('click', (e) => { const b = e.target.closest('.chip'); if (!b || st.running) return; st.from = b.dataset.k; refresh(); });
$('to').addEventListener('click', (e) => { const b = e.target.closest('.chip'); if (!b || b.disabled || st.running) return; st.to = b.dataset.k; refresh(); });
$('time').addEventListener('change', (e) => { if (st.running) return; const [h, m] = e.target.value.split(':').map(Number); if (Number.isFinite(h) && Number.isFinite(m)) { st.custom = h * 60 + m; refresh(); } });
$('date').addEventListener('change', (e) => { if (st.running || !e.target.value) return; const [y, mo, d] = e.target.value.split('-').map(Number); st.day = new Date(y, mo - 1, d); refresh(); });
$('nowBtn').addEventListener('click', () => { if (st.running) return; st.custom = null; st.day = today(); $('time').value = hhmm(nowMin()); $('date').value = isoDay(st.day); refresh(); });
$('go').addEventListener('click', run);
$('wcClose').addEventListener('click', () => { $('winCard').hidden = true; });
$('skip').addEventListener('click', () => { st.skip = true; });
$('speed').addEventListener('input', (e) => { st.speed = Number(e.target.value); });
$('snd').addEventListener('click', () => { sfx.on = !sfx.on; sfx.init(); $('snd').setAttribute('aria-pressed', String(sfx.on)); });
$('infoBtn').addEventListener('click', () => setDrawer(!$('drawer').classList.contains('open')));
$('closeBtn').addEventListener('click', () => { setDrawer(false); $('infoBtn').focus(); });
$('drawer').addEventListener('keydown', (e) => { if (e.key === 'Escape') { setDrawer(false); $('infoBtn').focus(); } });

st.day = today();
$('time').value = hhmm(nowMin());
$('date').value = isoDay(st.day);
let lastMin = nowMin();
setInterval(() => { tick(); if (st.custom === null && nowMin() !== lastMin) { lastMin = nowMin(); refresh(); } }, 1000);
refresh();
try {
  const [data, sorter, bin] = await Promise.all([fetch('data/trips.json').then((r) => r.json()), loadSorter('wasm/sort.wasm'),
    fetch('data/timetable.bin').then((r) => r.arrayBuffer())]);
  DATA = data; SORTER = sorter;
  try { SEARCH = new RouteSearch(sorter.ex, bin, data); } catch (err) { console.error(err); }
  $('date').min = `${data.valid[0].slice(0, 4)}-${data.valid[0].slice(4, 6)}-${data.valid[0].slice(6)}`;
  $('date').max = `${data.valid[1].slice(0, 4)}-${data.valid[1].slice(4, 6)}-${data.valid[1].slice(6)}`;
  $('src').textContent = `לוחות הזמנים מנתוני ה-GTFS הפתוחים של משרד התחבורה, בתוקף ${fmtYmd(data.valid[0])} עד ${fmtYmd(data.valid[1])}. רק אוטובוסים, מתחנות עד 400 מטר מהקמפוס.`;
  refresh();
} catch (err) {
  console.error(err);
  $('msg').textContent = 'לא הצלחנו לטעון את לוחות הזמנים או את קוד ה-C.';
}
try { await initScene(); S.build(st.items); } catch (err) { console.error(err); $('fallback').style.display = 'grid'; }
