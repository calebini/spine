"""Finite notification target evidence used by materialization and reconciliation."""

import sqlite3
from collections.abc import Mapping, Sequence
from typing import Any

from spine.core.errors import SpineValidationError
from spine.core.notification_targets import target_from_anchor
from spine.ledger.recurrence import load_target_occurrence_selector


def notification_targets(
    connection: sqlite3.Connection,
    *,
    item: Mapping[str, Any],
    policy: Mapping[str, object],
    recurrence: Mapping[str, object] | None,
    range_start_utc: str,
    range_end_utc: str,
) -> list[dict[str, object]]:
    target = policy["target"]
    if not isinstance(target, Mapping):
        raise SpineValidationError("invalid_notification_storage", "policy target is invalid")
    scope = target["application_scope"]
    if scope == "item":
        anchor = item["detail"].get("start_anchor" if item["item_type"] == "event" else "due_anchor")
        if not isinstance(anchor, Mapping):
            raise SpineValidationError("semantic_conflict", "notification target anchor is unavailable")
        return [target_from_anchor(anchor)]
    if recurrence is None:
        raise SpineValidationError("semantic_conflict", "recurrence-bound notification has no recurrence set")
    params: list[object] = [
        item["item_id"],
        recurrence["recurrence_revision_id"],
    ]
    selected_clause = ""
    if scope == "selected_occurrence":
        selected_clause = "AND op.occurrence_key = ?"
        params.append(target["target_occurrence_key"])
    rows = connection.execute(
        f"""
        SELECT op.*
        FROM occurrence_provenance AS op
        WHERE op.item_id = ?
          AND op.recurrence_revision_id = ?
          AND op.consumer = 'notification_schedule'
          AND op.management_status = 'active'
          {selected_clause}
        ORDER BY op.original_scheduled_fact, op.occurrence_key
        """,
        tuple(params),
    ).fetchall()
    values: list[dict[str, object]] = []
    for row in rows:
        selector = load_target_occurrence_selector(connection, selector_ref=row["target_occurrence_selector_ref"])
        value: dict[str, object] = {
            "target_scheduled_fact": row["expressed_scheduled_fact"],
            "target_occurrence_selector": selector,
            "occurrence_id": row["occurrence_id"],
            "occurrence_key": row["occurrence_key"],
            "occurrence_provenance_id": row["occurrence_provenance_id"],
            "recurrence_set_id": row["recurrence_set_id"],
            "recurrence_revision_id": row["recurrence_revision_id"],
            "lifecycle": "scheduled" if row["lifecycle"] == "active" else row["lifecycle"],
            "actionable": bool(row["actionable"]),
        }
        if row["timezone_utc_instant"] is not None:
            value["target_utc_instant"] = row["timezone_utc_instant"]
        elif recurrence["time_basis"] == "instant_utc":
            value["target_utc_instant"] = row["expressed_scheduled_fact"]
        if recurrence.get("timezone") is not None:
            value["timezone"] = recurrence["timezone"]
            value["timezone_database_version"] = recurrence["timezone_database_version"]
            value["target_local_date"] = str(row["expressed_scheduled_fact"]).split("T", 1)[0]
        values.append(value)
    return values


def current_notification_target_snapshots(
    connection: sqlite3.Connection,
    *,
    item: Mapping[str, Any],
    policies: Sequence[Mapping[str, object]],
    recurrence: Mapping[str, object] | None,
    range_start_utc: str,
    range_end_utc: str,
) -> dict[str, set[tuple[object, ...]]]:
    result: dict[str, set[tuple[object, ...]]] = {}
    for policy in policies:
        snapshots: set[tuple[object, ...]] = set()
        for target in notification_targets(
            connection,
            item=item,
            policy=policy,
            recurrence=recurrence,
            range_start_utc=range_start_utc,
            range_end_utc=range_end_utc,
        ):
            snapshots.add(
                (
                    policy["target"]["anchor_role"],  # type: ignore[index]
                    policy["target"]["application_scope"],  # type: ignore[index]
                    target["target_scheduled_fact"],
                    target.get("target_utc_instant"),
                    target.get("occurrence_key"),
                )
            )
        result[str(policy["notification_policy_id"])] = snapshots
    return result
