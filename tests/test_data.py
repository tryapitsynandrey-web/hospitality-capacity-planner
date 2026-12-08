"""Download, checksum and schema checks, with a fake opener instead of the network."""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

import pytest

from shiftwise.data import (
    DataIntegrityError,
    MissingDataError,
    RemoteFile,
    fetch,
    read_hotels,
    require,
)

PAYLOAD = b"hotel,is_canceled\nResort Hotel,0\n"
REMOTE = RemoteFile(
    url="https://example.invalid/hotels.csv",
    sha256=hashlib.sha256(PAYLOAD).hexdigest(),
    filename="hotels.csv",
)


def opener_for(body: bytes):  # noqa: ANN201 - test double
    calls: list[str] = []

    def opener(url: str) -> io.BytesIO:
        calls.append(url)
        return io.BytesIO(body)

    return opener, calls


def test_fetch_writes_the_file_when_checksum_matches(tmp_path: Path) -> None:
    opener, calls = opener_for(PAYLOAD)
    path = fetch(tmp_path, REMOTE, opener)
    assert path.read_bytes() == PAYLOAD
    assert calls == [REMOTE.url]
    # a second fetch trusts the cached file and does not download again
    fetch(tmp_path, REMOTE, opener)
    assert len(calls) == 1


def test_fetch_rejects_a_bad_download_and_leaves_nothing(tmp_path: Path) -> None:
    opener, _ = opener_for(b"tampered")
    with pytest.raises(DataIntegrityError, match="checksum mismatch"):
        fetch(tmp_path, REMOTE, opener)
    assert list(tmp_path.iterdir()) == []


def test_require_reports_missing_and_corrupt_cache(tmp_path: Path) -> None:
    with pytest.raises(MissingDataError):
        require(tmp_path, REMOTE)
    (tmp_path / REMOTE.filename).write_bytes(b"corrupt")
    with pytest.raises(DataIntegrityError, match="shiftwise fetch"):
        require(tmp_path, REMOTE)


def test_read_hotels_rejects_a_file_with_the_wrong_columns(tmp_path: Path) -> None:
    path = tmp_path / "hotels.csv"
    path.write_bytes(PAYLOAD)
    with pytest.raises(DataIntegrityError, match="does not match"):
        read_hotels(path)
