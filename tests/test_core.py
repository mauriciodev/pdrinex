"""Smoke tests for the experimental C++ extension pdrinex._core."""

from pathlib import Path

import pytest

from pdrinex import _core as core  # must be built and shipped; never skip

DATA = Path(__file__).parent / "data"


def test_core_reads_rinex3_obs_epochs():
    d = core.read_rinex(str(DATA / "obs_rnx3.rnx"))
    assert d["type"] == "obs"
    assert len(d["epochs"]) == 3
    first = d["epochs"][0]
    assert first["num_sats"] == 26
    c19 = next(o for o in first["observations"] if o["sat"] == "C19")
    assert c19["values"][0] == pytest.approx(22953502.063)


def test_core_reads_nav_type():
    d = core.read_rinex(str(DATA / "nav_rnx3.rnx"))
    assert d["type"] == "nav"
    assert [r["sat"] for r in d["records"]] == ["E31", "E19", "E21"]


def test_core_missing_file_raises():
    with pytest.raises(RuntimeError):
        core.read_rinex(str(DATA / "does_not_exist.rnx"))
