"""Staffing scenarios: rota cover, required cover, and how results respond to staff and demand."""

from __future__ import annotations

from pathlib import Path

from shiftwise.pipeline import Summary
from shiftwise.planning.erlang_c import evaluate
from shiftwise.planning.scenario import (
    HOURS,
    SCENARIOS,
    TARGET_SL,
    TARGET_WAIT_MIN,
    WEEKDAYS,
    Demand,
    Scenario,
    evaluate_scenario,
    required_cover,
    roster_cover,
)
from shiftwise.synth.spa import BASELINE_ROSTER

FLAT = Demand(arrivals=[[2.0] * len(HOURS) for _ in WEEKDAYS], aht_min=60.0)


def test_roster_cover_counts_overlapping_shifts() -> None:
    cover = roster_cover(BASELINE_ROSTER)
    early, late = BASELINE_ROSTER[0]
    monday = dict(zip(HOURS, cover[0], strict=True))
    assert monday[9] == early  # only the early shift is on
    assert monday[13] == early + late  # 13:00-17:00 both shifts overlap
    assert monday[20] == late
    assert sum(map(sum, cover)) == 8 * sum(e + lt for e, lt in BASELINE_ROSTER)


def test_required_cover_is_the_fewest_that_meet_target() -> None:
    n = required_cover(FLAT)[0][0]
    assert evaluate(2.0, 60.0, n, TARGET_WAIT_MIN).service_level >= TARGET_SL
    assert evaluate(2.0, 60.0, n - 1, TARGET_WAIT_MIN).service_level < TARGET_SL


def test_more_staff_never_lowers_service() -> None:
    thin = Scenario("thin", "thin", "", tuple((1, 1) for _ in WEEKDAYS))
    thick = Scenario("thick", "thick", "", tuple((2, 2) for _ in WEEKDAYS))
    a, b = evaluate_scenario(thin, FLAT), evaluate_scenario(thick, FLAT)
    assert b.therapist_hours == 2 * a.therapist_hours
    assert b.service_level >= a.service_level
    assert b.overloaded_hours <= a.overloaded_hours


def test_one_therapist_cannot_keep_up_with_two_erlangs() -> None:
    # 2 requests an hour of 60 minutes is 2 erlangs of work
    one = Scenario("one", "one", "", tuple((1, 0) for _ in WEEKDAYS))
    r = evaluate_scenario(one, FLAT)
    assert r.overloaded_hours == 7 * len(HOURS)  # 8 hours short-staffed, 4 with nobody on
    assert r.service_level == 0.0


def test_lower_demand_raises_service() -> None:
    base = next(s for s in SCENARIOS if s.key == "baseline")
    quiet = Scenario("q", "q", "", BASELINE_ROSTER, demand_factor=0.5)
    assert (
        evaluate_scenario(quiet, FLAT).service_level > evaluate_scenario(base, FLAT).service_level
    )


def test_to_target_meets_target_every_hour() -> None:
    to_target = next(s for s in SCENARIOS if s.key == "to_target")
    r = evaluate_scenario(to_target, FLAT)
    assert r.hours_meeting_target == len(WEEKDAYS) * len(HOURS)
    assert r.overloaded_hours == 0


def test_grid_and_model_check_shapes(small_run: tuple[Summary, Path]) -> None:
    s = small_run[0]
    g = s.grid
    assert len(g.service_level) == len(WEEKDAYS)
    assert all(len(day) == len(HOURS) for day in g.service_level)
    for day in g.service_level:
        for cell in day:
            assert len(cell) == len(g.agents)
            assert cell == sorted(cell)  # service level never drops as therapists are added
    assert [m.weekday for m in s.model_check] == list(WEEKDAYS)
    for m in s.model_check:
        assert 0.0 <= m.erlang_c <= 1.0
        assert 0.0 <= m.simulated <= 1.0


def test_run_evaluates_every_named_scenario(small_run: tuple[Summary, Path]) -> None:
    results = small_run[0].scenarios
    assert [r.key for r in results] == [s.key for s in SCENARIOS]
    assert results[0].therapist_hours == sum(map(sum, roster_cover(BASELINE_ROSTER)))
