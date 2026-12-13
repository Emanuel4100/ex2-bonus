/* Minimal <string.h> for the freestanding WebAssembly build (there is no libc there).
 * Only what sort_bus_lines.c uses; the bodies are in huji_wasm.c. */
#ifndef HUJI_SHIM_STRING_H
#define HUJI_SHIM_STRING_H
typedef __SIZE_TYPE__ size_t;
int strcmp(const char *a, const char *b);
void *memcpy(void *dst, const void *src, size_t n);
void *memset(void *dst, int c, size_t n);
#endif
