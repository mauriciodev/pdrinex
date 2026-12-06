"""Tests for the pure-Python reader (pdrinex._pure): RINEX 2, shared pieces, RINEX 4 nav.

Behaviour shared with the C++ engine is also checked in test_api.py with both engines.
"""

import math
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

import pdrinex
from pdrinex import _pure
from pdrinex._pure import RinexError

DATA = Path(__file__).parent / "data"
OBS2 = DATA / "obs_rnx2.21o"
NAV2_GPS = DATA / "nav_rnx2_gps.21n"
NAV2_GLO = DATA / "nav_rnx2_glo.21g"
OBS3 = DATA / "obs_rnx3.rnx"
NAV3 = DATA / "nav_rnx3.rnx"


def lines_of(path):
    return path.read_text().splitlines()


def write(tmp_path, name, lines):
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n")
    return path


# ------------------------------------------------------------------ RINEX 2 OBS


@pytest.mark.core
def test_rinex2_obs_matches_cpp_exactly():
    cpp = pdrinex.read_obs(OBS2, engine="cpp")
    py = pdrinex.read_obs(OBS2, engine="python")
    pd.testing.assert_frame_equal(cpp, py, check_exact=True)
    assert cpp.attrs == py.attrs


def test_rinex2_obs_satellite_list_continues_after_12():
    df = pdrinex.read_obs(OBS2, engine="python")
    first = df[df["epoch"] == df["epoch"].min()]
    sats = list(dict.fromkeys(first["satellite"]))
    assert len(sats) == 22  # 12 on the epoch line + 10 on its continuation line
    assert sats[:2] == ["E01", "E07"] and sats[-1] == "R13"


def test_rinex2_obs_values_wrap_every_5_fields():
    df = pdrinex.read_obs(OBS2, engine="python")
    e01 = df[(df["satellite"] == "E01") & (df["epoch"] == df["epoch"].min())]
    values = dict(zip(e01["observableid"], e01["observable"]))
    assert values["C1"] == 27322943.008      # line 1, field 1
    assert "C2" not in values                # blank
    assert values["L1"] == 143583142.705     # line 2, field 1
    assert values["S8"] == 45.200            # line 4, field 2 (17th type)


def rinex2_obs_file(tmp_path, body):
    header = [line for line in lines_of(OBS2)
              if line[60:].startswith(("RINEX VERSION", "# / TYPES", "END OF HEADER"))]
    return write(tmp_path, "t.21o", header + body)


def obs_line(*values):
    return "".join(f"{v:14.3f}  " if v is not None else " " * 16 for v in values).rstrip()


@pytest.mark.core
def test_rinex2_obs_old_style_ids_and_two_digit_years(tmp_path):
    rows = [obs_line(*range(1, 6)), obs_line(*range(6, 11)), obs_line(*range(11, 16)),
            obs_line(16, 17)]
    path = rinex2_obs_file(tmp_path, [
        " 99 12 31 23 59 59.5000000  0  2  3G 5",  # "  3": blank system = GPS; "G 5": blank = 0
        *rows, *rows,
    ])
    df = pdrinex.read_obs(path, engine="python")
    assert set(df["satellite"]) == {"G03", "G05"}
    assert df["epoch"].iloc[0] == datetime(1999, 12, 31, 23, 59, 59, 500000)
    assert len(df) == 2 * 17
    cpp = pdrinex.read_obs(path, engine="cpp")
    pd.testing.assert_frame_equal(cpp, df, check_exact=True)


def test_rinex2_obs_skips_event_records(tmp_path):
    rows = [obs_line(*range(1, 6)), obs_line(*range(6, 11)), obs_line(*range(11, 16)),
            obs_line(16, 17)]
    path = rinex2_obs_file(tmp_path, [
        " 21  3  9  0  0  0.0000000  0  1G01",
        *rows,
        "                            4  2",  # header-information event: 2 records follow
        "event comment 1                                             COMMENT",
        "event comment 2                                             COMMENT",
        "",
        " 21  3  9  0  0 15.0000000  0  1G02",
        *rows,
    ])
    df = pdrinex.read_obs(path, engine="python")
    assert list(dict.fromkeys(df["satellite"])) == ["G01", "G02"]
    assert df["epoch"].nunique() == 2


def test_obs_without_epochs_gives_empty_frame(tmp_path):
    df = pdrinex.read_obs(rinex2_obs_file(tmp_path, []), engine="python")
    assert list(df.columns) == ["observable", "observableid", "satellite", "epoch"]
    assert len(df) == 0


def test_epochs_are_shared_per_epoch_but_one_per_row():
    df = pdrinex.read_obs(OBS2, engine="python")
    per_epoch = df.groupby("epoch").size()
    assert per_epoch.sum() == len(df) and len(per_epoch) == 3
    assert df["epoch"].dtype == "datetime64[ns]"  # as the C++ engine, on pandas 2 and 3


def test_rinex2_obs_errors_name_the_line(tmp_path):
    path = rinex2_obs_file(tmp_path, [" 21  3  9  0  0  0.0000000  0  2G01"])
    n_header = len(_pure.read_header(lines_of(path))[0]["lines"]) + 1  # + END OF HEADER
    with pytest.raises(RinexError, match=f"line {n_header + 1}: missing satellite"):
        pdrinex.read_obs(path, engine="python")
    path = rinex2_obs_file(tmp_path, [" 21  3  9  0  0  0.0000000  0  1G01",
                                      "  27322943.0x8"])
    with pytest.raises(RinexError, match="bad C1 value"):
        pdrinex.read_obs(path, engine="python")


# ------------------------------------------------------------------ RINEX 3 OBS (bulk parse)


def rinex3_obs_file(tmp_path, body):
    header = [line for line in lines_of(OBS3)
              if line[60:].startswith(("RINEX VERSION", "SYS / # / OBS", "END OF HEADER"))]
    return write(tmp_path, "t.rnx", header + body)


EPOCH3 = "> 2021 03 09 00 00  0.0000000  0  2"


def test_rinex3_obs_bulk_parse_keeps_file_order_and_each_systems_types(tmp_path):
    # S has 3 types: anything after its 3rd slot is not an observation and is ignored.
    path = rinex3_obs_file(tmp_path, [
        EPOCH3,
        "G01" + obs_line(1.5, None, 3.25, *range(4, 13)),
        "S22" + obs_line(7, 8, 9, 99, 99),
        EPOCH3.replace(" 0.0000000", "15.0000000"),
        "S22" + obs_line(None, None, 10),
        "G01",  # no values at all
    ])
    df = pdrinex.read_obs(path, engine="python")
    assert list(df["satellite"]) == ["G01"] * 11 + ["S22"] * 4
    assert list(df["observableid"][:3]) == ["C1C", "C2X", "C5X"]  # C2W blank
    assert list(df["observable"][:3]) == [1.5, 3.25, 4.0]
    assert list(df["observableid"][11:]) == ["C1C", "L1C", "S1C", "S1C"]
    assert list(df["observable"][11:]) == [7.0, 8.0, 9.0, 10.0]
    assert df["epoch"].nunique() == 2 and df["observable"].dtype == "float64"


def test_rinex3_obs_whitespace_only_field_is_blank(tmp_path):
    # A tab is not a space, so the vectorized pass rejects it and the per-field path runs.
    path = rinex3_obs_file(tmp_path, [
        EPOCH3,
        "G01" + obs_line(1, 2, 3),
        "S22" + "\t".rjust(14) + "  " + obs_line(5),
    ])
    df = pdrinex.read_obs(path, engine="python")
    assert list(df["observable"]) == [1.0, 2.0, 3.0, 5.0]
    assert list(df["observableid"]) == ["C1C", "C2W", "C2X", "L1C"]


def test_rinex3_obs_bad_value_names_its_line(tmp_path):
    path = rinex3_obs_file(tmp_path, [
        EPOCH3,
        "G01" + obs_line(1, 2),
        "S22" + obs_line(5) + "  12.5x0",
    ])
    n_header = len(_pure.read_header(lines_of(path))[0]["lines"]) + 1  # + END OF HEADER
    with pytest.raises(RinexError, match=f"line {n_header + 3}: bad L1C value: '12.5x0'"):
        pdrinex.read_obs(path, engine="python")


def test_rinex3_obs_epochs_keep_100_ns_seconds(tmp_path):
    # RINEX 3 seconds have 7 decimals: finer than a datetime's microsecond.
    path = rinex3_obs_file(tmp_path, ["> 2021 03 09 00 00 15.0000001  0  1",
                                      "G01" + obs_line(1)])
    df = pdrinex.read_obs(path, engine="python")
    assert df["epoch"].dtype == "datetime64[ns]"
    assert df["epoch"].iloc[0] == pd.Timestamp("2021-03-09 00:00:15.0000001")


@pytest.mark.core
def test_rinex3_obs_sub_microsecond_epochs_match_cpp(tmp_path):
    path = rinex3_obs_file(tmp_path, [
        "> 2021 03 09 00 00 15.0000001  0  1", "G01" + obs_line(1),
        "> 2021 03 09 23 59 59.9999999  0  1", "G01" + obs_line(2),
        "> 2200 12 31 23 59 60.5000000  0  1", "G01" + obs_line(3),  # leap second, last year
    ])
    pd.testing.assert_frame_equal(pdrinex.read_obs(path, engine="python"),
                                  pdrinex.read_obs(path, engine="cpp"), check_exact=True)


@pytest.mark.parametrize("epoch_line", ["> 2201 01 01 00 00  0.0000000  0  1",
                                        "> 1979 12 31 00 00  0.0000000  0  1",
                                        "> 2021 03 09 00 00 61.0000000  0  1",
                                        "> 2021 02 30 00 00  0.0000000  0  1"])
def test_obs_epoch_out_of_range(tmp_path, epoch_line):
    # Years 1980-2200 and seconds below 61, as the C++ engine; datetime64[ns] ends in 2262.
    path = rinex3_obs_file(tmp_path, [epoch_line, "G01" + obs_line(1)])
    with pytest.raises(RinexError, match="epoch out of range"):
        pdrinex.read_obs(path, engine="python")


def test_nav_and_sp3_epochs_are_ns():
    assert pdrinex.read_nav(NAV3, engine="python")["epoch"].dtype == "datetime64[ns]"
    assert pdrinex.read_nav(NAV2_GPS, engine="python")["epoch"].dtype == "datetime64[ns]"
    assert pdrinex.read_sp3(DATA / "orbits.sp3")["epoch"].dtype == "datetime64[ns]"


@pytest.mark.parametrize("make_file, body", [
    (rinex3_obs_file, [EPOCH3[:-1] + "1", "G01" + obs_line(1) + "  1.x",
                       "> garbage epoch line"]),
    # RINEX 2 header has 17 types: 4 lines per satellite; the error names the record's last.
    (rinex2_obs_file, [" 21  3  9  0  0  0.0000000  0  1G01", "  27322943.0x8", "", "", "",
                       " 21  3  9  0  0 15.0000000  x  1G01"]),
])
def test_obs_first_error_in_the_file_wins(tmp_path, make_file, body):
    # Values are parsed after the walk; a bad value before a broken line is still reported.
    path = make_file(tmp_path, body)
    n_header = len(_pure.read_header(lines_of(path))[0]["lines"]) + 1  # + END OF HEADER
    value_line = n_header + len(body) - 1  # the record just before the broken epoch line
    with pytest.raises(RinexError, match=f"line {value_line}: bad"):
        pdrinex.read_obs(path, engine="python")


# ------------------------------------------------------------------ RINEX 2 NAV


@pytest.mark.core
@pytest.mark.parametrize("path, system", [(NAV2_GPS, "G"), (NAV2_GLO, "R")])
def test_rinex2_nav_matches_cpp(path, system):
    cpp = pdrinex.read_nav(path, engine="cpp")
    py = pdrinex.read_nav(path, engine="python")
    assert list(py["satellite"]) == list(cpp["satellite"])
    assert all(s[0] == system for s in py["satellite"])
    pd.testing.assert_series_equal(py["epoch"], cpp["epoch"])
    for text, floats in zip(py["ephemeris"], cpp["ephemeris"]):
        as_float = [float(v.replace("D", "E")) if v else math.nan for v in text]
        assert as_float == pytest.approx(floats, nan_ok=True)
    assert py.attrs == cpp.attrs


def test_rinex2_nav_glonass_record():
    df = pdrinex.read_nav(NAV2_GLO, engine="python")
    first = df.iloc[0]
    assert first["satellite"] == "R01"
    assert first["epoch"] == datetime(2021, 3, 9, 0, 15)
    assert first["ephemeris"][:4] == ["7.610116153955e-05", "0.000000000000e+00",
                                      "1.728000000000e+05", "2.188408251953e+04"]
    assert len(first["ephemeris"]) == 15  # 3 + 3 lines x 4


# ------------------------------------------------------------------ RINEX 4 NAV (shares RINEX 3)


def test_rinex4_nav_reads_ephemerides_and_skips_other_records(tmp_path):
    v3 = lines_of(NAV3)
    end = next(i for i, line in enumerate(v3) if "END OF HEADER" in line)
    record = v3[end + 1:end + 9]  # first Galileo record: epoch line + 7 continuation lines
    header = ["     4.00           N: GNSS NAV DATA    M: MIXED            RINEX VERSION / TYPE",
              "                                                            END OF HEADER"]
    path = write(tmp_path, "nav4.rnx", header + [
        "> EPH E31 INAV", *record,
        "> ION G01 LNAV",
        "    2021 03 08 23 50 00 1.000000000000E-08 2.000000000000E-08 3.000000000000E-08",
        "     4.000000000000E-08 5.000000000000E-08 6.000000000000E-08 7.000000000000E-08",
        "> EPH E31 INAV", *record,
    ])
    df = pdrinex.read_nav(path, engine="python")
    v3df = pdrinex.read_nav(NAV3, engine="python")
    assert list(df["satellite"]) == ["E31", "E31"]
    assert df["ephemeris"].iloc[0] == v3df["ephemeris"].iloc[0]  # ION values not appended
    assert df.attrs["rinex_version"] == "4.00"


# ------------------------------------------------------------------ shared pieces


@pytest.mark.parametrize("raw, sat", [("G01", "G01"), ("  1", "G01"),
                                      ("G 1", "G01"), ("R12", "R12"), (" 12", "G12")])
def test_normalize_sat(raw, sat):
    assert _pure._normalize_sat(raw) == sat


@pytest.mark.parametrize("yy, year", [(80, 1980), (99, 1999), (0, 2000), (21, 2021), (79, 2079)])
def test_full_year(yy, year):
    assert _pure._full_year(yy) == year


def test_read_header_rinex2_and_rinex3():
    h2, start2 = _pure.read_header(lines_of(OBS2))
    assert (h2["version"], h2["type"], h2["system"]) == ("2.11", "O", "M")
    assert len(h2["obs_types"]["*"]) == 17
    assert lines_of(OBS2)[start2 - 1].rstrip().endswith("END OF HEADER")
    h3, _ = _pure.read_header(lines_of(OBS3))
    assert h3["version"] == "3.04" and "*" not in h3["obs_types"]
    assert h3["obs_types"]["R"][-1] == "S3X"  # continuation line of a 15-type system


def test_read_header_rinex2_count_mismatch():
    lines = [line for line in lines_of(OBS2)
             if line[60:].startswith(("RINEX VERSION", "# / TYPES", "END OF HEADER"))]
    lines[1] = "    18" + lines[1][6:]
    with pytest.raises(RinexError, match="count does not match"):
        _pure.read_header(lines)


def test_rejects_crinex_with_a_pointer_to_the_decoder():
    with pytest.raises(RinexError, match="line 1: .*pdrinex.hatanaka"):
        pdrinex.read_obs(DATA / "obs_rnx2.21d", engine="python")


def test_rejects_nav_file_as_obs():
    with pytest.raises(RinexError, match="not a RINEX observation file"):
        pdrinex.read_obs(NAV2_GPS, engine="python")


def test_line_endings_and_non_ascii_comments(tmp_path):
    comment = "estação São João \x85 é                                       COMMENT"
    lines = OBS2.read_text().splitlines()
    lines.insert(1, comment)
    path = tmp_path / "crlf.21o"
    path.write_bytes("\r\n".join(lines).encode("latin-1") + b"\r\n")
    df = pdrinex.read_obs(path, engine="python")
    ref = pdrinex.read_obs(OBS2, engine="python")
    pd.testing.assert_frame_equal(df, ref)
    assert df.attrs["header"][1] == comment + "\n"


def test_legacy_class_reads_rinex2():
    df, header, pos = pdrinex.pdrinex().readRinexObs(str(OBS2))
    assert len(df) == len(pdrinex.read_obs(OBS2, engine="python"))
    assert "RINEX VERSION / TYPE" in header[0]
    assert pos == pytest.approx(df.attrs["approx_position"])
    nav, nav_header = pdrinex.pdrinex().readRinexNav(str(NAV2_GPS))
    assert nav["satellite"].iloc[0].startswith("G")
