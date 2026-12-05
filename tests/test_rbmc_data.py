"""Tests on real RBMC data downloaded from IBGE. Opt-in: uv run pytest -m network"""

import pytest

from pdrinex import _core

pytestmark = pytest.mark.network


def test_archive_contents(rjni_2021_068):
    names = sorted(p.name for p in rjni_2021_068.iterdir())
    # Observations come Hatanaka-compressed (.21d); nav for GPS (n), GLONASS (g), Galileo (l).
    assert names == ["rjni0681.21d", "rjni0681.21g", "rjni0681.21l", "rjni0681.21n"]


def test_core_reads_rinex2_gps_nav(rjni_2021_068):
    d = _core.read_rinex(str(rjni_2021_068 / "rjni0681.21n"))
    assert d["type"] == "nav"
    assert d["header"]["version"].strip() == "2.11"
    assert len(d["records"]) == 387
