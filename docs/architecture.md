# Architecture

## Today

```
pdrinex.read_obs / read_nav / read_sp3      (src/pdrinex/__init__.py)
        │
        └── pdrinex._pure   pure-Python reader, returns DataFrames (slow, correct)

pdrinex._core.read_rinex                    (cpp/rinex_reader.cpp, experimental)
        └── returns nested Python dicts; not yet wired to the public API
```

The C++ core came from an older prototype and has known gaps (see "Known issues in `_core`"). The
public API switches to it only once its output matches `_pure` on the test fixtures.

## Target

- **C++ does all the text parsing.** No per-line or per-value Python objects. Read the whole file
  (or mmap it) and parse fixed-width columns by offset. Avoid `std::stringstream`, `std::regex`,
  `std::stod` on substrings, and per-value heap allocations; use `std::from_chars` or a
  hand-written fixed-format float parser.
- **Columnar output.** C++ fills contiguous typed buffers (`std::vector<double>`, `int64` epochs,
  small integer codes for satellite/observation type) and hands them to Python as NumPy arrays via
  pybind11 (zero-copy with capsule ownership where possible). Python builds the DataFrame from
  those arrays (`src/pdrinex/_frames.py`), using `pd.Categorical.from_codes` for satellite and
  observation-code columns.
- **Epochs** as `int64` nanoseconds → `datetime64[ns]`. Keep the file's time system (GPST etc.)
  and record it; never silently convert to UTC.
- **Missing values:** in long layout, blank fields produce no row (matches `_pure`); in a wide
  layout they are `NaN`.
- **Thin Python layer** for DataFrame assembly and header parsing, with `_pure` as fallback and
  correctness reference.
- Release the GIL while parsing (`py::gil_scoped_release`) so files can be parsed in threads.

## Known issues in `_core`

- RINEX 2 observation lines are never matched (the code expects a satellite ID at the start of
  each line, which RINEX 2 does not have).
- NAV field columns are off and `D` exponents are not converted, so most nav values are wrong.
- Every NAV record is read as 8 lines regardless of system (GLONASS/SBAS are shorter).
- Blank observation fields become `0.0` instead of being skipped / `NaN`.
- Header only exposes version and file type; observation types are not returned.
- Uses `std::regex` and per-value allocations: slow by design of the prototype.
