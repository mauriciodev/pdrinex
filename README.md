# pdrinex
GNSS file readers (RINEX, SP3) that build pandas DataFrames, with a C++ core in progress.

## Install
```bash
pip install pdrinex        # once published; for now, from a clone: uv sync
```

## Example usage
```python
import pdrinex

obs = pdrinex.read_obs("test_data/RJNI00BRA_R_20210680000_01D_15S_MO.rnx")
obs.attrs["approx_position"]   # receiver ECEF XYZ (m) from the header
obs.attrs["header"]            # header lines

nav = pdrinex.read_nav("test_data/BRDC00WRD_S_20210680000_01D_MN.rnx")
sp3 = pdrinex.read_sp3("test_data/COD0MGXFIN_20210680000_01D_05M_ORB.SP3")
```

The original class API still works:
```python
from pdrinex import pdrinex
obs, header, pos = pdrinex().readRinexObs("test_data/RJNI00BRA_R_20210680000_01D_15S_MO.rnx")
```

## Status
The readers currently run in pure Python. A C++17/pybind11 core (`pdrinex._core`) is built and
shipped but still experimental; see [docs/roadmap.md](docs/roadmap.md) and
[docs/architecture.md](docs/architecture.md). Development setup: [docs/development.md](docs/development.md).

## BNC Analyzer
Inside the bnc_analyzer folder there is a python script to convert .ppp files created with [BNC](https://igs.bkg.bund.de/ntrip/bnc) to xlsx files.
