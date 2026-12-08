"""Weekly ops brief for the Resort Hotel and its spa: last full week against the week before.

Every sentence is filled from gold tables, KPI rows or scenario results. The rules that pick
a recommendation are fixed in code; the ones the scenarios do not model are labelled as
hypotheses to test, not findings.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

import duckdb
from pydantic import BaseModel, ConfigDict

from shiftwise.etl import rows
from shiftwise.planning.scenario import ScenarioResult

HOTEL = "Resort Hotel"
IDLE_UTILISATION = 0.35

WEEKLY = """
WITH hotel AS (
    SELECT
        date_trunc('week', n.night) AS week_start,
        count(*) AS hotel_days,
        sum(n.rooms) AS room_nights,
        sum(n.revenue) AS room_revenue,
        any_value(c.est_rooms) * count(*) AS capacity_nights
    FROM gold_hotel_nightly n
    JOIN gold_hotel_capacity c USING (hotel)
    WHERE n.hotel = $hotel
    GROUP BY ALL
),
arrivals AS (
    SELECT
        date_trunc('week', arrival_date) AS week_start,
        count(*) AS bookings,
        count(*) FILTER (WHERE is_canceled) AS cancelled_bookings
    FROM silver_hotel_bookings
    WHERE hotel = $hotel
    GROUP BY ALL
),
spa AS (
    SELECT
        date_trunc('week', date) AS week_start,
        count(DISTINCT date) AS spa_days,
        sum(requests - cancelled) AS live_requests,
        sum(turned_away) AS turned_away_requests,
        sum(booked) AS booked_treatments,
        sum(no_show) AS no_shows,
        sum(revenue_cents) / 100.0 AS spa_revenue,
        sum(booked_min) AS booked_minutes,
        sum(rostered_min) AS rostered_minutes
    FROM gold_spa_hourly
    GROUP BY ALL
)
SELECT
    CAST(week_start AS DATE) AS week_start,
    least(hotel_days, spa_days) AS days,
    room_nights / capacity_nights AS occupancy,
    room_revenue / nullif(room_nights, 0) AS adr,
    room_revenue / capacity_nights AS revpar,
    cancelled_bookings / nullif(bookings, 0) AS cancellation_rate,
    live_requests,
    turned_away_requests / nullif(live_requests, 0) AS turn_away_rate,
    booked_minutes / nullif(rostered_minutes, 0) AS utilisation,
    no_shows / nullif(booked_treatments, 0) AS spa_no_show_rate,
    spa_revenue
FROM hotel
JOIN spa USING (week_start)
LEFT JOIN arrivals USING (week_start)
ORDER BY week_start
"""

TURN_AWAY_BLOCKS = """
SELECT isodow(date) AS weekday, hour, sum(turned_away) AS turned_away
FROM gold_spa_hourly
WHERE date >= $start AND date < $start + INTERVAL 7 DAY
GROUP BY ALL
HAVING sum(turned_away) > 0
ORDER BY turned_away DESC, weekday, hour
LIMIT 3
"""

Unit = Literal["pct", "eur", "count"]
METRICS: tuple[tuple[str, str, Unit], ...] = (
    ("occupancy", "Resort occupancy (est.)", "pct"),
    ("adr", "ADR", "eur"),
    ("revpar", "RevPAR (est.)", "eur"),
    ("cancellation_rate", "Cancellation rate (arrivals that week)", "pct"),
    ("live_requests", "Spa requests (excl. cancelled)", "count"),
    ("turn_away_rate", "Spa turn-away rate", "pct"),
    ("utilisation", "Therapist utilisation", "pct"),
    ("spa_no_show_rate", "Spa no-show rate", "pct"),
    ("spa_revenue", "Spa revenue", "eur"),
)
DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class _M(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Metric(_M):
    key: str
    label: str
    unit: Unit
    current: float
    previous: float


class Recommendation(_M):
    title: str
    evidence: str
    action: str
    basis: Literal["modelled", "hypothesis"]


class Brief(_M):
    hotel: str
    week_start: date
    previous_start: date
    metrics: list[Metric]
    narrative: list[str]
    recommendations: list[Recommendation]


def weekly_rows(con: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    return rows(con, WEEKLY, {"hotel": HOTEL})


def _full_weeks(weekly: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    full = [w for w in weekly if w["days"] == 7]
    if len(full) < 2:
        raise ValueError("the brief needs at least two full weeks of data")
    return full[-1], full[-2]


def _pct(x: float) -> str:
    return f"{x:.0%}"


def _change(cur: float, prev: float) -> str:
    if prev == 0:
        return "no prior week to compare"
    return f"{(cur - prev) / prev:+.0%} on the week before"


def _block(r: dict[str, Any]) -> str:
    return f"{DAY_NAMES[int(r['weekday']) - 1]} {int(r['hour']):02d}:00"


def _staffing(
    scenarios: list[ScenarioResult], cur: dict[str, Any], blocks: list[dict[str, Any]]
) -> Recommendation:
    base = next(s for s in scenarios if s.key == "baseline")
    cheaper = sorted(
        (
            s
            for s in scenarios
            if s.therapist_hours > base.therapist_hours
            and s.overloaded_hours <= base.overloaded_hours
            and s.service_level > base.service_level
        ),
        key=lambda s: s.therapist_hours,
    )
    where = ", ".join(_block(b) for b in blocks) or "no single block"
    evidence = (
        f"{_pct(cur['turn_away_rate'])} of live requests were turned away last week; "
        f"the three largest blocks by count: {where}. On average demand the current rota starts "
        f"{_pct(base.service_level)} of guests within 30 minutes and is overloaded "
        f"in {base.overloaded_hours} of 84 weekly hours."
    )
    if not cheaper:
        return Recommendation(
            title="Keep the rota; no tested change helps without new overload",
            evidence=evidence,
            action="Re-run the scenarios after the next demand change.",
            basis="modelled",
        )
    step, full = cheaper[0], cheaper[-1]
    action = (
        f"{step.change.rstrip('.')}: "
        f"service level {_pct(base.service_level)} to {_pct(step.service_level)}, overloaded "
        f"hours {base.overloaded_hours} to {step.overloaded_hours}."
    )
    if full.key != step.key:
        action += (
            f" Meeting the 80% in 30 minutes target in every hour takes "
            f"{full.therapist_hours} therapist-hours a week "
            f"(+{full.therapist_hours - base.therapist_hours}), staffed hour by hour."
        )
    return Recommendation(
        title=f"Staffing: {step.name}",
        evidence=evidence,
        action=action,
        basis="modelled",
    )


def _idle_hours(
    utilisation: list[dict[str, Any]], scenarios: list[ScenarioResult]
) -> Recommendation:
    by_hour: dict[int, list[float]] = {}
    for r in utilisation:
        by_hour.setdefault(int(r["hour"]), [0.0, 0.0])
        by_hour[int(r["hour"])][0] += float(r["booked_minutes"])
        by_hour[int(r["hour"])][1] += float(r["rostered_minutes"])
    rates = {h: b / s for h, (b, s) in sorted(by_hour.items()) if s}
    idle = [h for h, u in rates.items() if u < IDLE_UTILISATION]
    base = next(s for s in scenarios if s.key == "baseline")
    later = next((s for s in scenarios if s.key == "later_peak"), None)
    evidence = (
        "Hours under "
        f"{_pct(IDLE_UTILISATION)} utilisation across the window: "
        + (", ".join(f"{h:02d}:00 ({_pct(rates[h])})" for h in idle) or "none")
        + "."
    )
    if later is not None:
        evidence += (
            f" Moving early shifts later lifts the hours meeting target from "
            f"{base.hours_meeting_target} to {later.hours_meeting_target} but leaves "
            f"{later.overloaded_hours} hours overloaded instead of {base.overloaded_hours}, "
            "so the scenarios do not support moving shifts wholesale."
        )
    return Recommendation(
        title="Fill the quiet hours before cutting cover",
        evidence=evidence,
        action=(
            "Test an off-peak offer or package for those hours and measure their utilisation "
            "for four weeks. Not modelled here: the scenarios hold demand fixed."
        ),
        basis="hypothesis",
    )


def _cancellations(lead_time: list[dict[str, Any]]) -> Recommendation:
    resort = [r for r in lead_time if r["hotel"] == HOTEL]
    worst = max(resort, key=lambda r: float(r["cancellation_rate"]))
    total = sum(int(r["bookings"]) for r in resort)
    overall = sum(int(r["cancelled"]) for r in resort) / total
    return Recommendation(
        title=f"Cancellations: bookings made {worst['lead_band']} ahead",
        evidence=(
            f"{_pct(float(worst['cancellation_rate']))} of Resort bookings made "
            f"{worst['lead_band']} ahead were cancelled, against {_pct(overall)} for all "
            f"lead times ({int(worst['bookings']):,} bookings in that band)."
        ),
        action=(
            "Trial a deposit or a reconfirmation 30 days before arrival for that band, on a "
            "random half of its new bookings, and compare with the other half over the same "
            "weeks, so season and booking mix do not drive the result. Track booking "
            "conversion as well as cancellations, and count no-shows separately. A hypothesis: "
            "the data does not show why guests cancel."
        ),
        basis="hypothesis",
    )


def build_brief(
    con: duckdb.DuckDBPyConnection,
    weekly: list[dict[str, Any]],
    kpis: dict[str, list[dict[str, Any]]],
    scenarios: list[ScenarioResult],
) -> Brief:
    cur, prev = _full_weeks(weekly)
    blocks = rows(con, TURN_AWAY_BLOCKS, {"start": cur["week_start"]})
    metrics = [
        Metric(
            key=k,
            label=label,
            unit=unit,
            current=round(float(cur[k] or 0), 4),
            previous=round(float(prev[k] or 0), 4),
        )
        for k, label, unit in METRICS
    ]
    narrative = [
        f"Estimated Resort occupancy was {cur['occupancy']:.1%} against "
        f"{prev['occupancy']:.1%}; "
        f"RevPAR €{cur['revpar']:.0f} ({_change(cur['revpar'], prev['revpar'])}).",
        f"The spa took {int(cur['live_requests'])} requests "
        f"({_change(cur['live_requests'], prev['live_requests'])}) and turned away "
        f"{_pct(cur['turn_away_rate'])} of them (week before: {_pct(prev['turn_away_rate'])}); "
        f"therapists were booked {_pct(cur['utilisation'])} of rostered time.",
        f"Bookings due to arrive that week cancelled at {_pct(cur['cancellation_rate'])} "
        f"(week before: {_pct(prev['cancellation_rate'])}).",
    ]
    return Brief(
        hotel=HOTEL,
        week_start=cur["week_start"],
        previous_start=prev["week_start"],
        metrics=metrics,
        narrative=narrative,
        recommendations=[
            _staffing(scenarios, cur, blocks),
            _idle_hours(kpis["spa_utilisation"], scenarios),
            _cancellations(kpis["cancellation_by_lead_time"]),
        ],
    )
