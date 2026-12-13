/*
 * vis_hook.h - force-included ONLY when building sort_bus_lines.c for the visualizer:
 *
 *     gcc ... -include vis_hook.h -c sort_bus_lines.c
 *
 * It redirects the strcmp calls inside bus_bubble_sort to vis_strcmp (defined in
 * visualize_sorts.c). vis_strcmp calls the real strcmp, so the sort behaves exactly
 * the same; it just also gets to see the two pointers your code is comparing.
 *
 * sort_bus_lines.c itself is not edited, and the normal build (sort_lines,
 * libbuslines.so) does not use this header at all.
 */
#ifndef VIS_HOOK_H
#define VIS_HOOK_H

#include <string.h> /* include first, so the macro below does not touch its declarations */

int vis_strcmp(const char *a, const char *b);

#undef strcmp
#define strcmp vis_strcmp

#endif /* VIS_HOOK_H */
