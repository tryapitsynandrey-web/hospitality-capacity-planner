"""Shared fixtures: small hotel bookings with the real schema, and one pipeline run on them."""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from shiftwise.data import SCHEMA
from shiftwise.pipeline import Summary, build
from shiftwise.synth.spa import SpaConfig

FIXTURE_SHA = "0" * 64
FIRST = date(2015, 7, 15)
DAYS = 778  # up to 2017-08-31


def booking(**overrides: object) -> dict[str, object]:
    """One row of the source CSV with plain defaults; override the fields a test cares about."""
    row: dict[str, object] = {
        "hotel": "Resort Hotel",
        "is_canceled": 0,
        "lead_time": 30,
        "arrival_date_year": 2016,
        "arrival_date_month": "March",
        "arrival_date_week_number": 10,
        "arrival_date_day_of_month": 1,
        "stays_in_weekend_nights": 1,
        "stays_in_week_nights": 2,
        "adults": 2,
        "children": 0,
        "babies": 0,
        "meal": "BB",
        "country": "PRT",
        "market_segment": "Online TA",
        "distribution_channel": "TA/TO",
        "is_repeated_guest": 0,
        "previous_cancellations": 0,
        "previous_bookings_not_canceled": 0,
        "reserved_room_type": "A",
        "assigned_room_type": "A",
        "booking_changes": 0,
        "deposit_type": "No Deposit",
        "agent": None,
        "company": None,
        "days_in_waiting_list": 0,
        "customer_type": "Transient",
        "adr": 100.0,
        "required_car_parking_spaces": 0,
        "total_of_special_requests": 0,
        "reservation_status": "Check-Out",
        "reservation_status_date": date(2016, 3, 4),
    }
    row.update(overrides)
    return row


def frame(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=SCHEMA)


def arrival(day: date) -> dict[str, object]:
    return {
        "arrival_date_year": day.year,
        "arrival_date_month": calendar.month_name[day.month],
        "arrival_date_week_number": day.isocalendar()[1],
        "arrival_date_day_of_month": day.day,
    }


@pytest.fixture(scope="session")
def small_hotels() -> pl.DataFrame:
    """About 3,000 bookings over the whole window, both hotels, some cancelled."""
    rng = np.random.default_rng(1)
    rows: list[dict[str, object]] = []
    for i in range(3_000):
        day = FIRST + timedelta(days=int(rng.integers(0, DAYS - 3)))
        cancelled = bool(rng.random() < 0.3)
        rows.append(
            booking(
                hotel="Resort Hotel" if i % 3 else "City Hotel",
                is_canceled=int(cancelled),
                lead_time=int(rng.integers(0, 300)),
                stays_in_weekend_nights=0,
                stays_in_week_nights=int(rng.integers(1, 6)),
                adr=float(rng.integers(50, 200)),
                reservation_status="Canceled" if cancelled else "Check-Out",
                reservation_status_date=day,
                **arrival(day),
            )
        )
    return frame(rows)


@pytest.fixture(scope="session")
def small_config() -> SpaConfig:
    # far more requests per guest than the real run, so a small hotel still fills the spa
    return SpaConfig(requests_per_guest_day=1.5)


@pytest.fixture(scope="session")
def small_run(
    small_hotels: pl.DataFrame, small_config: SpaConfig, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Summary, Path]:
    work = tmp_path_factory.mktemp("run")
    return build(small_hotels, work, small_config, data_sha256=FIXTURE_SHA), work
