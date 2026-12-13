// Upcoming buses between two campuses, from data/trips.json (built by tools/extract_gtfs.py).

export const MAX_BUSES = 12;      // how many upcoming buses go into the sort
export const HORIZON_MIN = 120;   // look this far ahead

const ymd = (d) => d.getFullYear() * 10000 + (d.getMonth() + 1) * 100 + d.getDate();

// Which services run on this calendar day (weekday bit + date range from calendar.txt).
export function activeServices(data, day) {
  const bit = 1 << day.getDay(), today = ymd(day);
  return data.services.map(([mask, start, end]) => (mask & bit) !== 0 && today >= +start && today <= +end);
}

// The next buses from campus `from` to campus `to`, leaving at or after minute `now` of `day`.
// Each one gets wait = minutes until it leaves, and total = wait + ride (the sort key).
// The list is grouped by line, like the timetable at a bus stop, so it is NOT already in
// order of arrival: that is the sort's job (and sorted input is quick sort's worst case).
export function upcoming(data, from, to, day, now, limit = MAX_BUSES) {
  const list = data.trips[`${from}>${to}`] || [];
  const yesterday = new Date(day); yesterday.setDate(day.getDate() - 1);
  const runs = activeServices(data, day), ranYesterday = activeServices(data, yesterday);
  const deps = [];
  for (const [line, dep, ride, km, svc, stop] of list) {
    if (runs[svc]) deps.push({ line, dep, ride, km, stop });
    if (ranYesterday[svc] && dep >= 1440) deps.push({ line, dep: dep - 1440, ride, km, stop }); // after-midnight trips
  }
  deps.sort((a, b) => a.dep - b.dep || a.ride - b.ride);
  const seen = new Set(), soon = [];
  for (const d of deps) {
    if (d.dep < now || d.dep > now + HORIZON_MIN) continue;
    const k = d.line + '@' + d.dep;
    if (seen.has(k)) continue; // the same bus listed under two services
    seen.add(k);
    // Minutes until the next bus of the same line: the "frequency" field of BusLine.
    const next = deps.find((x) => x.line === d.line && x.dep > d.dep);
    soon.push({
      line: d.line, dep: d.dep, ride: d.ride, km: d.km, stop: data.stops[d.stop],
      wait: d.dep - now, total: d.dep - now + d.ride, arr: d.dep + d.ride,
      every: next ? Math.min(next.dep - d.dep, 99) : 0
    });
  }
  const lines = [...new Set(soon.map((b) => b.line))].sort((a, b) => parseInt(a, 10) - parseInt(b, 10) || a.localeCompare(b));
  const perLine = Math.max(2, Math.ceil(limit / Math.max(1, lines.length)));
  return lines.flatMap((l) => soon.filter((b) => b.line === l).slice(0, perLine)).slice(0, limit);
}
