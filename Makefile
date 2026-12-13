# The whole project from one place.
#   make test       the tests of all three parts
#   make valgrind   every C program under valgrind memcheck (needs valgrind)
#   make mutate     mutation testing of the C code, report in docs/mutation.md (about 40 minutes)
.PHONY: test same-ex2 test-a test-b test-c valgrind mutate clean

test: same-ex2 test-a test-b test-c

# Part C compiles its own copy of the Ex2 sort to WebAssembly: it must be the same file.
same-ex2:
	cmp part_a/bus_lines/sort_bus_lines.c part_c/huji-bus/c/sort_bus_lines.c
	cmp part_a/bus_lines/sort_bus_lines.h part_c/huji-bus/c/sort_bus_lines.h

test-a:
	$(MAKE) -C part_a/fib test
	$(MAKE) -C part_a/bus_lines test

test-b:
	$(MAKE) -C part_b test

test-c:
	$(MAKE) -C part_c/huji-bus test

valgrind:
	python3 tools/valgrind_check.py

mutate:
	python3 tools/mutate.py --report docs/mutation.md

clean:
	$(MAKE) -C part_a/fib clean
	$(MAKE) -C part_a/bus_lines clean
	$(MAKE) -C part_b clean
	$(MAKE) -C part_c/huji-bus clean
	rm -rf build
