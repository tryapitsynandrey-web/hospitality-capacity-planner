"""Download, verify and load the pinned Hotel Booking Demand file."""

from __future__ import annotations

import hashlib
import os
import urllib.request
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import polars as pl


@dataclass(frozen=True)
class RemoteFile:
    url: str
    sha256: str
    filename: str


# Antonio, Almeida and Nunes (2019), Data in Brief 22: 41-49, as mirrored by TidyTuesday
# (CC0) at a fixed commit; the publisher's site blocks scripted downloads.
HOTELS = RemoteFile(
    url=(
        "https://raw.githubusercontent.com/rfordatascience/tidytuesday/"
        "d75aaa0d31596ad6487ae0db20138067d301e031/data/2020/2020-02-11/hotels.csv"
    ),
    sha256="7c2ae42a7353905ea136e5c2287f17c92c5435826598bfbb8491c6f0c7b1fc06",
    filename="hotels.csv",
)

SCHEMA: dict[str, type[pl.DataType] | pl.DataType] = {
    "hotel": pl.String,
    "is_canceled": pl.Int8,
    "lead_time": pl.Int32,
    "arrival_date_year": pl.Int32,
    "arrival_date_month": pl.String,
    "arrival_date_week_number": pl.Int32,
    "arrival_date_day_of_month": pl.Int32,
    "stays_in_weekend_nights": pl.Int32,
    "stays_in_week_nights": pl.Int32,
    "adults": pl.Int32,
    "children": pl.Int32,
    "babies": pl.Int32,
    "meal": pl.String,
    "country": pl.String,
    "market_segment": pl.String,
    "distribution_channel": pl.String,
    "is_repeated_guest": pl.Int8,
    "previous_cancellations": pl.Int32,
    "previous_bookings_not_canceled": pl.Int32,
    "reserved_room_type": pl.String,
    "assigned_room_type": pl.String,
    "booking_changes": pl.Int32,
    "deposit_type": pl.String,
    "agent": pl.String,
    "company": pl.String,
    "days_in_waiting_list": pl.Int32,
    "customer_type": pl.String,
    "adr": pl.Float64,
    "required_car_parking_spaces": pl.Int32,
    "total_of_special_requests": pl.Int32,
    "reservation_status": pl.String,
    "reservation_status_date": pl.Date,
}


class DataIntegrityError(RuntimeError):
    """A file did not match its pinned checksum or expected shape."""


class MissingDataError(FileNotFoundError):
    def __init__(self, path: Path) -> None:
        super().__init__(f"dataset is not cached at {path}; run `shiftwise fetch` first")


class Readable(Protocol):
    def read(self, size: int = -1) -> bytes: ...


type Opener = Callable[[str], AbstractContextManager[Readable]]

_CHUNK = 1024 * 1024


def cached_path(cache_dir: Path, remote: RemoteFile = HOTELS) -> Path:
    return cache_dir / remote.filename


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(
    cache_dir: Path,
    remote: RemoteFile = HOTELS,
    opener: Opener = urllib.request.urlopen,
) -> Path:
    path = cached_path(cache_dir, remote)
    if path.is_file() and sha256_of(path) == remote.sha256:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    try:
        digest = hashlib.sha256()
        with opener(remote.url) as source, part.open("wb") as target:
            while chunk := source.read(_CHUNK):
                target.write(chunk)
                digest.update(chunk)
        if (actual := digest.hexdigest()) != remote.sha256:
            raise DataIntegrityError(f"checksum mismatch: expected {remote.sha256}, got {actual}")
        os.replace(part, path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return path


def require(cache_dir: Path, remote: RemoteFile = HOTELS) -> Path:
    path = cached_path(cache_dir, remote)
    if not path.is_file():
        raise MissingDataError(path)
    if (actual := sha256_of(path)) != remote.sha256:
        raise DataIntegrityError(
            f"cached file checksum mismatch: expected {remote.sha256}, got {actual}; "
            "delete it and run `shiftwise fetch`"
        )
    return path


def read_hotels(path: Path) -> pl.DataFrame:
    """The raw bookings with an explicit schema; "NULL" and "NA" are missing values."""
    try:
        return pl.read_csv(path, schema=SCHEMA, null_values=["NULL", "NA"])
    except (pl.exceptions.ComputeError, pl.exceptions.SchemaError) as exc:
        raise DataIntegrityError(f"{path} does not match the expected schema: {exc}") from exc


def load_hotels(cache_dir: Path) -> pl.DataFrame:
    return read_hotels(require(cache_dir))
