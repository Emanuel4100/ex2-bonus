"""pytest setup: build the C program and the shared library before tests are collected."""
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent


def pytest_configure(config):
    # Runs before test modules are imported, so `import bus_lines` finds a fresh libbuslines.so.
    subprocess.run(["make", "-s", "all"], cwd=HERE, check=True)
