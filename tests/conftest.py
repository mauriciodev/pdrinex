from datetime import date

import pytest

from rbmc import fetch_rbmc, fetch_rbmc_rinex3


@pytest.fixture(scope="session")
def rjni_2021_068():
    """Extracted RBMC archive for station RJNI, 2021-03-09 (downloaded once, then cached)."""
    return fetch_rbmc("rjni", date(2021, 3, 9))


@pytest.fixture(scope="session")
def rjni_2021_068_crx_gz():
    """RBMC RINEX 3 compact file for RJNI, 2021-03-09 (gzip'ed .crx, cached)."""
    return fetch_rbmc_rinex3("RJNI00BRA_R_20210680000_01D_15S_MO.crx.gz", date(2021, 3, 9))
