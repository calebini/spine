"""Ledger side of SPINE-113. Host correlation and same-chat verification are separate gates."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from typing import Any

from spine.commands import core
from spine.commands.people_runtime import PeopleBudget
from spine.commands.subject_timezone_access import has_use_grant
from spine.commands.subject_timezone_admission import denied
from spine.core.errors import SpineValidationError
from spine.core.request_values import require_utc_z
from spine.ledger.identity import read_ledger_instance_id
from spine.services.notification_profile_application import prepare_schedule_create_profile
from spine.services.people_directory import PeopleDirectory
from spine.services.schedule_delivery import resolve_delivery
from spine.services.schedule_policies import normalize_policies
from spine.web.errors import WebError
from spine.web.people_schedule_service import PeopleSchedulePermissions, ProtectedScheduleRendering
from spine.web.permissions import owner
from spine.web.service import WebService

_CREATE = "schedule.create"


def _identity(db: sqlite3.Connection, initiator: dict, at: str) -> dict[str, Any]:
    require_utc_z("authority clock", at)
    binding = initiator["binding"]
    if (
        initiator["mode"] != "trusted_agent"
        or binding["ledger_instance_id"] != read_ledger_instance_id(db)
        or binding["mode"] != "multi_user"
        or binding["identity_mode"] != "trusted_identity"
        or binding["channel"] != "whatsapp"
        or binding["reply_audience"] != "same_conversation"
    ):
        raise denied()
    # The observed person must still exist, but never contributes privileges.
    rows = db.execute(
        """SELECT a.subject_id,s.access_epoch,s.ledger_id,s.realm_id,s.recovery_epoch,m.role
           FROM ledger_access_state s
           JOIN subjects a ON a.subject_id=? AND a.subject_kind='agent' AND a.status='active'
           JOIN subjects p ON p.subject_id=? AND p.subject_kind='person' AND p.status='active'
           JOIN subject_memberships m ON m.subject_id=a.subject_id AND m.group_id=?
           JOIN adopted_access_groups g ON g.group_id=m.group_id
           JOIN subject_groups h ON h.group_id=m.group_id AND h.status='active'
           WHERE s.singleton_id=1 AND s.mode='multi_user' AND s.identity_mode='trusted_identity'
             AND m.status='active' AND m.starts_at_utc<=? LIMIT 2""",
        (binding["agent_subject_id"], initiator["requester"]["subject_id"], binding["owner_group_id"], at),
    ).fetchall()
    if (
        len(rows) != 1
        or rows[0]["role"] != "member"
        or rows[0]["realm_id"] != binding["realm_id"]
        or str(rows[0]["recovery_epoch"]) != binding["recovery_epoch"]
    ):
        raise denied()
    return dict(rows[0])


def check_binding(db: sqlite3.Connection, initiator: dict, at: str) -> None:
    """Cheap ledger gate even when no schedule has been proposed yet."""
    _identity(db, initiator, at)


class AgentPermissions(PeopleSchedulePermissions):
    """Reuse protected predicates, not account selection, self or operator authority."""

    def __init__(self, db: sqlite3.Connection, initiator: dict, budget: PeopleBudget, at: str) -> None:
        self._initiator = initiator
        binding = initiator["binding"]
        group = binding["owner_group_id"]
        self.owner_scope = {"owner_kind": "subject_group", "owner_group_id": group}
        self.delivery_target: dict[str, Any] = {}
        self._planning_item: str | None = None
        super().__init__(db, binding["agent_subject_id"], at, budget)
        # A second group, even one this agent owns, cannot raise this ceiling.
        self.groups = {group: "member"}

    def _select_identity(self, actor: str) -> dict[str, Any]:
        current = _identity(self.db, self._initiator, self.now)
        if current["subject_id"] != actor:
            raise denied()
        return current

    def route(self, route_id: str, *, release_owner: dict | None = None) -> dict:
        if self.delivery_target and self.delivery_target["delivery_target_id"] != route_id:
            raise denied()
        row = super().route(route_id, release_owner=release_owner)
        if owner(row) != self.owner_scope or row["channel"] != "whatsapp" or row["status"] != "active":
            raise denied()
        self.delivery_target = row
        return row

    def item(self, item_id: str, *, edit: bool = False) -> dict:
        # Rendering asks for edit as part of prospective creation. During the
        # precommit re-evaluation the new owner has already been inserted: only
        # evaluate that exact prospective item, never confer a lasting edit.
        if edit and item_id == self._planning_item and self.prospective_owner_for(item_id):
            return self.prospective
        return super().item(item_id, edit=edit)

    def prepare(self, request: dict, defaults: Mapping[str, object]) -> None:
        """Check the effective route, catalog selections and all reminder effects without writes."""
        delivery = resolve_delivery(request["delivery"], ledger=self.db, defaults=defaults)
        explicit = {"resolution": "explicit", "delivery_target_id": delivery["delivery_target_id"]}
        resolved = {**request, "delivery": {**request["delivery"], "target": explicit}}
        WebService.request_references(self, resolved, self.owner_scope)
        item_id = self.prospective["item_id"]
        item = request["item"]
        rendering = agent_rendering(self.db, request, self, self.budget, self.owner_scope)
        prepared = prepare_schedule_create_profile(
            self.db,
            item=item,
            item_id=item_id,
            item_type=item["item_type"],
            notification_plan=rendering.plan(request["notification_plan"]),
            command_id=request["command_id"],
            actor_subject_id=self.subject,
            created_at_utc=request["created_at_utc"],
        )
        self.references(prepared["projection"], release_owner=self.owner_scope, use_catalog=True)
        policies = normalize_policies(
            prepared["reminders"],
            item_id=item_id,
            item_type=item["item_type"],
            recurring=False,
            command_id=request["command_id"],
            created_at_utc=request["created_at_utc"],
            delivery=delivery,
        )
        self._planning_item = item_id
        try:
            rendering.prepare(prepared, policies, item_id, item["item_type"])
        finally:
            self._planning_item = None


class _AgentRendering(ProtectedScheduleRendering):
    def _creator_entitlement(self, scope):
        # Use the normal owner/header/history/epoch transaction, but the
        # observed requester and the agent both lack creator-derived rights.
        return None


def agent_rendering(db, request, permission, budget, scope):
    if scope != permission.owner_scope or request["actor_subject_id"] != permission.subject:
        raise denied()
    return _AgentRendering(db, _CREATE, request, permission, budget, create_scope=scope)


def _fresh(db, initiator, request, budget, at, defaults, *, inserted=False):
    p = AgentPermissions(db, initiator, budget, at)
    target = request["scheduled_time"]["subject_id"]
    if (
        request["actor_subject_id"] != p.subject
        or not p.scope(p.owner_scope)
        or not db.execute("SELECT 1 FROM subjects WHERE subject_id=? AND status='active' AND subject_kind='person'", (target,)).fetchone()
        or not has_use_grant(db, p.subject, target, at)
    ):
        raise denied()
    people = PeopleDirectory(db, budget, observed_at_utc=at, subject=p.subject)
    people.admit(tuple(next(iter(request["people"].values()))), owner=p.owner_scope)
    item_id = core._derived_id(_CREATE, request["command_id"], "item", "/item")
    p.prospective = {
        **p.owner_scope,
        "owner_subject_id": None,
        "item_id": item_id,
        "creator_entitlement_subject_id": None,
        "current_revision": 1,
        "created_by_command_id": request["command_id"],
    }
    if inserted:
        persisted = p.item(item_id)
        if any(persisted[k] != v for k, v in p.prospective.items()):
            raise denied()
    elif db.execute("SELECT 1 FROM coordination_items WHERE item_id=?", (item_id,)).fetchone():
        raise denied()
    p.prepare(request, defaults)
    return p


def authorize(db, initiator, request, budget, at, *, defaults=None) -> AgentPermissions:
    try:
        return _fresh(db, initiator, request, budget, at, defaults or {})
    except (WebError, SpineValidationError):
        raise denied() from None


def recheck(db, initiator, request, permission, budget, at, result, *, defaults=None) -> AgentPermissions:
    """Revalidate the complete proposal and its realized effects before commit."""
    try:
        p = _fresh(db, initiator, request, budget, at, defaults or {}, inserted=True)
        if (
            p.identity != permission.identity
            or p.delivery_target != permission.delivery_target
            or result["item_id"] != p.prospective["item_id"]
            or result["current_version"] != "1"
        ):
            raise denied()
        p.references(result, release_owner=p.owner_scope)
        rows = db.execute(
            """SELECT delivery_target_id FROM notification_policies WHERE item_id=? AND version=1
               AND status='active' LIMIT 33""",
            (result["item_id"],),
        ).fetchall()
        if not 1 <= len(rows) <= 32 or len(rows) != len(result["policies"]):
            raise denied()
        for row in rows:
            p.route(row[0], release_owner=p.owner_scope)
        return p
    except (WebError, SpineValidationError):
        raise denied() from None


def authorize_replay(db, initiator, receipt, budget, at) -> AgentPermissions:
    """Current disclosure of immutable evidence. Never convert or exercise a use grant."""
    try:
        p = AgentPermissions(db, initiator, budget, at)
        facts = receipt["result_identity_facts"]
        current = p.item(receipt["item_id"])
        original = db.execute(
            """SELECT * FROM item_access_owner_revisions WHERE item_access_owner_id=? AND revision=1""",
            (current["item_access_owner_id"],),
        ).fetchone()
        if (
            receipt["command"] != _CREATE
            or receipt["actor_subject_id"] != p.subject
            or facts["item_id"] != receipt["item_id"]
            or owner(current) != p.owner_scope
            or original is None
            or owner(dict(original)) != p.owner_scope
            or original["creator_entitlement_subject_id"] is not None
            or original["changed_by_subject_id"] != p.subject
            or original["created_by_command_id"] != receipt["command_id"]
            or original["command_receipt_id"] != receipt["command_receipt_id"]
        ):
            raise denied()
        p.references(facts)
        destination = facts["delivery"]
        if (
            destination["recipient_kind"] != "subject_group"
            or destination["recipient_group_id"] != p.owner_scope["owner_group_id"]
            or any(destination[k] != p.delivery_target[k] for k in ("delivery_target_id", "channel", "adapter_name", "target_ref"))
        ):
            raise denied()
        return p
    except (WebError, SpineValidationError):
        raise denied() from None
