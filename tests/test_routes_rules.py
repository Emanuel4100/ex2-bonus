"""Every rule that hb_tt_load and hb_routes enforce, one at a time.

Each rule gets two tests on a small timetable built here: the value right at the
limit is accepted, and the value one step past it is rejected with the right error.
Mutation testing (tools/mutate.py in the project root) showed that the damaged
timetables of test_routes_native.py do not do this: a check that was off by one, or
missing, still let every test pass, because reading one section too far stays inside
the timetable buffer and AddressSanitizer cannot see it."""
import random
import struct
import subprocess

import pytest

from test_routes_native import (ERR_MAGIC, ERR_NOT_LOADED, ERR_ORDER, ERR_QUERY, ERR_RANGE, ERR_SIZE, ROOT, Native,
                                Wasm, timetable_ints)

MAGIC, VERSION, HEADER = 0x54544248, 1, 10
MAX_INTS, MAX_SERVICES, MAX_LEG_ROWS, MAX_PAIR_ROUTES, MAX_OUT = 1 << 18, 4096, 4096, 256, 64
MONDAY = (20261214, 1, 20261213, 0)


def tiny():
    """Two campuses, one direct line (leg 0) and one transfer (leg 0, walk 5 minutes, then leg 1)."""
    return {
        "services": [[0b1111111, 20260101, 20271231], [0b0000010, 20261201, 20261231]],
        "legs": [[0, 2], [2, 2]],
        # dep, ride, km10, service, stop
        "rows": [[480, 20, 55, 0, 0], [500, 20, 55, 1, 1], [508, 10, 30, 0, -1], [530, 10, 30, 0, 1]],
        "pairs": [[0, 1, 0, 1, 0, 1]],
        "direct": [[7, 0]],
        "transfers": [[3, 0, 1, 5]],
        "stops": 2,
    }


def pack(t, **header):
    """The ints of a timetable; header=... overrides a header field after packing."""
    sections = [t["services"], t["legs"], t["rows"], t["pairs"], t["direct"], t["transfers"]]
    body = [v for section in sections for entry in section for v in entry]
    ints = [MAGIC, VERSION] + [len(s) for s in sections] + [t["stops"], HEADER + len(body)] + body
    names = ["magic", "version", "services", "legs", "rows", "pairs", "direct", "transfers", "stops", "total"]
    for name, value in header.items():
        ints[names.index(name)] = value
    return ints


@pytest.fixture(scope="module")
def lib():
    native = Native()
    yield native
    assert native.load(timetable_ints()) == 0  # leave the real timetable loaded for the other tests


def changed(edit):
    t = tiny()
    edit(t)
    return t


def set_(path, value):
    """An edit that sets t[section][i][j] (or t[key]) to value."""
    def edit(t):
        target = t
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
    return edit


def test_the_tiny_timetable_loads_and_finds_both_routes(lib):
    assert lib.load(pack(tiny())) == 0
    n, routes = lib.routes(0, 1, *MONDAY, 470, 16)
    assert n == 2
    # kind, ref, dep, arr, ride1, xfer, dep2, ride2, km10, stop, next
    assert routes[0] == (0, 7, 480, 500, 20, 0, -1, 0, 55, 0, 500)
    # off bus 1 at 500, walk 5 and 3 minutes to change: the bus 2 at 508 is just in time
    assert routes[1] == (1, 3, 480, 518, 20, 8, 508, 10, 85, 0, 500)
    # on Tuesday service 1 does not run, so the 500 is gone
    n, routes = lib.routes(0, 1, 20261215, 2, 20261214, 1, 470, 16)
    assert [r[10] for r in routes] == [-1, -1]


# ---------------------------------------------------------------- sizes and header

def test_header_only_is_a_valid_empty_timetable(lib):
    empty = {"services": [], "legs": [], "rows": [], "pairs": [], "direct": [], "transfers": [], "stops": 0}
    assert lib.load(pack(empty)) == 0
    assert lib.routes(0, 1, *MONDAY, 480, 16)[0] == ERR_QUERY  # no such pair


def test_size_limits(lib):
    ints = pack(tiny())
    assert lib.load(ints) == 0
    assert lib.load(ints, n=HEADER - 1) == ERR_SIZE
    assert lib.load(ints, n=MAX_INTS + 1) == ERR_SIZE
    assert lib.load(pack(tiny(), total=len(ints) + 1)) == ERR_SIZE
    assert lib.load(ints + [0], n=len(ints) + 1) == ERR_SIZE   # the header says one int less
    # the header and the size agree, but the last int belongs to no section
    assert lib.load(pack(tiny(), total=len(ints) + 1) + [0]) == ERR_SIZE


def test_the_largest_timetable_that_fits(lib):
    # 1 service, then 13 legs whose rows fill the buffer exactly: 2*13 + 5*52421 = 262131
    rows, legs = [], []
    for k in range(13):
        count = MAX_LEG_ROWS if k < 12 else 52421 - 12 * MAX_LEG_ROWS
        legs.append([len(rows), count])
        rows += [[i * 2879 // (count - 1), 30, 10, 0, -1] for i in range(count)]
    t = {"services": [[127, 0, 99999999]], "legs": legs, "rows": rows, "pairs": [], "direct": [], "transfers": [],
         "stops": 0}
    ints = pack(t)
    assert len(ints) == MAX_INTS
    assert lib.load(ints) == 0


def test_magic_and_version(lib):
    assert lib.load(pack(tiny(), magic=MAGIC + 1)) == ERR_MAGIC
    assert lib.load(pack(tiny(), version=VERSION + 1)) == ERR_MAGIC


@pytest.mark.parametrize("field", ["services", "legs", "rows", "pairs", "direct", "transfers"])
def test_section_counts(lib, field):
    ints = pack(tiny())
    assert lib.load(pack(tiny(), **{field: -1})) == ERR_SIZE
    count = len(tiny()[field])
    assert lib.load(pack(tiny(), **{field: count + 1})) == ERR_SIZE  # one entry more than is there
    assert lib.load(ints) == 0


def test_number_of_services(lib):
    many = changed(lambda t: t.update(services=[[1, 0, 0]] * MAX_SERVICES))
    assert lib.load(pack(many)) == 0
    too_many = changed(lambda t: t.update(services=[[1, 0, 0]] * (MAX_SERVICES + 1)))
    assert lib.load(pack(too_many)) == ERR_SIZE


def test_number_of_stops(lib):
    assert lib.load(pack(changed(set_(["stops"], 1 << 20)))) == 0
    assert lib.load(pack(changed(set_(["stops"], (1 << 20) + 1)))) == ERR_SIZE
    assert lib.load(pack(changed(set_(["stops"], -1)))) == ERR_SIZE


# ---------------------------------------------------------------- values

# (section, field, lowest allowed, highest allowed); the limits of the tiny timetable
RANGES = [
    ("services", 0, 0, 127),       # weekday mask
    ("rows", 0, 0, 2 * 1440 - 1),  # departure minute, until the end of the next day
    ("rows", 1, 0, 1440),          # ride
    ("rows", 2, 0, 100000),        # km * 10
    ("rows", 3, 0, 1),             # service index: two services
    ("rows", 4, -1, 1),            # stop index, or -1: two stops
    ("pairs", 0, 0, 15),           # from campus
    ("pairs", 1, 0, 15),           # to campus
    ("direct", 1, 0, 1),           # leg: two legs
    ("transfers", 1, 0, 1),        # first leg
    ("transfers", 2, 0, 1),        # second leg
    ("transfers", 3, 0, 60),       # walk
]


def in_order(t):
    """Keeps the rows of each leg in time order after a departure was changed."""
    for first, count in t["legs"]:
        t["rows"][first:first + count] = sorted(t["rows"][first:first + count], key=lambda r: (r[0], r[1]))


@pytest.mark.parametrize("section,field,low,high", RANGES)
def test_value_ranges(lib, section, field, low, high):
    for value, expected in ((low, 0), (high, 0), (low - 1, ERR_RANGE), (high + 1, ERR_RANGE)):
        t = changed(set_([section, 0, field], value))
        in_order(t)
        assert lib.load(pack(t)) == expected, (section, field, value)


def test_references_may_not_be_negative(lib):
    for section in ("direct", "transfers"):
        assert lib.load(pack(changed(set_([section, 0, 0], 0)))) == 0
        assert lib.load(pack(changed(set_([section, 0, 0], -1)))) == ERR_RANGE


# ---------------------------------------------------------------- slices: [first, first + count)

def test_leg_slices(lib):
    assert lib.load(pack(changed(set_(["legs", 1], [2, 2])))) == 0   # ends exactly at the last row
    assert lib.load(pack(changed(set_(["legs", 1], [3, 1])))) == 0
    assert lib.load(pack(changed(set_(["legs", 1], [4, 0])))) == 0   # empty, right after the last row
    assert lib.load(pack(changed(set_(["legs", 1], [3, 2])))) == ERR_RANGE
    assert lib.load(pack(changed(set_(["legs", 1], [5, 0])))) == ERR_RANGE
    assert lib.load(pack(changed(set_(["legs", 1], [-1, 1])))) == ERR_RANGE
    assert lib.load(pack(changed(set_(["legs", 1], [2, -1])))) == ERR_RANGE


def test_rows_in_one_leg(lib):
    def leg_of(count):
        def edit(t):
            t["rows"] = [[480 + i // 8, 20, 55, 0, 0] for i in range(count)]
            t["legs"] = [[0, count], [0, 1]]
        return edit
    assert lib.load(pack(changed(leg_of(MAX_LEG_ROWS)))) == 0
    assert lib.load(pack(changed(leg_of(MAX_LEG_ROWS + 1)))) == ERR_RANGE


def test_pair_slices(lib):
    assert lib.load(pack(changed(set_(["pairs", 0], [0, 1, 1, 0, 1, 0])))) == 0  # empty, right at the end
    assert lib.load(pack(changed(set_(["pairs", 0], [0, 1, 0, 0, 0, 0])))) == 0
    assert lib.load(pack(changed(set_(["pairs", 0], [0, 1, 0, 2, 0, 1])))) == ERR_RANGE
    assert lib.load(pack(changed(set_(["pairs", 0], [0, 1, 0, 1, 0, 2])))) == ERR_RANGE
    assert lib.load(pack(changed(set_(["pairs", 0], [0, 1, 2, 0, 0, 1])))) == ERR_RANGE
    assert lib.load(pack(changed(set_(["pairs", 0], [0, 1, 0, 1, 2, 0])))) == ERR_RANGE
    assert lib.load(pack(changed(set_(["pairs", 0], [0, 1, -1, 1, 0, 1])))) == ERR_RANGE
    assert lib.load(pack(changed(set_(["pairs", 0], [0, 1, 0, 1, -1, 1])))) == ERR_RANGE


def test_routes_of_one_pair(lib):
    def pair_with(n_direct):
        def edit(t):
            t["direct"] = [[d, 0] for d in range(n_direct)]
            t["pairs"] = [[0, 1, 0, n_direct, 0, 1]]
        return edit
    assert lib.load(pack(changed(pair_with(MAX_PAIR_ROUTES - 1)))) == 0
    assert lib.load(pack(changed(pair_with(MAX_PAIR_ROUTES)))) == ERR_RANGE


# ---------------------------------------------------------------- order of the rows in a leg

def test_rows_of_a_leg_must_be_in_time_order(lib):
    same = changed(set_(["rows", 1], [480, 20, 55, 1, 1]))        # same minute, same ride: allowed
    assert lib.load(pack(same)) == 0
    longer = changed(set_(["rows", 1], [480, 25, 55, 1, 1]))      # same minute, longer ride: allowed
    assert lib.load(pack(longer)) == 0
    shorter = changed(set_(["rows", 1], [480, 15, 55, 1, 1]))     # same minute, shorter ride: not in order
    assert lib.load(pack(shorter)) == ERR_ORDER
    earlier = changed(set_(["rows", 1], [479, 20, 55, 1, 1]))     # leaves before the row above it
    assert lib.load(pack(earlier)) == ERR_ORDER
    # the order is checked inside each leg only: leg 1 may start before leg 0 ends
    assert lib.load(pack(changed(set_(["rows", 2], [400, 10, 30, 0, -1])))) == 0


# ---------------------------------------------------------------- queries

def test_query_limits(lib):
    assert lib.load(pack(tiny())) == 0
    ok = lambda *q: lib.routes(*q)[0] >= 0
    assert ok(0, 1, *MONDAY, 0, 1) and ok(0, 1, *MONDAY, 1439, MAX_OUT)
    assert lib.routes(0, 1, *MONDAY, -1, 16)[0] == ERR_QUERY
    assert lib.routes(0, 1, *MONDAY, 1440, 16)[0] == ERR_QUERY
    assert lib.routes(0, 1, *MONDAY, 480, 0)[0] == ERR_QUERY
    assert lib.routes(0, 1, *MONDAY, 480, MAX_OUT + 1)[0] == ERR_QUERY
    for wday, wday_before in ((0, 6), (6, 0)):
        assert ok(0, 1, 20261214, wday, 20261213, wday_before, 480, 16)
    for wday, wday_before in ((-1, 0), (7, 0), (1, -1), (1, 7)):
        assert lib.routes(0, 1, 20261214, wday, 20261213, wday_before, 480, 16)[0] == ERR_QUERY
    assert lib.routes(1, 0, *MONDAY, 480, 16)[0] == ERR_QUERY      # no such pair in this timetable


def test_a_failed_load_forgets_the_old_timetable(lib):
    assert lib.load(pack(tiny())) == 0
    assert lib.load(pack(tiny(), magic=0)) == ERR_MAGIC
    assert lib.routes(0, 1, *MONDAY, 480, 16)[0] == ERR_NOT_LOADED
    assert lib.load(pack(tiny())) == 0
    assert lib.routes(0, 1, *MONDAY, 480, 16)[0] == 2


# ---------------------------------------------------------------- found by mutation testing

def test_nothing_is_loaded_before_the_first_load():
    fresh = Wasm()  # a new instance, as when the page opens: no timetable yet
    assert fresh.routes(0, 1, *MONDAY, 480, 16)[0] == ERR_NOT_LOADED


def test_a_header_that_claims_more_than_the_buffer_holds(lib):
    # header and sections agree on MAX_INTS + 1 ints, one more than the buffer has room for
    t = {"services": [[127, 0, 0]], "legs": [], "rows": [], "pairs": [], "transfers": [], "stops": 0,
         "direct": [[0, 0]] * ((MAX_INTS + 1 - HEADER - 3) // 2)}
    ints = pack(t)
    assert len(ints) == MAX_INTS + 1
    assert lib.load(ints[:MAX_INTS], n=MAX_INTS + 1) == ERR_SIZE


def test_every_entry_is_checked_with_its_own_width(lib):
    # only the last direct line is wrong; a loop with the wrong step (1 or 3 ints
    # instead of 2) would not look at it
    assert lib.load(pack(changed(set_(["direct"], [[1, 0], [0, 1], [1, 1]])))) == 0
    assert lib.load(pack(changed(set_(["direct"], [[1, 0], [0, 1], [1, 99]])))) == ERR_RANGE  # its leg
    assert lib.load(pack(changed(set_(["direct"], [[1, 0], [0, 1], [-1, 1]])))) == ERR_RANGE  # its ref


def test_the_services_end_where_the_next_section_begins(lib):
    # no legs, so the first row comes right after the last service; its minute (480)
    # would be a wrong weekday mask if the check of the services read one too far
    t = changed(lambda t: t.update(legs=[], pairs=[[0, 1, 0, 0, 0, 0]], direct=[], transfers=[]))
    assert lib.load(pack(t)) == 0


def test_the_biggest_search_stays_inside_every_array(lib, tmp_path):
    """MAX_SERVICES services, and two legs of MAX_LEG_ROWS rows that run today and,
    after midnight, ran yesterday too: 2 * MAX_LEG_ROWS departures per leg, and all
    MAX_LEG_ROWS of yesterday's leave in the first 90 minutes, so a search at 00:00 has
    that many options. The build with AddressSanitizer stops at any access past an array."""
    def leg():  # minutes 1440..1529 (00:00..01:29 of the next day), rides 10..55
        return [[1440 + i // 46, 10 + i % 46, 5, MAX_SERVICES - 1, -1] for i in range(MAX_LEG_ROWS)]
    t = {"services": [[0, 0, 0]] * (MAX_SERVICES - 1) + [[127, 20260101, 20271231]],
         "legs": [[0, MAX_LEG_ROWS], [MAX_LEG_ROWS, MAX_LEG_ROWS]], "rows": leg() + leg(),
         "pairs": [[0, 1, 0, 1, 0, 1]], "direct": [[7, 0]], "transfers": [[3, 0, 1, 5]], "stops": 0}
    ints = pack(t)
    path = tmp_path / "biggest.bin"
    path.write_bytes(struct.pack(f"<{len(ints)}i", *ints))
    queries = [(0, 1, *MONDAY, 0, 16), (0, 1, *MONDAY, 1439, 16)]
    text = "".join(" ".join(map(str, q)) + "\n" for q in queries)
    run = subprocess.run([ROOT / "build" / "routes_check", path], input=text, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr[-3000:]
    assert lib.load(ints) == 0
    expected = []
    for q in queries:
        n, routes = lib.routes(*q)
        expected += [str(n)] + [" ".join(map(str, r)) for r in routes]
    assert run.stdout.split("\n")[:-1] == expected
    # at 00:00: yesterday's 00:00 bus, and the transfer to the 00:18 bus after a 5 minute walk
    assert lib.routes(*queries[0]) == (2, [(0, 7, 0, 10, 10, 0, -1, 0, 5, -1, 1),
                                           (1, 3, 0, 28, 10, 8, 18, 10, 10, -1, 1)])


def merge_timetable():
    """One line with today's trips at 00:30, 00:32, 00:34, 00:36, 00:38 and yesterday's
    after-midnight trips (minute 1440 and on) at 00:31, 00:33, 00:36, 00:38."""
    today, yesterday = 0, 1
    rows = [[30, 10, 1, today, -1], [32, 10, 2, today, -1], [34, 10, 3, today, -1], [36, 10, 4, today, -1],
            [38, 12, 5, today, -1], [1471, 10, 11, yesterday, -1], [1473, 10, 13, yesterday, -1],
            [1476, 10, 16, yesterday, -1], [1478, 9, 18, yesterday, -1]]
    return {"services": [[0b0000010, 20260101, 20271231], [0b0000001, 20260101, 20271231]],  # Monday, Sunday
            "legs": [[0, len(rows)]], "rows": rows, "pairs": [[0, 1, 0, 1, 0, 0]], "direct": [[7, 0]],
            "transfers": [], "stops": 0}


def test_todays_and_yesterdays_trips_are_merged_in_time_order(lib):
    t = merge_timetable()
    assert lib.load(pack(t)) == 0
    for now in range(25, 45):
        query = (0, 1, *MONDAY, now, 16)
        assert lib.routes(*query) == reference(t, *query), now
    def first(now):  # dep, km10 and next of the route
        r = lib.routes(0, 1, *MONDAY, now, 16)[1][0]
        return r[2], r[8], r[10]
    assert first(31) == (31, 11, 32)  # yesterday's 00:31, then today's 00:32
    assert first(35) == (36, 4, 38)   # two trips at 00:36 with the same ride: today's (km10 4) is shown


# ---------------------------------------------------------------- random small timetables vs a plain definition

HORIZON, SLACK, MIN_TRANSFER, MAX_WAIT = 90, 20, 3, 40


def reference(t, from_, to, ymd, wday, ymd_before, wday_before, now, limit):
    """What hb_routes should return, written the plain way: no merging, no binary search."""
    def running(day, weekday):
        return [mask >> weekday & 1 and start <= day <= end for mask, start, end in t["services"]]
    runs, ran_before = running(ymd, wday), running(ymd_before, wday_before)

    def todays(leg):
        first, count = t["legs"][leg]
        found = []
        for k, (dep, ride, km10, svc, stop) in enumerate(t["rows"][first:first + count]):
            if runs[svc]:
                found.append((dep, ride, 0, k, km10, stop))
            if ran_before[svc] and dep >= 1440:
                found.append((dep - 1440, ride, 1, k, km10, stop))  # yesterday's trip after midnight
        found.sort()
        out = []
        for dep, ride, _, _, km10, stop in found:  # the same minute and ride count once: the first one
            if not out or out[-1][:2] != (dep, ride):
                out.append((dep, ride, km10, stop))
        return out

    def best_of(options):  # earliest arrival; on a tie the later departure; then the first one
        if not options:
            return None
        best = options[0]
        for o in options[1:]:
            if o[1] < best[1] or (o[1] == best[1] and o[0] > best[0]):
                best = o
        later = [o[0] for o in options if o[0] > best[0]]
        return best + (min(later) if later else -1,)

    pair = next((p for p in t["pairs"] if p[0] == from_ and p[1] == to), None)
    if pair is None:
        return ERR_QUERY, []
    found = []
    for ref, leg in t["direct"][pair[2]:pair[2] + pair[3]]:
        options = [(d, d + r, r, 0, -1, 0, km, s) for d, r, km, s in todays(leg) if now <= d <= now + HORIZON]
        best = best_of(options)
        if best:
            found.append((0, ref) + best)
    for ref, leg1, leg2, walk in t["transfers"][pair[4]:pair[4] + pair[5]]:
        second = todays(leg2)
        options = []
        for d, r, km, s in todays(leg1):
            if not now <= d <= now + HORIZON:
                continue
            off = d + r
            ready = off + walk + MIN_TRANSFER
            catch = [b for b in second if ready <= b[0] <= ready + MAX_WAIT]
            if catch:
                b = min(catch, key=lambda b: b[0] + b[1])  # the first one with the earliest arrival
                options.append((d, b[0] + b[1], r, b[0] - off, b[0], b[1], km + b[2], s))
        best = best_of(options)
        if best:
            found.append((1, ref) + best)
    if not found:
        return 0, []
    fastest = min(r[3] for r in found)
    slack = SLACK
    while slack > 0 and sum(r[3] <= fastest + slack for r in found) > limit:
        slack -= 1
    kept = [r for r in found if r[3] <= fastest + slack][:limit]
    return len(kept), kept


def random_timetable(rng):
    """Small numbers on purpose, so that equal minutes and exact limits happen often."""
    services = [[rng.randrange(128) | rng.randrange(128), 20261210 + rng.randrange(5), 20261214 + rng.randrange(5)]
                for _ in range(3)]
    rows, legs = [], []
    for _ in range(rng.randint(2, 5)):
        # A leg mixes trips of the evening, of the morning and after midnight (minute 1440 and
        # on, which ran yesterday), as a real line does, so that today's and yesterday's
        # departures meet at the same minute. Some legs use 5-minute steps, for more ties.
        step = rng.choice([1, 5])
        leg = sorted([rng.choice([0, 400, 1430]) + step * rng.randrange(150 // step), 5 * rng.randrange(7),
                      rng.randrange(50), rng.randrange(3), rng.randrange(-1, 3)] for _ in range(rng.randrange(14)))
        legs.append([len(rows), len(leg)])
        rows += leg
    direct, transfers, pairs = [], [], []
    for a, b in ((0, 1), (1, 0), (0, 2)):
        d0, t0 = len(direct), len(transfers)
        direct += [[rng.randrange(100), rng.randrange(len(legs))] for _ in range(rng.randrange(3))]
        transfers += [[rng.randrange(100), rng.randrange(len(legs)), rng.randrange(len(legs)), rng.choice([0, 2, 5])]
                      for _ in range(rng.randrange(4))]
        pairs.append([a, b, d0, len(direct) - d0, t0, len(transfers) - t0])
    return {"services": services, "legs": legs, "rows": rows, "pairs": pairs, "direct": direct,
            "transfers": transfers, "stops": 3}


def test_random_small_timetables_match_the_plain_definition(lib):
    rng = random.Random(2026)
    routes = 0
    for _ in range(4000):
        t = random_timetable(rng)
        assert lib.load(pack(t)) == 0
        for _ in range(8):
            day = 13 + rng.randrange(4)
            from_, to = rng.choice([(0, 1), (1, 0), (0, 2), (0, 1), (1, 0), (0, 2), (2, 0)])  # (2, 0): no such pair
            query = (from_, to, 20261200 + day, rng.randrange(7),
                     20261200 + day - 1, rng.randrange(7), rng.choice([0, 5, 10, 400, 420, 450, 1430, 1439]),
                     rng.choice([1, 2, 3, 16]))
            assert lib.routes(*query) == reference(t, *query), (t, query)
            routes += max(lib.routes(*query)[0], 0)
    assert routes > 10000, routes  # the searches really found routes
