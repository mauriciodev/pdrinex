# Development

## Setup

Use [uv](https://docs.astral.sh/uv/). From the repo root:

```bash
uv sync            # creates .venv, installs pdrinex + pytest, builds the C++ core (Release)
uv run pytest      # runs tests/
```

The repo holds two distributions, one uv workspace:

| Distribution | Directory | Build backend | Contents |
|--------------|-----------|---------------|----------|
| `pdrinex` | repo root | hatchling + hatch-vcs | pure Python: `src/pdrinex/` (pure wheel) |
| `pdrinex-compiled` | `compiled/` | scikit-build-core + CMake | `pdrinex_compiled._core` (C++) |

`pip install "pdrinex[compiled]"` installs both; pdrinex imports the core from
`pdrinex_compiled` and checks its `API_VERSION` (`CORE_API_VERSION` in `pdrinex/__init__.py`;
bump both when a core function pdrinex calls changes). Both take their version from the same
git tags. The `core` dependency group (on by default) builds the core in `.venv`.

After changing C++ code, rebuild with:

```bash
uv sync --reinstall-package pdrinex-compiled
```

Test the pure-Python install (no core; C++ tests are skipped):

```bash
uv run --exact --no-group core pytest   # then `uv sync` to get the core back
```

Plain CMake build (for debugging the extension outside Python packaging):

```bash
cmake -S compiled -B build -DCMAKE_BUILD_TYPE=Release \
      -Dpybind11_DIR="$(uv run python -m pybind11 --cmakedir)"
cmake --build build -j
```

pybind11 comes from `build-system.requires`; the build never downloads anything itself.

## Memory safety checks

Build `_core` with AddressSanitizer + UndefinedBehaviorSanitizer and standard-library bounds
checks, then run it over every fixture, the full files in `test_data/`, and ~400 truncation
points per fixture (Linux, GCC):

```bash
cmake -S compiled -B build-asan -DCMAKE_BUILD_TYPE=Debug -DPDRINEX_SANITIZE=ON -DPDRINEX_HARDEN=ON \
      -Dpybind11_DIR="$(uv run python -m pybind11 --cmakedir)"
cmake --build build-asan -j
LD_PRELOAD="$(gcc -print-file-name=libasan.so) $(gcc -print-file-name=libubsan.so)" \
ASAN_OPTIONS=detect_leaks=0 \
uv run python tools/sanitize_check.py build-asan/_core*.so .
```

`LD_PRELOAD` is needed because Python itself is not built with the sanitizers; leak detection is
off because CPython keeps allocations alive at exit. A clean run ends with
`no sanitizer reports`; any memory error aborts with a report.

## Building distributions

```bash
uv build                                  # pdrinex: sdist + pure wheel (py3-none-any) in dist/
uv build --package pdrinex-compiled       # pdrinex-compiled: sdist + platform wheel
```

The version comes from git tags (hatch-vcs / setuptools-scm, same tags for both); untagged
commits build as `0.0.1.devN+g<sha>`. The pdrinex sdist leaves out `compiled/`, `test_data/`,
`bnc_analyzer/`; the pdrinex-compiled sdist holds only `compiled/` (C++ sources, CMake).

Check an install like a user would, in a fresh environment:

```bash
uv venv /tmp/v && uv pip install -p /tmp/v --find-links dist "pdrinex[compiled]"
```

## Tests

- `pytest`. `uv run pytest` runs offline tests only.
- Small fixtures live in `tests/data/`: header + first 3 epochs/records of full-size daily files
  for station RJNI, broadcast nav (BRDC) and CODE orbits for 2021-03-09. Keep them small.
  `test_data/` holds the remaining full-size files (RINEX 2 for RJNI); it is not shipped.
- `tests/test_api.py` covers the public API; `tests/test_core.py` covers the C++ extension.
- Tests that need the core are marked `core` (or parametrized with engine `"cpp"`) and are
  skipped on a pure-Python install. Set `PDRINEX_REQUIRE_CORE=1` where the core must be there
  (CI jobs for `pdrinex-compiled`): a missing or broken core then fails the run.
- When the C++ path replaces `_pure`, compare the two on every fixture (same rows, values equal
  within float tolerance, same epochs).

### Tests on real data (RBMC)

`uv run pytest -m network` runs tests on full daily files from IBGE's RBMC network.
`tests/rbmc.py` downloads them with the standard library only:

- URL layout: `https://geoftp.ibge.gov.br/informacoes_sobre_posicionamento_geodesico/rbmc/dados/<year>/<doy>/<station><doy>1.zip`.
  A daily zip holds RINEX 2 files: Hatanaka-compressed observations (`.YYd`) and GPS/GLONASS/
  Galileo nav (`.YYn`, `.YYg`, `.YYl`).
- Each archive is pinned by SHA-256 in `KNOWN_ARCHIVES` (fixed days keep tests deterministic). To
  add one, download it, run `sha256sum`, and add the entry.
- Cache: `$PDRINEX_TEST_CACHE`, default `~/.cache/pdrinex-tests`. A cached archive is reused
  after its checksum is verified; a corrupted one is downloaded again. Downloads go to a temp file
  and are renamed only after the checksum matches, so an interrupted run never leaves a bad cache.
- RINEX 3 files come from the `dados_RINEX3` folder, one gzip'ed compact file per station and
  day: `.../rbmc/dados_RINEX3/<year>/<doy>/RJNI00BRA_R_<year><doy>0000_01D_15S_MO.crx.gz`.
  `fetch_rbmc_rinex3` fetches them with the same cache rules, pinned in `KNOWN_RINEX3_FILES`.
- Use the session fixtures in `tests/conftest.py` (`rjni_2021_068`, `rjni_2021_068_crx_gz`).
- In CI, persist `$PDRINEX_TEST_CACHE` between runs (e.g. `actions/cache` keyed on `tests/rbmc.py`).
- `tests/test_rbmc_cache.py` tests the cache logic offline through `file://` URLs.

## Performance

Report wall time and peak RSS on a full-size daily file before and after any change to the hot
path, on Release builds. The tests' fixtures are too small for timing.

The reference file is `RJNI00BRA_R_20210680000_01D_15S_MO.rnx` (33 MB, RINEX 3). It was removed
from the working tree to keep the repo small; restore it from history, outside the repo or into
the gitignored `bench_data/`:

```bash
mkdir -p bench_data
git show 34e0cef:test_data/RJNI00BRA_R_20210680000_01D_15S_MO.rnx > bench_data/RJNI00BRA_R_20210680000_01D_15S_MO.rnx
uv run python benchmarks/bench.py --engine cpp    --obs bench_data/RJNI00BRA_R_20210680000_01D_15S_MO.rnx
uv run python benchmarks/bench.py --engine python --obs bench_data/RJNI00BRA_R_20210680000_01D_15S_MO.rnx
```

The nav and orbit files are available the same way (`--nav`, `--sp3`):
`test_data/BRDC00WRD_S_20210680000_01D_MN.rnx` and `test_data/COD0MGXFIN_20210680000_01D_05M_ORB.SP3`.

`benchmarks/bench.py` prints wall time per file and the process's peak RSS.

Current numbers on the RJNI file (Dec 2026, Linux x86_64, Python 3.13, Release build):

| engine | time | peak RSS | rows |
|--------|------|----------|------|
| cpp    | 0.14 s | 152 MB | 1,788,002 |
| python | 0.67 s | 333 MB | 1,788,002 |

The Python reader was 0.81 s / 284 MB before it was split into per-version pieces: it now
reads the file into a list of lines (+49 MB peak) and keeps one datetime per epoch instead of
per row (faster, especially on pandas 2). Measure on pandas 2 as well
(`uv run --with "pandas==2.2.3" ...`): Colab and many installs still ship it, and its object
strings and datetime conversion behave differently from pandas 3's.

(Before the pure-Python column fix the Python reader took ~1.0 s and produced 1,882,076 rows,
~94k of them spurious.)

### Comparing with georinex

`benchmarks/compare_georinex.py` times one reader per process (georinex, or pdrinex with either
engine) on a RINEX 3 OBS file (`.rnx`, or `.crx.gz` read end to end) and prints a checksum of
the values; `--save` dumps them for an exact comparison. georinex goes in its own environment;
setup, commands and the latest results are in the script's docstring. On the RJNI day,
georinex's `obs3-fast-read` branch takes 0.52 s / 532 MB and pdrinex 0.13 s / 184 MB (C++) or
0.46 s / 324 MB (Python), with identical values (checked cell by cell: epoch, satellite,
observable, value).
