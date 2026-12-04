"""Write-side checks for the internal task-lifecycle policy family."""

from __future__ import annotations

import sqlite3
from typing import Any

from spine.core.errors import SpineValidationError
from spine.ledger.recurrence import current_recurrence_header_sql
from spine.ledger.recurring_tasks import observed_independent_generation, read_record
from spine.ledger.temporal_bindings import load_temporal_binding


def _standalone_or_detached(db: sqlite3.Connection, item_id: str) -> bool:
    row = db.execute("SELECT generation_id FROM related_task_generations WHERE task_item_id=?", (item_id,)).fetchone()
    if row is None:
        return True
    generation = read_record(db, "related_task_generations", row["generation_id"])
    assignment = read_record(db, "related_task_assignments", generation["assignment_id"])
    revision = read_record(db, "related_task_assignment_revisions", assignment["current_assignment_revision_id"])
    binding = load_temporal_binding(db, generation["temporal_binding_id"])
    return revision["assignment_id"] == assignment["assignment_id"] and observed_independent_generation(
        generation["generation_id"], assignment, revision["state_json"], binding
    )


def verify_finalized_task_recurrence(db: sqlite3.Connection, item_id: str, version: int) -> None:
    # Recurrence and reminder mutations may be composed in either order. The
    # newly current result matters, not an intermediate policy copy or history.
    stream = db.execute(
        """SELECT 1 FROM notification_policies p JOIN coordination_items i
             ON i.item_id=p.item_id AND i.current_version=p.version
           WHERE p.item_id=? AND p.version=? AND p.target_anchor_role='task_lifecycle' AND p.status='active'""",
        (item_id, version),
    ).fetchone()
    if stream and db.execute(current_recurrence_header_sql("task"), (item_id, version)).fetchone():
        raise SpineValidationError("invalid_request:patch.recurrence", "recurrence and an active lifecycle reminder cannot share a task")


def require_standalone_open(connection: sqlite3.Connection, item: str, version: int) -> None:
    if (
        not connection.execute(
            """SELECT 1 FROM task_details t JOIN coordination_items i USING (item_id)
                WHERE t.item_id=? AND t.version=? AND t.task_status='open'
                AND i.item_type='task' AND i.status='active'""",
            (item, version),
        ).fetchone()
        or connection.execute(current_recurrence_header_sql("task"), (item, version)).fetchone()
        or not _standalone_or_detached(connection, item)
    ):
        raise SpineValidationError("invalid_request:notification.target", "lifecycle reminders require a standalone open task")


def checked_work_origin(connection: sqlite3.Connection, policy: dict[str, Any], *, copy_forward: bool) -> str:
    """Validate the exact source edge; a cached origin is never caller supplied."""
    item, version = policy["item_id"], int(policy["item_version"])
    prior = None
    if "source_notification_policy_id" in policy:
        prior = connection.execute(
            """SELECT * FROM notification_policies WHERE policy_id=? AND item_id=?
                 AND version=? AND notification_intent_id=?
                 AND intent_created_item_version=? AND intent_created_by_command_id=?""",
            (
                policy["source_notification_policy_id"],
                item,
                version - 1,
                policy["notification_intent_id"],
                int(policy["intent_created_item_version"]),
                policy["intent_created_by_command_id"],
            ),
        ).fetchone()
        if prior is None:
            raise SpineValidationError("environment_failure:notification_policy_id", "missing exact lifecycle policy predecessor")

    equivalent = (
        prior is not None
        and prior["target_anchor_role"] == "task_lifecycle"
        and all(
            prior[key] == policy.get(key)
            for key in (
                "status",
                "recipient_kind",
                "recipient_subject_id",
                "recipient_group_id",
                "delivery_target_id",
                "channel",
                "normalized_notification_schedule_hash",
            )
        )
    )
    if copy_forward and not equivalent:
        raise SpineValidationError("environment_failure:notification_policy_id", "non-equivalent lifecycle copy")

    if policy["status"] == "active":
        if connection.execute(
            "SELECT 1 FROM notification_policies WHERE item_id=? AND version=? AND status='active' AND target_anchor_role='task_lifecycle'",
            (item, version),
        ).fetchone():
            raise SpineValidationError("invalid_request:notification", "task already has an active lifecycle policy")
        # Inspect the proposed item version, not its old due date or old current pointer.
        if not copy_forward:
            require_standalone_open(connection, item, version)
    if prior is not None and equivalent and policy["status"] == "active":
        origin = prior["work_origin_policy_id"]
        if not isinstance(origin, str) or not origin:
            raise SpineValidationError("environment_failure:notification_policy_id", "missing lifecycle policy origin")
        return origin
    return str(policy["notification_policy_id"])
