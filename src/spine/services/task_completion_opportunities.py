"""Bounded lifecycle opportunity reads and selection. No writes or dispatch."""

import heapq
import re
import sqlite3
from collections.abc import Mapping
from datetime import datetime, timedelta
from itertools import islice
from typing import Any

from spine.core import command_errors, notification_cursor, request_values
from spine.core.command_context import CommandContext
from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json
from spine.core.notification_targets import target_from_anchor
from spine.core.notifications import expand_notification_policy
from spine.core.task_completion_opportunities import lifecycle_slots, opportunity_order, utc_order
from spine.core.task_completion_reminders import lifecycle_opportunity_id, lifecycle_slot_id
from spine.ledger.item_reads import hydrated_item
from spine.ledger.notifications import NotificationPolicyResolver, load_current_notification_policies, notification_policy_actionability
from spine.ledger.recurrence import load_current_recurrence_header
from spine.ledger.task_completion_history import SlotHistory

COMMAND = "notification.opportunities"
SELECTOR = "spine.notification-opportunities.v2"


def _lifecycle_row(item, policy, slot, actionable, reason):
    schedule = policy["schedule"]
    slot_key = lifecycle_slot_id(start_at_utc=schedule["start_at_utc"], interval_seconds=schedule["interval_seconds"], eligible_at_utc=slot)
    ident = lifecycle_opportunity_id(
        item_id=item["item_id"],
        notification_intent_id=policy["notification_intent_id"],
        normalized_notification_schedule_hash=policy["normalized_notification_schedule_hash"],
        notification_schedule_slot_key=slot_key,
        eligible_at_utc=slot,
    )
    status = item["detail"]["task_status"]
    lifecycle = "archived" if item["status"] == "archived" else ("completed" if status == "done" else status)
    recipient = "recipient_subject_id" if policy["recipient_kind"] == "subject" else "recipient_group_id"
    return {
        **{
            k: policy[k]
            for k in (
                "notification_intent_id",
                "notification_policy_id",
                "normalized_notification_schedule_hash",
                "item_id",
                "recipient_kind",
                "channel",
                "delivery_target_id",
                recipient,
            )
        },
        "notification_schedule_slot_key": slot_key,
        "notification_opportunity_id": ident,
        "source_item_version": str(policy["item_version"]),
        "eligible_at_utc": slot,
        "anchor_role": "task_lifecycle",
        "application_scope": "item",
        "lifecycle": lifecycle,
        "actionable": actionable,
        **({"reason_code": reason} if reason is not None else {}),
    }


def _diagnostic_order(row):
    return (
        0 if row["severity"] == "warning" else 1,
        row["diagnostic_code"],
        row["field"],
        row.get("eligible_at_utc", ""),
        row.get("source_id", ""),
    )


def _read(db, request, lifecycle_floor_utc, actionable_only, after):
    request_values.check_fields(
        COMMAND,
        request,
        {
            "contract_version",
            "item_id",
            "notification_intent_id",
            "range_start_utc",
            "range_end_utc",
            "evaluated_at_utc",
            "limit",
            "cursor",
            "include_diagnostics",
        },
    )
    if request.get("contract_version") != SELECTOR:
        raise SpineValidationError("unsupported_contract_version:contract_version", "this read requires the exact successor selector")
    item_id = request_values.required_str(request, "item_id")
    intent = request_values.required_str(request, "notification_intent_id") if "notification_intent_id" in request else None
    evaluated = request_values.timestamp(request, "evaluated_at_utc")
    start = request_values.timestamp(request, "range_start_utc")
    end = request_values.timestamp(request, "range_end_utc")
    if start >= end or datetime.fromisoformat(end) - datetime.fromisoformat(start) > timedelta(days=366):
        raise SpineValidationError("invalid_request:range_end_utc", "expected a positive range of at most 366 days")
    raw_limit = request_values.required_str(request, "limit")
    if len(raw_limit) > 4 or not raw_limit.isascii():
        raise SpineValidationError("invalid_request:limit", "limit must be a canonical decimal string from 1 through 1000")
    limit = notification_cursor.notification_limit(raw_limit)
    diagnostics_enabled = request.get("include_diagnostics", False)
    if not isinstance(diagnostics_enabled, bool):
        raise SpineValidationError("invalid_request:include_diagnostics", "expected a boolean")
    item = hydrated_item(db, item_id)
    if item["item_type"] != "task":
        raise SpineValidationError("wrong_item_type:item_id", "this successor is for standalone tasks")
    if load_current_recurrence_header(db, item_id=item_id) is not None:
        raise SpineValidationError("invalid_request:item_id", "recurrence is outside the task-lifecycle successor")
    policies = load_current_notification_policies(db, item_id=item_id, notification_intent_id=intent)
    states = [notification_policy_actionability(db, item=item, policy=policy) for policy in policies]
    facts = notification_cursor.notification_cursor_facts(
        item=item,
        policies=policies,
        recurrence=None,
        evaluated_at_utc=evaluated,
        notification_intent_id=intent,
        range_start_utc=start,
        range_end_utc=end,
        limit=raw_limit,
        include_diagnostics=diagnostics_enabled,
    )
    # No implicit wall clock: only explicit bindings. The internal write selector
    # additionally pins its supplied creation floor and actionable-only filter.
    facts.update(
        {
            "cursor_version": "spine.notification-opportunities-cursor.v2",
            "contract_version": SELECTOR,
            "selected_policies": [
                {
                    k: p[k]
                    for k in (
                        "notification_policy_id",
                        "normalized_notification_schedule_hash",
                        "contract_version",
                        "normalization_version",
                    )
                }
                | {"actionable": active, "reason_code": reason}
                for p, (active, reason) in zip(policies, states, strict=True)
            ],
            "lifecycle_floor": list(utc_order(lifecycle_floor_utc)) if lifecycle_floor_utc is not None else None,
            "actionable_only": actionable_only,
        }
    )
    # Bind the complete evidence set, without copying every policy into the wire token.
    facts = {k: facts[k] for k in ("cursor_version", "canonical_json_version")} | {"snapshot_sha256": hash_canonical_json(facts)}
    if "cursor" in request and (after is not None or not isinstance(request["cursor"], str) or len(request["cursor"]) > 1024):
        raise SpineValidationError("stale_cursor:cursor", "invalid opportunity cursor")
    decoded = notification_cursor.decode_notification_cursor(request.get("cursor"), expected=facts)
    if decoded is not None:
        after = tuple(decoded)
        try:
            request_values.timestamp({"cursor": after[0]}, "cursor")
        except SpineValidationError as exc:
            raise SpineValidationError("stale_cursor:cursor", "invalid opportunity ordering timestamp") from exc
        if not start <= after[0] < end or not re.fullmatch(r"notification_opportunity_[0-9a-f]{64}", after[1]):
            raise SpineValidationError("stale_cursor:cursor", "invalid opportunity ordering tuple")
    # 'after' is private advisory progress across moving windows, not a way for
    # a public cursor to evade its range/filter/version checks.
    seek = max(start, after[0]) if after else start
    page: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    history = SlotHistory(NotificationPolicyResolver(db, policies)) if actionable_only else None
    for policy, (active, reason) in zip(policies, states, strict=True):
        if seek >= end or (actionable_only and not active):
            continue
        cap = limit + (2 if after else 1)
        if policy["target"]["anchor_role"] == "task_lifecycle":
            timing = policy["schedule"]
            bounds = dict(
                start_at_utc=timing["start_at_utc"], interval_seconds=timing["interval_seconds"], cutoff_at_utc=timing.get("cutoff_at_utc")
            )
            lo = max((seek, evaluated, lifecycle_floor_utc or seek), key=utc_order)
            if history is not None:
                # Seek over the entire excluded prefix. A miss consumes no page capacity.
                lo = history.latest_success(policy, after=utc_order(lo)[0]) or lo
            slots = lifecycle_slots(**bounds, range_start_utc=lo, range_end_utc=end)
            if history is not None:
                slots = (t for t in slots if history.allows(policy, t))
            rows = [_lifecycle_row(item, policy, t, active, reason) for t in islice(slots, cap)]
            if diagnostics_enabled and seek < evaluated:
                skipped = lifecycle_slots(**bounds, range_start_utc=seek, range_end_utc=min(evaluated, end))
                diagnostics.extend(
                    {"severity": "info", "diagnostic_code": "late_slot_skipped", "field": "late_handling", "eligible_at_utc": t}
                    for t in islice(skipped, limit)
                )
        else:
            if policy["target"]["application_scope"] != "item" or not item["detail"].get("due_anchor"):
                raise SpineValidationError("semantic_conflict:item_id", "cannot establish the finite task target")
            target = target_from_anchor(item["detail"]["due_anchor"])
            late = policy["late_handling"]
            # Seek past expired candidates before imposing the opportunity budget.
            # Otherwise a dense late prefix can mask a still-actionable tail.
            grace = int(late.get("grace_seconds", "0"))
            eval_dt = datetime.fromisoformat(evaluated)
            delta = eval_dt - datetime.fromisoformat(seek)
            lo = seek if delta <= timedelta(seconds=grace) else (eval_dt - timedelta(seconds=grace)).isoformat().replace("+00:00", "Z")
            bounds = dict(
                targets=[target],
                evaluated_at_utc=evaluated,
                range_end_utc=end,
                policy_actionable=active,
                non_actionable_reason=reason,
                candidate_limit=cap,
            )
            # The actionable seek is a scheduling optimization, not a change to
            # finite evidence. Ask the frozen expander for the original bounded
            # page's diagnostics (including skipped slots) when its range differs.
            if diagnostics_enabled and lo != seek:
                original = expand_notification_policy(policy, range_start_utc=seek, include_diagnostics=True, **bounds)
                diagnostics.extend(original.diagnostics)
            if lo >= end:
                rows = []
            else:
                expanded = expand_notification_policy(
                    policy, range_start_utc=lo, include_diagnostics=diagnostics_enabled and lo == seek, **bounds
                )
                rows = [dict(row) for row in expanded.opportunities]
                diagnostics.extend(dict(row) for row in expanded.diagnostics)
        # Bound intermediate candidates across all policies, not just output.
        eligible_rows = (row for row in rows if after is None or opportunity_order(row) > after)
        page = list(islice(heapq.merge(page, eligible_rows, key=opportunity_order), limit + 1))
        if diagnostics:
            diagnostics = heapq.nsmallest(limit, diagnostics, key=_diagnostic_order)
    more = len(page) > limit
    page = page[:limit]
    cursor = (
        notification_cursor.encode_notification_cursor({**facts, "last_ordering_tuple": list(opportunity_order(page[-1]))})
        if more
        else None
    )
    return dict(
        ok=True,
        command=COMMAND,
        response_contract=SELECTOR,
        item_id=item_id,
        item_type="task",
        current_version=str(item["current_version"]),
        evaluated_at_utc=evaluated,
        range_start_utc=start,
        range_end_utc=end,
        limit=raw_limit,
        opportunities=page,
        has_more=more,
        next_cursor=cursor,
        diagnostics=diagnostics,
    )


def read_opportunities(
    context: CommandContext,
    request: Mapping[str, Any],
    *,
    lifecycle_floor_utc: str | None = None,
    actionable_only: bool = False,
    after: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """Evaluate one bounded page against one snapshot, sharing a caller's transaction if present."""
    db = context.ledger
    if db is None:
        return command_errors.error(COMMAND, "environment_failure", "transaction-aware ledger connection required", "ledger")
    owns_transaction = not db.in_transaction
    try:
        if owns_transaction:
            db.execute("BEGIN")
        return _read(db, request, lifecycle_floor_utc, actionable_only, after)
    except SpineValidationError as exc:
        return command_errors.validation_error(COMMAND, exc)
    except (sqlite3.Error, OverflowError) as exc:
        return command_errors.error(COMMAND, "environment_failure", str(exc))
    finally:
        if owns_transaction and db.in_transaction:
            db.rollback()
