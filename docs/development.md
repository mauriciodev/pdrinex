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
- Small fixtures live in `tests/data/` (header + first few epochs/records of the files in
  `test_data/`). Keep them small; large sample files stay in `test_data/`, which is not shipped.
- `tests/test_api.py` covers the public API; `tests/test_core.py` covers the C++ extension and
  imports it unconditionally, so a broken build fails the tests instead of skipping them.
- When the C++ path replaces `_pure`, compare the two on every fixture (same rows, values equal
  within float tolerance, same epochs).

## Performance

Report wall time and peak RSS for `test_data/RJNI00BRA_R_20210680000_01D_15S_MO.rnx` before and
after any change to the hot path, on Release builds.

Baseline (pure-Python `read_obs`, Dec 2026): ~1.0 s.

```bash
uv run python -m pdrinex._pure    # times the pure-Python readers on test_data/
```
