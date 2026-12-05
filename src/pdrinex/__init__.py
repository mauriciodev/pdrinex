"""Fast GNSS file readers (RINEX, SP3) that return pandas DataFrames.

The public functions currently use the pure-Python reader (:mod:`pdrinex._pure`).
The C++ extension :mod:`pdrinex._core` is built and shipped but still
experimental; it will back these functions once its output matches the
pure-Python reader (see ROADMAP.md).
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from os import PathLike

import pandas as pd

from ._pure import pdrinex

try:
    __version__ = version("pdrinex")
except PackageNotFoundError:  # running from a source tree without installing
    __version__ = "0+unknown"

__all__ = ["pdrinex", "read_obs", "read_nav", "read_sp3", "__version__"]


def read_obs(path: str | PathLike[str]) -> pd.DataFrame:
    """Read a RINEX 3 observation file.

    Returns a long-format DataFrame with columns ``observable``,
    ``observableid``, ``satellite`` and ``epoch``. The header lines are in
    ``df.attrs["header"]`` and the approximate receiver position (ECEF XYZ, m)
    in ``df.attrs["approx_position"]``.
    """
    df, header, pos = pdrinex().readRinexObs(path)
    df.attrs["header"] = header
    df.attrs["approx_position"] = pos
    return df


def read_nav(path: str | PathLike[str]) -> pd.DataFrame:
    """Read a RINEX 3 navigation file.

    Returns a DataFrame with columns ``satellite``, ``epoch`` and
    ``ephemeris`` (list of the record's values, as strings). The header lines
    are in ``df.attrs["header"]``.
    """
    df, header = pdrinex().readRinexNav(path)
    df.attrs["header"] = header
    return df


def read_sp3(path: str | PathLike[str]) -> pd.DataFrame:
    """Read an SP3 precise orbit file.

    Returns a DataFrame with columns ``satellite``, ``epoch``, ``X``, ``Y``,
    ``Z`` (m) and ``dt_s`` (clock offset, s). The header lines are in
    ``df.attrs["header"]``.
    """
    df, header = pdrinex().readSP3(path)
    df.attrs["header"] = header
    return df
