"""Deep verification only. Replay stored choices, never re-resolve them with today's zone data."""

import json
import sqlite3
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from spine.core.canonical_json import canonical_json_text
from spine.core.command_facts import derived_id, receipt_id
from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json
from spine.core.request_values import require_utc_z
from spine.ledger.command_evidence import command_receipt

_UPDATE = "subject_timezone.update"
_VERSION = "spine.subject-timezones.v1"
_ERROR = "environment_failure:subject_timezone"


def _check(valid: bool, message: str) -> None:
    if not valid:
        raise SpineValidationError(_ERROR, message)


def _object(raw: str) -> dict[str, Any]:
    value = json.loads(raw)
    if not isinstance(value, dict) or canonical_json_text(value) != raw:
        raise SpineValidationError(_ERROR, "invalid canonical subject timezone record")
    return value


def _instant(value: dict[str, Any]) -> None:
    offset = int(value["offset_seconds"])
    utc = datetime.fromisoformat(require_utc_z("utc_instant", value["utc_instant"]))
    wall = datetime.fromisoformat(value["local_date"] + "T" + value["local_time"])
    _check(abs(offset) < 86400 and utc.replace(tzinfo=None) + timedelta(seconds=offset) == wall, "invalid conversion arithmetic")


def _endpoint(row: sqlite3.Row, name: str, endpoint: dict[str, Any]) -> None:
    from spine.core.subject_timezone_contracts import validate

    raw = row[name + "_conversion_json"]
    boundary = require_utc_z("boundary", row[name + "_utc"])
    if endpoint["kind"] == "utc":
        _check(raw is None and endpoint["instant"] == boundary, "invalid UTC boundary")
        return
    conversion = _object(raw)
    validate("instant", conversion)
    _instant(conversion)
    _check(
        conversion["utc_instant"] == boundary and all(conversion[k] == v for k, v in endpoint.items() if k != "kind"),
        "inconsistent zoned boundary",
    )


def _audit_change(row: sqlite3.Row) -> dict[str, Any]:
    """Rebuild the complete receipt from immutable audit facts, including no-ops."""
    from spine.core.subject_timezone_contracts import validate

    change = _object(row["change_json"])
    intent = {
        "contract_version": _VERSION,
        "actor_subject_id": row["actor_subject_id"],
        "subject_id": row["subject_id"],
        "expected_revision": str(row["before_revision"]),
    }
    validate("updateRequest", {**intent, "command_id": row["command_id"], "change": change})
    audit_id = derived_id(_UPDATE, row["command_id"], "audit", "/audit")
    changed = row["before_revision"] != row["after_revision"]
    receipt = command_receipt(
        command=_UPDATE,
        command_id=row["command_id"],
        actor_subject_id=row["actor_subject_id"],
        action_timestamp_utc=require_utc_z("audit time", row["action_timestamp_utc"]),
        effect="subject_timezone_updated" if changed else "subject_timezone_unchanged",
        semantic_facts={**intent, "change_sha256": hash_canonical_json(change)},
        result_identity_facts={
            "subject_id": row["subject_id"],
            "changed": changed,
            "revision": str(row["after_revision"]),
            "audit_id": audit_id,
        },
    )
    _check(
        row["audit_id"] == audit_id
        and row["command_receipt_id"] == receipt["command_receipt_id"]
        and row["receipt_actor"] == row["actor_subject_id"]
        and row["receipt_time"] == row["action_timestamp_utc"]
        and row["created_at_utc"] == receipt["created_at_utc"]
        and row["command"] == _UPDATE
        and row["item_id"] is None
        and row["target_version"] is None
        and row["effect"] == receipt["effect"]
        and row["semantic_facts_hash"] == receipt["semantic_facts_hash"]
        and row["semantic_facts_json"] == canonical_json_text(receipt["semantic_facts"])
        and row["result_identity_facts_json"] == canonical_json_text(receipt["result_identity_facts"]),
        "inconsistent subject timezone receipt",
    )
    return change


@dataclass
class _History:
    """Only keep the latest period state at the revision currently being verified."""

    revision: int = 0
    home: str | None = None
    periods: dict[str, sqlite3.Row] = field(default_factory=dict)
    starts: list[tuple[str, str]] = field(default_factory=list)

    def apply(self, db: sqlite3.Connection, audit: sqlite3.Row) -> None:
        if audit["authority"] == "trusted_agent_travel":
            from spine.ledger.trusted_agent_travel_evidence import verified_change

            change = verified_change(db, audit)
        else:
            _check(
                (audit["authority"] == "trusted_operator"
                 or (audit["authority"] == "self" and audit["actor_subject_id"] == audit["subject_id"]))
                and dict(audit).get("travel_link_receipt_id") is None,
                "inconsistent local timezone authority",
            )
            change = _audit_change(audit)
        self.apply_change(db, audit, change)

    def apply_change(self, db: sqlite3.Connection, audit: sqlite3.Row, change: dict[str, Any]) -> None:
        """Replay a verified change in either the full chain or a bounded prior snapshot."""
        _check(audit["before_revision"] == self.revision, "out-of-order timezone audit")
        after = audit["after_revision"]
        row = db.execute("SELECT * FROM subject_timezone_revisions WHERE audit_id=?", (audit["audit_id"],)).fetchone()
        if self.revision == after:
            _check(row is None, "no-op has an aggregate revision")
            if change["kind"] in ("set_home", "clear_home"):
                _check(self.home == change.get("timezone"), "incorrect no-change home")
            else:
                old = self.periods.get(change["period_id"])
                _check(
                    change["kind"] == "correct_period"
                    and old is not None
                    and old["status"] == "live"
                    and old["period_json"] == canonical_json_text(change["period"]),
                    "incorrect no-change correction",
                )
            return

        _check(
            row is not None and row["subject_id"] == audit["subject_id"] and row["revision"] == after and after == self.revision + 1,
            "broken subject timezone revision chain",
        )
        period = db.execute(
            "SELECT * FROM subject_timezone_period_revisions WHERE subject_id=? AND revision=?", (audit["subject_id"], after)
        ).fetchone()
        if change["kind"] in ("set_home", "clear_home"):
            _check(period is None and self.home != change.get("timezone"), "invalid home change")
            self.home = change.get("timezone")
        else:
            _check(period is not None and period["period_id"] == change["period_id"], "missing or incorrect period revision")
            self._apply_period(period, change)
        _check(row["home_timezone"] == self.home, "home preference not carried forward")
        self.revision = after

    def _apply_period(self, row: sqlite3.Row, change: dict[str, Any]) -> None:
        pid, kind = row["period_id"], change["kind"]
        old = self.periods.get(pid)
        _check((old is None) == (kind == "add_period"), "reused or absent period ID")
        if old is not None:
            _check(old["status"] == "live", "withdrawn period reused")
            self.starts.pop(bisect_left(self.starts, (old["start_utc"], pid)))
            same = all(row[k] == old[k] for k in ("period_json", "start_utc", "end_utc", "start_conversion_json", "end_conversion_json"))
            _check(same == (kind == "withdraw_period"), "incorrect correction or withdrawal history")
        if kind == "withdraw_period":
            _check(row["status"] == "withdrawn", "withdrawal missing tombstone")
        else:
            period = change["period"]
            _check(row["status"] == "live" and row["period_json"] == canonical_json_text(period), "inconsistent period input")
            for name in ("start", "end"):
                _endpoint(row, name, period[name])
            start, end = row["start_utc"], row["end_utc"]
            index = bisect_left(self.starts, (start, pid))
            _check(
                start < end
                and (not index or self.periods[self.starts[index - 1][1]]["end_utc"] <= start)
                and (index == len(self.starts) or self.starts[index][0] >= end),
                "overlapping historical timezone periods",
            )
            self.starts.insert(index, (start, pid))
        self.periods[pid] = row

    def check_projection(self, db: sqlite3.Connection, subject_id: str) -> None:
        count = 0
        for row in db.execute("SELECT * FROM subject_timezone_periods WHERE subject_id=?", (subject_id,)):
            period = self.periods.get(row["period_id"])
            fields = ("revision", "status", "start_utc", "end_utc")
            _check(period is not None and all(row[k] == period[k] for k in fields), "stale timezone projection")
            count += 1
        _check(count == len(self.periods), "incomplete timezone projection")

    def source(self, row: sqlite3.Row, leg: str, conversion: dict[str, Any]) -> dict[str, str]:
        _instant(conversion)
        instant = conversion["utc_instant"]
        index = bisect_right(self.starts, instant, key=lambda pair: pair[0])
        selected = self.periods[self.starts[index - 1][1]] if index else None
        pid, revision = row[leg + "_period_id"], row[leg + "_period_revision"]
        if selected is None or instant >= selected["end_utc"]:
            _check(pid is None and revision is None and self.home == conversion["timezone"], "incorrect historical home source")
            return {"kind": "home"}
        _check(
            pid == selected["period_id"]
            and revision == selected["revision"]
            and _object(selected["period_json"])["timezone"] == conversion["timezone"],
            "incorrect historical period source",
        )
        return {"kind": "period", "period_id": pid}


def _resolution(db: sqlite3.Connection, row: sqlite3.Row, history: _History) -> None:
    from spine.core.subject_timezone_contracts import validate

    evidence = _object(row["evidence_json"])
    validate("evidence", evidence)
    target, reference = evidence["resolved"], evidence["reference_conversion"]
    basis = evidence["requested_basis"]
    expression = basis["expression"]
    release = target["timezone_database_version"]
    _check(
        evidence["preference_revision"] == str(history.revision)
        and evidence["item_id"] == row["item_id"]
        and evidence["item_version"] == str(row["item_version"]) == "1"
        and basis["subject_id"] == row["subject_id"]
        and basis["timezone_database_version"].get("version", release) == release
        and expression["local_time"] == target["local_time"]
        and history.source(row, "target", target) == evidence["selected_source"],
        "invalid timezone resolution source",
    )
    if reference is None:
        _check(row["reference_period_id"] is None and row["reference_period_revision"] is None, "unexpected reference period")
        requested_date = expression["local_date"]
    else:
        history.source(row, "reference", reference)
        _check(
            reference["utc_instant"] == expression["reference_utc"] and reference["timezone_database_version"] == release,
            "invalid reference conversion",
        )
        requested_date = (date.fromisoformat(reference["local_date"]) + timedelta(days=expression["day"] == "tomorrow")).isoformat()
    _check(target["local_date"] == requested_date, "incorrect timezone resolution date")
    receipt = db.execute("SELECT * FROM command_receipts WHERE command_receipt_id=?", (row["command_receipt_id"],)).fetchone()
    _check(receipt is not None, "missing timezone resolution receipt")
    intent, result = _object(receipt["semantic_facts_json"]), _object(receipt["result_identity_facts_json"])
    scheduled = result["scheduled_time"]
    _check(
        receipt["command"] == "schedule.create"
        and receipt["effect"] == "schedule_created"
        and receipt["command_id"] == evidence["command_id"] == result["command_id"]
        and receipt["command_receipt_id"] == result["command_receipt_id"] == receipt_id("schedule.create", evidence["command_id"])
        and receipt["item_id"] == row["item_id"] == result["item_id"]
        and receipt["semantic_facts_hash"] == hash_canonical_json(intent)
        and intent["contract_version"] == "spine.schedule-create.v6"
        and not intent.keys() & {"preview_guard", "normalized_result", "resolved_timezone_database_version", "resolved_initial_utc_instant"}
        and intent["scheduled_time"] == basis
        and result["current_version"] == evidence["item_version"]
        and scheduled["time_basis"] == "local_instant"
        and all(scheduled[k] == v for k, v in target.items()),
        "inconsistent timezone resolution receipt",
    )
    anchor = db.execute(
        """SELECT a.* FROM temporal_anchors a JOIN (
            SELECT start_anchor_id AS anchor_id FROM event_details WHERE item_id=?1 AND version=?2
            UNION ALL
            SELECT due_anchor_id FROM task_details WHERE item_id=?1 AND version=?2
        ) USING(anchor_id)""",
        (row["item_id"], row["item_version"]),
    ).fetchone()
    _check(
        anchor is not None
        and anchor["anchor_id"] == scheduled["anchor_id"]
        and anchor["anchor_kind"] == "local_instant"
        and all(anchor[k] == target[k] for k in ("local_date", "local_time", "timezone", "timezone_database_version")),
        "inconsistent timezone resolution anchor",
    )


def _verify_history(db: sqlite3.Connection) -> None:
    # One explicit deep scan of old receipts; only parse scheduling intents.
    _check(
        not db.execute(
            """SELECT 1 FROM command_receipts c
               WHERE (c.command IN (?, 'subject_timezone.travel.change') AND NOT EXISTS (
                   SELECT 1 FROM subject_timezone_audit a WHERE a.command_receipt_id=c.command_receipt_id))
               OR (c.command='schedule.create'
                   AND CASE WHEN json_valid(c.semantic_facts_json)
                            THEN json_extract(c.semantic_facts_json,'$.contract_version') END='spine.schedule-create.v6'
                   AND NOT EXISTS (
                       SELECT 1 FROM subject_timezone_resolutions r WHERE r.command_receipt_id=c.command_receipt_id))
               LIMIT 1""",
            (_UPDATE,),
        ).fetchone(),
        "missing subject timezone audit or resolution",
    )
    _check(
        not db.execute("""SELECT 1 FROM subject_timezone_audit a
            LEFT JOIN command_receipts c USING(command_receipt_id)
            WHERE c.command_id IS NULL LIMIT 1""").fetchone(),
        "orphan timezone audit",
    )
    for (subject_id,) in db.execute("SELECT DISTINCT subject_id FROM subject_timezone_audit"):
        history = _History()
        audits = db.execute(
            """SELECT a.*,c.command,c.command_id,c.effect,c.item_id,c.target_version,c.created_at_utc,c.semantic_facts_hash,
                      c.semantic_facts_json,c.result_identity_facts_json,c.actor_subject_id AS receipt_actor,
                      c.action_timestamp_utc AS receipt_time FROM subject_timezone_audit a
               JOIN command_receipts c USING(command_receipt_id) WHERE a.subject_id=?
               ORDER BY a.after_revision,a.before_revision,a.audit_id""",
            (subject_id,),
        )
        for audit in audits:
            history.apply(db, audit)
            if audit["after_revision"] != audit["before_revision"]:
                for row in db.execute(
                    "SELECT * FROM subject_timezone_resolutions WHERE subject_id=? AND preference_revision=?",
                    (subject_id, history.revision),
                ):
                    _resolution(db, row, history)
        history.check_projection(db, subject_id)


def verify_history(db: sqlite3.Connection) -> None:
    """Run on a deep verification snapshot only. Never include private data in errors."""
    try:
        _verify_history(db)
    except SpineValidationError as exc:
        if exc.code == _ERROR:
            raise
        raise SpineValidationError(_ERROR, "invalid stored timezone facts") from None
    except (ValueError, KeyError, TypeError, IndexError, OverflowError, RecursionError):
        raise SpineValidationError(_ERROR, "malformed stored timezone facts") from None
