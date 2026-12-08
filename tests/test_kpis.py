"""KPI SQL on a warehouse small enough to check every number by hand."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest
from conftest import arrival, booking, frame

from shiftwise import kpis
from shiftwise.etl import build_models, connect, load_exports, load_hotels_bronze

BOOKING_HEADER = (
    "booking_id,created_at,service,duration_min,price_cents,requested_start,start,"
    "therapist_id,status,updated_at"
)
# Monday 7 March 2016, one therapist on 09-17
SPA = [
    "1,2016-03-06T10:00:00,massage,60,9000,2016-03-07T10:00:00,2016-03-07T10:00:00,T01,attended,2016-03-06T10:00:00",
    "2,2016-03-06T10:00:00,express,30,4500,2016-03-07T10:30:00,2016-03-07T11:10:00,T01,no_show,2016-03-06T10:00:00",
    "3,2016-03-06T10:00:00,facial,50,7500,2016-03-07T10:45:00,,,turned_away,2016-03-06T10:00:00",
    "4,2016-03-06T10:00:00,facial,50,7500,2016-03-07T12:00:00,,,cancelled,2016-03-06T10:00:00",
]  # fmt: skip
ROSTER = [
    "date,therapist_id,shift_start,shift_end",
    "2016-03-07,T01,2016-03-07T09:00:00,2016-03-07T17:00:00",
]


def stay(day: date, nights: int = 3, **fields: object) -> dict[str, object]:
    return booking(stays_in_weekend_nights=0, stays_in_week_nights=nights, **arrival(day), **fields)


@pytest.fixture(scope="module")
def warehouse(tmp_path_factory: pytest.TempPathFactory) -> duckdb.DuckDBPyConnection:
    tmp = tmp_path_factory.mktemp("kpi")
    resort_stays = [
        # Resort: 1-3 Mar 2016 two nights and 1-2 Mar one night, both stayed
        stay(date(2016, 3, 1), nights=2, lead_time=5, adr=100.0),
        stay(date(2016, 3, 1), nights=1, lead_time=40, adr=50.0),
        stay(date(2016, 3, 2), lead_time=200, is_canceled=1, reservation_status="Canceled"),
        stay(date(2016, 3, 10), lead_time=10, is_canceled=1, reservation_status="No-Show"),
    ]
    city = stay(date(2016, 3, 5), nights=1, hotel="City Hotel", lead_time=0, adr=80.0)
    hotels = frame([*resort_stays, city])
    (tmp / "spa_bookings_2016w10.csv").write_text("\n".join([BOOKING_HEADER, *SPA]) + "\n")
    (tmp / "roster_2016w10.csv").write_text("\n".join(ROSTER) + "\n")
    con = connect(tmp / "kpi.duckdb")
    load_hotels_bronze(con, hotels, "fixture")
    load_exports(con, tmp)
    build_models(con)
    return con


@pytest.fixture(scope="module")
def results(warehouse: duckdb.DuckDBPyConnection) -> dict[str, list[dict[str, Any]]]:
    return kpis.run_all(warehouse)


def pick(table: list[dict[str, Any]], **where: Any) -> dict[str, Any]:
    hits = [r for r in table if all(str(r[k]).startswith(str(v)) for k, v in where.items())]
    assert len(hits) == 1, hits
    return hits[0]


def test_occupancy_adr_revpar(results: dict[str, list[dict[str, Any]]]) -> None:
    # Resort capacity is its busiest night: 2 rooms on 1 March; 3 room-nights in March
    occ = pick(results["occupancy"], hotel="Resort Hotel", month="2016-03")
    assert occ["room_nights"] == 3
    assert occ["capacity_nights"] == 2 * 31
    assert occ["occupancy"] == pytest.approx(3 / 62)
    adr = pick(results["adr"], hotel="Resort Hotel", month="2016-03")
    assert adr["adr"] == pytest.approx(250 / 3)
    revpar = pick(results["revpar"], hotel="Resort Hotel", month="2016-03")
    assert revpar["revpar"] == pytest.approx(250 / 62)


def test_cancellation_and_no_show(results: dict[str, list[dict[str, Any]]]) -> None:
    bands = {
        r["lead_band"]: r["cancellation_rate"]
        for r in results["cancellation_by_lead_time"]
        if r["hotel"] == "Resort Hotel"
    }
    assert bands == {"0-6 days": 0.0, "7-29 days": 1.0, "30-89 days": 0.0, "180+ days": 1.0}
    ns = pick(results["hotel_no_show_rate"], hotel="Resort Hotel", month="2016-03")
    assert (ns["no_shows"], ns["expected_arrivals"]) == (1, 3)


def test_spa_hourly_kpis(results: dict[str, list[dict[str, Any]]]) -> None:
    util = {r["hour"]: r["utilisation"] for r in results["spa_utilisation"] if r["weekday"] == 1}
    assert util[10] == 1.0  # the 10:00 massage fills the hour
    assert util[11] == 0.5  # the express from 11:10 to 11:40
    assert util[9] == 0.0
    away = {r["hour"]: r for r in results["spa_turn_away_rate"] if r["weekday"] == 1}
    assert away[10]["turn_away_rate"] == pytest.approx(1 / 3)
    assert away[12]["live_requests"] == 0  # the cancelled request is not demand
    assert away[12]["turn_away_rate"] is None
    no_show = pick(results["spa_no_show_rate"], month="2016-03")
    assert (no_show["no_shows"], no_show["booked_treatments"]) == (1, 2)
    staff = pick(results["staff_to_demand"], weekday=1)
    assert staff["rostered_hours"] == 8
    assert staff["hours_per_10_requests"] == pytest.approx(8 / 0.3)


def test_started_within_30_counts_the_wait(warehouse: duckdb.DuckDBPyConnection) -> None:
    row = warehouse.execute(
        "SELECT started_within_30, booked, revenue_cents FROM gold_spa_hourly "
        "WHERE date = DATE '2016-03-07' AND hour = 10"
    ).fetchone()
    assert row == (1, 2, 9000)  # the 10:30 request waited 40 minutes


def test_every_kpi_has_a_dictionary_entry() -> None:
    defs = kpis.definitions()
    assert len({d.name for d in defs}) == 9
    text = kpis.dictionary_markdown()
    for d in defs:
        assert f"## {d.kpi}" in text


def test_missing_header_field_is_an_error() -> None:
    with pytest.raises(ValueError, match="numerator"):
        kpis._parse(  # pyright: ignore[reportPrivateUsage]
            "x", "-- kpi: X\n-- definition: d\n-- denominator: d\n-- grain: g\n-- source: s\n"
        )


def test_dictionary_file_is_current() -> None:
    path = Path(__file__).parents[1] / "docs" / "kpi-dictionary.md"
    assert path.read_text(encoding="utf-8") == kpis.dictionary_markdown()
