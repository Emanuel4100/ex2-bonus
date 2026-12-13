#include "sort_bus_lines.h"
#include "test_bus_lines.h"
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// Program arguments
#define EXPECTED_ARGC 2
#define MODE_ARG_INDEX 1
#define NAME_MODE "name"
#define DISTANCE_MODE "distance"
#define DURATION_MODE "duration"
#define FREQUENCY_MODE "frequency"
#define TEST_MODE "test"
#define NUM_OF_MODES 5
#define USER_INPUT_ARG argv[1]
// Input format and limits
#define BUFF_SIZE 64 // a line is at most 60 chars (incl. '\n'), plus '\0'
#define LINES_COUNT_FIELDS 1
#define LINE_INFO_FIELDS 4
#define MAX_LINE_NAME_LEN (NAME_LEN - 1) // NAME_LEN includes the '\0'
#define MIN_DISTANCE 0
#define MAX_DISTANCE 1000
#define MIN_DURATION 10
#define MAX_DURATION 100
#define MIN_FREQUENCY 1
#define MAX_FREQUENCY 50

// Messages
#define LINES_COUNT_MSG "Enter number of lines. Then enter\n"
#define LINE_INFO_MSG "Enter line info. Then enter\n"
#define USAGE_MSG "Usage: sort_lines <name|distance|duration|frequency|test>\n"
#define ERR_INVALID_LINES_COUNT                                               \
  "Error: number of lines should be a positive integer\n"
#define ERR_LINE_FORMAT                                                       \
  "Error: line info should be <name>,<distance>,<duration>,<frequency>\n"
#define ERR_LINE_NAME_INVALID                                                 \
  "Error: bus name should be 1-20 chars, only digits and small chars\n"
#define ERR_DISTANCE_OUT_OF_RANGE                                             \
  "Error: distance should be an integer between 0 and 1000 (includes)\n"
#define ERR_DURATION_OUT_OF_RANGE                                             \
  "Error: duration should be an integer between 10 and 100 (includes)\n"
#define ERR_FREQUENCY_OUT_OF_RANGE                                            \
  "Error: frequency should be an integer between 1 and 50 (includes)\n"

// Test numbers: each sort test is followed by an "array unchanged" test
#define DISTANCE_TEST 1
#define DURATION_TEST 3
#define FREQUENCY_TEST 5
#define NAME_TEST 7
#define TEST_SORTED_PASSED "TEST %d PASSED: Sorted by %s\n"
#define TEST_SORTED_FAILED "TEST %d FAILED: Not sorted by %s\n"
#define TEST_EQUAL_PASSED "TEST %d PASSED: Same lines after sorting by %s\n"
#define TEST_EQUAL_FAILED "TEST %d FAILED: Lines changed after sorting by %s\n"

bool is_valid_args(int argc, char *argv[]) {
  if (argc != EXPECTED_ARGC) {
    return false;
  }
  const char *mode = argv[MODE_ARG_INDEX];
  const char *valid_modes[] = {NAME_MODE, DISTANCE_MODE, DURATION_MODE,
                               FREQUENCY_MODE, TEST_MODE};
  for (int i = 0; i < NUM_OF_MODES; i++) {
    if (strcmp(mode, valid_modes[i]) == 0) {
      return true;
    }
  }
  return false;
}

int get_num_of_lines(void) {
  char buffer[BUFF_SIZE];
  int num_of_lines;
  while (true) {
    printf(LINES_COUNT_MSG);
    if (fgets(buffer, BUFF_SIZE, stdin) == NULL) {
      return 0;
    }
    if (sscanf(buffer, "%d", &num_of_lines) == LINES_COUNT_FIELDS &&
        num_of_lines > 0) {
      return num_of_lines;
    }
    printf(ERR_INVALID_LINES_COUNT);
  }
}

bool is_valid_line_name(const char *name) {
  if (name[0] == '\0') {
    return false;
  }
  size_t len = 0;
  for (; name[len] != '\0'; len++) {
    if (len >= MAX_LINE_NAME_LEN) {
      return false;
    }
    char c = name[len];
    if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9'))) {
      return false;
    }
  }
  return true;
}

bool is_valid_line_info(const BusLine *line) {
  if (!is_valid_line_name(line->name)) {
    printf(ERR_LINE_NAME_INVALID);
    return false;
  }
  if (line->distance < MIN_DISTANCE || line->distance > MAX_DISTANCE) {
    printf(ERR_DISTANCE_OUT_OF_RANGE);
    return false;
  }
  if (line->duration < MIN_DURATION || line->duration > MAX_DURATION) {
    printf(ERR_DURATION_OUT_OF_RANGE);
    return false;
  }
  if (line->frequency < MIN_FREQUENCY || line->frequency > MAX_FREQUENCY) {
    printf(ERR_FREQUENCY_OUT_OF_RANGE);
    return false;
  }
  return true;
}

bool read_bus_line(BusLine *dest) {
  char buffer[BUFF_SIZE];
  while (true) {
    printf(LINE_INFO_MSG);
    if (fgets(buffer, BUFF_SIZE, stdin) == NULL) {
      return false;
    }
    // %20[^,] reads up to 20 (= MAX_LINE_NAME_LEN) chars until a comma
    int fields = sscanf(buffer, "%20[^,],%d,%d,%d", dest->name,
                        &dest->distance, &dest->duration, &dest->frequency);
    if (fields != LINE_INFO_FIELDS) {
      printf(ERR_LINE_FORMAT);
    } else if (is_valid_line_info(dest)) {
      return true;
    }
  }
}

bool read_bus_lines(BusLine *lines, int num_of_lines) {
  for (int i = 0; i < num_of_lines; i++) {
    if (!read_bus_line(lines + i)) {
      return false;
    }
  }
  return true;
}

void sort_by_type(BusLine *lines, char *sort_type, int num_of_lines) {
  BusLine *start = lines;
  BusLine *end = lines + num_of_lines - 1;
  if (strcmp(DISTANCE_MODE, sort_type) == 0) {
    bus_quick_sort(start, end, DISTANCE);
  }
  if (strcmp(DURATION_MODE, sort_type) == 0) {
    bus_quick_sort(start, end, DURATION);
  }
  if (strcmp(FREQUENCY_MODE, sort_type) == 0) {
    bus_quick_sort(start, end, FREQUENCY);
  }
  if (strcmp(NAME_MODE, sort_type) == 0) {
    bus_bubble_sort(start, end);
  }
}
void print_lines(BusLine *lines, int num_of_lines) {
  BusLine *start = lines;
  BusLine *end = lines + num_of_lines;
  for (BusLine *curr = start; curr < end; curr++) {
    printf("%s,%d,%d,%d\n", (curr->name), (curr->distance), (curr->duration),
           (curr->frequency));
  }
}

void report_test_pair(int test_num, int is_sorted, const char *field,
                      const BusLine *lines, const BusLine *original,
                      int num_of_lines) {
  if (is_sorted != 0) {
    printf(TEST_SORTED_PASSED, test_num, field);
  } else {
    printf(TEST_SORTED_FAILED, test_num, field);
  }
  if (is_equal(lines, lines + num_of_lines - 1, original,
               original + num_of_lines - 1) != 0) {
    printf(TEST_EQUAL_PASSED, test_num + 1, field);
  } else {
    printf(TEST_EQUAL_FAILED, test_num + 1, field);
  }
}

bool run_tests(BusLine *lines, int num_of_lines) {
  BusLine *original = malloc(num_of_lines * sizeof(BusLine));
  if (original == NULL) {
    return false;
  }
  memcpy(original, lines, num_of_lines * sizeof(BusLine));
  BusLine *end = lines + num_of_lines - 1;

  bus_quick_sort(lines, end, DISTANCE);
  report_test_pair(DISTANCE_TEST, is_sorted_by_distance(lines, end),
                   DISTANCE_MODE, lines, original, num_of_lines);
  bus_quick_sort(lines, end, DURATION);
  report_test_pair(DURATION_TEST, is_sorted_by_duration(lines, end),
                   DURATION_MODE, lines, original, num_of_lines);
  bus_quick_sort(lines, end, FREQUENCY);
  report_test_pair(FREQUENCY_TEST, is_sorted_by_frequency(lines, end),
                   FREQUENCY_MODE, lines, original, num_of_lines);
  bus_bubble_sort(lines, end);
  report_test_pair(NAME_TEST, is_sorted_by_name(lines, end), NAME_MODE, lines,
                   original, num_of_lines);

  free(original);
  return true;
}

int main(int argc, char *argv[]) {
  if (!is_valid_args(argc, argv)) {
    printf(USAGE_MSG);
    return EXIT_FAILURE;
  }
  int num_of_lines = get_num_of_lines();
  if (num_of_lines == 0) {
    return EXIT_FAILURE;
  }
  BusLine *lines = malloc(num_of_lines * sizeof(BusLine));
  if (lines == NULL) {
    return EXIT_FAILURE;
  }
  if (!read_bus_lines(lines, num_of_lines)) {
    free(lines);
    return EXIT_FAILURE;
  }
  if (strcmp(USER_INPUT_ARG, TEST_MODE) == 0) {
    if (!run_tests(lines, num_of_lines)) {
      free(lines);
      return EXIT_FAILURE;
    }
  } else {
    sort_by_type(lines, USER_INPUT_ARG, num_of_lines);
    print_lines(lines, num_of_lines);
  }

  free(lines);
  return EXIT_SUCCESS;
}
