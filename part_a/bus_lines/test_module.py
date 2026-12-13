"""Tests for bus_lines.py - the Python binding of the Ex2 C code.

Expected results are computed in Python independently of the C code, so the
tests check the C functions instead of comparing C with itself.
"""
import ctypes
import pathlib
import random
import subprocess
import sys
from collections import Counter

import pytest

import bus_lines
from bus_lines import Line, SortType

SAMPLE = [
    Line("4a", 100, 20, 10),
    Line("7", 3, 20, 15),
    Line("abc", 1, 10, 1),
    Line("19", 500, 99, 50),
    Line("b2", 0, 45, 3),
]

KEY = {
    "name": lambda line: line.name.encode(),   # strcmp order = byte order
    "distance": lambda line: line.distance,
    "duration": lambda line: line.duration,
    "frequency": lambda line: line.frequency,
}


def keys(lines, mode):
    return [KEY[mode](line) for line in lines]


def random_lines(rng, count, unique_names=True):
    names = set()
    lines = []
    while len(lines) < count:
        name = "".join(rng.choice("abcxyz0123") for _ in range(rng.randint(1, 20)))
        if unique_names and name in names:
            continue
        names.add(name)
        # Small value ranges on purpose, so there are many equal keys.
        lines.append(Line(name, rng.randint(0, 20), rng.randint(10, 20), rng.randint(1, 5)))
    return lines


# ---------------------------------------------------------------------------
# Sorting
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mode", bus_lines.SORT_MODES)
def test_sort_lines_sorts_and_keeps_all_lines(mode):
    result = bus_lines.sort_lines(SAMPLE, mode)
    assert keys(result, mode) == sorted(keys(SAMPLE, mode))
    assert Counter(result) == Counter(SAMPLE)


def test_sort_by_name_exact_order():
    result = bus_lines.sort_lines(SAMPLE, "name")
    assert [line.name for line in result] == ["19", "4a", "7", "abc", "b2"]


def test_sort_by_distance_exact_order():
    result = bus_lines.sort_lines(SAMPLE, "distance")
    assert [line.distance for line in result] == [0, 1, 3, 100, 500]


def test_input_list_is_not_modified():
    original = list(SAMPLE)
    bus_lines.sort_lines(SAMPLE, "distance")
    assert SAMPLE == original


def test_tuples_are_accepted():
    result = bus_lines.sort_lines([("b", 2, 10, 1), ("a", 1, 10, 1)], "name")
    assert result == [Line("a", 1, 10, 1), Line("b", 2, 10, 1)]


@pytest.mark.parametrize("mode", bus_lines.SORT_MODES)
@pytest.mark.parametrize("case", ["empty", "one", "two", "sorted", "reversed", "all_equal"])
def test_edge_shapes(mode, case):
    base = sorted(SAMPLE, key=KEY[mode])
    lines = {
        "empty": [],
        "one": SAMPLE[:1],
        "two": SAMPLE[:2],
        "sorted": base,
        "reversed": base[::-1],
        "all_equal": [Line(f"n{i}", 5, 50, 5) for i in range(10)],
    }[case]
    result = bus_lines.sort_lines(lines, mode)
    assert keys(result, mode) == sorted(keys(lines, mode))
    assert Counter(result) == Counter(lines)


@pytest.mark.parametrize("mode", bus_lines.SORT_MODES)
def test_random_inputs(mode):
    rng = random.Random(2026)
    for _ in range(200):
        lines = random_lines(rng, rng.randint(0, 40))
        result = bus_lines.sort_lines(lines, mode)
        assert keys(result, mode) == sorted(keys(lines, mode))
        assert Counter(result) == Counter(lines)


def test_bubble_sort_is_stable():
    # Equal names (not allowed by Ex2, but possible through the API) keep their order,
    # because bus_bubble_sort only swaps when strcmp(...) > 0.
    lines = [Line("b", 1, 10, 1), Line("a", 2, 10, 1), Line("b", 3, 10, 1)]
    assert bus_lines.bubble_sort(lines) == [Line("a", 2, 10, 1), Line("b", 1, 10, 1), Line("b", 3, 10, 1)]


@pytest.mark.parametrize("sort_type", list(SortType))
def test_quick_sort_direct(sort_type):
    mode = sort_type.name.lower()
    result = bus_lines.quick_sort(SAMPLE, sort_type)
    assert keys(result, mode) == sorted(keys(SAMPLE, mode))
    assert bus_lines.quick_sort(SAMPLE, mode) == result   # str or enum both work


def test_sort_and_c_program_dispatch_agree():
    # sort_lines goes through main.c's sort_by_type; it must match calling the sorts directly.
    assert bus_lines.sort_lines(SAMPLE, "name") == bus_lines.bubble_sort(SAMPLE)
    for sort_type in SortType:
        assert bus_lines.sort_lines(SAMPLE, sort_type.name.lower()) == bus_lines.quick_sort(SAMPLE, sort_type)


def test_large_input():
    rng = random.Random(7)
    lines = random_lines(rng, 3000)
    for mode in bus_lines.SORT_MODES:
        result = bus_lines.sort_lines(lines, mode)
        assert keys(result, mode) == sorted(keys(lines, mode))


# ---------------------------------------------------------------------------
# partition and get_key
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("sort_type", list(SortType))
def test_partition_places_pivot(sort_type):
    mode = sort_type.name.lower()
    pivot_key = KEY[mode](SAMPLE[-1])          # partition uses the last element as pivot
    result, p = bus_lines.partition(SAMPLE, sort_type)
    assert KEY[mode](result[p]) == pivot_key
    assert all(KEY[mode](line) < pivot_key for line in result[:p])
    assert all(KEY[mode](line) >= pivot_key for line in result[p + 1:])
    assert Counter(result) == Counter(SAMPLE)


def test_get_key():
    line = Line("x", 11, 22, 33)
    assert bus_lines.get_key(line, SortType.DISTANCE) == 11
    assert bus_lines.get_key(line, SortType.DURATION) == 22
    assert bus_lines.get_key(line, SortType.FREQUENCY) == 33


# ---------------------------------------------------------------------------
# The Ex2 C test functions (test_bus_lines.c)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mode", bus_lines.SORT_MODES)
def test_c_is_sorted(mode):
    assert bus_lines.is_sorted(bus_lines.sort_lines(SAMPLE, mode), mode)
    unsorted = sorted(SAMPLE, key=KEY[mode], reverse=True)
    assert not bus_lines.is_sorted(unsorted, mode)


def test_c_is_equal():
    assert bus_lines.is_equal(bus_lines.sort_lines(SAMPLE, "distance"), SAMPLE)
    renamed = [SAMPLE[0]._replace(name="zzz")] + SAMPLE[1:]
    assert not bus_lines.is_equal(renamed, SAMPLE)
    assert not bus_lines.is_equal(SAMPLE[:-1], SAMPLE)


def test_c_is_equal_ignores_duplicates_known_limitation():
    # Documents a limitation of the C is_equal (see CODE_REVIEW.md): it only checks that
    # every original name appears somewhere, not how many times. This is fine under the
    # Ex2 assumption that names are unique, but [a, b, b] is reported equal to [a, a, b].
    a, b = Line("a", 1, 10, 1), Line("b", 1, 10, 1)
    assert bus_lines.is_equal([a, b, b], [a, a, b])


def test_run_c_tests_prints_8_passed(capfd):
    assert bus_lines.run_c_tests(SAMPLE)
    out = capfd.readouterr().out.splitlines()
    expected = []
    for number, field in ((1, "distance"), (3, "duration"), (5, "frequency"), (7, "name")):
        expected += [f"TEST {number} PASSED: Sorted by {field}",
                     f"TEST {number + 1} PASSED: Same lines after sorting by {field}"]
    assert out == expected


# The tests below were added after mutation testing (tools/mutate.py in the project
# root): each one catches a small change to the C code that every other test missed.

def _c_array(lines):
    arr = bus_lines._to_c_array(lines)
    return arr, bus_lines._ptr(arr, 0), bus_lines._ptr(arr, len(arr) - 1)


def test_report_test_pair_prints_both_failures(capfd):
    # run_tests can only fail if a sort is broken, so its FAILED lines are tested directly.
    report = bus_lines._lib.report_test_pair
    report.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, bus_lines.BusLinePtr, bus_lines.BusLinePtr,
                       ctypes.c_int]
    report.restype = None
    lines, start, _ = _c_array(SAMPLE)
    renamed, other, _ = _c_array([SAMPLE[0]._replace(name="zzz")] + SAMPLE[1:])
    bus_lines._call_printing_c(report, 3, 0, b"duration", start, other, len(SAMPLE))
    bus_lines._call_printing_c(report, 5, 1, b"frequency", start, start, len(SAMPLE))
    assert capfd.readouterr().out.splitlines() == [
        "TEST 3 FAILED: Not sorted by duration",
        "TEST 4 FAILED: Lines changed after sorting by duration",
        "TEST 5 PASSED: Sorted by frequency",
        "TEST 6 PASSED: Same lines after sorting by frequency",
    ]


def test_run_tests_sorts_the_whole_array(capfd):
    # The self-test must cover every line: its last sort (by name) leaves the caller's
    # array sorted, with all the lines still in it.
    lines = random_lines(random.Random(5), 30)
    arr, start, _ = _c_array(lines)
    assert bus_lines._call_printing_c(bus_lines._c_run_tests, start, len(lines))
    capfd.readouterr()
    assert bus_lines._from_c_array(arr) == sorted(lines, key=KEY["name"])


def test_c_is_sorted_by_name_edge_cases():
    a, b = Line("a", 1, 10, 1), Line("b", 1, 10, 1)
    assert bus_lines.is_sorted([a, a], "name")          # equal names are in order
    assert not bus_lines.is_sorted([b, a], "name")      # strcmp("b", "a") is exactly 1


def test_c_is_equal_when_the_sorted_array_is_longer():
    assert not bus_lines.is_equal(SAMPLE, SAMPLE[:-1])


def test_partition_of_an_empty_range_changes_nothing():
    # start > end: bus_quick_sort never asks for this, but partition must not swap anything.
    arr, start, _ = _c_array(SAMPLE)
    second = bus_lines._ptr(arr, 1)
    result = bus_lines._c_partition(second, start, SortType.DURATION)
    assert ctypes.addressof(result.contents) == ctypes.addressof(second.contents)
    assert bus_lines._from_c_array(arr) == SAMPLE


@pytest.mark.skipif(open("/proc/sys/vm/overcommit_memory").read().strip() == "1",
                    reason="with overcommit_memory=1 a huge malloc does not fail")
def test_run_tests_reports_a_failed_malloc():
    # INT_MAX lines need about 77 GB, so the malloc inside run_tests fails and it must
    # return false before touching anything. In a child process, in case it crashes.
    code = ("import bus_lines; arr = bus_lines._to_c_array(" + repr([tuple(x) for x in SAMPLE]) + "); "
            "print(bus_lines._c_run_tests(bus_lines._ptr(arr, 0), 2**31 - 1))")
    run = subprocess.run([sys.executable, "-c", code], cwd=pathlib.Path(__file__).parent,
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0 and run.stdout.strip() == "False", run.stderr


# ---------------------------------------------------------------------------
# Input validation (C is_valid_line_info / is_valid_line_name from main.c)
# ---------------------------------------------------------------------------

ERR_NAME = "Error: bus name should be 1-20 chars, only digits and small chars\n"
ERR_DISTANCE = "Error: distance should be an integer between 0 and 1000 (includes)\n"
ERR_DURATION = "Error: duration should be an integer between 10 and 100 (includes)\n"
ERR_FREQUENCY = "Error: frequency should be an integer between 1 and 50 (includes)\n"


@pytest.mark.parametrize("line", [
    Line("4a", 100, 20, 10),
    Line("a" * 20, 0, 10, 1),        # all lower bounds, 20-char name
    Line("0123456789", 1000, 100, 50),  # all upper bounds
])
def test_valid_lines(line, capfd):
    assert bus_lines.is_valid_line(line)
    assert capfd.readouterr().out == ""


@pytest.mark.parametrize("line, message", [
    (Line("19A", 2, 30, 4), ERR_NAME),
    (Line("a b", 2, 30, 4), ERR_NAME),
    (Line("", 2, 30, 4), ERR_NAME),
    (Line("a" * 21, 2, 30, 4), ERR_NAME),
    (Line("a", -1, 30, 4), ERR_DISTANCE),
    (Line("a", 1001, 30, 4), ERR_DISTANCE),
    (Line("a", 5, 9, 4), ERR_DURATION),
    (Line("a", 5, 101, 4), ERR_DURATION),
    (Line("a", 5, 30, 0), ERR_FREQUENCY),
    (Line("a", 5, 30, 51), ERR_FREQUENCY),
    (Line("19A", 5, 1001, 20), ERR_NAME),   # several errors -> only the first one
])
def test_invalid_lines_print_c_error(line, message, capfd):
    assert not bus_lines.is_valid_line(line)
    assert capfd.readouterr().out == message


@pytest.mark.parametrize("name, expected", [
    ("a", True), ("z9", True), ("a" * 20, True),
    ("", False), ("a" * 21, False), ("A", False), ("a-b", False), ("a\0b", False),
])
def test_is_valid_line_name(name, expected):
    assert bus_lines.is_valid_line_name(name) is expected


# ---------------------------------------------------------------------------
# Safety of the Python <-> C boundary
# ---------------------------------------------------------------------------

def test_name_without_room_for_nul_is_rejected():
    # 21 bytes would fill char name[21] with no '\0'; strcmp would then read past the name.
    with pytest.raises(ValueError):
        bus_lines.sort_lines([Line("a" * 21, 1, 10, 1)], "name")


def test_name_with_nul_is_rejected():
    with pytest.raises(ValueError):
        bus_lines.sort_lines([Line("a\0b", 1, 10, 1)], "name")


def test_multibyte_name_counts_bytes():
    # "א" is 2 bytes in UTF-8, so 11 of them (22 bytes) do not fit even though len() is 11.
    with pytest.raises(ValueError):
        bus_lines.sort_lines([Line("א" * 11, 1, 10, 1)], "name")


@pytest.mark.parametrize("bad", [2**31, -(2**31) - 1, 10**20])
def test_int_overflow_is_rejected(bad):
    with pytest.raises(ValueError):
        bus_lines.sort_lines([Line("a", bad, 10, 1)], "distance")


@pytest.mark.parametrize("bad", [1.5, "3", None, True])
def test_non_int_fields_are_rejected(bad):
    with pytest.raises(TypeError):
        bus_lines.sort_lines([Line("a", bad, 10, 1)], "distance")


@pytest.mark.parametrize("bad", [123, None, b"abc"])
def test_non_str_name_is_rejected(bad):
    with pytest.raises(TypeError):
        bus_lines.sort_lines([Line(bad, 1, 10, 1)], "name")


@pytest.mark.parametrize("item", [("a", 1, 10), ["a", 1, 10, 1], "a,1,10,1"])
def test_wrong_shape_is_rejected(item):
    with pytest.raises(TypeError):
        bus_lines.sort_lines([item], "name")


@pytest.mark.parametrize("mode", ["", "Name", "test", "speed"])
def test_unknown_mode_is_rejected(mode):
    with pytest.raises(ValueError):
        bus_lines.sort_lines(SAMPLE, mode)


def test_extreme_c_int_values_sort_correctly():
    lines = [Line("a", 2**31 - 1, 10, 1), Line("b", -(2**31), 10, 1), Line("c", 0, 10, 1)]
    result = bus_lines.sort_lines(lines, "distance")
    assert [line.distance for line in result] == [-(2**31), 0, 2**31 - 1]
