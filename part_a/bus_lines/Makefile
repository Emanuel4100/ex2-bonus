# Builds the original Ex2 C code, unchanged, in two forms:
#   sort_lines      - the original command-line program (same command as in the Ex2 PDF)
#   libbuslines.so  - a shared library that Python loads with ctypes
CC     = gcc
CFLAGS = -Werror -Wall -Wextra -Wvla -std=c99
SRC    = sort_bus_lines.c test_bus_lines.c main.c
HDR    = sort_bus_lines.h test_bus_lines.h

.PHONY: all test clean

all: sort_lines libbuslines.so

sort_lines: $(SRC) $(HDR)
	$(CC) $(CFLAGS) $(SRC) -o sort_lines

# -fPIC: position-independent code; -shared: build a .so instead of an executable.
# main.c is included so Python can reuse its helpers (validation, sort_by_type, run_tests).
# Its main() function ends up in the library too, but nothing calls it from there.
libbuslines.so: $(SRC) $(HDR)
	$(CC) $(CFLAGS) -fPIC -shared $(SRC) -o libbuslines.so

test: all
	python3 -m pytest -v

clean:
	rm -f sort_lines libbuslines.so
	rm -rf __pycache__ .pytest_cache
