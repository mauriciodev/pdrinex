"""Tests on real RBMC data downloaded from IBGE. Opt-in: uv run pytest -m network"""

import gzip
import math

import pandas as pd
import pytest

import pdrinex
from pdrinex import _core, hatanaka

pytestmark = [pytest.mark.network, pytest.mark.core]  # engine comparisons need the core


def assert_engines_match(path):
    cpp = pdrinex.read_obs(path, engine="cpp")
    py = pdrinex.read_obs(path, engine="python")
    py["epoch"] = py["epoch"].astype("datetime64[ns]")
    pd.testing.assert_frame_equal(cpp, py, check_exact=True)
    assert cpp.attrs == py.attrs
    return cpp


def test_engines_match_on_full_rinex2_day(rjni_2021_068, tmp_path):
    rnx = hatanaka.decompress_file(rjni_2021_068 / "rjni0681.21d", tmp_path / "rjni0681.21o")
    assert len(assert_engines_match(rnx)) == 1_309_997


def test_engines_match_on_full_rinex3_day(rjni_2021_068_crx_gz, tmp_path):
    rnx = tmp_path / "day.rnx"
    rnx.write_text(hatanaka.decompress(gzip.decompress(rjni_2021_068_crx_gz.read_bytes())))
    assert len(assert_engines_match(rnx)) == 1_788_002


@pytest.mark.parametrize("name", ["rjni0681.21n", "rjni0681.21g", "rjni0681.21l"])
def test_engines_match_on_rinex2_nav(rjni_2021_068, name):
    cpp = pdrinex.read_nav(rjni_2021_068 / name, engine="cpp")
    py = pdrinex.read_nav(rjni_2021_068 / name, engine="python")
    assert list(py["satellite"]) == list(cpp["satellite"])
    assert (py["epoch"].astype("datetime64[ns]") == cpp["epoch"]).all()
    for text, floats in zip(py["ephemeris"], cpp["ephemeris"]):
        as_float = [float(v.replace("D", "E")) if v else math.nan for v in text]
        assert as_float == pytest.approx(floats, nan_ok=True)


def test_archive_contents(rjni_2021_068):
    names = sorted(p.name for p in rjni_2021_068.iterdir())
    # Observations come Hatanaka-compressed (.21d); nav for GPS (n), GLONASS (g), Galileo (l).
    assert names == ["rjni0681.21d", "rjni0681.21g", "rjni0681.21l", "rjni0681.21n"]


def test_core_reads_rinex2_gps_nav(rjni_2021_068):
    d = _core.read_rinex(str(rjni_2021_068 / "rjni0681.21n"))
    assert d["type"] == "nav"
    assert d["header"]["version"].strip() == "2.11"
    assert len(d["records"]) == 387
