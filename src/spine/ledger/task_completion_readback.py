"""Ledger evidence shared by lifecycle reminders. No clock or delivery decision."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from spine.core.errors import SpineValidationError
from spine.ledger.notifications import NotificationPolicyResolver

RetryPolicy = Literal["same_origin", "invalidated", "unknown"]


@dataclass(frozen=True, slots=True)
class LifecycleWorkEvidence:
    work_instance_id: str
    original_late_handling: str
    uncertain_attempt_count: int
    transient_refusal_count: int
    started_attempt_count: int
    retry_policy: RetryPolicy | None


def _retry_policy(resolver: NotificationPolicyResolver, work: sqlite3.Row) -> RetryPolicy | None:
    if work["status"] != "eligible" or work["attempt_count"] <= 0 or work["next_attempt_at_utc"] is None:
        return None
    current = resolver.resolve(work["notification_policy_id"])
    if current is None:
        # An absent intent in the complete current set proves it ended.
        # A same-intent sibling alone proves nothing about this work's ancestry.
        if any(p["notification_intent_id"] == work["notification_intent_id"] for p in resolver.policies):
            return "unknown"
        return "invalidated"
    if current["status"] == "disabled":
        return "invalidated"
    if current["status"] != "active" or not current["work_origin_policy_id"] or not work["work_origin_policy_id"]:
        return "unknown"
    return "same_origin" if current["work_origin_policy_id"] == work["work_origin_policy_id"] else "invalidated"


def read_lifecycle_work_evidence(
    db: sqlite3.Connection, *, item_id: str, visible_work_ids: Sequence[str]
) -> tuple[LifecycleWorkEvidence, ...]:
    """Read the authorized item's bounded work page in its existing snapshot.

    The caller selects grace entries by original late handling. Policy and
    attempt detail limits never restrict the evidence used here.
    """
    if not db.in_transaction:
        raise SpineValidationError("environment_failure:ledger", "lifecycle evidence requires a schedule read snapshot")
    if not visible_work_ids:
        return ()
    marks = ",".join("?" for _ in visible_work_ids)
    rows = db.execute(
        f"""SELECT w.work_instance_id, w.notification_policy_id, w.notification_intent_id, w.work_origin_policy_id,
                   w.status, w.attempt_count, w.next_attempt_at_utc, p.late_handling_kind,
                   COUNT(*) FILTER (WHERE a.attempt_status='failed' AND a.reason_code='notification_delivery_uncertain') AS uncertain,
                   COUNT(*) FILTER (WHERE a.attempt_status='failed' AND a.reason_code='notification_retryable_nonacceptance') AS refusals,
                   COUNT(*) FILTER (WHERE a.attempt_status='started') AS started
            FROM work_instances w
            LEFT JOIN notification_policies p ON p.policy_id=w.notification_policy_id AND p.item_id=w.item_id
            LEFT JOIN side_effect_attempts a ON a.work_instance_id=w.work_instance_id AND a.item_id=w.item_id
            WHERE w.item_id=? AND w.target_anchor_role='task_lifecycle' AND w.work_instance_id IN ({marks})
            GROUP BY w.work_instance_id""",
        (item_id, *visible_work_ids),
    )
    work = {row["work_instance_id"]: row for row in rows}
    if not work:
        return ()
    if any(row["late_handling_kind"] is None for row in work.values()):
        raise SpineValidationError("environment_failure:notification_policy_id", "missing original lifecycle policy")
    current = db.execute(
        """SELECT p.item_id, p.policy_id AS notification_policy_id, p.version AS item_version,
                  p.notification_intent_id, p.source_notification_policy_id, p.status, p.work_origin_policy_id
           FROM coordination_items i JOIN notification_policies p ON p.item_id=i.item_id AND p.version=i.current_version
           WHERE i.item_id=?""",
        (item_id,),
    )
    resolver = NotificationPolicyResolver(db, [dict(p) for p in current])
    return tuple(
        LifecycleWorkEvidence(
            work_instance_id=identity,
            original_late_handling=row["late_handling_kind"],
            uncertain_attempt_count=row["uncertain"],
            transient_refusal_count=row["refusals"],
            started_attempt_count=row["started"],
            retry_policy=_retry_policy(resolver, row),
        )
        for identity in visible_work_ids
        if (row := work.get(identity)) is not None
    )
