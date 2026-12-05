import os
from datetime import date

import pytest

import pdrinex
from rbmc import fetch_rbmc, fetch_rbmc_rinex3


def pytest_collection_modifyitems(config, items):
    """Without the compiled core (pure-Python install), skip tests marked `core` and tests
    parametrized with the "cpp" engine. PDRINEX_REQUIRE_CORE=1 makes a missing core an error,
    so a CI job testing the compiled build cannot pass by skipping."""
    if pdrinex._core is not None:
        return
    if os.environ.get("PDRINEX_REQUIRE_CORE") == "1":
        raise pytest.UsageError("PDRINEX_REQUIRE_CORE=1 but the compiled core is not installed")
    skip = pytest.mark.skip(reason='compiled core not installed (pip install "pdrinex[compiled]")')
    for item in items:
        callspec = getattr(item, "callspec", None)
        if item.get_closest_marker("core") or (callspec and "cpp" in callspec.params.values()):
            item.add_marker(skip)


@pytest.fixture(scope="session")
def rjni_2021_068():
    """Extracted RBMC archive for station RJNI, 2021-03-09 (downloaded once, then cached)."""
    return fetch_rbmc("rjni", date(2021, 3, 9))


@pytest.fixture(scope="session")
def rjni_2021_068_crx_gz():
    """RBMC RINEX 3 compact file for RJNI, 2021-03-09 (gzip'ed .crx, cached)."""
    return fetch_rbmc_rinex3("RJNI00BRA_R_20210680000_01D_15S_MO.crx.gz", date(2021, 3, 9))
