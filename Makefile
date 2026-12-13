# huji-bus build
#   make wasm   - compile the ORIGINAL sort_bus_lines.c to wasm/sort.wasm (clang + wasm-ld)
#   make data   - download the GTFS feed and rebuild data/trips.json
#   make test   - WebAssembly vs native C tests (pytest) and the JS engine tests (node)
#   make serve  - local server on http://localhost:8000
CLANG   ?= clang
CFLAGS  = -Werror -Wall -Wextra -Wvla -std=c99
WFLAGS  = --target=wasm32 -O2 -nostdlib -ffreestanding -fno-builtin -mbulk-memory -Ic/shim -Ic
EXPORTS = hb_lines hb_max_lines hb_sizeof_busline hb_partition hb_quick_sort hb_bubble_sort
GTFS    = https://gtfs.mot.gov.il/gtfsfiles/israel-public-transportation.zip

.PHONY: all wasm data test serve clean

all: wasm

wasm: wasm/sort.wasm

wasm/sort.wasm: c/sort_bus_lines.c c/sort_bus_lines.h c/huji_wasm.c c/shim/string.h
	$(CLANG) $(CFLAGS) $(WFLAGS) -Wl,--no-entry $(addprefix -Wl$(,)--export=,$(EXPORTS)) \
		c/sort_bus_lines.c c/huji_wasm.c -o $@

, := ,

build/libsort_native.so: c/sort_bus_lines.c c/sort_bus_lines.h
	mkdir -p build
	gcc $(CFLAGS) -fPIC -shared c/sort_bus_lines.c -o $@

data:
	mkdir -p build
	curl -L -o build/gtfs.zip $(GTFS)
	python3 tools/extract_gtfs.py build/gtfs.zip data/trips.json

test: wasm build/libsort_native.so
	python3 -m pytest -q tests
	node --test tests/*.test.mjs

serve:
	python3 -m http.server 8000

clean:
	rm -rf build
