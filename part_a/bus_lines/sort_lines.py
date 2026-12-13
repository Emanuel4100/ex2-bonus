"""
sort_lines.py - the Ex2 program, with Python handling the input/output flow.

Usage (same as the C program):
    python3 sort_lines.py <name|distance|duration|frequency|test>

This is NOT a translation of main() into Python. It only replaces the I/O layer
(reading stdin, prompting, printing results). The decisions are still made in C:
  - is a line valid?      -> C is_valid_line_info (prints its own Error message)
  - how to sort?          -> C sort_by_type -> bus_quick_sort / bus_bubble_sort
  - test mode             -> C run_tests (prints the 8 TEST lines)

Prompts, messages and exit codes match the C program, so for the same input both
programs produce the same output (checked in test_cli.py).
"""
import sys
from typing import BinaryIO, Optional, Tuple

import bus_lines
from bus_lines import Line

TEST_MODE = "test"
VALID_MODES = bus_lines.SORT_MODES + (TEST_MODE,)

# Same limits and messages as main.c
BUFF_SIZE = 64            # fgets(buffer, BUFF_SIZE, stdin) reads at most 63 bytes
MAX_NAME_FIELD = 20       # sscanf "%20[^,]"
EXIT_SUCCESS, EXIT_FAILURE = 0, 1

LINES_COUNT_MSG = "Enter number of lines. Then enter\n"
LINE_INFO_MSG = "Enter line info. Then enter\n"
USAGE_MSG = "Usage: sort_lines <name|distance|duration|frequency|test>\n"
ERR_INVALID_LINES_COUNT = "Error: number of lines should be a positive integer\n"
ERR_LINE_FORMAT = "Error: line info should be <name>,<distance>,<duration>,<frequency>\n"

C_WHITESPACE = b" \t\n\v\f\r"   # what isspace() accepts, skipped before %d


def _out(text: str) -> None:
    sys.stdout.write(text)
    sys.stdout.flush()


def _fgets(stream: BinaryIO) -> Optional[bytes]:
    """Like fgets(buffer, BUFF_SIZE, stdin): one line, at most BUFF_SIZE-1 bytes. None on EOF."""
    data = stream.readline(BUFF_SIZE - 1)
    if not data:
        return None
    # A C string ends at the first NUL byte, so sscanf never sees what comes after it.
    return data.split(b"\0", 1)[0]


def _scan_int(buf: bytes, pos: int) -> Optional[Tuple[int, int]]:
    """Like sscanf's %d: skip whitespace, optional sign, at least one digit.

    Returns (value, position after the number), or None if there is no number.
    """
    while pos < len(buf) and buf[pos] in C_WHITESPACE:
        pos += 1
    start = pos
    if pos < len(buf) and buf[pos] in b"+-":
        pos += 1
    digits_start = pos
    while pos < len(buf) and 48 <= buf[pos] <= 57:   # '0'..'9'
        pos += 1
    if pos == digits_start:
        return None
    # Note: unlike C, Python ints never overflow. Callers handle values outside the
    # C int range (see _clamp_to_c_int and read_num_of_lines).
    return int(buf[start:pos]), pos


def _clamp_to_c_int(value: int) -> int:
    """Deliberate difference from the C program (see CODE_REVIEW.md).

    For a number that does not fit in an int, glibc's sscanf silently wraps it, so
    the C program accepts "4294967297" as 1. Clamping instead makes the value stay
    out of range, so the C validation rejects it with the right field's error message.
    """
    return max(bus_lines.INT_MIN, min(bus_lines.INT_MAX, value))


def parse_line_info(buf: bytes) -> Optional[Line]:
    """Like sscanf(buffer, "%20[^,],%d,%d,%d", ...) == 4. Returns None on a format error."""
    end = 0
    while end < len(buf) and end < MAX_NAME_FIELD and buf[end] != ord(","):
        end += 1
    if end == 0:
        return None                      # %[^,] must match at least one char
    name = buf[:end].decode("utf-8", "surrogateescape")
    pos = end
    numbers = []
    for _ in range(3):
        if pos >= len(buf) or buf[pos] != ord(","):
            return None
        scanned = _scan_int(buf, pos + 1)
        if scanned is None:
            return None
        value, pos = scanned
        numbers.append(_clamp_to_c_int(value))
    # Like sscanf, anything after the 4th field is ignored.
    return Line(name, *numbers)


def read_num_of_lines(stream: BinaryIO) -> int:
    """Prompt until a positive integer is entered. Returns 0 on EOF."""
    while True:
        _out(LINES_COUNT_MSG)
        buf = _fgets(stream)
        if buf is None:
            return 0
        scanned = _scan_int(buf, 0)
        # The upper bound is a deliberate difference from C, which wraps huge numbers around.
        if scanned is not None and 0 < scanned[0] <= bus_lines.INT_MAX:
            return scanned[0]
        _out(ERR_INVALID_LINES_COUNT)


def read_line_info(stream: BinaryIO) -> Optional[Line]:
    """Prompt until a valid line is entered. Returns None on EOF."""
    while True:
        _out(LINE_INFO_MSG)
        buf = _fgets(stream)
        if buf is None:
            return None
        line = parse_line_info(buf)
        if line is None:
            _out(ERR_LINE_FORMAT)
        elif bus_lines.is_valid_line(line):   # C decides and prints the Error message
            return line


def main(argv=None, stream: Optional[BinaryIO] = None) -> int:
    argv = sys.argv if argv is None else argv
    stream = sys.stdin.buffer if stream is None else stream
    if len(argv) != 2 or argv[1] not in VALID_MODES:
        _out(USAGE_MSG)
        return EXIT_FAILURE
    mode = argv[1]

    num_of_lines = read_num_of_lines(stream)
    if num_of_lines == 0:
        return EXIT_FAILURE
    lines = []
    while len(lines) < num_of_lines:
        line = read_line_info(stream)
        if line is None:
            return EXIT_FAILURE
        lines.append(line)

    if mode == TEST_MODE:
        return EXIT_SUCCESS if bus_lines.run_c_tests(lines) else EXIT_FAILURE
    for line in bus_lines.sort_lines(lines, mode):
        _out(bus_lines.format_line(line) + "\n")
    return EXIT_SUCCESS


if __name__ == "__main__":
    sys.exit(main())
