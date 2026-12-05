# Architecture

## Today

```
pdrinex.read_obs / read_nav / read_sp3      (src/pdrinex/__init__.py)
        │
        └── pdrinex._pure   pure-Python reader, returns DataFrames (slow, correct)

pdrinex._core.read_rinex                    (cpp/rinex_reader.cpp, C++20)
        └── returns nested Python dicts; not yet wired to the public API
```

`_core` reads RINEX 2 and 3 OBS and NAV. On the RINEX 3 fixture its output matches `_pure`
exactly (tested), and on the full RJNI daily file it yields the same 1,788,002 values. The next
step is `_frames.py` and switching the public API to it (see `roadmap.md`).

### `_core` output (experimental)

```python
{"type": "obs" | "nav",
 "header": {"version": "3.04", "type": "O", "system": "M",
            "obs_types": {"G": ["C1C", ...], ...}},   # RINEX 2: one list under "*"
 "epochs": [{"time": "2021-03-09 00:00:00.0000000", "flag": 0, "num_sats": 26,
             "observations": [{"sat": "C19", "values": [...]}]}],   # obs: one value per type, NaN if blank
 "records": [{"sat": "E19", "time": "...", "values": [...]}]}       # nav: all values in record order
```

Epochs with event flags 2–6 are skipped along with their special records.

## Memory safety rules (C++)

- Every column access goes through `field()`, which clips to the line and never throws or reads
  past the end. Lines are `std::string_view` into one owned buffer.
- No raw `char` into `<cctype>`; use the ASCII helpers.
- Numbers come from bounded views (`std::from_chars`, or a bounded copy + `strtod` where the
  standard library lacks floating-point `from_chars`, e.g. Apple's libc++).
- Blank fields are `NaN`; malformed fields and truncated files throw with the line number.
- Warnings on (`-Wall -Wextra -Wpedantic -Wconversion -Wshadow`); keep the build warning-free.
- Check changes with the sanitizer build (`docs/development.md`, "Memory safety checks").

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

## Known limitations of `_core`

- Output is nested Python dicts (one dict per satellite per epoch): the columnar NumPy output
  above replaces it.
- RINEX 4 is not supported beyond skipping NAV `>` record headers (see `roadmap.md`).
- LLI/SSI flags and receiver clock offsets are read past, not returned.
- Hatanaka (CRINEX) input is detected and rejected with a clear error.
