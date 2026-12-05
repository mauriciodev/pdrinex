# AGENTS.md

Guidance for AI coding agents (Claude Code, opencode, etc.) and humans working in this repo.

## Project goal

Build a **very fast RINEX parser** with a **C++ core** and a **Python API that returns pandas
DataFrames**, shipped as the `pdrinex` package on PyPI. Speed is the main feature: judge design
choices by parse time and peak memory on real daily files (24h, 15s/30s, multi-GNSS, 50–200 MB).

## Docs

| File | Read it when |
|------|--------------|
| [`docs/roadmap.md`](docs/roadmap.md) | Choosing what to work on next; tick items off as they land. |
| [`docs/architecture.md`](docs/architecture.md) | Touching the C++ core or the Python/C++ boundary. Has the C++ memory-safety rules and `_core` limitations. |
| [`docs/rinex-format.md`](docs/rinex-format.md) | Writing or fixing any parser code. |
| [`docs/development.md`](docs/development.md) | Building, testing, benchmarking, packaging. |

## Repository layout

| Path | What it is |
|------|------------|
| `src/pdrinex/__init__.py` | Public API: `read_obs`, `read_nav`, `read_sp3` → DataFrames (header in `df.attrs`). Re-exports the legacy `pdrinex` class. |
| `src/pdrinex/_pure.py` | Pure-Python reader (RINEX 2/3 OBS and NAV, RINEX 4 NAV, SP3), built from pieces shared across versions. **Correctness reference** and fallback (`engine="python"`). |
| `src/pdrinex/_frames.py` | Builds the public DataFrames from `_core` output. |
| `src/pdrinex/hatanaka.py` | Hatanaka (CRINEX 1.0/3.0) API and CLI; pure-Python + NumPy decoder (reference), C++ one used when installed. |
| `compiled/cpp/rinex_reader.cpp` | C++20 + pybind11 core, built as `pdrinex_compiled._core` (seen as `pdrinex._core`). Reads RINEX 2/3 OBS and NAV; backs `read_obs` / `read_nav` when installed. Python bindings, `API_VERSION`. |
| `compiled/cpp/crinex.cpp`, `common.hpp` | C++ CRINEX decoder (`_core.crinex_decode`); text helpers and `ParseError` shared with the reader. |
| `tools/sanitize_check.py` | Runs a sanitizer-built `_core` over fixtures and truncated inputs. |
| `tests/`, `tests/data/` | pytest suite and small fixtures. |
| `benchmarks/bench.py` | Times the readers and reports peak RSS on full-size files. |
| `benchmarks/compare_georinex.py` | Times georinex vs pdrinex (one reader per process) with a values checksum. |
| `examples/` | Jupyter notebooks on real RBMC data (`uv run --group examples jupyter lab examples/`). Edit `.ipynb` with Python scripts, not the Edit tool; `examples/data/` is gitignored. |
| `test_data/` | Full-size RINEX 2 sample files for station RJNI (not shipped in the sdist). |
| `bench_data/` | Gitignored; full-size files restored from history for benchmarks (`docs/development.md`). |
| `pyproject.toml` | `pdrinex`: pure Python (hatchling); extra `compiled` adds `pdrinex-compiled`; uv workspace. |
| `compiled/` | `pdrinex-compiled` distribution: `CMakeLists.txt`, `cpp/`, `src/pdrinex_compiled/` (scikit-build-core). |
| `bnc_analyzer/` | Standalone BNC `.ppp` → xlsx script. Unrelated; leave alone unless asked. |
## Quick commands

```bash
uv sync                                        # install into .venv, building the C++ core
uv sync --reinstall-package pdrinex-compiled   # after C++ changes
uv run pytest                                  # tests (offline)
uv run --exact --no-group core pytest          # tests as a pure-Python install (then uv sync)
uv run pytest -m network                       # tests on real RBMC data (downloaded once, cached)
uv build && uv build --package pdrinex-compiled  # sdists + wheels of both distributions
```

## Rules

- Every change ships with at least one **new unit test** covering it (a new behavior, a bug fix,
  or a smoke test proving a moved/refactored component still builds, imports and runs).
- Tests use pytest. Default runs never touch the network; fixtures in `tests/data/` stay small.
  Tests needing real data are marked `network`, opt-in (`-m network`), and download through the
  cached helper `tests/rbmc.py` (standard library only; no pooch). Test-only, not shipped.
- Don't claim a speedup without before/after numbers (see `docs/development.md`).
- Ask before large refactors of `_pure.py`: it is the correctness reference.
- Keep the public Python API stable; if it changes, update `README.md` and these docs.
- C++20; follow the memory-safety rules in `docs/architecture.md`. No dependencies beyond
  pybind11/NumPy. Keep the build warning-free and run the sanitizer check after parser changes.
- pdrinex must work without the compiled core (pure-Python install): everything in `_core` has a
  pure-Python equivalent that gives the same results, and tests needing the core are marked
  `core`. Changing what pdrinex calls in `_core` means bumping `API_VERSION` on both sides.
- Python ≥ 3.11, type hints and docstrings on the public API.
- Small, focused commits. Never commit build artifacts (`build/`, `*.so`, wheels, `_version.py`).

## Agent workflow

- Edit files with the agent's file-editing tool (e.g. Claude Code's Edit/Write), not with Python,
  sed or other scripts run through the shell. Use the shell to build, run, test and inspect.
