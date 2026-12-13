/* huji-bus route search: every way to get from one campus to another, from the
 * timetable, with one bus or with two buses and one transfer.
 *
 * The timetable is one array of ints, written by tools/pack_timetable.py into
 * data/timetable.bin. The page copies it into hb_tt_buffer() and calls hb_tt_load(),
 * which checks every count, index and range before anything reads it.
 *
 * Layout (little-endian int32, sections one after the other):
 *   header     HB_TT_HEADER ints: magic, version, services, legs, rows, pairs,
 *              direct, transfers, stops, total ints
 *   services   3 ints each: weekday mask (bit 0 = Sunday), first day, last day (yyyymmdd)
 *   legs       2 ints each: first row, number of rows
 *   rows       5 ints each: departure (minutes from midnight, may pass 1440),
 *              ride (minutes), km * 10, service, boarding stop (or -1)
 *              Within a leg, rows are ordered by departure, then by ride.
 *   pairs      6 ints each: from campus, to campus, first direct, direct count,
 *              first transfer, transfer count
 *   direct     2 ints each: ref (row of this line in trips.json), leg
 *   transfers  4 ints each: ref (index in trips.json), leg of bus 1, leg of bus 2, walk minutes
 *
 * A pair lists its direct lines and its transfers in the order of a timetable sign
 * (by line number), and the search returns routes in that order: sorting them by
 * arrival is the job of bus_quick_sort, not of this file. */
#ifndef HUJI_ROUTES_H
#define HUJI_ROUTES_H

#define HB_TT_MAGIC 0x54544248 /* "HBTT" */
#define HB_TT_VERSION 1
#define HB_TT_HEADER 10
#define HB_TT_MAX_INTS (1 << 18)   /* 1 MB of timetable */
#define HB_MAX_SERVICES 4096
#define HB_MAX_LEG_ROWS 4096       /* rows in one leg */
#define HB_MAX_PAIR_ROUTES 256     /* direct lines + transfers of one pair */
#define HB_MAX_OUT 64              /* routes one search may return */

#define HB_HORIZON_MIN 90          /* the first bus must leave within this many minutes */
#define HB_SLACK_MIN 20            /* drop routes this much slower than the fastest one */
#define HB_MIN_TRANSFER_MIN 3      /* to get off, cross and get on, on top of the walk */
#define HB_MAX_TRANSFER_WAIT 40    /* longest wait for the second bus */

/* Error codes (negative). */
#define HB_ERR_SIZE -1      /* total size, header or a section does not fit */
#define HB_ERR_MAGIC -2     /* not a timetable, or another version */
#define HB_ERR_RANGE -3     /* a value or an index out of range */
#define HB_ERR_ORDER -4     /* rows of a leg are not in time order */
#define HB_ERR_NOT_LOADED -5
#define HB_ERR_QUERY -6     /* bad campus, minute or limit */

enum { HB_DIRECT = 0, HB_TRANSFER = 1 };

/* One route, with the departure that gets you there first. Times are minutes from
 * midnight of the day you travel. */
typedef struct {
  int kind;  /* HB_DIRECT or HB_TRANSFER */
  int ref;   /* direct: row of the line in trips.json; transfer: its index there */
  int dep;   /* the (first) bus leaves */
  int arr;   /* you arrive */
  int ride1; /* minutes on the (first) bus */
  int xfer;  /* minutes from getting off bus 1 until bus 2 leaves (walk included) */
  int dep2;  /* bus 2 leaves, or -1 */
  int ride2; /* minutes on bus 2, or 0 */
  int km10;  /* distance in km * 10 */
  int stop;  /* the stop where you board, or -1 */
  int next;  /* the next departure of the same route that still gets you there, or -1 */
} HbRoute;

int *hb_tt_buffer(void);
int hb_tt_capacity(void);
int hb_tt_load(int n_ints);

/* Routes from campus `from` to campus `to` for someone at the stop at minute `now`
 * (0-1439) of a day. The day is given as yyyymmdd and weekday (0 = Sunday), and so
 * is the day before, for the trips that left yesterday after midnight. Returns the
 * number of routes written to hb_routes_out() (at most `limit`), or an error code. */
int hb_routes(int from, int to, int ymd, int wday, int ymd_before, int wday_before, int now, int limit);
const HbRoute *hb_routes_out(void);
int hb_sizeof_route(void);

#endif
