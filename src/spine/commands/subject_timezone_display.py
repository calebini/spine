"""Internal, read-only timezone conversion of one authorized current item anchor."""

import sqlite3
from collections.abc import Callable
from typing import Any

from spine.commands.subject_timezone_access import can_use, now_utc, selected_permissions
from spine.commands.subject_timezones import ManagementAccess
from spine.core.errors import SpineValidationError
from spine.core.subject_timezone_contracts import validate
from spine.ledger.item_reads import anchor_row, detail_at_version
from spine.ledger.subject_timezone_reads import preference
from spine.ledger.transactions import LedgerConnection
from spine.services import schedule_readback
from spine.services.subject_timezone_resolution import display_instant
from spine.web.errors import WebError

_ANCHORS = {
    "event_start": ("event", "start_anchor_id"),
    "event_end": ("event", "end_anchor_id"),
    "task_due": ("task", "due_anchor_id"),
}


def _denied() -> SpineValidationError:
    return SpineValidationError("access_denied", "Item access denied.")


def _readable(db: sqlite3.Connection, item: str, access: ManagementAccess, account_id: str | None, at: str) -> tuple[str, int]:
    permissions = selected_permissions(db, access, account_id, at)
    if permissions is not None:
        try:
            permissions.item(item)
        except WebError:
            raise _denied() from None
    row = db.execute("SELECT item_type,current_version FROM coordination_items WHERE item_id=?", (item,)).fetchone()
    if row is None:
        raise _denied()
    return row["item_type"], row["current_version"]


def _canonical(db: sqlite3.Connection, item: str, item_type: str, version: int, role: str) -> dict[str, Any]:
    expected, field = _ANCHORS[role]
    if item_type != expected:
        raise SpineValidationError("invalid_request", "Anchor does not belong to this item.")
    detail = detail_at_version(db, item_id=item, item_type=item_type, version=version)
    if detail[field] is None:
        if role == "task_due":
            return {"kind": "undated"}
        raise SpineValidationError("invalid_request", "Selected anchor is absent.")
    anchor = anchor_row(db, detail[field], field=field)
    kind = anchor["anchor_kind"]
    if kind == "local_date":
        return {"kind": "date", "local_date": anchor["local_date"]}
    if kind == "instant_utc":
        return {"kind": "utc", "utc_instant": anchor["utc_instant"]}
    if kind != "local_instant":
        raise SpineValidationError("invalid_request", "Selected anchor is not an instant or date.")

    # Preserve schedule.show's initial receipt evidence, otherwise require the
    # exact stored pin. Never resolve a canonical wall time with the display pin.
    facts = schedule_readback._schedule_create_facts(schedule_readback._authoring_receipt(db, item))
    try:
        view = schedule_readback._scheduled_time_view(role, anchor, facts.get("scheduled_time") if facts else None)
    except SpineValidationError as exc:
        if exc.code != "invalid_request:timezone":
            raise
        raise SpineValidationError("time_unresolved", "Canonical instant unavailable.") from None
    if view["resolution_state"] != "resolved":
        raise SpineValidationError("time_unresolved", "Canonical instant unavailable.")
    value = {key: view[key] for key in ("local_date", "local_time", "timezone", "timezone_database_version", "utc_instant")}
    value["offset_seconds"] = str(view["offset_seconds"])
    return {"kind": "zoned", "value": value}


def display(
    db: LedgerConnection,
    request: dict[str, Any],
    *,
    access: ManagementAccess,
    account_id: str | None = None,
    now: Callable[[], str] = now_utc,
) -> dict[str, Any]:
    validate("displayRequest", request)
    item, subject, role = request["item_id"], request["subject_id"], request["anchor"]
    converted = revision = None
    with db.atomic_command(write=False):
        at = now()
        kind, version = _readable(db, item, access, account_id, at)
        allowed = can_use(db, access, subject, at)
        canonical = _canonical(db, item, kind, version, role)
        instant = canonical.get("value", canonical).get("utc_instant")
        if allowed and instant is not None:
            revision, _ = preference(db, subject)
            converted = display_instant(db, subject, instant)

    # A fresh snapshot, not another check inside the computation's transaction.
    with db.atomic_command(write=False):
        at = now()
        current = _readable(db, item, access, account_id, at)
        allowed = can_use(db, access, subject, at)
        if current != (kind, version):
            # Independently authorized, but no longer the instant we converted.
            kind, version = current
            canonical = _canonical(db, item, kind, version, role)
            converted = None
        elif not allowed or (converted is not None and preference(db, subject)[0] != revision):
            converted = None
        response = {
            "ok": True,
            "command": "subject_timezone.display",
            "response_contract": "spine.subject-timezones.v1",
            "item_id": item,
            "item_version": str(version),
            "canonical": canonical,
            "display": converted,
        }
        validate("displayResponse", response)
        return response
