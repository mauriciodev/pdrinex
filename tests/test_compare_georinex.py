"""Smoke tests for benchmarks/compare_georinex.py (pdrinex readers only; georinex is not a
dependency, so its reader is only checked for a clear message when it is missing)."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).parent.parent
DATA = Path(__file__).parent / "data"
SCRIPT = ROOT / "benchmarks" / "compare_georinex.py"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)


@pytest.mark.parametrize("reader", [pytest.param("pdrinex-cpp", marks=pytest.mark.core),
                                    "pdrinex-python"])
@pytest.mark.parametrize("name", ["obs_rnx3.rnx", "obs_rnx3.crx"])
def test_pdrinex_readers_report_time_memory_and_values(tmp_path, reader, name):
    npy = tmp_path / "vals.npy"
    result = run(reader, str(DATA / name), "--runs", "1", "--save", str(npy))
    assert result.returncode == 0, result.stderr
    line = result.stdout.strip()
    assert line.startswith(reader) and " s  peak " in line and " MB  values " in line
    vals = np.load(npy)
    assert np.all(np.diff(vals) >= 0)  # sorted
    assert f"values {vals.size:,} " in line


@pytest.mark.core
def test_rnx_and_crx_give_identical_values(tmp_path):
    out = {}
    for name in ["obs_rnx3.rnx", "obs_rnx3.crx"]:
        npy = tmp_path / f"{name}.npy"
        assert run("pdrinex-cpp", str(DATA / name), "--runs", "1", "--save", str(npy)).returncode == 0
        out[name] = np.load(npy)
    assert np.array_equal(out["obs_rnx3.rnx"], out["obs_rnx3.crx"])


@pytest.mark.skipif(importlib.util.find_spec("georinex") is not None,
                    reason="georinex installed: the missing-package message is not reachable")
def test_georinex_missing_gives_a_clear_message():
    result = run("georinex", str(DATA / "obs_rnx3.rnx"), "--runs", "1")
    assert result.returncode != 0
    assert "georinex is not installed" in result.stderr
