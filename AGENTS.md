# AGENTS.md

Guidance for AI coding agents (Claude Code, opencode, etc.) and humans working in this repo.

## Project goal

Build a **very fast RINEX parser** with a **C++ core** and a **Python API that returns pandas DataFrames**.
Speed is the main feature: every design choice should be judged by parse time and peak memory on
real daily files (e.g. 24h, 15s/30s, multi-GNSS observation files of 50–200 MB).

## Repository layout

| Path | What it is |
|------|------------|
| `pdrinex.py` | Original pure-Python reader (`pdrinex` class). **Reference implementation** and correctness oracle. Slow. |
| `test_data/` | Sample files: RINEX 3 OBS (`*_MO.rnx`), RINEX 3 mixed NAV (`*_MN.rnx`), SP3 orbits (`*.SP3`). |
| `bnc_analyzer/` | Standalone script converting BNC `.ppp` output to xlsx. Unrelated to the parser; leave it alone unless asked. |
| `src/rinex_reader.cpp` | C++17 + pybind11 core (`rinex_reader` module, `read_rinex(path)`), imported from an older, deleted prototype repo. **Starting point**, not finished code: returns `py::dict`s rather than DataFrames. |
| `python/` | Stub Python wrapper/example/test files from the same prototype. Expect to restructure. |
| `CMakeLists.txt`, `pyproject.toml` | Build: CMake (fetches pybind11 v2.12.0) driven by scikit-build-core. |
| `opencode.json` | opencode config (local Ollama provider). |

## Current API (pure Python, `pdrinex.py`)

```python
from pdrinex import pdrinex
r = pdrinex()
obs, header, pos = r.readRinexObs(path)   # long format: observable, observableid, satellite, epoch
nav, header      = r.readRinexNav(path)   # satellite, epoch, ephemeris (list of strings)
sp3, header      = r.readSP3(path)        # satellite, epoch, X, Y, Z [m], dt_s [s]
```

Known limitations of the reference: RINEX 3 OBS only, LLI/SSI flags dropped, nav values kept as
strings (with `D` exponents unconverted), epoch flags ignored. Note `readRinexObs` returns 3 values
although `README.md` shows 2.

## Target architecture

- **C++ does all the text parsing.** No per-line or per-value Python objects. Read the whole file
  (or mmap it) and parse fixed-width columns by offset — avoid `std::stringstream`, `std::regex`,
  `std::stod` on substrings, and per-value heap allocations. Use `std::from_chars` or a hand-written
  fixed-format float parser.
- **Columnar output.** C++ fills contiguous typed buffers (`std::vector<double>`, `int64` epochs,
  small integer codes for satellite/observation type) and hands them to Python as NumPy arrays via
  pybind11 (zero-copy with capsule ownership where possible). Python builds the DataFrame from those
  arrays; use `pd.Categorical.from_codes` for satellite / obs code columns.
- **Epochs** as `int64` nanoseconds → `datetime64[ns]` column. Keep the file's time system (GPST
  etc.) and record it; do not silently convert to UTC.
- **Missing values** are `NaN`, not dropped rows, if a wide layout is used; in long layout, blank
  fields produce no row (matches reference).
- **Thin Python layer** (`pdrinex`-style wrapper) for DataFrame assembly, header dict, and a
  pure-Python fallback when the extension is not built.
- Release the GIL during parsing (`py::gil_scoped_release`) so files can be parsed in threads.

## Format scope / gotchas

- RINEX 3.0x/4.0x OBS: epoch lines start with `>`; each sat line is `SNN` + 16-char fields
  (14.3 value, LLI, SSI). Obs types per system come from `SYS / # / OBS TYPES` (continuation lines).
- RINEX 2.x OBS: satellite list in the epoch header (continuation lines after 12 sats), 80-column
  wrapping of observation lines (5 obs per line). Event flags > 1 introduce header records, not data.
- NAV: values are 19-char `D19.12` fields — replace `D`/`d` with `E`. Record length differs by
  system (GLONASS/SBAS shorter). RINEX 4 NAV adds `> EPH/STO/EOP/ION` record headers.
- Handle CRLF line endings, trailing-space-trimmed lines (shorter than 80 cols), and gzip/Hatanaka
  (`.crx`, `.Z`, `.gz`) — decompression can be a later step but keep the reader input-agnostic.

## Build & run

Use `uv` for Python environments (pandas is not installed system-wide).

```bash
# Reference implementation
uv run --no-project --with pandas python pdrinex.py

# C++ extension (from repo root)
uv pip install -e .            # scikit-build-core + pybind11, Release build
# or plain CMake:
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j
```

Always benchmark **Release** builds. Toolchain available: g++, cmake (≥3.20), uv.

## Testing & verification

- Correctness: compare the C++ path against `pdrinex.py` on everything in `test_data/` (same rows,
  values equal within float tolerance, same epochs). Add new reference files to `test_data/` only if
  small; large files go in a gitignored directory.
- Use `pytest`. Tests must not depend on network access.
- Every change ships with at least one **new unit test** covering it (a new behavior, a bug fix, or
  a smoke test proving a moved/refactored component still builds, imports and runs).
- Performance: report wall time and peak RSS for `test_data/RJNI00BRA_R_20210680000_01D_15S_MO.rnx`
  before/after any change to the hot path. Don't claim a speedup without numbers.
  Baseline (pure Python `readRinexObs`, Dec 2026): ~1.0 s on that file.

## Conventions

- C++17 (C++20 only if it buys something concrete), no external deps beyond pybind11/NumPy.
- Python ≥ 3.9, type hints on the public API, docstrings on public functions.
- Keep the public Python API stable; if it changes, update `README.md` and this file.
- Small, focused commits. Don't commit build artifacts (`build/`, `*.so`, wheels).
- Ask before large refactors of `pdrinex.py` — it is the correctness oracle.

## Agent workflow

- Edit files with the agent's file-editing tool (e.g. Claude Code's Edit/Write), not with Python,
  sed or other scripts run through the shell. Use the shell to build, run, test and inspect.
