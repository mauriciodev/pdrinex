"""Decoder for Hatanaka Compact RINEX (CRINEX 1.0 and 3.0).

Turns a compact RINEX observation file (``.crx``, RINEX 2 ``.YYd``) back into plain RINEX
text, like ``CRX2RNX``. Uses the C++ decoder of the compiled core when it is installed
(``engine="auto"``), else the pure-Python (NumPy) decoder in this module, which is also the
correctness reference: both give byte-identical output. Written independently from the format description in
Hatanaka, Y. (2008), "A Compression Format and Tools for GNSS Observation Data",
Bulletin of the Geospatial Information Authority of Japan 55, 21-30, and checked against
real files; it does not reuse code from RNXCMP.

How the format works, as implemented here:

- **Text lines** (epoch lines, LLI/SSI flags) are stored as changes against the previous
  line: a space keeps the previous character, ``&`` sets a blank, anything else replaces it.
  A line starting with the epoch marker (``&`` in CRINEX 1.0, ``>`` in 3.0) is a full line.
  Flags are differenced per satellite against its flags in the previous epoch; a satellite
  absent from the previous epoch starts from blanks. In CRINEX 1.0 a blank observation also
  blanks its flags, and that blank is what the next epoch's differences apply to.
- **Values** (observations, receiver clock) are integers with the decimal point removed
  (thousandths for observations). ``n&value`` starts an *arc* of difference order ``n``
  with the raw value; each following value is the difference of order 1, 2, ... up to ``n``
  against the previous epochs of the same satellite and observation type. A blank field
  ends the arc; the next value must start a new one.

Speed: Python only walks the file line by line (splitting each satellite line into fields).
Everything per value or per character is vectorized with NumPy on bytes:

- fields: arc starts, orders and integers are parsed with ``numpy.strings`` on a token array;
- values: rebuilt for all arcs at once with segmented cumulative sums (``n`` nested sums
  over suffixes of each arc), exact in int64 even if running sums wrap around;
- flags: "keep the previous character" is a forward fill along each satellite's chain of
  consecutive epochs (``np.maximum.accumulate`` over row indices);
- output: fixed-width fields are written into a byte matrix (digits by vectorized divmod)
  and trailing blanks are dropped with one boolean mask over that matrix.
"""

from __future__ import annotations

from os import PathLike, fspath
from pathlib import Path
from typing import Literal

import numpy as np

__all__ = ["CrinexError", "decode_bytes", "decompress", "decompress_file", "is_crinex"]

_SPACE = ord(" ")
_AMP = ord("&")


class CrinexError(ValueError):
    """Malformed compact RINEX input."""

    def __init__(self, line_no: int, message: str):
        super().__init__(f"line {line_no}: {message}" if line_no else message)
        self.line_no = line_no


def is_crinex(first_line: str | bytes) -> bool:
    """True if ``first_line`` is a CRINEX header line."""
    if isinstance(first_line, bytes):
        first_line = first_line.decode("latin-1")
    return first_line[60:].startswith("CRINEX VERS")


def _repair(old: bytes, diff: bytes) -> bytes:
    """Apply a text difference: ' ' keeps the old char, '&' blanks it, others replace it."""
    if not diff:
        return old
    out = bytearray(old.ljust(len(diff)))
    for i, c in enumerate(diff):
        if c == _AMP:
            out[i] = _SPACE
        elif c != _SPACE:
            out[i] = c
    return bytes(out)


class _ScalarArc:
    """Difference decoder for a single series (the receiver clock)."""

    def __init__(self) -> None:
        self.n = -1  # arc order; -1 = no arc
        self.order = 0
        self.d: list[int] = []

    def reset(self) -> None:
        self.n = -1

    def feed(self, token: bytes, line_no: int) -> int:
        try:
            if len(token) > 1 and token[1] == _AMP:
                self.n, self.order = int(token[:1]), 0
                self.d = [int(token[2:])]
                return self.d[0]
            if self.n < 0:
                raise CrinexError(line_no, "clock difference without arc initialization")
            cur = [int(token)]
        except ValueError:
            raise CrinexError(line_no, f"bad clock value {token!r}") from None
        if self.order < self.n:  # ramp: the order grows by one each epoch
            self.order += 1
            for k in range(self.order):
                cur.append(cur[k] + self.d[k])
        else:
            for k in range(self.order):
                cur.append(cur[k] + self.d[k + 1])
        self.d = cur
        return cur[-1]


def _fmt_scaled(value: int, decimals: int, width: int) -> bytes:
    """Format an integer with an implied decimal point, exactly (no float rounding).

    Like CRX2RNX's clock output, a zero integer part is omitted: ".000000002000".
    """
    sign = "-" if value < 0 else ""
    whole, frac = divmod(abs(value), 10**decimals)
    return f"{sign}{whole or ''}.{frac:0{decimals}d}".rjust(width).encode()


def _rebuild_arcs(series, epoch, init_order, values, line_of, line_numbers):
    """Turn stored differences back into values, for every arc at once.

    All arrays are per value, in file order. Within an arc of order n the stored sequence
    is x0, Δx1, Δ²x2, ..., Δⁿxt, Δⁿxt+1, ... which cumulative sums over the suffixes
    starting at k = n-1, ..., 0 undo. Also checks that every difference continues an arc
    from the immediately preceding epoch.
    """
    if values.size == 0:
        return values
    idx = np.lexsort((epoch, series))  # group by series, epochs ascending
    s, ep, order = series[idx], epoch[idx], init_order[idx]

    continues = np.zeros(idx.size, bool)
    continues[1:] = (s[1:] == s[:-1]) & (ep[1:] == ep[:-1] + 1)
    bad = np.flatnonzero((order < 0) & ~continues)
    if bad.size:
        where = int(line_numbers[line_of[idx[bad[0]]]])
        raise CrinexError(where, "difference without arc initialization")

    e = values[idx].copy()
    arc_starts = np.flatnonzero(order >= 0)
    arc_id = np.cumsum(order >= 0) - 1
    pos = np.arange(e.size) - arc_starts[arc_id]  # position inside the arc
    arc_n = order[arc_starts][arc_id]  # arc order for every element
    with np.errstate(over="ignore"):  # int64 wraparound is exact modular arithmetic
        for k in range(int(arc_n.max()) - 1, -1, -1):
            mask = (pos >= k) & (arc_n > k)
            v = np.where(mask, e, 0)
            c = np.cumsum(v)
            before_arc = c[arc_starts] - v[arc_starts]
            e = np.where(mask, c - before_arc[arc_id], e)
    out = np.empty_like(e)
    out[idx] = e
    return out


_DIGITS3 = np.frombuffer(b"".join(b"%03d" % k for k in range(1000)), np.uint8).reshape(1000, 3)
_POW10 = 10 ** np.arange(1, 11, dtype=np.int64)


def _value_text(values: np.ndarray) -> np.ndarray:
    """F14.3 text of integer thousandths as an (n, 14) byte matrix, exactly (no floats).

    Digits are written three at a time from a 1000-entry lookup table (a gather per group
    instead of a division per digit).
    """
    neg = values < 0
    a = np.abs(values)
    if a.size and int(a.max()) >= 10**13:  # integer part would need more than 10 columns
        raise CrinexError(0, "observation value too large for F14.3")
    whole, frac = np.divmod(a, 1000)
    text = np.empty((a.size, 14), np.uint8)
    text[:, 11:14] = _DIGITS3[frac]
    text[:, 10] = ord(".")
    w = whole
    for col in (7, 4, 1):  # integer part: columns 0-9, three digits at a time from the right
        w, r = np.divmod(w, 1000)
        text[:, col : col + 3] = _DIGITS3[r]
    text[:, 0] = ord("0") + w  # w < 10 here
    # Blank leading zeros (keep at least "0."), then put '-' just before the first digit.
    ndig = np.searchsorted(_POW10, whole, side="right") + 1
    first = 10 - ndig  # first integer column kept
    text[:, :10][np.arange(10)[None, :] < first[:, None]] = _SPACE
    if np.any(neg):
        rows = np.flatnonzero(neg)
        if np.any(first[rows] == 0):
            raise CrinexError(0, "observation value too large for F14.3")
        text[rows, first[rows] - 1] = ord("-")
    return text


Engine = Literal["auto", "cpp", "python"]


def decompress(source: str | PathLike[str] | bytes, *, engine: Engine = "auto") -> str:
    """Decode compact RINEX to plain RINEX text.

    ``source`` is a path, or the file content as ``bytes``. Lines have trailing blanks
    removed, as ``CRX2RNX`` output does. ``engine`` works as in :func:`pdrinex.read_obs`:
    ``"auto"`` uses the C++ decoder when the compiled core is installed (about 13x faster),
    else this module's NumPy decoder; both give identical output.
    """
    data = source if isinstance(source, bytes) else Path(fspath(source)).read_bytes()
    return decode_bytes(data, engine=engine).decode("ascii", errors="replace")


def decode_bytes(data: bytes, *, engine: Engine = "auto") -> bytes:
    """Decode compact RINEX bytes to RINEX bytes (see :func:`decompress`)."""
    import pdrinex  # the package picks the engine; imported here to avoid a cycle

    if pdrinex._use_cpp(engine):
        core = pdrinex._core
        try:
            return core.crinex_decode(bytes(data))
        except core.CrinexError as exc:
            line, _, message = str(exc).partition(": ")
            line_no = int(line[5:]) if line.startswith("line ") and line[5:].isdigit() else 0
            raise CrinexError(line_no, message if line_no else str(exc)) from None
    return _decode(bytes(data))


def _decode(data: bytes) -> bytes:
    lines = data.splitlines()
    if not lines or not is_crinex(lines[0]):
        raise CrinexError(1, "not a compact RINEX file (no CRINEX VERS / TYPE line)")
    crx_version = lines[0][:3].strip()
    if crx_version not in (b"1.0", b"3.0"):
        raise CrinexError(1, f"unsupported CRINEX version {crx_version.decode()!r}")
    v3 = crx_version == b"3.0"
    marker = b">" if v3 else b"&"
    flag_col, n_col, sat_col = (31, 32, 41) if v3 else (28, 29, 32)

    types: dict[str, int] = {}  # system -> number of obs types ("*" = all, RINEX 2)

    def note_types(line: bytes) -> None:
        label = line[60:]
        if label.startswith(b"# / TYPES OF OBSERV") and line[:6].strip():
            types["*"] = int(line[:6])
        elif label.startswith(b"SYS / # / OBS TYPES") and line[:1].strip():
            types[chr(line[0])] = int(line[3:6])

    # ---- RINEX header: echo it, collect observation types
    out_head: list[bytes] = []
    i = 2
    while True:
        if i >= len(lines):
            raise CrinexError(i, "missing END OF HEADER")
        line = lines[i].rstrip()
        out_head.append(line + b"\n")
        i += 1
        note_types(line)
        if line[60:].startswith(b"END OF HEADER"):
            break
    if not types:
        raise CrinexError(i, "no observation types in header")

    # ---- pass 1 (Python, per line): structure, epoch lines, clock, raw tokens
    tokens: list[bytes] = []
    flag_diffs: list[bytes] = []
    line_nt: list[int] = []  # per satellite line: number of obs types
    line_sat: list[int] = []  # per satellite line: satellite code
    epoch_first_line: list[int] = []  # per data epoch: input line number of its first sat line
    epoch_nsat: list[int] = []  # per data epoch: number of satellite lines
    sat_code: dict[bytes, int] = {}  # satellite ID as written -> code
    sat_ids: list[bytes] = []  # code -> satellite ID as written
    code_nt: list[int] = []  # code -> number of obs types (refreshed if an event changes them)
    pad = [b""] * 64
    plan: list[tuple[bytes, int]] = []  # per record: (epoch/event text, number of sat lines)

    def nt_for(sat: bytes, where: int) -> int:
        system = "G" if sat[0] == _SPACE else chr(sat[0])
        nt = types.get("*") or types.get(system)
        if nt is None:
            raise CrinexError(where, f"no observation types for system {system!r}")
        if nt > len(pad):
            pad.extend([b""] * (nt - len(pad)))
        return nt

    epoch_text = b""
    clock = _ScalarArc()
    n_in = len(lines)
    while i < n_in:
        line = lines[i]
        if line.startswith(b"\x1a"):
            break
        if v3 and line.startswith(b"&"):  # escape line
            i += 1
            continue
        epoch_line_no = i + 1
        if line.startswith(marker):
            epoch_text = b""
        epoch_text = _repair(epoch_text, line)
        i += 1
        flag = epoch_text[flag_col : flag_col + 1]
        try:
            nsat = int(epoch_text[n_col : n_col + 3])
        except ValueError:
            raise CrinexError(epoch_line_no, "bad epoch line") from None

        if flag not in (b"0", b"1"):  # event: echo the special records
            text = epoch_text.rstrip() if v3 else b" " + epoch_text[1:].rstrip()
            recs = [text + b"\n"]
            for _ in range(nsat):
                if i >= n_in:
                    raise CrinexError(i, "truncated event record")
                rec = lines[i].rstrip()
                note_types(rec)
                recs.append(rec + b"\n")
                i += 1
            code_nt[:] = [nt_for(s, i) for s in sat_ids]  # obs types may have changed
            plan.append((b"".join(recs), 0))
            epoch_text = b""
            continue

        if len(epoch_text) < sat_col + 3 * nsat:
            raise CrinexError(epoch_line_no, "satellite list shorter than satellite count")
        sats = [epoch_text[sat_col + 3 * k : sat_col + 3 * k + 3] for k in range(nsat)]
        if i >= n_in:
            raise CrinexError(i, "missing clock line")
        clock_tok = lines[i].strip()
        clock_val = clock.feed(clock_tok, i + 1) if clock_tok else None
        if clock_val is None:
            clock.reset()
        i += 1

        if v3:
            head = epoch_text[:35].ljust(41)
            if clock_val is not None:
                head += _fmt_scaled(clock_val, 12, 15)
            epoch_out = head.rstrip() + b"\n"
        else:
            first = b" " + epoch_text[1:32] + b"".join(sats[:12])
            if clock_val is not None:
                first = first.ljust(68) + _fmt_scaled(clock_val, 9, 12)
            parts_out = [first.rstrip()]
            for k in range(12, nsat, 12):
                parts_out.append((b" " * 32 + b"".join(sats[k : k + 12])).rstrip())
            epoch_out = b"\n".join(parts_out) + b"\n"
        plan.append((epoch_out, nsat))

        if i + nsat > n_in:
            raise CrinexError(n_in, "truncated epoch")
        epoch_first_line.append(i + 1)
        epoch_nsat.append(nsat)
        for sat in sats:  # hot loop: keep it to split + appends
            code = sat_code.get(sat)
            if code is None:
                code = sat_code[sat] = len(sat_ids)
                sat_ids.append(sat)
                code_nt.append(nt_for(sat, i + 1))
            nt = code_nt[code]
            parts = lines[i].split(b" ", nt)
            if len(parts) > nt:
                flag_diffs.append(parts.pop())
            else:
                flag_diffs.append(b"")
                parts.extend(pad[: nt - len(parts)])
            tokens.extend(parts)
            line_sat.append(code)
            line_nt.append(nt)
            i += 1

    n_lines = len(line_sat)
    epoch_ep = np.arange(len(epoch_nsat))
    nsat_arr = np.asarray(epoch_nsat, np.int64)
    line_ep_arr = np.repeat(epoch_ep, nsat_arr)
    epoch_start = np.repeat(np.cumsum(nsat_arr) - nsat_arr, nsat_arr)
    line_no = np.repeat(np.asarray(epoch_first_line, np.int64), nsat_arr) + (
        np.arange(n_lines) - epoch_start)
    if n_lines == 0:
        return b"".join(out_head) + b"".join(text for text, _ in plan)

    # ---- pass 2 (NumPy): tokens -> values
    nt_arr = np.asarray(line_nt, np.int64)
    line_start = np.zeros(n_lines + 1, np.int64)
    np.cumsum(nt_arr, out=line_start[1:])
    tok_line = np.repeat(np.arange(n_lines), nt_arr)
    tok_j = np.arange(line_start[-1]) - line_start[tok_line]
    maxt = int(nt_arr.max())

    T = np.array(tokens, dtype="S")
    present = T != b""
    second = np.strings.slice(T, 1, 2)
    is_init = present & (second == b"&")
    p_idx = np.flatnonzero(present)
    p_init = is_init[p_idx]
    text_vals = np.where(p_init, np.strings.slice(T[p_idx], 2, None), T[p_idx])
    try:
        stored = text_vals.astype(np.int64)
        init_order = np.full(p_idx.size, -1, np.int64)
        init_order[p_init] = np.strings.slice(T[p_idx[p_init]], 0, 1).astype(np.int64)
    except ValueError:
        bad = next(k for k, t in enumerate(text_vals) if not t.lstrip(b"-").isdigit())
        where = int(line_no[tok_line[p_idx[bad]]])
        raise CrinexError(where, f"bad value {text_vals[bad].decode(errors='replace')!r}") from None

    sat_arr = np.asarray(line_sat, np.int64)
    ep_arr = line_ep_arr
    p_line = tok_line[p_idx]
    series = sat_arr[p_line] * maxt + tok_j[p_idx]
    values = _rebuild_arcs(series, ep_arr[p_line], init_order, stored, p_line, line_no)

    # ---- flags: forward fill of text differences along each satellite's epoch chain
    width = 2 * maxt
    D = np.frombuffer(b"".join(d.ljust(width)[:width] for d in flag_diffs), np.uint8)
    D = D.reshape(n_lines, width).copy()
    if not v3:  # blank observation -> blank flags, also as base for the next epoch
        blank = np.flatnonzero(~present)
        D[tok_line[blank], 2 * tok_j[blank]] = _AMP
        D[tok_line[blank], 2 * tok_j[blank] + 1] = _AMP
    order = np.lexsort((ep_arr, sat_arr))
    Ds, s_sorted, e_sorted = D[order], sat_arr[order], ep_arr[order]
    new_chain = np.ones(n_lines, bool)
    new_chain[1:] = (s_sorted[1:] != s_sorted[:-1]) | (e_sorted[1:] != e_sorted[:-1] + 1)
    rows = np.arange(n_lines)
    chain_start = np.maximum.accumulate(np.where(new_chain, rows, 0))
    src = np.where(Ds != _SPACE, rows[:, None], -1)
    last = np.maximum.accumulate(src, axis=0)
    filled = Ds[np.maximum(last, 0), np.arange(width)[None, :]]
    filled = np.where(last >= chain_start[:, None], filled, _SPACE)
    filled[filled == _AMP] = _SPACE
    flags = np.empty_like(filled)
    flags[order] = filled

    # ---- output: fixed-width fields in a byte matrix
    n_tok = T.size
    fields = np.full((n_tok, 16), _SPACE, np.uint8)
    fields[p_idx, :14] = _value_text(values)
    fields[:, 14] = flags[tok_line, 2 * tok_j]
    fields[:, 15] = flags[tok_line, 2 * tok_j + 1]

    if v3:
        row_w = 3 + 16 * maxt
        R = np.full((n_lines, row_w + 1), _SPACE, np.uint8)
        sats_b = np.frombuffer(b"".join(sat_ids), np.uint8).reshape(-1, 3)
        R[:, :3] = sats_b[sat_arr]
        cols = 3 + 16 * tok_j[:, None] + np.arange(16)[None, :]
        R[tok_line[:, None], cols] = fields
        R[:, -1] = ord("\n")
        rows_per_line = np.ones(n_lines, np.int64)
    else:
        per = -(-maxt // 5)  # output lines per satellite for the widest line
        G = np.full((n_lines, per * 5, 16), _SPACE, np.uint8)
        G[tok_line, tok_j] = fields
        R = np.full((n_lines, per, 81), _SPACE, np.uint8)
        R[:, :, :80] = G.reshape(n_lines, per, 80)
        R[:, :, 80] = ord("\n")
        rows_per_line = -(-nt_arr // 5)
        keep = np.arange(per)[None, :] < rows_per_line[:, None]
        R = R[keep]  # (total rows, 81), satellite lines in order
    row_start = np.zeros(n_lines + 1, np.int64)
    np.cumsum(rows_per_line, out=row_start[1:])

    # Drop trailing blanks of every row at once: keep bytes up to the last non-blank,
    # plus the newline; boolean indexing flattens row by row.
    nonblank = R[:, :-1] != _SPACE
    last = R.shape[1] - 2 - np.argmax(nonblank[:, ::-1], axis=1)
    last = np.where(nonblank.any(axis=1), last, -1)
    keep = np.arange(R.shape[1])[None, :] <= last[:, None]
    keep[:, -1] = True
    row_len = keep.sum(axis=1)
    flat = R[keep].tobytes()
    byte_start = np.zeros(row_len.size + 1, np.int64)
    np.cumsum(row_len, out=byte_start[1:])

    body: list[bytes] = []
    sat_line = 0
    for text, nsat in plan:
        body.append(text)
        if nsat:
            a = byte_start[row_start[sat_line]]
            b = byte_start[row_start[sat_line + nsat]]
            body.append(flat[a:b])
            sat_line += nsat
    return b"".join(out_head) + b"".join(body)


def decompress_file(src: str | PathLike[str], dst: str | PathLike[str] | None = None, *,
                    engine: Engine = "auto") -> Path:
    """Decode ``src`` and write plain RINEX next to it (or to ``dst``). Returns the path.

    Default names follow the conventions: ``.crx`` -> ``.rnx``, RINEX 2 ``.YYd`` -> ``.YYo``.
    """
    src = Path(fspath(src))
    dst = _default_output(src) if dst is None else Path(fspath(dst))
    dst.write_bytes(decode_bytes(src.read_bytes(), engine=engine))
    return dst


def _default_output(src: Path) -> Path:
    """``.crx`` -> ``.rnx``; RINEX 2 ``.YYd`` -> ``.YYo`` (case kept); else append ``.rnx``."""
    suffix = src.suffix
    if suffix.lower() == ".crx":
        return src.with_suffix(".rnx")
    if len(suffix) == 4 and suffix[1:3].isdigit() and suffix[3] in "dD":
        return src.with_suffix(suffix[:3] + ("o" if suffix[3] == "d" else "O"))
    return src.with_name(src.name + ".rnx")


def main(argv: list[str] | None = None) -> int:
    """Command line: ``python -m pdrinex.hatanaka FILE [FILE ...]`` (like CRX2RNX)."""
    import argparse
    import gzip
    import sys

    parser = argparse.ArgumentParser(
        prog="python -m pdrinex.hatanaka",
        description="Decompress Hatanaka compact RINEX (.crx, .YYd; .gz accepted) to RINEX.")
    parser.add_argument("files", nargs="+", help="compact RINEX files")
    parser.add_argument("-o", "--output", help="output file (only with a single input)")
    parser.add_argument("--engine", choices=["auto", "cpp", "python"], default="auto",
                        help="decoder: C++ if installed (auto), or force one")
    args = parser.parse_args(argv)
    if args.output and len(args.files) > 1:
        parser.error("--output needs exactly one input file")
    status = 0
    for name in args.files:
        src = Path(name)
        try:
            data = src.read_bytes()
            if data[:2] == b"\x1f\x8b":  # gzip
                data = gzip.decompress(data)
                if src.suffix.lower() == ".gz":
                    src = src.with_suffix("")
            dst = Path(args.output) if args.output else _default_output(src)
            dst.write_bytes(decode_bytes(data, engine=args.engine))
            print(f"{name} -> {dst}")
        except (OSError, ImportError, CrinexError) as exc:
            print(f"{name}: {exc}", file=sys.stderr)
            status = 1
    return status


if __name__ == "__main__":
    raise SystemExit(main())
