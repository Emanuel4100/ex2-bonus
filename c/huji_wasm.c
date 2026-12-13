/* WebAssembly entry points for huji-bus.
 *
 * sort_bus_lines.c from Ex2 is compiled next to this file WITHOUT any change.
 * The page writes BusLine structs into `lines` (wasm memory), calls the real
 * partition / bus_quick_sort / bus_bubble_sort, and reads the array back. */
#include "sort_bus_lines.h"

#define MAX_LINES 64

static BusLine lines[MAX_LINES];

/* --- tiny libc: the only functions the sort code (and struct copies) need --- */
int strcmp(const char *a, const char *b) {
  while (*a && *a == *b) {
    a++;
    b++;
  }
  return (unsigned char)*a - (unsigned char)*b;
}

void *memcpy(void *dst, const void *src, size_t n) {
  unsigned char *d = dst;
  const unsigned char *s = src;
  while (n--) {
    *d++ = *s++;
  }
  return dst;
}

void *memset(void *dst, int c, size_t n) {
  unsigned char *d = dst;
  while (n--) {
    *d++ = (unsigned char)c;
  }
  return dst;
}

/* --- exports --- */
BusLine *hb_lines(void) { return lines; }
int hb_max_lines(void) { return MAX_LINES; }
int hb_sizeof_busline(void) { return (int)sizeof(BusLine); }

/* Runs the real partition() on lines[start..end] and returns the pivot index. */
int hb_partition(int start, int end, int sort_type) {
  BusLine *pivot = partition(lines + start, lines + end, (SortType)sort_type);
  return (int)(pivot - lines);
}

void hb_quick_sort(int n, int sort_type) {
  if (n > 0) {
    bus_quick_sort(lines, lines + n - 1, (SortType)sort_type);
  }
}

void hb_bubble_sort(int n) {
  if (n > 0) {
    bus_bubble_sort(lines, lines + n - 1);
  }
}
