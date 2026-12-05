"""Tests for pdrinex._frames (C++ output -> DataFrames), on any pandas version."""

import numpy as np
import pandas as pd
import pytest

from pdrinex import _frames

CODES = np.array([1, 0, 1, 2], dtype=np.int32)
TABLE = ["G01", "R02", "E03"]


def test_strings_get_the_dtype_pandas_gives_python_strings():
    out = pd.Series(_frames._codes_to_strings(CODES, TABLE))
    assert out.dtype == pd.Series(["G01"]).dtype
    assert out.tolist() == ["R02", "G01", "R02", "E03"]


@pytest.mark.parametrize("object_strings", [True, False])
def test_both_string_paths(monkeypatch, object_strings):
    # pandas 2: plain object array (pd.array(dtype="str") re-checks every element, 8x slower);
    # pandas 3 / future.infer_string: pandas' "str" dtype.
    monkeypatch.setattr(_frames, "_strings_are_object", lambda: object_strings)
    out = _frames._codes_to_strings(CODES, TABLE)
    if object_strings:
        assert isinstance(out, np.ndarray) and out.dtype == object
    else:
        assert pd.api.types.is_string_dtype(out) and not isinstance(out, np.ndarray)
    assert list(out) == ["R02", "G01", "R02", "E03"]
