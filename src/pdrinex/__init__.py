"""Fast GNSS file readers (RINEX, SP3) that return pandas DataFrames.

RINEX files are read by the C++ core when it is installed (``pip install "pdrinex[compiled]"``,
which adds the ``pdrinex-compiled`` distribution), falling back to the pure-Python reader
(:mod:`pdrinex._pure`). Pass ``engine="python"`` or ``engine="cpp"`` to choose explicitly.
"""

from __future__ import annotations

import warnings
from importlib.metadata import PackageNotFoundError, version
from os import PathLike, fspath
from typing import Literal

import pandas as pd

from . import _pure
from ._pure import pdrinex

CORE_API_VERSION = 1  # the compiled core's interface level this pdrinex expects


def _load_core():
    """The compiled core module (pdrinex_compiled._core), or None if it is not usable."""
    try:
        from pdrinex_compiled import _core as core
    except ImportError:  # pdrinex[compiled] not installed: pure-Python engine
        return None
    if getattr(core, "API_VERSION", None) != CORE_API_VERSION:
        warnings.warn(
            f"pdrinex-compiled has API version {getattr(core, 'API_VERSION', None)}, pdrinex "
            f"needs {CORE_API_VERSION}: using the pure-Python engine. Install matching versions "
            f'(pip install -U "pdrinex[compiled]").', RuntimeWarning, stacklevel=2)
        return None
    return core


_core = _load_core()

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
            raise ImportError('the compiled core is not installed: pip install "pdrinex[compiled]"')
        return False
    return True


def read_obs(path: str | PathLike[str], *, engine: Engine = "auto") -> pd.DataFrame:
    """Read a RINEX 2 or 3 observation file (RINEX 4 OBS uses the RINEX 3 layout).

    Returns a long-format DataFrame with one row per non-blank observation and columns
    ``observable`` (float), ``observableid``, ``satellite`` and ``epoch``. The header lines
    are in ``df.attrs["header"]`` and the approximate receiver position (ECEF XYZ, m) in
    ``df.attrs["approx_position"]``. Epochs are in the file's time system (usually GPS time).
    """
    if _use_cpp(engine):
        from ._frames import obs_frame

        return obs_frame(_core.read_obs_columns(fspath(path)))
    return _pure.read_obs(path)


def read_nav(path: str | PathLike[str], *, engine: Engine = "auto") -> pd.DataFrame:
    """Read a RINEX 2 or 3 navigation file (Python engine: also RINEX 4 ephemerides).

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
    return _pure.read_nav(path)


def read_sp3(path: str | PathLike[str]) -> pd.DataFrame:
    """Read an SP3 precise orbit file.

    Returns a DataFrame with columns ``satellite``, ``epoch``, ``X``, ``Y``,
    ``Z`` (m) and ``dt_s`` (clock offset, s). The header lines are in
    ``df.attrs["header"]``.
    """
    df, header = _pure.read_sp3(path)
    df.attrs["header"] = header
    return df
