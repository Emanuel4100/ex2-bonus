#!/usr/bin/env python3
"""Mutation testing for the C code of this project.

The tests pass. But would they fail if the code were wrong? To find out, this script
makes one small change (a "mutant") to a C file at a time: a `<` becomes `<=`, a `+`
becomes `-`, a constant grows by one, an `if` condition is negated, a statement is
deleted. It builds the project and runs the tests of the part that uses the file.

  killed       a test failed (or the program hung): the tests noticed the change
  survived     every test still passed: a test is missing
  explained    it survived, but no test can catch it, and tools/explained_mutants.txt
               says why: the program behaves exactly the same ("equivalent"), or the
               line runs only when malloc fails
  stillborn    the change did not compile (-Werror), so it is not counted

Usage:
  python3 tools/mutate.py                 all targets
  python3 tools/mutate.py sort routes     some targets
  python3 tools/mutate.py -j 4 --report docs/MUTATION.md

Exit status 1 if a mutant survived that is not explained.
"""
import argparse
import concurrent.futures
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPLAINED = os.path.join(ROOT, "tools", "explained_mutants.txt")

PYTEST = "python3 -m pytest -q -x -p no:cacheprovider"


@dataclass(frozen=True)
class Suite:
    directory: str
    build: str
    test: str


PART_A = Suite("part_a/bus_lines", "make -s all", PYTEST)
PART_B = Suite("part_b", "make -s all", PYTEST)
FIB = Suite("part_a/fib", "make -s all", PYTEST)
# Leaks do not fail a test, so for main.c the valgrind check is part of its tests.
VALGRIND = Suite(".", "true", "python3 tools/valgrind_check.py sort_lines")
PART_C = Suite(
    "part_c/huji-bus",
    "make -s wasm build/libsort_native.so build/libroutes_native.so build/routes_check data/timetable.bin",
    f"node --test tests/*.test.mjs && {PYTEST} tests",
)

# name: (file, the test suites that use it)
TARGETS = {
    "sort": ("part_a/bus_lines/sort_bus_lines.c", [PART_A, PART_B]),
    "ex2_tests": ("part_a/bus_lines/test_bus_lines.c", [PART_A]),
    "main": ("part_a/bus_lines/main.c", [PART_A, VALGRIND]),
    "fib": ("part_a/fib/fib.c", [FIB]),
    "routes": ("part_c/huji-bus/c/routes.c", [PART_C]),
}


# ---------------------------------------------------------------- making mutants

def code_mask(src):
    """A copy of src in which everything that is not code is blanked out: comments,
    string and character constants, and preprocessor lines, except for the value of a
    `#define NAME number`. Positions do not move, so a match in the mask is a place
    to change in src."""
    out = list(src)
    i, n = 0, len(src)
    line_start = True
    while i < n:
        c = src[i]
        if line_start and c == "#":
            end = i
            while end < n and (src[end] != "\n" or src[end - 1] == "\\"):
                end += 1
            define = re.match(r"#define\s+\w+\s+(\d+)\b", src[i:end])
            for k in range(i, end):
                keep = define and i + define.start(1) <= k < i + define.end(1)
                if not keep:
                    out[k] = " "
            i = end
            continue
        if c in " \t":
            i += 1
            continue
        line_start = c == "\n"
        if src.startswith("//", i):
            end = src.find("\n", i)
            end = n if end < 0 else end
        elif src.startswith("/*", i):
            end = src.index("*/", i) + 2
        elif c in "\"'":
            end = i + 1
            while src[end] != c:
                end += 2 if src[end] == "\\" else 1
            end += 1
        else:
            i += 1
            continue
        for k in range(i, end):
            if src[k] != "\n":
                out[k] = " "
        i = end
    return "".join(out)


@dataclass
class Mutant:
    target: str
    file: str
    line: int
    col: int        # 1-based column of the change: a line can hold the same number twice
    line_text: str  # the line as written, trimmed
    change: str     # e.g. "< -> <="
    start: int
    end: int
    new: str
    status: str = ""
    killed_by: str = ""

    def where(self):
        return f"{self.file}:{self.line}:{self.col}"

    def key(self):
        """How tools/explained_mutants.txt names it. With the position and the text of
        the line, an entry stops matching (and the mutant shows up again) if the code moves."""
        return (self.where(), self.line_text, self.change)

    def apply(self, src):
        return src[: self.start] + self.new + src[self.end:]


# Operator, then what it becomes. Relational operators move their boundary by one or
# flip, which is what an off-by-one bug looks like.
OPERATORS = {
    "<=": ["<"], ">=": [">"], "<": ["<="], ">": [">="],
    "==": ["!="], "!=": ["=="],
    "&&": ["||"], "||": ["&&"],
    "++": ["--"], "--": ["++"],
    "+=": ["-="], "-=": ["+="],
    "+": ["-"], "-": ["+"],
}
OPERATOR_RE = re.compile(r"->|<<|>>|<=|>=|==|!=|&&|\|\||\+\+|--|\+=|-=|[<>+\-]")
NUMBER_RE = re.compile(r"(?<![\w.])\d+(?![\w.])")
IF_RE = re.compile(r"\bif\s*\(")
STATEMENT_RE = re.compile(r"^[ \t]*(\S[^\n]*;)[ \t]*$", re.M)


def other_numbers(value):
    if value == 0:
        return [1]
    if value == 1:
        return [0, 2]
    return [value - 1, value + 1]


def closing_paren(mask, open_at):
    depth = 0
    for k in range(open_at, len(mask)):
        if mask[k] == "(":
            depth += 1
        elif mask[k] == ")":
            depth -= 1
            if depth == 0:
                return k
    raise ValueError("unbalanced parentheses")


def make_mutants(target, path):
    src = open(os.path.join(ROOT, path)).read()
    mask = code_mask(src)
    found = []

    def add(start, end, new, change):
        line = src.count("\n", 0, start) + 1
        col = start - src.rfind("\n", 0, start)
        text = src.splitlines()[line - 1].strip()
        found.append(Mutant(target, path, line, col, text, change, start, end, new))

    for m in OPERATOR_RE.finditer(mask):
        for new in OPERATORS.get(m.group(), []):
            add(m.start(), m.end(), new, f"{m.group()} -> {new}")
    for m in NUMBER_RE.finditer(mask):
        for new in other_numbers(int(m.group())):
            add(m.start(), m.end(), str(new), f"{m.group()} -> {new}")
    for m in IF_RE.finditer(mask):
        close = closing_paren(mask, m.end() - 1)
        cond = src[m.end(): close]
        add(m.end(), close, f"!({cond})", "negate if")
    for m in STATEMENT_RE.finditer(mask):
        stmt = m.group(1)
        if stmt.count("(") == stmt.count(")") and not stmt.startswith(("for", "}")):
            add(m.start(1), m.end(1), "", "delete statement")
    return sorted(found, key=lambda mu: (mu.start, mu.change))


# ---------------------------------------------------------------- running them

def run(cmd, cwd, timeout):
    """Runs cmd; on a timeout kills it with everything it started (node --test starts
    a process per test file, and a mutant can make one loop forever)."""
    p = subprocess.Popen(cmd, shell=True, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         start_new_session=True)
    try:
        output, _ = p.communicate(timeout=timeout)
        return p.returncode, output
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        return None, "timeout"


def failing_test(output):
    """Name of the test that failed, from pytest or node --test output."""
    m = re.search(r"^FAILED (\S+)", output, re.M) or re.search(r"^not ok \d+ - (.+)$", output, re.M)
    if m:
        return m.group(1).split(" - ")[0]
    return "crash or error"


class Worker:
    """A private copy of the project, so several mutants can run at once."""

    def __init__(self, k):
        self.dir = os.path.join(tempfile.gettempdir(), f"mutate-{os.getpid()}-{k}")
        shutil.rmtree(self.dir, ignore_errors=True)
        skip = shutil.ignore_patterns(".git", "build", "__pycache__", ".pytest_cache", "node_modules",
                                      "*.so", "sort_lines", "visualize_sorts")
        shutil.copytree(ROOT, self.dir, ignore=skip)

    def check(self, mutant, suites, timeout):
        path = os.path.join(self.dir, mutant.file)
        original = open(path).read()
        try:
            self._write(path, mutant.apply(original))
            for s in suites:
                code, _ = run(s.build, os.path.join(self.dir, s.directory), 300)
                if code != 0:
                    return "stillborn", ""
            for s in suites:
                code, output = run(s.test, os.path.join(self.dir, s.directory), timeout)
                if code is None:
                    return "killed", f"{s.directory}: timeout (the program hung)"
                if code != 0:
                    return "killed", f"{s.directory}: {failing_test(output)}"
            return "survived", ""
        finally:
            self._write(path, original)

    @staticmethod
    def _write(path, text):
        with open(path, "w") as f:
            f.write(text)
        now = time.time()
        os.utime(path, (now, now))  # make sure `make` sees the change


def load_explained():
    known = {}
    for line in open(EXPLAINED):
        if line.strip() and not line.startswith("#"):
            where, text, change, why = [part.strip() for part in line.split(" | ")]
            known[(where, text, change)] = why
    return known


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("targets", nargs="*", metavar="target", help=", ".join(TARGETS))
    ap.add_argument("-j", type=int, default=os.cpu_count() or 2, help="mutants run at once")
    ap.add_argument("--list", action="store_true", help="only list the mutants")
    ap.add_argument("--report", help="write a Markdown report to this file")
    args = ap.parse_args()
    names = args.targets or list(TARGETS)
    unknown = set(names) - set(TARGETS)
    if unknown:
        ap.error(f"unknown target {', '.join(sorted(unknown))}; choose from {', '.join(TARGETS)}")

    mutants = [mu for name in names for mu in make_mutants(name, TARGETS[name][0])]
    if args.list:
        for mu in mutants:
            print(f"{mu.where()}: {mu.change}: {mu.line_text}")
        print(f"{len(mutants)} mutants")
        return 0

    explained = load_explained()
    workers = [Worker(k) for k in range(args.j)]
    print(f"{len(mutants)} mutants in {len(names)} files, {len(workers)} at a time")

    # The tests must pass before anything is changed, and they set the time limit.
    timeouts = {}
    for name in names:
        start = time.time()
        for s in TARGETS[name][1]:
            for cmd in (s.build, s.test):
                code, output = run(cmd, os.path.join(workers[0].dir, s.directory), 600)
                if code != 0:
                    sys.exit(f"the tests fail before any change ({s.directory}: {cmd}):\n{output[-2000:]}")
        timeouts[name] = max(60, 5 * (time.time() - start))

    free = list(workers)
    with concurrent.futures.ThreadPoolExecutor(len(workers)) as pool:
        pending = {}
        queue = list(mutants)
        done = 0
        while queue or pending:
            while queue and free:
                mu, w = queue.pop(0), free.pop()
                fut = pool.submit(w.check, mu, TARGETS[mu.target][1], timeouts[mu.target])
                pending[fut] = (mu, w)
            finished, _ = concurrent.futures.wait(pending, return_when=concurrent.futures.FIRST_COMPLETED)
            for fut in finished:
                mu, w = pending.pop(fut)
                free.append(w)
                mu.status, mu.killed_by = fut.result()
                if mu.status == "survived" and mu.key() in explained:
                    mu.status = "explained"
                done += 1
                if mu.status in ("survived", "explained"):
                    print(f"[{done}/{len(mutants)}] {mu.status}: {mu.where()}: {mu.change}: {mu.line_text}")
                elif done % 50 == 0:
                    print(f"[{done}/{len(mutants)}]", flush=True)
    for w in workers:
        shutil.rmtree(w.dir, ignore_errors=True)

    table = summary(names, mutants)
    print("\n" + table)
    if args.report:
        write_report(args.report, table, mutants, explained)
    survivors = [mu for mu in mutants if mu.status == "survived"]
    return 1 if survivors else 0


def summary(names, mutants):
    rows = ["| file | mutants | killed | explained | survived | did not compile | score |",
            "|---|---|---|---|---|---|---|"]
    for name in names + ["total"]:
        mine = [mu for mu in mutants if name in ("total", mu.target)]
        count = {s: sum(mu.status == s for mu in mine) for s in ("killed", "explained", "survived", "stillborn")}
        valid = count["killed"] + count["survived"]
        score = f"{100 * count['killed'] / valid:.1f}%" if valid else "-"
        label = "**total**" if name == "total" else f"`{TARGETS[name][0]}`"
        rows.append(f"| {label} | {len(mine) - count['stillborn']} | {count['killed']} | {count['explained']} "
                    f"| {count['survived']} | {count['stillborn']} | {score} |")
    return "\n".join(rows)


def write_report(path, table, mutants, explained):
    lines = ["# Mutation testing", "",
             "Generated by `python3 tools/mutate.py --report " + path + "`. "
             "Score = killed / (killed + survived); explained mutants are not counted.", "",
             table, ""]
    for status, title in (("survived", "Survived (a test is missing)"),
                          ("explained", "Explained (no test can catch them)")):
        group = [mu for mu in mutants if mu.status == status]
        if group:
            lines += [f"## {title}", ""]
            for mu in group:
                why = explained.get(mu.key(), "")
                lines.append(f"- `{mu.where()}` `{mu.line_text}`: {mu.change}" + (f". {why}" if why else ""))
            lines.append("")
    killers = {}
    for mu in mutants:
        if mu.status == "killed":
            killers[mu.killed_by] = killers.get(mu.killed_by, 0) + 1
    lines += ["## Which tests killed the mutants", "", "| test | mutants |", "|---|---|"]
    for test, count in sorted(killers.items(), key=lambda kv: -kv[1]):
        lines.append(f"| `{test}` | {count} |")
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    sys.exit(main())
