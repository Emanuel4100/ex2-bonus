/* Runs c/routes.c natively, built with AddressSanitizer and UndefinedBehaviorSanitizer
 * (see the Makefile), so any read outside an array stops the program.
 *
 *   routes_check TIMETABLE            queries from stdin, one per line:
 *                                     from to ymd wday ymd_before wday_before now limit
 *                                     prints the count, then one line of 11 ints per route
 *   routes_check TIMETABLE fuzz SEED N  N timetables with random damage: each must be
 *                                     rejected by hb_tt_load, or searched without a crash */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "routes.h"

static int load_file(const char *path, int *dst, int cap) {
  FILE *f = fopen(path, "rb");
  if (!f) {
    return -1;
  }
  int n = (int)fread(dst, sizeof(int), (size_t)cap, f);
  fclose(f);
  return n;
}

static void print_routes(int n) {
  printf("%d\n", n);
  const HbRoute *r = hb_routes_out();
  for (int i = 0; i < n; i++) {
    printf("%d %d %d %d %d %d %d %d %d %d %d\n", r[i].kind, r[i].ref, r[i].dep, r[i].arr, r[i].ride1, r[i].xfer,
           r[i].dep2, r[i].ride2, r[i].km10, r[i].stop, r[i].next);
  }
}

static unsigned int seed;
static unsigned int rnd(void) { /* xorshift32 */
  seed ^= seed << 13;
  seed ^= seed >> 17;
  seed ^= seed << 5;
  return seed;
}

/* A damaged value: often small and near the edges, where off-by-one bugs live. */
static int bad_value(int old) {
  switch (rnd() % 6) {
    case 0: return -1;
    case 1: return 0;
    case 2: return old + 1;
    case 3: return old - 1;
    case 4: return (int)(rnd() % 4096);
    default: return (int)rnd();
  }
}

static int fuzz(const int *good, int n, unsigned int s, int rounds) {
  int accepted = 0, rejected = 0, routes = 0;
  seed = s ? s : 1;
  for (int k = 0; k < rounds; k++) {
    int *tt = hb_tt_buffer();
    memcpy(tt, good, sizeof(int) * (size_t)n);
    int hits = 1 + (int)(rnd() % 4), size = n;
    for (int h = 0; h < hits; h++) {
      int at = rnd() % 3 == 0 ? (int)(rnd() % HB_TT_HEADER) : (int)(rnd() % (unsigned int)n);
      tt[at] = bad_value(tt[at]);
    }
    if (rnd() % 10 == 0) {
      size = bad_value(size);
    }
    if (hb_tt_load(size) != 0) {
      rejected++;
      continue;
    }
    accepted++;
    for (int q = 0; q < 6; q++) {
      int got = hb_routes((int)(rnd() % 4), (int)(rnd() % 4), 20261214 + (int)(rnd() % 30), (int)(rnd() % 7),
                          20261213, (int)(rnd() % 7), (int)(rnd() % 1440), 1 + (int)(rnd() % 20));
      routes += got > 0 ? got : 0;
    }
  }
  printf("accepted %d rejected %d routes %d\n", accepted, rejected, routes);
  return 0;
}

int main(int argc, char **argv) {
  if (argc != 2 && argc != 5) {
    fprintf(stderr, "usage: %s TIMETABLE [fuzz SEED N]\n", argv[0]);
    return 2;
  }
  static int good[HB_TT_MAX_INTS];
  int n = load_file(argv[1], good, HB_TT_MAX_INTS);
  if (n <= 0) {
    fprintf(stderr, "cannot read %s\n", argv[1]);
    return 2;
  }
  if (argc == 5) {
    return fuzz(good, n, (unsigned int)strtoul(argv[3], NULL, 10), atoi(argv[4]));
  }
  memcpy(hb_tt_buffer(), good, sizeof(int) * (size_t)n);
  int err = hb_tt_load(n);
  if (err) {
    printf("load %d\n", err);
    return 1;
  }
  int q[8];
  while (scanf("%d %d %d %d %d %d %d %d", q, q + 1, q + 2, q + 3, q + 4, q + 5, q + 6, q + 7) == 8) {
    print_routes(hb_routes(q[0], q[1], q[2], q[3], q[4], q[5], q[6], q[7]));
  }
  return 0;
}
