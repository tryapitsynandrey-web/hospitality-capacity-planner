"""Checks on the real Hotel Booking Demand file: `shiftwise fetch`, then `make test-data`."""

from __future__ import annotations

from pathlib import Path

import pytest

from shiftwise.data import load_hotels
from shiftwise.pipeline import build

pytestmark = pytest.mark.data
CACHE = Path(__file__).parents[1] / "data" / "cache"


def test_full_run_on_the_real_file(tmp_path: Path) -> None:
    s = build(load_hotels(CACHE), tmp_path)
    assert s.counts.hotel_bookings == 119_390
    assert s.idempotence.tables_unchanged
    assert all(c.recall == 1.0 for c in s.data_quality if c.source == "synthetic")
    by_name = {c.name: c.flagged for c in s.data_quality}
    assert by_name["cancel flag vs status"] == 0
    assert s.brief.week_start.isoformat() == "2017-08-21"
