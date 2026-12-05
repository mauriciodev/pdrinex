"""Hatanaka decoder on full real RBMC days. Opt-in: uv run pytest -m network

The decoded text is checked against the SHA-256 of the original RINEX file with trailing
blanks removed, so the full-day references don't have to be stored. The originals were
in this repo's history (test_data/, commit 34e0cef) and match RBMC's own files.
"""

import gzip
import hashlib

import pytest

import pdrinex
from pdrinex import hatanaka

pytestmark = pytest.mark.network


def norm_sha256(text: str) -> str:
    body = "\n".join(line.rstrip() for line in text.splitlines()) + "\n"
    return hashlib.sha256(body.encode()).hexdigest()


def test_rinex2_day_matches_original(rjni_2021_068):
    text = hatanaka.decompress(rjni_2021_068 / "rjni0681.21d")
    # sha256 of rjni0681.21o (RINEX 2.11, 591,070 lines), trailing blanks removed
    assert norm_sha256(text) == "4de13101bf7da7e007eb79a09a1a5dce7f2772a2f69b2b45786f43fc5d47be36"


def test_rinex3_day_matches_original(rjni_2021_068_crx_gz):
    text = hatanaka.decompress(gzip.decompress(rjni_2021_068_crx_gz.read_bytes()))
    # sha256 of RJNI00BRA_R_20210680000_01D_15S_MO.rnx (RINEX 3.04), trailing blanks removed
    assert norm_sha256(text) == "0ada3092c177dcca604157cfd1b22733fd9760cc1d78cd1d9979a9d995793fae"


def test_rinex3_day_reads_as_dataframe(rjni_2021_068_crx_gz, tmp_path):
    rnx = tmp_path / "day.rnx"
    rnx.write_text(hatanaka.decompress(gzip.decompress(rjni_2021_068_crx_gz.read_bytes())))
    df = pdrinex.read_obs(rnx)
    assert len(df) == 1_788_002
    assert df["epoch"].nunique() == 5760
