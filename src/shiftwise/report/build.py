"""Render the static site from the summary artefact. Pages only display numbers from the run."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from jinja2 import Environment, PackageLoader, StrictUndefined, select_autoescape

from shiftwise.brief import IDLE_UTILISATION, Metric
from shiftwise.kpis import definitions
from shiftwise.pipeline import Summary

# Okabe-Ito pair, checked with a CVD palette validator; orange is under 3:1 on white,
# so every series also has a direct label and a table view
SERIES = {"City Hotel": "#0072B2", "Resort Hotel": "#E69F00"}
# one-hue sequential ramp, light to dark, for heatmaps
RAMP = (
    "#cce3fd", "#b6d5f8", "#9dc8f7", "#84b9f3", "#6aabf1", "#519ced", "#338ced",
    "#257de0", "#2370cd", "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e",
)  # fmt: skip
DARK_FROM = 7  # ramp index from which cell text turns white
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
REPO = "https://github.com/tryapitsynandrey-web/hospitality-capacity-planner"
TILE_KEYS = ("occupancy", "revpar", "turn_away_rate", "utilisation")


def pct(x: float | None, digits: int = 0) -> str:
    return "n/a" if x is None else f"{x * 100:.{digits}f}%"


def eur(x: float | None) -> str:
    return "n/a" if x is None else f"€{x:,.0f}"


def num(x: float | None, digits: int = 2) -> str:
    return "n/a" if x is None else f"{x:,.{digits}f}"


def fmt_metric(m: Metric, which: str = "current") -> str:
    v = m.current if which == "current" else m.previous
    return {"pct": pct(v, 1), "eur": eur(v), "count": f"{v:,.0f}"}[m.unit]


def delta(m: Metric) -> str:
    """Percentage points for rates, relative change for money and counts."""
    if m.unit == "pct":
        return f"{(m.current - m.previous) * 100:+.1f} pts"
    if m.previous == 0:
        return "n/a"
    return f"{(m.current - m.previous) / m.previous:+.0%}"


@dataclass(frozen=True)
class Cell:
    x: float
    y: float
    fill: str
    ink: str
    label: str
    tip: str


def heatmap(table: list[dict[str, Any]], value: str, tip: str) -> tuple[list[Cell], float]:
    """Weekday x hour cells; the colour scale runs from 0 to the largest value."""
    top = max((float(r[value] or 0) for r in table), default=0.0) or 1.0
    cells: list[Cell] = []
    for r in table:
        v = float(r[value] or 0)
        i = min(len(RAMP) - 1, int(v / top * (len(RAMP) - 1) + 0.5))
        d, h = int(r["weekday"]) - 1, int(r["hour"])
        cells.append(
            Cell(
                x=(h - 9) * 56,
                y=d * 34,
                fill=RAMP[i],
                ink="#ffffff" if i >= DARK_FROM else "#0f172a",
                label=f"{v * 100:.0f}",
                tip=f"{DAYS[d]} {h:02d}:00 · {tip.format(**r)}",
            )
        )
    return cells, top


@dataclass(frozen=True)
class Line:
    name: str
    colour: str
    points: list[tuple[float, float, str]]  # x, y, tooltip
    label_y: float = 0.0

    @property
    def path(self) -> str:
        return " ".join(f"{'L' if i else 'M'}{x},{y}" for i, (x, y, _) in enumerate(self.points))


def occupancy_lines(
    rows: list[dict[str, Any]], width: float = 840, height: float = 220
) -> tuple[list[Line], list[tuple[float, str]]]:
    months = sorted({str(r["month"]) for r in rows})
    step = width / max(1, len(months) - 1)
    x_of = {m: round(i * step, 1) for i, m in enumerate(months)}
    lines = [
        Line(
            name=hotel,
            colour=colour,
            points=[
                (
                    x_of[str(r["month"])],
                    round(height - float(r["occupancy"]) * height, 1),
                    f"{hotel}, {str(r['month'])[:7]}: {pct(float(r['occupancy']))}",
                )
                for r in rows
                if r["hotel"] == hotel
            ],
        )
        for hotel, colour in SERIES.items()
    ]
    ticks = [(x_of[m], m[:7]) for m in months if m.endswith("-01-01") or m == months[0]]
    # end labels sit at the last point, pushed apart when the lines finish close together
    ends = sorted((ln.points[-1][1], i) for i, ln in enumerate(lines) if ln.points)
    placed: dict[int, float] = {}
    for y, i in ends:
        floor = max(placed.values(), default=-1e9) + 16
        placed[i] = max(y, floor)
    lines = [replace(ln, label_y=placed.get(i, 0.0)) for i, ln in enumerate(lines)]
    return lines, ticks


@dataclass(frozen=True)
class Bar:
    width: float
    colour: str
    hotel: str
    label: str
    tip: str


def lead_bars(rows: list[dict[str, Any]], width: float = 100) -> list[tuple[str, list[Bar]]]:
    """Cancellation rate per lead-time band, one bar per hotel; widths in percent."""
    bands: dict[str, list[Bar]] = {}
    for r in sorted(rows, key=lambda r: (int(r["band_start"]), str(r["hotel"]))):
        rate = float(r["cancellation_rate"])
        hotel = str(r["hotel"])
        bands.setdefault(str(r["lead_band"]), []).append(
            Bar(
                width=round(rate * width, 1),
                colour=SERIES[hotel],
                hotel=hotel,
                label=pct(rate),
                tip=f"{hotel}, booked {r['lead_band']} ahead: {pct(rate, 1)} of "
                f"{int(r['bookings']):,} cancelled",
            )
        )
    return list(bands.items())


@dataclass(frozen=True)
class HeatStory:
    idle_cut: float
    idle: list[str]  # hours under the idle cut, utilisation summed over the week
    hot: list[str]  # weekday-hour cells with the highest turn-away rate, last hour excluded
    last_hour: str
    last_hour_rate: float


def heat_story(util: list[dict[str, Any]], away: list[dict[str, Any]]) -> HeatStory:
    by_hour: dict[int, list[int]] = {}
    for r in util:
        acc = by_hour.setdefault(int(r["hour"]), [0, 0])
        acc[0] += int(r["booked_minutes"])
        acc[1] += int(r["rostered_minutes"])
    idle = [
        f"{h:02d}:00 ({pct(b / m)})"
        for h, (b, m) in sorted(by_hour.items())
        if m and b / m < IDLE_UTILISATION
    ]
    # in the last opening hour a guest cannot wait: the treatment must end by closing time
    last = max(int(r["hour"]) for r in away)
    tail = [r for r in away if int(r["hour"]) == last]
    live = sum(int(r["live_requests"]) for r in tail)
    top = sorted(
        (r for r in away if int(r["hour"]) != last),
        key=lambda r: -float(r["turn_away_rate"] or 0),
    )[:3]
    hot = [
        f"{DAYS[int(r['weekday']) - 1]} {int(r['hour']):02d}:00 ({pct(float(r['turn_away_rate']))})"
        for r in top
    ]
    rate = sum(int(r["turned_away_requests"]) for r in tail) / live if live else 0.0
    return HeatStory(IDLE_UTILISATION, idle, hot, f"{last:02d}:00", rate)


def _env() -> Environment:
    env = Environment(
        loader=PackageLoader("shiftwise.report", "templates"),
        autoescape=select_autoescape(["html", "j2"]),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters.update(pct=pct, eur=eur, num=num, metric=fmt_metric, delta=delta)
    return env


def _script_json(data: Any) -> str:
    # "<" escaped so the payload cannot close its <script> element
    return json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")


def render_index(s: Summary) -> str:
    util_cells, util_top = heatmap(
        s.kpis["spa_utilisation"],
        "utilisation",
        "{booked_minutes:,} of {rostered_minutes:,} rostered minutes booked",
    )
    away_cells, away_top = heatmap(
        s.kpis["spa_turn_away_rate"],
        "turn_away_rate",
        "{turned_away_requests:,} of {live_requests:,} live requests turned away",
    )
    lines, ticks = occupancy_lines(s.kpis["occupancy"])
    return (
        _env()
        .get_template("index.html.j2")
        .render(
            s=s,
            days=DAYS,
            repo=REPO,
            series=SERIES,
            tiles=[m for m in s.brief.metrics if m.key in TILE_KEYS],
            util_cells=util_cells,
            util_top=util_top,
            away_cells=away_cells,
            away_top=away_top,
            lines=lines,
            ticks=ticks,
            lead=lead_bars(s.kpis["cancellation_by_lead_time"]),
            story=heat_story(s.kpis["spa_utilisation"], s.kpis["spa_turn_away_rate"]),
            kpi_defs={d.name: d for d in definitions()},
            grid_json=_script_json(s.grid.model_dump()),
        )
    )


def render_brief(s: Summary) -> str:
    return _env().get_template("brief.html.j2").render(s=s, b=s.brief)


def build_site(summary: Summary, out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    pages = {
        out / "index.html": render_index(summary),
        out / "brief.html": render_brief(summary),
    }
    for path, html in pages.items():
        path.write_text(html, encoding="utf-8")
    return list(pages)
