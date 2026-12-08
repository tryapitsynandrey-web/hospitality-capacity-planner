"""End-to-end run on the small fixture: reconciliation, idempotence, artefact round trip."""

from __future__ import annotations

from pathlib import Path

import duckdb
import polars as pl
import pytest
from conftest import FIXTURE_SHA

from shiftwise.etl import ExportChangedError, build_models, connect, load_exports, table_hash
from shiftwise.pipeline import Summary, build, read_summary, write_summary
from shiftwise.synth.spa import Manifest, SpaConfig


def test_planted_problems_are_all_caught(small_run: tuple[Summary, Path]) -> None:
    summary, _ = small_run
    synthetic = [c for c in summary.data_quality if c.source == "synthetic"]
    assert {c.name for c in synthetic} == {
        "duplicate export rows",
        "late corrections",
        "treatments outside the roster",
    }
    for check in synthetic:
        assert check.planted, f"{check.name}: the fixture planted nothing"
        assert check.recall == 1.0
        assert check.flagged == check.planted


def test_rerun_loads_nothing_and_changes_nothing(small_run: tuple[Summary, Path]) -> None:
    i = small_run[0].idempotence
    assert i.files_loaded > 0
    assert i.files_loaded_on_rerun == 0
    assert i.files_skipped_on_rerun == i.files_loaded
    assert i.tables_unchanged


def test_incremental_load_matches_one_shot_load(
    small_run: tuple[Summary, Path], tmp_path: Path
) -> None:
    exports = small_run[1] / "exports"
    files = sorted(exports.glob("*.csv"))
    first, second = tmp_path / "a", tmp_path / "b"
    first.mkdir()
    second.mkdir()
    # half the weeks arrive, are loaded, then the rest arrive
    for f in files[::2]:
        (first / f.name).write_bytes(f.read_bytes())
    con = connect(tmp_path / "inc.duckdb")
    load_exports(con, first)
    for f in files:
        (first / f.name).write_bytes(f.read_bytes())
    load_exports(con, first)
    build_models(con, ("spa_silver",))

    for f in files:
        (second / f.name).write_bytes(f.read_bytes())
    one = connect(tmp_path / "one.duckdb")
    load_exports(one, second)
    build_models(one, ("spa_silver",))
    for table in ("silver_spa_bookings", "silver_roster"):
        assert table_hash(con, table) == table_hash(one, table)


def test_changed_export_stops_the_load(small_run: tuple[Summary, Path], tmp_path: Path) -> None:
    exports = sorted((small_run[1] / "exports").glob("spa_bookings_*.csv"))
    src, earlier = exports[5], exports[4]
    target = tmp_path / src.name
    target.write_bytes(src.read_bytes())
    con = connect(tmp_path / "w.duckdb")
    load_exports(con, tmp_path)
    count = "SELECT (SELECT count(*) FROM bronze_spa_bookings), (SELECT count(*) FROM load_ledger)"
    before = con.execute(count).fetchone()
    # a new file that sorts before the changed one must not load either
    (tmp_path / earlier.name).write_bytes(earlier.read_bytes())
    target.write_text(src.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ExportChangedError):
        load_exports(con, tmp_path)
    assert con.execute(count).fetchone() == before


def test_manifest_matches_the_exports(small_run: tuple[Summary, Path]) -> None:
    exports = small_run[1] / "exports"
    manifest = Manifest.read(exports / "manifest.json")
    rows = pl.concat(
        [pl.read_csv(f, try_parse_dates=True) for f in sorted(exports.glob("spa_bookings_*.csv"))]
    )
    counts = rows.group_by("booking_id").len()
    duplicated = counts.filter(pl.col("len") > 1)["booking_id"].to_list()
    assert set(manifest.duplicate_ids) | set(manifest.corrected_ids) == set(duplicated)


def test_summary_round_trips(small_run: tuple[Summary, Path], tmp_path: Path) -> None:
    path = tmp_path / "summary.json"
    write_summary(small_run[0], path)
    assert read_summary(path) == small_run[0]


def test_warehouse_is_left_closed_and_readable(small_run: tuple[Summary, Path]) -> None:
    con = duckdb.connect(str(small_run[1] / "shiftwise.duckdb"), read_only=True)
    n = con.execute("SELECT count(*) FROM gold_spa_hourly").fetchone()
    assert n is not None and n[0] > 0


def test_same_input_same_summary(
    small_hotels: pl.DataFrame,
    small_config: SpaConfig,
    small_run: tuple[Summary, Path],
    tmp_path: Path,
) -> None:
    # parallel float sums in DuckDB must not leak into the artefact
    again = build(small_hotels, tmp_path, small_config, data_sha256=FIXTURE_SHA)
    assert again.model_dump_json() == small_run[0].model_dump_json()
