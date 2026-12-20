"""Internal identity and authoring primitives for the ratified lifecycle family.

Deliberately separate from the finite normalizer used by active command selectors.
"""

from __future__ import annotations

import re
from typing import Any

from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json
from spine.core.notifications import CANONICAL_JSON_VERSION, NormalizedNotificationPolicy
from spine.core.schedule import parse_scheduled_fact
from spine.core.task_completion_contracts import AUTHORING, CONTRACT, NORMALIZATION


def _preimage(derivation: str, **fields: object) -> dict[str, object]:
    return {
        "derivation_version": f"spine.{derivation}.v2",
        "contract_version": CONTRACT,
        "normalization_version": NORMALIZATION,
        "canonical_json_version": CANONICAL_JSON_VERSION,
        **fields,
    }


def _id(prefix: str, preimage: dict[str, object]) -> str:
    return f"{prefix}_{hash_canonical_json(preimage)}"


def _target() -> dict[str, str]:
    return {"anchor_role": "task_lifecycle", "application_scope": "item"}


def _require(condition: bool, field: str) -> None:
    if not condition:
        raise SpineValidationError(f"invalid_request:{field}", f"invalid task-lifecycle {field}")


def _schedule(value: object) -> dict[str, object]:
    _require(isinstance(value, dict), "notification.schedule")
    assert isinstance(value, dict)
    required = {"kind", "start_at_utc", "interval_seconds"}
    _require(required <= value.keys() <= required | {"cutoff_at_utc"} and value["kind"] == "repeat_while_open", "notification.schedule")
    start = parse_scheduled_fact(value["start_at_utc"], time_basis="instant_utc", field="notification.schedule.start_at_utc")
    interval = value["interval_seconds"]
    _require(
        isinstance(interval, str) and re.fullmatch(r"[1-9][0-9]{0,7}", interval) is not None and 60 <= int(interval) <= 31_557_600,
        "notification.schedule.interval_seconds",
    )
    if "cutoff_at_utc" in value:
        cutoff = parse_scheduled_fact(value["cutoff_at_utc"], time_basis="instant_utc", field="notification.schedule.cutoff_at_utc")
        _require(cutoff > start, "notification.schedule.cutoff_at_utc")
    return dict(value)


def lifecycle_slot_id(*, start_at_utc: str, interval_seconds: str, eligible_at_utc: str) -> str:
    return _id(
        "notification_schedule_slot",
        _preimage(
            "notification-schedule-slot-key",
            schedule_kind="repeat_while_open",
            start_at_utc=start_at_utc,
            interval_seconds=interval_seconds,
            eligible_at_utc=eligible_at_utc,
        ),
    )


def lifecycle_opportunity_id(
    *,
    item_id: str,
    notification_intent_id: str,
    normalized_notification_schedule_hash: str,
    notification_schedule_slot_key: str,
    eligible_at_utc: str,
) -> str:
    return _id(
        "notification_opportunity",
        _preimage(
            "notification-opportunity-id",
            item_id=item_id,
            notification_intent_id=notification_intent_id,
            normalized_notification_schedule_hash=normalized_notification_schedule_hash,
            target=_target(),
            notification_schedule_slot_key=notification_schedule_slot_key,
            eligible_at_utc=eligible_at_utc,
        ),
    )


def lifecycle_work_id(
    *, notification_opportunity_id: str, delivery_target_id: str, work_origin_policy_id: str,
    source_work_instance_id: str | None = None,
) -> str:
    fields = _preimage(
        "notification-work-instance-id",
        notification_opportunity_id=notification_opportunity_id,
        delivery_target_id=delivery_target_id,
        work_origin_policy_id=work_origin_policy_id,
    )
    if source_work_instance_id is not None:
        fields["derivation_version"] = "spine.notification-work-instance-id.v3"
        fields["source_work_instance_id"] = source_work_instance_id
    return _id("work_instance", fields)


def normalize_task_completion_policy(
    authoring: object,
    *,
    item_id: str,
    item_version: str,
    command_id: str,
    created_at_utc: str,
    recipient_kind: str,
    recipient_id: str,
    channel: str,
    delivery_target_id: str,
) -> NormalizedNotificationPolicy:
    _require(isinstance(authoring, dict), "notification")
    assert isinstance(authoring, dict)
    _require(
        authoring.keys() == {"authoring_contract", "target", "schedule", "late_handling"} and authoring["authoring_contract"] == AUTHORING,
        "notification",
    )
    return _policy(
        None,
        item_id=item_id,
        item_version=item_version,
        command_id=command_id,
        created_at_utc=created_at_utc,
        recipient_kind=recipient_kind,
        recipient_id=recipient_id,
        channel=channel,
        delivery_target_id=delivery_target_id,
        target=authoring["target"],
        schedule=authoring["schedule"],
        late_handling=authoring["late_handling"],
        status="active",
    )


def revise_task_completion_policy(
    current: dict[str, Any],
    *,
    item_version: str,
    command_id: str,
    changed_at_utc: str,
    recipient_kind: str,
    recipient_id: str,
    channel: str,
    delivery_target_id: str,
    target: object,
    schedule: object,
    late_handling: object,
    status: str = "active",
    disabled_at_utc: str | None = None,
) -> NormalizedNotificationPolicy:
    _require(current["status"] != "disabled" or status == "disabled", "status")
    return _policy(
        current,
        item_id=current["item_id"],
        item_version=item_version,
        command_id=command_id,
        created_at_utc=changed_at_utc,
        recipient_kind=recipient_kind,
        recipient_id=recipient_id,
        channel=channel,
        delivery_target_id=delivery_target_id,
        target=target,
        schedule=schedule,
        late_handling=late_handling,
        status=status,
        disabled_at_utc=disabled_at_utc,
    )


def _policy(
    prior: dict[str, Any] | None,
    *,
    item_id: str,
    item_version: str,
    command_id: str,
    created_at_utc: str,
    recipient_kind: str,
    recipient_id: str,
    channel: str,
    delivery_target_id: str,
    target: object,
    schedule: object,
    late_handling: object,
    status: str,
    disabled_at_utc: str | None = None,
) -> NormalizedNotificationPolicy:
    _require(target == _target(), "notification.target")
    _require(late_handling == {"kind": "skip"}, "notification.late_handling")
    _require(recipient_kind in ("subject", "subject_group"), "recipient_kind")
    _require(status in ("active", "disabled") and not (status == "active" and disabled_at_utc is not None), "status")
    for field, identifier in (
        ("item_id", item_id),
        ("command_id", command_id),
        ("recipient_id", recipient_id),
        ("channel", channel),
        ("delivery_target_id", delivery_target_id),
    ):
        _require(isinstance(identifier, str) and bool(identifier), field)
    _require(isinstance(item_version, str) and re.fullmatch(r"[1-9][0-9]*", item_version) is not None, "item_version")
    parse_scheduled_fact(created_at_utc, time_basis="instant_utc", field="created_at_utc")
    timing = _schedule(schedule)
    intent_facts = dict(
        item_id=item_id,
        intent_created_item_version=item_version if prior is None else prior["intent_created_item_version"],
        intent_created_by_command_id=command_id if prior is None else prior["intent_created_by_command_id"],
    )
    intent_preimage = _preimage("notification-intent-id", **intent_facts) if prior is None else {}
    intent_id = _id("notification_intent", intent_preimage) if prior is None else prior["notification_intent_id"]
    hash_preimage = _preimage("normalized-notification-schedule-hash", target=_target(), schedule=timing, late_handling={"kind": "skip"})
    timing_hash = hash_canonical_json(hash_preimage)
    schedule_facts = dict(
        item_id=item_id, item_version=item_version, notification_intent_id=intent_id, normalized_notification_schedule_hash=timing_hash
    )
    schedule_preimage = _preimage("notification-schedule-id", **schedule_facts)
    policy_facts = {
        **intent_facts,
        **schedule_facts,
        "notification_schedule_id": _id("notification_schedule", schedule_preimage),
        "target": _target(),
        "recipient_kind": recipient_kind,
        "channel": channel,
        "delivery_target_id": delivery_target_id,
        ("recipient_subject_id" if recipient_kind == "subject" else "recipient_group_id"): recipient_id,
        "created_at_utc": created_at_utc,
        "created_by_command_id": command_id,
        "status": status,
    }
    if prior is not None:
        policy_facts["source_notification_policy_id"] = prior["notification_policy_id"]
    if status == "disabled":
        stamp = disabled_at_utc if disabled_at_utc is not None else created_at_utc
        parse_scheduled_fact(stamp, time_basis="instant_utc", field="disabled_at_utc")
        policy_facts["disabled_at_utc"] = stamp
    policy_preimage = _preimage("notification-policy-id", **policy_facts)
    value = {
        **policy_facts,
        "contract_version": CONTRACT,
        "normalization_version": NORMALIZATION,
        "canonical_json_version": CANONICAL_JSON_VERSION,
        "schedule": timing,
        "late_handling": {"kind": "skip"},
        "notification_policy_id": _id("notification_policy", policy_preimage),
    }
    return NormalizedNotificationPolicy(value, intent_preimage, hash_preimage, schedule_preimage, policy_preimage)
