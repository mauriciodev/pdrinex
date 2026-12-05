"""Tests for the public pdrinex API, run against both engines where they apply."""

import math
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

import pdrinex

DATA = Path(__file__).parent / "data"
OBS = DATA / "obs_rnx3.rnx"
OBS2 = DATA / "obs_rnx2.21o"
NAV = DATA / "nav_rnx3.rnx"
NAV2_GPS = DATA / "nav_rnx2_gps.21n"
SP3 = DATA / "orbits.sp3"

ENGINES = ["cpp", "python"]


def test_version_is_set():
    assert isinstance(pdrinex.__version__, str) and pdrinex.__version__


# ------------------------------------------------------------------ OBS (both engines)


@pytest.mark.parametrize("engine", ENGINES)
def test_read_obs(engine):
    df = pdrinex.read_obs(OBS, engine=engine)
    assert list(df.columns) == ["observable", "observableid", "satellite", "epoch"]
    assert df["epoch"].nunique() == 3
    assert df["epoch"].min() == pd.Timestamp("2021-03-09 00:00:00")
    assert df.attrs["approx_position"] == pytest.approx(
        [4289663.4011, -4018945.7498, -2467135.8382]
    )
    assert "RINEX VERSION / TYPE" in df.attrs["header"][0]
    assert df["observable"].dtype == float
    assert pd.api.types.is_string_dtype(df["satellite"])
    assert pd.api.types.is_string_dtype(df["observableid"])
    first = df[(df["satellite"] == "C19") & (df["epoch"] == df["epoch"].min())]
    assert first["observable"].iloc[0] == pytest.approx(22953502.063)


def _first_epoch_values(df, sat):
    rows = df[(df["satellite"] == sat) & (df["epoch"] == df["epoch"].min())]
    return dict(zip(rows["observableid"], rows["observable"]))


@pytest.mark.parametrize("engine", ENGINES)
def test_read_obs_fixed_columns_large_values_and_blanks(engine):
    # Regression: the Python reader used to strip the line before cutting 16-char fields,
    # which dropped the first digit of values >= 1e8 and shifted fields after a blank one.
    df = pdrinex.read_obs(OBS, engine=engine)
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


@pytest.mark.core
def test_read_obs_engines_agree_exactly():
    cpp = pdrinex.read_obs(OBS, engine="cpp")
    py = pdrinex.read_obs(OBS, engine="python")
    py["epoch"] = py["epoch"].astype("datetime64[ns]")
    pd.testing.assert_frame_equal(cpp, py, check_exact=True)
    assert cpp.attrs["header"] == py.attrs["header"]
    assert cpp.attrs["approx_position"] == py.attrs["approx_position"]


def test_read_obs_rinex2_with_cpp_engine():
    df = pdrinex.read_obs(OBS2)
    assert df["epoch"].nunique() == 3
    e01 = _first_epoch_values(df, "E01")
    assert e01["L1"] == pytest.approx(143583142.705)
    assert "C2" not in e01  # blank
    assert e01["S8"] == pytest.approx(45.200)  # last field, 4th wrapped line
    assert df.attrs["obs_types"] == {"*": [
        "C1", "C2", "C5", "C7", "C8", "L1", "L2", "L5", "L7", "L8",
        "P1", "P2", "S1", "S2", "S5", "S7", "S8"]}


# ------------------------------------------------------------------ NAV


@pytest.mark.parametrize("engine", ENGINES)
def test_read_nav(engine):
    df = pdrinex.read_nav(NAV, engine=engine)
    assert list(df.columns) == ["ephemeris", "satellite", "epoch"]
    assert list(df["satellite"]) == ["E31", "E19", "E21"]
    assert df["satellite"].dtype == pdrinex.read_obs(OBS, engine=engine)["satellite"].dtype
    assert (df["epoch"] == datetime(2021, 3, 8, 23, 50)).all()
    assert all(len(e) == 28 for e in df["ephemeris"])


@pytest.mark.core
def test_read_nav_cpp_values_are_floats():
    df = pdrinex.read_nav(NAV, engine="cpp")
    e19 = df[df["satellite"] == "E19"]["ephemeris"].iloc[0]
    assert e19[:5] == pytest.approx(
        [2.220427850261e-04, 9.492850949755e-12, 0.0, 31.0, -30.4375])


def test_read_nav_python_keeps_strings_and_signs():
    # Regression: stripping before cutting 19-char fields moved a '-' to the previous value.
    df = pdrinex.read_nav(NAV, engine="python")
    e19 = df[df["satellite"] == "E19"]["ephemeris"].iloc[0]
    assert e19[:7] == [
        "2.220427850261e-04", "9.492850949755e-12", "0.000000000000e+00",
        "3.100000000000e+01", "-3.043750000000e+01", "2.898335013001e-09",
        "6.231509194799e-01",
    ]


@pytest.mark.core
def test_read_nav_engines_agree_on_values():
    cpp = pdrinex.read_nav(NAV, engine="cpp")
    py = pdrinex.read_nav(NAV, engine="python")
    for a, b in zip(cpp["ephemeris"], py["ephemeris"]):
        expected = [float(s) if s else math.nan for s in b]
        assert all((math.isnan(x) and math.isnan(y)) or x == y for x, y in zip(a, expected))
    assert cpp.attrs["header"] == py.attrs["header"]


def test_read_nav_rinex2_with_cpp_engine():
    df = pdrinex.read_nav(NAV2_GPS)
    assert list(df["satellite"]) == ["G01"] * 3
    assert df["epoch"].iloc[0] == pd.Timestamp("2021-03-09 02:00:00")


# ------------------------------------------------------------------ engine selection


def test_unknown_engine_rejected():
    with pytest.raises(ValueError, match="engine must be"):
        pdrinex.read_obs(OBS, engine="fortran")


def test_auto_falls_back_to_python_without_extension(monkeypatch):
    monkeypatch.setattr(pdrinex, "_core", None)
    df = pdrinex.read_obs(OBS)
    # The Python reader's dtype: what pandas infers from datetimes ([us] on pandas 3, [ns] on 2).
    assert df["epoch"].dtype == pd.Series([datetime(2021, 3, 9)]).dtype
    with pytest.raises(ImportError, match=r'pip install "pdrinex\[compiled\]"'):
        pdrinex.read_obs(OBS, engine="cpp")


def test_core_comes_from_pdrinex_compiled_with_matching_api():
    if pdrinex._core is None:
        pytest.skip("compiled core not installed")
    import pdrinex_compiled

    assert pdrinex._core is pdrinex_compiled._core
    assert pdrinex_compiled.API_VERSION == pdrinex.CORE_API_VERSION


def test_core_with_other_api_version_is_ignored_with_a_warning(monkeypatch):
    import sys
    import types

    fake = types.ModuleType("pdrinex_compiled")
    fake._core = types.SimpleNamespace(API_VERSION=pdrinex.CORE_API_VERSION + 1)
    monkeypatch.setitem(sys.modules, "pdrinex_compiled", fake)
    with pytest.warns(RuntimeWarning, match="using the pure-Python engine"):
        assert pdrinex._load_core() is None


def test_missing_core_means_pure_python(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "pdrinex_compiled", None)  # import fails
    assert pdrinex._load_core() is None


@pytest.mark.core
def test_cpp_read_nav_rejects_obs_file():
    with pytest.raises(ValueError, match="not a RINEX navigation file"):
        pdrinex.read_nav(OBS, engine="cpp")


@pytest.mark.core
def test_cpp_read_obs_rejects_nav_file():
    with pytest.raises(RuntimeError, match="not a RINEX observation file"):
        pdrinex.read_obs(NAV, engine="cpp")


# ------------------------------------------------------------------ SP3 / legacy


def test_read_sp3():
    df = pdrinex.read_sp3(SP3)
    assert list(df.columns) == ["satellite", "epoch", "X", "Y", "Z", "dt_s"]
    assert df["epoch"].nunique() == 3
    assert df["X"].abs().max() > 1e6  # converted from km to m


def test_legacy_class_still_importable():
    from pdrinex import pdrinex as legacy

    obs, header, pos = legacy().readRinexObs(str(OBS))
    assert len(obs) == len(pdrinex.read_obs(OBS))
