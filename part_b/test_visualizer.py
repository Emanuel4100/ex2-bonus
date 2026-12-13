"""Tests for the pointer visualization (step B.8).

They check that what is drawn is consistent and actually matches the C code:
  - addresses are consistent: cell k is always at base + k * sizeof(BusLine),
    in every table of the run, both with example and with real addresses;
  - every pointer marker (^) sits where the algorithm says it must;
  - bubble sort: n(n-1)/2 comparisons, and exactly one swap per inversion;
  - quick sort: the final order equals bus_quick_sort run through part A's binding;
  - a deliberately wrong replay is caught (MISMATCH, exit code 2);
  - AddressSanitizer/UBSan report nothing.
"""
import random
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "part_a" / "bus_lines"))
import bus_lines  # noqa: E402  (part A binding, used as an independent reference)

VIS = str(HERE / "visualize_sorts")
VIS_BUGGY = str(HERE / "visualize_sorts_buggy")
VIS_ASAN = str(HERE / "visualize_sorts_asan")

SIZEOF_BUSLINE = 36
FAKE_BASE = 0x1000
LABEL_END = 2 + 16          # "  " + label column
KEYS = ["distance", "duration", "frequency"]
TABLE_LABELS = {"index", "name", "segment", "already final", "start", "end", "start + j",
                "start + j + 1", "end / pivot", "low", "curr", "returned pivot", *KEYS}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def run(binary, args, lines=None):
    stdin = None
    if lines is not None:
        args = args + ["-"]
        stdin = "".join(f"{n},{d},{u},{f}\n" for n, d, u, f in lines).encode()
    result = subprocess.run([binary] + args, input=stdin, capture_output=True, timeout=30)
    return result.returncode, result.stdout.decode(), result.stderr.decode()


def tables(output):
    """Parse every drawn table: {"addresses": [...], "rows": {label: [cells]}, "markers": {label: index}}."""
    lines = output.splitlines()
    found = []
    for i, line in enumerate(lines):
        if not line.startswith("  address "):
            continue
        index_row = lines[i + 1]
        starts = [m.start() for m in re.finditer(r"\[\d+\]", index_row)]
        addresses = [int(a, 16) for a in line[LABEL_END:].split()]
        table = {"addresses": addresses, "rows": {}, "markers": {}, "header_line": i}
        for row in lines[i + 2:]:
            label = row[2:LABEL_END].strip()
            if not row.startswith("  ") or label not in TABLE_LABELS:
                break
            body = row[LABEL_END:]
            if "^" in body:
                pos = LABEL_END + body.index("^")
                table["markers"][label] = starts.index(pos)
            elif "outside the array" in body:
                table["markers"][label] = None
            else:
                cells = [row[s:(starts[k + 1] if k + 1 < len(starts) else None)].strip()
                         for k, s in enumerate(starts)]
                table["rows"][label] = cells
        found.append(table)
    return found


def result_lines(output):
    after = output.split("Sorted result:\n", 1)[1]
    rows = []
    for line in after.splitlines():
        if not line.startswith("  "):
            break
        name, d, u, f = line.strip().split(",")
        rows.append((name, int(d), int(u), int(f)))
    return rows


def inversions(names):
    raw = [n.encode() for n in names]
    return sum(1 for a in range(len(raw)) for b in range(a + 1, len(raw)) if raw[a] > raw[b])


def random_lines(rng, count, unique=True):
    lines, names = [], set()
    while len(lines) < count:
        name = "".join(rng.choice("abcXYZ019") for _ in range(rng.randint(1, 8)))
        if unique and name in names:
            continue
        names.add(name)
        lines.append((name, rng.randint(0, 9), rng.randint(10, 15), rng.randint(1, 4)))
    return lines


def check_addresses(output, n, real=False):
    found = tables(output)
    assert found, "no tables drawn"
    first = found[0]["addresses"]
    assert len(first) == n
    if not real:
        assert first == [FAKE_BASE + SIZEOF_BUSLINE * k for k in range(n)]
    assert all(b - a == SIZEOF_BUSLINE for a, b in zip(first, first[1:]))
    for table in found:
        assert table["addresses"] == first      # the array never moves in memory
    return found


# ---------------------------------------------------------------------------
# Bubble sort
# ---------------------------------------------------------------------------

def check_bubble_run(lines, binary=VIS):
    code, out, err = run(binary, ["bubble"], lines)
    assert code == 0 and err == ""
    assert "RESULT: every step above was taken from your bus_bubble_sort" in out
    n = len(lines)
    found = check_addresses(out, n)
    headers = re.findall(r"^i = (\d+), comparison #(\d+):  j = (\d+)", out, re.M)
    assert len(headers) == n * (n - 1) // 2
    step_tables = [t for t in found if "start + j" in t["markers"]]
    assert len(step_tables) == len(headers)
    for (i, _, j), table in zip(headers, step_tables):
        i, j = int(i), int(j)
        assert j < n - i - 1
        assert table["markers"]["start"] == 0
        assert table["markers"]["end"] == n - 1
        assert table["markers"]["start + j"] == j
        assert table["markers"]["start + j + 1"] == j + 1
    swaps = len(re.findall(r"^  swap_lines\(", out, re.M))
    assert swaps == inversions([l[0] for l in lines])
    assert f"Done: {len(headers)} comparisons, {swaps} swaps." in out
    expected = sorted(lines, key=lambda l: l[0].encode())   # bubble sort is stable
    assert result_lines(out) == expected


def test_bubble_demo():
    code, out, _ = run(VIS, ["bubble"])
    assert code == 0
    assert result_lines(out) == [("Alice", 20, 30, 10), ("Charlie", 30, 40, 15), ("Dan", 10, 20, 5)]
    assert 'strcmp("Dan", "Alice")' in out
    assert "after swap: [0x1000] Alice | [0x1024] Dan | [0x1048] Charlie" in out
    check_addresses(out, 3)


def test_bubble_pdf_example_steps():
    check_bubble_run([("Dan", 1, 10, 1), ("Alice", 1, 10, 1), ("Charlie", 1, 10, 1)])


@pytest.mark.parametrize("case", ["one", "sorted", "reversed", "equal_names"])
def test_bubble_shapes(case):
    lines = {
        "one": [("solo", 1, 10, 1)],
        "sorted": [("a", 1, 10, 1), ("b", 1, 10, 1), ("c", 1, 10, 1), ("d", 1, 10, 1)],
        "reversed": [("e", 1, 10, 1), ("d", 1, 10, 1), ("c", 1, 10, 1), ("b", 1, 10, 1), ("a", 1, 10, 1)],
        "equal_names": [("x", 3, 10, 1), ("x", 1, 10, 1), ("a", 2, 10, 1)],
    }[case]
    check_bubble_run(lines)


def test_bubble_random():
    rng = random.Random(11)
    for _ in range(60):
        check_bubble_run(random_lines(rng, rng.randint(1, 10), unique=rng.random() < 0.7))


# ---------------------------------------------------------------------------
# Quick sort
# ---------------------------------------------------------------------------

def check_quick_run(lines, key, binary=VIS):
    code, out, err = run(binary, ["quick", key], lines)
    assert code == 0 and err == ""
    assert "MISMATCH" not in out
    n = len(lines)
    found = check_addresses(out, n)
    for table in found:
        m = table["markers"]
        if "curr" in m:                       # a step inside partition
            segment = [k for k, c in enumerate(table["rows"]["segment"]) if c == "====="]
            lo, hi = segment[0], segment[-1]
            assert m["start"] == lo and m["end / pivot"] == hi
            assert lo <= m["low"] <= m["curr"] < hi
        elif "returned pivot" in m:           # end of a partition call
            assert m["start"] <= m["returned pivot"] <= m["end"]
    # The final order must equal YOUR bus_quick_sort, run independently through part A.
    expected = bus_lines.quick_sort(lines, key)
    assert result_lines(out) == [tuple(l) for l in expected]
    calls = int(re.search(r"Done: (\d+) partition calls", out).group(1))
    assert f"RESULT: all {calls} partition steps matched your partition()" in out
    return out


def test_quick_demo():
    out = check_quick_run(
        [("4a", 100, 20, 10), ("7", 3, 60, 15), ("abc", 1, 10, 1),
         ("19", 500, 99, 50), ("b2", 0, 45, 3), ("x9", 42, 30, 7)], "distance")
    code, demo_out, _ = run(VIS, ["quick", "distance"])
    assert code == 0 and demo_out == out


@pytest.mark.parametrize("key", KEYS)
@pytest.mark.parametrize("case", ["one", "two", "sorted", "reversed", "all_equal"])
def test_quick_shapes(key, case):
    lines = {
        "one": [("solo", 5, 50, 5)],
        "two": [("b", 9, 19, 9), ("a", 1, 11, 1)],
        "sorted": [(f"s{k}", k, 10 + k, 1 + k) for k in range(6)],
        "reversed": [(f"r{k}", 6 - k, 16 - k, 7 - k) for k in range(6)],
        "all_equal": [(f"e{k}", 5, 50, 5) for k in range(6)],
    }[case]
    check_quick_run(lines, key)


@pytest.mark.parametrize("key", KEYS)
def test_quick_random(key):
    rng = random.Random(KEYS.index(key))
    for _ in range(40):
        check_quick_run(random_lines(rng, rng.randint(1, 12)), key)


# ---------------------------------------------------------------------------
# The visualizer really checks itself against the C code
# ---------------------------------------------------------------------------

def test_wrong_replay_is_detected():
    # visualize_sorts_buggy replays partition with <= instead of <. With a key equal
    # to the pivot, that disagrees with the real partition() and must be reported.
    code, out, _ = run(VIS_BUGGY, ["quick", "distance"], [("a", 5, 10, 1), ("b", 7, 10, 1), ("c", 5, 10, 1)])
    assert code == 2
    assert "MISMATCH with your partition()" in out
    assert "RESULT: MISMATCH" in out


def test_real_addresses_are_consistent():
    lines = [("c", 3, 10, 1), ("a", 1, 10, 1), ("b", 2, 10, 1)]
    for args in (["bubble", "--real"], ["quick", "distance", "--real"]):
        code, out, _ = run(VIS, args, lines)
        assert code == 0
        found = check_addresses(out, 3, real=True)
        assert found[0]["addresses"][0] != FAKE_BASE


@pytest.mark.parametrize("args", [["bubble"], ["quick", "distance"], ["quick", "duration"],
                                  ["quick", "frequency"]])
def test_sanitizers_clean(args):
    rng = random.Random(5)
    for _ in range(15):
        lines = random_lines(rng, rng.randint(1, 16))
        code, out, err = run(VIS_ASAN, args, lines)
        assert code == 0, err
        assert err == ""


# ---------------------------------------------------------------------------
# Bad input and usage
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("args", [[], ["sort"], ["quick"], ["quick", "name"], ["bubble", "--fast"],
                                  ["quick", "distance", "extra"]])
def test_usage(args):
    code, out, _ = run(VIS, args)
    assert code == 1 and out.startswith("Usage: ")


@pytest.mark.parametrize("stdin, message", [
    (b"", "no lines given"),
    (b"\n\n", "no lines given"),
    (b"a,1,10\n", "should be <name>"),
    (b"a,1,10,1,junk\n", "should be <name>"),
    (b"a,x,10,1\n", "should be <name>"),
    (b"aaaaaaaaaaaaaaaaaaaaa,1,10,1\n", "should be <name>"),
    (b"a" * 200 + b",1,10,1\n", "longer than"),
    ("".join(f"n{k},1,10,1\n" for k in range(17)).encode(), "at most 16 lines"),
])
def test_bad_input(stdin, message):
    for args in (["bubble", "-"], ["quick", "distance", "-"]):
        result = subprocess.run([VIS] + args, input=stdin, capture_output=True, timeout=30)
        assert result.returncode == 1
        assert message in result.stdout.decode()
