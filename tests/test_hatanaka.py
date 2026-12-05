"""Tests for the Hatanaka (compact RINEX) decoder, pdrinex.hatanaka, on both engines.

Fixtures obs_rnx2.21d / obs_rnx3.crx are the first 3 epochs of real RBMC compact files;
their references obs_rnx2.21o / obs_rnx3.rnx are the first 3 epochs of the matching
original RINEX files.
"""

import random
from pathlib import Path

import numpy as np
import pytest

import pdrinex
from pdrinex import hatanaka
from pdrinex.hatanaka import CrinexError, _fmt_scaled, _rebuild_arcs, _repair, _value_text

DATA = Path(__file__).parent / "data"
FIXTURES = ["obs_rnx2.21d", "obs_rnx3.crx"]


@pytest.fixture(params=["cpp", "python"])
def engine(request):
    return request.param


def norm(text: str) -> list[str]:
    return [line.rstrip() for line in text.splitlines()]


def outcome(data: bytes, engine: str):
    """Decoded bytes, or the error (type, line number, message) for malformed input."""
    try:
        return hatanaka.decode_bytes(data, engine=engine)
    except CrinexError as exc:
        return ("error", exc.line_no, str(exc))


# ------------------------------------------------------------------ real fixtures


@pytest.mark.parametrize("crx, rnx", [
    ("obs_rnx2.21d", "obs_rnx2.21o"),   # CRINEX 1.0 / RINEX 2.11
    ("obs_rnx3.crx", "obs_rnx3.rnx"),   # CRINEX 3.0 / RINEX 3.04
])
def test_decodes_to_reference(crx, rnx, engine):
    out = hatanaka.decompress(DATA / crx, engine=engine)
    assert norm(out) == norm((DATA / rnx).read_text())


@pytest.mark.core
@pytest.mark.parametrize("name", FIXTURES)
def test_engines_give_identical_bytes(name):
    data = (DATA / name).read_bytes()
    assert hatanaka.decode_bytes(data, engine="cpp") == hatanaka.decode_bytes(data, engine="python")


def test_accepts_bytes(engine):
    data = (DATA / "obs_rnx3.crx").read_bytes()
    assert hatanaka.decompress(data, engine=engine) == hatanaka.decompress(DATA / "obs_rnx3.crx")


def test_crlf_input(engine):
    data = (DATA / "obs_rnx2.21d").read_bytes().replace(b"\n", b"\r\n")
    out = hatanaka.decompress(data, engine=engine)
    assert norm(out) == norm((DATA / "obs_rnx2.21o").read_text())


@pytest.mark.core
def test_auto_uses_cpp_when_installed_and_python_otherwise(monkeypatch):
    data = (DATA / "obs_rnx3.crx").read_bytes()
    calls = []
    real = pdrinex._core.crinex_decode
    monkeypatch.setattr(pdrinex._core, "crinex_decode", lambda d: calls.append(1) or real(d))
    ref = hatanaka.decode_bytes(data)
    assert calls == [1]
    monkeypatch.setattr(pdrinex, "_core", None)
    assert hatanaka.decode_bytes(data) == ref  # pure-Python fallback
    with pytest.raises(ImportError, match=r'pip install "pdrinex\[compiled\]"'):
        hatanaka.decode_bytes(data, engine="cpp")


@pytest.mark.parametrize("name, expected", [
    ("x.crx", "x.rnx"), ("rjni0681.21d", "rjni0681.21o"), ("RJNI0681.21D", "RJNI0681.21O"),
])
def test_decompress_file_default_names(tmp_path, name, expected):
    src = tmp_path / name
    src.write_bytes((DATA / "obs_rnx3.crx").read_bytes())
    out = hatanaka.decompress_file(src)
    assert out == tmp_path / expected
    assert out.read_text() == hatanaka.decompress(src)


def test_decompress_file_unknown_suffix_appends_rnx(tmp_path):
    src = tmp_path / "data.bin"
    src.write_bytes((DATA / "obs_rnx3.crx").read_bytes())
    assert hatanaka.decompress_file(src) == tmp_path / "data.bin.rnx"


def test_command_line_handles_gzip_and_errors(tmp_path, capsys):
    import gzip

    gz = tmp_path / "RJNI_test.crx.gz"
    gz.write_bytes(gzip.compress((DATA / "obs_rnx3.crx").read_bytes()))
    bad = tmp_path / "plain.rnx"
    bad.write_bytes((DATA / "obs_rnx3.rnx").read_bytes())
    assert hatanaka.main([str(gz), str(bad)]) == 1  # one file failed
    out = tmp_path / "RJNI_test.rnx"
    assert norm(out.read_text()) == norm((DATA / "obs_rnx3.rnx").read_text())
    captured = capsys.readouterr()
    assert f"-> {out}" in captured.out
    assert "not a compact RINEX" in captured.err


@pytest.mark.parametrize("engine_opt", ["cpp", "python"])
def test_command_line_output_and_engine_options(tmp_path, engine_opt):
    dst = tmp_path / "out.21o"
    args = [str(DATA / "obs_rnx2.21d"), "-o", str(dst), "--engine", engine_opt]
    assert hatanaka.main(args) == 0
    assert norm(dst.read_text()) == norm((DATA / "obs_rnx2.21o").read_text())


def test_is_crinex():
    assert hatanaka.is_crinex((DATA / "obs_rnx3.crx").read_bytes().splitlines()[0])
    assert not hatanaka.is_crinex((DATA / "obs_rnx3.rnx").read_text().splitlines()[0])


# ------------------------------------------------------------------ errors


def test_rejects_plain_rinex(engine):
    with pytest.raises(CrinexError, match="line 1: not a compact RINEX"):
        hatanaka.decompress(DATA / "obs_rnx3.rnx", engine=engine)


def test_rejects_unknown_crinex_version(engine):
    data = b"2.0" + (DATA / "obs_rnx3.crx").read_bytes()[3:]
    with pytest.raises(CrinexError, match="line 1: unsupported CRINEX version '2.0'"):
        hatanaka.decode_bytes(data, engine=engine)


def test_difference_without_arc_start_reports_line(engine):
    lines = (DATA / "obs_rnx3.crx").read_bytes().splitlines()
    i = next(k for k, l in enumerate(lines) if l.startswith(b"3&22953502063"))
    lines[i] = lines[i][2:]  # drop the "3&" arc start of C19's first value
    with pytest.raises(CrinexError, match=f"line {i + 1}: difference without arc"):
        hatanaka.decompress(b"\n".join(lines), engine=engine)


def test_bad_value_reports_line(engine):
    lines = (DATA / "obs_rnx2.21d").read_bytes().splitlines()
    i = next(k for k, l in enumerate(lines) if l.startswith(b"3&27322943008"))
    lines[i] = b"3&2732x943008" + lines[i][13:]
    with pytest.raises(CrinexError, match=f"line {i + 1}: bad value"):
        hatanaka.decompress(b"\n".join(lines), engine=engine)


def test_value_too_large(engine):
    lines = (DATA / "obs_rnx3.crx").read_bytes().splitlines()
    i = next(k for k, l in enumerate(lines) if l.startswith(b"3&22953502063"))
    lines[i] = b"3&10000000000000" + lines[i][13:]  # 1e10 m: no room in F14.3
    with pytest.raises(CrinexError, match="too large for F14.3"):
        hatanaka.decompress(b"\n".join(lines), engine=engine)


@pytest.mark.core
@pytest.mark.parametrize("name", FIXTURES)
def test_engines_agree_on_every_truncation(name):
    """Cut the file at many points after the header: both engines must decode the same text
    or fail at the same line (cuts at epoch boundaries are valid files)."""
    data = (DATA / name).read_bytes()
    header_end = data.index(b"END OF HEADER")
    for cut in range(header_end, len(data), 37):
        cpp, py = outcome(data[:cut], "cpp"), outcome(data[:cut], "python")
        if isinstance(py, bytes):
            assert cpp == py, cut
        else:
            assert isinstance(cpp, tuple) and cpp[1] == py[1], (cut, cpp, py)


def test_event_records_are_echoed(engine):
    lines = (DATA / "obs_rnx2.21d").read_bytes().splitlines()
    header_end = next(k for k, l in enumerate(lines) if b"END OF HEADER" in l) + 1
    # Second epoch: replace its difference line by the full line (events reset the text).
    first = _repair(b"", lines[header_end])
    nsat = int(first[29:32])
    second_at = header_end + 2 + nsat
    full_second = b"&" + _repair(first, lines[second_at])[1:]
    event = [b"&21  3  9  0  0 10.0000000  4  1",
             b"inserted comment                                            COMMENT"]
    data = b"\n".join(lines[:second_at] + event + [full_second] + lines[second_at + 1:])
    out = norm(hatanaka.decompress(data, engine=engine))
    ref = norm((DATA / "obs_rnx2.21o").read_text())
    i = out.index(" 21  3  9  0  0 10.0000000  4  1")
    assert out[i + 1] == event[1].decode()
    assert out[:i] + out[i + 2:] == ref


# ------------------------------------------------------------------ synthetic arcs (both engines)


def crinex3(epoch_lines_and_sats: list[bytes]) -> bytes:
    header = [
        b"3.0                 COMPACT RINEX FORMAT                    CRINEX VERS   / TYPE",
        b"test                                                        CRINEX PROG / DATE",
        b"     3.04           OBSERVATION DATA    M                   RINEX VERSION / TYPE",
        b"G    2 C1C L1C                                              SYS / # / OBS TYPES",
        b"                                                            END OF HEADER",
    ]
    return b"\n".join(header + epoch_lines_and_sats) + b"\n"


@pytest.mark.core
def test_random_arcs_and_clock_match_between_engines():
    """Random arcs of every order (with restarts, blanks, flags and clock arcs): the C++
    decoder must match the NumPy reference exactly."""
    rng = random.Random(11)
    body = [b"> 2021 03 09 00 00  0.0000000  0  2      G01G02"]
    first = True
    for ep in range(60):
        if not first:
            body.append(b" " * 26 + str(ep % 10).encode())  # change the seconds digit
        clock = f"{rng.randint(1, 3)}&{rng.randint(-10**9, 10**9)}" if first or rng.random() < 0.1 \
            else str(rng.randint(-1000, 1000))
        body.append(clock.encode())
        for _sat in range(2):
            toks = []
            for _j in range(2):
                if first or rng.random() < 0.08:
                    toks.append(f"{rng.randint(1, 5)}&{rng.randint(-10**10, 10**10)}")
                else:
                    toks.append(str(rng.randint(-10**5, 10**5)))
            flags = "".join(rng.choice(" 01&") for _ in range(rng.randint(0, 4)))
            body.append((" ".join(toks) + " " + flags).rstrip().encode())
        first = False
    data = crinex3(body)
    assert hatanaka.decode_bytes(data, engine="cpp") == hatanaka.decode_bytes(data, engine="python")


# ------------------------------------------------------------------ building blocks (Python)


def naive_rebuild(tokens):
    """Reference: decode one series sequentially, straight from the format description.

    tokens: list of (order or None, value); order starts an arc."""
    out, d, n, k = [], [], 0, 0
    for order, v in tokens:
        if order is not None:
            n, k, d = order, 0, [v]
        else:
            cur = [v]
            if k < n:
                k += 1
                for j in range(k):
                    cur.append(cur[j] + d[j])
            else:
                for j in range(k):
                    cur.append(cur[j] + d[j + 1])
            d = cur
        out.append(d[-1])
    return out


def test_rebuild_arcs_matches_sequential_reference():
    rng = random.Random(7)
    series, epochs, orders, vals, expected = [], [], [], [], []
    for sid in range(40):
        toks = []
        for _arc in range(rng.randint(1, 4)):
            n = rng.randint(1, 5)
            length = rng.randint(1, 30)
            toks.append((n, rng.randint(-10**11, 10**11)))
            toks += [(None, rng.randint(-10**6, 10**6)) for _ in range(length - 1)]
        for j, (o, v) in enumerate(toks):
            series.append(sid)
            epochs.append(j)  # consecutive epochs; arcs restart via the order marker
            orders.append(-1 if o is None else o)
            vals.append(v)
        expected.append(naive_rebuild(toks))
    # Interleave series as in a file (epoch-major order).
    order = sorted(range(len(series)), key=lambda k: (epochs[k], series[k]))
    s = np.array(series)[order]
    e = np.array(epochs)[order]
    o = np.array(orders)[order]
    v = np.array(vals, dtype=np.int64)[order]
    got = _rebuild_arcs(s, e, o, v, np.zeros(len(s), np.int64), np.ones(1, np.int64))
    for sid in range(40):
        assert got[s == sid].tolist() == expected[sid]


def test_value_text_matches_fortran_f14_3():
    rng = np.random.default_rng(3)
    values = np.concatenate([
        rng.integers(-10**9, 10**12, 20000),
        [0, 1, -1, 5, -5, 999, -999, 1000, -1000, 10**12, -(10**12) + 1],
    ])
    text = _value_text(values)
    for v, row in zip(values.tolist(), text):
        sign = "-" if v < 0 else ""
        whole, frac = divmod(abs(v), 1000)
        assert row.tobytes().decode() == f"{sign}{whole}.{frac:03d}".rjust(14)


def test_value_text_rejects_too_large():
    with pytest.raises(CrinexError, match="too large"):
        _value_text(np.array([10**13]))


@pytest.mark.parametrize("value, expected", [
    (0, b"     .000000000"), (2000, b"     .000002000"), (-2000, b"    -.000002000"),
    (1_500_000_000, b"    1.500000000"), (-12_000_000_000, b"  -12.000000000"),
])
def test_clock_format(value, expected):
    assert _fmt_scaled(value, 9, 15) == expected


def test_repair():
    assert _repair(b"abcdef", b"  X & ") == b"abXd f"  # ' ' keeps, 'X' replaces, '&' blanks
    assert _repair(b"ab", b"   z") == b"ab z"
    assert _repair(b"abc", b"") == b"abc"
