/*
 * visualize_sorts.c - a text visualization of how the pointers move in memory
 * during bus_bubble_sort and bus_quick_sort (Ex2, sort_bus_lines.c).
 *
 * The original Ex2 files are NOT modified, and the visualization does not replace
 * them. It watches the real code as much as possible:
 *
 *  - Bubble sort: your bus_bubble_sort really runs. sort_bus_lines.c is compiled
 *    with -include vis_hook.h, which routes its strcmp calls to vis_strcmp below.
 *    Every comparison therefore reports the two real pointers (start + j, start + j + 1)
 *    that your code is comparing at that moment.
 *
 *  - Quick sort: the recursion below follows bus_quick_sort line by line and calls
 *    YOUR partition() on the real array. Since partition's local pointers (low, curr)
 *    can't be observed from outside, each partition step is first replayed on a copy
 *    to show low/curr moving, and the result is then compared with what your
 *    partition() actually did (same array, same pivot pointer). Any difference is
 *    reported as a MISMATCH (exit code 2).
 *
 * Usage:
 *   visualize_sorts bubble [--real] [-]
 *   visualize_sorts quick <distance|duration|frequency> [--real] [-]
 *     --real : print the real memory addresses instead of example addresses from 0x1000
 *     -      : read "name,distance,duration,frequency" lines from stdin instead of the demo
 */
#include "sort_bus_lines.h"
#include "test_bus_lines.h"
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Defined in sort_bus_lines.c (not declared in its header). */
void swap_lines(BusLine *a, BusLine *b);

#define FAKE_BASE 0x1000ULL
#define MAX_LINES 16
#define INPUT_BUF_SIZE 128
#define LABEL_WIDTH 16
#define MIN_COL_WIDTH 9
#define CELL_BUF 32

#define EXIT_OK 0
#define EXIT_USAGE 1
#define EXIT_MISMATCH 2

#define USAGE_MSG                                                              \
  "Usage: visualize_sorts bubble [--real] [-]\n"                               \
  "       visualize_sorts quick <distance|duration|frequency> [--real] [-]\n"  \
  "  --real : show real memory addresses instead of example addresses\n"       \
  "  -      : read lines \"name,distance,duration,frequency\" from stdin\n"

/* ------------------------------------------------------------------------ */
/* Printing memory                                                           */
/* ------------------------------------------------------------------------ */

/* The array being drawn. base is what we read the values from; real_base is the
 * real array, used for addresses (they differ only for the quick sort replay copy). */
typedef struct View {
  const BusLine *base;
  const BusLine *real_base;
  int len;
} View;

typedef struct Marker {
  const char *label;
  const BusLine *ptr;
} Marker;

static bool g_real_addresses = false;
static int g_col_width = MIN_COL_WIDTH;

static unsigned long long address_of(const View *view, const BusLine *ptr) {
  ptrdiff_t offset = (const char *)ptr - (const char *)view->base;
  if (g_real_addresses) {
    return (unsigned long long)(uintptr_t)((const char *)view->real_base +
                                           offset);
  }
  return FAKE_BASE + (unsigned long long)offset;
}

static int index_of(const View *view, const BusLine *ptr) {
  return (int)(ptr - view->base);
}

static void print_label(const char *label) { printf("  %-*s", LABEL_WIDTH, label); }

static void print_cell(const char *text) { printf("%-*s", g_col_width, text); }

static void print_address_row(const View *view) {
  char cell[CELL_BUF];
  print_label("address");
  for (int i = 0; i < view->len; i++) {
    snprintf(cell, sizeof(cell), "0x%llx", address_of(view, view->base + i));
    print_cell(cell);
  }
  printf("\n");
}

static void print_index_row(const View *view) {
  char cell[CELL_BUF];
  print_label("index");
  for (int i = 0; i < view->len; i++) {
    snprintf(cell, sizeof(cell), "[%d]", i);
    print_cell(cell);
  }
  printf("\n");
}

static void print_name_row(const View *view) {
  print_label("name");
  for (int i = 0; i < view->len; i++) {
    print_cell(view->base[i].name);
  }
  printf("\n");
}

static void print_key_row(const View *view, const char *label,
                          SortType sort_type) {
  char cell[CELL_BUF];
  print_label(label);
  for (int i = 0; i < view->len; i++) {
    snprintf(cell, sizeof(cell), "%d", get_key(view->base + i, sort_type));
    print_cell(cell);
  }
  printf("\n");
}

/* Marks cells first_index..last_index (inclusive) with `mark`. */
static void print_range_row(const View *view, const char *label,
                            int first_index, int last_index, const char *mark) {
  print_label(label);
  for (int i = 0; i < view->len; i++) {
    print_cell(i >= first_index && i <= last_index ? mark : "");
  }
  printf("\n");
}

static void print_marker_rows(const View *view, const Marker *markers,
                              int count) {
  for (int m = 0; m < count; m++) {
    int idx = index_of(view, markers[m].ptr);
    print_label(markers[m].label);
    if (idx >= 0 && idx < view->len) {
      for (int i = 0; i < view->len; i++) {
        print_cell(i == idx ? "^" : "");
      }
    } else {
      printf("(0x%llx, outside the array)", address_of(view, markers[m].ptr));
    }
    printf("\n");
  }
}

/* One-line summary of the array, e.g. [0x1000] alice | [0x1024] dan */
static void print_array_line(const char *title, const View *view) {
  printf("  %s ", title);
  for (int i = 0; i < view->len; i++) {
    printf("%s[0x%llx] %s", i > 0 ? " | " : "",
           address_of(view, view->base + i), view->base[i].name);
  }
  printf("\n");
}

static void print_lines_result(const BusLine *lines, int len) {
  for (int i = 0; i < len; i++) {
    printf("  %s,%d,%d,%d\n", lines[i].name, lines[i].distance,
           lines[i].duration, lines[i].frequency);
  }
}

static void print_intro(const View *view) {
  printf("sizeof(BusLine) = %zu bytes (0x%zx): name[%d] + padding + 3 ints.\n",
         sizeof(BusLine), sizeof(BusLine), NAME_LEN);
  printf("So for a BusLine *p, p + 1 is the NEXT BusLine, %zu bytes later - "
         "not the next byte.\n",
         sizeof(BusLine));
  if (!g_real_addresses) {
    printf("Addresses are examples starting at 0x%llx; the distances between "
           "them are the real ones.\n",
           FAKE_BASE);
  }
  printf("\nInitial array in memory:\n");
  print_address_row(view);
  print_index_row(view);
  print_name_row(view);
  printf("\n");
}

static void print_rule(void) {
  printf("------------------------------------------------------------------"
         "----------\n");
}

/* ------------------------------------------------------------------------ */
/* Bubble sort: watching the real bus_bubble_sort through vis_strcmp          */
/* ------------------------------------------------------------------------ */

typedef struct BubbleTrace {
  bool active;
  View view;
  BusLine *start;
  BusLine *end;
  int pass;         /* the value of i in your loop, deduced from j restarting */
  int last_j;
  int comparisons;
  int swaps;
  bool swap_pending;
  int pending_j;
  char pending_left[NAME_LEN];
  char pending_right[NAME_LEN];
  bool mismatch;
} BubbleTrace;

static BubbleTrace g_bubble;

/* Called at the next comparison (or when the sort returns): by then your
 * swap_lines(start + j, start + j + 1) has already run, so we can show the result. */
static void finish_pending_swap(void) {
  if (!g_bubble.swap_pending) {
    return;
  }
  g_bubble.swap_pending = false;
  g_bubble.swaps++;
  const BusLine *left = g_bubble.start + g_bubble.pending_j;
  if (strcmp(left->name, g_bubble.pending_right) != 0 ||
      strcmp((left + 1)->name, g_bubble.pending_left) != 0) {
    printf("  MISMATCH: expected swap_lines to exchange %s and %s\n",
           g_bubble.pending_left, g_bubble.pending_right);
    g_bubble.mismatch = true;
  }
  print_array_line("after swap:", &g_bubble.view);
}

int vis_strcmp(const char *a, const char *b) {
  int result = strcmp(a, b); /* the real strcmp: this file has no hook macro */
  if (!g_bubble.active) {
    return result;
  }
  finish_pending_swap();

  /* name is the first field of BusLine, so a pointer to a name is also a
   * pointer to its BusLine (offsetof(BusLine, name) == 0). */
  const BusLine *j_ptr = (const BusLine *)(const void *)(a - offsetof(BusLine, name));
  const BusLine *j1_ptr = (const BusLine *)(const void *)(b - offsetof(BusLine, name));
  int j = (int)(j_ptr - g_bubble.start);
  int len = g_bubble.view.len;

  if (g_bubble.comparisons > 0 && j <= g_bubble.last_j) {
    g_bubble.pass++; /* j started again from 0: the outer loop moved to i + 1 */
  }
  g_bubble.last_j = j;
  g_bubble.comparisons++;

  /* Check that what we see matches the loops in bus_bubble_sort. */
  if (j1_ptr != j_ptr + 1 || j < 0 || j >= len - g_bubble.pass - 1) {
    printf("  MISMATCH: unexpected comparison of [%d] and [%d] in pass i=%d\n",
           j, (int)(j1_ptr - g_bubble.start), g_bubble.pass);
    g_bubble.mismatch = true;
  }

  print_rule();
  printf("i = %d, comparison #%d:  j = %d  ->  pointer start + %d = 0x%llx,  "
         "j + 1 -> 0x%llx\n",
         g_bubble.pass, g_bubble.comparisons, j, j,
         address_of(&g_bubble.view, j_ptr), address_of(&g_bubble.view, j1_ptr));
  printf("  (0x%llx + %zu bytes = 0x%llx: one BusLine further)\n",
         address_of(&g_bubble.view, j_ptr), sizeof(BusLine),
         address_of(&g_bubble.view, j1_ptr));
  print_address_row(&g_bubble.view);
  print_index_row(&g_bubble.view);
  print_name_row(&g_bubble.view);
  if (g_bubble.pass > 0) {
    print_range_row(&g_bubble.view, "already final", len - g_bubble.pass,
                    len - 1, "done");
  }
  Marker markers[] = {{"start", g_bubble.start},
                      {"end", g_bubble.end},
                      {"start + j", j_ptr},
                      {"start + j + 1", j1_ptr}};
  print_marker_rows(&g_bubble.view, markers, (int)(sizeof(markers) / sizeof(markers[0])));

  printf("  strcmp(\"%s\", \"%s\") = %d  ->  %s\n", a, b, result,
         result > 0 ? "> 0, SWAP" : "<= 0, no swap");
  if (result > 0) {
    printf("  swap_lines(0x%llx, 0x%llx): the two %zu-byte structs exchange "
           "contents; the pointers stay where they are.\n",
           address_of(&g_bubble.view, j_ptr),
           address_of(&g_bubble.view, j1_ptr), sizeof(BusLine));
    g_bubble.swap_pending = true;
    g_bubble.pending_j = j;
    snprintf(g_bubble.pending_left, NAME_LEN, "%s", a);
    snprintf(g_bubble.pending_right, NAME_LEN, "%s", b);
  }
  return result;
}

static int visualize_bubble(BusLine *lines, int len) {
  printf("=== bus_bubble_sort(start, end) - sort by name ===\n\n");
  memset(&g_bubble, 0, sizeof(g_bubble));
  g_bubble.view = (View){lines, lines, len};
  g_bubble.start = lines;
  g_bubble.end = lines + len - 1;
  print_intro(&g_bubble.view);
  printf("start = 0x%llx (first cell), end = 0x%llx (LAST cell, not one past it)\n",
         address_of(&g_bubble.view, g_bubble.start),
         address_of(&g_bubble.view, g_bubble.end));
  printf("In your code i and j are int counters; the pointers being compared are "
         "start + j and start + j + 1.\n\n");

  g_bubble.active = true;
  bus_bubble_sort(g_bubble.start, g_bubble.end); /* YOUR function */
  finish_pending_swap();
  g_bubble.active = false;

  if (g_bubble.comparisons == 0) {
    printf("Only one line: nothing to compare.\n");
  }
  int expected = len * (len - 1) / 2;
  if (g_bubble.comparisons != expected) {
    printf("MISMATCH: %d comparisons, expected n(n-1)/2 = %d\n",
           g_bubble.comparisons, expected);
    g_bubble.mismatch = true;
  }
  print_rule();
  printf("\nDone: %d comparisons, %d swaps.\n", g_bubble.comparisons,
         g_bubble.swaps);
  printf("is_sorted_by_name (from test_bus_lines.c): %s\n",
         is_sorted_by_name(lines, lines + len - 1) ? "yes" : "NO");
  printf("Sorted result:\n");
  print_lines_result(lines, len);
  if (g_bubble.mismatch) {
    printf("RESULT: MISMATCH between the visualization and your code\n");
    return EXIT_MISMATCH;
  }
  printf("RESULT: every step above was taken from your bus_bubble_sort as it ran\n");
  return EXIT_OK;
}

/* ------------------------------------------------------------------------ */
/* Quick sort: your recursion + your partition(), with each partition replayed */
/* ------------------------------------------------------------------------ */

typedef struct QuickTrace {
  BusLine *base;
  int len;
  SortType sort_type;
  const char *key_name;
  int partition_calls;
  int replay_steps;
  bool mismatch;
} QuickTrace;

static QuickTrace g_quick;

static void print_quick_table(const View *view, const BusLine *seg_start,
                              const BusLine *seg_end, const Marker *markers,
                              int count) {
  char key_label[CELL_BUF];
  snprintf(key_label, sizeof(key_label), "%s", g_quick.key_name);
  print_address_row(view);
  print_index_row(view);
  print_name_row(view);
  print_key_row(view, key_label, g_quick.sort_type);
  print_range_row(view, "segment", index_of(view, seg_start),
                  index_of(view, seg_end), "=====");
  print_marker_rows(view, markers, count);
}

/* Replays one call of your partition() on a copy, printing low/curr at each
 * step. Same statements as partition() in sort_bus_lines.c. */
static BusLine *replay_partition(const View *view, BusLine *start, BusLine *end,
                                 SortType sort_type) {
  if (start >= end) {
    return start;
  }
  BusLine *pivot = end;
  int pivot_key = get_key(pivot, sort_type);
  BusLine *low = start;
  printf("  pivot = end = 0x%llx (%s, %s %d);  low = start = 0x%llx\n",
         address_of(view, pivot), pivot->name, g_quick.key_name, pivot_key,
         address_of(view, low));
  for (BusLine *curr = start; curr < end; curr++) {
    int curr_key = get_key(curr, sort_type);
#ifdef VIS_INJECT_BUG /* only for testing that mismatches are detected */
    bool goes_left = curr_key <= pivot_key;
#else
    bool goes_left = curr_key < pivot_key;
#endif
    g_quick.replay_steps++;
    printf("\n  curr = 0x%llx [%d]: %s %d < pivot %d ?  %s\n",
           address_of(view, curr), index_of(view, curr), g_quick.key_name,
           curr_key, pivot_key, goes_left ? "yes" : "no");
    Marker markers[] = {{"start", start}, {"end / pivot", end}, {"low", low},
                        {"curr", curr}};
    print_quick_table(view, start, end, markers, 4);
    if (goes_left) {
      if (low != curr) {
        printf("  -> swap_lines(low=0x%llx, curr=0x%llx), then low++ -> 0x%llx\n",
               address_of(view, low), address_of(view, curr),
               address_of(view, low + 1));
      } else {
        printf("  -> swap_lines(low, curr) with low == curr (nothing moves), then "
               "low++ -> 0x%llx\n",
               address_of(view, low + 1));
      }
      swap_lines(low, curr); /* your swap_lines */
      low++;
    } else {
      printf("  -> stays on the right side; low stays at 0x%llx\n",
             address_of(view, low));
    }
  }
  printf("\n  loop done: swap_lines(low=0x%llx, pivot=0x%llx) puts the pivot in "
         "its final cell\n",
         address_of(view, low), address_of(view, pivot));
  swap_lines(low, pivot);
  Marker markers[] = {{"start", start}, {"end", end}, {"returned pivot", low}};
  print_quick_table(view, start, end, markers, 3);
  return low;
}

static bool same_lines(const BusLine *a, const BusLine *b, int len) {
  for (int i = 0; i < len; i++) {
    if (strcmp(a[i].name, b[i].name) != 0 || a[i].distance != b[i].distance ||
        a[i].duration != b[i].duration || a[i].frequency != b[i].frequency) {
      return false;
    }
  }
  return true;
}

/* Replays partition on a copy (to show it), then runs YOUR partition on the real
 * array and checks both ended the same. Returns your partition's pivot. */
static BusLine *checked_partition(BusLine *start, BusLine *end) {
  BusLine copy[MAX_LINES];
  memcpy(copy, g_quick.base, (size_t)g_quick.len * sizeof(BusLine));
  View copy_view = {copy, g_quick.base, g_quick.len};
  BusLine *copy_start = copy + (start - g_quick.base);
  BusLine *copy_end = copy + (end - g_quick.base);

  BusLine *replay_pivot =
      replay_partition(&copy_view, copy_start, copy_end, g_quick.sort_type);
  BusLine *real_pivot = partition(start, end, g_quick.sort_type); /* YOURS */
  g_quick.partition_calls++;

  bool same_pivot = (replay_pivot - copy) == (real_pivot - g_quick.base);
  bool same_array = same_lines(copy, g_quick.base, g_quick.len);
  if (!same_pivot || !same_array) {
    View real_view = {g_quick.base, g_quick.base, g_quick.len};
    printf("  MISMATCH with your partition(): it returned [%d], the replay [%d]%s\n",
           (int)(real_pivot - g_quick.base), (int)(replay_pivot - copy),
           same_array ? "" : ", and the arrays differ");
    print_array_line("your array:  ", &real_view);
    print_array_line("replay array:", &copy_view);
    g_quick.mismatch = true;
  } else {
    printf("  check: your partition() returned the same pivot (0x%llx) and left the "
           "array identical\n",
           address_of(&copy_view, replay_pivot));
  }
  return real_pivot;
}

/* Same structure as bus_quick_sort in sort_bus_lines.c. */
static void quick_visual(BusLine *start, BusLine *end, int depth) {
  View view = {g_quick.base, g_quick.base, g_quick.len};
  print_rule();
  printf("%*sbus_quick_sort(start = 0x%llx, end = 0x%llx)   [recursion depth %d]\n",
         2 * depth, "", address_of(&view, start), address_of(&view, end), depth);
  if (start >= end) {
    printf("  start >= end: 0 or 1 cells -> return\n");
    return;
  }
  BusLine *pivot = checked_partition(start, end);
  if (g_quick.mismatch) {
    return;
  }
  printf("  pivot = 0x%llx [%d] (%s) is now in its final place.\n",
         address_of(&view, pivot), index_of(&view, pivot), pivot->name);
  if (pivot > start) {
    printf("  left part:  [start, pivot - 1] = [0x%llx, 0x%llx]\n",
           address_of(&view, start), address_of(&view, pivot - 1));
  } else {
    printf("  pivot == start: no left part\n");
  }
  printf("  right part: [pivot + 1, end]   = [0x%llx, 0x%llx]%s\n",
         address_of(&view, pivot + 1), address_of(&view, end),
         pivot == end ? "  (empty: pivot + 1 is past end)" : "");
  if (pivot > start) {
    quick_visual(start, pivot - 1, depth + 1);
    if (g_quick.mismatch) {
      return;
    }
  }
  quick_visual(pivot + 1, end, depth + 1);
}

static int visualize_quick(BusLine *lines, int len, SortType sort_type,
                           const char *key_name) {
  printf("=== bus_quick_sort(start, end, %s) ===\n\n", key_name);
  memset(&g_quick, 0, sizeof(g_quick));
  g_quick.base = lines;
  g_quick.len = len;
  g_quick.sort_type = sort_type;
  g_quick.key_name = key_name;

  /* For the final check: run your bus_quick_sort, untouched, on a copy. */
  BusLine expected[MAX_LINES];
  memcpy(expected, lines, (size_t)len * sizeof(BusLine));
  bus_quick_sort(expected, expected + len - 1, sort_type);

  View view = {lines, lines, len};
  print_intro(&view);
  printf("Pointers: start/end = first and last cell of the current segment, "
         "pivot = end,\n"
         "low = where the next \"smaller than pivot\" line goes, curr = the line "
         "being examined.\n\n");

  quick_visual(lines, lines + len - 1, 0);

  print_rule();
  if (!g_quick.mismatch && !same_lines(lines, expected, len)) {
    printf("MISMATCH: the final array differs from running bus_quick_sort\n");
    g_quick.mismatch = true;
  }
  int (*is_sorted)(const BusLine *, const BusLine *) =
      sort_type == DISTANCE   ? is_sorted_by_distance
      : sort_type == DURATION ? is_sorted_by_duration
                              : is_sorted_by_frequency;
  printf("\nDone: %d partition calls, %d comparisons.\n", g_quick.partition_calls,
         g_quick.replay_steps);
  printf("is_sorted_by_%s (from test_bus_lines.c): %s\n", key_name,
         is_sorted(lines, lines + len - 1) ? "yes" : "NO");
  printf("Sorted result:\n");
  print_lines_result(lines, len);
  if (g_quick.mismatch) {
    printf("RESULT: MISMATCH between the visualization and your code\n");
    return EXIT_MISMATCH;
  }
  printf("RESULT: all %d partition steps matched your partition(), and the final "
         "array matches bus_quick_sort\n",
         g_quick.partition_calls);
  return EXIT_OK;
}

/* ------------------------------------------------------------------------ */
/* Input                                                                     */
/* ------------------------------------------------------------------------ */

static const BusLine DEMO_BUBBLE[] = {
    {"Dan", 10, 20, 5}, {"Alice", 20, 30, 10}, {"Charlie", 30, 40, 15}};

static const BusLine DEMO_QUICK[] = {
    {"4a", 100, 20, 10}, {"7", 3, 60, 15},   {"abc", 1, 10, 1},
    {"19", 500, 99, 50}, {"b2", 0, 45, 3},   {"x9", 42, 30, 7}};

/* Reads "name,distance,duration,frequency" lines (no range checks: this is a
 * visualization, e.g. "Dan" with a capital letter is fine here). Returns the
 * number of lines, or -1 on bad input. */
static int read_lines(FILE *in, BusLine *lines) {
  char buffer[INPUT_BUF_SIZE];
  int count = 0;
  int line_no = 0;
  while (fgets(buffer, sizeof(buffer), in) != NULL) {
    line_no++;
    if (strchr(buffer, '\n') == NULL && !feof(in)) {
      printf("Error: line %d is longer than %d characters\n", line_no,
             INPUT_BUF_SIZE - 2);
      return -1;
    }
    if (strspn(buffer, " \t\r\n") == strlen(buffer)) {
      continue; /* blank line */
    }
    if (count == MAX_LINES) {
      printf("Error: at most %d lines (the drawing gets too wide)\n", MAX_LINES);
      return -1;
    }
    BusLine *line = lines + count;
    char rest = '\0';
    int fields = sscanf(buffer, "%20[^,],%d,%d,%d %c", line->name,
                        &line->distance, &line->duration, &line->frequency,
                        &rest);
    if (fields != 4) {
      printf("Error: line %d should be <name>,<distance>,<duration>,<frequency> "
             "(name: 1-20 chars)\n",
             line_no);
      return -1;
    }
    count++;
  }
  if (count == 0) {
    printf("Error: no lines given\n");
    return -1;
  }
  return count;
}

static void set_column_width(const BusLine *lines, int len) {
  g_col_width = g_real_addresses ? 16 : MIN_COL_WIDTH;
  for (int i = 0; i < len; i++) {
    int needed = (int)strlen(lines[i].name) + 2;
    if (needed > g_col_width) {
      g_col_width = needed;
    }
  }
}

static bool parse_sort_type(const char *arg, SortType *out) {
  if (strcmp(arg, "distance") == 0) {
    *out = DISTANCE;
  } else if (strcmp(arg, "duration") == 0) {
    *out = DURATION;
  } else if (strcmp(arg, "frequency") == 0) {
    *out = FREQUENCY;
  } else {
    return false;
  }
  return true;
}

int main(int argc, char *argv[]) {
  if (argc < 2) {
    printf(USAGE_MSG);
    return EXIT_USAGE;
  }
  bool bubble = strcmp(argv[1], "bubble") == 0;
  bool quick = strcmp(argv[1], "quick") == 0;
  SortType sort_type = DISTANCE;
  const char *key_name = NULL;
  int next_arg = 2;
  if (quick) {
    if (argc < 3 || !parse_sort_type(argv[2], &sort_type)) {
      printf(USAGE_MSG);
      return EXIT_USAGE;
    }
    key_name = argv[2];
    next_arg = 3;
  } else if (!bubble) {
    printf(USAGE_MSG);
    return EXIT_USAGE;
  }
  bool from_stdin = false;
  for (int i = next_arg; i < argc; i++) {
    if (strcmp(argv[i], "--real") == 0) {
      g_real_addresses = true;
    } else if (strcmp(argv[i], "-") == 0) {
      from_stdin = true;
    } else {
      printf(USAGE_MSG);
      return EXIT_USAGE;
    }
  }

  BusLine lines[MAX_LINES];
  int len;
  if (from_stdin) {
    len = read_lines(stdin, lines);
    if (len < 0) {
      return EXIT_USAGE;
    }
  } else {
    const BusLine *demo = bubble ? DEMO_BUBBLE : DEMO_QUICK;
    len = bubble ? (int)(sizeof(DEMO_BUBBLE) / sizeof(DEMO_BUBBLE[0]))
                 : (int)(sizeof(DEMO_QUICK) / sizeof(DEMO_QUICK[0]));
    memcpy(lines, demo, (size_t)len * sizeof(BusLine));
  }
  set_column_width(lines, len);

  if (bubble) {
    return visualize_bubble(lines, len);
  }
  return visualize_quick(lines, len, sort_type, key_name);
}
