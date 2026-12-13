# Builds the original C code (fib.c) into a shared library that Python loads via ctypes.
CC      = gcc
CFLAGS  = -Wall -Wextra -Werror -std=c99 -O2
LIB     = libfib.so

.PHONY: all run test clean

all: $(LIB)

# -fPIC   : position-independent code, required for a shared library
# -shared : produce a .so (shared object) instead of an executable
$(LIB): fib.c fib.h
	$(CC) $(CFLAGS) -fPIC -shared -o $(LIB) fib.c

run: $(LIB)
	python3 main.py

test: $(LIB)
	python3 -m pytest -v

clean:
	rm -f $(LIB)
	rm -rf __pycache__ .pytest_cache
