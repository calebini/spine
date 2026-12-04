"""Private schema-22 reconciliation helpers. The caller owns the write transaction."""

import sqlite3
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from spine.core.errors import SpineValidationError
from spine.core.notifications import notification_id
from spine.core.task_completion_opportunities import utc_order
from spine.core.task_completion_reminders import lifecycle_work_id
from spine.ledger.notifications import NotificationPolicyResolver, notification_policy_actionability
from spine.ledger.work import create_work_instance


def lifecycle_work_stale_reason(
    db: sqlite3.Connection,
    *,
    item: Mapping[str, Any],
    work: sqlite3.Row,
    policy: Mapping[str, Any] | None,
    sampled_at_utc: str,
    activation_at_utc: str | None = None,
) -> str | None:
    """Same semantic/route/terminal precedence as finite work, but never consult an anchor."""
    if policy is not None and work["normalized_notification_schedule_hash"] != policy["normalized_notification_schedule_hash"]:
        return "notification_schedule_superseded"
    if policy is not None and work["delivery_target_id"] != policy["delivery_target_id"]:
        return "notification_routing_changed"
    if policy is None or policy["status"] != "active":
        return "notification_policy_disabled"
    if item["status"] != "active" or item["detail"]["task_status"] != "open":
        return "parent_lifecycle_terminal"
    if not notification_policy_actionability(db, item=item, policy=policy)[0]:
        return "notification_routing_changed"
    origin = db.execute(
        "SELECT work_origin_policy_id FROM notification_policies WHERE policy_id=?", (policy["notification_policy_id"],)
    ).fetchone()
    if origin is None or origin[0] != work["work_origin_policy_id"]:
        return "notification_schedule_superseded"
    slot = str(work["eligible_at_utc"])
    sample = utc_order(sampled_at_utc)
    cutoff = policy["schedule"].get("cutoff_at_utc")
    if (
        (cutoff and sample >= utc_order(cutoff))
        or (datetime.fromisoformat(sample[0]) - datetime.fromisoformat(slot)).total_seconds() >= 60
        or (activation_at_utc and utc_order(slot) < utc_order(activation_at_utc))
    ):
        return "notification_slot_missed"
    return None


def cancel(db: sqlite3.Connection, work_id: str, *, reason: str, at: str) -> None:
    changed = db.execute(
        """UPDATE work_instances SET status='cancelled',reason_code=?,updated_at_utc=?
            WHERE work_instance_id=? AND status='eligible' AND attempt_count=0
              AND NOT EXISTS (SELECT 1 FROM side_effect_attempts a WHERE a.work_instance_id=work_instances.work_instance_id)""",
        (reason, at, work_id),
    )
    if changed.rowcount != 1:
        raise SpineValidationError("environment_failure:work_instance_id", "protected work cannot be cancelled")


def select_work(
    db: sqlite3.Connection,
    *,
    item: Mapping[str, Any],
    opportunity: Mapping[str, Any],
    resolver: NotificationPolicyResolver,
    at: str,
    sampled: str,
    cancelled: list[str],
    created: list[str],
    retained: list[str],
) -> tuple[str | None, str | None]:
    """Map one selected opportunity, or report its protected predecessor witness."""
    opp = opportunity
    identity = opp["notification_opportunity_id"]
    route = opp["delivery_target_id"]
    origin = None
    if opp["anchor_role"] == "task_lifecycle":
        policy_id = opp["notification_policy_id"]
        row = db.execute("SELECT work_origin_policy_id FROM notification_policies WHERE policy_id=?", (policy_id,)).fetchone()
        if row is None or row[0] is None:
            raise SpineValidationError("environment_failure:notification_policy_id", "lifecycle work origin missing")
        origin = row[0]
        work_id = lifecycle_work_id(notification_opportunity_id=identity, delivery_target_id=route, work_origin_policy_id=origin)
        logical = (item["item_id"], opp["notification_intent_id"], opp["eligible_at_utc"])
        witness = db.execute(
            """SELECT w.work_instance_id,w.notification_policy_id FROM work_instances w
               WHERE w.work_origin_policy_id IS NOT NULL AND w.item_id=? AND w.notification_intent_id=? AND w.eligible_at_utc=?
                 AND w.work_instance_id<>? AND (w.status='in_progress' OR w.attempt_count>0 OR EXISTS (
                    SELECT 1 FROM side_effect_attempts a WHERE a.work_instance_id=w.work_instance_id))
               ORDER BY w.work_instance_id LIMIT 1""",
            (*logical, work_id),
        ).fetchone()
        if witness:
            _descendant(resolver, witness, policy_id)
            return None, witness["work_instance_id"]
        obsolete = db.execute(
            """SELECT * FROM work_instances WHERE work_origin_policy_id IS NOT NULL AND item_id=?
               AND notification_intent_id=? AND eligible_at_utc=? AND work_instance_id<>? AND status='eligible' LIMIT 1""",
            (*logical, work_id),
        ).fetchone()
        if obsolete:
            descendant = _descendant(resolver, obsolete, policy_id)
            reason = lifecycle_work_stale_reason(db, item=item, work=obsolete, policy=descendant, sampled_at_utc=sampled)
            if reason is None:
                raise SpineValidationError("environment_failure:notification_policy_id", "conflicting equivalent lifecycle work")
            cancel(db, obsolete["work_instance_id"], reason=reason, at=at)
            cancelled.append(obsolete["work_instance_id"])
    else:
        work_id, _ = notification_id(
            "work_instance",
            "spine.notification-work-instance-id.v1",
            {"notification_opportunity_id": identity, "delivery_target_id": route},
        )
    # Keep both lookups indexable by the corresponding schema-22 partial unique
    # index. An IS ? predicate does not prove the finite IS NULL constraint.
    if origin is None:
        existing = db.execute(
            "SELECT work_instance_id,status FROM work_instances WHERE notification_opportunity_id=? AND delivery_target_id=? "
            "AND work_origin_policy_id IS NULL",
            (identity, route),
        ).fetchone()
    else:
        existing = db.execute(
            "SELECT work_instance_id,status FROM work_instances WHERE notification_opportunity_id=? AND delivery_target_id=? "
            "AND work_origin_policy_id=?",
            (identity, route, origin),
        ).fetchone()
    if existing is not None:
        if origin is not None and (existing["work_instance_id"] != work_id or existing["status"] == "cancelled"):
            raise SpineValidationError(
                "environment_failure:work_instance_id", "cancelled or mismatched lifecycle identity cannot be reused"
            )
        retained.append(existing["work_instance_id"])
        return existing["work_instance_id"], None
    recipient = opp.get("recipient_subject_id") or opp.get("recipient_group_id")
    create_work_instance(
        db,
        work_instance_id=work_id,
        work_origin_policy_id=origin,
        item_id=item["item_id"],
        item_version=int(item["current_version"]),
        notification_policy_id=opp["notification_policy_id"],
        notification_policy_item_version=int(opp["source_item_version"]),
        notification_intent_id=opp["notification_intent_id"],
        notification_opportunity_id=identity,
        normalized_notification_schedule_hash=opp["normalized_notification_schedule_hash"],
        occurrence_provenance_id=opp.get("occurrence_provenance_id"),
        target_anchor_role=opp["anchor_role"],
        application_scope=opp["application_scope"],
        target_scheduled_fact=opp.get("target_scheduled_fact"),
        target_at_utc=opp.get("target_at_utc"),
        occurrence_key=opp.get("occurrence_key"),
        delivery_target_id=route,
        generation_source_kind="schedule_tick",
        generation_source_ref=identity,
        work_subject_ref=f"{opp['recipient_kind']}:{recipient}",
        policy_basis_ref=opp["normalized_notification_schedule_hash"],
        eligible_at_utc=opp["eligible_at_utc"],
        created_at_utc=at,
        manage_transaction=False,
    )
    created.append(work_id)
    return work_id, None


def _descendant(resolver: NotificationPolicyResolver, predecessor: sqlite3.Row, policy_id: str) -> Mapping[str, Any]:
    policy = resolver.resolve(predecessor["notification_policy_id"])
    if policy is None or policy["notification_policy_id"] != policy_id:
        raise SpineValidationError("environment_failure:notification_policy_id", "logical slot ancestry not proved")
    return policy
