"""Compare pdrinex with georinex on one RINEX 3 observation file: time, peak RSS and values.

Runs ONE reader per process, so the peak RSS is that reader's alone. Prints the best of N runs
and a checksum of the values read (count and sum of the sorted non-blank values), so readers
can be checked against each other. ``--save`` writes the sorted values to a .npy file for an
exact comparison (``numpy.array_equal``).

georinex is not a pdrinex dependency: install it in its own environment, e.g. a branch:

    uv venv /tmp/geo && uv pip install -p /tmp/geo "georinex @ git+https://github.com/mauriciodev/georinex@obs3-fast-read"
    /tmp/geo/bin/python benchmarks/compare_georinex.py georinex FILE.rnx
    uv run python benchmarks/compare_georinex.py pdrinex-cpp FILE.rnx
    uv run python benchmarks/compare_georinex.py pdrinex-python FILE.rnx

``.crx.gz`` input is read end to end: georinex.load handles it itself (via the `hatanaka`
package); for pdrinex the script gunzips, decodes with pdrinex.hatanaka (same engine), writes
the .rnx to a temp dir and reads it, all inside the timing.

Results (2026-12-06, i5-12450HX, RJNI 2021-03-09, 1,788,002 values, identical in all readers):

    reader                      .rnx              .crx.gz
    georinex obs3-fast-read     0.52 s  532 MB    0.87 s  568 MB   (branch at f4ffefd)
    pdrinex-cpp                 0.13 s  184 MB    0.26 s  225 MB
    pdrinex-python              0.46 s  324 MB    2.07 s  1069 MB

georinex returns a wide xarray.Dataset (time x sv per observation type), pdrinex a long
DataFrame (one row per observation); the times include building each.
"""

from __future__ import annotations

import argparse
import gzip
import resource
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

READERS = ["georinex", "pdrinex-cpp", "pdrinex-python"]


def read_values(reader: str, path: Path) -> np.ndarray:
    """Read ``path`` with ``reader``; return the non-blank observation values."""
    if reader == "georinex":
        try:
            import georinex
        except ImportError:
            sys.exit("georinex is not installed in this environment (see this script's docstring)")
        ds = georinex.load(path)
        vals = np.concatenate([ds[v].values.ravel() for v in ds.data_vars])
        return vals[~np.isnan(vals)]

    import pdrinex
    from pdrinex import hatanaka

    engine = reader.split("-", 1)[1]
    src = path
    with tempfile.TemporaryDirectory() as tmp:
        if path.name.endswith(".gz") or path.suffix.lower() == ".crx":
            data = path.read_bytes()
            if data[:2] == b"\x1f\x8b":
                data = gzip.decompress(data)
            src = Path(tmp) / "day.rnx"
            src.write_bytes(hatanaka.decode_bytes(data, engine=engine))
        return pdrinex.read_obs(src, engine=engine)["observable"].to_numpy()


def peak_rss_mb() -> float:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss / 1024**2 if sys.platform == "darwin" else rss / 1024  # bytes on macOS, KiB on Linux


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("reader", choices=READERS)
    parser.add_argument("file", type=Path, help="RINEX 3 OBS file (.rnx, .crx or .crx.gz)")
    parser.add_argument("--runs", type=int, default=3, help="timed runs; the best is reported")
    parser.add_argument("--save", type=Path, help="write the sorted values to this .npy file")
    args = parser.parse_args(argv)

    best = float("inf")
    for _ in range(args.runs):
        t = time.perf_counter()
        vals = read_values(args.reader, args.file)
        best = min(best, time.perf_counter() - t)
    vals = np.sort(vals)
    if args.save:
        np.save(args.save, vals)
    print(f"{args.reader:15s} {args.file.name:45s} {best:7.2f} s  peak {peak_rss_mb():5.0f} MB  "
          f"values {vals.size:,} sum {vals.sum():.6e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
