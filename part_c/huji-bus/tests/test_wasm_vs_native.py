"""The WebAssembly build must sort exactly like the native build of the same C file."""
import ctypes
import json
import pathlib
import random

import pytest
import wasmtime

ROOT = pathlib.Path(__file__).resolve().parent.parent
DISTANCE, DURATION, FREQUENCY = 0, 1, 2


class BusLine(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char * 21), ("distance", ctypes.c_int),
                ("duration", ctypes.c_int), ("frequency", ctypes.c_int)]


@pytest.fixture(scope="module")
def native():
    lib = ctypes.CDLL(str(ROOT / "build" / "libsort_native.so"))
    ptr = ctypes.POINTER(BusLine)
    lib.bus_quick_sort.argtypes = [ptr, ptr, ctypes.c_int]
    lib.bus_bubble_sort.argtypes = [ptr, ptr]
    lib.partition.argtypes = [ptr, ptr, ctypes.c_int]
    lib.partition.restype = ptr
    return lib


class Wasm:
    def __init__(self):
        store = wasmtime.Store()
        module = wasmtime.Module.from_file(store.engine, str(ROOT / "wasm" / "sort.wasm"))
        self.store, self.ex = store, wasmtime.Instance(store, module, []).exports(store)
        self.size = self.ex["hb_sizeof_busline"](store)

    def call(self, name, *args):
        return self.ex[name](self.store, *args)

    def write(self, lines):
        mem, base = self.ex["memory"], self.call("hb_lines")
        mem.write(self.store, b"".join(bytes(x) for x in lines), base)

    def read(self, n):
        mem, base = self.ex["memory"], self.call("hb_lines")
        raw = mem.read(self.store, base, base + n * self.size)
        return [BusLine.from_buffer_copy(raw[i * self.size:(i + 1) * self.size]) for i in range(n)]


@pytest.fixture(scope="module")
def wasm():
    return Wasm()


def as_tuples(lines):
    return [(x.name, x.distance, x.duration, x.frequency) for x in lines]


def random_lines(rng, n, spread):
    return [BusLine(f"{rng.randint(1, 999)}#{i}".encode(), rng.randint(0, spread),
                    rng.randint(0, spread), rng.randint(0, spread)) for i in range(n)]


def native_sort(native, lines, how):
    arr = (BusLine * len(lines))(*lines)
    if lines:
        first, last = ctypes.pointer(arr[0]), ctypes.pointer(arr[len(lines) - 1])
        if how == "bubble":
            native.bus_bubble_sort(first, last)
        else:
            native.bus_quick_sort(first, last, how)
    return as_tuples(arr)


def test_struct_layout_matches(wasm):
    assert wasm.size == ctypes.sizeof(BusLine) == 36


@pytest.mark.parametrize("how", [DISTANCE, DURATION, FREQUENCY, "bubble"])
@pytest.mark.parametrize("spread", [3, 100])  # 3 = many equal keys
def test_sorts_match_native(native, wasm, how, spread):
    rng = random.Random(f"{how}-{spread}")
    for n in list(range(0, 13)) + [30, 64]:
        lines = random_lines(rng, n, spread)
        wasm.write(lines)
        if how == "bubble":
            wasm.call("hb_bubble_sort", n)
        else:
            wasm.call("hb_quick_sort", n, how)
        assert as_tuples(wasm.read(n)) == native_sort(native, lines, how)


def test_partition_matches_native(native, wasm):
    rng = random.Random(7)
    for _ in range(300):
        n = rng.randint(2, 20)
        lines = random_lines(rng, n, rng.choice([2, 50]))
        s, e = sorted(rng.sample(range(n), 2))
        arr = (BusLine * n)(*lines)
        p = native.partition(ctypes.pointer(arr[s]), ctypes.pointer(arr[e]), DURATION)
        native_index = (ctypes.addressof(p.contents) - ctypes.addressof(arr)) // ctypes.sizeof(BusLine)
        wasm.write(lines)
        assert wasm.call("hb_partition", s, e, DURATION) == native_index
        assert as_tuples(wasm.read(n)) == as_tuples(arr)


def test_sorted_and_reversed_inputs(native, wasm):
    lines = [BusLine(f"{i}".encode(), i, i, i) for i in range(64)]
    for case in (lines, lines[::-1]):
        wasm.write(case)
        wasm.call("hb_quick_sort", len(case), DURATION)
        assert [x.duration for x in wasm.read(len(case))] == list(range(64))


def test_hebrew_names_survive(wasm):
    name = "19א#3".encode()
    wasm.write([BusLine(name, 1, 2, 3)])
    assert wasm.read(1)[0].name == name


def test_extracted_data_is_sane():
    data = json.loads((ROOT / "data" / "trips.json").read_text(encoding="utf-8"))
    assert set(data["campuses"]) == {"givat", "scopus", "ein"}
    assert len(data["direct"]) == 6  # every ordered pair of campuses has direct buses
    for pair, trips in data["direct"].items():
        a, b = pair.split(">")
        assert a != b and trips
        for line, dep, ride, km, svc, stop in trips:
            assert line and 0 <= dep < 30 * 60 and 0 < ride <= 120 and km >= 0
            assert 0 <= svc < len(data["services"]) and 0 <= stop < len(data["stops"])


def test_transfer_routes_are_sane():
    data = json.loads((ROOT / "data" / "trips.json").read_text(encoding="utf-8"))
    assert set(data["transfers"]) == set(data["direct"])
    for pair, routes in data["transfers"].items():
        assert routes, pair
        seen = set()
        for l1, l2, s1, s2, walk, leg1, leg2 in routes:
            assert l1 != l2 and (l1, l2) not in seen  # every pair of lines once
            seen.add((l1, l2))
            assert 0 <= s1 < len(data["stops"]) and 0 <= s2 < len(data["stops"])
            assert 0 <= walk <= 4 and (walk == 0) == (s1 == s2)  # at most 250 m on foot
            for dep, ride, km, svc, stop in data["legs"][leg1]:
                assert ride >= 3 and 0 <= svc < len(data["services"]) and 0 <= stop < len(data["stops"])
            for dep, ride, km, svc, stop in data["legs"][leg2]:
                assert ride >= 3 and stop == -1
