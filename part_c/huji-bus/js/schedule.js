// Route options between two campuses, from data/trips.json (built by tools/extract_gtfs.py).
//
// A route is one direct line ("42"), or two lines with one transfer ("14" then "19").
// Every route shows up once, with the departure that gets you there first, and the
// total time is everything from now until you arrive: waiting, riding, walking and
// waiting again at the transfer. In other words: arrival time minus now.

export const MAX_ROUTES = 16;        // how many routes go into the sort (and on screen)
export const HORIZON_MIN = 90;       // the first bus must leave within this many minutes
export const SLACK_MIN = 20;         // drop routes this much slower than the fastest one
export const MIN_TRANSFER_MIN = 3;   // to get off, cross and get on, on top of the walk
export const MAX_TRANSFER_WAIT = 40; // longest wait for the second bus

const ymd = (d) => d.getFullYear() * 10000 + (d.getMonth() + 1) * 100 + d.getDate();

// Which services run on this calendar day (weekday bit + date range from calendar.txt).
export function activeServices(data, day) {
  const bit = 1 << day.getDay(), today = ymd(day);
  return data.services.map(([mask, start, end]) => (mask & bit) !== 0 && today >= +start && today <= +end);
}

// Departures that run on `day`, sorted by time. A trip of yesterday's service that
// leaves after midnight (minute >= 1440 in GTFS) runs today at minute - 1440.
function todays(rows, runs, ranYesterday) {
  const out = [], seen = new Set();
  const add = (dep, r) => { const k = dep + ':' + r[1]; if (!seen.has(k)) { seen.add(k); out.push({ dep, ride: r[1], km: r[2], stop: r[4] }); } };
  for (const r of rows) {
    if (runs[r[3]]) add(r[0], r);
    if (ranYesterday[r[3]] && r[0] >= 1440) add(r[0] - 1440, r);
  }
  return out.sort((a, b) => a.dep - b.dep || a.ride - b.ride);
}

// First index with dep >= t.
function lowerBound(list, t) {
  let lo = 0, hi = list.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (list[mid].dep < t) lo = mid + 1; else hi = mid; }
  return lo;
}

// The option that arrives first; on a tie, the one that leaves later (less waiting at the stop).
function earliest(options) {
  let best = null;
  for (const o of options) if (!best || o.arr < best.arr || (o.arr === best.arr && o.dep > best.dep)) best = o;
  return best;
}

// Every way to make a trip on `line`: one option per departure in the horizon.
function directOptions(deps, now) {
  const out = [];
  for (let i = lowerBound(deps, now); i < deps.length && deps[i].dep <= now + HORIZON_MIN; i++) {
    const d = deps[i];
    out.push({ dep: d.dep, arr: d.dep + d.ride, ride1: d.ride, xfer: 0, ride2: 0, km: d.km, stop: d.stop });
  }
  return out;
}

// Every way to make a transfer route: for each departure of bus 1, the bus 2 that
// arrives first among those you can still catch after the walk.
function transferOptions(bus1, bus2, walk, now) {
  const out = [];
  for (let i = lowerBound(bus1, now); i < bus1.length && bus1[i].dep <= now + HORIZON_MIN; i++) {
    const a = bus1[i], off = a.dep + a.ride, ready = off + walk + MIN_TRANSFER_MIN;
    let best = null;
    for (let j = lowerBound(bus2, ready); j < bus2.length && bus2[j].dep <= ready + MAX_TRANSFER_WAIT; j++) {
      const b = bus2[j];
      if (!best || b.dep + b.ride < best.dep + best.ride) best = b;
      if (best && b.dep > best.dep + best.ride) break; // later buses cannot arrive earlier
    }
    if (best) out.push({ dep: a.dep, arr: best.dep + best.ride, ride1: a.ride, xfer: best.dep - off, dep2: best.dep, ride2: best.ride, km: Math.round((a.km + best.km) * 10) / 10, stop: a.stop });
  }
  return out;
}

const lineOrder = (a, b) => parseInt(a, 10) - parseInt(b, 10) || a.localeCompare(b);

// All the route options from campus `from` to campus `to`, for someone at the stop at
// minute `now` of `day`. Each route once, at most `limit`, ordered like a timetable
// at a bus stop (direct lines first, by number) and NOT by arrival: that is the sort's job.
export function routeOptions(data, from, to, day, now, limit = MAX_ROUTES) {
  const pair = `${from}>${to}`;
  const yesterday = new Date(day); yesterday.setDate(day.getDate() - 1);
  const runs = activeServices(data, day), ranYesterday = activeServices(data, yesterday);
  const routes = [];
  const finish = (base, options) => {
    const best = earliest(options);
    if (!best) return;
    // The next departure of the same route that still gets you there: "the 42 after this one".
    const next = options.filter((o) => o.dep > best.dep).sort((a, b) => a.dep - b.dep)[0] || null;
    routes.push({
      ...base, ...best,
      stop: data.stops[best.stop] ?? '',
      wait: best.dep - now, total: best.arr - now, ride: best.ride1 + best.ride2,
      next: next ? next.dep : null, every: next ? Math.min(next.dep - best.dep, 99) : 0
    });
  };

  const byLine = new Map();
  for (const row of data.direct[pair] || []) {
    if (!byLine.has(row[0])) byLine.set(row[0], []);
    byLine.get(row[0]).push([row[1], row[2], row[3], row[4], row[5]]);
  }
  for (const [line, rows] of byLine) {
    finish({ kind: 'direct', lines: [line], label: line, walk: 0, via: '' }, directOptions(todays(rows, runs, ranYesterday), now));
  }

  const legCache = new Map();
  const leg = (i) => { if (!legCache.has(i)) legCache.set(i, todays(data.legs[i], runs, ranYesterday)); return legCache.get(i); };
  for (const [l1, l2, s1, s2, walk, leg1, leg2] of data.transfers[pair] || []) {
    finish({ kind: 'transfer', lines: [l1, l2], label: `${l1}>${l2}`, walk, via: data.stops[s2], off: data.stops[s1] },
      transferOptions(leg(leg1), leg(leg2), walk, now));
  }
  if (!routes.length) return [];

  // Keep the routes that are not much slower than the fastest one. If too many are left,
  // tighten the margin a minute at a time (a linear count, so nothing is sorted here).
  const fastest = Math.min(...routes.map((r) => r.arr));
  let slack = SLACK_MIN;
  while (slack > 0 && routes.filter((r) => r.arr <= fastest + slack).length > limit) slack--;
  const kept = routes.filter((r) => r.arr <= fastest + slack);

  const direct = kept.filter((r) => r.kind === 'direct').sort((a, b) => lineOrder(a.lines[0], b.lines[0]));
  const transfer = kept.filter((r) => r.kind === 'transfer').sort((a, b) => lineOrder(a.lines[0], b.lines[0]) || lineOrder(a.lines[1], b.lines[1]));
  return [...direct, ...transfer].slice(0, limit);
}
