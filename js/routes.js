// The route search in C (c/routes.c, compiled into wasm/sort.wasm next to the Ex2 sort).
//
// data/timetable.bin is copied into the WebAssembly memory once and checked by
// hb_tt_load. Each search calls hb_routes and turns the HbRoute structs it writes into
// the route objects the page shows. js/schedule.js is the same search written in
// JavaScript: the tests, and the (i) panel on every search, check that both agree.

const FIELDS = ['kind', 'ref', 'dep', 'arr', 'ride1', 'xfer', 'dep2', 'ride2', 'km10', 'stop', 'next'];
const ERRORS = { '-1': 'size', '-2': 'not a timetable', '-3': 'value out of range', '-4': 'rows out of order', '-5': 'not loaded', '-6': 'bad query' };

const ymd = (d) => d.getFullYear() * 10000 + (d.getMonth() + 1) * 100 + d.getDate();

export class RouteSearch {
  // ex: the wasm exports; bin: data/timetable.bin (ArrayBuffer); data: data/trips.json (names).
  constructor(ex, bin, data) {
    if (ex.hb_sizeof_route() !== FIELDS.length * 4) throw new Error('unexpected sizeof(HbRoute)');
    const ints = new Int32Array(bin);
    if (ints.length > ex.hb_tt_capacity()) throw new Error('timetable too big');
    new Int32Array(ex.memory.buffer, ex.hb_tt_buffer(), ints.length).set(ints);
    const err = ex.hb_tt_load(ints.length);
    if (err) throw new Error('the C code rejected the timetable: ' + (ERRORS[err] || err));
    this.ex = ex;
    this.data = data;
    this.campus = Object.keys(data.campuses);
  }

  // The same arguments and the same result as routeOptions() in js/schedule.js.
  options(from, to, day, now, limit) {
    const before = new Date(day);
    before.setDate(day.getDate() - 1);
    const n = this.ex.hb_routes(this.campus.indexOf(from), this.campus.indexOf(to), ymd(day), day.getDay(),
      ymd(before), before.getDay(), now, limit);
    if (n < 0) throw new Error('route search failed: ' + (ERRORS[n] || n));
    const raw = new Int32Array(this.ex.memory.buffer, this.ex.hb_routes_out(), n * FIELDS.length);
    const out = [];
    for (let i = 0; i < n; i++) {
      const r = {};
      FIELDS.forEach((f, k) => { r[f] = raw[i * FIELDS.length + k]; });
      out.push(this.route(`${from}>${to}`, r, now));
    }
    return out;
  }

  route(pair, r, now) {
    const { data } = this;
    let base, best;
    if (r.kind === 0) {
      const line = data.direct[pair][r.ref][0];
      base = { kind: 'direct', lines: [line], label: line, walk: 0, via: '' };
      best = { dep: r.dep, arr: r.arr, ride1: r.ride1, xfer: 0, ride2: 0, km: r.km10 / 10 };
    } else {
      const [l1, l2, s1, s2, walk] = data.transfers[pair][r.ref];
      base = { kind: 'transfer', lines: [l1, l2], label: `${l1}>${l2}`, walk, via: data.stops[s2], off: data.stops[s1] };
      best = { dep: r.dep, arr: r.arr, ride1: r.ride1, xfer: r.xfer, dep2: r.dep2, ride2: r.ride2, km: r.km10 / 10 };
    }
    const next = r.next < 0 ? null : r.next;
    return {
      ...base, ...best,
      stop: data.stops[r.stop] ?? '',
      wait: r.dep - now, total: r.arr - now, ride: r.ride1 + r.ride2,
      next, every: next === null ? 0 : Math.min(next - r.dep, 99)
    };
  }
}

// Do two lists of routes match field by field?
export function sameRoutes(a, b) {
  if (a.length !== b.length) return false;
  return a.every((r, i) => {
    const s = b[i], keys = Object.keys(r);
    return keys.length === Object.keys(s).length &&
      keys.every((k) => (Array.isArray(r[k]) ? r[k].join() === (s[k] || []).join() : r[k] === s[k]));
  });
}
