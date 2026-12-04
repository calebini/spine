"""Shared scheduler-cycle facts. Importing these does not load a command adapter."""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass(frozen=True)
class SchedulingCycleResult:
    items_scanned: int
    items_repaired: int
    failures: tuple[dict[str, object], ...]


def scheduler_actor(connection: sqlite3.Connection) -> str | None:
    row = connection.execute(
        "SELECT subject_id FROM subjects WHERE status = 'active' ORDER BY subject_kind = 'agent' DESC, subject_id LIMIT 1"
    ).fetchone()
    return None if row is None else str(row["subject_id"])


def utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def utc_text(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
