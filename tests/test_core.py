"""Tests for the compiled core (pdrinex_compiled._core, used as pdrinex._core). Expected
values were read by hand from the fixture files in tests/data/.

Skipped on a pure-Python install; PDRINEX_REQUIRE_CORE=1 turns that into an error (see
tests/conftest.py)."""

import math
from pathlib import Path

import pytest

import pdrinex

core = pdrinex._core
pytestmark = pytest.mark.core

DATA = Path(__file__).parent / "data"
OBS3 = DATA / "obs_rnx3.rnx"
OBS2 = DATA / "obs_rnx2.21o"
NAV3 = DATA / "nav_rnx3.rnx"
NAV2_GPS = DATA / "nav_rnx2_gps.21n"
NAV2_GLO = DATA / "nav_rnx2_glo.21g"

RNX2_TYPES = ["C1", "C2", "C5", "C7", "C8", "L1", "L2", "L5", "L7", "L8",
              "P1", "P2", "S1", "S2", "S5", "S7", "S8"]


def read(path):
    return core.read_rinex(str(path))


def sat_values(epoch, sat):
    return next(o["values"] for o in epoch["observations"] if o["sat"] == sat)


def same(a, b):
    """Element-wise equality treating NaN == NaN."""
    return len(a) == len(b) and all(
        (math.isnan(x) and math.isnan(y)) or x == pytest.approx(y) for x, y in zip(a, b)
    )


NaN = float("nan")

# ------------------------------------------------------------------ RINEX 3 OBS


def test_rnx3_obs_epochs_and_time():
    d = read(OBS3)
    assert d["type"] == "obs"
    assert len(d["epochs"]) == 3
    first = d["epochs"][0]
    assert first["time"] == "2021-03-09 00:00:00.0000000"
    assert first["flag"] == 0
    assert first["num_sats"] == 26 == len(first["observations"])


def test_rnx3_header_obs_types():
    h = read(OBS3)["header"]
    assert h["version"] == "3.04"
    assert h["type"] == "O" and h["system"] == "M"
    assert h["obs_types"]["C"] == ["C2I", "C6I", "C7I", "L2I", "L6I", "L7I", "S2I", "S6I", "S7I"]
    assert len(h["obs_types"]["R"]) == 15  # continuation line included


def test_rnx3_obs_blank_fields_are_nan_and_values_align():
    first = read(OBS3)["epochs"][0]
    assert same(sat_values(first, "C19"), [
        22953502.063, 22953480.473, NaN,
        119524963.147, 97123737.998, NaN,
        47.600, 49.000, NaN,
    ])
    r01 = sat_values(first, "R01")
    assert len(r01) == 15  # one per R obs type, trailing blanks included as NaN
    assert r01[5] == pytest.approx(106661482.985)  # L1C
    assert math.isnan(r01[4])  # C3X blank


def test_rnx3_obs_matches_pure_reader():
    d = read(OBS3)
    types = d["header"]["obs_types"]
    rows = set()
    for e in d["epochs"]:
        for o in e["observations"]:
            for t, v in zip(types[o["sat"][0]], o["values"]):
                if not math.isnan(v):
                    rows.add((e["time"][:19], o["sat"], t, round(v, 3)))
    df = pdrinex.read_obs(OBS3)
    pure = {
        (str(ep), s, t, round(v, 3))
        for ep, s, t, v in zip(df["epoch"], df["satellite"], df["observableid"], df["observable"])
    }
    assert rows == pure


# ------------------------------------------------------------------ RINEX 2 OBS


def test_rnx2_obs_reads_epochs_and_continued_satellite_list():
    d = read(OBS2)
    assert d["header"]["obs_types"] == {"*": RNX2_TYPES}
    assert len(d["epochs"]) == 3
    first = d["epochs"][0]
    assert first["time"] == "2021-03-09 00:00:00.0000000"
    sats = [o["sat"] for o in first["observations"]]
    assert len(sats) == 22
    assert sats[:2] == ["E01", "E07"]
    assert sats[-1] == "R13"  # from the continuation line


def test_rnx2_obs_values_across_wrapped_lines():
    e01 = sat_values(read(OBS2)["epochs"][0], "E01")
    assert same(e01, [
        27322943.008, NaN, 27322940.598, 27322938.223, 27322939.391,       # C1..C8
        143583142.705, NaN, 107221237.771, 110018296.986, 108619768.496,   # L1..L8
        NaN, NaN, 44.800, NaN, 42.700,                                     # P1 P2 S1 S2 S5
        40.300, 45.200,                                                    # S7 S8
    ])


# ------------------------------------------------------------------ NAV


def test_rnx3_nav_fixed_columns_and_signs():
    d = read(NAV3)
    assert d["type"] == "nav"
    recs = d["records"]
    assert [r["sat"] for r in recs] == ["E31", "E19", "E21"]
    assert recs[1]["time"] == "2021-03-08 23:50:00.0000000"
    e19 = recs[1]["values"]
    assert len(e19) == 28
    assert e19[:5] == pytest.approx(
        [2.220427850261e-04, 9.492850949755e-12, 0.0, 31.0, -30.4375])


def test_rnx2_gps_nav():
    recs = read(NAV2_GPS)["records"]
    assert [r["sat"] for r in recs] == ["G01", "G01", "G01"]
    assert recs[0]["time"] == "2021-03-09 02:00:00.0000000"
    assert len(recs[0]["values"]) == 31  # 3 + 7 lines x 4
    assert recs[0]["values"][:4] == pytest.approx(
        [7.455125451088e-04, -8.526512829121e-12, 0.0, 4.0])


def test_rnx2_glonass_nav_has_short_records():
    recs = read(NAV2_GLO)["records"]
    assert [r["sat"] for r in recs] == ["R01"] * 3
    assert recs[0]["time"] == "2021-03-09 00:15:00.0000000"
    assert all(len(r["values"]) == 15 for r in recs)  # 3 + 3 lines x 4
    assert recs[0]["values"][3] == pytest.approx(2.188408251953e04)


def test_nav_fortran_d_exponents(tmp_path):
    text = NAV3.read_text()
    header, body = text.split("END OF HEADER", 1)
    path = tmp_path / "d_exp.rnx"
    path.write_text(header + "END OF HEADER" + body.replace("e", "D"))
    assert read(path)["records"][1]["values"][4] == pytest.approx(-30.4375)


# ------------------------------------------------------------------ robustness


def test_hatanaka_file_is_rejected_clearly(tmp_path):
    path = tmp_path / "x.21d"
    path.write_text(
        "1.0                 COMPACT RINEX FORMAT                    CRINEX VERS   / TYPE\n"
        "RNX2CRX ver.4.0.7                       09-Mar-21 02:21     CRINEX PROG / DATE\n"
    )
    with pytest.raises(RuntimeError, match="line 1: Hatanaka-compressed"):
        read(path)


def test_missing_file_raises():
    with pytest.raises(RuntimeError, match="cannot open"):
        read(DATA / "does_not_exist.rnx")


def test_bad_number_reports_line(tmp_path):
    lines = OBS3.read_text().splitlines(keepends=True)
    i = next(i for i, l in enumerate(lines) if l.startswith("C19"))
    lines[i] = lines[i][:5] + "x" + lines[i][6:]
    path = tmp_path / "bad.rnx"
    path.write_text("".join(lines))
    with pytest.raises(RuntimeError, match=f"line {i + 1}: bad number"):
        read(path)


def test_truncated_file_raises_not_crashes(tmp_path):
    lines = OBS3.read_text().splitlines(keepends=True)
    path = tmp_path / "trunc.rnx"
    path.write_text("".join(lines[:205]))  # cut inside the first epoch
    with pytest.raises(RuntimeError, match="expected satellite observation line"):
        read(path)


def test_event_epochs_are_skipped(tmp_path):
    lines = OBS3.read_text().splitlines(keepends=True)
    i = next(i for i, l in enumerate(lines) if l.startswith(">"))
    event = [
        "> 2021 03 09 00 00 00.0000000  4  1\n",
        "comment inside event                                        COMMENT\n",
    ]
    path = tmp_path / "event.rnx"
    path.write_text("".join(lines[:i] + event + lines[i:]))
    assert len(read(path)["epochs"]) == 3


def test_crlf_line_endings(tmp_path):
    path = tmp_path / "crlf.rnx"
    path.write_bytes(OBS3.read_bytes().replace(b"\n", b"\r\n"))
    assert same(sat_values(read(path)["epochs"][0], "C19")[:2], [22953502.063, 22953480.473])
