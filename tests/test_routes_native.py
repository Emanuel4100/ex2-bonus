"""The route search in c/routes.c: the WebAssembly build, the native build and the
build with AddressSanitizer + UndefinedBehaviorSanitizer must give the same routes,
and broken timetables must be rejected (or searched without reading past an array).
That the routes themselves are right is checked in tests/routes.test.mjs, against
the JavaScript version and against brute force."""
import ctypes
import importlib.util
import json
import pathlib
import random
import struct
import subprocess

import pytest
import wasmtime

ROOT = pathlib.Path(__file__).resolve().parent.parent
TIMETABLE = ROOT / "data" / "timetable.bin"
FIELDS = 11  # ints in HbRoute
ERR_SIZE, ERR_MAGIC, ERR_RANGE, ERR_ORDER, ERR_NOT_LOADED, ERR_QUERY = -1, -2, -3, -4, -5, -6
HEADER = 10


def timetable_ints():
    raw = TIMETABLE.read_bytes()
    return list(struct.unpack(f"<{len(raw) // 4}i", raw))


class Native:
    def __init__(self):
        self.lib = ctypes.CDLL(str(ROOT / "build" / "libroutes_native.so"))
        self.lib.hb_tt_buffer.restype = ctypes.POINTER(ctypes.c_int)
        self.lib.hb_routes_out.restype = ctypes.POINTER(ctypes.c_int)

    def load(self, ints, n=None):
        buf = self.lib.hb_tt_buffer()
        for i, v in enumerate(ints):
            buf[i] = v
        return self.lib.hb_tt_load(len(ints) if n is None else n)

    def routes(self, *query):
        n = self.lib.hb_routes(*query)
        out = self.lib.hb_routes_out()
        return n, [tuple(out[i * FIELDS + k] for k in range(FIELDS)) for i in range(max(n, 0))]


class Wasm:
    def __init__(self):
        store = wasmtime.Store()
        module = wasmtime.Module.from_file(store.engine, str(ROOT / "wasm" / "sort.wasm"))
        self.store, self.ex = store, wasmtime.Instance(store, module, []).exports(store)

    def call(self, name, *args):
        return self.ex[name](self.store, *args)

    def load(self, ints):
        self.ex["memory"].write(self.store, struct.pack(f"<{len(ints)}i", *ints), self.call("hb_tt_buffer"))
        return self.call("hb_tt_load", len(ints))

    def routes(self, *query):
        n = self.call("hb_routes", *query)
        base = self.call("hb_routes_out")
        raw = self.ex["memory"].read(self.store, base, base + max(n, 0) * FIELDS * 4)
        ints = struct.unpack(f"<{len(raw) // 4}i", raw)
        return n, [tuple(ints[i * FIELDS:(i + 1) * FIELDS]) for i in range(max(n, 0))]


@pytest.fixture(scope="module")
def good():
    return timetable_ints()


@pytest.fixture(scope="module")
def native(good):
    lib = Native()
    assert lib.load(good) == 0
    return lib


@pytest.fixture(scope="module")
def wasm(good):
    w = Wasm()
    assert w.load(good) == 0
    return w


def queries(seed, n):
    """Random searches: every pair (and some that do not exist), any day of the feed,
    any minute, any limit."""
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        day = rng.randint(13, 31)
        out.append((rng.randint(0, 2), rng.randint(0, 2), 20261200 + day, rng.randint(0, 6),
                    20261200 + day - 1, rng.randint(0, 6), rng.randint(0, 1439), rng.randint(1, 20)))
    return out


def test_timetable_bin_is_up_to_date(good):
    spec = importlib.util.spec_from_file_location("pack", ROOT / "tools" / "pack_timetable.py")
    pack = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pack)
    with open(ROOT / "data" / "trips.json", encoding="utf-8") as f:
        assert pack.pack(json.load(f)) == good


def test_wasm_and_native_find_the_same_routes(native, wasm):
    found = 0
    for q in queries(1, 3000):
        n, routes = native.routes(*q)
        assert wasm.routes(*q) == (n, routes), q
        found += max(n, 0)
    assert found > 5000


def test_sanitizer_build_finds_the_same_routes(native):
    qs = queries(2, 800)
    text = "".join(" ".join(map(str, q)) + "\n" for q in qs)
    run = subprocess.run([ROOT / "build" / "routes_check", TIMETABLE], input=text, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    lines = iter(run.stdout.splitlines())
    for q in qs:
        n, routes = native.routes(*q)
        assert int(next(lines)) == n, q
        assert [tuple(map(int, next(lines).split())) for _ in range(max(n, 0))] == routes, q


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_damaged_timetables_never_read_outside_memory(seed):
    run = subprocess.run([ROOT / "build" / "routes_check", TIMETABLE, "fuzz", str(seed), "5000"],
                         capture_output=True, text=True)
    assert run.returncode == 0, run.stderr[-2000:]
    accepted, rejected = map(int, run.stdout.split()[1:4:2])
    assert accepted > 100 and rejected > 100  # both paths were really exercised


def test_load_rejects_what_it_cannot_trust(good):
    lib = Native()  # the same library as the fixture's (ctypes loads it once)
    bad = list(good)
    bad[0] = 0
    assert lib.load(bad) == ERR_MAGIC
    assert lib.routes(0, 1, 20261214, 1, 20261213, 0, 480, 16)[0] == ERR_NOT_LOADED  # a failed load unloads
    assert lib.load(good, n=len(good) - 1) == ERR_SIZE           # the size in the header disagrees
    n_services, n_legs = good[2], good[3]
    rows = HEADER + 3 * n_services + 2 * n_legs
    bad = list(good)
    bad[rows + 3] = n_services                                     # service index one past the end
    assert lib.load(bad) == ERR_RANGE
    bad = list(good)
    bad[rows + 4] = good[8]                                        # stop index one past the end
    assert lib.load(bad) == ERR_RANGE
    first, count = good[HEADER + 3 * n_services], good[HEADER + 3 * n_services + 1]
    assert count >= 2
    bad = list(good)
    a, b = rows + 5 * first, rows + 5 * (first + 1)
    bad[a:a + 5], bad[b:b + 5] = good[b:b + 5], good[a:a + 5]
    if bad[a:a + 2] != bad[b:b + 2]:
        assert lib.load(bad) == ERR_ORDER                          # two rows of a leg swapped
    bad = list(good)
    bad[HEADER + 3 * n_services] = good[4]                         # a leg that starts past the last row
    assert lib.load(bad) == ERR_RANGE
    # after all that, the real timetable still loads, and bad queries are refused
    assert lib.load(good) == 0
    assert lib.routes(0, 0, 20261214, 1, 20261213, 0, 480, 16)[0] == ERR_QUERY
    assert lib.routes(0, 1, 20261214, 1, 20261213, 0, 1440, 16)[0] == ERR_QUERY
    assert lib.routes(0, 1, 20261214, 1, 20261213, 0, 480, 0)[0] == ERR_QUERY
