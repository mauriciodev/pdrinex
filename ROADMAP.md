# Roadmap: ship pdrinex as a Python package

Defaults unless decided otherwise: package name `pdrinex`, bindings with pybind11.

## 1. Package layout
- [ ] Move to a `src/` layout:
  ```
  src/pdrinex/__init__.py      # public API: read_obs(), read_nav(), read_sp3() -> DataFrames
  src/pdrinex/_pure.py         # current pdrinex.py: fallback + correctness reference
  src/pdrinex/_frames.py       # C++ output -> DataFrames
  cpp/rinex_reader.cpp         # compiled as pdrinex._core
  tests/
  ```
- [ ] Ship the compiled module inside the package (`pdrinex._core`), not as a top-level module.
- [ ] Keep `from pdrinex import pdrinex` working (re-export the class) for existing users.

## 2. Offline, working build
- [ ] Drop the static library target in `CMakeLists.txt` (it breaks the build).
- [ ] Replace `FetchContent` with `find_package(pybind11 CONFIG)`; pybind11 comes from
      `build-system.requires`, so sdist builds need no network.
- [ ] `install(TARGETS _core DESTINATION pdrinex)`.

## 3. `pyproject.toml`
- [ ] `name = "pdrinex"` (check availability on PyPI).
- [ ] `requires-python = ">=3.11"`.
- [ ] Dependencies `numpy`, `pandas`; dev group with `pytest`.
- [ ] `license = "MIT"`, classifiers, version from git tags (setuptools-scm via scikit-build-core).
- [ ] `[tool.scikit-build]`: `wheel.packages = ["src/pdrinex"]`; `sdist.exclude` for large
      `test_data/` files and `opencode.json`.

## 4. Environment and tests
- [ ] `uv sync` → `.venv` + `uv.lock` (commit the lock file).
- [ ] Small RINEX extracts in `tests/data/`.
- [ ] C++ path checked against `_pure.py`; smoke test for import + read.

## 5. Wheels (CI)
- [ ] cibuildwheel on GitHub Actions: manylinux x86_64/aarch64, macOS arm64/x86_64, Windows;
      Python 3.11–3.14; plus an sdist.
- [ ] `test-command = "pytest {project}/tests"` so every wheel is tested.
- [ ] Decide pybind11 vs nanobind (nanobind: stable ABI on 3.12+ → one wheel per platform,
      slightly faster). Decide before the bindings grow.

## 6. Publish
- [ ] TestPyPI dry run, then PyPI via trusted publishing (GitHub OIDC, no tokens).
- [ ] Release on version tags (`v0.1.0`) that trigger the build/publish workflow.
- [ ] Short CHANGELOG; README updated with the new API.

## 7. Performance (after 0.1.0)
- [ ] Columnar C++ output as NumPy arrays (see `AGENTS.md`, "Target architecture"), shipped in
      0.2 behind the same public API.
