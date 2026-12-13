"""Edge-case tests for the C binding (step A.8).

The reference values are computed in pure Python, independently of the C code,
so the tests check the C result rather than comparing C with itself.
"""
import ctypes

import pytest

import fib_module
from fib_module import MAX_N, fib


def reference_fib(n):
    """Iterative Fibonacci in Python, used only as a reference in the tests."""
    a, b = 0, 1
    for _ in range(n):
        a, b = b, a + b
    return a


# ---------- correct values ----------

@pytest.mark.parametrize("n", range(0, 31))
def test_matches_reference(n):
    assert fib(n) == reference_fib(n)


def test_recurrence_holds():
    for n in range(2, 31):
        assert fib(n) == fib(n - 1) + fib(n - 2)


def test_largest_value_that_fits_in_c_int():
    # fib(46) is the last Fibonacci number below 2**31 - 1.
    assert fib(MAX_N) == reference_fib(MAX_N) == 1_836_311_903
    assert fib(MAX_N) < 2**31 - 1 < reference_fib(MAX_N + 1)


def test_return_type_is_python_int():
    assert type(fib(10)) is int


def test_repeated_calls_are_consistent():
    # The C function has no state, so many calls in a row must give the same answer.
    results = [fib(20) for _ in range(1000)]
    assert set(results) == {6765}


def test_sequence_of_calls_in_order():
    assert [fib(n) for n in range(10)] == [0, 1, 1, 2, 3, 5, 8, 13, 21, 34]


# ---------- invalid input is rejected by the wrapper ----------

@pytest.mark.parametrize("n", [-1, -5, -1000])
def test_negative_raises(n):
    with pytest.raises(ValueError):
        fib(n)


@pytest.mark.parametrize("n", [MAX_N + 1, 100, 2**31, 2**40])
def test_too_large_raises(n):
    with pytest.raises(ValueError):
        fib(n)


@pytest.mark.parametrize("bad", [3.5, 10.0, "10", None, [10], True, False])
def test_wrong_type_raises(bad):
    with pytest.raises(TypeError):
        fib(bad)


# ---------- why the wrapper checks exist: raw C behavior ----------
# These tests call CFib directly (bypassing fib()) to document the surprising
# results found while exploring edge cases.

def test_raw_c_returns_negative_input_unchanged():
    # CFib's base case is "if (n <= 1) return n;", so a negative n is returned as-is.
    assert fib_module.fib_lib.CFib(-5) == -5


def test_raw_ctypes_silently_truncates_large_int():
    # 2**31 does not fit in a C int. ctypes does not raise; it wraps it to INT_MIN,
    # and CFib(INT_MIN) returns INT_MIN. The wrapper's range check prevents this.
    assert fib_module.fib_lib.CFib(2**31) == -(2**31)


def test_raw_ctypes_rejects_float():
    # argtypes = [c_int] makes ctypes refuse a float instead of passing garbage.
    with pytest.raises(ctypes.ArgumentError):
        fib_module.fib_lib.CFib(3.5)
