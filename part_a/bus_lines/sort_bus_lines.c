#include "sort_bus_lines.h"
#include <string.h>

void swap_lines(BusLine *a, BusLine *b) {
  BusLine temp = *a;
  *a = *b;
  *b = temp;
}

void bus_bubble_sort(BusLine *start, BusLine *end) {
  int arr_len = end - start + 1;
  for (int i = 0; i < arr_len - 1; i++) {
    for (int j = 0; j < arr_len - i - 1; j++) {
      if (strcmp((start + j)->name, (start + j + 1)->name) > 0) {
        swap_lines(start + j, start + j + 1);
      }
    }
  }
}

int get_key(const BusLine *bus, SortType sort_type) {
  switch (sort_type) {
  case DISTANCE:
    return bus->distance;
  case DURATION:
    return bus->duration;
  case FREQUENCY:
    return bus->frequency;
  default:
    return 0;
  }
}

BusLine *partition(BusLine *start, BusLine *end, SortType sort_type) {
  if (start >= end) {
    return start;
  }
  BusLine *pivot = end;
  int pivot_key = get_key(pivot, sort_type);
  BusLine *low = start;
  for (BusLine *curr = start; curr < end; curr++) {
    if (get_key(curr, sort_type) < pivot_key) {
      swap_lines(low, curr);
      low++;
    }
  }
  swap_lines(low, pivot);
  return low;
}

void bus_quick_sort(BusLine *start, BusLine *end, SortType sort_type) {
  if (start >= end) {
    return;
  }
  BusLine *pivot = partition(start, end, sort_type);
  if (pivot > start) {
    bus_quick_sort(start, pivot - 1, sort_type);
  }
  bus_quick_sort(pivot + 1, end, sort_type);
}
