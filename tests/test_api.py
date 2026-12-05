"""Tests for the public pdrinex API (backed by the pure-Python reader)."""

from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

import pdrinex

DATA = Path(__file__).parent / "data"
OBS = DATA / "obs_rnx3.rnx"
NAV = DATA / "nav_rnx3.rnx"
SP3 = DATA / "orbits.sp3"


def test_version_is_set():
    assert isinstance(pdrinex.__version__, str) and pdrinex.__version__


def test_read_obs():
    df = pdrinex.read_obs(OBS)
    assert list(df.columns) == ["observable", "observableid", "satellite", "epoch"]
    assert df["epoch"].nunique() == 3
    assert df["epoch"].min() == pd.Timestamp("2021-03-09 00:00:00")
    assert df.attrs["approx_position"] == pytest.approx(
        [4289663.4011, -4018945.7498, -2467135.8382]
    )
    assert "RINEX VERSION / TYPE" in df.attrs["header"][0]
    assert df["observable"].dtype == float
    first = df[(df["satellite"] == "C19") & (df["epoch"] == df["epoch"].min())]
    assert first["observable"].iloc[0] == pytest.approx(22953502.063)


def test_read_nav():
    df = pdrinex.read_nav(NAV)
    assert list(df["satellite"]) == ["E31", "E19", "E21"]
    assert (df["epoch"] == datetime(2021, 3, 8, 23, 50)).all()
    # Galileo record: 8 lines, 4 values each except the first (3) and last (1-2).
    assert df["ephemeris"].iloc[0][0] == "-4.789810627699e-04"


def test_read_sp3():
    df = pdrinex.read_sp3(SP3)
    assert list(df.columns) == ["satellite", "epoch", "X", "Y", "Z", "dt_s"]
    assert df["epoch"].nunique() == 3
    assert df["X"].abs().max() > 1e6  # converted from km to m


def test_legacy_class_still_importable():
    from pdrinex import pdrinex as legacy

    obs, header, pos = legacy().readRinexObs(str(OBS))
    assert len(obs) == len(pdrinex.read_obs(OBS))
