import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session", autouse=True)
def build():
    """Builds wasm/sort.wasm and the native library from the same, unchanged sort_bus_lines.c."""
    subprocess.run(["make", "-s", "wasm", "build/libsort_native.so", "build/libroutes_native.so", "build/routes_check", "data/timetable.bin"], cwd=ROOT, check=True)
