"""Pure-Python RINEX and SP3 readers: the correctness reference and the no-compiler fallback.

Every value is cut by fixed column, as the RINEX standard defines the records; lines are never
split on whitespace (blank fields would shift the rest). The pieces shared across versions are
separate functions, so a new version only adds what differs:

- ``read_header``: all versions; returns the same dict as the C++ core's header.
- Observation records: one layout for RINEX 2 (``_obs_rnx2``) and one for RINEX 3 and 4,
  which share it (``_obs_rnx3``). Both queue records in ``_ObsColumns``, which cuts and
  converts all values at once with NumPy (per-field ``float()`` only if NumPy rejects one).
- Navigation records: RINEX 2 (``_nav_rnx2``) and RINEX 3/4 (``_nav_rnx3``), sharing
  ``_nav_fields``; RINEX 4 record headers (``> EPH ...``) are handled in ``_nav_rnx3``.
- Times: ``_make_time``; satellite IDs: ``_normalize_sat``.

The C++ core (``compiled/cpp/rinex_reader.cpp``) follows the same conventions, and the tests check that
both engines give the same DataFrames.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta
from os import PathLike, fspath

import numpy as np
import pandas as pd

from ._frames import _attach_header, _codes_to_strings  # same attrs/dtypes as the C++ engine

StrPath = str | PathLike[str]

# RINEX 2 nav files hold one system, given by the file type (RINEX VERSION / TYPE, col 20).
_RNX2_NAV_SYSTEM = {"N": "G", "G": "R", "H": "S", "E": "E", "J": "J", "C": "C"}


class RinexError(ValueError):
    """A RINEX file could not be parsed. The message starts with the 1-based line number."""

    def __init__(self, line_no: int, message: str):
        super().__init__(f"line {line_no}: {message}")
        self.line_no = line_no


# ------------------------------------------------------------------ shared helpers


def _read_lines(path: StrPath) -> list[str]:
    """All lines without line endings (LF or CRLF).

    Latin-1 maps every byte to one character, so non-ASCII comments never fail to decode
    and columns stay byte columns. Split on "\\n" only: str.splitlines also splits on
    characters such as "\\x85" and form feeds.
    """
    with open(fspath(path), encoding="latin-1", newline="") as f:
        lines = f.read().replace("\r\n", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _int(text: str, line_no: int, what: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise RinexError(line_no, f"bad {what}: {text.strip()!r}") from None


def _float(text: str, line_no: int, what: str) -> float:
    try:
        return float(text.replace("D", "E").replace("d", "e"))
    except ValueError:
        raise RinexError(line_no, f"bad {what}: {text.strip()!r}") from None


def _full_year(yy: int) -> int:
    """Two-digit RINEX 2 years: 80-99 -> 1980-1999, 00-79 -> 2000-2079."""
    return 2000 + yy if yy < 80 else 1900 + yy


_UNIX_EPOCH = datetime(1970, 1, 1)
_MINUTE = timedelta(minutes=1)


def _make_time(year: int, month: int, day: int, hour: int, minute: int, sec: float,
               line_no: int) -> int:
    """Epoch as nanoseconds since 1970-01-01 in the file's time system (no UTC shift).

    Same arithmetic and range as the C++ core (whole minutes, plus the seconds rounded half
    away from zero to the nanosecond), so both engines give identical ``datetime64[ns]``
    epochs: RINEX 3 seconds have 7 decimals, finer than a ``datetime``'s microsecond.
    """
    if not (1980 <= year <= 2200 and 0.0 <= sec < 61.0):
        raise RinexError(line_no, "epoch out of range")
    try:
        minutes = (datetime(year, month, day, hour, minute) - _UNIX_EPOCH) // _MINUTE
    except ValueError:
        raise RinexError(line_no, "epoch out of range") from None
    return minutes * 60_000_000_000 + math.floor(sec * 1e9 + 0.5)


def _ns_to_datetime64(ns: list[int]) -> np.ndarray:
    return np.asarray(ns, dtype=np.int64).view("datetime64[ns]")


def _normalize_sat(sat: str) -> str:
    """RINEX 2 satellite IDs: blank system means GPS, blank tens digit means 0 ("G 1" -> "G01")."""
    sat = sat.ljust(3)
    return (sat[0] if sat[0] != " " else "G") + sat[1:].replace(" ", "0")


# ------------------------------------------------------------------ header (all versions)


def read_header(lines: list[str]) -> tuple[dict, int]:
    """Parse the header. Returns (header, index of the first line after END OF HEADER).

    The header dict matches the C++ core's: ``version`` (as written), ``type``, ``system``,
    ``obs_types`` (system -> list; RINEX 2's single list is under ``"*"``), ``lines`` (raw
    header lines, each ending in a newline) and ``approx_position`` (ECEF XYZ in m, or None).
    """
    header: dict = {"version": None, "type": " ", "system": " ", "obs_types": {},
                    "lines": [], "approx_position": None}
    current_sys = None  # RINEX 3/4 OBS TYPES continuation lines
    rnx2_count = None
    for i, line in enumerate(lines):
        line_no = i + 1
        label = line[60:80]
        if label.startswith("END OF HEADER"):
            if header["version"] is None:
                raise RinexError(line_no, "missing RINEX VERSION / TYPE")
            if rnx2_count is not None and len(header["obs_types"]["*"]) != rnx2_count:
                raise RinexError(line_no, "# / TYPES OF OBSERV count does not match list")
            return header, i + 1
        if label.startswith("CRINEX VERS"):
            raise RinexError(line_no, "Hatanaka-compressed (CRINEX) file: decode it first "
                                      "with pdrinex.hatanaka")
        header["lines"].append(line + "\n")
        if label.startswith("RINEX VERSION / TYPE"):
            header["version"] = line[0:9].strip()
            _float(line[0:9], line_no, "RINEX version")
            header["type"] = line[20:21] or " "
            header["system"] = line[40:41] or " "
        elif label.startswith("APPROX POSITION XYZ"):
            header["approx_position"] = [_float(line[c:c + 14], line_no, "position")
                                         for c in (0, 14, 28)]
        elif label.startswith("SYS / # / OBS TYPES"):  # RINEX 3/4: 13 types per line
            if line[0:1].strip():
                current_sys = line[0]
                header["obs_types"][current_sys] = []
            if current_sys is None:
                raise RinexError(line_no, "OBS TYPES without system")
            header["obs_types"][current_sys] += [t for k in range(13)
                                                 if (t := line[7 + 4 * k:10 + 4 * k].strip())]
        elif label.startswith("# / TYPES OF OBSERV"):  # RINEX 2: 9 types per line
            if line[0:6].strip():
                rnx2_count = _int(line[0:6], line_no, "number of observation types")
            header["obs_types"].setdefault("*", []).extend(
                t for k in range(9) if (t := line[10 + 6 * k:12 + 6 * k].strip()))
    raise RinexError(len(lines), "missing END OF HEADER")


def version_number(header: dict) -> float:
    return float(header["version"])


# ------------------------------------------------------------------ OBS records


class _ObsColumns:
    """Long-format columns, one entry per non-blank observation.

    The readers queue one record per satellite and epoch (``add_values``); ``frame`` then cuts
    and converts all values at once with NumPy, as one-call-per-value Python was 3/4 of the
    read time. Value ``i`` of a record is the 14-char F14.3 at ``offset + 16 * i`` (followed
    by the LLI and signal-strength flags, not returned); blank fields are skipped.

    Epochs (``_make_time`` nanoseconds), satellites and type lists are stored once each, and
    records keep codes into them.
    """

    def __init__(self):
        self.epochs: list[int] = []
        self._texts: list[str] = []
        self._offsets: list[int] = []
        self._type_codes: list[int] = []
        self._sat_codes: list[int] = []
        self._epoch_index: list[int] = []
        self._line_nos: list[int] = []
        self._type_lists: list[list[str]] = []
        self._type_code_of: dict[int, int] = {}  # id(type list) -> code; lists kept alive above
        self._sats: list[str] = []
        self._sat_code_of: dict[str, int] = {}

    def new_epoch(self, epoch: int) -> int:
        self.epochs.append(epoch)
        return len(self.epochs) - 1

    def add_values(self, text: str | list[str], offset: int, types: list[str], sat: str,
                   epoch: int, line_no: int) -> None:
        """Queue the values of one satellite at one epoch; ``frame`` parses them.

        ``text`` is one line (RINEX 3/4), or the satellite's lines (RINEX 2), which ``frame``
        joins padded to 80 columns: queuing joined copies would hold ~65 MB on a RINEX 2 day.
        """
        code = self._type_code_of.get(id(types))
        if code is None:
            code = self._type_code_of[id(types)] = len(self._type_lists)
            self._type_lists.append(types)
        sat_code = self._sat_code_of.get(sat)
        if sat_code is None:
            sat_code = self._sat_code_of[sat] = len(self._sats)
            self._sats.append(sat)
        self._texts.append(text)
        self._offsets.append(offset)
        self._type_codes.append(code)
        self._sat_codes.append(sat_code)
        self._epoch_index.append(epoch)
        self._line_nos.append(line_no)

    def _cells(self) -> tuple[np.ndarray, int]:
        """All fields as an (records, ncol, 14) uint8 array, short lines padded with blanks."""
        ncol = max((len(t) for t in self._type_lists), default=0)
        width = 16 * ncol
        texts = (text if isinstance(text, str) else "".join(ln.ljust(80) for ln in text)
                 for text in self._texts)
        buf = "".join(text[off:off + width].ljust(width)
                      for text, off in zip(texts, self._offsets)).encode("latin-1")
        return np.frombuffer(buf, dtype=np.uint8).reshape(len(self._texts), ncol, 16)[:, :, :14], ncol

    def _values_one_by_one(self, cells: np.ndarray, rows: np.ndarray,
                           cols: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Slow path when NumPy rejects a field: ``float()`` per field, as RINEX text, so a
        field with other whitespace (tabs) is blank and a bad value names its line."""
        values, keep = [], []
        for k, (r, c) in enumerate(zip(rows.tolist(), cols.tolist())):
            field = cells[r, c].tobytes().decode("latin-1")
            if field.isspace():
                continue
            try:
                values.append(float(field))
            except ValueError:
                obs_id = self._type_lists[self._type_codes[r]][c]
                raise RinexError(self._line_nos[r],
                                 f"bad {obs_id} value: {field.strip()!r}") from None
            keep.append(k)
        keep = np.asarray(keep, dtype=np.intp)
        return np.asarray(values, dtype=np.float64), rows[keep], cols[keep]

    def frame(self) -> pd.DataFrame:
        cells, ncol = self._cells()
        type_codes = np.asarray(self._type_codes, dtype=np.intp)
        ntypes = np.asarray([len(t) for t in self._type_lists], dtype=np.intp)
        # Only the system's own types, and not blank; row-major order = file order.
        present = (np.arange(ncol) < ntypes[type_codes][:, None]) & (cells != ord(" ")).any(axis=2)
        rows, cols = np.nonzero(present)
        try:
            values = np.ascontiguousarray(cells[rows, cols]).view("S14").ravel().astype(np.float64)
        except ValueError:
            values, rows, cols = self._values_one_by_one(cells, rows, cols)
        types = [obs_id for t in self._type_lists for obs_id in t + [""] * (ncol - len(t))]
        epoch_index = np.asarray(self._epoch_index, dtype=np.intp)[rows]
        epochs = _ns_to_datetime64(self.epochs)[epoch_index]
        return pd.DataFrame(
            {"observable": values,
             "observableid": _codes_to_strings(type_codes[rows] * ncol + cols, types),
             "satellite": _codes_to_strings(np.asarray(self._sat_codes, dtype=np.intp)[rows],
                                            self._sats),
             "epoch": epochs},
            copy=False)


def _types_for(header: dict, system: str, line_no: int) -> list[str]:
    types = header["obs_types"]
    found = types.get("*") or types.get(system)
    if found is None:
        raise RinexError(line_no, f"no observation types for system {system!r}")
    return found


def _obs_rnx3(lines: list[str], start: int, header: dict, out: _ObsColumns) -> None:
    """RINEX 3 and 4 records: ``>`` epoch line, then one line per satellite (ID in cols 0-2)."""
    i, n = start, len(lines)
    while i < n:
        line = lines[i]
        i += 1
        if not line.strip():
            continue
        if line[0] != ">":
            raise RinexError(i, "expected epoch line starting with '>'")
        flag = _int(line[31:32], i, "epoch flag")
        nsat = _int(line[32:35], i, "number of satellites")
        if flag > 1:  # event: the count is of special records that follow, not satellites
            i += nsat
            continue
        epoch = out.new_epoch(_make_time(
            _int(line[2:6], i, "year"), _int(line[7:9], i, "month"),
            _int(line[10:12], i, "day"), _int(line[13:15], i, "hour"),
            _int(line[16:18], i, "minute"), _float(line[18:29], i, "second"), i))
        for _ in range(nsat):
            sat_line = lines[i] if i < n else ""
            i += 1
            sat = sat_line[0:3]
            if len(sat) < 3 or sat[0] == " ":
                raise RinexError(i, "expected satellite observation line")
            out.add_values(sat_line, 3, _types_for(header, sat[0], i), _normalize_sat(sat),
                           epoch, i)


def _obs_rnx2(lines: list[str], start: int, header: dict, out: _ObsColumns) -> None:
    """RINEX 2 records: epoch line with the satellite list (12 per line, continued on the
    next lines from col 32), then per satellite the values, 5 per 80-column line."""
    types = _types_for(header, "G", start)
    lines_per_sat = (len(types) + 4) // 5
    i, n = start, len(lines)
    while i < n:
        line = lines[i]
        i += 1
        if not line.strip():
            continue
        epoch_no = i
        flag = _int(line[28:29], i, "epoch flag")
        nsat = _int(line[29:32], i, "number of satellites")
        if flag > 1:
            i += nsat
            continue
        epoch = out.new_epoch(_make_time(
            _full_year(_int(line[0:3], i, "year")), _int(line[3:6], i, "month"),
            _int(line[6:9], i, "day"), _int(line[9:12], i, "hour"),
            _int(line[12:15], i, "minute"), _float(line[15:26], i, "second"), i))
        sats = []
        sat_line = line
        for s in range(nsat):
            if s and s % 12 == 0:
                sat_line = lines[i] if i < n else ""
                i += 1
            sat = sat_line[32 + 3 * (s % 12):35 + 3 * (s % 12)]
            if not sat.strip():
                raise RinexError(i if s >= 12 else epoch_no, "missing satellite in epoch list")
            sats.append(_normalize_sat(sat))
        for sat in sats:
            # The satellite's lines, joined padded to 80 columns: field i is then at 16 * i.
            out.add_values(lines[i:i + lines_per_sat], 0, types, sat, epoch, i + lines_per_sat)
            i += lines_per_sat


def read_obs(path: StrPath) -> pd.DataFrame:
    """Read a RINEX 2, 3 or 4 observation file into a long-format DataFrame.

    Columns: ``observable``, ``observableid``, ``satellite``, ``epoch``; header in ``attrs``.
    """
    lines = _read_lines(path)
    header, start = read_header(lines)
    if header["type"] != "O":
        raise RinexError(1, f"not a RINEX observation file (type {header['type']!r})")
    out = _ObsColumns()
    reader = _obs_rnx3 if version_number(header) >= 3 else _obs_rnx2
    try:
        reader(lines, start, header, out)
    except RinexError:
        # Values are parsed at the end. The records queued so far all come before the line
        # that failed, so a bad value among them is the first error in the file: raise that.
        try:
            out.frame()
        except RinexError as value_error:
            raise value_error from None
        raise
    return _attach_header(out.frame(), header)


# ------------------------------------------------------------------ NAV records


def _nav_fields(line: str, start: int, count: int) -> list[str]:
    """Up to ``count`` 19-char values from column ``start``, as text. Blank fields inside the
    line are kept as '' so positions don't shift; trailing blank fields are dropped."""
    values = [line[start + 19 * k:start + 19 * (k + 1)].strip() for k in range(count)]
    while values and values[-1] == "":
        values.pop()
    return values


def _nav_rnx3(lines: list[str], start: int, header: dict) -> dict[str, list]:
    """RINEX 3 and 4 records: sat ID in cols 0-2, epoch in 4-22, values from col 23, then
    continuation lines with 4 values from col 4.

    RINEX 4 puts a ``> EPH|STO|EOP|ION <sat> <type>`` line before each record; only EPH
    records are ephemerides, the others are skipped up to the next ``>`` line.
    """
    data: dict[str, list] = {"ephemeris": [], "satellite": [], "epoch": []}
    skipping = False
    for i in range(start, len(lines)):
        line, line_no = lines[i], i + 1
        if not line.strip():
            continue
        if line[0] == ">":
            skipping = line[2:5] != "EPH"
            continue
        if skipping:
            continue
        if line[0] != " ":  # new record
            data["satellite"].append(_normalize_sat(line[0:3]))
            data["epoch"].append(_make_time(
                _int(line[4:8], line_no, "year"), _int(line[9:11], line_no, "month"),
                _int(line[12:14], line_no, "day"), _int(line[15:17], line_no, "hour"),
                _int(line[18:20], line_no, "minute"), _float(line[21:23], line_no, "second"),
                line_no))
            data["ephemeris"].append(_nav_fields(line, 23, 3))
        elif not data["ephemeris"]:
            raise RinexError(line_no, "continuation line before first record")
        else:
            data["ephemeris"][-1] += _nav_fields(line, 4, 4)
    return data


def _nav_rnx2(lines: list[str], start: int, header: dict) -> dict[str, list]:
    """RINEX 2 records: PRN (I2) in cols 0-1, epoch in 2-21 (two-digit year), values from
    col 22, then continuation lines with 4 values from col 3. The system comes from the
    file type (N: GPS, G: GLONASS, ...)."""
    system = _RNX2_NAV_SYSTEM.get(header["type"], "G")
    data: dict[str, list] = {"ephemeris": [], "satellite": [], "epoch": []}
    for i in range(start, len(lines)):
        line, line_no = lines[i], i + 1
        if not line.strip():
            continue
        if line[0:2].strip():  # new record
            prn = _int(line[0:2], line_no, "satellite number")
            if not 1 <= prn <= 99:
                raise RinexError(line_no, "satellite number out of range")
            data["satellite"].append(f"{system}{prn:02d}")
            data["epoch"].append(_make_time(
                _full_year(_int(line[2:5], line_no, "year")), _int(line[5:8], line_no, "month"),
                _int(line[8:11], line_no, "day"), _int(line[11:14], line_no, "hour"),
                _int(line[14:17], line_no, "minute"), _float(line[17:22], line_no, "second"),
                line_no))
            data["ephemeris"].append(_nav_fields(line, 22, 3))
        elif not data["ephemeris"]:
            raise RinexError(line_no, "continuation line before first record")
        else:
            data["ephemeris"][-1] += _nav_fields(line, 3, 4)
    return data


def read_nav(path: StrPath) -> pd.DataFrame:
    """Read a RINEX 2, 3 or 4 navigation file. Values stay text, as written in the file."""
    lines = _read_lines(path)
    header, start = read_header(lines)
    reader = _nav_rnx3 if version_number(header) >= 3 else _nav_rnx2
    data = reader(lines, start, header)
    data["epoch"] = _ns_to_datetime64(data["epoch"])
    df = pd.DataFrame(data)
    return _attach_header(df, header)


# ------------------------------------------------------------------ SP3


def read_sp3(path: StrPath) -> tuple[pd.DataFrame, list[str]]:
    """Positions (m) and clocks (s) of an SP3 file, and its header lines."""
    data: dict[str, list] = {"satellite": [], "epoch": [], "X": [], "Y": [], "Z": [], "dt_s": []}
    header: list[str] = []
    current_epoch = None
    header_ended = False
    with open(fspath(path)) as f:
        for line in f:
            if not header_ended and line[0] == "*":
                header_ended = True
            if not header_ended:
                header.append(line)
            elif line[0] == "*":  # new epoch
                values = re.split(" +", line)
                values[6] = "{:.6f}".format(float(values[6]))  # to microseconds
                current_epoch = datetime.strptime(" ".join(values[1:7]), "%Y %m %d %H %M %S.%f")
            elif line[0] == "P":
                values = re.split(" +", line[5:].strip())
                data["satellite"].append(line[1:5].strip())
                data["epoch"].append(current_epoch)
                data["X"].append(float(values[0]) * 1000)
                data["Y"].append(float(values[1]) * 1000)
                data["Z"].append(float(values[2]) * 1000)
                data["dt_s"].append(float(values[3]) * 0.000001)
    df = pd.DataFrame(data)
    df["epoch"] = df["epoch"].astype("datetime64[ns]")  # same dtype as the OBS and NAV epochs
    return df, header


# ------------------------------------------------------------------ legacy class API


class pdrinex:
    """Original class API, kept for compatibility. Prefer ``pdrinex.read_obs`` and friends."""

    def chunks(self, l, n):
        """Splits a string in fixed parts."""
        return [l[i:i + n].strip() for i in range(0, len(l), n)]

    def navFields(self, line, start, count):
        """Reads up to `count` 19-char nav fields starting at column `start`."""
        return _nav_fields(line.rstrip("\r\n"), start, count)

    def readRinexObs(self, fileName):
        """Returns (DataFrame with observable, observableid, satellite, epoch; header lines;
        approximate position)."""
        df = read_obs(fileName)
        return df, df.attrs["header"], df.attrs["approx_position"]

    def readRinexNav(self, fileName):
        """Returns (DataFrame with ephemeris, satellite, epoch; header lines)."""
        df = read_nav(fileName)
        return df, df.attrs["header"]

    def readSP3(self, fileName):
        """Returns (DataFrame with satellite, epoch, X, Y, Z, dt_s; header lines)."""
        return read_sp3(fileName)
