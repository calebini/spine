"""Internal direct v3 timing authoring. Not admitted by public dispatch."""

import re
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from dataclasses import replace

from spine.commands import core
from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json
from spine.core.task_completion_reminders import AUTHORING
from spine.core.task_completion_reminders import normalize_task_completion_policy as normalize_task_completion_policy
from spine.core.task_completion_reminders import revise_task_completion_policy as revise_task_completion_policy
from spine.ledger.receipts import get_command_receipt
from spine.ledger.task_completion_policies import require_standalone_open
from spine.ledger.transactions import LedgerConnection

RESPONSE = "spine.notification-schedule-authoring-response.v3"
_FIELDS = frozenset(
    {
        "ok",
        "command",
        "response_contract",
        "command_receipt_id",
        "item_id",
        "target_version",
        "current_version",
        "audit_id",
        "notification_policy_id",
        "notification_intent_id",
        "notification_schedule_id",
        "normalized_notification_schedule_hash",
        "notification",
        "effect",
        "created",
        "updated",
        "disabled",
    }
)


def require_open_task(db, item):
    require_standalone_open(db, item["item_id"], int(item["current_version"]))


def check_policy_family(policy, lifecycle):
    if (policy["target"]["anchor_role"] == "task_lifecycle") != lifecycle:
        raise SpineValidationError("unsupported_contract_version:contract_version", "selector cannot operate on this timing family")


def check_replay_family(receipt, lifecycle):
    if (receipt["semantic_facts"].get("contract_version") == AUTHORING) != lifecycle:
        raise SpineValidationError("semantic_conflict:command_id", "receipt belongs to a different timing family")


def timing_facts(policy, effect):
    return {
        "effect": effect,
        "response_contract": RESPONSE,
        "notification": {"authoring_contract": AUTHORING, **{k: policy[k] for k in ("target", "schedule", "late_handling")}},
    }


def pin_direct_request(semantic):
    # Older reminder receipts use subset matching. Dropping an optional v3
    # input on replay must not turn a different request into an exact replay.
    return {**semantic, "direct_request_digest": hash_canonical_json(semantic)}


def timing_patch(patch):
    notification = patch["notification"]
    if (
        not isinstance(notification, Mapping)
        or set(notification) != {"authoring_contract", "target", "schedule", "late_handling"}
        or notification["authoring_contract"] != AUTHORING
        or notification["target"] != {"application_scope": "item", "anchor_role": "task_lifecycle"}
        or notification["late_handling"] != {"kind": "skip"}
    ):
        raise SpineValidationError("invalid_request:patch.notification", "timing replacement requires a complete lifecycle definition")
    return {k: v for k, v in patch.items() if k != "notification"} | {k: notification[k] for k in ("target", "schedule", "late_handling")}


def _validate(request):
    if request.get("contract_version") != AUTHORING:
        raise SpineValidationError("unsupported_contract_version:contract_version", "this mutation requires the exact v3 selector")
    version = request.get("target_version")
    if not isinstance(version, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", version) or int(version) > 2**63 - 1:
        raise SpineValidationError("invalid_request:target_version", "expected a positive decimal version string")
    if "if_absent" in request and not isinstance(request["if_absent"], bool):
        raise SpineValidationError("invalid_request:if_absent", "expected a boolean")
    if "reason_code" in request:
        core._required_str(request, "reason_code")
    patch = request.get("patch")
    if isinstance(patch, Mapping):
        for field in set(patch) - {"notification"}:
            core._required_str(patch, field)
        if {"recipient_kind", "recipient_subject_id", "recipient_group_id"} & patch.keys():
            _validate_recipient(patch)
    if "recipient_kind" in request:
        _validate_recipient(request)


def _validate_recipient(value):
    kind = value.get("recipient_kind")
    expected = {"subject": "recipient_subject_id", "subject_group": "recipient_group_id"}.get(kind) if isinstance(kind, str) else None
    if expected is None or value.keys() & {"recipient_subject_id", "recipient_group_id"} != {expected}:
        raise SpineValidationError("invalid_request:recipient_kind", "expected one matching recipient discriminant and identifier")
    core._required_str(value, expected)


def _run(command, request, context, *, preview):
    handlers = {
        "reminder.create": core._handle_reminder_create,
        "reminder.edit": core._handle_reminder_edit,
        "reminder.disable": core._handle_reminder_disable,
    }
    if command not in handlers:
        raise SpineValidationError("invalid_request:command", "not a direct lifecycle reminder command")
    with context.ledger.atomic_command():
        replay = preview and get_command_receipt(context.ledger, core._required_str(request, "command_id")) is not None
        result = handlers[command](request, context, lifecycle=True)
        if not result.get("ok"):
            raise core._CommandRejected(result)
        response = {k: v for k, v in result.items() if k in _FIELDS}
        if preview and not replay:
            response["dry_run"] = True
        return response


def execute(command, request, context):
    """Run one private direct command through its existing mutation and receipt owner."""
    try:
        _validate(request)
        db = context.ledger
        if not isinstance(db, LedgerConnection) or db.in_transaction or context.rendering_authoring:
            raise SpineValidationError(
                "environment_failure:ledger", "requires an idle transaction-aware ledger without presentation authoring"
            )
        if not context.dry_run:
            return _run(command, request, context, preview=False)
        with closing(sqlite3.connect(":memory:", factory=LedgerConnection)) as preview:
            preview.row_factory = sqlite3.Row
            db.backup(preview)
            preview.execute("PRAGMA foreign_keys=ON")
            for name in ("facets", "renderings", "recurring_tasks"):
                if getattr(db, f"_{name}_enabled", False):
                    getattr(preview, f"enable_{name}")()
            return _run(command, request, replace(context, ledger=preview), preview=True)
    except core._CommandRejected as exc:
        return exc.result
    except SpineValidationError as exc:
        return core._validation_error(command, exc)
    except sqlite3.IntegrityError as exc:
        return core._error(command, "semantic_conflict", str(exc), "request")
    except sqlite3.Error:
        return core._error(command, "environment_failure", "ledger transaction could not complete", "ledger")
