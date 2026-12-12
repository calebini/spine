"""Bounded preference seeks. Callers hold one ledger snapshot for the entire operation."""

import sqlite3

from spine.core.errors import SpineValidationError

_LIVE = "SELECT * FROM subject_timezone_periods WHERE subject_id=? AND status='live' AND "
_POINTER = ("revision", "status", "start_utc", "end_utc")


def inconsistent() -> SpineValidationError:
    return SpineValidationError("environment_failure:subject_timezone", "Inconsistent subject timezone storage.")


def preference(db: sqlite3.Connection, subject: str) -> tuple[int, str | None]:
    row = db.execute(
        "SELECT revision,home_timezone FROM subject_timezone_revisions WHERE subject_id=? ORDER BY revision DESC LIMIT 1",
        (subject,),
    ).fetchone()
    return (row["revision"], row["home_timezone"]) if row else (0, None)


def _latest(db: sqlite3.Connection, subject: str, period_id: str, pointer: sqlite3.Row | None) -> sqlite3.Row | None:
    history: sqlite3.Row | None = db.execute(
        "SELECT * FROM subject_timezone_period_revisions WHERE subject_id=? AND period_id=? ORDER BY revision DESC LIMIT 1",
        (subject, period_id),
    ).fetchone()
    if pointer is None and history is None:
        return None
    if pointer is None or history is None or any(pointer[k] != history[k] for k in _POINTER):
        raise inconsistent()
    return history


def current_period(db: sqlite3.Connection, subject: str, period_id: str) -> sqlite3.Row | None:
    pointer = db.execute(
        "SELECT * FROM subject_timezone_periods WHERE subject_id=? AND period_id=?",
        (subject, period_id),
    ).fetchone()
    return _latest(db, subject, period_id, pointer)


def _checked(db: sqlite3.Connection, row: sqlite3.Row) -> sqlite3.Row:
    history = _latest(db, row["subject_id"], row["period_id"], row)
    if history is None:
        raise inconsistent()
    return history


def point(db: sqlite3.Connection, subject: str, instant: str) -> sqlite3.Row | None:
    """Return a live period or a verified gap, never fall back past a stale pointer."""
    row = db.execute(_LIVE + "start_utc<=? ORDER BY start_utc DESC LIMIT 1", (subject, instant)).fetchone()
    if row is None:
        return None
    history = _checked(db, row)
    return history if instant < history["end_utc"] else None


def check_neighbors(
    db: sqlite3.Connection,
    subject: str,
    start: str,
    end: str,
    *,
    replacing: str | None,
) -> None:
    for seek in ("start_utc<? ORDER BY start_utc DESC", "start_utc>=? ORDER BY start_utc"):
        for row in db.execute(_LIVE + seek + " LIMIT ?", (subject, start, 2 if replacing else 1)):
            history = _checked(db, row)
            if history["period_id"] == replacing:
                continue
            if history["start_utc"] < end and start < history["end_utc"]:
                raise SpineValidationError("period_conflict", "Conflicting timezone period.")
            break


def intersecting(
    db: sqlite3.Connection,
    subject: str,
    start: str,
    end: str,
    *,
    limit: int,
    after: str | None = None,
) -> tuple[list[sqlite3.Row], bool]:
    """Seek one predecessor then at most the remaining page plus one verified lookahead."""
    if not 1 <= limit <= 100 or start >= end:
        raise SpineValidationError("invalid_request", "Invalid timezone range or limit.")
    hits: list[sqlite3.Row] = []
    if after is None:
        row = db.execute(_LIVE + "start_utc<? ORDER BY start_utc DESC LIMIT 1", (subject, start)).fetchone()
        if row is not None:
            history = _checked(db, row)
            if history["end_utc"] > start:
                hits.append(history)
    # Live starts are unique per subject. A previous page can end at the spanning predecessor.
    resume = after is not None and after >= start
    lower_bound = "start_utc>?" if resume else "start_utc>=?"
    rows = db.execute(
        _LIVE + lower_bound + " AND start_utc<? ORDER BY start_utc LIMIT ?",
        (subject, after if resume else start, end, limit + 1 - len(hits)),
    )
    for row in rows:
        checked = _checked(db, row)
        if len(hits) == limit:
            return hits, True
        hits.append(checked)
    return hits, False


def candidate_periods(db: sqlite3.Connection, subject: str, start: str, end: str) -> list[sqlite3.Row]:
    """TZ2 storage seam only: bound the period count before any deduplication of zones."""
    rows, more = intersecting(db, subject, start, end, limit=100)
    if more:
        raise SpineValidationError("resource_limit", "Too many candidate periods.")
    return rows
