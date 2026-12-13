"""
bus_lines - a Python interface to the Ex2 C code (sort_bus_lines.c, test_bus_lines.c, main.c).

All sorting, validation and checking is done by the original C functions in
libbuslines.so. This module only:
  1. converts Python data into a C array of BusLine structs,
  2. calls the C function,
  3. converts the result back into Python objects.

Usage:
    from bus_lines import Line, sort_lines
    sort_lines([Line("4a", 100, 20, 10), Line("7", 3, 20, 15)], "distance")
"""
import ctypes
import ctypes.util
import sys
from enum import IntEnum
from pathlib import Path
from typing import Iterable, List, NamedTuple, Tuple

# ---------------------------------------------------------------------------
# Loading the shared library
# ---------------------------------------------------------------------------

# Load from this file's directory, not from the current working directory, so a
# different libbuslines.so lying around elsewhere can never be picked up by mistake.
_LIB_PATH = Path(__file__).resolve().parent / "libbuslines.so"

try:
    _lib = ctypes.CDLL(str(_LIB_PATH))
except OSError as err:
    raise ImportError(
        f"Could not load {_LIB_PATH}. Build it first by running 'make'."
    ) from err

# The C library's own stdio, used to flush printf() output from the C side.
_libc = ctypes.CDLL(ctypes.util.find_library("c") or None)
_libc.fflush.argtypes = [ctypes.c_void_p]
_libc.fflush.restype = ctypes.c_int

# ---------------------------------------------------------------------------
# C types (mirror sort_bus_lines.h exactly)
# ---------------------------------------------------------------------------

NAME_LEN = 21                    # #define NAME_LEN 21 (includes the '\0')
MAX_NAME_BYTES = NAME_LEN - 1    # longest name that still leaves room for '\0'
INT_MIN, INT_MAX = -(2**31), 2**31 - 1


class BusLine(ctypes.Structure):
    """typedef struct BusLine { char name[NAME_LEN]; int distance, duration, frequency; }"""
    _fields_ = [
        ("name", ctypes.c_char * NAME_LEN),
        ("distance", ctypes.c_int),
        ("duration", ctypes.c_int),
        ("frequency", ctypes.c_int),
    ]


class SortType(IntEnum):
    """typedef enum SortType { DISTANCE, DURATION, FREQUENCY } SortType;"""
    DISTANCE = 0
    DURATION = 1
    FREQUENCY = 2


BusLinePtr = ctypes.POINTER(BusLine)

# Sort modes, same strings as in main.c
NAME_MODE, DISTANCE_MODE, DURATION_MODE, FREQUENCY_MODE = (
    "name", "distance", "duration", "frequency")
SORT_MODES = (NAME_MODE, DISTANCE_MODE, DURATION_MODE, FREQUENCY_MODE)

# ---------------------------------------------------------------------------
# C function signatures
# ---------------------------------------------------------------------------

def _declare(name, argtypes, restype):
    func = getattr(_lib, name)
    func.argtypes = argtypes
    func.restype = restype
    return func


# sort_bus_lines.h
_c_bubble_sort = _declare("bus_bubble_sort", [BusLinePtr, BusLinePtr], None)
_c_quick_sort = _declare("bus_quick_sort", [BusLinePtr, BusLinePtr, ctypes.c_int], None)
_c_partition = _declare("partition", [BusLinePtr, BusLinePtr, ctypes.c_int], BusLinePtr)
_c_get_key = _declare("get_key", [BusLinePtr, ctypes.c_int], ctypes.c_int)

# test_bus_lines.h
_c_is_sorted = {
    NAME_MODE: _declare("is_sorted_by_name", [BusLinePtr, BusLinePtr], ctypes.c_int),
    DISTANCE_MODE: _declare("is_sorted_by_distance", [BusLinePtr, BusLinePtr], ctypes.c_int),
    DURATION_MODE: _declare("is_sorted_by_duration", [BusLinePtr, BusLinePtr], ctypes.c_int),
    FREQUENCY_MODE: _declare("is_sorted_by_frequency", [BusLinePtr, BusLinePtr], ctypes.c_int),
}
_c_is_equal = _declare(
    "is_equal", [BusLinePtr, BusLinePtr, BusLinePtr, BusLinePtr], ctypes.c_int)

# main.c helpers (not in a header, but exported from the library)
_c_is_valid_line_name = _declare("is_valid_line_name", [ctypes.c_char_p], ctypes.c_bool)
_c_is_valid_line_info = _declare("is_valid_line_info", [BusLinePtr], ctypes.c_bool)
_c_sort_by_type = _declare("sort_by_type", [BusLinePtr, ctypes.c_char_p, ctypes.c_int], None)
_c_run_tests = _declare("run_tests", [BusLinePtr, ctypes.c_int], ctypes.c_bool)

# ---------------------------------------------------------------------------
# Python side representation and conversion
# ---------------------------------------------------------------------------


class Line(NamedTuple):
    """One bus line, as plain Python values."""
    name: str
    distance: int
    duration: int
    frequency: int


def _encode_name(name: str) -> bytes:
    # surrogateescape keeps arbitrary input bytes intact through decode/encode round trips.
    return name.encode("utf-8", "surrogateescape")


def _decode_name(raw: bytes) -> str:
    return raw.decode("utf-8", "surrogateescape")


def _check_c_int(value, field: str) -> int:
    # bool is a subclass of int in Python; reject it so True doesn't silently become 1.
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field} must be an int, got {type(value).__name__}")
    if not INT_MIN <= value <= INT_MAX:
        # ctypes would silently wrap this around instead of raising.
        raise ValueError(f"{field}={value} does not fit in a C int")
    return value


def _to_line(item) -> Line:
    if isinstance(item, Line):
        return item
    if isinstance(item, tuple) and len(item) == 4:
        return Line(*item)
    raise TypeError(f"expected Line or a 4-tuple, got {item!r}")


def _to_c_array(lines: Iterable) -> ctypes.Array:
    """Copy Python lines into a new C array of BusLine (the Python list is never modified).

    These checks are about memory safety at the Python/C boundary only. Whether a
    line is valid input for the program (name chars, ranges) is decided by the C
    function is_valid_line_info, see is_valid_line().
    """
    lines = [_to_line(item) for item in lines]
    arr = (BusLine * len(lines))()
    for c_line, line in zip(arr, lines):
        if not isinstance(line.name, str):
            raise TypeError(f"name must be a str, got {type(line.name).__name__}")
        raw = _encode_name(line.name)
        if b"\0" in raw:
            raise ValueError("name must not contain a NUL character")
        if len(raw) > MAX_NAME_BYTES:
            # ctypes would accept 21 bytes and leave no '\0' terminator, so strcmp in
            # the C code would read past the end of the name into the next field.
            raise ValueError(
                f"name {line.name!r} is {len(raw)} bytes; at most {MAX_NAME_BYTES} fit in BusLine.name")
        c_line.name = raw
        c_line.distance = _check_c_int(line.distance, "distance")
        c_line.duration = _check_c_int(line.duration, "duration")
        c_line.frequency = _check_c_int(line.frequency, "frequency")
    return arr


def _from_c_array(arr: ctypes.Array) -> List[Line]:
    return [Line(_decode_name(c.name), c.distance, c.duration, c.frequency) for c in arr]


def _ptr(arr: ctypes.Array, index: int):
    """Pointer to arr[index], i.e. `start + index` in C pointer arithmetic.

    The caller must keep `arr` alive while the pointer is used.
    """
    if not 0 <= index < len(arr):
        raise IndexError(f"index {index} out of range for {len(arr)} lines")
    address = ctypes.addressof(arr) + index * ctypes.sizeof(BusLine)
    return ctypes.cast(address, BusLinePtr)


def _first_last(arr: ctypes.Array):
    """(start, end) pointers to the first and the LAST element, as the Ex2 functions expect."""
    return _ptr(arr, 0), _ptr(arr, len(arr) - 1)


def _call_printing_c(func, *args):
    """Call a C function that prints with printf, keeping Python and C output in order."""
    sys.stdout.flush()
    result = func(*args)
    _libc.fflush(None)
    return result


def _sort_type(sort_type) -> SortType:
    if isinstance(sort_type, str):
        if sort_type not in (DISTANCE_MODE, DURATION_MODE, FREQUENCY_MODE):
            raise ValueError(f"unknown sort type {sort_type!r}")
        return SortType[sort_type.upper()]
    return SortType(sort_type)


def _check_mode(mode: str) -> str:
    if mode not in SORT_MODES:
        raise ValueError(f"mode must be one of {SORT_MODES}, got {mode!r}")
    return mode

# ---------------------------------------------------------------------------
# Public API - every function below delegates the real work to C
# ---------------------------------------------------------------------------


def bubble_sort(lines: Iterable) -> List[Line]:
    """Sort by name with the C bus_bubble_sort. Returns a new list."""
    arr = _to_c_array(lines)
    if len(arr) > 0:
        _c_bubble_sort(*_first_last(arr))
    return _from_c_array(arr)


def quick_sort(lines: Iterable, sort_type) -> List[Line]:
    """Sort by distance/duration/frequency with the C bus_quick_sort. Returns a new list."""
    sort_type = _sort_type(sort_type)
    arr = _to_c_array(lines)
    if len(arr) > 0:
        _c_quick_sort(*_first_last(arr), sort_type)
    return _from_c_array(arr)


def sort_lines(lines: Iterable, mode: str) -> List[Line]:
    """Sort using main.c's sort_by_type, exactly as the C program does for this mode."""
    _check_mode(mode)
    arr = _to_c_array(lines)
    if len(arr) > 0:
        _c_sort_by_type(_ptr(arr, 0), mode.encode("ascii"), len(arr))
    return _from_c_array(arr)


def partition(lines: Iterable, sort_type) -> Tuple[List[Line], int]:
    """Run one C partition step. Returns (lines after partition, index of the pivot)."""
    sort_type = _sort_type(sort_type)
    arr = _to_c_array(lines)
    if len(arr) == 0:
        raise ValueError("partition needs at least one line")
    pivot_ptr = _c_partition(*_first_last(arr), sort_type)
    # Pointer subtraction, like `pivot - start` in C.
    pivot_index = (ctypes.addressof(pivot_ptr.contents) - ctypes.addressof(arr)) // ctypes.sizeof(BusLine)
    return _from_c_array(arr), pivot_index


def get_key(line, sort_type) -> int:
    """The value the C quick sort compares for this line (C get_key)."""
    arr = _to_c_array([line])
    return _c_get_key(_ptr(arr, 0), _sort_type(sort_type))


def is_sorted(lines: Iterable, mode: str) -> bool:
    """C is_sorted_by_<mode> from test_bus_lines.c."""
    arr = _to_c_array(lines)
    if len(arr) == 0:
        return True
    return _c_is_sorted[_check_mode(mode)](*_first_last(arr)) == 1


def is_equal(sorted_lines: Iterable, original_lines: Iterable) -> bool:
    """C is_equal from test_bus_lines.c (compares sizes and names)."""
    a, b = _to_c_array(sorted_lines), _to_c_array(original_lines)
    if len(a) == 0 or len(b) == 0:
        return len(a) == len(b)
    return _c_is_equal(*_first_last(a), *_first_last(b)) == 1


def is_valid_line_name(name: str) -> bool:
    """C is_valid_line_name from main.c: 1-20 chars, only a-z and 0-9."""
    if not isinstance(name, str):
        raise TypeError(f"name must be a str, got {type(name).__name__}")
    raw = _encode_name(name)
    if b"\0" in raw:
        return False  # C would stop at the NUL and only see the part before it
    return bool(_c_is_valid_line_name(raw))


def is_valid_line(line) -> bool:
    """C is_valid_line_info from main.c.

    Like in the C program, an invalid line makes the C code print its
    "Error: ..." message to stdout.
    """
    line = _to_line(line)
    if not isinstance(line.name, str):
        raise TypeError(f"name must be a str, got {type(line.name).__name__}")
    raw = _encode_name(line.name)
    if b"\0" in raw or len(raw) > MAX_NAME_BYTES:
        # Can't be stored safely in BusLine.name; let C judge a name that is
        # certainly invalid instead (C prints the name error).
        line = line._replace(name="")
    arr = _to_c_array([line])
    return bool(_call_printing_c(_c_is_valid_line_info, _ptr(arr, 0)))


def run_c_tests(lines: Iterable) -> bool:
    """Run main.c's run_tests (the Ex2 'test' mode). It prints the 8 TEST lines.

    Returns False only if the C code failed to allocate memory.
    """
    arr = _to_c_array(lines)
    if len(arr) == 0:
        raise ValueError("run_c_tests needs at least one line")
    return bool(_call_printing_c(_c_run_tests, _ptr(arr, 0), len(arr)))


def format_line(line: Line) -> str:
    """Same format as print_lines in main.c: name,distance,duration,frequency"""
    return f"{line.name},{line.distance},{line.duration},{line.frequency}"
