// node --test tests/ : the route search in C (c/routes.c, in wasm/sort.wasm) must find
// exactly the routes that the JavaScript version (js/schedule.js) finds: the same lines,
// minutes, stops and "next bus", in the same order. The JavaScript version is itself
// checked against brute force in engine.test.mjs.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { loadSorter } from '../js/engine.js';
import { RouteSearch, sameRoutes } from '../js/routes.js';
import { routeOptions } from '../js/schedule.js';

const wasm = readFileSync(new URL('../wasm/sort.wasm', import.meta.url));
const data = JSON.parse(readFileSync(new URL('../data/trips.json', import.meta.url), 'utf8'));
const file = readFileSync(new URL('../data/timetable.bin', import.meta.url));
const bin = () => file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength);
const PAIRS = Object.keys(data.campuses).flatMap((a) => Object.keys(data.campuses).filter((b) => b !== a).map((b) => [a, b]));
const day = (ymd) => new Date(+ymd.slice(0, 4), +ymd.slice(4, 6) - 1, +ymd.slice(6, 8));

async function search() {
  const sorter = await loadSorter(wasm);
  return new RouteSearch(sorter.ex, bin(), data);
}

function compare(rs, from, to, d, now, limit) {
  const c = rs.options(from, to, d, now, limit), js = routeOptions(data, from, to, d, now, limit);
  assert.deepStrictEqual(c, js, `${from}>${to} ${d.toDateString()} ${now} limit ${limit}`);
  assert.ok(sameRoutes(c, js));
  return c.length;
}

test('C and JavaScript find the same routes on every day of the timetable', async () => {
  const rs = await search();
  let queries = 0, routes = 0;
  for (let d = day(data.valid[0]); d <= day(data.valid[1]); d.setDate(d.getDate() + 1)) {
    for (const [from, to] of PAIRS) {
      for (let now = 0; now < 1440; now += 29) {
        for (const limit of [16, 3]) { routes += compare(rs, from, to, d, now, limit); queries++; }
      }
    }
  }
  assert.ok(queries > 15000 && routes > 60000, `${queries} searches, ${routes} routes`);
});

test('C and JavaScript agree minute by minute through a Monday and a Friday', async () => {
  const rs = await search();
  for (const [d, step] of [[new Date(2026, 11, 14), 1], [new Date(2026, 11, 18), 3]]) {
    for (const [from, to] of PAIRS) for (let now = 0; now < 1440; now += step) compare(rs, from, to, d, now, 16);
  }
});

test('the C code refuses a broken timetable', async () => {
  const sorter = await loadSorter(wasm);
  const good = new Int32Array(bin());
  const broken = (change) => { const b = good.slice(); change(b); return b.buffer; };
  assert.throws(() => new RouteSearch(sorter.ex, broken((b) => { b[0] = 0; }), data), /not a timetable/);
  assert.throws(() => new RouteSearch(sorter.ex, good.slice(0, good.length - 5).buffer, data), /size/);
  assert.throws(() => new RouteSearch(sorter.ex, broken((b) => { b[2] = -1; }), data), /size/);
  // and the real one still loads into the same memory afterwards
  const rs = new RouteSearch(sorter.ex, bin(), data);
  assert.ok(rs.options('givat', 'ein', new Date(2026, 11, 14), 480, 16).length > 0);
});
