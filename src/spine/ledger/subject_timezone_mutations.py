"""One locked, already-authorized preference mutation. The command owns the transaction."""

import sqlite3
from typing import Any

from spine.core.canonical_json import canonical_json_text
from spine.core.errors import SpineValidationError
from spine.core.schedule import resolve_local_instant
from spine.core.subject_timezone_contracts import validate
from spine.ledger.subject_timezone_reads import check_neighbors, current_period, inconsistent, preference
from spine.timezones import capture_zone


def _check_zone(name: str) -> None:
    try:
        capture_zone(name)
    except SpineValidationError as exc:
        raise SpineValidationError("invalid_request", "Unavailable timezone.") from exc


def _endpoint(value: dict[str, str]) -> tuple[str, str | None]:
    if value["kind"] == "utc":
        return value["instant"], None
    wall = {k: v for k, v in value.items() if k != "kind"}
    try:
        mapping = resolve_local_instant(
            wall["local_date"] + "T" + wall["local_time"],
            timezone=wall["timezone"],
            timezone_database_version=wall["timezone_database_version"],
        )
    except (SpineValidationError, OverflowError, ValueError) as exc:
        raise SpineValidationError("time_unresolved", "Unavailable endpoint conversion.") from exc
    if mapping is None or mapping.resolution_kind != "unambiguous":
        raise SpineValidationError("time_unresolved", "Expected one unambiguous endpoint.")
    instant = mapping.utc_instant.zfill(20)
    conversion = {**wall, "utc_instant": instant, "offset_seconds": mapping.offset_seconds}
    validate("instant", conversion)
    return instant, canonical_json_text(conversion)


def prepare(
    db: sqlite3.Connection,
    subject: str,
    home: str | None,
    change: dict[str, Any],
) -> tuple[str | None, dict[str, str | None] | None]:
    """Return prospective home and optional effective period delta. No new history yet."""
    kind = change["kind"]
    if kind == "clear_home":
        return None, None
    if kind == "set_home":
        _check_zone(change["timezone"])
        return change["timezone"], None

    period_id = change["period_id"]
    old = current_period(db, subject, period_id)
    if (kind == "add_period") != (old is None) or (old and old["status"] != "live"):
        raise SpineValidationError("period_conflict", "Unavailable period identifier.")
    if kind == "withdraw_period":
        assert old is not None
        return home, {**dict(old), "status": "withdrawn"}

    period = change["period"]
    _check_zone(period["timezone"])
    start, start_conversion = _endpoint(period["start"])
    end, end_conversion = _endpoint(period["end"])
    if start >= end:
        raise SpineValidationError("invalid_request", "Expected an increasing timezone interval.")
    check_neighbors(db, subject, start, end, replacing=period_id if old else None)
    facts = {
        "period_id": period_id,
        "status": "live",
        "period_json": canonical_json_text(period),
        "start_utc": start,
        "end_utc": end,
        "start_conversion_json": start_conversion,
        "end_conversion_json": end_conversion,
    }
    if old and all(old[key] == value for key, value in facts.items()):
        return home, None
    return home, facts


def append(
    db: sqlite3.Connection,
    subject: str,
    revision: int,
    home: str | None,
    audit_id: str,
    delta: dict[str, str | None] | None,
    *,
    adding: bool,
) -> None:
    db.execute(
        "INSERT INTO subject_timezone_revisions (subject_id,revision,home_timezone,audit_id) VALUES (?,?,?,?)",
        (subject, revision, home, audit_id),
    )
    if delta is not None:
        values = {**delta, "subject_id": subject, "revision": revision}
        db.execute(
            """INSERT INTO subject_timezone_period_revisions
               (subject_id,period_id,revision,status,period_json,start_utc,end_utc,start_conversion_json,end_conversion_json)
               VALUES (:subject_id,:period_id,:revision,:status,:period_json,:start_utc,:end_utc,
                       :start_conversion_json,:end_conversion_json)""",
            values,
        )
        if adding:
            db.execute(
                """INSERT INTO subject_timezone_periods (subject_id,period_id,revision,status,start_utc,end_utc)
                   VALUES (:subject_id,:period_id,:revision,:status,:start_utc,:end_utc)""",
                values,
            )
        else:
            db.execute(
                """UPDATE subject_timezone_periods SET revision=:revision,status=:status,start_utc=:start_utc,end_utc=:end_utc
                   WHERE subject_id=:subject_id AND period_id=:period_id""",
                values,
            )
        current = current_period(db, subject, str(delta["period_id"]))
        if current is None or dict(current) != values:
            raise inconsistent()
    if preference(db, subject) != (revision, home):
        raise inconsistent()
