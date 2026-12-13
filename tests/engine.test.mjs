// node --test tests/ : the JS replay must match the C code compiled to WebAssembly.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { loadSorter, planQuickSort, replayPartition, nameBytes, SortType } from '../js/engine.js';
import { upcoming, activeServices } from '../js/schedule.js';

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

test('names are cut to 20 bytes without breaking Hebrew letters', () => {
  assert.equal(nameBytes('19א#3').length, 6);
  const long = nameBytes('אבגדהוזחטיכלמנ');
  assert.ok(long.length <= 20);
  assert.doesNotThrow(() => new TextDecoder('utf-8', { fatal: true }).decode(long));
});

test('upcoming buses on a weekday morning', () => {
  const monday = new Date(2026, 11, 14);
  const buses = upcoming(data, 'givat', 'scopus', monday, 8 * 60);
  assert.ok(buses.length > 3 && buses.length <= 12);
  for (const b of buses) {
    assert.ok(b.wait >= 0 && b.wait <= 120);
    assert.equal(b.total, b.wait + b.ride);
  }
  // grouped by line, so not already sorted by arrival
  const totals = buses.map((b) => b.total);
  assert.notDeepEqual(totals, [...totals].sort((a, b) => a - b));
});

test('no buses on Shabbat noon', () => {
  const saturday = new Date(2026, 11, 19);
  assert.ok(!activeServices(data, saturday).some(Boolean) || upcoming(data, 'givat', 'scopus', saturday, 12 * 60).length === 0);
});
