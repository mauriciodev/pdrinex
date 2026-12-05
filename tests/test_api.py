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


def _first_epoch_values(df, sat):
    rows = df[(df["satellite"] == sat) & (df["epoch"] == df["epoch"].min())]
    return dict(zip(rows["observableid"], rows["observable"]))


def test_read_obs_fixed_columns_large_values_and_blanks():
    # Regression: the reader used to strip the line before cutting 16-char fields, which
    # dropped the first digit of values >= 1e8 and shifted fields after a blank one.
    df = pdrinex.read_obs(OBS)
    c19 = _first_epoch_values(df, "C19")
    assert c19 == pytest.approx({
        "C2I": 22953502.063, "C6I": 22953480.473,          # C7I blank
        "L2I": 119524963.147, "L6I": 97123737.998,         # L7I blank
        "S2I": 47.600, "S6I": 49.000,                      # S7I blank
    })
    r01 = _first_epoch_values(df, "R01")
    assert r01["L1C"] == pytest.approx(106661482.985)
    assert r01["L1P"] == pytest.approx(106661289.996)
    assert "C3X" not in r01  # blank field
    assert r01["S2P"] == pytest.approx(41.100)


def test_read_nav():
    df = pdrinex.read_nav(NAV)
    assert list(df["satellite"]) == ["E31", "E19", "E21"]
    assert (df["epoch"] == datetime(2021, 3, 8, 23, 50)).all()
    # Galileo record: 8 lines, 4 values each except the first (3) and last (1-2).
    assert df["ephemeris"].iloc[0][0] == "-4.789810627699e-04"


def test_read_nav_fixed_columns_keep_signs():
    # Regression: stripping before cutting 19-char fields moved a '-' to the previous value.
    df = pdrinex.read_nav(NAV)
    e19 = df[df["satellite"] == "E19"]["ephemeris"].iloc[0]
    assert e19[:7] == [
        "2.220427850261e-04", "9.492850949755e-12", "0.000000000000e+00",
        "3.100000000000e+01", "-3.043750000000e+01", "2.898335013001e-09",
        "6.231509194799e-01",
    ]
    assert all(len(e) == 28 for e in df["ephemeris"])


def test_read_sp3():
    df = pdrinex.read_sp3(SP3)
    assert list(df.columns) == ["satellite", "epoch", "X", "Y", "Z", "dt_s"]
    assert df["epoch"].nunique() == 3
    assert df["X"].abs().max() > 1e6  # converted from km to m


def test_legacy_class_still_importable():
    from pdrinex import pdrinex as legacy

    obs, header, pos = legacy().readRinexObs(str(OBS))
    assert len(obs) == len(pdrinex.read_obs(OBS))
