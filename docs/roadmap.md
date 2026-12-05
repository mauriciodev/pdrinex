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
- [ ] `_frames.py`: deferred until `_core` output is correct (see `architecture.md`, "Known
      issues"). Until then the public API is backed by `_pure`.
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
- [ ] C++ path checked against `_pure` on every fixture: blocked on the `_core` fixes.
- [x] Opt-in `network` tests on real RBMC data with a cached, checksum-pinned downloader
      (`tests/rbmc.py`, standard library only).

## 4b. Make `_core` correct (needed before it backs the public API)
- [ ] Fix the issues listed in `architecture.md` ("Known issues in `_core`"), each with a test.
- [ ] Add `_frames.py` and switch `read_obs` / `read_nav` to `_core`, keeping `_pure` as fallback.
- [ ] RINEX 2 fixtures in `tests/data/` (cut from `test_data/rjni0681.21*`).

## 5. Wheels (CI)
- [ ] cibuildwheel on GitHub Actions: manylinux x86_64/aarch64, macOS arm64/x86_64, Windows;
      Python 3.11–3.14; plus an sdist.
- [ ] `test-command = "pytest {project}/tests"` so every wheel is tested (offline tests only).
- [ ] Separate scheduled job running `pytest -m network`, with `$PDRINEX_TEST_CACHE` persisted.
- [ ] Decide pybind11 vs nanobind (nanobind: stable ABI on 3.12+ → one wheel per platform,
      slightly faster). Decide before the bindings grow.

## 6. Publish
- [ ] TestPyPI dry run, then PyPI via trusted publishing (GitHub OIDC, no tokens).
- [ ] Release on version tags (`v0.1.0`) that trigger the build/publish workflow.
- [ ] Short CHANGELOG; README updated with the new API.

## 7. Performance (after 0.1.0)
- [ ] Columnar C++ output as NumPy arrays (see `architecture.md`, "Target"), shipped in
      0.2 behind the same public API.

## 8. Hatanaka (compact RINEX) support (later)
- [ ] Read Hatanaka-compressed observations (`.crx`, RINEX 2 `.YYd`) directly, decompressing in
      C++ as part of parsing.
- [ ] Network tests on the real RBMC observation files (`rjni0681.21d`), checked against the
      decompressed `test_data/rjni0681.21o`.
- [ ] Then drop `test_data/rjni0681.21*`: the cached RBMC downloader supplies all of them.
