/* huji-bus route search. See routes.h for the timetable layout.
 *
 * For each direct line, and for each pair of lines with a transfer, the search looks
 * at every departure in the next HB_HORIZON_MIN minutes and keeps the one that
 * arrives first. For a transfer, each departure of bus 1 is matched with the bus 2
 * that arrives first among those you can still catch (binary search for the first
 * one you can catch, then a short scan). Routes much slower than the fastest one are
 * dropped. Nothing here sorts: the routes come out in timetable order.
 *
 * No libc: the same file is compiled to WebAssembly (freestanding) and natively
 * (for the tests, also with AddressSanitizer). All memory is static. */
#include "routes.h"

typedef struct {
  int dep, ride, km10, stop;
} Dep;

typedef struct {
  int dep, arr, ride1, xfer, dep2, ride2, km10, stop;
} Option;

static int tt[HB_TT_MAX_INTS];
static int loaded = 0;

/* Pointers into tt, set by hb_tt_load. */
static int n_services, n_legs, n_rows, n_pairs, n_direct, n_transfers, n_stops;
static const int *services, *legs, *rows, *pairs, *direct, *transfers;

/* Per search. A leg gives up to two departures per row (today's trip, and yesterday's
 * after midnight), but at most one option per row: the two copies of a row are 1440
 * minutes apart, and an option must leave within HB_HORIZON_MIN minutes. */
static unsigned char runs[HB_MAX_SERVICES], ran_before[HB_MAX_SERVICES];
static Dep deps1[2 * HB_MAX_LEG_ROWS], deps2[2 * HB_MAX_LEG_ROWS];
static Option options[HB_MAX_LEG_ROWS];
static HbRoute found[HB_MAX_PAIR_ROUTES];
static HbRoute out[HB_MAX_OUT];

int *hb_tt_buffer(void) { return tt; }
int hb_tt_capacity(void) { return HB_TT_MAX_INTS; }
const HbRoute *hb_routes_out(void) { return out; }
int hb_sizeof_route(void) { return (int)sizeof(HbRoute); }

/* ---------- loading: nothing is trusted until it is checked ---------- */

static int in_range(int v, int lo, int hi) { return v >= lo && v <= hi; }

/* Is [first, first + count) inside a table of `size` entries? Written so that it
 * cannot overflow. */
static int fits(int first, int count, int size) {
  return first >= 0 && count >= 0 && first <= size && count <= size - first;
}

static int check_rows(void) {
  for (int r = 0; r < n_rows; r++) {
    const int *row = rows + 5 * r;
    if (!in_range(row[0], 0, 2 * 1440 - 1) || !in_range(row[1], 0, 1440) || !in_range(row[2], 0, 100000) ||
        !in_range(row[3], 0, n_services - 1) || !in_range(row[4], -1, n_stops - 1)) {
      return HB_ERR_RANGE;
    }
  }
  for (int l = 0; l < n_legs; l++) {
    int first = legs[2 * l], count = legs[2 * l + 1];
    if (!fits(first, count, n_rows) || count > HB_MAX_LEG_ROWS) {
      return HB_ERR_RANGE;
    }
    for (int r = first + 1; r < first + count; r++) {
      const int *a = rows + 5 * (r - 1), *b = rows + 5 * r;
      if (a[0] > b[0] || (a[0] == b[0] && a[1] > b[1])) {
        return HB_ERR_ORDER;
      }
    }
  }
  return 0;
}

static int check_pairs(void) {
  for (int p = 0; p < n_pairs; p++) {
    const int *pr = pairs + 6 * p;
    if (!in_range(pr[0], 0, 15) || !in_range(pr[1], 0, 15) || !fits(pr[2], pr[3], n_direct) ||
        !fits(pr[4], pr[5], n_transfers) || pr[3] + pr[5] > HB_MAX_PAIR_ROUTES) {
      return HB_ERR_RANGE;
    }
  }
  for (int d = 0; d < n_direct; d++) {
    if (direct[2 * d] < 0 || !in_range(direct[2 * d + 1], 0, n_legs - 1)) {
      return HB_ERR_RANGE;
    }
  }
  for (int t = 0; t < n_transfers; t++) {
    const int *tr = transfers + 4 * t;
    if (tr[0] < 0 || !in_range(tr[1], 0, n_legs - 1) || !in_range(tr[2], 0, n_legs - 1) || !in_range(tr[3], 0, 60)) {
      return HB_ERR_RANGE;
    }
  }
  return 0;
}

int hb_tt_load(int n_ints) {
  loaded = 0;
  if (!in_range(n_ints, HB_TT_HEADER, HB_TT_MAX_INTS)) {
    return HB_ERR_SIZE;
  }
  if (tt[0] != HB_TT_MAGIC || tt[1] != HB_TT_VERSION) {
    return HB_ERR_MAGIC;
  }
  n_services = tt[2], n_legs = tt[3], n_rows = tt[4], n_pairs = tt[5];
  n_direct = tt[6], n_transfers = tt[7], n_stops = tt[8];
  if (tt[9] != n_ints || !in_range(n_services, 0, HB_MAX_SERVICES) || !in_range(n_stops, 0, 1 << 20)) {
    return HB_ERR_SIZE;
  }
  /* Each section must fit in what is left; sizes are checked before they are multiplied. */
  const int sizes[6][2] = {{n_services, 3}, {n_legs, 2}, {n_rows, 5}, {n_pairs, 6}, {n_direct, 2}, {n_transfers, 4}};
  const int *starts[6];
  int at = HB_TT_HEADER;
  for (int s = 0; s < 6; s++) {
    int count = sizes[s][0], width = sizes[s][1];
    if (count < 0 || count > (n_ints - at) / width) {
      return HB_ERR_SIZE;
    }
    starts[s] = tt + at;
    at += count * width;
  }
  if (at != n_ints) {
    return HB_ERR_SIZE;
  }
  services = starts[0], legs = starts[1], rows = starts[2];
  pairs = starts[3], direct = starts[4], transfers = starts[5];
  for (int s = 0; s < n_services; s++) {
    if (!in_range(services[3 * s], 0, 127)) {
      return HB_ERR_RANGE;
    }
  }
  int err = check_rows();
  if (err == 0) {
    err = check_pairs();
  }
  loaded = err == 0;
  return err;
}

/* ---------- the search ---------- */

/* Which services run on a day: its weekday is in the mask and the date is in range. */
static void active(int ymd, int wday, unsigned char *on) {
  for (int s = 0; s < n_services; s++) {
    const int *sv = services + 3 * s;
    on[s] = (sv[0] & (1 << wday)) != 0 && ymd >= sv[1] && ymd <= sv[2];
  }
}

/* Departures of one leg that run today, in time order. A trip of yesterday's service
 * that leaves after midnight (minute >= 1440) runs today at minute - 1440. Both lists
 * are already in order, so they are merged. When today's and yesterday's trips leave
 * at the same minute with the same ride, both stay, today's first; every reader below
 * keeps the first of equal departures. */
static int todays(int leg, Dep *dst) {
  const int *first = rows + 5 * legs[2 * leg];
  int count = legs[2 * leg + 1], i = 0, j = 0, n = 0;
  for (;;) {
    while (i < count && !runs[first[5 * i + 3]]) {
      i++;
    }
    while (j < count && !(ran_before[first[5 * j + 3]] && first[5 * j] >= 1440)) {
      j++;
    }
    if (i >= count && j >= count) {
      return n;
    }
    const int *a = i < count ? first + 5 * i : 0, *b = j < count ? first + 5 * j : 0;
    int take_a = a && (!b || a[0] < b[0] - 1440 || (a[0] == b[0] - 1440 && a[1] <= b[1]));
    const int *row = take_a ? a : b;
    Dep d = {take_a ? row[0] : row[0] - 1440, row[1], row[2], row[4]};
    if (take_a) {
      i++;
    } else {
      j++;
    }
    dst[n++] = d;
  }
}

/* First index with dep >= t. */
static int lower_bound(const Dep *list, int n, int t) {
  int lo = 0, hi = n;
  while (lo < hi) {
    int mid = lo + (hi - lo) / 2;
    if (list[mid].dep < t) {
      lo = mid + 1;
    } else {
      hi = mid;
    }
  }
  return lo;
}

/* One option per departure in the horizon. */
static int direct_options(const Dep *d, int n, int now) {
  int k = 0;
  for (int i = lower_bound(d, n, now); i < n && d[i].dep <= now + HB_HORIZON_MIN; i++) {
    Option o = {d[i].dep, d[i].dep + d[i].ride, d[i].ride, 0, -1, 0, d[i].km10, d[i].stop};
    options[k++] = o;
  }
  return k;
}

/* For each departure of bus 1, the bus 2 that arrives first among those you can
 * still catch after getting off, walking and HB_MIN_TRANSFER_MIN more minutes. */
static int transfer_options(const Dep *b1, int n1, const Dep *b2, int n2, int walk, int now) {
  int k = 0;
  for (int i = lower_bound(b1, n1, now); i < n1 && b1[i].dep <= now + HB_HORIZON_MIN; i++) {
    int off = b1[i].dep + b1[i].ride, ready = off + walk + HB_MIN_TRANSFER_MIN;
    const Dep *best = 0;
    for (int j = lower_bound(b2, n2, ready); j < n2 && b2[j].dep <= ready + HB_MAX_TRANSFER_WAIT; j++) {
      if (!best || b2[j].dep + b2[j].ride < best->dep + best->ride) {
        best = b2 + j;
      }
      if (b2[j].dep > best->dep + best->ride) {
        break; /* a bus that leaves after the best one arrives cannot arrive earlier */
      }
    }
    if (best) {
      Option o = {b1[i].dep, best->dep + best->ride, b1[i].ride, best->dep - off, best->dep, best->ride,
                  b1[i].km10 + best->km10, b1[i].stop};
      options[k++] = o;
    }
  }
  return k;
}

/* The option that arrives first (on a tie, the one that leaves later: less waiting),
 * and the next departure after it. Returns 0 if there is no option. */
static int finish(int kind, int ref, int n, HbRoute *r) {
  const Option *best = 0;
  for (int i = 0; i < n; i++) {
    const Option *o = options + i;
    if (!best || o->arr < best->arr || (o->arr == best->arr && o->dep > best->dep)) {
      best = o;
    }
  }
  if (!best) {
    return 0;
  }
  int next = -1;
  for (int i = 0; i < n; i++) {
    if (options[i].dep > best->dep && (next < 0 || options[i].dep < next)) {
      next = options[i].dep;
    }
  }
  HbRoute route = {kind, ref, best->dep, best->arr, best->ride1, best->xfer, best->dep2, best->ride2,
                   best->km10, best->stop, next};
  *r = route;
  return 1;
}

int hb_routes(int from, int to, int ymd, int wday, int ymd_before, int wday_before, int now, int limit) {
  if (!loaded) {
    return HB_ERR_NOT_LOADED;
  }
  if (!in_range(now, 0, 1439) || !in_range(limit, 1, HB_MAX_OUT) || !in_range(wday, 0, 6) ||
      !in_range(wday_before, 0, 6)) {
    return HB_ERR_QUERY;
  }
  const int *pr = 0;
  for (int p = 0; p < n_pairs && !pr; p++) {
    if (pairs[6 * p] == from && pairs[6 * p + 1] == to) {
      pr = pairs + 6 * p;
    }
  }
  if (!pr) {
    return HB_ERR_QUERY;
  }
  active(ymd, wday, runs);
  active(ymd_before, wday_before, ran_before);

  int n_found = 0;
  for (int d = pr[2]; d < pr[2] + pr[3]; d++) {
    int n = todays(direct[2 * d + 1], deps1);
    n_found += finish(HB_DIRECT, direct[2 * d], direct_options(deps1, n, now), found + n_found);
  }
  for (int t = pr[4]; t < pr[4] + pr[5]; t++) {
    const int *tr = transfers + 4 * t;
    int n1 = todays(tr[1], deps1), n2 = todays(tr[2], deps2);
    n_found += finish(HB_TRANSFER, tr[0], transfer_options(deps1, n1, deps2, n2, tr[3], now), found + n_found);
  }
  if (n_found == 0) {
    return 0;
  }

  /* Keep the routes that are not much slower than the fastest one. If too many are
   * left, tighten the margin a minute at a time (a linear count each time). */
  int fastest = found[0].arr;
  for (int i = 1; i < n_found; i++) {
    if (found[i].arr < fastest) {
      fastest = found[i].arr;
    }
  }
  int slack = HB_SLACK_MIN;
  for (;;) {
    int kept = 0;
    for (int i = 0; i < n_found; i++) {
      kept += found[i].arr <= fastest + slack;
    }
    if (slack == 0 || kept <= limit) {
      break;
    }
    slack--;
  }
  int n_out = 0;
  for (int i = 0; i < n_found && n_out < limit; i++) {
    if (found[i].arr <= fastest + slack) {
      out[n_out++] = found[i];
    }
  }
  return n_out;
}
