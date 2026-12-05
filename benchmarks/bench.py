"""Time pdrinex readers on full-size files.

Usage: uv run python benchmarks/bench.py [--obs FILE] [--nav FILE] [--sp3 FILE]
"""

from __future__ import annotations

import argparse
import resource
import sys
import time

import pdrinex


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Time the pdrinex readers.")
    parser.add_argument("--obs", help="RINEX 3 observation file")
    parser.add_argument("--nav", help="RINEX 3 navigation file")
    parser.add_argument("--sp3", help="SP3 orbit file")
    args = parser.parse_args(argv)
    if not (args.obs or args.nav or args.sp3):
        parser.error("give at least one of --obs, --nav, --sp3")

    for kind, path, read in (
        ("OBS", args.obs, pdrinex.read_obs),
        ("NAV", args.nav, pdrinex.read_nav),
        ("SP3", args.sp3, pdrinex.read_sp3),
    ):
        if path:
            start = time.perf_counter()
            df = read(path)
            elapsed = time.perf_counter() - start
            print(f"{kind} read in {elapsed:0.4f} seconds ({len(df)} rows)")

    if sys.platform != "win32":
        peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
        if sys.platform == "darwin":  # ru_maxrss is bytes on macOS, KiB on Linux
            peak_mb /= 1024
        print(f"Peak RSS {peak_mb:0.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
