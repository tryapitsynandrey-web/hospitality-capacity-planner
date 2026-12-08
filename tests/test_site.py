"""Static site, README block and CLI: pages render only numbers that are in the summary."""

from __future__ import annotations

import json
import re
from pathlib import Path

from typer.testing import CliRunner

from shiftwise.cli import app
from shiftwise.pipeline import Summary, write_summary
from shiftwise.report.build import build_site, delta, fmt_metric, heat_story, pct
from shiftwise.report.readme import END, START, update_readme

runner = CliRunner()


def test_site_renders_the_summary_numbers(small_run: tuple[Summary, Path], tmp_path: Path) -> None:
    s = small_run[0]
    pages = build_site(s, tmp_path)
    assert [p.name for p in pages] == ["index.html", "brief.html"]
    index = (tmp_path / "index.html").read_text(encoding="utf-8")
    brief = (tmp_path / "brief.html").read_text(encoding="utf-8")
    for m in s.brief.metrics:
        assert fmt_metric(m) in brief
        assert delta(m) in brief
    for r in s.scenarios:
        assert r.name in index
        assert pct(r.service_level) in index
    for line in s.brief.narrative:
        assert line.replace("'", "&#39;") in brief
    assert "synthetic and seeded" in index


def test_explorer_payload_is_the_precomputed_grid(
    small_run: tuple[Summary, Path], tmp_path: Path
) -> None:
    build_site(small_run[0], tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    match = re.search(r'<script type="application/json" id="grid-data">(.*?)</script>', html)
    assert match is not None
    assert json.loads(match.group(1)) == small_run[0].grid.model_dump()


def test_heat_story_keeps_closing_time_apart() -> None:
    util = [
        {"weekday": 1, "hour": h, "booked_minutes": b, "rostered_minutes": 120}
        for h, b in [(9, 12), (10, 100), (20, 90)]
    ]
    away = [
        {"weekday": 6, "hour": h, "turn_away_rate": n / 10, "live_requests": 10,
         "turned_away_requests": n}
        for h, n in [(17, 3), (20, 9)]
    ]  # fmt: skip
    story = heat_story(util, away)
    assert story.idle == ["09:00 (10%)"]
    assert story.hot == ["Sat 17:00 (30%)"]
    assert (story.last_hour, story.last_hour_rate) == ("20:00", 0.9)


def test_readme_block_is_replaced_and_the_rest_kept(
    small_run: tuple[Summary, Path], tmp_path: Path
) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(f"# Title\n\n{START}\nold\n{END}\n\nTail.\n", encoding="utf-8")
    update_readme(readme, small_run[0])
    text = readme.read_text(encoding="utf-8")
    assert text.startswith("# Title") and text.endswith("Tail.\n")
    assert "old" not in text
    assert "| Baseline |" in text


def test_cli_report_and_readme_need_a_summary(tmp_path: Path) -> None:
    missing = tmp_path / "nope.json"
    for cmd in (["report", "--summary", str(missing)], ["readme", "--summary", str(missing)]):
        result = runner.invoke(app, cmd)
        assert result.exit_code == 2
        assert "run `shiftwise run` first" in result.output


def test_cli_report_rejects_a_broken_summary(tmp_path: Path) -> None:
    bad = tmp_path / "summary.json"
    bad.write_text('{"manifest": 1}', encoding="utf-8")
    result = runner.invoke(app, ["report", "--summary", str(bad), "--site", str(tmp_path / "s")])
    assert result.exit_code == 2
    assert "is not a valid summary" in result.output


def test_cli_report_writes_pages(small_run: tuple[Summary, Path], tmp_path: Path) -> None:
    summary = tmp_path / "summary.json"
    write_summary(small_run[0], summary)
    result = runner.invoke(
        app, ["report", "--summary", str(summary), "--site", str(tmp_path / "s")]
    )
    assert result.exit_code == 0, result.output
    assert (tmp_path / "s" / "brief.html").is_file()


def test_cli_dictionary_check_catches_drift(tmp_path: Path) -> None:
    out = tmp_path / "kpi.md"
    assert runner.invoke(app, ["dictionary", "--out", str(out)]).exit_code == 0
    assert runner.invoke(app, ["dictionary", "--out", str(out), "--check"]).exit_code == 0
    out.write_text("edited by hand\n", encoding="utf-8")
    result = runner.invoke(app, ["dictionary", "--out", str(out), "--check"])
    assert result.exit_code == 2
    assert "out of date" in result.output


def test_cli_run_without_data_fails_cleanly(tmp_path: Path) -> None:
    result = runner.invoke(
        app, ["run", "--cache-dir", str(tmp_path), "--work-dir", str(tmp_path / "w")]
    )
    assert result.exit_code == 2
    assert "shiftwise fetch" in result.output
