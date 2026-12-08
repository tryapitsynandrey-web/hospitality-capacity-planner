"""Seeded synthetic spa layer: bookings and rosters driven by real hotel occupancy.

Every hour-of-day figure in this project comes from here; the hotel data has dates only.
The generator writes weekly export files, as a booking system would, and plants known
data-quality issues so the reconciliation checks can be scored against a manifest.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl

OPEN_HOUR, CLOSE_HOUR = 9, 21
TURNOVER_MIN = 10  # room reset between treatments
MAX_WAIT_MIN = 60  # a guest offered a start more than an hour late goes elsewhere


@dataclass(frozen=True)
class Service:
    name: str
    minutes: int
    share: float
    price_cents: int


SERVICES = (
    Service("massage", 60, 0.45, 9_000),
    Service("facial", 50, 0.25, 7_500),
    Service("body_wrap", 80, 0.15, 11_000),
    Service("express", 30, 0.15, 4_500),
)
# relative demand by opening hour (09..20) and by weekday (Mon..Sun)
HOUR_PROFILE = (0.5, 0.8, 1.0, 0.8, 0.7, 0.9, 1.1, 1.3, 1.4, 1.2, 0.9, 0.5)
WEEKDAY_PROFILE = (0.8, 0.8, 0.85, 0.9, 1.0, 1.35, 1.25)


@dataclass(frozen=True)
class Shift:
    name: str
    start_hour: int
    end_hour: int


EARLY, LATE = Shift("early", 9, 17), Shift("late", 13, 21)
# therapists on (early, late) shifts per weekday, Mon..Sun
BASELINE_ROSTER: tuple[tuple[int, int], ...] = (
    (2, 2),
    (2, 2),
    (2, 2),
    (2, 2),
    (2, 3),
    (3, 3),
    (3, 2),
)
THERAPISTS = tuple(f"T{i:02d}" for i in range(1, 11))


@dataclass(frozen=True)
class SpaConfig:
    seed: int = 7
    requests_per_guest_day: float = 0.07
    cancel_p: float = 0.08
    no_show_p: float = 0.04
    duplicate_p: float = 0.005
    correction_p: float = 0.01
    roster_gaps: int = 12
    roster: tuple[tuple[int, int], ...] = BASELINE_ROSTER


@dataclass
class Manifest:
    """What the generator planted; reconciliation is scored against this."""

    seed: int
    duplicate_ids: list[int] = field(default_factory=list[int])
    corrected_ids: list[int] = field(default_factory=list[int])
    roster_gaps: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])

    def write(self, path: Path) -> None:
        path.write_text(json.dumps(asdict(self), indent=1), encoding="utf-8")

    @classmethod
    def read(cls, path: Path) -> Manifest:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            seed=int(raw["seed"]),
            duplicate_ids=[int(i) for i in raw["duplicate_ids"]],
            corrected_ids=[int(i) for i in raw["corrected_ids"]],
            roster_gaps=[(str(d), str(t)) for d, t in raw["roster_gaps"]],
        )


def week_key(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}w{week:02d}"


def roster_for(day: date, roster: tuple[tuple[int, int], ...]) -> list[tuple[str, Shift]]:
    early, late = roster[day.weekday()]
    offset = day.toordinal() % len(THERAPISTS)  # rotate who works which day
    people = [THERAPISTS[(offset + i) % len(THERAPISTS)] for i in range(early + late)]
    return [(p, EARLY if i < early else LATE) for i, p in enumerate(people)]


def _simulate_day(
    day: date, guests: int, rng: np.random.Generator, config: SpaConfig, next_id: int
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    midnight = datetime(day.year, day.month, day.day)
    shifts = roster_for(day, config.roster)
    roster: list[dict[str, object]] = [
        {
            "date": day,
            "therapist_id": person,
            "shift_start": midnight + timedelta(hours=s.start_hour),
            "shift_end": midnight + timedelta(hours=s.end_hour),
        }
        for person, s in shifts
    ]
    free_at = {person: s.start_hour * 60 for person, s in shifts}
    ends = {person: s.end_hour * 60 for person, s in shifts}
    base = guests * config.requests_per_guest_day * WEEKDAY_PROFILE[day.weekday()]
    weights = np.array(HOUR_PROFILE) / sum(HOUR_PROFILE)
    minutes: list[int] = []
    for h, w in enumerate(weights):
        n = int(rng.poisson(base * float(w)))
        start = (OPEN_HOUR + h) * 60
        minutes.extend(int(m) for m in rng.integers(start, start + 60, n))
    shares = np.array([s.share for s in SERVICES])
    shares = shares / shares.sum()
    requests: list[tuple[int, Service, float, float, float]] = []
    for want in minutes:
        service = SERVICES[int(rng.choice(len(SERVICES), p=shares))]
        # the booking system offers no start that would run past closing time, so a late
        # request becomes a request for the last slot that fits
        want = min(want, CLOSE_HOUR * 60 - service.minutes)
        lead_h = min(float(rng.exponential(20.0)), 240.0)
        requests.append((want, service, lead_h, float(rng.random()), float(rng.random())))
    # first come, first served in order of the requested start
    requests.sort(key=lambda r: r[0])
    bookings: list[dict[str, object]] = []
    for want, service, lead_h, u_cancel, u_no_show in requests:
        requested = midnight + timedelta(minutes=want)
        created = requested - timedelta(minutes=round(lead_h * 60))
        start_min: int | None = None
        therapist: str | None = None
        if u_cancel < config.cancel_p:
            status = "cancelled"
        else:
            options = [
                (max(want, free_at[p]), p)
                for p in free_at
                if max(want, free_at[p]) + service.minutes <= ends[p]
            ]
            best = min(options, default=None)
            if best is None or best[0] - want > MAX_WAIT_MIN:
                status = "turned_away"
            else:
                start_min, therapist = best
                free_at[therapist] = start_min + service.minutes + TURNOVER_MIN
                status = "no_show" if u_no_show < config.no_show_p else "attended"
        bookings.append(
            {
                "booking_id": next_id + len(bookings),
                "created_at": created,
                "service": service.name,
                "duration_min": service.minutes,
                "price_cents": service.price_cents,
                "requested_start": requested,
                "start": None if start_min is None else midnight + timedelta(minutes=start_min),
                "therapist_id": therapist,
                "status": status,
                "updated_at": created,
            }
        )
    return bookings, roster


BOOKING_SCHEMA: dict[str, type[pl.DataType] | pl.DataType] = {
    "booking_id": pl.Int64,
    "created_at": pl.Datetime("us"),
    "service": pl.String,
    "duration_min": pl.Int32,
    "price_cents": pl.Int32,
    "requested_start": pl.Datetime("us"),
    "start": pl.Datetime("us"),
    "therapist_id": pl.String,
    "status": pl.String,
    "updated_at": pl.Datetime("us"),
}
ROSTER_SCHEMA: dict[str, type[pl.DataType] | pl.DataType] = {
    "date": pl.Date,
    "therapist_id": pl.String,
    "shift_start": pl.Datetime("us"),
    "shift_end": pl.Datetime("us"),
}


def generate(guests: pl.DataFrame, out_dir: Path, config: SpaConfig | None = None) -> Manifest:
    """Write weekly booking and roster exports for every day in ``guests`` (date, guests)."""
    config = config or SpaConfig()
    if guests.is_empty():
        raise ValueError("no guest days to generate spa demand from")
    rng = np.random.default_rng(config.seed)
    bookings: list[dict[str, object]] = []
    roster: list[dict[str, object]] = []
    for day, n in guests.sort("date").select("date", "guests").iter_rows():
        b, r = _simulate_day(day, int(n), rng, config, next_id=len(bookings) + 1)
        bookings.extend(b)
        roster.extend(r)
    book = pl.DataFrame(bookings, schema=BOOKING_SCHEMA)
    book = book.with_columns(
        week=pl.Series([week_key(d) for d in book["requested_start"].dt.date()])
    )
    rost = pl.DataFrame(roster, schema=ROSTER_SCHEMA)
    rost = rost.with_columns(week=pl.Series([week_key(d) for d in rost["date"]]))
    manifest = Manifest(seed=config.seed)
    book, rost = _inject(book, rost, rng, config, manifest)
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.csv"):
        old.unlink()
    for (week,), part in book.group_by("week", maintain_order=True):
        part.drop("week").write_csv(out_dir / f"spa_bookings_{week}.csv")
    for (week,), part in rost.group_by("week", maintain_order=True):
        part.drop("week").write_csv(out_dir / f"roster_{week}.csv")
    manifest.write(out_dir / "manifest.json")
    return manifest


def _inject(
    book: pl.DataFrame,
    rost: pl.DataFrame,
    rng: np.random.Generator,
    config: SpaConfig,
    manifest: Manifest,
) -> tuple[pl.DataFrame, pl.DataFrame]:
    weeks = sorted(set(book["week"].to_list()))
    next_week = dict(zip(weeks, weeks[1:], strict=False))
    served = book.filter(pl.col("status").is_in(["attended", "no_show"]))

    # duplicates: the same row exported twice in its own batch
    dup = book.filter(pl.Series(rng.random(book.height) < config.duplicate_p))
    manifest.duplicate_ids = sorted(dup["booking_id"].to_list())

    # late corrections: a served booking re-exported a week later with the other status
    late = served.filter(
        pl.Series(rng.random(served.height) < config.correction_p)
        & pl.col("week").is_in(list(next_week))
    )
    fixes = late.with_columns(
        status=pl.when(pl.col("status") == "attended")
        .then(pl.lit("no_show"))
        .otherwise(pl.lit("attended")),
        updated_at=pl.col("requested_start") + pl.duration(days=3),
        week=pl.col("week").replace_strict(next_week),
    )
    manifest.corrected_ids = sorted(fixes["booking_id"].to_list())

    # roster gaps: a worked shift missing from the roster export
    worked = served.select(pl.col("start").dt.date().alias("date"), "therapist_id").unique()
    worked = worked.sort("date", "therapist_id")
    pick = rng.choice(worked.height, size=min(config.roster_gaps, worked.height), replace=False)
    gaps = worked[sorted(int(i) for i in pick)]
    manifest.roster_gaps = [(d.isoformat(), t) for d, t in gaps.iter_rows()]
    rost = rost.join(gaps, on=["date", "therapist_id"], how="anti")

    book = pl.concat([book, dup, fixes]).sort("week", "booking_id", "updated_at")
    return book, rost
