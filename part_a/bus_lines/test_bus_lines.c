#include "test_bus_lines.h"
#include "sort_bus_lines.h"
int line_field_value(const BusLine *line, SortType sort_type) {
  switch (sort_type) {
  case DISTANCE:
    return line->distance;
  case DURATION:
    return line->duration;
  case FREQUENCY:
    return line->frequency;
  default:
    return 0;
  }
}

int is_sorted_by_field(const BusLine *start, const BusLine *end,
                       SortType sort_type) {
  for (const BusLine *curr = start; curr < end; curr++) {
    if (line_field_value(curr, sort_type) >
        line_field_value(curr + 1, sort_type)) {
      return 0;
    }
  }
  return 1;
}

int is_sorted_by_distance(const BusLine *start, const BusLine *end) {
  return is_sorted_by_field(start, end, DISTANCE);
}

int is_sorted_by_frequency(const BusLine *start, const BusLine *end) {
  return is_sorted_by_field(start, end, FREQUENCY);
}

int is_sorted_by_duration(const BusLine *start, const BusLine *end) {
  return is_sorted_by_field(start, end, DURATION);
}

int is_sorted_by_name(const BusLine *start, const BusLine *end) {
  for (const BusLine *curr = start; curr < end; curr++) {
    if (strcmp(curr->name, (curr + 1)->name) > 0) {
      return 0;
    }
  }
  return 1;
}

int is_equal(const BusLine *start_sorted, const BusLine *end_sorted,
             const BusLine *start_original, const BusLine *end_original) {
  int sorted_len = end_sorted - start_sorted + 1;
  int original_len = end_original - start_original + 1;
  if (sorted_len != original_len) {
    return 0;
  }
  int match_counter = 0;
  int number_of_lines = original_len;
  for (const BusLine *curr_og = start_original; curr_og <= end_original;
       curr_og++) {
    const char *curr_og_name = curr_og->name;
    for (const BusLine *curr_sorted = start_sorted; curr_sorted <= end_sorted;
         curr_sorted++) {
      const char *curr_sorted_name = curr_sorted->name;
      if (strcmp(curr_og_name, curr_sorted_name) == 0) {
        match_counter++;
        break;
      }
    }
  }
  return (match_counter == number_of_lines) ? 1 : 0;
}
