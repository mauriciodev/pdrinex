# pdrinex
Fast GNSS file readers (RINEX 2/3, SP3, Hatanaka) that return pandas DataFrames, with an
optional C++20 core.

## Install
```bash
pip install pdrinex              # pure Python (NumPy + pandas): installs anywhere
pip install "pdrinex[compiled]"  # + the C++ core: ~6x faster reading, ~13x faster Hatanaka
```
Both work once published. The `compiled` extra adds the `pdrinex-compiled` package; pdrinex uses
it automatically when it is installed (`engine="auto"`), and the results are the same.
Until the first release, install from GitHub (the core builds from source: needs a C++20
compiler; pip fetches CMake):
```bash
pip install "pdrinex @ git+https://github.com/mauriciodev/pdrinex" \
            "pdrinex-compiled @ git+https://github.com/mauriciodev/pdrinex#subdirectory=compiled"
```
From a clone: `uv sync` (builds the core too).

## Example usage
```python
import pdrinex

obs = pdrinex.read_obs("tests/data/obs_rnx3.rnx")   # RINEX 2 or 3 observations
obs.attrs["approx_position"]   # receiver ECEF XYZ (m) from the header
obs.attrs["header"]            # header lines
obs.attrs["obs_types"]         # observation types per system

nav = pdrinex.read_nav("tests/data/nav_rnx3.rnx")   # RINEX 2 or 3 navigation
sp3 = pdrinex.read_sp3("tests/data/orbits.sp3")
```

`read_obs` returns one row per observation: `observable`, `observableid`, `satellite`, `epoch`.
`read_nav` returns one row per broadcast record: `ephemeris` (the record's values as floats),
`satellite`, `epoch`. Epochs are `datetime64[ns]` in the file's time system (usually GPS time),
the same with either engine.

RINEX files are read by the C++ core; on a 24 h, 15 s, multi-GNSS RINEX 3 file (33 MB) it takes
0.13 s versus 0.46 s for the pure-Python reader. Use `engine="python"` to force the pure-Python
reader (RINEX 2 and 3; nav values as strings).

The original class API still works:
```python
from pdrinex import pdrinex
obs, header, pos = pdrinex().readRinexObs("tests/data/obs_rnx3.rnx")
```

### Hatanaka (compact RINEX) files
`pdrinex.hatanaka` decodes CRINEX 1.0 (RINEX 2, `.YYd`) and 3.0 (`.crx`) in pure Python with
NumPy, or with the C++ core when it is installed; no RNXCMP binaries are needed. A full 24 h,
15 s file decodes in about 0.1 s with the C++ core, about 1 s in pure Python.
```python
from pdrinex import hatanaka, read_obs
rnx = hatanaka.decompress_file("RJNI00BRA_R_20210680000_01D_15S_MO.crx")  # -> .rnx next to it
df = read_obs(rnx)
text = hatanaka.decompress(crx_bytes)  # bytes or path in, RINEX text out
```
Command line, like `CRX2RNX` (gzip'ed input accepted): `python -m pdrinex.hatanaka FILE.crx.gz`.

### Example notebook
[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/mauriciodev/pdrinex/blob/main/examples/rbmc_hatanaka.ipynb)
[examples/rbmc_hatanaka.ipynb](examples/rbmc_hatanaka.ipynb) downloads one RBMC day in RINEX 2
and RINEX 3, decodes and reads it with timings, and plots one satellite's pseudorange, carrier
phase and C/N0 along the day.

## Status
Not yet released. `read_obs` does not open Hatanaka files directly yet (decode them first, as
above), and RINEX 4 files are not supported yet; see
[docs/roadmap.md](docs/roadmap.md) and [docs/architecture.md](docs/architecture.md).
Development setup: [docs/development.md](docs/development.md).

## BNC Analyzer
Inside the bnc_analyzer folder there is a python script to convert .ppp files created with [BNC](https://igs.bkg.bund.de/ntrip/bnc) to xlsx files.
