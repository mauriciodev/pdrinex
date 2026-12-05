"""Tests for the benchmark script benchmarks/bench.py."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA = Path(__file__).parent / "data"
BENCH = ROOT / "benchmarks" / "bench.py"


def run(*args):
    return subprocess.run(
        [sys.executable, str(BENCH), *args], capture_output=True, text=True
    )


def test_times_each_given_file():
    result = run(
        "--obs", str(DATA / "obs_rnx3.rnx"),
        "--nav", str(DATA / "nav_rnx3.rnx"),
        "--sp3", str(DATA / "orbits.sp3"),
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    lines = result.stdout.splitlines()
    assert [line.split()[0] for line in lines[:3]] == ["OBS", "NAV", "SP3"]
    assert "(3 rows)" in lines[1]  # three nav records in the fixture


def test_requires_at_least_one_file():
    result = run()
    assert result.returncode != 0
    assert "at least one" in result.stderr
