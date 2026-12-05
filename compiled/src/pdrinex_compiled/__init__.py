"""C++ core of pdrinex (RINEX reader and Hatanaka decoder). Used through pdrinex.

Install with ``pip install "pdrinex[compiled]"``; pdrinex picks it up automatically.
``API_VERSION`` is the interface level pdrinex checks before using the core.
"""

from . import _core
from ._core import API_VERSION

__all__ = ["API_VERSION", "_core"]
