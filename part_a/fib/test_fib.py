"""Basic tests for the C binding (step A.7)."""
from fib_module import fib


def test_fib_zero():
    assert fib(0) == 0


def test_fib_one():
    assert fib(1) == 1


def test_fib_ten():
    assert fib(10) == 55
