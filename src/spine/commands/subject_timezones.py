"""Internal TZ1 management, not registered for public dispatch."""

import hmac
import json
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from spine.core.canonical_json import canonical_json_bytes, canonical_json_text
from spine.core.errors import SpineValidationError
from spine.core.hashing import command_derived_id, hash_canonical_json
from spine.core.subject_timezone_contracts import validate
from spine.ledger import subject_timezone_mutations as mutations
from spine.ledger import subject_timezone_reads as reads
from spine.ledger.command_evidence import command_receipt, insert_command_receipt
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.receipts import get_command_receipt
from spine.ledger.transactions import LedgerConnection

_UPDATE = "subject_timezone.update"
_CONTRACT = "spine.subject-timezones.v1"


def _denied() -> SpineValidationError:
    return SpineValidationError("access_denied", "Subject timezone access denied.")


@dataclass(frozen=True)
class ManagementAccess:
    """Trusted local admission facts, never derived from a request or a use grant."""

    actor_subject_id: str
    trusted_operator: bool = False
    # Original family must verify initiator (including any stronger identity),
    # resource and receipt disclosure. No handler means no conflict disclosure.
    disclose_other: Callable[[sqlite3.Connection, str, str], bool] | None = None

    @property
    def authority(self) -> str:
        return "trusted_operator" if self.trusted_operator else "self"

    def eligible(self, db: sqlite3.Connection, subject: str) -> bool:
        return (
            db.execute(
                """SELECT 1 FROM subjects AS target, subjects AS actor
               WHERE target.subject_id=? AND target.subject_kind='person' AND target.status='active'
               AND actor.subject_id=? AND actor.status='active'""",
                (subject, self.actor_subject_id),
            ).fetchone()
            is not None
        )

    def check(self, db: sqlite3.Connection, subject: str) -> None:
        if (not self.trusted_operator and self.actor_subject_id != subject) or not self.eligible(db, subject):
            raise _denied()


def _receipt(request: dict[str, Any], after: int, timestamp: str) -> dict[str, Any]:
    command_id = request["command_id"]
    audit_id = command_derived_id(prefix="audit", command=_UPDATE, command_id=command_id, row_role="audit", request_path="/audit")
    changed = request["expected_revision"] != str(after)
    return command_receipt(
        command=_UPDATE,
        command_id=command_id,
        actor_subject_id=request["actor_subject_id"],
        action_timestamp_utc=timestamp,
        effect="subject_timezone_updated" if changed else "subject_timezone_unchanged",
        semantic_facts={
            **{k: request[k] for k in ("contract_version", "actor_subject_id", "subject_id", "expected_revision")},
            "change_sha256": hash_canonical_json(request["change"]),
        },
        result_identity_facts={"subject_id": request["subject_id"], "revision": str(after), "changed": changed, "audit_id": audit_id},
    )


def _prior(db: LedgerConnection, request: dict[str, Any], access: ManagementAccess) -> dict[str, Any] | None:
    from spine.ledger.trusted_agent_timezone_evidence import is_agent_receipt

    command_id = request["command_id"]
    if is_agent_receipt(db, command_id):
        raise _denied()
    row = db.execute(
        "SELECT command_receipt_id,actor_subject_id,command FROM command_receipts WHERE command_id=?",
        (command_id,),
    ).fetchone()
    if row is None:
        return None
    if row["actor_subject_id"] != access.actor_subject_id:
        raise _denied()
    if row["command"] != _UPDATE:
        if access.disclose_other is None or access.disclose_other(db, command_id, access.actor_subject_id) is not True:
            raise _denied()
    else:
        audit = db.execute("SELECT * FROM subject_timezone_audit WHERE command_receipt_id=?", (row["command_receipt_id"],)).fetchone()
        if audit is None or audit["actor_subject_id"] != access.actor_subject_id:
            raise _denied()
        access.check(db, audit["subject_id"])
        try:
            original = {
                "contract_version": _CONTRACT,
                "command_id": command_id,
                "subject_id": audit["subject_id"],
                "actor_subject_id": audit["actor_subject_id"],
                "expected_revision": str(audit["before_revision"]),
                "change": json.loads(audit["change_json"]),
            }
            validate("updateRequest", original)
            saved = _receipt(original, audit["after_revision"], audit["action_timestamp_utc"])
            if (
                saved != get_command_receipt(db, command_id)
                or audit["audit_id"] != saved["result_identity_facts"]["audit_id"]
                or audit["change_json"] != canonical_json_text(original["change"])
            ):
                raise _denied()
        except (ValueError, TypeError, SpineValidationError):
            raise _denied() from None
        if original == request:
            return saved
    raise SpineValidationError("command_id_conflict", "Command identifier already used.")


def _write(db: LedgerConnection, request: dict[str, Any], access: ManagementAccess) -> dict[str, Any]:
    subject, change = request["subject_id"], request["change"]
    before, home = reads.preference(db, subject)
    if str(before) != request["expected_revision"]:
        raise SpineValidationError("version_conflict", "Stale subject timezone revision.")
    new_home, delta = mutations.prepare(db, subject, home, change)
    after = before + int(home != new_home or delta is not None)
    if after > 2**63 - 1:
        raise SpineValidationError("resource_limit", "Preference revision exhausted.")
    now = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    receipt = _receipt(request, after, now)
    audit_id = receipt["result_identity_facts"]["audit_id"]
    insert_command_receipt(db, receipt)
    db.execute(
        """INSERT INTO subject_timezone_audit
           (audit_id,command_receipt_id,subject_id,actor_subject_id,authority,action_timestamp_utc,before_revision,after_revision,change_json)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            audit_id,
            receipt["command_receipt_id"],
            subject,
            access.actor_subject_id,
            access.authority,
            now,
            before,
            after,
            canonical_json_text(change),
        ),
    )
    if before != after:
        mutations.append(db, subject, after, new_home, audit_id, delta, adding=change["kind"] == "add_period")
    if _prior(db, request, access) != receipt:
        raise reads.inconsistent()
    return receipt


def update(db: LedgerConnection, request: dict[str, Any], *, access: ManagementAccess) -> dict[str, Any]:
    validate("updateRequest", request)
    with db.atomic_command():
        if request["actor_subject_id"] != access.actor_subject_id:
            raise _denied()
        access.check(db, request["subject_id"])
        receipt = _prior(db, request, access) or _write(db, request, access)
        result = {
            "ok": True,
            "command": _UPDATE,
            "response_contract": _CONTRACT,
            "command_id": request["command_id"],
            "command_receipt_id": receipt["command_receipt_id"],
            **receipt["result_identity_facts"],
        }
        validate("updateResponse", result)
        access.check(db, request["subject_id"])
    return result


def _stale() -> SpineValidationError:
    return SpineValidationError("stale_cursor", "Restart the timezone listing.")


def _token(scope: dict[str, str], key: bytes, handle: str, row: sqlite3.Row) -> str:
    # Only an opaque command-derived digest crosses the boundary. Rehydrate
    # its private sort key via two unique indexes, not a cursor state table.
    facts = {"query": scope, "handle": handle, "last": [row["start_utc"], row["period_id"]]}
    tag = hmac.digest(key, canonical_json_bytes(facts), "sha256").hex()
    return f"tz1.{handle}.{tag}"


def _resume(db: LedgerConnection, scope: dict[str, str], key: bytes, token: str) -> str:
    match = re.fullmatch(r"tz1\.([a-f0-9]{64})\.[a-f0-9]{64}", token)
    if not match:
        raise _stale()
    handle = match[1]
    row = db.execute(
        """SELECT p.start_utc,p.period_id FROM subject_timezone_revisions AS r
           JOIN subject_timezone_period_revisions AS p ON p.subject_id=r.subject_id AND p.revision=r.revision
           WHERE r.audit_id=? AND r.subject_id=?""",
        ("audit_" + handle, scope["subject_id"]),
    ).fetchone()
    if row is None or not hmac.compare_digest(token, _token(scope, key, handle, row)):
        raise _stale()
    return str(row["start_utc"])


def show(db: LedgerConnection, request: dict[str, Any], *, access: ManagementAccess, cursor_key: bytes) -> dict[str, Any]:
    validate("showRequest", request)
    subject, start, end, limit = (request[k] for k in ("subject_id", "start_utc", "end_utc", "limit"))
    if type(limit) is not int or not timedelta(0) < datetime.fromisoformat(end) - datetime.fromisoformat(start) <= timedelta(days=366):
        raise SpineValidationError("invalid_request", "Invalid timezone range or limit.")
    if not isinstance(cursor_key, bytes) or len(cursor_key) < 32:
        raise SpineValidationError("environment_failure:subject_timezone", "Missing timezone cursor key.")
    with db.atomic_command(write=False):
        access.check(db, subject)
        revision, home = reads.preference(db, subject)
        scope = {
            "domain": "subject_timezone.show.v1",
            "ledger": read_ledger_instance_id(db),
            "actor": access.actor_subject_id,
            "authority": access.authority,
            "subject_id": subject,
            "start": start,
            "end": end,
            "limit": str(limit),
            "revision": str(revision),
        }
        after = _resume(db, scope, cursor_key, request["cursor"]) if "cursor" in request else None
        rows, more = reads.intersecting(db, subject, start, end, limit=limit, after=after)
        cursor = None
        if more:
            ref = db.execute(
                "SELECT audit_id FROM subject_timezone_revisions WHERE subject_id=? AND revision=?",
                (subject, rows[-1]["revision"]),
            ).fetchone()
            if ref is None:
                raise reads.inconsistent()
            cursor = _token(scope, cursor_key, ref["audit_id"].removeprefix("audit_"), rows[-1])
        result = {
            "ok": True,
            "command": "subject_timezone.show",
            "response_contract": _CONTRACT,
            "subject_id": subject,
            "revision": str(revision),
            "home_timezone": home,
            "next_cursor": cursor,
            "periods": [
                {"period_id": r["period_id"], "period": json.loads(r["period_json"]), "start_utc": r["start_utc"], "end_utc": r["end_utc"]}
                for r in rows
            ],
        }
        validate("showResponse", result)
    # A writer can revoke access while the snapshot is still open.
    access.check(db, subject)
    return result
