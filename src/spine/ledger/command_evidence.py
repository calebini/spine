"""Common actor, receipt and audit operations; the invoking command owns the transaction."""

import sqlite3
from collections.abc import Mapping
from typing import Any

from spine.core.canonical_json import canonical_json_text
from spine.core.errors import SpineValidationError
from spine.core.hashing import audit_log_payload_hash, command_derived_id, hash_canonical_json
from spine.core.request_values import required_str, timestamp
from spine.ledger.catalog_reads import subject_exists
from spine.ledger.receipts import get_command_receipt


def command_receipt(
    *,
    command: str,
    command_id: str,
    actor_subject_id: str,
    action_timestamp_utc: str,
    effect: str,
    semantic_facts: Mapping[str, Any],
    result_identity_facts: Mapping[str, Any],
    item_id: str | None = None,
    target_version: str | None = None,
    command_receipt_id: str | None = None,
    created_at_utc: str | None = None,
) -> dict[str, Any]:
    """Return a command receipt row shape with a canonical semantic hash."""

    receipt_id = command_receipt_id or command_derived_id(
        prefix="command_receipt",
        command=command,
        command_id=command_id,
        row_role="command_receipt",
        request_path="/",
    )
    receipt: dict[str, Any] = {
        "command_receipt_id": receipt_id,
        "command": command,
        "command_id": command_id,
        "actor_subject_id": actor_subject_id,
        "action_timestamp_utc": action_timestamp_utc,
        "effect": effect,
        "result_identity_facts": dict(result_identity_facts),
        "semantic_facts_hash": hash_canonical_json(dict(semantic_facts)),
        "semantic_facts": dict(semantic_facts),
        "created_at_utc": created_at_utc or action_timestamp_utc,
    }
    if item_id is not None:
        receipt["item_id"] = item_id
    if target_version is not None:
        receipt["target_version"] = target_version
    return receipt


def insert_command_receipt(connection: sqlite3.Connection, receipt: Mapping[str, Any]) -> None:
    """Persist a command receipt produced by :func:`command_receipt`."""

    semantic_facts = dict(_mapping(receipt["semantic_facts"]))
    result_identity_facts = dict(_mapping(receipt["result_identity_facts"]))
    connection.execute(
        """
        INSERT INTO command_receipts (
          command_receipt_id, command_id, command, actor_subject_id, action_timestamp_utc,
          effect, item_id, target_version, result_identity_facts_json, semantic_facts_hash,
          semantic_facts_json, created_at_utc
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            receipt["command_receipt_id"],
            receipt["command_id"],
            receipt["command"],
            receipt["actor_subject_id"],
            receipt["action_timestamp_utc"],
            receipt["effect"],
            receipt.get("item_id"),
            receipt.get("target_version"),
            canonical_json_text(result_identity_facts),
            receipt["semantic_facts_hash"],
            canonical_json_text(semantic_facts),
            receipt["created_at_utc"],
        ),
    )


def _mapping(value: Any) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError("receipt field must be a mapping")
    return value


def compatible_replay(
    connection: sqlite3.Connection, command: str, command_id: str, semantic_facts: Mapping[str, Any],
) -> dict[str, Any] | None:
    existing = get_command_receipt(connection, command_id)
    if existing is None:
        return None
    if existing["command"] != command:
        raise SpineValidationError("command_id_reuse", "command_id was already used by a different command")
    existing_facts = existing["semantic_facts"]
    if command == "schedule.create" and existing_facts.get("owner_scope") != semantic_facts.get("owner_scope"):
        raise SpineValidationError("semantic_conflict:command_id", "command_id already used with a different owner_scope")
    if any(existing_facts.get(key) != value for key, value in semantic_facts.items()):
        raise SpineValidationError("incompatible_replay", "command_id replay facts do not match")
    return existing


def insert_audit(
    connection: sqlite3.Connection, audit_id: str, item_id: str, action: str, actor: str, created_at: str, payload: Mapping[str, Any]
) -> None:
    with connection:
        connection.execute(
            """
            INSERT INTO audit_log (
              audit_id, item_id, stage, action, reason_code, actor_ref, payload_hash, created_at_utc
            )
            VALUES (?, ?, 'item', ?, ?, ?, ?, ?)
            """,
            (audit_id, item_id, action, action, actor, audit_log_payload_hash(payload), created_at),
        )


def write_identity(connection: sqlite3.Connection, command: str, request: Mapping[str, Any], timestamp_field: str) -> tuple[str, str, str]:
    command_id = required_str(request, "command_id")
    actor = required_str(request, "actor_subject_id")
    action_timestamp = timestamp(request, timestamp_field)
    if command != "subject.upsert" and not subject_exists(connection, actor):
        raise SpineValidationError("actor_not_found", "actor subject not found")
    return command_id, actor, action_timestamp
