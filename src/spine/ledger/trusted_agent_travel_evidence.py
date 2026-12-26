"""Private, receipt-bound travel evidence. No admission, current authorization or transport."""

import sqlite3
from typing import Any

from spine.core import trusted_agent_travel_contracts as contracts
from spine.core.canonical_json import canonical_json_text
from spine.core.command_facts import derived_id
from spine.core.subject_timezone_contracts import validate
from spine.ledger import subject_timezone_mutations as mutations
from spine.ledger.command_evidence import command_receipt, insert_command_receipt
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.receipts import receipt_from_row
from spine.ledger.subject_timezone_reads import inconsistent, preference
from spine.ledger.subject_timezone_verification import _endpoint, _History, _object
from spine.ledger.trusted_agent_timezone_evidence import _INVALID, _key, _snapshot, check_unclaimed_origin

type Facts = dict[str, Any]
COMMAND = contracts.COMMAND


def has_travel_links(db: sqlite3.Connection) -> bool:
    """Feature detection only. This does not substitute for schema preflight."""
    return any(r[1] == "travel_link_receipt_id" for r in db.execute("PRAGMA main.table_info(subject_timezone_audit)"))


def is_travel_receipt(db: sqlite3.Connection, command_id: str) -> bool:
    """Guard non-travel replay on any travel discriminator, even when other joins are damaged."""
    if not has_travel_links(db):
        return False
    return bool(
        db.execute(
            """SELECT EXISTS (SELECT 1 FROM trusted_agent_travel_links WHERE command_id=?1)
           OR EXISTS (
             SELECT 1 FROM command_receipts c WHERE c.command_id=?1 AND (
                 c.command=?2
                 OR EXISTS (SELECT 1 FROM subject_timezone_audit a WHERE a.command_receipt_id=c.command_receipt_id
                            AND (a.authority='trusted_agent_travel' OR a.travel_link_receipt_id IS NOT NULL))
                 OR EXISTS (SELECT 1 FROM trusted_agent_travel_links l WHERE l.command_receipt_id=c.command_receipt_id)
                 OR EXISTS (SELECT 1 FROM trusted_agent_timezone_messages m
                            WHERE m.command_receipt_id=c.command_receipt_id AND m.travel_receipt_id IS NOT NULL)))""",
            (command_id, COMMAND),
        ).fetchone()[0]
    )


def _change(proposal: Facts) -> Facts:
    change = {k: v for k, v in proposal["request"]["instruction"].items() if k != "selector"}
    change["period_id"] = proposal["period_id"]
    validate("change", change)
    return change


def _receipt(proposal: Facts, changed: bool, action_timestamp_utc: str) -> Facts:
    request = proposal["request"]
    command = proposal["command_id"]
    return command_receipt(
        command=COMMAND,
        command_id=command,
        actor_subject_id=request["admission"]["binding"]["agent_subject_id"],
        action_timestamp_utc=action_timestamp_utc,
        effect="subject_timezone_updated" if changed else "subject_timezone_unchanged",
        semantic_facts=contracts.semantic_facts(request),
        result_identity_facts={
            "subject_id": request["target_subject_id"],
            "revision": str(int(proposal["expected_revision"]) + int(changed)),
            "changed": changed,
            "audit_id": derived_id(COMMAND, command, "audit", "/audit"),
        },
    )


def _historical_authority(db: sqlite3.Connection, link: Facts) -> None:
    """Join the two membership pins and the sealed operation as of the action, not today's roster."""
    proposal = link["proposal"]
    authority = proposal["authority"]
    request = proposal["request"]
    binding = request["admission"]["binding"]
    if binding["ledger_instance_id"] != read_ledger_instance_id(db):
        raise inconsistent()
    group, actor = binding["owner_group_id"], binding["agent_subject_id"]
    at = link["action_timestamp_utc"]
    for pin, subject in ((authority["agent_membership"], actor), (authority["target_membership"], request["target_subject_id"])):
        if not db.execute(
            """SELECT 1 FROM subject_memberships m JOIN subject_membership_revisions h USING(membership_id)
               WHERE m.membership_id=?1 AND m.group_id=?2 AND m.subject_id=?3 AND h.revision=?4 AND h.role=?5
                 AND h.status='active' AND h.starts_at_utc<=?6 AND (h.ends_at_utc IS NULL OR h.ends_at_utc>?6)""",
            (pin["membership_id"], group, subject, pin["revision"], pin["role"], at),
        ).fetchone():
            raise inconsistent()
    ops = db.execute(
        """SELECT operation FROM access_grant_revisions h JOIN access_grant_operations USING(grant_id,revision)
           WHERE h.grant_id=?1 AND h.revision=?2 AND h.resource_kind='subject_group_travel_periods'
             AND h.resource_id=?3 AND h.resource_owner_revision=1 AND h.grantee_kind='subject'
             AND h.grantee_subject_id=?4 AND h.grantee_group_id IS NULL AND h.status='active'
             AND h.changed_at_utc<=?5 AND h.starts_at_utc<=?5 AND (h.ends_at_utc IS NULL OR h.ends_at_utc>?5)
           LIMIT 2""",
        (authority["grant_id"], authority["grant_revision"], group, actor, at),
    )
    if [op for (op,) in ops] != [authority["operation"]]:
        raise inconsistent()


def _verify_period(db: sqlite3.Connection, link: Facts, audit: sqlite3.Row, change: Facts) -> None:
    """Verify one historical period, even after unrelated edits, without scanning or using today's tzdb."""
    proposal = link["proposal"]
    subject, pid, before = audit["subject_id"], proposal["period_id"], audit["before_revision"]
    snapshot = _History(revision=before)
    if before:
        aggregate = db.execute(
            "SELECT home_timezone FROM subject_timezone_revisions WHERE subject_id=? AND revision=?", (subject, before)
        ).fetchone()
        if aggregate is None:
            raise inconsistent()
        snapshot.home = aggregate["home_timezone"]
    prior = db.execute(
        """SELECT * FROM subject_timezone_period_revisions
           WHERE subject_id=? AND period_id=? AND revision<=? ORDER BY revision DESC LIMIT 1""",
        (subject, pid, before),
    ).fetchone()
    if proposal["selected_period_revision"] != (str(prior["revision"]) if prior else None):
        raise inconsistent()
    if prior is not None:
        if prior["status"] != "live":
            raise inconsistent()
        old = _object(prior["period_json"])
        validate("periodInput", old)
        for side in ("start", "end"):
            _endpoint(prior, side, old[side])
        snapshot.periods[pid] = prior
        snapshot.starts.append((prior["start_utc"], pid))
    # Reuse the local no-op, revision-chain and exact withdrawal-copy checks.
    # The full history verifier separately checks overlap with all other trips.
    snapshot.apply_change(db, audit, change)
    period = snapshot.periods[pid]
    original = _object(period["period_json"])
    interval = proposal["interval"]
    if str(period["revision"]) != link["period_revision"] or original["timezone"] != interval["timezone"]:
        raise inconsistent()
    for side in ("start", "end"):
        raw = period[side + "_conversion_json"]
        if (original[side] if raw is None else _object(raw)) != interval[side]:
            raise inconsistent()


def _verify_joins(db: sqlite3.Connection, row: sqlite3.Row, link: Facts) -> None:
    proposal = link["proposal"]
    request = proposal["request"]
    rid = link["command_receipt_id"]
    expected = _receipt(proposal, link["changed"], link["action_timestamp_utc"])
    if (
        rid != row["command_receipt_id"]
        or link["receipt_ref"] != row["receipt_ref"]
        or receipt_from_row(dict(row)) != expected
        or row["semantic_facts_json"] != canonical_json_text(expected["semantic_facts"])
        or row["result_identity_facts_json"] != canonical_json_text(expected["result_identity_facts"])
    ):
        raise inconsistent()
    change = _change(proposal)
    audit = db.execute(
        """SELECT * FROM subject_timezone_audit WHERE command_receipt_id=?
           AND length(CAST(change_json AS BLOB))<=65536""",
        (rid,),
    ).fetchone()
    if not audit or dict(audit) != {
        "audit_id": link["audit_id"],
        "command_receipt_id": rid,
        "subject_id": request["target_subject_id"],
        "actor_subject_id": link["actor_subject_id"],
        "authority": "trusted_agent_travel",
        "action_timestamp_utc": link["action_timestamp_utc"],
        "before_revision": int(proposal["expected_revision"]),
        "after_revision": int(link["revision"]),
        "change_json": canonical_json_text(change),
        "travel_link_receipt_id": rid,
    }:
        raise inconsistent()
    claims = db.execute(
        """SELECT integration_ref,conversation_ref,message_ref,role,schedule_receipt_id,travel_receipt_id
           FROM trusted_agent_timezone_messages WHERE command_receipt_id=?""",
        (rid,),
    )
    if {tuple(claim) for claim in claims} != {
        (*_key(request["admission"]["observation"]), "origin", None, rid),
        (*_key(link["approval"]["admission"]["observation"]), "confirmation", None, rid),
    }:
        raise inconsistent()
    _historical_authority(db, link)
    _verify_period(db, link, audit, change)


def _lookup(db: sqlite3.Connection, command_id: str) -> Facts | None:
    row = db.execute(
        """SELECT c.*, l.receipt_ref, l.evidence_json FROM trusted_agent_travel_links l
           JOIN command_receipts c USING(command_receipt_id,command_id)
           WHERE l.command_id=?1 AND c.command=?2 AND c.item_id IS NULL AND c.target_version IS NULL
             AND length(CAST(l.evidence_json AS BLOB))<=65536
             AND length(CAST(c.semantic_facts_json AS BLOB))<=65536
             AND length(CAST(c.result_identity_facts_json AS BLOB))<=65536
             AND NOT EXISTS (SELECT 1 FROM subject_timezone_resolutions WHERE command_receipt_id=l.command_receipt_id)
             AND NOT EXISTS (SELECT 1 FROM trusted_agent_timezone_links WHERE command_receipt_id=l.command_receipt_id OR command_id=?1)
             AND NOT EXISTS (SELECT 1 FROM web_receipt_links WHERE command_receipt_id=l.command_receipt_id OR command_id=?1)""",
        (command_id, COMMAND),
    ).fetchone()
    if row is None:
        if db.execute(
            """SELECT 1 FROM command_receipts WHERE command_id=?1
               UNION ALL SELECT 1 FROM trusted_agent_travel_links WHERE command_id=?1
               UNION ALL SELECT 1 FROM trusted_agent_timezone_links WHERE command_id=?1
               UNION ALL SELECT 1 FROM web_receipt_links WHERE command_id=?1 LIMIT 1""",
            (command_id,),
        ).fetchone():
            raise inconsistent()
        return None
    link = _object(row["evidence_json"])
    contracts.validate("evidence", link)
    _verify_joins(db, row, link)
    return link


def lookup(db: sqlite3.Connection, command_id: str) -> Facts | None:
    """Another lane, damaged evidence or an incomplete join is not a cache miss."""
    with _snapshot(db):
        return _lookup(db, command_id)


def by_selector(db: sqlite3.Connection, receipt_ref: str) -> Facts | None:
    """Resolve exactly one private link. Current scope and eligibility belong to admission."""
    with _snapshot(db):
        row = db.execute("SELECT command_id FROM trusted_agent_travel_links WHERE receipt_ref=?", (receipt_ref,)).fetchone()
        if not row:
            return None
        link = _lookup(db, row["command_id"])
        if not link or link["receipt_ref"] != receipt_ref:
            raise inconsistent()
        return link


def by_message(db: sqlite3.Connection, key: tuple[str, str, str]) -> Facts | None:
    with _snapshot(db):
        row = db.execute(
            """SELECT m.command_receipt_id,l.command_id
               FROM trusted_agent_timezone_messages m LEFT JOIN trusted_agent_travel_links l USING(command_receipt_id)
               WHERE (integration_ref,conversation_ref,message_ref)=(?,?,?)""",
            key,
        ).fetchone()
        if row is None:
            check_unclaimed_origin(db, key)
            return None
        if row["command_id"] is None:
            raise inconsistent()
        link = _lookup(db, row["command_id"])
        if not link or link["command_receipt_id"] != row["command_receipt_id"]:
            raise inconsistent()
        return link


def _check_selector(db: sqlite3.Connection, link: Facts) -> None:
    """Prove the edit's selector once when sealing or scanning; never walk a chain."""
    proposal = link["proposal"]
    request = proposal["request"]
    if "selector" in request["instruction"]:
        prior = by_selector(db, request["instruction"]["selector"])
        if (
            not prior
            or prior["command_receipt_id"] == link["command_receipt_id"]
            or not contracts.same_scope(request, prior["proposal"]["request"])
            or prior["proposal"]["request"]["instruction"]["kind"] == "withdraw_period"
            or prior["proposal"]["period_id"] != proposal["period_id"]
            or prior["period_revision"] != proposal["selected_period_revision"]
            or int(prior["revision"]) > int(proposal["expected_revision"])
        ):
            raise inconsistent()


def verified_change(db: sqlite3.Connection, audit: sqlite3.Row) -> Facts:
    """Decode a travel change for historical replay, without consulting today's projection."""
    link = lookup(db, audit["command_id"])
    if link is None or link["audit_id"] != audit["audit_id"]:
        raise inconsistent()
    _check_selector(db, link)
    return _change(link["proposal"])


def persist(
    db: sqlite3.Connection,
    proposal: Facts,
    approval: Facts,
    *,
    action_timestamp_utc: str,
    receipt_ref: str,
    home: str | None,
    delta: dict[str, str | None] | None,
) -> Facts:
    """Caller owns the immediate transaction, admission checks and rollback on any failure."""
    try:
        request = proposal["request"]
        subject = request["target_subject_id"]
        before = int(proposal["expected_revision"])
        if not db.in_transaction or preference(db, subject) != (before, home):
            raise inconsistent()
        change = _change(proposal)
        changed = delta is not None
        receipt = _receipt(proposal, changed, action_timestamp_utc)
        result = receipt["result_identity_facts"]
        actor, rid = receipt["actor_subject_id"], receipt["command_receipt_id"]
        link = {
            "contract_version": "spine.trusted-agent-travel-evidence.v1",
            "proposal": proposal,
            "approval": approval,
            "actor_subject_id": actor,
            "executor_subject_id": actor,
            "command_receipt_id": rid,
            "audit_id": result["audit_id"],
            "semantic_facts_hash": receipt["semantic_facts_hash"],
            "action_timestamp_utc": action_timestamp_utc,
            "revision": result["revision"],
            "period_revision": result["revision"] if changed else proposal["selected_period_revision"],
            "changed": changed,
            "receipt_ref": receipt_ref,
        }
        contracts.validate("evidence", link)
        _check_selector(db, link)
        insert_command_receipt(db, receipt)
        db.execute(
            """INSERT INTO subject_timezone_audit
               (audit_id,command_receipt_id,subject_id,actor_subject_id,authority,action_timestamp_utc,
                before_revision,after_revision,change_json,travel_link_receipt_id)
               VALUES (?,?,?,?,'trusted_agent_travel',?,?,?,?,?)""",
            (result["audit_id"], rid, subject, actor, action_timestamp_utc, before, result["revision"], canonical_json_text(change), rid),
        )
        if changed:
            mutations.append(db, subject, before + 1, home, result["audit_id"], delta, adding=change["kind"] == "add_period")
        db.execute(
            "INSERT INTO trusted_agent_travel_links(command_receipt_id,command_id,receipt_ref,evidence_json) VALUES (?,?,?,?)",
            (rid, proposal["command_id"], receipt_ref, canonical_json_text(link)),
        )
        if _lookup(db, proposal["command_id"]) != link:
            raise inconsistent()
        return link
    except sqlite3.IntegrityError:
        raise sqlite3.IntegrityError("Travel evidence constraint failed.") from None
    except _INVALID:
        raise inconsistent() from None
