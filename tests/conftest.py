from datetime import date

import pytest

from rbmc import fetch_rbmc


@pytest.fixture(scope="session")
def rjni_2021_068():
    """Extracted RBMC archive for station RJNI, 2021-03-09 (downloaded once, then cached)."""
    return fetch_rbmc("rjni", date(2021, 3, 9))
