"""Fast GNSS file readers (RINEX, SP3) that return pandas DataFrames.

RINEX files are read by the C++ core (:mod:`pdrinex._core`) when it is available, falling
back to the pure-Python reader (:mod:`pdrinex._pure`). Pass ``engine="python"`` or
``engine="cpp"`` to choose explicitly.
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from os import PathLike, fspath
from typing import Literal

import pandas as pd

from ._pure import pdrinex

try:
    from . import _core
except ImportError:  # extension not built (e.g. a source checkout without a build)
    _core = None

try:
    __version__ = version("pdrinex")
except PackageNotFoundError:  # running from a source tree without installing
    __version__ = "0+unknown"

__all__ = ["pdrinex", "read_obs", "read_nav", "read_sp3", "__version__"]

Engine = Literal["auto", "cpp", "python"]


def _use_cpp(engine: Engine) -> bool:
    if engine == "python":
        return False
    if engine not in ("auto", "cpp"):
        raise ValueError(f"engine must be 'auto', 'cpp' or 'python', not {engine!r}")
    if _core is None:
        if engine == "cpp":
            raise ImportError("pdrinex was installed without its C++ extension (pdrinex._core)")
        return False
    return True


def read_obs(path: str | PathLike[str], *, engine: Engine = "auto") -> pd.DataFrame:
    """Read a RINEX observation file (C++ engine: RINEX 2 and 3; Python engine: RINEX 3).

    Returns a long-format DataFrame with one row per non-blank observation and columns
    ``observable`` (float), ``observableid``, ``satellite`` and ``epoch``. The header lines
    are in ``df.attrs["header"]`` and the approximate receiver position (ECEF XYZ, m) in
    ``df.attrs["approx_position"]``. Epochs are in the file's time system (usually GPS time).
    """
    if _use_cpp(engine):
        from ._frames import obs_frame

        return obs_frame(_core.read_obs_columns(fspath(path)))
    df, header, pos = pdrinex().readRinexObs(path)
    df.attrs["header"] = header
    df.attrs["approx_position"] = pos
    return df


def read_nav(path: str | PathLike[str], *, engine: Engine = "auto") -> pd.DataFrame:
    """Read a RINEX navigation file (C++ engine: RINEX 2 and 3; Python engine: RINEX 3).

    Returns a DataFrame with columns ``ephemeris`` (the record's broadcast values in file
    order), ``satellite`` and ``epoch``. With the C++ engine the values are floats (NaN for
    blank fields); the Python engine keeps them as strings. The header lines are in
    ``df.attrs["header"]``.
    """
    if _use_cpp(engine):
        from ._frames import nav_frame

        data = _core.read_rinex(fspath(path))
        if data["type"] != "nav":
            raise ValueError(f"not a RINEX navigation file: {fspath(path)}")
        return nav_frame(data)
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
