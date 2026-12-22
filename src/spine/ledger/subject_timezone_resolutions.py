"""Private v6 seed evidence inside the caller's authorized schedule transaction."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING, Any

from spine.core.canonical_json import canonical_json_text
from spine.core.errors import SpineValidationError
from spine.core.subject_timezone_contracts import validate
from spine.ledger import subject_timezone_reads as reads
from spine.ledger.receipts import get_command_receipt
from spine.ledger.subject_timezone_verification import _endpoint, _History, _object, _resolution

if TYPE_CHECKING:
    from spine.services.subject_timezone_resolution import Resolution

_INVALID = (KeyError, TypeError, IndexError, ValueError, OverflowError, RecursionError, sqlite3.IntegrityError, SpineValidationError)


def _snapshot(db: sqlite3.Connection, row: sqlite3.Row) -> _History:
    """Load just the immutable aggregate and the two named sources, never today's projection."""
    subject, revision = row["subject_id"], row["preference_revision"]
    aggregate = db.execute(
        "SELECT home_timezone FROM subject_timezone_revisions WHERE subject_id=? AND revision=?", (subject, revision)
    ).fetchone()
    if aggregate is None:
        raise reads.inconsistent()
    snapshot = _History(revision=revision, home=aggregate["home_timezone"])
    for leg in ("target", "reference"):
        pid = row[leg + "_period_id"]
        if pid is None or pid in snapshot.periods:
            continue
        # A foreign key alone would also accept an older, already superseded correction.
        period = db.execute(
            """SELECT * FROM subject_timezone_period_revisions
               WHERE subject_id=? AND period_id=? AND revision<=? ORDER BY revision DESC LIMIT 1""",
            (subject, pid, revision),
        ).fetchone()
        if period is None or period["status"] != "live" or period["revision"] != row[leg + "_period_revision"]:
            raise reads.inconsistent()
        payload = _object(period["period_json"])
        validate("periodInput", payload)
        for endpoint in ("start", "end"):
            _endpoint(period, endpoint, payload[endpoint])
        snapshot.periods[pid] = period
        snapshot.starts.append((period["start_utc"], pid))
    snapshot.starts.sort()
    return snapshot


def verify(db: sqlite3.Connection, receipt: dict[str, Any]) -> None:
    """Validate one original conversion, its receipt and anchor, without re-resolving."""
    try:
        if not db.in_transaction or get_command_receipt(db, receipt["command_id"]) != receipt:
            raise reads.inconsistent()
        row = db.execute(
            "SELECT * FROM subject_timezone_resolutions WHERE command_receipt_id=?", (receipt["command_receipt_id"],)
        ).fetchone()
        if row is None:
            raise reads.inconsistent()
        # Share the single-record canonical, arithmetic, source, receipt and item
        # checks with deep verification. Only the deep pass reconstructs all trips.
        _resolution(db, row, _snapshot(db, row))
    except _INVALID:
        raise reads.inconsistent() from None


def persist(db: sqlite3.Connection, receipt: dict[str, Any], resolution: Resolution, *, agent: bool = False) -> None:
    """Insert once, after item and receipt; the scheduling transaction owns rollback."""
    try:
        basis = receipt["semantic_facts"]["scheduled_time"]
        subject = basis["subject_id"]
        if not db.in_transaction or reads.preference(db, subject)[0] != resolution.revision:
            raise reads.inconsistent()
        # Prove both home gaps and period membership now, under the writer lock.
        # The resulting choices are immutable even if a trip is later withdrawn.
        for conversion, key in (
            (resolution.resolved, resolution.target_period),
            (resolution.reference_conversion, resolution.reference_period),
        ):
            current = reads.point(db, subject, conversion["utc_instant"]) if conversion is not None else None
            if key != ((current["period_id"], current["revision"]) if current else None):
                raise reads.inconsistent()

        target = resolution.target_period
        evidence = {
            "evidence_contract": "spine.subject-timezone-resolution-evidence.v1",
            "command_id": receipt["command_id"],
            "item_id": receipt["item_id"],
            "item_version": "1",
            "preference_revision": str(resolution.revision),
            "requested_basis": basis,
            "selected_source": {"kind": "period", "period_id": target[0]} if target else {"kind": "home"},
            "reference_conversion": resolution.reference_conversion,
            "resolved": resolution.resolved,
        }
        # A marked row must receive its exact restricted link before commit.
        # Keep the existing insert valid on all pre-agent schemas.
        marker = ",agent_link_receipt_id" if agent else ""
        marker_value = ",?1" if agent else ""
        db.execute(
            f"""INSERT INTO subject_timezone_resolutions
               (command_receipt_id,item_id,item_version,subject_id,preference_revision,
                target_period_id,target_period_revision,reference_period_id,reference_period_revision,evidence_json{marker})
               VALUES (?,?,1,?,?,?,?,?,?,?{marker_value})""",
            (
                receipt["command_receipt_id"],
                receipt["item_id"],
                subject,
                resolution.revision,
                *(target or (None, None)),
                *(resolution.reference_period or (None, None)),
                canonical_json_text(evidence),
            ),
        )
        verify(db, receipt)
    except _INVALID:
        raise reads.inconsistent() from None
