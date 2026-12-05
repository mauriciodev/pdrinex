"""Download and cache RBMC (IBGE) daily RINEX archives for tests. Standard library only.

Archives are fetched once, checked against a known SHA-256, and kept in a cache directory:
``$PDRINEX_TEST_CACHE`` if set, otherwise ``~/.cache/pdrinex-tests``. Later calls reuse the
cached, verified archive and its extracted files without touching the network.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

BASE_URL = "https://geoftp.ibge.gov.br/informacoes_sobre_posicionamento_geodesico/rbmc/dados"

# Known archives: (station, date) -> SHA-256 of the zip. Fixed days keep tests deterministic.
KNOWN_ARCHIVES: dict[tuple[str, date], str] = {
    ("rjni", date(2021, 3, 9)): "4e04732de9e5e38ce4f0f47d05284c8b8278f3de431bae1875c5599a23bc20c0",
}

# RINEX 3 folder (dados_RINEX3): one gzip'ed compact RINEX file per station and day.
BASE_URL_RINEX3 = BASE_URL.rsplit("/", 1)[0] + "/dados_RINEX3"
KNOWN_RINEX3_FILES: dict[tuple[str, date], str] = {
    ("RJNI00BRA_R_20210680000_01D_15S_MO.crx.gz", date(2021, 3, 9)):
        "bebdf4d75c5a80b32289a88ccb32efacdda1847ed3ef3679ab6d8106cffc766b",
}


class ChecksumError(RuntimeError):
    """A downloaded archive does not match its expected SHA-256."""


def default_cache_dir() -> Path:
    env = os.environ.get("PDRINEX_TEST_CACHE")
    return Path(env) if env else Path.home() / ".cache" / "pdrinex-tests"


def archive_name(station: str, day: date) -> str:
    doy = day.timetuple().tm_yday
    return f"{station.lower()}{doy:03d}1.zip"


def archive_url(station: str, day: date, base_url: str = BASE_URL) -> str:
    doy = day.timetuple().tm_yday
    return f"{base_url}/{day.year}/{doy:03d}/{archive_name(station, day)}"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _download_verified(url: str, path: Path, sha256: str) -> bool:
    """Make ``path`` a verified copy of ``url``. Returns True if it had to download.

    A cached file is reused when its checksum matches. Downloads go to a temp file in the
    same directory and are renamed only after the checksum matches: no half-written cache.
    """
    if path.exists() and _sha256(path) == sha256:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".part")
    try:
        with os.fdopen(fd, "wb") as f, urllib.request.urlopen(url, timeout=120) as resp:
            shutil.copyfileobj(resp, f)
        actual = _sha256(Path(tmp))
        if actual != sha256:
            raise ChecksumError(f"{path.name}: expected {sha256}, got {actual}")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return True


def rinex3_url(name: str, day: date, base_url: str = BASE_URL_RINEX3) -> str:
    doy = day.timetuple().tm_yday
    return f"{base_url}/{day.year}/{doy:03d}/{name}"


def fetch_rbmc_rinex3(
    name: str,
    day: date,
    *,
    sha256: str | None = None,
    base_url: str = BASE_URL_RINEX3,
    cache_dir: Path | None = None,
) -> Path:
    """Return the cached path of one file from RBMC's RINEX 3 folder (e.g. ``*.crx.gz``).

    Same caching and checksum rules as ``fetch_rbmc``; ``sha256`` defaults to
    ``KNOWN_RINEX3_FILES``.
    """
    if sha256 is None:
        try:
            sha256 = KNOWN_RINEX3_FILES[(name, day)]
        except KeyError:
            raise KeyError(f"no known checksum for {name} {day}; pass sha256=") from None
    cache = Path(cache_dir) if cache_dir is not None else default_cache_dir()
    path = cache / "rinex3" / f"{day.year}" / name
    _download_verified(rinex3_url(name, day, base_url), path, sha256)
    return path


def fetch_rbmc(
    station: str,
    day: date,
    *,
    sha256: str | None = None,
    base_url: str = BASE_URL,
    cache_dir: Path | None = None,
) -> Path:
    """Return a directory holding the extracted files of one RBMC daily archive.

    Downloads only if the archive is not cached or the cached copy fails its checksum.
    ``sha256`` defaults to the entry in ``KNOWN_ARCHIVES``; unknown archives must pass one.
    """
    station = station.lower()
    if sha256 is None:
        try:
            sha256 = KNOWN_ARCHIVES[(station, day)]
        except KeyError:
            raise KeyError(f"no known checksum for {station} {day}; pass sha256=") from None

    cache = Path(cache_dir) if cache_dir is not None else default_cache_dir()
    zip_path = cache / f"{day.year}" / archive_name(station, day)
    out_dir = zip_path.with_suffix("")

    if _download_verified(archive_url(station, day, base_url), zip_path, sha256):
        shutil.rmtree(out_dir, ignore_errors=True)  # stale extraction from an old archive

    if not out_dir.is_dir():
        tmp_dir = Path(tempfile.mkdtemp(dir=zip_path.parent))
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(tmp_dir)
        os.replace(tmp_dir, out_dir)
    return out_dir
