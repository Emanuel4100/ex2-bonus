#!/usr/bin/env python3
"""Extract the bus trips between the Hebrew University campuses from the
Israeli Ministry of Transport GTFS feed, into a small JSON file for the site.

Usage:
    python3 tools/extract_gtfs.py path/to/israel-public-transportation.zip data/trips.json

The feed is ~140MB and covers about 30 days ahead:
    https://gtfs.mot.gov.il/gtfsfiles/israel-public-transportation.zip
"""
import csv
import io
import json
import math
import sys
import zipfile
from collections import defaultdict
from datetime import date

# Campus centers, and how far a stop may be from the center to count as "the campus station".
CAMPUSES = {
    "givat": {"name": "גבעת רם", "lat": 31.7767, "lon": 35.1975},
    "scopus": {"name": "הר הצופים", "lat": 31.7943, "lon": 35.2420},
    "ein": {"name": "עין כרם", "lat": 31.7650, "lon": 35.1490},
}
RADIUS_M = 400
BUS = "3"  # GTFS route_type for buses (light rail is 0 and is left out)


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


def main(zip_path, out_path):
    zf = zipfile.ZipFile(zip_path)

    campus_of, stops = {}, {}
    for r in rows(zf, "stops.txt"):
        lat, lon = float(r["stop_lat"]), float(r["stop_lon"])
        for key, c in CAMPUSES.items():
            if meters(c["lat"], c["lon"], lat, lon) <= RADIUS_M:
                campus_of[r["stop_id"]] = key
                stops[r["stop_id"]] = {"name": r["stop_name"], "lat": lat, "lon": lon}

    routes = {r["route_id"]: r for r in rows(zf, "routes.txt") if r["route_type"] == BUS}

    services = {}
    for r in rows(zf, "calendar.txt"):
        mask = sum(1 << i for i, d in enumerate(
            ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]) if r[d] == "1")
        services[r["service_id"]] = (mask, r["start_date"], r["end_date"])

    trips = {}
    for r in rows(zf, "trips.txt"):
        if r["route_id"] in routes and r["service_id"] in services:
            trips[r["trip_id"]] = (routes[r["route_id"]]["route_short_name"], r["service_id"])

    # Only the stop_times rows at campus stops are needed (the file is ~500MB).
    visits = defaultdict(list)
    for r in rows(zf, "stop_times.txt"):
        sid = r["stop_id"]
        if sid in campus_of and r["trip_id"] in trips:
            dist = r.get("shape_dist_traveled") or ""
            visits[r["trip_id"]].append((
                int(r["stop_sequence"]), sid, minutes(r["arrival_time"]),
                minutes(r["departure_time"]), int(float(dist)) if dist else None))

    stop_ids = sorted({s for v in visits.values() for _, s, *_ in v})
    stop_index = {s: i for i, s in enumerate(stop_ids)}
    service_ids = sorted({trips[t][1] for t in visits})
    service_index = {s: i for i, s in enumerate(service_ids)}

    pairs = defaultdict(set)
    for trip_id, v in visits.items():
        v.sort()
        line, service = trips[trip_id]
        for a in CAMPUSES:
            for b in CAMPUSES:
                if a == b:
                    continue
                # First time the bus reaches campus b, then the last campus-a stop before it.
                arr = next((x for x in v if campus_of[x[1]] == b), None)
                if arr is None:
                    continue
                dep = None
                for x in v:
                    if x[0] >= arr[0]:
                        break
                    if campus_of[x[1]] == a:
                        dep = x
                if dep is None:
                    continue
                ride = arr[2] - dep[3]
                if ride <= 0:
                    continue
                dist_km = round((arr[4] - dep[4]) / 1000) if arr[4] is not None and dep[4] is not None else 0
                pairs[f"{a}>{b}"].add((line, dep[3], ride, dist_km, service_index[service], stop_index[dep[1]]))

    out = {
        "source": "https://gtfs.mot.gov.il/gtfsfiles/israel-public-transportation.zip",
        "generated": date.today().isoformat(),
        "valid": [min(services[s][1] for s in service_ids), max(services[s][2] for s in service_ids)],
        "campuses": {k: c["name"] for k, c in CAMPUSES.items()},
        "stops": [stops[s]["name"] for s in stop_ids],
        # service: [weekday bitmask (bit 0 = Sunday), start yyyymmdd, end yyyymmdd]
        "services": [list(services[s]) for s in service_ids],
        # trip: [line, departure minute, ride minutes, distance km, service index, stop index]
        "trips": {k: sorted(v, key=lambda t: (t[1], t[0])) for k, v in sorted(pairs.items())},
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    total = sum(len(v) for v in out["trips"].values())
    print(f"{len(stop_ids)} campus stops, {len(service_ids)} services, {total} trips -> {out_path}")
    for k, v in out["trips"].items():
        print(f"  {k}: {len(v)} trips, lines {sorted({t[0] for t in v})}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
