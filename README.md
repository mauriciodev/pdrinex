# pdrinex
GNSS files reader that builds pandas dataframes.

# Example usage:
```python
from pdrinex import pdrinex
reader=pdrinex()

obsRinex="test_data/RJNI00BRA_R_20210680000_01D_15S_MO.rnx"
obs,header=reader.readRinexObs(obsRinex) 
 
navRinex="test_data/BRDC00WRD_S_20210680000_01D_MN.rnx"
nav,header=reader.readRinexNav(navRinex) 
```

# C++ extension (work in progress)
A fast RINEX 2.x / 3.x reader written in C++17 with Python bindings via pybind11 (`src/`, `python/`).
It currently returns Python dictionaries; the goal is to return pandas DataFrames.

```bash
uv pip install -e .
# or plain CMake:
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j
```

# BNC Analyzer
Inside the bnc_analyzer folder there is a python script to convert .ppp files created with [BNC](https://igs.bkg.bund.de/ntrip/bnc) to xlsx files. 
