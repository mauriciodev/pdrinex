"""Tests for the benchmark script benchmarks/bench.py."""

import subprocess
import sys

import pytest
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
    assert lines[0] == "engine: auto"
    assert [line.split()[0] for line in lines[1:4]] == ["OBS", "NAV", "SP3"]
    assert "(3 rows)" in lines[2]  # three nav records in the fixture


@pytest.mark.core
def test_engines_give_same_row_counts():
    rows = {}
    for engine in ("cpp", "python"):
        result = run("--engine", engine, "--obs", str(DATA / "obs_rnx3.rnx"))
        assert result.returncode == 0, result.stderr
        assert result.stdout.splitlines()[0] == f"engine: {engine}"
        rows[engine] = result.stdout.splitlines()[1].split("(")[1]
    assert rows["cpp"] == rows["python"]


def test_requires_at_least_one_file():
    result = run()
    assert result.returncode != 0
    assert "at least one" in result.stderr
