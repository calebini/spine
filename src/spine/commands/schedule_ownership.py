"""Trusted-local owned schedule envelopes. Inner scheduling contracts stay closed."""

import sqlite3
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from spine.commands.context import CommandContext
from spine.commands.subject_timezone_keys import read_private_object
from spine.core.command_facts import receipt_id
from spine.core.errors import SpineValidationError
from spine.core.hashing import command_derived_id, hash_canonical_json
from spine.core.mutation_effects import LocalOwnerPropagation, OwnerSnapshot
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.notification_profiles import require_owner_exists
from spine.ledger.owner_mutations import insert_item_owner, record_item_owner_history
from spine.ledger.ownership import valid_identifier
from spine.services.mutation_propagation import propagate, reserve_local_owner_epoch

CREATE = "spine.owned-schedule-create.v1"
SHOW = "spine.owned-schedule-show.v1"
RESOLVE = "spine.schedule-owner-resolve.v1"
BASES = tuple(f"spine.schedule-create.v{i}" for i in range(2, 7))


def valid_scope(scope: Any) -> bool:
    if not isinstance(scope, dict) or scope.get("owner_kind") not in ("subject", "subject_group"):
        return False
    key = "owner_subject_id" if scope["owner_kind"] == "subject" else "owner_group_id"
    return scope.keys() == {"owner_kind", key} and valid_identifier(scope[key])


def authorize(context: CommandContext, actor: str) -> None:
    db = context.ledger
    denied = SpineValidationError("access_denied:owner_scope", "Schedule ownership is not authorized.")
    try:
        config = read_private_object(context.schedule_owner_config)
    except SpineValidationError:
        raise denied from None
    scopes = config.get("allowed_owner_scopes")
    if (
        not valid_identifier(actor)
        or config.keys() != {"contract_version", "ledger_instance_id", "actor_subject_id", "allowed_owner_scopes"}
        or config["contract_version"] != "spine.schedule-owner-access.v1"
        or config["ledger_instance_id"] != read_ledger_instance_id(db)
        or config["actor_subject_id"] != actor
        or not isinstance(scopes, list)
        or not all(map(valid_scope, scopes))
        or context.schedule_owner not in scopes
        or not db.execute("SELECT 1 FROM subjects WHERE subject_id=? AND status='active'", (actor,)).fetchone()
    ):
        raise denied


def owner_id(command_id: str) -> str:
    return command_derived_id(
        prefix="item_access_owner",
        command="schedule.create",
        command_id=command_id,
        row_role="item_access_owner",
        request_path="/owner_scope",
    )


def evidence_matches(db: sqlite3.Connection, receipt: Mapping[str, Any]) -> bool:
    intent = receipt["semantic_facts"]
    scope = intent.get("owner_scope")
    if (
        intent.get("ownership_contract") != CREATE
        or not valid_scope(scope)
        or receipt["result_identity_facts"].get("owner_scope") != scope
        or hash_canonical_json(intent) != receipt["semantic_facts_hash"]
    ):
        return False
    # Compare revision one, even if a future operator changes the current header.
    row = db.execute(
        """SELECT item_id,owner_kind,owner_subject_id,owner_group_id,creator_entitlement_subject_id,
                  created_by_command_id,changed_at_utc,changed_by_subject_id,command_receipt_id
           FROM item_access_owner_revisions WHERE item_access_owner_id=? AND revision=1""",
        (owner_id(receipt["command_id"]),),
    ).fetchone()
    return row is not None and tuple(row) == (
        receipt["item_id"],
        scope["owner_kind"],
        scope.get("owner_subject_id"),
        scope.get("owner_group_id"),
        None,
        receipt["command_id"],
        receipt["action_timestamp_utc"],
        receipt["actor_subject_id"],
        receipt["command_receipt_id"],
    )


def persist(
    db: sqlite3.Connection, scope: dict[str, str], item_id: str, command_id: str, actor: str, at: str
) -> None:
    identity = owner_id(command_id)
    reserve_local_owner_epoch(db)
    insert_item_owner(
        db,
        OwnerSnapshot(
            item_id,
            identity,
            1,
            scope["owner_kind"],
            scope.get("owner_subject_id"),
            scope.get("owner_group_id"),
            None,
            command_id,
        ),
    )
    record_item_owner_history(db, identity, actor, at, receipt_id("schedule.create", command_id))
    propagate(db, ownership=LocalOwnerPropagation(identity))


def bind(intent: dict[str, Any], context: CommandContext) -> None:
    if context.schedule_owner is not None:
        intent.update(ownership_contract=CREATE, owner_scope=context.schedule_owner)


def execute(command: str, envelope: Mapping[str, Any], context: CommandContext) -> dict[str, Any]:
    from spine.commands.core import handle

    preview = command == "subject_timezone.resolve"
    scope, request = envelope.get("owner_scope"), envelope.get("request")
    if (
        envelope.keys() != {"contract_version", "owner_scope", "request"}
        or not valid_scope(scope)
        or not isinstance(request, dict)
        or request.get("contract_version") not in BASES
        or (preview and request["contract_version"] != "spine.schedule-create.v6")
    ):
        raise SpineValidationError(
            "invalid_request:owner_scope", "Expected one owner and a supported schedule request."
        )
    if (
        context.transport_metadata not in ({}, {"adapter": "cli"})
        or context.ledger.in_transaction
        or context.people_authoring
        or context.rendering_authoring
        or getattr(context.subject_timezone_admission, "account_id", None) is not None
    ):
        raise SpineValidationError("access_denied:owner_scope", "Trusted-local schedule admission required.")
    if not getattr(context.ledger, "_calendar_index_enabled", False):
        raise SpineValidationError("environment_failure:calendar_index", "Calendar indexing is required.")
    bound = replace(context, schedule_owner=dict(scope))
    authorize(bound, request.get("actor_subject_id"))
    if preview:
        require_owner_exists(context.ledger, scope)
        return handle(
            command, {"contract_version": "spine.subject-timezones.v1", "proposed_create": request}, bound
        )
    result = handle(command, request, bound)
    if not result["ok"]:
        return result
    return {
        "ok": True,
        "command": command,
        "response_contract": "spine.owned-schedule-create-response.v1",
        "receipt_contract": "spine.owned-schedule-create-receipt.v1",
        "owner_scope": bound.schedule_owner,
        "result": result,
        **({"dry_run": True} if context.dry_run else {}),
    }


def show(request: Mapping[str, Any], context: CommandContext) -> dict[str, Any]:
    from spine.commands.core import handle
    from spine.commands.task_completion_reads import schedule_read_snapshot

    inner = request.get("request")
    if context.transport_metadata not in ({}, {"adapter": "cli"}):
        raise SpineValidationError("access_denied:owner_scope", "Trusted-local schedule read required.")
    if (
        request.keys() != {"contract_version", "request"}
        or not isinstance(inner, dict)
        or inner.get("contract_version")
        not in ("spine.schedule-show.v1", "spine.schedule-show.v2", "spine.schedule-show.v3")
    ):
        raise SpineValidationError("invalid_request:request", "Expected a versioned schedule.show request.")
    with schedule_read_snapshot(context.ledger):
        result = handle("schedule.show", inner, context)
        if not result["ok"]:
            return result
        row = context.ledger.execute(
            "SELECT owner_kind,owner_subject_id,owner_group_id FROM item_access_owners WHERE item_id=?",
            (inner["item_id"],),
        ).fetchone()
        scope = {k: v for k, v in dict(row).items() if v is not None} if row else None
        return {
            "ok": True,
            "command": "schedule.show",
            "response_contract": SHOW,
            "owner_scope": scope,
            "result": result,
        }
