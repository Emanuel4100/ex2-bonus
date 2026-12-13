"""
fib_module - a clean Python interface to the C function CFib (fib.c).

All ctypes details live here, so the rest of the project can simply do:
    from fib_module import fib
The C implementation itself is used as-is; this module never re-implements Fibonacci.
"""
import ctypes
from pathlib import Path

# Load the library from this file's directory (not from the current working
# directory), so running Python from another folder can't pick up a different libfib.so.
_LIB_PATH = Path(__file__).resolve().parent / "libfib.so"

# CFib returns a 32-bit signed int. fib(46) = 1,836,311,903 is the largest Fibonacci
# number that fits; fib(47) would overflow, which is undefined behavior in C.
MAX_N = 46

try:
    fib_lib = ctypes.CDLL(str(_LIB_PATH))
except OSError as err:
    raise ImportError(
        f"Could not load {_LIB_PATH}. Build it first by running 'make'."
    ) from err

# Declare the C signature: int CFib(int n);
# Without this, ctypes would have to guess the argument and return types.
fib_lib.CFib.argtypes = [ctypes.c_int]
fib_lib.CFib.restype = ctypes.c_int


def fib(n: int) -> int:
    """Return the n-th Fibonacci number, computed by the C function CFib.

    Raises:
        TypeError:  if n is not an int (bool is rejected too).
        ValueError: if n is negative or larger than MAX_N (the result would overflow a C int).
    """
    # bool is a subclass of int in Python, so fib(True) would otherwise silently mean fib(1).
    if isinstance(n, bool) or not isinstance(n, int):
        raise TypeError(f"fib() expects an int, got {type(n).__name__}")
    if n < 0:
        raise ValueError(f"fib() is not defined for negative n (got {n})")
    if n > MAX_N:
        raise ValueError(f"fib({n}) does not fit in a 32-bit C int; max n is {MAX_N}")
    return fib_lib.CFib(n)
