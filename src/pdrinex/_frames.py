"""Build the public DataFrames from the C++ core's output (pdrinex._core)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def _strings_are_object() -> bool:
    """True when pandas stores strings as object (pandas 2 without future.infer_string)."""
    return pd.Series(["a"]).dtype == object


def _codes_to_strings(codes: np.ndarray, table: list[str]):
    """Strings from codes, in the dtype a DataFrame built from Python strings gets.

    Take from a small object table (C-level). pandas 3 (and pandas 2 with future.infer_string)
    then wraps it in its "str" dtype. On plain pandas 2 the object array is already that dtype:
    passing it through pd.array(..., dtype="str") there re-checks every element, 8x slower
    (0.31 s vs 0.04 s for the two string columns of a 1.8M-row day).
    """
    strings = np.asarray(table, dtype=object)[codes]
    return strings if _strings_are_object() else pd.array(strings, dtype="str")


def _attach_header(df: pd.DataFrame, header: dict) -> pd.DataFrame:
    df.attrs["header"] = header["lines"]
    df.attrs["approx_position"] = header["approx_position"]
    df.attrs["rinex_version"] = header["version"]
    df.attrs["obs_types"] = header["obs_types"]
    return df


def obs_frame(cols: dict) -> pd.DataFrame:
    """Long-format observations from ``_core.read_obs_columns`` output.

    Columns match the pure-Python reader: ``observable``, ``observableid``, ``satellite``,
    ``epoch``. Epochs are ``datetime64[ns]`` in the file's time system.
    """
    df = pd.DataFrame(
        {
            "observable": cols["value"],
            "observableid": _codes_to_strings(cols["type"], cols["types"]),
            "satellite": _codes_to_strings(cols["sat"], cols["sats"]),
            "epoch": cols["epoch_ns"].view("datetime64[ns]"),
        },
        copy=False,
    )
    return _attach_header(df, cols["header"])


def nav_frame(data: dict) -> pd.DataFrame:
    """Navigation records from ``_core.read_rinex`` output.

    Columns: ``ephemeris`` (list of floats, record order, NaN for blank fields),
    ``satellite``, ``epoch`` (``datetime64[ns]``).
    """
    recs = data["records"]
    df = pd.DataFrame(
        {
            "ephemeris": [r["values"] for r in recs],
            "satellite": pd.array([r["sat"] for r in recs], dtype="str"),
            "epoch": np.array([r["epoch_ns"] for r in recs], dtype=np.int64).view("datetime64[ns]"),
        }
    )
    return _attach_header(df, data["header"])
