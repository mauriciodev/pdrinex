# Roadmap: ship pdrinex as a Python package

Defaults unless decided otherwise: package name `pdrinex`, bindings with pybind11.

## 1. Package layout
- [x] Move to a `src/` layout:
  ```
  src/pdrinex/__init__.py      # public API: read_obs(), read_nav(), read_sp3() -> DataFrames
  src/pdrinex/_pure.py         # current pdrinex.py: fallback + correctness reference
  src/pdrinex/_frames.py       # C++ output -> DataFrames
  cpp/rinex_reader.cpp         # compiled as pdrinex._core
  tests/
  ```
  (Later split: the C++ core moved to `compiled/`, the `pdrinex-compiled` distribution; see 5.)
- [x] `_frames.py` (done in 4b, once `_core` was correct).
- [x] Ship the compiled module inside the package (`pdrinex._core`), not as a top-level module.
- [x] Keep `from pdrinex import pdrinex` working (re-export the class) for existing users.

## 2. Offline, working build
- [x] Drop the static library target in `CMakeLists.txt` (it breaks the build).
- [x] Replace `FetchContent` with `find_package(pybind11 CONFIG)`; pybind11 comes from
      `build-system.requires`, so sdist builds need no network.
- [x] `install(TARGETS _core DESTINATION pdrinex)`.

## 3. `pyproject.toml`
- [x] `name = "pdrinex"` (free on PyPI and TestPyPI as of 2026-12-05).
- [x] `requires-python = ">=3.11"`.
- [x] Dependencies `numpy`, `pandas`; dev group with `pytest`.
- [x] `license = "MIT"`, classifiers, version from git tags (setuptools-scm via scikit-build-core).
- [x] `[tool.scikit-build]`: `wheel.packages = ["src/pdrinex"]`; `sdist.exclude` for large
      `test_data/` files.

## 4. Environment and tests
- [x] `uv sync` → `.venv` + `uv.lock` (commit the lock file).
- [x] Small RINEX extracts in `tests/data/`.
- [x] Smoke tests for the public API and for `_core` (import + read).
- [x] C++ path checked against `_pure` on the RINEX 3 OBS fixture (exact match).
- [x] `_pure` reads RINEX 2 OBS and NAV, refactored into pieces shared with RINEX 3/4; both
      engines match exactly on the RINEX 2 fixtures and full RJNI days (nav: as floats).
- [x] Opt-in `network` tests on real RBMC data with a cached, checksum-pinned downloader
      (`tests/rbmc.py`, standard library only).

## 4b. Make `_core` correct (needed before it backs the public API)
- [x] Fix `_pure`: OBS and NAV fields were cut after stripping the line, corrupting values
      ≥ 1e8, shifting fields after blanks, and moving minus signs (found while building the
      C++ comparison).
- [x] Fix the `_core` prototype bugs, each with a test: RINEX 2 OBS (wrapped lines, continued
      satellite lists), NAV columns and `D` exponents, per-system NAV record lengths, blank
      fields as `NaN`, observation types in the header, event epochs skipped.
- [x] C++20 rewrite with memory-safety rules (`architecture.md`), strict warnings, and a
      sanitizer check (`tools/sanitize_check.py`): clean on fixtures, full files and ~2,000
      truncated inputs.
- [x] RINEX 2 fixtures in `tests/data/` (cut from `test_data/rjni0681.21*`).
- [x] Add `_frames.py` and switch `read_obs` / `read_nav` to `_core`, keeping `_pure` as fallback
      (`engine="auto" | "cpp" | "python"`). OBS uses columnar NumPy output (pulled forward from
      step 7: building frames from per-epoch dicts would have been slower than `_pure`).
      Full RJNI RINEX 3 daily file: identical DataFrame, 0.81 s → 0.14 s, 284 → 152 MB peak.

## 4c. RINEX 4 (soon)
- [ ] RINEX 4.0x OBS: same layout as 3.0x; accept version 4 headers and test with a fixture.
- [ ] RINEX 4.0x NAV: `> EPH`, `> STO`, `> EOP`, `> ION` record headers; parse EPH records by
      message type (LNAV, CNAV, CNV2, INAV, FNAV, D1/D2, ...), whose lengths differ.
  - Done in `_pure`: EPH records read with the RINEX 3 layout, other records skipped (synthetic
    test). The C++ core still only skips the `>` line, so it appends ION/STO/EOP values to the
    previous ephemeris: port the same rule.
- [ ] Get RINEX 4 sample files (IGS/BKG publish RINEX 4 nav; check whether RBMC does) and add
      them as fixtures or pinned `network` downloads.

## 5. Wheels (CI)
- [x] Two distributions: `pdrinex` (pure Python, one `py3-none-any` wheel, installs anywhere)
      and `pdrinex-compiled` (`compiled/`, the C++ core), installed by `pdrinex[compiled]`;
      pdrinex checks the core's `API_VERSION`. Tests skip C++ cases without the core.
- [ ] cibuildwheel on GitHub Actions for `pdrinex-compiled` only: manylinux x86_64/aarch64,
      macOS arm64/x86_64, Windows; Python 3.11–3.14; plus an sdist. Pin `manylinux_2_28`
      (GCC 12+) for C++20; avoid `manylinux2014` (GCC 10, partial C++20). `pdrinex` needs one
      `uv build`.
- [ ] CI test matrix: pure install (`--no-group core`) and compiled (`PDRINEX_REQUIRE_CORE=1`);
      pandas 2.2 and 3.
- [ ] Pin the extra to the same release (`pdrinex-compiled==X.Y.Z`) when publishing, e.g. with
      a hatch metadata hook; until then the `API_VERSION` check guards mismatches.
- [ ] CI job running the sanitizer check (`docs/development.md`, "Memory safety checks").
- [ ] `test-command = "pytest {project}/tests"` so every wheel is tested (offline tests only).
- [ ] Separate scheduled job running `pytest -m network`, with `$PDRINEX_TEST_CACHE` persisted.
- [ ] Decide pybind11 vs nanobind (nanobind: stable ABI on 3.12+ → one wheel per platform,
      slightly faster). Decide before the bindings grow.

## 6. Publish
- [ ] TestPyPI dry run, then PyPI via trusted publishing (GitHub OIDC, no tokens), for both
      `pdrinex` and `pdrinex-compiled` (reserve both names).
- [ ] Release on version tags (`v0.1.0`) that trigger the build/publish workflow.
- [ ] Short CHANGELOG; README updated with the new API.

## 7. Performance (after 0.1.0)
- [x] Columnar C++ output as NumPy arrays for OBS (done early, in 4b).
- [ ] Fused parser: write straight into the columns instead of per-epoch structs, and parse
      the fixed-format F14.3 fields with a hand-written integer-based parser instead of the
      general-purpose float parser.
- [ ] Optional `pd.Categorical` satellite/type columns (much less memory than strings).

## 8. Compressed input and Hatanaka (compact RINEX) support (later, after 4b)

Files can be wrapped twice: an outer compression or archive (gzip, `.Z`, zip), then Hatanaka
inside it (e.g. IGS `.crx.gz`, RBMC zip with `.YYd`). Each layer turns one memory buffer into
another before the parser runs:

```
file / bytes ─▶ outer: gzip │ .Z │ zip ─▶ Hatanaka (CRX) ─▶ RINEX text ─▶ parser ─▶ arrays
```

No new dependencies: gzip/zip via the Python standard library (zlib is compiled C), the rest in
our own C++.

- [ ] **Buffer input + detection.** C++ parses from a memory buffer instead of an open file.
      Detect format by first bytes, not extension: `1f 8b` gzip, `1f 9d` `.Z`, `PK\x03\x04` zip,
      `COMPACT RINEX FORMAT` label on the first line for Hatanaka.
- [ ] **gzip and zip** unpacked in Python (`gzip`, `zipfile`), bytes passed to C++.
- [x] **Pure-Python CRINEX 1.0 + 3.0 decoder**, `pdrinex.hatanaka` (NumPy-vectorized; also a
      command line, `python -m pdrinex.hatanaka`). Written from the format description, no
      RNXCMP code (its license is "all rights reserved"). No pure-Python decoder existed: the
      `hatanaka` PyPI package wraps the RNXCMP C tools. Output: RINEX text.
  - Oracle met: full RBMC days decode exactly (trailing blanks aside): `rjni0681.21d` →
    `rjni0681.21o` (591,070 lines, 1.1 s) and RBMC `dados_RINEX3` `RJNI00BRA_R_20210680000_01D_15S_MO.crx.gz`
    → the RINEX 3 original from commit 34e0cef (186,348 lines, 1.3 s). Network tests check both by
    SHA-256; offline fixtures `tests/data/obs_rnx2.21d` / `obs_rnx3.crx` are their first 3 epochs.
- [ ] **`read_obs` accepts CRINEX** (and gzip) directly: detect, decode, parse.
- [x] **C++ CRINEX decoder** (`cpp/crinex.cpp`, `_core.crinex_decode`): byte-identical to the
      Python one on fixtures, full days, every truncation and random arcs; 0.08–0.09 s per day
      vs 1.1–1.3 s (13–15x). `hatanaka.decompress(engine="auto")` uses it when installed; the
      Python one stays as the reference and the no-compiler fallback. Sanitizer check fuzzes it.
- [ ] **`.Z` (Unix compress / LZW)** decompression in C++ (~150 lines; not in Python's
      standard library). Mostly for older IGS archives.
- [ ] **Fused fast path:** decode CRX integers straight into value arrays, skipping RINEX text
      and float parsing. Only after the text path matches the oracle; measure with
      `benchmarks/bench.py`.
- [ ] Then drop `test_data/rjni0681.21*`: the cached RBMC downloader supplies all of them.
