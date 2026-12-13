// huji-bus engine: loads the Ex2 sort compiled to WebAssembly, writes BusLine structs
// into its memory, and records the quick sort step by step for the animation.
//
// partition() and bus_quick_sort() are the ORIGINAL C functions. The animation needs
// the pointer moves inside partition's loop, which C does not expose, so each
// partition is replayed in JS first and then checked against what the C code did.

export const SortType = { DISTANCE: 0, DURATION: 1, FREQUENCY: 2 };
export const NAME_LEN = 21; // char name[21], as in sort_bus_lines.h

const enc = new TextEncoder();
const dec = new TextDecoder();

export async function loadSorter(source) {
  let bytes = source;
  if (typeof source === 'string') bytes = await (await fetch(source)).arrayBuffer();
  const { instance } = await WebAssembly.instantiate(bytes, {});
  return new Sorter(instance.exports);
}

export class Sorter {
  constructor(ex) {
    this.ex = ex;
    this.size = ex.hb_sizeof_busline();
    this.max = ex.hb_max_lines();
    if (this.size !== 36) throw new Error('unexpected sizeof(BusLine): ' + this.size);
  }
  get base() { return this.ex.hb_lines(); }
  // Writes [{name, distance, duration, frequency}] as BusLine structs: name[21], 3 bytes of padding, 3 ints.
  write(items) {
    if (items.length > this.max) throw new Error('too many lines');
    const mem = new Uint8Array(this.ex.memory.buffer), view = new DataView(this.ex.memory.buffer);
    items.forEach((it, i) => {
      const at = this.base + i * this.size;
      mem.fill(0, at, at + this.size);
      mem.set(nameBytes(it.name), at);
      view.setInt32(at + 24, it.distance | 0, true);
      view.setInt32(at + 28, it.duration | 0, true);
      view.setInt32(at + 32, it.frequency | 0, true);
    });
  }
  read(n) {
    const mem = new Uint8Array(this.ex.memory.buffer), view = new DataView(this.ex.memory.buffer), out = [];
    for (let i = 0; i < n; i++) {
      const at = this.base + i * this.size, raw = mem.subarray(at, at + NAME_LEN), end = raw.indexOf(0);
      out.push({
        name: dec.decode(raw.subarray(0, end < 0 ? NAME_LEN : end)),
        distance: view.getInt32(at + 24, true), duration: view.getInt32(at + 28, true), frequency: view.getInt32(at + 32, true)
      });
    }
    return out;
  }
  address(i) { return this.base + i * this.size; }
  partition(s, e, type) { return this.ex.hb_partition(s, e, type); }
  quickSort(n, type) { this.ex.hb_quick_sort(n, type); }
  bubbleSort(n) { this.ex.hb_bubble_sort(n); }
}

// UTF-8 bytes of a name, cut to at most 20 bytes without splitting a character (room for the '\0').
export function nameBytes(name) {
  let b = enc.encode(name);
  while (b.length > NAME_LEN - 1) { name = name.slice(0, -1); b = enc.encode(name); }
  return b;
}

const KEY = { [SortType.DISTANCE]: 'distance', [SortType.DURATION]: 'duration', [SortType.FREQUENCY]: 'frequency' };

// The same steps as partition() in sort_bus_lines.c, recorded as events.
export function replayPartition(arr, s, e, type) {
  const a = arr.slice(), key = KEY[type], events = [];
  const pk = a[e][key];
  let low = s;
  events.push({ t: 'part', s, e, low, curr: null, pivot: e, line: 9 });
  for (let curr = s; curr < e; curr++) {
    const less = a[curr][key] < pk;
    events.push({ t: 'cmp', s, e, low, curr, pivot: e, less, line: 12 });
    if (less) {
      events.push({ t: 'swap', s, e, low, curr, pivot: e, a: low, b: curr, line: 13 });
      [a[low], a[curr]] = [a[curr], a[low]];
      low++;
    }
  }
  events.push({ t: 'pswap', s, e, low, curr: null, pivot: e, a: low, b: e, line: 17 });
  [a[low], a[e]] = [a[e], a[low]];
  return { events, pivot: low, result: a };
}

// How much work bus_quick_sort does on an array, measured with the real C partition().
// partition(s, e) compares each cell from s to e - 1 with the pivot, so one call makes
// e - s comparisons. depth = the most partition calls inside each other.
export function measureQuickSort(items, sorter, type = SortType.DURATION) {
  const n = items.length;
  let comparisons = 0, depth = 0;
  sorter.write(items);
  (function qs(s, e, level) {
    if (s >= e) return;
    comparisons += e - s;
    depth = Math.max(depth, level);
    const p = sorter.partition(s, e, type);
    if (p > s) qs(s, p - 1, level + 1);
    qs(p + 1, e, level + 1);
  })(0, n - 1, 1);
  return { n, comparisons, depth };
}

// Expected comparisons of this quick sort on n different keys in random order: 2(n+1)H(n) - 4n.
export function expectedComparisons(n) {
  let h = 0;
  for (let k = 1; k <= n; k++) h += 1 / k;
  return n < 2 ? 0 : 2 * (n + 1) * h - 4 * n;
}

const sameOrder = (x, y) => x.length === y.length && x.every((it, i) => it.name === y[i].name && it.duration === y[i].duration);

// Runs bus_quick_sort's recursion, with the real C partition() at every step.
// Returns the events for the animation, and whether every step matched the C code.
export function planQuickSort(items, sorter, type = SortType.DURATION) {
  const n = items.length, events = [];
  let arr = items.slice(), ok = true;
  sorter.write(arr);
  function qs(s, e) {
    if (s >= e) {
      if (s === e) events.push({ t: 'fix', s, e, low: null, curr: null, pivot: null, i: s, line: 1 });
      return;
    }
    events.push({ t: 'call', s, e, low: null, curr: null, pivot: null, line: 2 });
    const r = replayPartition(arr, s, e, type);
    events.push(...r.events);
    const cPivot = sorter.partition(s, e, type);
    const match = cPivot === r.pivot && sameOrder(sorter.read(n), r.result);
    ok = ok && match;
    arr = r.result;
    events.push({ t: 'fix', s, e, low: r.pivot, curr: null, pivot: null, i: r.pivot, line: 18, verified: match, cPivot });
    if (r.pivot > s) qs(s, r.pivot - 1);
    qs(r.pivot + 1, e);
  }
  qs(0, n - 1);
  // Finally, the untouched bus_quick_sort on a fresh copy must give the same order.
  sorter.write(items);
  sorter.quickSort(n, type);
  const finalMatch = sameOrder(sorter.read(n), arr);
  ok = ok && finalMatch;
  events.push({ t: 'done', s: 0, e: n - 1, low: null, curr: null, pivot: null, line: -1, verified: finalMatch });
  return { events, sorted: arr, ok };
}
