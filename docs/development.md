# Development

## Setup

Use [uv](https://docs.astral.sh/uv/). From the repo root:

```bash
uv sync            # creates .venv, builds the C++ extension (Release), installs pdrinex + pytest
uv run pytest      # runs tests/
```

After changing C++ code, rebuild with:

```bash
uv sync --reinstall-package pdrinex
```

Plain CMake build (for debugging the extension outside Python packaging):

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release \
      -Dpybind11_DIR="$(uv run python -m pybind11 --cmakedir)"
cmake --build build -j
```

pybind11 comes from `build-system.requires`; the build never downloads anything itself.

## Building distributions

```bash
uv build           # sdist + wheel in dist/
```

The version comes from git tags (setuptools-scm); untagged commits build as `0.0.1.devN+g<sha>`.
The sdist leaves out `test_data/`, `bnc_analyzer/` and `opencode.json`.

## Tests

- `pytest`, no network access.
- Small fixtures live in `tests/data/`: header + first 3 epochs/records of full-size daily files
  for station RJNI, broadcast nav (BRDC) and CODE orbits for 2021-03-09. Keep them small.
  `test_data/` holds the remaining full-size files (RINEX 2 for RJNI); it is not shipped.
- `tests/test_api.py` covers the public API; `tests/test_core.py` covers the C++ extension and
  imports it unconditionally, so a broken build fails the tests instead of skipping them.
- When the C++ path replaces `_pure`, compare the two on every fixture (same rows, values equal
  within float tolerance, same epochs).

## Performance

Report wall time and peak RSS on a full-size daily file before and after any change to the hot
path, on Release builds. The tests' fixtures are too small for timing.

The reference file is `RJNI00BRA_R_20210680000_01D_15S_MO.rnx` (33 MB, RINEX 3). It was removed
from the working tree to keep the repo small; restore it from history, outside the repo or into
the gitignored `bench_data/`:

```bash
mkdir -p bench_data
git show 34e0cef:test_data/RJNI00BRA_R_20210680000_01D_15S_MO.rnx > bench_data/RJNI00BRA_R_20210680000_01D_15S_MO.rnx
uv run python benchmarks/bench.py --obs bench_data/RJNI00BRA_R_20210680000_01D_15S_MO.rnx
```

The nav and orbit files are available the same way (`--nav`, `--sp3`):
`test_data/BRDC00WRD_S_20210680000_01D_MN.rnx` and `test_data/COD0MGXFIN_20210680000_01D_05M_ORB.SP3`.

`benchmarks/bench.py` prints wall time per file and the process's peak RSS.

Baseline (pure-Python `read_obs` on the RJNI file, Dec 2026): ~1.0 s.
