# Architecture

## Today

```
pdrinex.read_obs(path, engine="auto")        (src/pdrinex/__init__.py)
   ├── engine "auto"/"cpp" ── _core.read_obs_columns ──▶ NumPy columns ──▶ _frames.obs_frame
   └── engine "python" (or no extension) ── _pure.read_obs

pdrinex.read_nav(path, engine="auto")
   ├── "auto"/"cpp" ── _core.read_rinex ──▶ dict records ──▶ _frames.nav_frame
   └── "python" ── _pure.read_nav

pdrinex.read_sp3(path) ── _pure.read_sp3     (no C++ SP3 reader yet)

pdrinex._core = pdrinex_compiled._core  (pdrinex-compiled, from pdrinex[compiled]; else None)
```

- `engine="auto"` uses the C++ core and falls back to `_pure` only when the core is not
  installed (or its `API_VERSION` differs: warning); `engine="cpp"` raises instead of falling
  back. The core is a separate distribution (`compiled/`), so `pip install pdrinex` is pure
  Python and never needs a compiler.
- Both engines read RINEX 2 and 3 OBS and NAV and give identical OBS DataFrames and `attrs`
  (fixtures and the full RJNI days, RINEX 2: 1,309,997 rows, RINEX 3: 1,788,002 rows),
  epochs included: both give `datetime64[ns]` computed the same way (whole minutes plus the
  seconds rounded to the nanosecond, years 1980-2200). Tested in `tests/test_api.py` and
  `tests/test_pure.py`. SP3 (Python only) epochs are `datetime64[ns]` too.
- NAV: C++ gives floats (NaN for blank fields); `_pure` keeps strings ('' for blank fields).
- Python only: RINEX 4 NAV record headers (`> EPH` records read, `> STO/EOP/ION` skipped).

### `_pure` layout (shared pieces)

`_pure.py` is the correctness reference, so it is written for clarity, cutting every value by
fixed column. Pieces are shared across versions, so a new version only adds what differs:

| Piece | Used by |
|-------|---------|
| `read_header` (same dict as the C++ header) | all versions, OBS and NAV |
| `_make_time`, `_full_year`, `_normalize_sat`, `_int`/`_float` (errors with line numbers) | all |
| `_ObsColumns` (queues records; `frame` cuts all 16-col fields at once with NumPy, blanks skipped; per-field `float()` fallback gives the erroring line) | OBS 2 and 3/4 |
| `_obs_rnx3` | OBS 3 and 4 (same record layout) |
| `_obs_rnx2` (sat list on epoch lines, 5 values per 80-col line) | OBS 2 |
| `_nav_fields` (19-col fields) | NAV 2 and 3/4 |
| `_nav_rnx3` (+ RINEX 4 `>` record headers), `_nav_rnx2` | NAV |

Errors are `RinexError(ValueError)` with the line number. The legacy `pdrinex` class wraps
these functions.

### `_core.read_obs_columns` (used by `read_obs`)

Long-format NumPy columns, one entry per non-blank value in file order (epoch, satellite as
listed, observation type as in the header). The arrays take ownership of the C++ buffers (no copy).

```python
{"header": {...},                      # as below
 "epoch_ns": int64[n],                 # ns since 1970-01-01, file time system
 "sat": int32[n], "sats": [str],       # codes into the satellite table
 "type": int32[n], "types": [str],     # codes into the observation-type table
 "value": float64[n]}
```

### `_core.read_rinex` (nav records; inspection and tests)

```python
{"type": "obs" | "nav",
 "header": {"version": "3.04", "type": "O", "system": "M",
            "obs_types": {"G": ["C1C", ...], ...},   # RINEX 2: one list under "*"
            "lines": [...], "approx_position": [x, y, z] | None},
 "epochs": [{"time": "2021-03-09 00:00:00.0000000", "epoch_ns": ..., "flag": 0, "num_sats": 26,
             "observations": [{"sat": "C19", "values": [...]}]}],   # one value per type, NaN if blank
 "records": [{"sat": "E19", "time": "...", "epoch_ns": ..., "values": [...]}]}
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

- OBS columns are built from intermediate per-epoch structs, then flattened; a fused parser
  writing straight into the columns would save memory and time (roadmap step 7).
- NAV still goes through per-record dicts; fine for nav file sizes.
- RINEX 4 is not supported beyond skipping NAV `>` record headers (see `roadmap.md`).
- LLI/SSI flags and receiver clock offsets are read past, not returned.
- Hatanaka (CRINEX) input is detected and rejected with a clear error. Decode it first with
  `pdrinex.hatanaka` (below).

## Hatanaka decoders

`hatanaka.decompress(..., engine="auto")` uses the C++ decoder when `_core` is installed, else
the NumPy one; both give byte-identical output (tested on fixtures, every truncation of them,
random arcs, and full days).

### C++ (`compiled/cpp/crinex.cpp`, `_core.crinex_decode(bytes) -> bytes`)

One sequential pass, with state per (satellite, observation type): the arc (order, current
difference order, last epoch, up to 10 differences) and the satellite's flags of its last
epoch. Differences use `uint64_t`, so wraparound is defined and exact. Errors are
`_core.CrinexError` (a `ValueError`), turned into `hatanaka.CrinexError` with the line number.
The GIL is released while decoding. Helpers shared with the RINEX reader are in
`compiled/cpp/common.hpp`.

### Python (`src/pdrinex/hatanaka.py`)

Pure Python + NumPy, independent of `_core`; CRINEX 1.0 and 3.0 to RINEX text.

- Pass 1, a per-line loop kept small: repairs epoch lines (text differences), echoes event
  records, decodes the clock, and splits each satellite line into tokens and a flag diff.
- Pass 2, vectorized over the whole file:
  - Tokens become int64 values; `n&value` starts an arc of order n.
  - `_rebuild_arcs` sorts by (series, epoch) and undoes the differences with segmented
    suffix cumsums. int64 wraparound is exact, so no overflow handling is needed.
  - `_value_text` writes F14.3 text from integers through a 3-digit lookup table (no floats).
  - Flags are a byte matrix filled forward along each satellite's epoch chain. In CRINEX 1.0,
    a blank observation blanks its flags, and that blank is the base for the next epoch.
- Errors are `CrinexError(ValueError)` and carry the input line number.
- Needs NumPy ≥ 2.3 (`numpy.strings.slice`).
