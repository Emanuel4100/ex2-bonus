# Part B - pointer visualization for bus_bubble_sort and bus_quick_sort.
# The original Ex2 sources are used from part A, unchanged.
CC      = gcc
CFLAGS  = -Werror -Wall -Wextra -Wvla -std=c99
EX2     = ../part_a/bus_lines
INC     = -I$(EX2)
DEPS    = visualize_sorts.c vis_hook.h $(EX2)/sort_bus_lines.c $(EX2)/sort_bus_lines.h \
          $(EX2)/test_bus_lines.c $(EX2)/test_bus_lines.h

# sort_bus_lines.c is compiled with -include vis_hook.h, which routes its strcmp
# calls to vis_strcmp so the visualizer can watch bus_bubble_sort as it runs.
# The source file itself is not changed.
define build
	$(CC) $(CFLAGS) $(2) $(INC) -include vis_hook.h -c $(EX2)/sort_bus_lines.c -o $(1)_sort.o
	$(CC) $(CFLAGS) $(2) $(INC) -c $(EX2)/test_bus_lines.c -o $(1)_test.o
	$(CC) $(CFLAGS) $(2) $(INC) -c visualize_sorts.c -o $(1)_vis.o
	$(CC) $(CFLAGS) $(2) $(1)_sort.o $(1)_test.o $(1)_vis.o -o $(1)
	rm -f $(1)_sort.o $(1)_test.o $(1)_vis.o
endef

.PHONY: all demo test clean

all: visualize_sorts

visualize_sorts: $(DEPS)
	$(call build,visualize_sorts,)

# Test-only build: the replay deliberately differs from your partition(), to prove
# that the visualizer notices when it does not match the real code.
visualize_sorts_buggy: $(DEPS)
	$(call build,visualize_sorts_buggy,-DVIS_INJECT_BUG)

# Test-only build with AddressSanitizer + UndefinedBehaviorSanitizer.
visualize_sorts_asan: $(DEPS)
	$(call build,visualize_sorts_asan,-g -fsanitize=address$(,)undefined -fno-omit-frame-pointer)

, := ,

demo: visualize_sorts
	./visualize_sorts bubble
	./visualize_sorts quick distance

test: visualize_sorts visualize_sorts_buggy visualize_sorts_asan
	python3 -m pytest -v

clean:
	rm -f visualize_sorts visualize_sorts_buggy visualize_sorts_asan *.o
	rm -rf __pycache__ .pytest_cache
