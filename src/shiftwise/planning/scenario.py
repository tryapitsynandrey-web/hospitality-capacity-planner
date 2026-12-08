"""Staffing scenarios: Erlang C on observed hourly spa demand, per weekday and hour.

This is a sensitivity tool, not a forecast. Each opening hour is treated as its own
steady-state queue with Poisson arrivals, one skill, no abandonment and a fixed handling
time (treatment plus room turnover), which treatments that span hours only approximate.
"""

from __future__ import annotations

from dataclasses import dataclass

import duckdb
from pydantic import BaseModel, ConfigDict

from shiftwise.etl import rows
from shiftwise.planning.erlang_c import agents_needed, evaluate
from shiftwise.synth.spa import BASELINE_ROSTER, CLOSE_HOUR, EARLY, LATE, OPEN_HOUR, TURNOVER_MIN

TARGET_WAIT_MIN = 30.0
TARGET_SL = 0.80
HOURS = tuple(range(OPEN_HOUR, CLOSE_HOUR))
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MAX_GRID_AGENTS = 8

type Roster = tuple[tuple[int, int], ...]
type Cover = list[list[int]]  # therapists on shift by weekday (0 = Monday) and opening hour


class Demand(BaseModel):
    """Mean live requests per hour by weekday (index 0 = Monday) and hour, plus handling time."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    arrivals: list[list[float]]
    aht_min: float


class ScenarioResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str
    name: str
    change: str
    therapist_hours: int
    service_level: float  # arrival-weighted share starting within TARGET_WAIT_MIN
    hours_meeting_target: int
    overloaded_hours: int  # load at or above cover: the queue has no steady state
    occupancy: float
    worst: str  # weekday and hour with the lowest service level


class StaffingGrid(BaseModel):
    """Precomputed Erlang C results the static explorer looks up; nothing is computed in JS."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    weekdays: list[str]
    hours: list[int]
    agents: list[int]
    arrivals: list[list[float]]
    baseline: list[list[int]]
    service_level: list[list[list[float]]]
    asa_min: list[list[list[float | None]]]
    aht_min: float
    target_wait_min: float
    target_sl: float


@dataclass(frozen=True)
class Scenario:
    key: str
    name: str
    change: str
    roster: Roster | None  # None: cover each hour with exactly what the target needs
    demand_factor: float = 1.0


def on_shift(roster: Roster, weekday: int, hour: int) -> int:
    early, late = roster[weekday]
    return early * (EARLY.start_hour <= hour < EARLY.end_hour) + late * (
        LATE.start_hour <= hour < LATE.end_hour
    )


def roster_cover(roster: Roster) -> Cover:
    return [[on_shift(roster, d, h) for h in HOURS] for d in range(len(WEEKDAYS))]


def required_cover(demand: Demand, factor: float = 1.0) -> Cover:
    """Fewest therapists per hour that meet the service target, ignoring shift shapes."""
    return [
        [
            agents_needed(lam * factor, demand.aht_min, TARGET_WAIT_MIN, TARGET_SL) if lam else 0
            for lam in day
        ]
        for day in demand.arrivals
    ]


def observed_demand(con: duckdb.DuckDBPyConnection) -> Demand:
    per_hour = rows(
        con,
        """
        SELECT weekday, hour, avg(requests - cancelled) AS arrivals
        FROM gold_spa_hourly GROUP BY ALL ORDER BY weekday, hour
        """,
    )
    grid = [[0.0 for _ in HOURS] for _ in WEEKDAYS]
    for r in per_hour:
        # rounded: DuckDB's parallel float sums can differ in the last digits between runs
        grid[int(r["weekday"]) - 1][int(r["hour"]) - OPEN_HOUR] = round(float(r["arrivals"]), 6)
    aht = rows(
        con,
        "SELECT avg(duration_min) AS m FROM silver_spa_bookings "
        "WHERE status IN ('attended', 'no_show')",
    )[0]["m"]
    if aht is None:
        raise ValueError("no booked treatments to estimate handling time from")
    return Demand(arrivals=grid, aht_min=round(float(aht), 6) + TURNOVER_MIN)


def _swap_early_to_late(roster: Roster, days: range) -> Roster:
    return tuple(
        (e - 1, lt + 1) if d in days and e > 1 else (e, lt) for d, (e, lt) in enumerate(roster)
    )


def _add_late(roster: Roster, day: int) -> Roster:
    return tuple((e, lt + 1) if d == day else (e, lt) for d, (e, lt) in enumerate(roster))


SCENARIOS = (
    Scenario("baseline", "Baseline", "Current rota: early 09-17, late 13-21.", BASELINE_ROSTER),
    Scenario(
        "sat_plus_one",
        "+1 therapist on Saturday",
        "One extra late shift on Saturday (+8 therapist-hours).",
        _add_late(BASELINE_ROSTER, 5),
    ),
    Scenario(
        "later_peak",
        "Shift the weekday peak later",
        "Mon-Fri: one early shift becomes a late shift (same hours).",
        _swap_early_to_late(BASELINE_ROSTER, range(0, 5)),
    ),
    Scenario(
        "later_peak_sat",
        "Later weekday peak + Saturday cover",
        "Both changes above together (+8 therapist-hours).",
        _add_late(_swap_early_to_late(BASELINE_ROSTER, range(0, 5)), 5),
    ),
    Scenario(
        "to_target",
        "Staff every hour to target",
        "Fewest therapists per hour that start 80% within 30 min; ignores shift shapes.",
        None,
    ),
    Scenario(
        "demand_minus_20",
        "Demand 20% lower",
        "Baseline rota, live demand 20% lower; a sensitivity check, not a forecast.",
        BASELINE_ROSTER,
        demand_factor=0.8,
    ),
)


def evaluate_scenario(scenario: Scenario, demand: Demand) -> ScenarioResult:
    cover = (
        required_cover(demand, scenario.demand_factor)
        if scenario.roster is None
        else roster_cover(scenario.roster)
    )
    weighted_sl = total = load = 0.0
    meeting = overloaded = 0
    worst: tuple[float, str] = (2.0, "")
    for d, day in enumerate(WEEKDAYS):
        for h, hour in enumerate(HOURS):
            lam = demand.arrivals[d][h] * scenario.demand_factor
            agents = cover[d][h]
            if agents == 0:
                sl = 1.0 if lam == 0 else 0.0
            else:
                sl = evaluate(lam, demand.aht_min, agents, TARGET_WAIT_MIN).service_level
            erlangs = lam * demand.aht_min / 60
            weighted_sl += sl * lam
            total += lam
            load += erlangs
            meeting += sl >= TARGET_SL
            overloaded += erlangs >= agents and lam > 0
            worst = min(worst, (sl, f"{day} {hour:02d}:00"))
    hours = sum(map(sum, cover))
    return ScenarioResult(
        key=scenario.key,
        name=scenario.name,
        change=scenario.change,
        therapist_hours=hours,
        service_level=weighted_sl / total if total else 1.0,
        hours_meeting_target=meeting,
        overloaded_hours=overloaded,
        occupancy=load / hours if hours else 0.0,
        worst=worst[1],
    )


def run_scenarios(demand: Demand) -> list[ScenarioResult]:
    return [evaluate_scenario(s, demand) for s in SCENARIOS]


def staffing_grid(demand: Demand) -> StaffingGrid:
    agents = list(range(1, MAX_GRID_AGENTS + 1))
    sl: list[list[list[float]]] = []
    asa: list[list[list[float | None]]] = []
    for d in range(len(WEEKDAYS)):
        sl_day: list[list[float]] = []
        asa_day: list[list[float | None]] = []
        for h in range(len(HOURS)):
            lam = demand.arrivals[d][h]
            results = [evaluate(lam, demand.aht_min, a, TARGET_WAIT_MIN) for a in agents]
            sl_day.append([round(r.service_level, 4) for r in results])
            asa_day.append(
                [None if r.asa_min == float("inf") else round(r.asa_min, 1) for r in results]
            )
        sl.append(sl_day)
        asa.append(asa_day)
    return StaffingGrid(
        weekdays=list(WEEKDAYS),
        hours=list(HOURS),
        agents=agents,
        arrivals=[[round(x, 3) for x in day] for day in demand.arrivals],
        baseline=roster_cover(BASELINE_ROSTER),
        service_level=sl,
        asa_min=asa,
        aht_min=round(demand.aht_min, 2),
        target_wait_min=TARGET_WAIT_MIN,
        target_sl=TARGET_SL,
    )


class ModelCheck(BaseModel):
    """Share of live requests started within the target wait: simulation against Erlang C."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    weekday: str
    simulated: float  # from the generated bookings, turned-away guests count as not started
    erlang_c: float  # baseline rota on average demand, arrival-weighted over the day


def model_check(con: duckdb.DuckDBPyConnection, demand: Demand) -> list[ModelCheck]:
    simulated = rows(
        con,
        """
        SELECT weekday, sum(started_within_30) / sum(requests - cancelled) AS share
        FROM gold_spa_hourly GROUP BY weekday ORDER BY weekday
        """,
    )
    cover = roster_cover(BASELINE_ROSTER)
    out: list[ModelCheck] = []
    for r in simulated:
        d = int(r["weekday"]) - 1
        lam = demand.arrivals[d]
        sl = [
            evaluate(x, demand.aht_min, cover[d][h], TARGET_WAIT_MIN).service_level
            if cover[d][h]
            else 0.0
            for h, x in enumerate(lam)
        ]
        total = sum(lam)
        out.append(
            ModelCheck(
                weekday=WEEKDAYS[d],
                simulated=round(float(r["share"]), 4),
                erlang_c=round(sum(s * x for s, x in zip(sl, lam, strict=True)) / total, 4)
                if total
                else 1.0,
            )
        )
    return out
