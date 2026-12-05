# pdrinex
GNSS file readers (RINEX, SP3) that build pandas DataFrames, with a C++ core in progress.

## Install
```bash
pip install pdrinex        # once published; for now, from a clone: uv sync
```

## Example usage
```python
import pdrinex

obs = pdrinex.read_obs("tests/data/obs_rnx3.rnx")
obs.attrs["approx_position"]   # receiver ECEF XYZ (m) from the header
obs.attrs["header"]            # header lines

nav = pdrinex.read_nav("tests/data/nav_rnx3.rnx")
sp3 = pdrinex.read_sp3("tests/data/orbits.sp3")
```

The original class API still works:
```python
from pdrinex import pdrinex
obs, header, pos = pdrinex().readRinexObs("tests/data/obs_rnx3.rnx")
```

## Status
The readers currently run in pure Python. A C++20/pybind11 core (`pdrinex._core`, RINEX 2/3 OBS
and NAV) is built and shipped but not yet behind the public API; see [docs/roadmap.md](docs/roadmap.md) and
[docs/architecture.md](docs/architecture.md). Development setup: [docs/development.md](docs/development.md).

## BNC Analyzer
Inside the bnc_analyzer folder there is a python script to convert .ppp files created with [BNC](https://igs.bkg.bund.de/ntrip/bnc) to xlsx files.
