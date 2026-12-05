"""Offline tests for the RBMC download cache (tests/rbmc.py), using a local file:// server."""

import hashlib
import zipfile
from datetime import date

import pytest

from rbmc import ChecksumError, archive_name, archive_url, fetch_rbmc

DAY = date(2021, 3, 9)  # day of year 068


@pytest.fixture
def server(tmp_path):
    """A fake RBMC tree on disk, served through file:// URLs."""
    root = tmp_path / "server"
    day_dir = root / "2021" / "068"
    day_dir.mkdir(parents=True)
    zip_path = day_dir / "abcd0681.zip"
    with zipfile.ZipFile(zip_path, "w") as z:
        z.writestr("abcd0681.21n", "nav contents\n")
    sha = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    return root.as_uri(), zip_path, sha


def test_archive_url_follows_ibge_layout():
    assert archive_name("RJNI", DAY) == "rjni0681.zip"
    assert archive_url("rjni", DAY, "https://x") == "https://x/2021/068/rjni0681.zip"


def test_downloads_and_extracts(server, tmp_path):
    base_url, _, sha = server
    out = fetch_rbmc("abcd", DAY, sha256=sha, base_url=base_url, cache_dir=tmp_path / "cache")
    assert (out / "abcd0681.21n").read_text() == "nav contents\n"


def test_second_call_uses_cache_without_network(server, tmp_path):
    base_url, zip_path, sha = server
    cache = tmp_path / "cache"
    first = fetch_rbmc("abcd", DAY, sha256=sha, base_url=base_url, cache_dir=cache)
    zip_path.unlink()  # source gone: any download attempt would now fail
    second = fetch_rbmc("abcd", DAY, sha256=sha, base_url=base_url, cache_dir=cache)
    assert second == first
    assert (second / "abcd0681.21n").exists()


def test_checksum_mismatch_raises_and_caches_nothing(server, tmp_path):
    base_url, _, _ = server
    cache = tmp_path / "cache"
    with pytest.raises(ChecksumError):
        fetch_rbmc("abcd", DAY, sha256="0" * 64, base_url=base_url, cache_dir=cache)
    assert not any(p.is_file() for p in cache.rglob("*"))


def test_corrupted_cache_is_redownloaded(server, tmp_path):
    base_url, _, sha = server
    cache = tmp_path / "cache"
    out = fetch_rbmc("abcd", DAY, sha256=sha, base_url=base_url, cache_dir=cache)
    cached_zip = cache / "2021" / "abcd0681.zip"
    cached_zip.write_bytes(b"garbage")
    (out / "abcd0681.21n").write_text("stale\n")
    out = fetch_rbmc("abcd", DAY, sha256=sha, base_url=base_url, cache_dir=cache)
    assert hashlib.sha256(cached_zip.read_bytes()).hexdigest() == sha
    assert (out / "abcd0681.21n").read_text() == "nav contents\n"


def test_unknown_archive_needs_checksum(tmp_path):
    with pytest.raises(KeyError, match="pass sha256"):
        fetch_rbmc("zzzz", DAY, cache_dir=tmp_path)


def test_cache_dir_from_environment(server, tmp_path, monkeypatch):
    base_url, _, sha = server
    monkeypatch.setenv("PDRINEX_TEST_CACHE", str(tmp_path / "envcache"))
    out = fetch_rbmc("abcd", DAY, sha256=sha, base_url=base_url)
    assert out.parent.parent == tmp_path / "envcache"
