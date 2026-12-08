"""KPI layer: one SQL file per KPI, and a dictionary generated from their headers."""

from __future__ import annotations

from dataclasses import dataclass
from importlib import resources
from typing import Any

import duckdb

from shiftwise.etl import rows

FIELDS = ("kpi", "definition", "numerator", "denominator", "grain", "source")


@dataclass(frozen=True)
class KpiDef:
    name: str
    kpi: str
    definition: str
    numerator: str
    denominator: str
    grain: str
    source: str


def _parse(name: str, text: str) -> KpiDef:
    meta: dict[str, str] = {}
    for line in text.splitlines():
        if not line.startswith("-- "):
            break
        key, _, value = line[3:].partition(":")
        meta[key.strip()] = value.strip()
    missing = [f for f in FIELDS if not meta.get(f)]
    if missing:
        raise ValueError(f"metrics/{name}.sql header is missing: {', '.join(missing)}")
    return KpiDef(name=name, **{f: meta[f] for f in FIELDS})


def _files() -> dict[str, str]:
    root = resources.files("shiftwise.metrics")
    return {
        p.name.removesuffix(".sql"): p.read_text("utf-8")
        for p in sorted(root.iterdir(), key=lambda p: p.name)
        if p.name.endswith(".sql")
    }


def definitions() -> list[KpiDef]:
    return [_parse(name, text) for name, text in _files().items()]


def run_all(con: duckdb.DuckDBPyConnection) -> dict[str, list[dict[str, Any]]]:
    return {name: rows(con, text) for name, text in _files().items()}


def dictionary_markdown() -> str:
    lines = [
        "# KPI dictionary",
        "",
        "Generated from the headers of `src/shiftwise/metrics/*.sql` by `shiftwise dictionary`."
        " Do not edit by hand; CI fails if this file is out of date.",
        "",
    ]
    for d in definitions():
        lines += [
            f"## {d.kpi}",
            "",
            f"{d.definition}",
            "",
            f"- **Numerator:** {d.numerator}",
            f"- **Denominator:** {d.denominator}",
            f"- **Grain:** {d.grain}",
            f"- **Source:** {d.source}",
            f"- **SQL:** [`metrics/{d.name}.sql`](../src/shiftwise/metrics/{d.name}.sql)",
            "",
        ]
    return "\n".join(lines)
