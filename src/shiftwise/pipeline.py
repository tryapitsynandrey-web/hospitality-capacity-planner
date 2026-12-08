"""End-to-end run: hotel bookings and spa exports in, one summary artefact out.

The site and the README are rendered from that artefact only, so a rebuild on another
machine shows the numbers of the committed run rather than recomputing them.
"""

from __future__ import annotations

import subprocess
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
from pydantic import BaseModel, ConfigDict

from shiftwise import kpis
from shiftwise.brief import Brief, build_brief, weekly_rows
from shiftwise.data import HOTELS, load_hotels
from shiftwise.etl import (
    WINDOW_END,
    WINDOW_START,
    build_models,
    connect,
    load_exports,
    load_hotels_bronze,
    rows,
    table_hash,
)
from shiftwise.planning.scenario import (
    ModelCheck,
    ScenarioResult,
    StaffingGrid,
    model_check,
    observed_demand,
    run_scenarios,
    staffing_grid,
)
from shiftwise.reconcile import DQCheck, reconcile
from shiftwise.synth.spa import SpaConfig, generate

IDEMPOTENT_TABLES = (
    "silver_hotel_bookings",
    "gold_hotel_nightly",
    "silver_spa_bookings",
    "silver_roster",
    "gold_spa_hourly",
)

type Row = dict[str, Any]


class _M(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RunManifest(_M):
    git_commit: str | None
    data_sha256: str
    seed: int
    window_start: str
    window_end: str


class Counts(_M):
    hotel_bookings: int
    spa_requests: int
    export_files: int


class Idempotence(_M):
    files_loaded: int
    files_skipped_on_rerun: int
    files_loaded_on_rerun: int
    tables_unchanged: bool


class Summary(_M):
    manifest: RunManifest
    counts: Counts
    idempotence: Idempotence
    data_quality: list[DQCheck]
    kpis: dict[str, list[Row]]
    weekly: list[Row]
    scenarios: list[ScenarioResult]
    model_check: list[ModelCheck]
    grid: StaffingGrid
    brief: Brief


def _git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def _plain(value: Any) -> Any:
    if isinstance(value, datetime):
        midnight = value.time() == datetime.min.time()
        return value.date().isoformat() if midnight else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float):
        return round(value, 4)
    return value


def _clean(table: list[Row]) -> list[Row]:
    return [{k: _plain(v) for k, v in r.items()} for r in table]


def guest_days(con: duckdb.DuckDBPyConnection, hotel: str = "Resort Hotel") -> pl.DataFrame:
    """In-house guests per night: the population the synthetic spa draws its demand from."""
    return pl.DataFrame(
        rows(
            con,
            "SELECT night AS date, guests FROM gold_hotel_nightly WHERE hotel = ? ORDER BY night",
            [hotel],
        ),
        schema={"date": pl.Date, "guests": pl.Int64},
    )


def run(cache_dir: Path, work_dir: Path, config: SpaConfig | None = None) -> Summary:
    """Rebuild the warehouse from the pinned CSV and compute everything the site shows."""
    return build(load_hotels(cache_dir), work_dir, config)


def build(
    hotels: pl.DataFrame,
    work_dir: Path,
    config: SpaConfig | None = None,
    data_sha256: str = HOTELS.sha256,
) -> Summary:
    """Rebuild the warehouse from scratch in ``work_dir`` from already-loaded bookings."""
    config = config or SpaConfig()
    work_dir.mkdir(parents=True, exist_ok=True)
    db = work_dir / "shiftwise.duckdb"
    db.unlink(missing_ok=True)
    con = connect(db)
    try:
        load_hotels_bronze(con, hotels, data_sha256)
        build_models(con, ("hotel_silver", "hotel_gold"))
        manifest = generate(guest_days(con), work_dir / "exports", config)
        first = load_exports(con, work_dir / "exports")
        build_models(con)
        before = {t: table_hash(con, t) for t in IDEMPOTENT_TABLES}
        # a second pass over the same exports must load nothing and change nothing
        again = load_exports(con, work_dir / "exports")
        load_hotels_bronze(con, hotels, data_sha256)
        build_models(con)
        unchanged = before == {t: table_hash(con, t) for t in IDEMPOTENT_TABLES}

        kpi_rows = {name: _clean(r) for name, r in kpis.run_all(con).items()}
        weekly = weekly_rows(con)
        demand = observed_demand(con)
        scenarios = run_scenarios(demand)
        counts = rows(
            con,
            "SELECT (SELECT count(*) FROM silver_hotel_bookings) AS hotel_bookings, "
            "(SELECT count(*) FROM silver_spa_bookings) AS spa_requests",
        )[0]
        return Summary(
            manifest=RunManifest(
                git_commit=_git_commit(),
                data_sha256=data_sha256,
                seed=config.seed,
                window_start=WINDOW_START,
                window_end=WINDOW_END,
            ),
            counts=Counts(
                hotel_bookings=int(counts["hotel_bookings"]),
                spa_requests=int(counts["spa_requests"]),
                export_files=len(first.loaded),
            ),
            idempotence=Idempotence(
                files_loaded=len(first.loaded),
                files_skipped_on_rerun=len(again.skipped),
                files_loaded_on_rerun=len(again.loaded),
                tables_unchanged=unchanged,
            ),
            data_quality=reconcile(con, manifest),
            kpis=kpi_rows,
            weekly=_clean(weekly),
            scenarios=scenarios,
            model_check=model_check(con, demand),
            grid=staffing_grid(demand),
            brief=build_brief(con, weekly, kpi_rows, scenarios),
        )
    finally:
        con.close()


def write_summary(summary: Summary, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(summary.model_dump_json(indent=1) + "\n", encoding="utf-8")


def read_summary(path: Path) -> Summary:
    return Summary.model_validate_json(path.read_text(encoding="utf-8"))
