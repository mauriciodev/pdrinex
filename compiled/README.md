# pdrinex-compiled

The C++ core of [pdrinex](https://github.com/mauriciodev/pdrinex): a fast RINEX 2/3 reader
and Hatanaka (compact RINEX) decoder. It has no API of its own; install it through pdrinex:

```bash
pip install "pdrinex[compiled]"
```

pdrinex then uses it automatically (`engine="auto"`), about 6x faster for reading RINEX and
13x faster for Hatanaka decoding than the pure-Python engine. Building from source needs a
C++20 compiler; CMake and pybind11 are fetched by pip.
