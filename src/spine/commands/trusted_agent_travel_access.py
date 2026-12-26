"""SPINE-114: private travel authority and read-only proposals, in the caller's snapshot."""

import json
import sqlite3
from copy import deepcopy
from typing import Any

from spine.core import subject_timezone_contracts as local
from spine.core import trusted_agent_travel_contracts as contract
from spine.core.errors import SpineValidationError
from spine.core.request_values import require_utc_z
from spine.core.schedule import resolve_local_instant
from spine.ledger import subject_timezone_mutations as mutations
from spine.ledger import subject_timezone_reads as reads
from spine.ledger import trusted_agent_travel_evidence as evidence
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.trusted_agent_travel_storage import MANAGE, TRAVEL, _scope

type Facts = dict[str, Any]


class TravelRefusal(Exception):
    """The host may disclose only the projection, subject to its independent route gate."""

    def __init__(self, outcome: str = "denied", *, field: str | None = None):
        super().__init__(outcome)
        self.response = {"contract_version": contract.REPLY, "outcome": outcome}
        if field:
            self.response["field"] = field
        if outcome == "unusable_reference":
            self.response["message"] = "I can't use that reference. Please manage the travel period privately."


def _member(db: sqlite3.Connection, group: str, subject: str, kind: str, now: str) -> tuple[Facts, str]:
    # D-01: an active exact-group roster row even for a supplied ID. Never
    # substitute another group; keep the version that made this row effective.
    rows = db.execute(
        """SELECT m.membership_id,m.current_revision,m.role,p.display_name,h.revision AS sealed
           FROM subject_memberships m JOIN subjects p USING(subject_id)
           LEFT JOIN subject_membership_revisions h ON h.membership_id=m.membership_id
             AND h.revision=m.current_revision AND h.role=m.role AND h.status=m.status
             AND h.starts_at_utc=m.starts_at_utc AND h.ends_at_utc IS m.ends_at_utc
           WHERE m.group_id=? AND m.subject_id=? AND p.subject_kind=? AND p.status='active'
             AND m.status='active' AND m.starts_at_utc<=? AND (m.ends_at_utc IS NULL OR m.ends_at_utc>?)
           LIMIT 2""",
        (group, subject, kind, now, now),
    ).fetchall()
    if len(rows) != 1 or rows[0]["sealed"] is None:
        raise TravelRefusal()
    row = rows[0]
    return {"membership_id": row["membership_id"], "revision": str(row["current_revision"]), "role": row["role"]}, row["display_name"]


def _source(db: sqlite3.Connection, admission: Facts, now: str, pinned: Facts | None) -> Facts:
    require_utc_z("authority clock", now)
    contract.validate("admission", admission)
    binding = admission["binding"]
    group, agent = binding["owner_group_id"], binding["agent_subject_id"]
    state = db.execute(
        """SELECT s.* FROM ledger_access_state s
           JOIN subjects p ON p.subject_id=? AND p.status='active' AND p.subject_kind='person'
           JOIN subject_groups g ON g.group_id=? AND g.status='active'
           JOIN adopted_access_groups a ON a.group_id=g.group_id
           WHERE s.singleton_id=1 AND s.mode='multi_user' AND s.identity_mode='trusted_identity'""",
        (admission["requester"]["subject_id"], group),
    ).fetchone()
    if (
        state is None
        or state["ledger_id"] != binding["ledger_instance_id"]
        or state["ledger_id"] != read_ledger_instance_id(db)
        or state["realm_id"] != binding["realm_id"]
        or str(state["recovery_epoch"]) != binding["recovery_epoch"]
    ):
        raise TravelRefusal()
    member, _ = _member(db, group, agent, "agent", now)
    if member["role"] != "member":
        raise TravelRefusal()

    # Only the initial choice ranks grants. In-flight changes must retain
    # the exact pin, not switch to a newly eligible or replacement grant.
    selection = "AND g.grant_id=:pin" if pinned is not None else "ORDER BY g.grant_id COLLATE BINARY LIMIT 1"
    grant = db.execute(
        f"""SELECT g.grant_id,g.current_revision FROM access_grants g
            JOIN access_grant_operations o ON o.grant_id=g.grant_id AND o.revision=g.current_revision
            JOIN access_grant_revisions h ON h.grant_id=g.grant_id AND h.revision=g.current_revision
              AND h.status=g.status AND {_scope("h")} IS {_scope("g")}
            WHERE g.resource_kind=:resource AND g.resource_id=:group AND g.resource_owner_revision=1
              AND g.grantee_kind='subject' AND g.grantee_subject_id=:agent AND g.grantee_group_id IS NULL
              AND g.status='active' AND g.current_revision=1 AND o.operation=:operation
              AND g.starts_at_utc<=:now AND (g.ends_at_utc IS NULL OR g.ends_at_utc>:now) AND h.changed_at_utc<=:now
              {selection}""",
        {
            "group": group,
            "agent": agent,
            "resource": TRAVEL,
            "operation": MANAGE,
            "now": now,
            "pin": pinned["grant_id"] if pinned is not None else None,
        },
    ).fetchone()
    if grant is None:
        raise TravelRefusal()
    authority = {
        "access_epoch": str(state["access_epoch"]),
        "agent_membership": member,
        "grant_id": grant["grant_id"],
        "grant_revision": str(grant["current_revision"]),
        "operation": MANAGE,
    }
    # A source-only check must not let epoch drift mask a stale selector.
    # Full checks (including every proposal) pin all fields.
    if pinned is not None and any(pinned.get(k) != authority[k] for k in authority.keys() - {"access_epoch"}):
        raise TravelRefusal()
    return authority


def authorize(
    db: sqlite3.Connection,
    admission: Facts,
    now: str,
    *,
    target: str | None = None,
    pinned: Facts | None = None,
    label: str | None = None,
) -> Facts:
    """Check current authority; pass the original authority only up to the commit fence."""
    try:
        authority = _source(db, admission, now, pinned)
        if target is not None:
            member, name = _member(db, admission["binding"]["owner_group_id"], target, "person", now)
            if label is not None and label != name:
                raise TravelRefusal()
            authority["target_membership"] = member
        if target is not None and pinned is not None and authority != pinned:
            raise TravelRefusal()
        return authority
    except (SpineValidationError, sqlite3.Error, KeyError, TypeError, ValueError):
        raise TravelRefusal() from None


def _selection(db: sqlite3.Connection, request: Facts) -> sqlite3.Row:
    selector = request["instruction"]["selector"]
    contract.validate("receiptRef", selector)
    link = evidence.by_selector(db, selector)
    if link is None:
        raise TravelRefusal()
    original = link["proposal"]["request"]
    if original["instruction"]["kind"] == "withdraw_period" or not contract.same_scope(original, request):
        raise TravelRefusal()
    selected = reads.current_period(db, request["target_subject_id"], link["proposal"]["period_id"])
    if not selected or selected["status"] != "live" or str(selected["revision"]) != link["period_revision"]:
        raise TravelRefusal()
    return selected


def _missing_choice(instruction: Facts) -> str | None:
    """Missing choices can be clarified; independently invalid edits cannot."""
    kind = instruction["kind"]
    if kind not in ("add_period", "correct_period", "withdraw_period") or instruction.keys() - {"kind", "selector", "period"}:
        raise TravelRefusal()
    if kind == "withdraw_period":
        if "period" in instruction:
            raise TravelRefusal()
        return None
    if kind == "add_period" and "selector" in instruction:
        raise TravelRefusal()
    if "period" not in instruction:
        return "dates"
    period = instruction["period"]
    if not isinstance(period, dict) or period.keys() - {"start", "end", "timezone"}:
        raise TravelRefusal()
    if "timezone" not in period:
        return "destination"
    if not ({"start", "end"} & period.keys()):
        return "dates"
    for side in ("start", "end"):
        if side not in period:
            return side
    local.validate("periodInput", period)
    return None


def _prepare(db: sqlite3.Connection, target: str, home: str | None, change: Facts, frozen: bool) -> Facts | None:
    local.validate("change", change)
    try:
        return mutations.prepare(db, target, home, change)[1]
    except SpineValidationError as exc:
        # Only a skipped/repeated local boundary can be clarified. Invalid
        # zones, unavailable versions or drift on a frozen proposal deny.
        if not frozen and exc.code == "time_unresolved":
            for side in ("start", "end"):
                value = change["period"][side]
                if value["kind"] == "zoned_local":
                    result = resolve_local_instant(
                        value["local_date"] + "T" + value["local_time"],
                        timezone=value["timezone"],
                        timezone_database_version=value["timezone_database_version"],
                    )
                    if result is None or result.resolution_kind != "unambiguous":
                        raise TravelRefusal("clarify", field=side) from None
        raise


def _interval(row: Facts | sqlite3.Row) -> Facts:
    period = json.loads(row["period_json"])
    return {
        "timezone": period["timezone"],
        **{side: json.loads(raw) if (raw := row[side + "_conversion_json"]) else period[side] for side in ("start", "end")},
    }


def proposal(
    db: sqlite3.Connection,
    request: Facts,
    now: str,
    *,
    pinned: Facts | None = None,
) -> tuple[Facts, str | None, Facts | None]:
    """Accept only host-selected IDs. Before normalization absence means an unresolved choice."""
    try:
        admission, instruction = request["admission"], request["instruction"]
        binding = admission["binding"]
        authority = _source(db, admission, now, pinned["authority"] if pinned is not None else None)
        target = request.get("target_subject_id")
        edit = instruction["kind"] in ("correct_period", "withdraw_period")
        supplied = edit and "selector" in instruction
        selected = None
        # §4: an unusable supplied selector hides even combined structural
        # and target faults. Never use a receipt to infer an unresolved target.
        try:
            if target is not None:
                member, name = _member(db, binding["owner_group_id"], target, "person", now)
                authority["target_membership"] = member
            if supplied:
                selected = _selection(db, request)
        except (TravelRefusal, SpineValidationError, sqlite3.Error, KeyError, TypeError, ValueError):
            if supplied:
                raise TravelRefusal("unusable_reference") from None
            raise
        contract.check_choices(request)
        if request.keys() - {"contract_version", "admission", "instruction", "target_subject_id"} or (
            request["contract_version"] != "spine.trusted-agent-travel-request.v1"
        ):
            raise TravelRefusal()
        missing = _missing_choice(instruction)
        if target is None:
            raise TravelRefusal("clarify", field="person")
        if edit and not supplied:
            raise TravelRefusal("clarify", field="reference")
        if missing:
            raise TravelRefusal("clarify", field=missing)
        contract.validate("request", request)
        command = contract.command_id(admission)
        pid = selected["period_id"] if selected else contract.period_id(command)
        revision, home = reads.preference(db, target)
        change = {k: v for k, v in instruction.items() if k != "selector"} | {"period_id": pid}
        delta = _prepare(db, target, home, change, pinned is not None)
        if delta is not None and revision == 2**63 - 1:
            raise TravelRefusal()
        # Withdrawal and unchanged corrections preserve the original interval.
        source = delta if delta is not None else selected
        if source is None:
            raise TravelRefusal()
        snapshot = {
            "contract_version": "spine.trusted-agent-travel-proposal.v1",
            "command_id": command,
            "request": deepcopy(request),
            "authority": authority,
            "target_label": name,
            "expected_revision": str(revision),
            "period_id": pid,
            "selected_period_revision": str(selected["revision"]) if selected else None,
            "interval": _interval(source),
        }
        contract.validate("proposal", snapshot)
        if pinned is not None and snapshot != pinned:
            raise TravelRefusal()
        return snapshot, home, delta
    except (SpineValidationError, sqlite3.Error, KeyError, TypeError, ValueError, OverflowError):
        raise TravelRefusal() from None
