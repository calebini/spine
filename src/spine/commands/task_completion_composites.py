"""Internal schedule operations shared by the trusted-local successor surface."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

from spine.commands.context import CommandContext
from spine.core.errors import SpineValidationError
from spine.core.task_completion_reminders import AUTHORING


def create(request: Mapping[str, Any], context: CommandContext, *, now: Callable[[], str]) -> dict[str, Any]:
    """Run the private v5 create under the existing composite transaction and replay owner."""
    from spine.commands import people_candidate

    return people_candidate.execute("schedule.create", request, context, completion_clock=now)


def update(request: Mapping[str, Any], context: CommandContext, *, now: Callable[[], str]) -> dict[str, Any]:
    """Run the private v5 timed task update with one materialization clock."""
    from spine.commands import people_candidate

    return people_candidate.execute("schedule.update", request, context, completion_clock=now)


def validate_create(request: Mapping[str, Any]) -> None:
    def reject(field: str) -> None:
        raise SpineValidationError(f"invalid_request:{field}", "invalid task-completion schedule create")

    item = request.get("item")
    if not isinstance(item, Mapping) or item.get("item_type") != "task":
        reject("item.item_type")
    timed = "scheduled_time" in request
    if timed and (not isinstance(request["scheduled_time"], Mapping) or "recurrence" in request["scheduled_time"]):
        reject("scheduled_time")
    plan = request.get("notification_plan")
    if not isinstance(plan, Mapping) or set(plan) != {"mode", "custom_additions"} or plan["mode"] != "none":
        reject("notification_plan")
    additions = plan["custom_additions"]
    if not isinstance(additions, list) or not 1 <= len(additions) <= 32:
        reject("notification_plan.custom_additions")
    count = sum(isinstance(entry, Mapping) and isinstance(entry.get("schedule"), Mapping)
                and entry["schedule"].get("kind") == "repeat_while_open" for entry in additions)
    if count != 1 or (not timed and len(additions) != 1):
        reject("notification_plan.custom_additions")
    if not timed and request.get("materialization") != {"mode": "none"}:
        reject("materialization")


def validate_update(patch, policies):
    replacement = patch.get("scheduled_time")
    if isinstance(replacement, Mapping) and "recurrence" in replacement:
        raise SpineValidationError("invalid_request:patch.scheduled_time.recurrence", "v5 updates cannot add a recurrence")
    lifecycle_ids = {row["notification_policy_id"] for row in policies if row["target"]["anchor_role"] == "task_lifecycle"}
    presentations = patch.get("policy_presentations", [])
    if not isinstance(presentations, list):
        raise SpineValidationError("invalid_request:patch.policy_presentations", "expected an array of selections")
    for row in presentations:
        if row["notification_policy_id"] in lifecycle_ids and row["selection"] != {"kind": "ordinary"}:
            raise SpineValidationError("invalid_request:patch.policy_presentations", "lifecycle reminders require ordinary presentation")
    plan = patch.get("notification_plan", {})
    if not isinstance(plan, Mapping):
        raise SpineValidationError("invalid_request:patch.notification_plan", "expected a notification plan")
    additions = plan.get("custom_additions", [])
    if isinstance(additions, list):
        keys = [row.get("policy_key") for row in additions if isinstance(row, Mapping)
                and isinstance(row.get("schedule"), Mapping) and row["schedule"].get("kind") == "repeat_while_open"]
        if len(keys) > 1 or (keys and plan.get("action") != "clear"):
            raise SpineValidationError("invalid_request:patch.notification_plan", "only one direct lifecycle reminder is supported")
        if keys and set(plan) != {"action", "custom_additions"}:
            raise SpineValidationError("invalid_request:patch.notification_plan", "unexpected lifecycle plan field")


def sample_once(clock):
    """Share one trusted sample across stale checks and bounded creation under the same lock."""
    from spine.core.task_completion_opportunities import utc_order

    sample = None

    def get():
        nonlocal sample
        if sample is None:
            try:
                sample = clock()
                utc_order(sample)
            except Exception as exc:
                raise SpineValidationError("environment_failure:creation_clock", "trusted UTC sample unavailable") from exc
        return sample

    return get


def actual_policies(db, item_id, desired):
    # Copy-forward and explicit revision use different version-scoped IDs. Use
    # the persisted successor, not a prospective edit, for mapping and receipts.
    from spine.ledger.notifications import load_current_notification_policies

    actual = {p["notification_intent_id"]: p for p in load_current_notification_policies(db, item_id=item_id)
              if p["status"] == "active"}
    if len(actual) != len(desired):
        raise SpineValidationError("environment_failure:policies", "unexpected current policy set")
    result = []
    for key, normalized in desired:
        policy = actual.get(normalized.value["notification_intent_id"])
        if policy is None or policy["normalized_notification_schedule_hash"] != normalized.value["normalized_notification_schedule_hash"]:
            raise SpineValidationError("environment_failure:policies", "unexpected current policy identity")
        result.append((key, replace(normalized, value=policy)))
    return tuple(result)


def classify_work(db, *, item_id, policies, target_changed, sampled):
    from spine.ledger.notifications import NotificationPolicyResolver
    from spine.ledger.schedule_work import reconcile_work_plan
    from spine.ledger.task_completion_history import SlotHistory
    from spine.services.task_completion_opportunities import hydrated_item
    from spine.services.task_completion_work import lifecycle_work_stale_reason

    item = hydrated_item(db, item_id)
    active = [p.value for _, p in policies]
    history = SlotHistory(NotificationPolicyResolver(db, active))
    return reconcile_work_plan(
        db, item_id=item_id, active_policies=active, target_changed=target_changed, recurrence_changed=False,
        lifecycle_reason=lambda row, policy: lifecycle_work_stale_reason(
            db, item=item, work=row, policy=policy, history=history, sampled_at_utc=sampled()
        ),
    )


def policy_fact(policy: Mapping[str, Any]) -> dict[str, Any]:
    if policy["target"]["anchor_role"] != "task_lifecycle":
        return {}
    return {"notification": {"authoring_contract": AUTHORING, "target": policy["target"],
                             "schedule": policy["schedule"], "late_handling": policy["late_handling"]}}


def bounded(db, *, item_id, materialization, policies, now):
    from spine.services.task_completion_materialization import apply_materialization

    result = apply_materialization(
        db, item_id=item_id, evaluated_at_utc=materialization["evaluated_at_utc"],
        range_start_utc=materialization["range_start_utc"], range_end_utc=materialization["range_end_utc"],
        limit=int(materialization["limit"]), now=now,
    )
    keys = {policy.value["notification_policy_id"]: key for key, policy in policies}
    work = [dict(entry, policy_key=keys[entry["notification_policy_id"]]) for entry in result["opportunity_work"]]
    ids = [row["work_instance_id"] for row in work]
    count = len(result["creation_clock"]["selected_notification_opportunity_ids"])
    facts = {**materialization, "state": "materialized" if ids else "completed_all_protected" if count else "completed_zero_selected",
             "opportunity_count": str(count), "work_instance_count": str(len(ids)), "opportunity_work": work, "work_instance_ids": ids}
    return facts, result
