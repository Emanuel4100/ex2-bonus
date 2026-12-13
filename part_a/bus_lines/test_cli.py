"""End-to-end tests: the Python program (sort_lines.py) must behave exactly like
the original C program (./sort_lines) - same stdout, same exit code - for the same
arguments and input. Nothing is printed to stderr by either program.
"""
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
C_PROGRAM = [str(HERE / "sort_lines")]
PY_PROGRAM = [sys.executable, str(HERE / "sort_lines.py")]

VALID_INPUT = b"5\n4a,100,20,10\n7,3,20,15\nabc,1,10,1\n19,500,99,50\nb2,0,45,3\n"

INPUTS = {
    "valid": VALID_INPUT,
    "pdf_example": b"1\n19A,2,3,4\n68,5,1001,20\n7,3,20,15\n",
    "one_line": b"1\nx,5,50,5\n",
    "equal_keys": b"4\nd,5,50,5\nc,5,50,5\nb,5,50,5\na,5,50,5\n",
    "bad_count_then_good": b"0\n-3\nabc\n\n2\na,1,10,1\nb,2,11,2\n",
    "count_with_spaces_and_junk": b"  2xyz\na,1,10,1\nb,2,11,2\n",
    "every_field_error": (b"1\n,1,10,1\nab\nab,1\nab,1,10\nab,x,10,1\nA,1,10,1\n"
                          b"a,-1,10,1\na,1001,10,1\na,1,9,1\na,1,101,1\na,1,10,0\n"
                          b"a,1,10,51\nok,1,10,1\n"),
    "boundaries": b"2\naaaaaaaaaaaaaaaaaaaa,0,10,1\nz,1000,100,50\n",
    "name_too_long": b"1\naaaaaaaaaaaaaaaaaaaaa,1,10,1\nok,1,10,1\n",
    "spaces_in_numbers": b"1\na, 1, 10, 1\n",
    "space_before_comma": b"1\na ,1,10,1\nb,1,10,1\n",
    "trailing_junk": b"1\na,1,10,1xyz\n",
    "plus_sign": b"1\na,+1,+10,+1\n",
    "line_longer_than_buffer": b"1\n" + b"a" * 70 + b",1,10,1\nok,1,10,1\n",
    "eof_in_count": b"",
    "eof_in_lines": b"3\na,1,10,1\n",
    "no_trailing_newline": b"1\na,1,10,1",
    "crlf": b"2\r\nb,1,10,1\r\na,2,11,2\r\n",
}

MODES = ["name", "distance", "duration", "frequency", "test"]


def run(program, args, stdin):
    return subprocess.run(program + args, input=stdin, capture_output=True, timeout=30)


def assert_same(args, stdin):
    c = run(C_PROGRAM, args, stdin)
    py = run(PY_PROGRAM, args, stdin)
    assert py.stdout.decode() == c.stdout.decode()
    assert py.returncode == c.returncode
    assert c.stderr == b"" and py.stderr == b""
    return c


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("name", list(INPUTS))
def test_same_output_as_c_program(mode, name):
    assert_same([mode], INPUTS[name])


@pytest.mark.parametrize("args", [[], ["speed"], ["Name"], ["name", "distance"], [""]])
def test_bad_arguments(args):
    result = assert_same(args, VALID_INPUT)
    assert result.stdout.decode().startswith("Usage: ")
    assert result.returncode == 1


def test_numbers_beyond_int_known_c_bug_and_python_fix():
    # 4294967297 = 2**32 + 1 does not fit in an int. The C program's sscanf wraps it to 1,
    # so C accepts it both as the number of lines and as distance=1 (see CODE_REVIEW.md).
    # This is outside the Ex2 assumptions, and here Python deliberately differs from C.
    count_input = b"4294967297\n1\nb,1,10,1\n"
    c = run(C_PROGRAM, ["name"], count_input).stdout.decode()
    py = run(PY_PROGRAM, ["name"], count_input).stdout.decode()
    count_error = "Error: number of lines should be a positive integer"
    assert count_error not in c                  # C: wrapped to 1 line, accepted
    assert count_error in py                     # Python: rejected, asks again
    assert c.endswith("b,1,10,1\n") and py.endswith("b,1,10,1\n")

    line_input = b"1\na,4294967297,10,1\nb,1,10,1\n"
    c = run(C_PROGRAM, ["name"], line_input).stdout.decode()
    py = run(PY_PROGRAM, ["name"], line_input).stdout.decode()
    assert c.endswith("a,1,10,1\n")              # C: wrapped to distance 1, accepted
    assert "Error: distance should be an integer between 0 and 1000" in py
    assert py.endswith("b,1,10,1\n")


def test_sorted_output_is_correct():
    out = run(PY_PROGRAM, ["distance"], VALID_INPUT).stdout.decode().splitlines()
    assert out[-5:] == ["b2,0,45,3", "abc,1,10,1", "7,3,20,15", "4a,100,20,10", "19,500,99,50"]


def test_large_random_input():
    import random
    rng = random.Random(1)
    rows = [f"l{i},{rng.randint(0, 1000)},{rng.randint(10, 100)},{rng.randint(1, 50)}"
            for i in range(1500)]
    stdin = (f"{len(rows)}\n" + "\n".join(rows) + "\n").encode()
    for mode in MODES:
        assert_same([mode], stdin)


@pytest.mark.skipif(open("/proc/sys/vm/overcommit_memory").read().strip() == "1",
                    reason="with overcommit_memory=1 a huge malloc does not fail")
def test_c_program_stops_when_malloc_fails():
    # INT_MAX lines need about 77 GB: malloc fails and the program must stop cleanly,
    # not write the line it reads next into a NULL array. (Found by mutation testing.)
    c = run(C_PROGRAM, ["distance"], b"2147483647\nab,1,10,1\n")
    assert c.returncode == 1
    assert c.stdout == b"Enter number of lines. Then enter\n"
