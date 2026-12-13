// node --test tests/ : the JS replay must match the C code compiled to WebAssembly.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { loadSorter, planQuickSort, replayPartition, measureQuickSort, expectedComparisons, nameBytes, SortType } from '../js/engine.js';
import { routeOptions, activeServices, HORIZON_MIN, SLACK_MIN, MAX_ROUTES, MIN_TRANSFER_MIN, MAX_TRANSFER_WAIT } from '../js/schedule.js';

const wasm = readFileSync(new URL('../wasm/sort.wasm', import.meta.url));
const data = JSON.parse(readFileSync(new URL('../data/trips.json', import.meta.url), 'utf8'));
let seed = 42;
const rnd = (k) => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed % k; };
const lines = (n, spread) => Array.from({ length: n }, (_, i) => ({ name: `${rnd(999)}#${i}`, distance: rnd(spread), duration: rnd(spread), frequency: rnd(spread) }));

test('every partition replayed in JS matches the C partition', async () => {
  const sorter = await loadSorter(wasm);
  for (let k = 0; k < 300; k++) {
    const n = 2 + rnd(15), arr = lines(n, k % 2 ? 4 : 100), s = rnd(n - 1), e = s + 1 + rnd(n - s - 1);
    const r = replayPartition(arr, s, e, SortType.DURATION);
    sorter.write(arr);
    assert.equal(sorter.partition(s, e, SortType.DURATION), r.pivot);
    assert.deepEqual(sorter.read(n).map((x) => x.name), r.result.map((x) => x.name));
  }
});

test('the planned quick sort is verified against bus_quick_sort', async () => {
  const sorter = await loadSorter(wasm);
  for (let n = 0; n <= 20; n++) {
    const plan = planQuickSort(lines(n, n % 3 ? 100 : 3), sorter);
    assert.equal(plan.ok, true);
    for (let i = 1; i < n; i++) assert.ok(plan.sorted[i - 1].duration <= plan.sorted[i].duration);
    assert.equal(plan.events.at(-1).t, 'done');
  }
});

test('an already sorted array is the worst case: n(n-1)/2 comparisons', async () => {
  const sorter = await loadSorter(wasm);
  for (let n = 0; n <= sorter.max; n++) {
    const sorted = Array.from({ length: n }, (_, i) => ({ name: `s${i}`, distance: 0, duration: 10 + i, frequency: 1 }));
    const m = measureQuickSort(sorted, sorter);
    assert.equal(m.comparisons, n > 1 ? n * (n - 1) / 2 : 0);
    assert.equal(m.depth, Math.max(0, n - 1));
  }
});

test('the measured comparisons are the ones the animation shows, and the array ends sorted', async () => {
  const sorter = await loadSorter(wasm);
  for (let k = 0; k < 200; k++) {
    const arr = lines(1 + rnd(40), k % 2 ? 5 : 200);
    const m = measureQuickSort(arr, sorter);
    const measured = sorter.read(arr.length);
    const plan = planQuickSort(arr, sorter);
    assert.equal(m.comparisons, plan.events.filter((ev) => ev.t === 'cmp').length);
    assert.deepEqual(measured.map((x) => x.name), plan.sorted.map((x) => x.name));
  }
});

test('the average over every order of n keys is 2(n+1)H(n) - 4n', async () => {
  const sorter = await loadSorter(wasm);
  const orders = (a) => (a.length < 2 ? [a] : a.flatMap((x, i) => orders([...a.slice(0, i), ...a.slice(i + 1)]).map((rest) => [x, ...rest])));
  for (let n = 1; n <= 7; n++) {
    const all = orders(Array.from({ length: n }, (_, i) => i));
    const total = all.reduce((sum, o) => sum + measureQuickSort(o.map((d) => ({ name: `k${d}`, distance: 0, duration: d, frequency: 1 })), sorter).comparisons, 0);
    assert.ok(Math.abs(total / all.length - expectedComparisons(n)) < 1e-9, `n=${n}`);
  }
});

test('on our routes, ordering by departure costs about as much as ordering by line', async () => {
  // The (i) panel says so; this is the measurement behind it.
  const sorter = await loadSorter(wasm);
  const day = new Date(2026, 11, 14), keys = Object.keys(data.campuses);
  let byLine = 0, byDep = 0, worst = 0, searches = 0;
  for (const from of keys) for (const to of keys) {
    if (from === to) continue;
    for (let now = 6 * 60; now < 23 * 60; now += 60) {
      const routes = routeOptions(data, from, to, day, now, MAX_ROUTES).map((r, i) => ({ name: `r${i}`, distance: 0, duration: r.total, frequency: 1, dep: r.dep }));
      if (routes.length < 2) continue;
      searches++;
      byLine += measureQuickSort(routes, sorter).comparisons;
      byDep += measureQuickSort(routes.slice().sort((a, b) => a.dep - b.dep), sorter).comparisons;
      worst += routes.length * (routes.length - 1) / 2;
    }
  }
  assert.ok(searches > 90, `${searches} searches`);
  assert.ok(Math.abs(byDep - byLine) < 0.1 * byLine, `by line ${byLine}, by departure ${byDep}`);
  assert.ok(byLine < 0.6 * worst, `by line ${byLine}, worst case ${worst}`);
});

test('names are cut to 20 bytes without breaking Hebrew letters', () => {
  assert.equal(nameBytes('19א#3').length, 6);
  const long = nameBytes('אבגדהוזחטיכלמנ');
  assert.ok(long.length <= 20);
  assert.doesNotThrow(() => new TextDecoder('utf-8', { fatal: true }).decode(long));
});

const monday = new Date(2026, 11, 14), friday = new Date(2026, 11, 18), saturday = new Date(2026, 11, 19);
const CAMPUSES = ['givat', 'scopus', 'ein'];
const PAIRS = CAMPUSES.flatMap((a) => CAMPUSES.filter((b) => b !== a).map((b) => [a, b]));

test('every route shows up once, and its minutes add up', () => {
  for (const [from, to] of PAIRS) {
    for (const now of [7 * 60, 8 * 60 + 7, 13 * 60, 18 * 60 + 30, 22 * 60]) {
      const routes = routeOptions(data, from, to, monday, now);
      assert.ok(routes.length <= MAX_ROUTES);
      assert.equal(new Set(routes.map((r) => r.label)).size, routes.length);
      for (const r of routes) {
        assert.ok(r.wait >= 0 && r.wait <= HORIZON_MIN);
        assert.equal(r.total, r.arr - now);
        assert.equal(r.total, r.wait + r.ride1 + r.xfer + r.ride2);
        assert.ok(r.next === null || r.next > r.dep);
        if (r.kind === 'transfer') {
          // you can only catch bus 2 after getting off bus 1, walking, and the minimum transfer time
          assert.ok(r.dep2 >= r.dep + r.ride1 + r.walk + MIN_TRANSFER_MIN);
          assert.ok(r.xfer <= r.walk + MIN_TRANSFER_MIN + MAX_TRANSFER_WAIT);
        } else assert.equal(r.xfer, 0);
      }
      if (routes.length) {
        const fastest = Math.min(...routes.map((r) => r.arr));
        assert.ok(routes.every((r) => r.arr <= fastest + SLACK_MIN));
      }
    }
  }
});

// A slow and obvious version of the same search, straight from the raw rows.
function naiveBest(rowsByLeg, day, now, walk) {
  const yesterday = new Date(day); yesterday.setDate(day.getDate() - 1);
  const runs = activeServices(data, day), prev = activeServices(data, yesterday);
  const expand = (rows) => rows.flatMap((r) => [runs[r[3]] ? r[0] : null, prev[r[3]] && r[0] >= 1440 ? r[0] - 1440 : null]
    .filter((d) => d !== null).map((dep) => ({ dep, ride: r[1] })));
  const [first, second] = rowsByLeg.map(expand);
  let best = Infinity;
  for (const a of first) {
    if (a.dep < now || a.dep > now + HORIZON_MIN) continue;
    if (!second) { best = Math.min(best, a.dep + a.ride); continue; }
    const ready = a.dep + a.ride + walk + MIN_TRANSFER_MIN;
    for (const b of second) if (b.dep >= ready && b.dep <= ready + MAX_TRANSFER_WAIT) best = Math.min(best, b.dep + b.ride);
  }
  return best;
}

test('each route arrives as early as a brute-force search says it can', () => {
  for (const [from, to] of PAIRS) {
    for (const [day, now] of [[monday, 8 * 60], [monday, 17 * 60 + 15], [friday, 12 * 60], [saturday, 20 * 60 + 30]]) {
      const routes = routeOptions(data, from, to, day, now);
      const byLabel = new Map(routes.map((r) => [r.label, r]));
      const candidates = [];
      const direct = new Map();
      for (const row of data.direct[`${from}>${to}`]) {
        if (!direct.has(row[0])) direct.set(row[0], []);
        direct.get(row[0]).push([row[1], row[2], row[3], row[4]]);
      }
      for (const [line, rows] of direct) candidates.push([line, naiveBest([rows], day, now, 0)]);
      for (const [l1, l2, , , walk, a, b] of data.transfers[`${from}>${to}`]) {
        candidates.push([`${l1}>${l2}`, naiveBest([data.legs[a], data.legs[b]], day, now, walk)]);
      }
      const reachable = candidates.filter(([, arr]) => arr < Infinity);
      if (!reachable.length) { assert.equal(routes.length, 0); continue; }
      const fastest = Math.min(...reachable.map(([, arr]) => arr));
      assert.equal(Math.min(...routes.map((r) => r.arr)), fastest);
      // A route that was filtered out must arrive later than every route that was kept
      // (the margin starts at SLACK_MIN and only gets tighter when there are too many routes).
      const latestKept = Math.max(...routes.map((r) => r.arr));
      for (const [label, arr] of reachable) {
        if (byLabel.has(label)) assert.equal(byLabel.get(label).arr, arr, label);
        else assert.ok(arr > latestKept || routes.length === MAX_ROUTES, label);
      }
    }
  }
});

test('a transfer can beat the direct bus, and works when there is no direct bus', () => {
  const morning = routeOptions(data, 'givat', 'ein', monday, 8 * 60);
  const direct = morning.filter((r) => r.kind === 'direct'), transfer = morning.filter((r) => r.kind === 'transfer');
  assert.ok(direct.length >= 1 && transfer.length >= 1);
  assert.ok(Math.min(...transfer.map((r) => r.total)) < Math.min(...direct.map((r) => r.total)));
  const night = routeOptions(data, 'givat', 'ein', monday, 21 * 60);
  assert.ok(night.length > 0 && night.every((r) => r.kind === 'transfer'));
});

test('the list is ordered like a bus stop timetable, not by arrival', () => {
  const routes = routeOptions(data, 'givat', 'ein', monday, 8 * 60);
  assert.ok(routes.length > 5);
  const totals = routes.map((r) => r.total);
  assert.notDeepEqual(totals, [...totals].sort((a, b) => a - b));
  const firstTransfer = routes.findIndex((r) => r.kind === 'transfer');
  assert.ok(routes.slice(0, firstTransfer).every((r) => r.kind === 'direct'));
});

test('no buses on Shabbat noon', () => {
  for (const [from, to] of PAIRS) assert.equal(routeOptions(data, from, to, saturday, 12 * 60).length, 0);
});
