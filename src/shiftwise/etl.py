"""Bronze -> silver -> gold in DuckDB with an idempotent, incremental load ledger."""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from shiftwise.data import sha256_of
from shiftwise.synth.spa import BOOKING_SCHEMA, ROSTER_SCHEMA

# shortcut: the analysis window trims the first two weeks, whose nights miss guests who
# arrived before the dataset starts; widen it if the source ever gains earlier arrivals
WINDOW_START, WINDOW_END = "2015-07-15", "2017-08-31"

MODELS = ("hotel_silver", "hotel_gold", "spa_silver", "spa_gold")


class ExportChangedError(RuntimeError):
    """An export file was already loaded with different content."""


@dataclass
class LoadReport:
    loaded: list[str] = field(default_factory=list[str])
    skipped: list[str] = field(default_factory=list[str])


_DDL = """
CREATE TABLE IF NOT EXISTS load_ledger (
    file VARCHAR PRIMARY KEY, sha256 VARCHAR NOT NULL, kind VARCHAR NOT NULL, n_rows BIGINT
);
CREATE TABLE IF NOT EXISTS bronze_spa_bookings (
    booking_id BIGINT, created_at TIMESTAMP, service VARCHAR, duration_min INTEGER,
    price_cents INTEGER, requested_start TIMESTAMP, start TIMESTAMP, therapist_id VARCHAR,
    status VARCHAR, updated_at TIMESTAMP, _file VARCHAR
);
CREATE TABLE IF NOT EXISTS bronze_roster (
    date DATE, therapist_id VARCHAR, shift_start TIMESTAMP, shift_end TIMESTAMP, _file VARCHAR
);
"""


def connect(path: Path | str = ":memory:") -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(path))
    con.execute(_DDL)
    return con


def _ledger_sha(con: duckdb.DuckDBPyConnection, file: str) -> str | None:
    row = con.execute("SELECT sha256 FROM load_ledger WHERE file = ?", [file]).fetchone()
    return None if row is None else str(row[0])


def load_hotels_bronze(con: duckdb.DuckDBPyConnection, hotels: pl.DataFrame, sha: str) -> bool:
    """Full snapshot load; a rerun with the same file is a no-op. Returns True if loaded."""
    if _ledger_sha(con, "hotels.csv") == sha:
        return False
    # a stable key from the file order; the source has no booking id
    con.register("hotels_df", hotels.with_row_index("source_row", offset=1))
    try:
        con.execute("BEGIN")
        con.execute("CREATE OR REPLACE TABLE bronze_hotel_bookings AS SELECT * FROM hotels_df")
        con.execute(
            "INSERT OR REPLACE INTO load_ledger VALUES ('hotels.csv', ?, 'hotels', ?)",
            [sha, hotels.height],
        )
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    finally:
        con.unregister("hotels_df")
    return True


def load_exports(con: duckdb.DuckDBPyConnection, export_dir: Path) -> LoadReport:
    """Append new weekly exports to bronze, once each, in file-name order.

    Every file is checked against the ledger before anything is written, and the new files
    load in one transaction, so a changed export leaves bronze exactly as it was.
    """
    report = LoadReport()
    kinds = {
        "spa_bookings_": ("bronze_spa_bookings", BOOKING_SCHEMA),
        "roster_": ("bronze_roster", ROSTER_SCHEMA),
    }
    pending: list[tuple[Path, str, str]] = []
    for path in sorted(export_dir.glob("*.csv")):
        prefix = next((p for p in kinds if path.name.startswith(p)), None)
        if prefix is None:
            continue
        sha = sha256_of(path)
        seen = _ledger_sha(con, path.name)
        if seen == sha:
            report.skipped.append(path.name)
        elif seen is not None:
            raise ExportChangedError(
                f"{path.name} was loaded before with different content; "
                "corrections must arrive as new export files"
            )
        else:
            pending.append((path, prefix, sha))
    if not pending:
        return report
    con.execute("BEGIN")
    try:
        for path, prefix, sha in pending:
            table, schema = kinds[prefix]
            df = pl.read_csv(path, schema=schema).with_columns(_file=pl.lit(path.name))
            con.register("batch_df", df)
            try:
                con.execute(f"INSERT INTO {table} SELECT * FROM batch_df")  # table is from `kinds`
            finally:
                con.unregister("batch_df")
            con.execute(
                "INSERT INTO load_ledger VALUES (?, ?, ?, ?)",
                [path.name, sha, prefix.rstrip("_"), df.height],
            )
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    report.loaded.extend(path.name for path, _, _ in pending)
    return report


def sql(name: str, package: str = "shiftwise.models") -> str:
    return resources.files(package).joinpath(f"{name}.sql").read_text("utf-8")


def build_models(con: duckdb.DuckDBPyConnection, models: tuple[str, ...] = MODELS) -> None:
    """Rebuild silver and gold from bronze; deterministic, so reruns give equal tables."""
    con.execute(f"SET VARIABLE window_start = DATE '{WINDOW_START}'")
    con.execute(f"SET VARIABLE window_end = DATE '{WINDOW_END}'")
    for name in models:
        con.execute(sql(name))


def rows(
    con: duckdb.DuckDBPyConnection,
    query: str,
    params: list[Any] | dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    cur = con.execute(query, params if params is not None else [])
    cols = [d[0] for d in cur.description or []]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def table_hash(con: duckdb.DuckDBPyConnection, table: str) -> str:
    """Order-independent fingerprint of a table's keys and values."""
    if not table.isidentifier():
        raise ValueError(f"not a table name: {table!r}")
    row = con.execute(
        f"SELECT count(*), md5(coalesce(string_agg(t::VARCHAR, '|' ORDER BY t::VARCHAR), '')) "
        f"FROM {table} t"
    ).fetchone()
    assert row is not None
    return f"{row[0]}:{row[1]}"
