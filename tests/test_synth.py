"""Spa generator: reproducible, inside opening hours and shifts, honest about what it planted."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

from shiftwise.synth.spa import CLOSE_HOUR, OPEN_HOUR, SpaConfig, generate

GUESTS = pl.DataFrame(
    {
        "date": [date(2016, 5, 2) + timedelta(days=i) for i in range(21)],
        "guests": [60 + 10 * (i % 7) for i in range(21)],
    }
)
CONFIG = SpaConfig(requests_per_guest_day=0.5)


def bookings(out: Path) -> pl.DataFrame:
    return pl.concat(
        [pl.read_csv(f, try_parse_dates=True) for f in sorted(out.glob("spa_bookings_*.csv"))]
    )


def test_same_seed_same_files(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    generate(GUESTS, a, CONFIG)
    generate(GUESTS, b, CONFIG)
    names = sorted(p.name for p in a.iterdir())
    assert names == sorted(p.name for p in b.iterdir())
    for name in names:
        assert (a / name).read_bytes() == (b / name).read_bytes(), name


def test_other_seed_other_bookings(tmp_path: Path) -> None:
    generate(GUESTS, tmp_path / "a", CONFIG)
    generate(GUESTS, tmp_path / "b", SpaConfig(seed=8, requests_per_guest_day=0.5))
    assert not bookings(tmp_path / "a").equals(bookings(tmp_path / "b"))


def test_treatments_fit_opening_hours(tmp_path: Path) -> None:
    generate(GUESTS, tmp_path, CONFIG)
    served = bookings(tmp_path).filter(pl.col("status").is_in(["attended", "no_show"]))
    assert served.height > 100
    day = pl.col("start").dt.truncate("1d")
    length = pl.duration(minutes=pl.col("duration_min"))
    checks = served.select(
        after_open=(pl.col("start") >= day + pl.duration(hours=OPEN_HOUR)).all(),
        before_close=(pl.col("start") + length <= day + pl.duration(hours=CLOSE_HOUR)).all(),
        # the booking system never offers a start that would run past closing
        asked_in_time=(
            pl.col("requested_start") + length <= day + pl.duration(hours=CLOSE_HOUR)
        ).all(),
    )
    assert checks.row(0) == (True, True, True)


def test_requests_are_served_in_order_of_their_clamped_start(tmp_path: Path) -> None:
    # booking ids follow the order requests were assigned; first come, first served means
    # that order must match the requested start the guest was offered, after the closing clamp
    generate(GUESTS, tmp_path, CONFIG)
    per_day = (
        bookings(tmp_path)
        .unique("booking_id", keep="first")
        .sort("booking_id")
        .group_by(pl.col("requested_start").dt.date().alias("day"), maintain_order=True)
        .agg(in_order=(pl.col("requested_start").diff().dt.total_minutes() >= 0).all())
    )
    assert per_day.height == GUESTS.height
    assert per_day["in_order"].all()


def test_no_wait_longer_than_an_hour(tmp_path: Path) -> None:
    generate(GUESTS, tmp_path, CONFIG)
    served = bookings(tmp_path).filter(pl.col("start").is_not_null())
    wait = (served["start"] - served["requested_start"]).dt.total_minutes()
    assert wait.min() >= 0
    assert wait.max() <= 60


def test_rerun_replaces_old_exports(tmp_path: Path) -> None:
    (tmp_path / "spa_bookings_1999w01.csv").write_text("stale", encoding="utf-8")
    generate(GUESTS, tmp_path, CONFIG)
    assert not (tmp_path / "spa_bookings_1999w01.csv").exists()


def test_no_guest_days_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no guest days"):
        generate(GUESTS.clear(), tmp_path, CONFIG)
