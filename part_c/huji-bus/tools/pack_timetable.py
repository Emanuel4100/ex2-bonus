#!/usr/bin/env python3
"""Pack the timetable in data/trips.json into data/timetable.bin: one array of int32
that the route search in c/routes.c reads directly. The layout is described in
c/routes.h; this is the only program that writes it.

Usage:
    python3 tools/pack_timetable.py data/trips.json data/timetable.bin
"""
import json
import re
import struct
import sys

MAGIC = 0x54544248  # "HBTT"
VERSION = 1
HEADER = 10


def line_key(name):
    """Timetable sign order: by the number, then by the name ("19" before "19א")."""
    m = re.match(r"\d+", name)
    if not m:
        raise SystemExit(f"line {name!r} has no number")
    return (int(m.group()), name)


def ymd(s):
    return int(s)


def pack(data):
    campus_ids = {k: i for i, k in enumerate(data["campuses"])}
    services = [(mask, ymd(start), ymd(end)) for mask, start, end in data["services"]]

    legs = [list(rows) for rows in data["legs"]]  # rows: dep, ride, km, service, stop
    pairs, direct, transfers = [], [], []
    for pair, rows in data["direct"].items():
        a, b = pair.split(">")
        first_row = {}
        by_line = {}
        for i, (line, dep, ride, km, svc, stop) in enumerate(rows):
            first_row.setdefault(line, i)
            by_line.setdefault(line, []).append([dep, ride, km, svc, stop])
        d0 = len(direct)
        for line in sorted(by_line, key=line_key):
            direct.append((first_row[line], len(legs)))
            legs.append(by_line[line])
        t0 = len(transfers)
        pats = data["transfers"].get(pair, [])
        order = sorted(range(len(pats)), key=lambda i: (line_key(pats[i][0]), line_key(pats[i][1])))
        for i in order:
            l1, l2, s1, s2, walk, leg1, leg2 = pats[i]
            transfers.append((i, leg1, leg2, walk))
        pairs.append((campus_ids[a], campus_ids[b], d0, len(direct) - d0, t0, len(transfers) - t0))
    # A pair with transfers but no direct line still needs its row.
    for pair, pats in data["transfers"].items():
        if pair not in data["direct"] and pats:
            raise SystemExit(f"pair {pair} has transfers but no direct rows; add it to the packer")

    row_ints, leg_ints = [], []
    for rows in legs:  # in time order already (tools/extract_gtfs.py); c/routes.c checks it
        leg_ints += [len(row_ints) // 5, len(rows)]
        for dep, ride, km, svc, stop in rows:
            row_ints += [dep, ride, round(km * 10), svc, stop]

    body = ([v for s in services for v in s] + leg_ints + row_ints
            + [v for p in pairs for v in p] + [v for d in direct for v in d] + [v for t in transfers for v in t])
    total = HEADER + len(body)
    header = [MAGIC, VERSION, len(services), len(legs), len(row_ints) // 5, len(pairs),
              len(direct), len(transfers), len(data["stops"]), total]
    return header + body


def main(src, dst):
    with open(src, encoding="utf-8") as f:
        ints = pack(json.load(f))
    with open(dst, "wb") as f:
        f.write(struct.pack(f"<{len(ints)}i", *ints))
    print(f"{dst}: {len(ints)} ints, {4 * len(ints)} bytes")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
