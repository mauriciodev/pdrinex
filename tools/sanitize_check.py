"""Exercise a sanitizer-built _core on fixtures, full files, and ~400 truncation points per
fixture. Any memory error or undefined behavior aborts with a sanitizer report.

Usage (see docs/development.md, "Memory safety checks"):
    python tools/sanitize_check.py <path to sanitizer-built _core*.so> <repo root>
"""
import importlib.util
import sys
import tempfile
from pathlib import Path

so, repo = Path(sys.argv[1]), Path(sys.argv[2])
spec = importlib.util.spec_from_file_location("_core", so)
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)

files = [f for f in sorted((repo / "tests/data").iterdir()) + sorted((repo / "test_data").iterdir())
         if f.suffix.lower() not in (".sp3", ".crx") and not f.suffix.lower().endswith("d")]
ok = err = 0


def exercise(path):
    """Call every entry point; columns + touching the arrays checks the NumPy hand-off."""
    global ok, err
    for fn in (core.read_rinex, core.read_obs_columns):
        try:
            out = fn(str(path))
            if fn is core.read_obs_columns:
                float(out["value"].sum()), int(out["epoch_ns"].max(initial=0))
            ok += 1
        except RuntimeError:
            err += 1


for f in files:
    core.read_rinex(str(f))  # real files must parse
    exercise(f)

with tempfile.TemporaryDirectory() as tmp:
    for f in sorted((repo / "tests/data").iterdir()):
        data = f.read_bytes()
        step = max(1, len(data) // 400)
        for cut in range(0, len(data), step):  # truncate anywhere, incl. mid-line
            p = Path(tmp) / "t"
            p.write_bytes(data[:cut])
            exercise(p)
print(f"RINEX reader clean: {ok} parsed, {err} rejected with RuntimeError, no sanitizer reports")

# CRINEX decoder: real files must decode; truncated and byte-mutated copies must either decode
# or raise CrinexError (a ValueError), never crash.
import random  # noqa: E402

rng = random.Random(1)
crx_files = [f for f in sorted((repo / "tests/data").iterdir()) + sorted((repo / "test_data").iterdir())
             if f.suffix.lower() == ".crx" or f.suffix.lower().endswith("d")]
ok = err = 0


def decode(data):
    global ok, err
    try:
        core.crinex_decode(data)
        ok += 1
    except core.CrinexError:
        err += 1


for f in crx_files:
    core.crinex_decode(f.read_bytes())  # real files must decode
    if f.stat().st_size > 1_000_000:
        continue  # full-day files: decoded once above; fuzz the small fixtures
    data = f.read_bytes()
    step = max(1, len(data) // 400)
    for cut in range(0, len(data), step):
        decode(data[:cut])
    alphabet = b" &>0123456789-+\n\r\x1aAGx"
    for _ in range(2000):
        buf = bytearray(data)
        for _ in range(rng.randint(1, 8)):
            buf[rng.randrange(len(buf))] = rng.choice(alphabet)
        decode(bytes(buf))
print(f"CRINEX decoder clean: {ok} decoded, {err} rejected with CrinexError, "
      f"no sanitizer reports ({len(crx_files)} real files)")
