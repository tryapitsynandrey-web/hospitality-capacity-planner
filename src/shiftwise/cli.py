"""Command line: fetch, run, report, readme, dictionary, demo."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from shiftwise.data import DataIntegrityError, MissingDataError, fetch
from shiftwise.etl import ExportChangedError
from shiftwise.kpis import dictionary_markdown
from shiftwise.pipeline import read_summary, run, write_summary
from shiftwise.report.build import build_site
from shiftwise.report.readme import update_readme
from shiftwise.synth.spa import SpaConfig

app = typer.Typer(add_completion=False, no_args_is_help=True)

CacheDir = Annotated[Path, typer.Option(help="Where the hotel bookings CSV is cached.")]
WorkDir = Annotated[Path, typer.Option(help="DuckDB file and generated spa exports.")]
SummaryPath = Annotated[Path, typer.Option(help="The summary artefact.")]

DEFAULT_CACHE = Path("data/cache")
DEFAULT_WORK = Path("data/run")
DEFAULT_SUMMARY = Path("artefacts/summary.json")
DEFAULT_SITE = Path("site")
DEFAULT_DICTIONARY = Path("docs/kpi-dictionary.md")


def _fail(message: str) -> typer.Exit:
    typer.echo(f"error: {message}", err=True)
    return typer.Exit(2)


@app.command("fetch")
def fetch_cmd(cache_dir: CacheDir = DEFAULT_CACHE) -> None:
    """Download the pinned Hotel Booking Demand CSV and check its sha256."""
    try:
        typer.echo(f"ok  {fetch(cache_dir)}")
    except (DataIntegrityError, OSError) as exc:
        raise _fail(str(exc)) from None


@app.command("run")
def run_cmd(
    cache_dir: CacheDir = DEFAULT_CACHE,
    work_dir: WorkDir = DEFAULT_WORK,
    summary: SummaryPath = DEFAULT_SUMMARY,
    seed: int = 7,
) -> None:
    """Build the warehouse, generate the spa exports, reconcile, compute KPIs and scenarios."""
    try:
        result = run(cache_dir, work_dir, SpaConfig(seed=seed))
    except (MissingDataError, DataIntegrityError, ExportChangedError, ValueError) as exc:
        raise _fail(str(exc)) from None
    write_summary(result, summary)
    typer.echo(f"wrote {summary} and {work_dir}/")


@app.command("report")
def report_cmd(
    summary: SummaryPath = DEFAULT_SUMMARY,
    site: Annotated[Path, typer.Option(help="Output folder for the static pages.")] = DEFAULT_SITE,
) -> None:
    """Render the static site from the saved summary only."""
    if not summary.is_file():
        raise _fail(f"{summary} not found; run `shiftwise run` first")
    try:
        loaded = read_summary(summary)
    except (OSError, ValueError) as exc:
        raise _fail(f"{summary} is not a valid summary: {exc}") from None
    for page in build_site(loaded, site):
        typer.echo(f"wrote {page}")


@app.command("readme")
def readme_cmd(summary: SummaryPath = DEFAULT_SUMMARY, readme: Path = Path("README.md")) -> None:
    """Rewrite the README results block from the summary."""
    if not summary.is_file():
        raise _fail(f"{summary} not found; run `shiftwise run` first")
    try:
        update_readme(readme, read_summary(summary))
    except ValueError as exc:
        raise _fail(str(exc)) from None
    typer.echo(f"updated {readme}")


@app.command("dictionary")
def dictionary_cmd(
    out: Path = DEFAULT_DICTIONARY,
    check: Annotated[bool, typer.Option(help="Fail if the file is out of date.")] = False,
) -> None:
    """Write the KPI dictionary from the SQL headers, or check it is current."""
    text = dictionary_markdown()
    if check:
        if not out.is_file() or out.read_text(encoding="utf-8") != text:
            raise _fail(f"{out} is out of date; run `shiftwise dictionary`")
        typer.echo(f"ok  {out}")
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    typer.echo(f"wrote {out}")


@app.command("demo")
def demo_cmd(cache_dir: CacheDir = DEFAULT_CACHE) -> None:
    """fetch + run + report with defaults."""
    fetch_cmd(cache_dir)
    run_cmd(cache_dir)
    report_cmd()
