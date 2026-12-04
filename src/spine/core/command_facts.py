"""Deterministic command-derived IDs and semantic request canonicalization."""

from collections.abc import Mapping, Sequence
from typing import Any

from spine.core.hashing import command_derived_id


def receipt_id(command: str, command_id: str) -> str:
    return derived_id(command, command_id, "command_receipt", "/")


def derived_id(command: str, command_id: str, row_role: str, request_path: str) -> str:
    prefixes = {
        "item": "item",
        "audit": "audit",
        "command_receipt": "command_receipt",
        "relation": "relation",
        "start_anchor": "anchor",
        "end_anchor": "anchor",
        "due_anchor": "anchor",
        "defer_until_anchor": "anchor",
        "item_subject_role": "item_subject_role",
        "location": "location",
        "item_location": "item_location",
        "notification_policy": "notification_policy",
        "work_instance": "work_instance",
        "temporal_binding": "temporal_binding",
        "temporal_binding_revision": "temporal_binding_revision",
    }
    return command_derived_id(
        prefix=prefixes[row_role], command=command, command_id=command_id, row_role=row_role, request_path=request_path
    )


def semantic_request(
    command: str, command_id: str, actor: str, action_timestamp: str, request: Mapping[str, Any], allowed: set[str]
) -> dict[str, Any]:
    facts = {
        "command": command,
        "command_id": command_id,
        "actor_subject_id": actor,
        "action_timestamp_utc": action_timestamp,
    }
    for key in sorted(allowed):
        if key in {"command_id", "actor_subject_id"}:
            continue
        if key in request:
            facts[key] = canonical_value(request[key])
    return facts


def canonical_value(value: Any) -> Any:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, int):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): canonical_value(value[key]) for key in sorted(value)}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [canonical_value(item) for item in value]
    return str(value)
