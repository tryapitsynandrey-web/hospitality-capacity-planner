"""Weekly brief: week selection, recommendation rules and the numbers in its sentences."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from shiftwise.brief import _cancellations, _full_weeks, _staffing  # pyright: ignore[reportPrivateUsage]
from shiftwise.pipeline import Summary
from shiftwise.planning.scenario import ScenarioResult


def result(key: str, hours: int, sl: float, overloaded: int) -> ScenarioResult:
    return ScenarioResult(
        key=key,
        name=key.replace("_", " ").title(),
        change=f"{key} change.",
        therapist_hours=hours,
        service_level=sl,
        hours_meeting_target=40,
        overloaded_hours=overloaded,
        occupancy=0.5,
        worst="Sat 17:00",
    )


WEEK = {"turn_away_rate": 0.2}


def test_staffing_picks_the_cheapest_change_that_adds_no_overload() -> None:
    scenarios = [
        result("baseline", 256, 0.58, 10),
        result("shift_later", 256, 0.60, 21),  # better average, more overload: skipped
        result("plus_one", 264, 0.61, 8),
        result("to_target", 295, 0.90, 0),
    ]
    rec = _staffing(scenarios, WEEK, [{"weekday": 6, "hour": 17}])
    assert rec.title == "Staffing: Plus One"
    assert "58% to 61%" in rec.action
    assert "overloaded hours 10 to 8" in rec.action
    assert "295 therapist-hours a week (+39)" in rec.action
    assert "Sat 17:00" in rec.evidence
    assert rec.basis == "modelled"


def test_staffing_without_a_safe_change_says_so() -> None:
    scenarios = [result("baseline", 256, 0.58, 10), result("shift_later", 256, 0.60, 21)]
    rec = _staffing(scenarios, WEEK, [])
    assert rec.title.startswith("Keep the rota")


def band(hotel: str, lead_band: str, cancelled: int) -> dict[str, Any]:
    return {
        "hotel": hotel,
        "lead_band": lead_band,
        "bookings": 100,
        "cancelled": cancelled,
        "cancellation_rate": cancelled / 100,
    }


def test_cancellation_rule_names_the_worst_band() -> None:
    rows: list[dict[str, Any]] = [
        band("Resort Hotel", "0-6 days", 5),
        band("Resort Hotel", "180+ days", 45),
        band("City Hotel", "0-6 days", 90),
    ]
    rec = _cancellations(rows)
    assert "180+ days" in rec.title  # the City Hotel row is not the Resort's problem
    assert "45%" in rec.evidence and "25%" in rec.evidence
    assert rec.basis == "hypothesis"
    assert "random half" in rec.action and "same weeks" in rec.action  # concurrent control


def test_brief_needs_two_full_weeks() -> None:
    with pytest.raises(ValueError, match="two full weeks"):
        _full_weeks([{"days": 7}, {"days": 4}])
    cur, prev = _full_weeks([{"days": 7, "n": 1}, {"days": 7, "n": 2}, {"days": 3, "n": 3}])
    assert (cur["n"], prev["n"]) == (2, 1)


def test_brief_numbers_come_from_the_weekly_rows(small_run: tuple[Summary, Path]) -> None:
    s = small_run[0]
    b = s.brief
    weeks = {str(w["week_start"]): w for w in s.weekly}
    cur, prev = weeks[b.week_start.isoformat()], weeks[b.previous_start.isoformat()]
    assert cur["days"] == prev["days"] == 7
    for m in b.metrics:
        assert m.current == pytest.approx(float(cur[m.key] or 0), abs=1e-3)
        assert m.previous == pytest.approx(float(prev[m.key] or 0), abs=1e-3)
    assert [r.basis for r in b.recommendations] == ["modelled", "hypothesis", "hypothesis"]
