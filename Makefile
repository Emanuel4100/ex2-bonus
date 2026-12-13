# huji-bus build
#   make wasm   - compile the ORIGINAL sort_bus_lines.c and the route search (routes.c)
#                 to wasm/sort.wasm (clang + wasm-ld)
#   make data   - download the GTFS feed, rebuild data/trips.json and data/timetable.bin
#   make test   - WebAssembly vs native C tests (pytest) and the JS engine tests (node)
#   make serve  - local server on http://localhost:8000
CLANG   ?= clang
CFLAGS  = -Werror -Wall -Wextra -Wvla -std=c99
WFLAGS  = --target=wasm32 -O2 -nostdlib -ffreestanding -fno-builtin -mbulk-memory -Ic/shim -Ic
EXPORTS = hb_lines hb_max_lines hb_sizeof_busline hb_partition hb_quick_sort hb_bubble_sort \
          hb_tt_buffer hb_tt_capacity hb_tt_load hb_routes hb_routes_out hb_sizeof_route
GTFS    = https://gtfs.mot.gov.il/gtfsfiles/israel-public-transportation.zip

.PHONY: all wasm data test serve clean

all: wasm

wasm: wasm/sort.wasm

wasm/sort.wasm: c/sort_bus_lines.c c/sort_bus_lines.h c/huji_wasm.c c/routes.c c/routes.h c/shim/string.h
	$(CLANG) $(CFLAGS) $(WFLAGS) -Wl,--no-entry $(addprefix -Wl$(,)--export=,$(EXPORTS)) \
		c/sort_bus_lines.c c/huji_wasm.c c/routes.c -o $@

, := ,

build/libsort_native.so: c/sort_bus_lines.c c/sort_bus_lines.h
	mkdir -p build
	gcc $(CFLAGS) -fPIC -shared c/sort_bus_lines.c -o $@

# The route search, natively: for the tests, and with AddressSanitizer and
# UndefinedBehaviorSanitizer for the checker that also feeds it broken timetables.
build/libroutes_native.so: c/routes.c c/routes.h
	mkdir -p build
	gcc $(CFLAGS) -O2 -fPIC -shared c/routes.c -o $@

build/routes_check: c/routes.c c/routes.h tests/routes_check.c
	mkdir -p build
	gcc $(CFLAGS) -g -O1 -fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer \
		-Ic c/routes.c tests/routes_check.c -o $@

data/timetable.bin: data/trips.json tools/pack_timetable.py
	python3 tools/pack_timetable.py data/trips.json $@

data:
	mkdir -p build
	curl -L -o build/gtfs.zip $(GTFS)
	python3 tools/extract_gtfs.py build/gtfs.zip data/trips.json
	python3 tools/pack_timetable.py data/trips.json data/timetable.bin

test: wasm build/libsort_native.so build/libroutes_native.so build/routes_check data/timetable.bin
	python3 -m pytest -q tests
	node --test tests/*.test.mjs

serve:
	python3 -m http.server 8000

clean:
	rm -rf build
