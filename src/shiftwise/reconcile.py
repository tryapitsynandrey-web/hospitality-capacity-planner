"""Reconciliation between the booking and roster exports, scored against the planted issues.

The planted checks prove that these checks find the issues the generator injected, and only
those: a gap with no bookings on it, for example, cannot be seen from the exports at all.
"""

from __future__ import annotations

from typing import Literal

import duckdb
from pydantic import BaseModel, ConfigDict

from shiftwise.etl import rows
from shiftwise.synth.spa import Manifest


class DQCheck(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    source: Literal["synthetic", "real"]
    description: str
    flagged: int
    planted: int | None = None
    caught: int | None = None
    examples: list[str] = []

    @property
    def recall(self) -> float | None:
        return None if not self.planted else (self.caught or 0) / self.planted


DUPLICATES = """
SELECT booking_id FROM (SELECT * EXCLUDE (_file) FROM bronze_spa_bookings) t
GROUP BY booking_id
HAVING count(*) > count(DISTINCT t)
ORDER BY booking_id
"""
CORRECTIONS = """
SELECT booking_id FROM bronze_spa_bookings
GROUP BY booking_id
HAVING count(DISTINCT status) > 1
ORDER BY booking_id
"""
UNROSTERED = """
SELECT DISTINCT CAST(b.start AS DATE) AS date, b.therapist_id
FROM silver_spa_bookings b
WHERE b.status IN ('attended', 'no_show')
  AND NOT EXISTS (
      SELECT 1 FROM silver_roster r
      WHERE r.therapist_id = b.therapist_id
        AND b.start >= r.shift_start
        AND b.start + to_minutes(b.duration_min) <= r.shift_end
  )
ORDER BY date, b.therapist_id
"""
HOTEL_FLAG_MISMATCH = """
SELECT booking_key FROM silver_hotel_bookings
WHERE is_canceled <> (status IN ('Canceled', 'No-Show'))
ORDER BY booking_key
"""
HOTEL_ZERO_NIGHT_STAYS = """
SELECT booking_key FROM silver_hotel_bookings
WHERE status = 'Check-Out' AND nights = 0
ORDER BY booking_key
"""
HOTEL_EMPTY_BOOKINGS = """
SELECT booking_key FROM silver_hotel_bookings
WHERE guests = 0
ORDER BY booking_key
"""


def _ids(con: duckdb.DuckDBPyConnection, query: str) -> list[str]:
    return [str(next(iter(r.values()))) for r in rows(con, query)]


def _scored(name: str, description: str, found: set[str], planted: set[str]) -> DQCheck:
    return DQCheck(
        name=name,
        source="synthetic",
        description=description,
        flagged=len(found),
        planted=len(planted),
        caught=len(found & planted),
        examples=sorted(planted - found)[:5] or sorted(found)[:3],
    )


def reconcile(con: duckdb.DuckDBPyConnection, manifest: Manifest) -> list[DQCheck]:
    unrostered = {f"{r['date'].isoformat()} {r['therapist_id']}" for r in rows(con, UNROSTERED)}
    checks = [
        _scored(
            "duplicate export rows",
            "The same booking row appears more than once in the bronze exports.",
            set(_ids(con, DUPLICATES)),
            {str(i) for i in manifest.duplicate_ids},
        ),
        _scored(
            "late corrections",
            "A booking was re-exported later with a different status; silver keeps the latest.",
            set(_ids(con, CORRECTIONS)),
            {str(i) for i in manifest.corrected_ids},
        ),
        _scored(
            "treatments outside the roster",
            "A therapist delivered a treatment on a day or time with no rostered shift. "
            "Utilisation divides by rostered minutes, so each missing shift makes it read "
            "slightly high.",
            unrostered,
            {f"{d} {t}" for d, t in manifest.roster_gaps},
        ),
    ]
    for name, description, query in (
        (
            "cancel flag vs status",
            "is_canceled disagrees with reservation_status (Canceled / No-Show).",
            HOTEL_FLAG_MISMATCH,
        ),
        (
            "checked-out stays with zero nights",
            "Day-use or data-entry rows; they add no room-nights.",
            HOTEL_ZERO_NIGHT_STAYS,
        ),
        (
            "bookings with zero guests",
            "No adults, children or babies recorded.",
            HOTEL_EMPTY_BOOKINGS,
        ),
    ):
        found = _ids(con, query)
        checks.append(
            DQCheck(
                name=name,
                source="real",
                description=description,
                flagged=len(found),
                examples=found[:3],
            )
        )
    return checks
