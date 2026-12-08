"""Rewrite the README results block from the summary artefact."""

from __future__ import annotations

from pathlib import Path

from shiftwise.pipeline import Summary
from shiftwise.report.build import delta, fmt_metric, pct

START, END = "<!-- results:start -->", "<!-- results:end -->"


def results_markdown(s: Summary) -> str:
    b = s.brief
    base = next(r for r in s.scenarios if r.key == "baseline")
    caught = [c for c in s.data_quality if c.recall is not None]
    lines = [
        f"**Weekly brief**, {b.hotel} and spa, week of {b.week_start:%d %b %Y} "
        "(hotel figures real, spa synthetic):",
        "",
        "| Measure | This week | Week before | Change |",
        "|---|---|---|---|",
        *(
            f"| {m.label} | {fmt_metric(m)} | {fmt_metric(m, 'previous')} | {delta(m)} |"
            for m in b.metrics
        ),
        "",
        "**Staffing scenarios** (Erlang C per weekday and hour, target 80% of guests "
        "starting within 30 minutes):",
        "",
        "| Scenario | Therapist-hours | Started within 30 min | Hours meeting target "
        "| Overloaded hours |",
        "|---|---|---|---|---|",
        *(
            f"| {r.name} | {r.therapist_hours} | {pct(r.service_level)} | "
            f"{r.hours_meeting_target} / 84 | {r.overloaded_hours} |"
            for r in s.scenarios
        ),
        "",
        f"Baseline worst hour: {base.worst}. "
        f"Planted data problems caught: "
        + ", ".join(f"{c.name} {c.caught}/{c.planted}" for c in caught)
        + f". A rerun over the same {s.idempotence.files_loaded} export files loaded "
        f"{s.idempotence.files_loaded_on_rerun} and left the tables "
        f"{'unchanged' if s.idempotence.tables_unchanged else 'CHANGED'}.",
        "",
        f"Generated from `artefacts/summary.json` (seed {s.manifest.seed}, "
        f"{s.counts.hotel_bookings:,} hotel bookings, {s.counts.spa_requests:,} spa requests).",
    ]
    return "\n".join(lines)


def update_readme(readme: Path, summary: Summary) -> None:
    text = readme.read_text(encoding="utf-8")
    if START not in text or END not in text:
        raise ValueError(f"{readme} has no {START} ... {END} block")
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    readme.write_text(f"{head}{START}\n{results_markdown(summary)}\n{END}{tail}", encoding="utf-8")
