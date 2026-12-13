#!/usr/bin/env python3
"""Runs every C program of the project under valgrind (memcheck) and fails on any
memory error or leak.

The programs are built again with -g -O0 into build/valgrind/, so valgrind can name
the line of any problem. Each case runs one program with one input, including the
paths that are easy to get wrong: bad input and recovery, end of input in the middle,
wrong arguments, the quick-sort worst case with 3,000 lines, and damaged timetables.

Usage: python3 tools/valgrind_check.py [program ...]    (needs gcc and valgrind)
  program: sort_lines, fib, visualize_sorts, visualize_sorts_buggy, routes_check
           (only the runs of these programs; all of them if none is given)
"""
import os
import random
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "valgrind")
A = os.path.join(ROOT, "part_a", "bus_lines")
FIB = os.path.join(ROOT, "part_a", "fib")
B = os.path.join(ROOT, "part_b")
C = os.path.join(ROOT, "part_c", "huji-bus")
TIMETABLE = os.path.join(C, "data", "timetable.bin")

VALGRIND = ["valgrind", "--tool=memcheck", "--leak-check=full", "--show-leak-kinds=all",
            "--errors-for-leak-kinds=all", "--track-origins=yes", "--error-exitcode=99"]
CFLAGS = ["-Werror", "-Wall", "-Wextra", "-Wvla", "-std=c99", "-g", "-O0"]

# fib.c has no main(): this one calls CFib the way fib_module.py does.
FIB_DRIVER = """#include <stdio.h>
#include "fib.h"
int main(void) {
  long long sum = 0;
  for (int n = -5; n <= 30; n++) {
    sum += CFib(n);
  }
  printf("%lld\\n", sum);
  return 0;
}
"""


def gcc(out, sources, extra=()):
    subprocess.run(["gcc", *CFLAGS, *extra, *sources, "-o", os.path.join(BUILD, out)], check=True)


def build():
    os.makedirs(BUILD, exist_ok=True)
    ex2 = [os.path.join(A, f) for f in ("sort_bus_lines.c", "test_bus_lines.c")]
    gcc("sort_lines", ex2 + [os.path.join(A, "main.c")])
    driver = os.path.join(BUILD, "fib_driver.c")
    with open(driver, "w") as f:
        f.write(FIB_DRIVER)
    gcc("fib", [driver, os.path.join(FIB, "fib.c")], ["-I" + FIB])
    # Part B compiles sort_bus_lines.c with -include vis_hook.h, as its Makefile does.
    for name, define in (("visualize_sorts", []), ("visualize_sorts_buggy", ["-DVIS_INJECT_BUG"])):
        objs = []
        for src, hook in ((ex2[0], True), (ex2[1], False), (os.path.join(B, "visualize_sorts.c"), False)):
            obj = os.path.join(BUILD, f"{name}_{os.path.basename(src)}.o")
            include = ["-include", os.path.join(B, "vis_hook.h")] if hook else []
            subprocess.run(["gcc", *CFLAGS, *define, "-I" + A, *include, "-c", src, "-o", obj], check=True)
            objs.append(obj)
        subprocess.run(["gcc", *CFLAGS, *objs, "-o", os.path.join(BUILD, name)], check=True)
    gcc("routes_check", [os.path.join(C, "c", "routes.c"), os.path.join(C, "tests", "routes_check.c")],
        ["-I" + os.path.join(C, "c")])


def cases():
    rng = random.Random(7)

    def lines(n, order=None):
        rows = [(f"l{rng.randint(1, 999)}x{i}", rng.randint(0, 1000), rng.randint(10, 100), rng.randint(1, 50))
                for i in range(n)]
        if order == "sorted":
            rows.sort(key=lambda r: r[2])
        elif order == "reversed":
            rows.sort(key=lambda r: -r[2])
        elif order == "equal":
            rows = [(f"a{i}", 5, 50, 5) for i in range(n)]
        return f"{n}\n" + "".join(f"{a},{b},{c},{d}\n" for a, b, c, d in rows)

    five = lines(5)
    for mode in ("name", "distance", "duration", "frequency", "test"):
        yield f"A sort_lines {mode}, 5 lines", ["sort_lines", mode], five
    bad = ("abc\n-3\n0\n2\nAB,10,10,10\ntoolongname1234567890xyz,1,1,1\nx,1001,10,10\nx,10,9,10\n"
           "x,10,10,51\nx,10\n,1,10,10\n" + "a" * 100 + "\nok1,10,20,30\nok2,0,100,1\n")
    yield "A sort_lines test, 1 line", ["sort_lines", "test"], "1\nab1,5,50,5\n"
    yield "A sort_lines bad input, then recovers", ["sort_lines", "duration"], bad
    yield "A sort_lines end of input before the count", ["sort_lines", "name"], ""
    yield "A sort_lines end of input in the middle", ["sort_lines", "test"], "3\naa,1,10,1\n"
    yield "A sort_lines no argument", ["sort_lines"], ""
    yield "A sort_lines wrong argument", ["sort_lines", "speed"], ""
    yield "A sort_lines too many arguments", ["sort_lines", "name", "x"], ""
    yield "A sort_lines duration, 3000 random lines", ["sort_lines", "duration"], lines(3000)
    yield "A sort_lines duration, 3000 sorted lines (quick sort worst case)", ["sort_lines", "duration"], lines(3000, "sorted")
    yield "A sort_lines test, 2000 reversed lines", ["sort_lines", "test"], lines(2000, "reversed")
    yield "A sort_lines test, 500 equal lines", ["sort_lines", "test"], lines(500, "equal")
    yield "A sort_lines name, 800 lines (bubble sort)", ["sort_lines", "name"], lines(800)
    yield "A CFib(-5..30)", ["fib"], ""

    yield "B bubble demo", ["visualize_sorts", "bubble"], ""
    yield "B bubble demo, real addresses", ["visualize_sorts", "bubble", "--real"], ""
    for key in ("distance", "duration", "frequency"):
        yield f"B quick {key} demo", ["visualize_sorts", "quick", key], ""
    sixteen = "".join(f"n{i},{rng.randint(0, 1000)},{rng.randint(10, 100)},{rng.randint(1, 50)}\n" for i in range(16))
    yield "B quick, 16 lines from stdin", ["visualize_sorts", "quick", "duration", "-", "--real"], sixteen
    yield "B bubble, 16 lines from stdin", ["visualize_sorts", "bubble", "-"], sixteen
    yield "B quick, 17 lines (too many)", ["visualize_sorts", "quick", "distance", "-"], sixteen + "x,1,10,1\n"
    yield "B bubble, bad lines from stdin", ["visualize_sorts", "bubble", "-"], "a,b,c\n" + "z" * 300 + "\n,,,\nok,1,10,1\n"
    yield "B no arguments", ["visualize_sorts"], ""
    yield "B quick without a key", ["visualize_sorts", "quick"], ""
    yield "B unknown flag", ["visualize_sorts", "bubble", "--fast"], ""
    yield "B buggy build (reports MISMATCH)", ["visualize_sorts_buggy", "quick", "distance"], ""

    queries = []
    for _ in range(400):
        d = rng.randint(13, 31)
        queries.append(f"{rng.randint(0, 2)} {rng.randint(0, 2)} {20261200 + d} {rng.randint(0, 6)} "
                       f"{20261200 + d - 1} {rng.randint(0, 6)} {rng.randint(0, 1439)} {rng.randint(1, 20)}\n")
    yield "C 400 random route searches", ["routes_check", TIMETABLE], "".join(queries)
    yield "C 300 damaged timetables", ["routes_check", TIMETABLE, "fuzz", "11", "300"], ""
    yield "C timetable file missing", ["routes_check", os.path.join(BUILD, "missing.bin")], ""


def main():
    only = set(sys.argv[1:])
    build()
    log_path = os.path.join(BUILD, "valgrind.log")
    failed = 0
    total = 0
    for name, (program, *args), stdin in cases():
        if only and program not in only:
            continue
        total += 1
        cmd = VALGRIND + [f"--log-file={log_path}", os.path.join(BUILD, program), *args]
        run = subprocess.run(cmd, input=stdin, capture_output=True, text=True)
        log = open(log_path).read()
        errors = int(re.search(r"ERROR SUMMARY: (\d+) errors", log).group(1))
        heap = re.search(r"total heap usage: ([\d,]+) allocs, ([\d,]+) frees", log)
        in_use = re.search(r"in use at exit: ([\d,]+) bytes", log)
        in_use = in_use.group(1) if in_use else "0"
        ok = errors == 0 and run.returncode != 99 and in_use == "0"
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}: {errors} errors, {heap.group(1)} allocs / {heap.group(2)} frees, "
              f"{in_use} bytes in use at exit")
        if not ok:
            print(log[-4000:])
    print(f"\n{total - failed} of {total} runs clean (no memory errors, nothing left allocated)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
