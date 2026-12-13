#!/usr/bin/env python3
"""Extract the bus routes between the Hebrew University campuses from the
Israeli Ministry of Transport GTFS feed, into a small JSON file for the site.

Two kinds of routes:
  direct    one bus from campus A to campus B.
  transfer  two buses: bus 1 from campus A to a stop in the city, a short walk
            (up to WALK_M meters, often zero), then bus 2 from there to campus B.

Usage:
    python3 tools/extract_gtfs.py path/to/israel-public-transportation.zip data/trips.json

The feed is ~140MB and covers about 30 days ahead:
    https://gtfs.mot.gov.il/gtfsfiles/israel-public-transportation.zip
"""
import bisect
import csv
import io
import json
import math
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

# Campus centers, and how far a stop may be from the center to count as "the campus station".
CAMPUSES = {
    "givat": {"name": "גבעת רם", "lat": 31.7767, "lon": 35.1975},
    "scopus": {"name": "הר הצופים", "lat": 31.7943, "lon": 35.2420},
    "ein": {"name": "עין כרם", "lat": 31.7650, "lon": 35.1490},
}
RADIUS_M = 400
BUS = "3"                 # GTFS route_type for buses (light rail is 0 and is left out)
BBOX = (31.70, 31.86, 35.10, 35.30)  # Jerusalem: only stops in here can be transfer stops

WALK_M = 250              # longest walk between the two stops of a transfer
WALK_M_PER_MIN = 70       # a slow walk, about 4.2 km/h
NEAR_CAMPUS_M = 700       # a "transfer" this close to a campus is really just walking to another stop
MIN_LEG_MIN = 3           # each bus of a transfer route must ride at least this long
MIN_TRANSFER_MIN = 3      # time to get off, cross and get on, on top of the walk
MAX_TRANSFER_WAIT = 40    # longest wait for bus 2
HORIZON_MIN = 90          # same values as js/schedule.js
SLACK_MIN = 20
MAX_PATTERNS = 40         # per pair of campuses


def meters(lat1, lon1, lat2, lon2):
    """Distance in meters between two points (equirectangular approximation, fine at this scale)."""
    x = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    y = math.radians(lat2 - lat1)
    return 6371000 * math.hypot(x, y)


def minutes(hms):
    """'25:10:00' -> 1510. GTFS times can pass 24:00 for trips after midnight."""
    h, m, _ = hms.split(":")
    return int(h) * 60 + int(m)


def rows(zf, name):
    with zf.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))


def stop_times(zf, keep):
    """Yield (trip_id, stop_id, seq, arrival, departure, dist_m) for rows where keep(trip_id, stop_id)."""
    with zf.open("stop_times.txt") as f:
        rd = csv.reader(io.TextIOWrapper(f, encoding="utf-8-sig"))
        ix = {k: i for i, k in enumerate(next(rd))}
        t_, s_, q_, a_, d_ = (ix[k] for k in ("trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time"))
        g_ = ix.get("shape_dist_traveled")
        for r in rd:
            if keep(r[t_], r[s_]):
                dist = r[g_] if g_ is not None else ""
                yield r[t_], r[s_], int(r[q_]), minutes(r[a_]), minutes(r[d_]), int(float(dist)) if dist else None


def km(a, b):
    return round((b - a) / 1000, 1) if a is not None and b is not None else 0


class Feed:
    def __init__(self, zip_path):
        zf = zipfile.ZipFile(zip_path)
        self.stops, self.campus_of = {}, {}
        for r in rows(zf, "stops.txt"):
            lat, lon = float(r["stop_lat"]), float(r["stop_lon"])
            if not (BBOX[0] < lat < BBOX[1] and BBOX[2] < lon < BBOX[3]):
                continue
            self.stops[r["stop_id"]] = (r["stop_name"], lat, lon)
            for key, c in CAMPUSES.items():
                if meters(c["lat"], c["lon"], lat, lon) <= RADIUS_M:
                    self.campus_of[r["stop_id"]] = key

        routes = {r["route_id"]: r["route_short_name"] for r in rows(zf, "routes.txt") if r["route_type"] == BUS}
        self.services = {}
        for r in rows(zf, "calendar.txt"):
            mask = sum(1 << i for i, d in enumerate(
                ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]) if r[d] == "1")
            self.services[r["service_id"]] = (mask, r["start_date"], r["end_date"])
        self.trips = {}
        for r in rows(zf, "trips.txt"):
            if r["route_id"] in routes and r["service_id"] in self.services:
                self.trips[r["trip_id"]] = (routes[r["route_id"]], r["service_id"])

        # Pass 1: trips that stop at a campus. Pass 2: their whole route inside Jerusalem.
        touching = {t for t, *_ in stop_times(zf, lambda t, s: s in self.campus_of and t in self.trips)}
        seqs = defaultdict(list)
        for t, s, q, arr, dep, dist in stop_times(zf, lambda t, s: t in touching and s in self.stops):
            seqs[t].append((q, s, arr, dep, dist))
        self.seqs = {t: sorted(v) for t, v in seqs.items()}

    def far_from_campuses(self, s, *keys):
        _, lat, lon = self.stops[s]
        return all(meters(CAMPUSES[k]["lat"], CAMPUSES[k]["lon"], lat, lon) > NEAR_CAMPUS_M for k in keys)

    def runs_on(self, service, day):
        mask, start, end = self.services[service]
        d = day.strftime("%Y%m%d")
        return bool(mask & (1 << ((day.weekday() + 1) % 7))) and start <= d <= end


def legs_for_pair(feed, a, b):
    """Split every trip into the pieces a route from campus a to campus b can use."""
    direct, first, second = [], defaultdict(list), defaultdict(list)
    for t, v in feed.seqs.items():
        line, service = feed.trips[t]
        camp = [feed.campus_of.get(s) for _, s, *_ in v]
        b_at = camp.index(b) if b in camp else None
        a_before_b = [i for i in range(b_at) if camp[i] == a] if b_at is not None else []
        if a_before_b:
            # Direct: from the last campus-a stop before the bus first reaches campus b.
            _, s0, _, dep, d0 = v[a_before_b[-1]]
            _, _, arr, _, d1 = v[b_at]
            if arr > dep:
                direct.append((line, dep, arr - dep, km(d0, d1), service, s0))
            continue  # a direct bus is never half of a transfer route
        if a in camp:
            # First bus of a transfer: from the last campus-a stop to a stop away from both campuses.
            i0 = len(camp) - 1 - camp[::-1].index(a)
            _, s0, _, dep, d0 = v[i0]
            for _, s, arr, _, d in v[i0 + 1:]:
                if feed.campus_of.get(s) == b:
                    break
                if arr - dep >= MIN_LEG_MIN and feed.far_from_campuses(s, a, b):
                    first[(line, s)].append((dep, arr - dep, km(d0, d), service, s0))
        if b_at is not None:
            # Second bus: from a stop away from both campuses to the first campus-b stop.
            _, _, arr, _, d1 = v[b_at]
            for _, s, _, dep, d in v[:b_at]:
                if arr - dep >= MIN_LEG_MIN and feed.far_from_campuses(s, a, b):
                    second[(line, s)].append((dep, arr - dep, km(d, d1), service))
    return direct, first, second


def walk_minutes(feed, s1, s2):
    if s1 == s2:
        return 0
    _, la1, lo1 = feed.stops[s1]
    _, la2, lo2 = feed.stops[s2]
    d = meters(la1, lo1, la2, lo2)
    return None if d > WALK_M else max(1, math.ceil(d / WALK_M_PER_MIN))


def choose_patterns(feed, direct, first, second, days):
    """Which (bus 1, bus 2) pairs are worth showing, and at which stops they connect.

    For sample days and every 10 minutes, find the earliest arrival of every pair
    of lines. A pair is kept if it is within SLACK_MIN of the best route often enough.
    """
    board_at = defaultdict(list)  # stop -> [(line2, stop)] for bus-2 stops in walking range
    stops2 = {s for _, s in second}
    near = {}
    for _, s1 in first:
        if s1 not in near:
            near[s1] = [(s2, w) for s2 in stops2 if (w := walk_minutes(feed, s1, s2)) is not None]
    for (l2, s2) in second:
        board_at[s2].append(l2)

    count, where = Counter(), defaultdict(Counter)
    for day in days:
        on = {s: feed.runs_on(s, day) for s in feed.services}
        bus2 = {k: sorted((dep, ride) for dep, ride, _, svc in v if on[svc]) for k, v in second.items()}
        options = defaultdict(list)  # (l1, l2) -> [(dep, arr, s1, s2)]
        for (l1, s1), legs in first.items():
            for dep, ride, _, svc, _ in legs:
                if not on[svc]:
                    continue
                best = {}
                for s2, w in near[s1]:
                    ready = dep + ride + w + MIN_TRANSFER_MIN
                    for l2 in board_at[s2]:
                        if l2 == l1:
                            continue
                        L = bus2[(l2, s2)]
                        i = bisect.bisect_left(L, (ready,))
                        arrs = [d2 + r2 for d2, r2 in L[i:i + 4] if d2 <= ready + MAX_TRANSFER_WAIT]
                        if arrs and (l2 not in best or min(arrs) < best[l2][0]):
                            best[l2] = (min(arrs), s1, s2)
                for l2, (arr, s1_, s2) in best.items():
                    options[(l1, l2)].append((dep, arr, s1_, s2))
        direct_today = sorted((dep, dep + ride) for _, dep, ride, _, svc, _ in direct if on[svc])
        for k in options:
            options[k].sort()
        for now in range(300, 1500, 10):
            win = lambda L: [x for x in L[bisect.bisect_left(L, (now,)):] if x[0] <= now + HORIZON_MIN]
            best_at = {k: min(w, key=lambda x: x[1]) for k, L in options.items() if (w := win(L))}
            arrivals = [x[1] for x in win(direct_today)] + [x[1] for x in best_at.values()]
            if not arrivals:
                continue
            limit = min(arrivals) + SLACK_MIN
            for k, x in best_at.items():
                if x[1] <= limit:
                    count[k] += 1
                    where[k][(x[2], x[3])] += 1
    keep = [k for k, c in count.most_common(MAX_PATTERNS) if c >= 3]
    return [(l1, l2, *where[(l1, l2)].most_common(1)[0][0]) for l1, l2 in keep]


def sample_days(feed):
    """A Monday, a Friday and a Saturday (for Saturday night) inside the feed's dates."""
    start = datetime.strptime(min(s[1] for s in feed.services.values()), "%Y%m%d").date()
    start = max(start, date.today())
    days = {}
    for i in range(14):
        d = start + timedelta(days=i)
        days.setdefault(d.weekday(), d)
    return [days[0], days[4], days[5]]


def main(zip_path, out_path):
    feed = Feed(zip_path)
    days = sample_days(feed)

    stop_ids, service_ids = {}, {}
    sx = lambda s: stop_ids.setdefault(s, len(stop_ids))
    vx = lambda s: service_ids.setdefault(s, len(service_ids))

    out_direct, out_patterns, legs, leg_index = {}, {}, [], {}

    def leg(key, entries, with_stop):
        if key not in leg_index:
            rows_ = {(dep, ride, k, vx(svc), sx(extra[0]) if with_stop else -1)
                     for dep, ride, k, svc, *extra in entries}
            leg_index[key] = len(legs)
            legs.append(sorted(rows_))
        return leg_index[key]

    for a in CAMPUSES:
        for b in CAMPUSES:
            if a == b:
                continue
            direct, first, second = legs_for_pair(feed, a, b)
            out_direct[f"{a}>{b}"] = sorted({(line, dep, ride, k, vx(svc), sx(s)) for line, dep, ride, k, svc, s in direct},
                                            key=lambda t: (t[1], t[0]))
            pats = []
            for l1, l2, s1, s2 in choose_patterns(feed, direct, first, second, days):
                pats.append((l1, l2, sx(s1), sx(s2), walk_minutes(feed, s1, s2),
                             leg(("1", a, b, l1, s1), first[(l1, s1)], True),
                             leg(("2", a, b, l2, s2), [(*e, None) for e in second[(l2, s2)]], False)))
            out_patterns[f"{a}>{b}"] = pats

    svc_list = sorted(service_ids, key=service_ids.get)
    out = {
        "source": "https://gtfs.mot.gov.il/gtfsfiles/israel-public-transportation.zip",
        "generated": date.today().isoformat(),
        "valid": [min(feed.services[s][1] for s in svc_list), max(feed.services[s][2] for s in svc_list)],
        "campuses": {k: c["name"] for k, c in CAMPUSES.items()},
        "stops": [feed.stops[s][0] for s in sorted(stop_ids, key=stop_ids.get)],
        # service: [weekday bitmask (bit 0 = Sunday), start yyyymmdd, end yyyymmdd]
        "services": [list(feed.services[s]) for s in svc_list],
        # direct trip: [line, departure minute, ride minutes, distance km, service, stop]
        "direct": out_direct,
        # transfer route: [line 1, line 2, stop where bus 1 is left, stop where bus 2 is taken,
        #                  walk minutes, legs index of bus 1, legs index of bus 2]
        "transfers": out_patterns,
        # leg: list of [departure minute, ride minutes, distance km, service, boarding stop or -1]
        "legs": legs,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(stop_ids)} stops, {len(svc_list)} services, {len(legs)} legs -> {out_path}")
    for k in out_direct:
        print(f"  {k}: direct {sorted({t[0] for t in out_direct[k]})}, "
              f"transfers {len(out_patterns[k])}: {', '.join(p[0] + '+' + p[1] for p in out_patterns[k][:12])}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
