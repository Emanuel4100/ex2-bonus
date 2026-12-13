"""pytest setup: build the visualizer (normal, bug-injected and sanitizer builds)
and part A's Python binding, which the tests use as an independent reference."""
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
PART_A = HERE.parent / "part_a" / "bus_lines"


def pytest_configure(config):
    subprocess.run(["make", "-s", "visualize_sorts", "visualize_sorts_buggy",
                    "visualize_sorts_asan"], cwd=HERE, check=True)
    subprocess.run(["make", "-s", "libbuslines.so"], cwd=PART_A, check=True)
