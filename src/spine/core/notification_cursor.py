"""Bounded notification read pagination and canonical cursor checks."""

import base64
import json
from collections.abc import Mapping, Sequence
from typing import Any

from spine.core.canonical_json import canonical_json_bytes
from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json


def notification_limit(value: Any) -> int:
    if isinstance(value, str) and value.isdigit() and not value.startswith("0"):
        parsed = int(value)
    elif isinstance(value, int) and not isinstance(value, bool):
        parsed = value
    else:
        raise SpineValidationError("invalid_limit", "limit must be a positive decimal string")
    if parsed < 1 or parsed > 1000:
        raise SpineValidationError("invalid_limit", "limit must be between 1 and 1000")
    return parsed


def notification_cursor_facts(
    *,
    item: Mapping[str, Any],
    policies: Sequence[Mapping[str, object]],
    recurrence: Mapping[str, object] | None,
    evaluated_at_utc: str,
    notification_intent_id: str | None,
    range_start_utc: str,
    range_end_utc: str,
    limit: str,
    include_diagnostics: bool,
) -> dict[str, object]:
    facts: dict[str, object] = {
        "cursor_version": "spine.notification-opportunities-cursor.v1",
        "command": "notification.opportunities",
        "contract_version": "spine.notification-schedule.contract.v1",
        "normalization_version": "spine.notification-schedule.normalization.v1",
        "canonical_json_version": "spine.canonical-json.v1",
        "item_id": item["item_id"],
        "current_version": str(item["current_version"]),
        "evaluated_at_utc": evaluated_at_utc,
        "range_start_utc": range_start_utc,
        "range_end_utc": range_end_utc,
        "limit": limit,
        "include_diagnostics": include_diagnostics,
        "selected_policies": [
            {
                "notification_policy_id": policy["notification_policy_id"],
                "normalized_notification_schedule_hash": policy["normalized_notification_schedule_hash"],
            }
            for policy in policies
        ],
    }
    if notification_intent_id is not None:
        facts["notification_intent_id"] = notification_intent_id
    if recurrence is not None:
        facts.update(
            {
                "recurrence_revision_id": recurrence["recurrence_revision_id"],
                "normalized_recurrence_set_hash": recurrence["normalized_recurrence_set_hash"],
            }
        )
    return facts


def encode_notification_cursor(value: Mapping[str, Any]) -> str:
    payload = canonical_json_bytes(value)
    return base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii") + "." + hash_canonical_json(value)


def decode_notification_cursor(value: Any, *, expected: Mapping[str, Any]) -> list[str] | None:
    if value is None:
        return None
    if not isinstance(value, str) or value.count(".") != 1:
        raise SpineValidationError("stale_cursor:cursor", "cursor is malformed")
    encoded, digest = value.split(".", 1)
    try:
        payload = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        decoded = json.loads(payload)
    except (ValueError, json.JSONDecodeError) as exc:
        raise SpineValidationError("stale_cursor:cursor", "cursor is malformed") from exc
    last = decoded.pop("last_ordering_tuple", None) if isinstance(decoded, dict) else None
    if (
        not isinstance(decoded, dict)
        or canonical_json_bytes({**decoded, "last_ordering_tuple": last}) != payload
        or hash_canonical_json({**decoded, "last_ordering_tuple": last}) != digest
        or decoded != dict(expected)
        or not isinstance(last, list)
        or len(last) != 2
        or not all(isinstance(entry, str) for entry in last)
    ):
        raise SpineValidationError("stale_cursor:cursor", "cursor facts are stale")
    return last
