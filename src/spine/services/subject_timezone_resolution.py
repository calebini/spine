"""Internal subject-local conversions. Call only in an authorized ledger snapshot."""

import json
import sqlite3
from bisect import bisect_right
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from spine import timezones
from spine.core.errors import SpineValidationError
from spine.core.schedule import local_instant_candidates
from spine.core.subject_timezone_contracts import validate
from spine.ledger import subject_timezone_reads as reads

PeriodKey = tuple[str, int]


@dataclass(frozen=True)
class Resolution:
    """Private inputs for scheduling evidence. Only resolved is a releasable conversion."""

    revision: int
    resolved: dict[str, str]
    target_period: PeriodKey | None
    reference_conversion: dict[str, str] | None
    reference_period: PeriodKey | None


class _Unavailable(Exception):
    """No usable conversion; distinguish this from corrupt storage or exhausted budgets."""


class _Selection:
    """Pin one requested release and a coherent provider across all candidates and both legs."""

    def __init__(self, version: str | None = None) -> None:
        self.version = version
        self._provider: tuple[str, str, str] | None = None
        self._zones: dict[str, ZoneInfo] = {}

    def zone(self, name: str) -> ZoneInfo:
        if name not in self._zones:
            try:
                if self.version is None:
                    self.version = timezones.system_timezone_database_version()
                capture = timezones.resolve_timezone(name, self.version, private_candidate=True)
            except SpineValidationError:
                raise _Unavailable from None
            provider = (capture.provider, capture.version, capture.metadata_sha256)
            if self._provider is not None and provider != self._provider:
                raise _Unavailable
            self._provider = provider
            self._zones[name] = capture.zone
        return self._zones[name]

    def convert(self, name: str, instant: str) -> dict[str, str]:
        wall = datetime.fromisoformat(instant).astimezone(self.zone(name))
        offset = wall.utcoffset()
        if offset is None or self.version is None:
            raise _Unavailable
        result = {
            "local_date": wall.date().isoformat(),
            "local_time": wall.time().isoformat(),
            "utc_instant": instant,
            "timezone": name,
            "timezone_database_version": self.version,
            "offset_seconds": str(int(offset.total_seconds())),
        }
        try:
            validate("instant", result)
        except SpineValidationError as exc:
            if exc.code != "invalid_request":
                raise
            raise _Unavailable from None
        return result


@dataclass(frozen=True)
class _Period:
    key: PeriodKey
    start: str
    end: str
    zone: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "_Period":
        try:
            facts = json.loads(row["period_json"])
            validate("periodInput", facts)
            return cls((row["period_id"], row["revision"]), row["start_utc"], row["end_utc"], facts["timezone"])
        except (ValueError, KeyError, TypeError):
            raise reads.inconsistent() from None
        except SpineValidationError as exc:
            if exc.code != "invalid_request":
                raise
            raise reads.inconsistent() from None


def _at(
    db: sqlite3.Connection, subject: str, home: str | None, instant: str, selection: _Selection
) -> tuple[dict[str, str], PeriodKey | None]:
    row = reads.point(db, subject, instant)
    if row is not None:
        period = _Period.from_row(row)
        return selection.convert(period.zone, instant), period.key
    if home is None:
        raise _Unavailable
    return selection.convert(home, instant), None


def display_instant(db: sqlite3.Connection, subject_id: str, instant_utc: str) -> dict[str, str] | None:
    """Optional projection of a known canonical instant, never a new time anchor."""
    if not db.in_transaction:
        raise RuntimeError("Display requires a ledger snapshot.")
    _, home = reads.preference(db, subject_id)
    try:
        converted, _ = _at(db, subject_id, home, instant_utc, _Selection())
        return converted
    except (_Unavailable, OverflowError):
        return None


def _utc(value: datetime) -> str:
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def _target(
    db: sqlite3.Connection, subject: str, home: str | None, wall: datetime, selection: _Selection
) -> tuple[dict[str, str], PeriodKey | None]:
    # The window is a superset: every legal UTC offset has magnitude < one day.
    nominal = wall.replace(tzinfo=UTC)
    start, end = _utc(nominal - timedelta(days=1)), _utc(nominal + timedelta(days=1))
    periods = [_Period.from_row(r) for r in reads.candidate_periods(db, subject, start, end)]
    starts = [p.start for p in periods]
    candidates = {p.zone for p in periods}
    covered_to = start
    for p in periods:
        if p.start > covered_to:
            break
        covered_to = p.end
    if covered_to < end and home is not None:
        candidates.add(home)

    answer = None
    for name in sorted(candidates):
        mappings = local_instant_candidates(wall, selection.zone(name))
        for instant in mappings:
            value = _utc(instant)
            index = bisect_right(starts, value) - 1
            period = periods[index] if index >= 0 and value < periods[index].end else None
            if (period.zone if period else home) != name:
                continue
            # A fold is ambiguous even if only one of its two instants is in force.
            if len(mappings) > 1 or answer is not None:
                raise _Unavailable
            answer = (selection.convert(name, value), period.key if period else None)
    if answer is None:
        raise _Unavailable
    return answer


def resolve_basis(db: sqlite3.Connection, basis: dict[str, Any]) -> Resolution:
    """Resolve the seed only; caller owns admission, fresh disclosure and any later commit."""
    if not db.in_transaction:
        raise RuntimeError("Resolution requires a ledger snapshot.")
    validate("basis", basis)
    subject = basis["subject_id"]
    revision, home = reads.preference(db, subject)
    selection = _Selection(basis["timezone_database_version"].get("version"))
    expression = basis["expression"]
    reference, reference_period = None, None
    if expression["kind"] == "relative_day":
        try:
            reference, reference_period = _at(db, subject, home, expression["reference_utc"], selection)
        except (_Unavailable, OverflowError):
            raise SpineValidationError("date_required", "Please specify a calendar date.") from None
        day = reference["local_date"]
    else:
        day = expression["local_date"]
    try:
        wall = datetime.fromisoformat(day + "T" + expression["local_time"])
        if expression.get("day") == "tomorrow":
            wall += timedelta(days=1)
        converted, period = _target(db, subject, home, wall, selection)
    except (_Unavailable, OverflowError):
        raise SpineValidationError("time_unresolved", "Specify another time, an explicit zone or an exact instant.") from None
    return Resolution(revision, converted, period, reference, reference_period)
