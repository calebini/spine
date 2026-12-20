"""Verify lifecycle slot evidence using the current ledger view, never an item due date."""

import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from spine.core.errors import SpineValidationError
from spine.core.task_completion_opportunities import utc_order
from spine.core.task_completion_reminders import lifecycle_opportunity_id, lifecycle_slot_id
from spine.core.worker_activation import ActiveInterval, selected_interval
from spine.ledger.notifications import NotificationPolicyResolver
from spine.ledger.preflight import current_schema_version
from spine.ledger.task_completion_history import SlotHistory
from spine.ledger.task_completion_lineage import resolve_slot_work
from spine.ledger.task_completion_migration import RESTORATION_CANDIDATE
from spine.ledger.task_completion_policies import require_standalone_open


def _deny(reason: str) -> None:
    raise SpineValidationError("stale_work_instance", reason)


def is_lifecycle_work(db: sqlite3.Connection, work_id: str | None) -> bool:
    return (
        work_id is not None
        and db.execute(
            "SELECT 1 FROM work_instances WHERE work_instance_id=? AND target_anchor_role='task_lifecycle'", (work_id,)
        ).fetchone()
        is not None
    )


def validate_slot(
    db: sqlite3.Connection, row: sqlite3.Row, policy: Mapping[str, Any], origin: str,
    interval: ActiveInterval, resolver: NotificationPolicyResolver,
) -> None:
    try:
        require_standalone_open(db, row["item_id"], row["current_version"])
    except SpineValidationError as exc:
        raise SpineValidationError("stale_work_instance", "lifecycle task is not independently actionable") from exc
    schedule = policy["schedule"]
    slot = row["eligible_at_utc"]
    tick = datetime.fromisoformat(slot)
    elapsed = (tick - datetime.fromisoformat(schedule["start_at_utc"])).total_seconds()
    cadence = int(schedule["interval_seconds"])
    if elapsed < 0 or elapsed % cadence or row["work_origin_policy_id"] != origin:
        _deny("lifecycle reminder lineage or nominal phase no longer matches")
    key = lifecycle_slot_id(start_at_utc=schedule["start_at_utc"], interval_seconds=schedule["interval_seconds"], eligible_at_utc=slot)
    opportunity = lifecycle_opportunity_id(
        item_id=row["item_id"],
        notification_intent_id=policy["notification_intent_id"],
        normalized_notification_schedule_hash=policy["normalized_notification_schedule_hash"],
        notification_schedule_slot_key=key,
        eligible_at_utc=slot,
    )
    try:
        allowed = SlotHistory(resolver).allows(policy, slot)
        current = resolve_slot_work(
            db, resolver, logical=(row["item_id"], policy["notification_intent_id"], slot),
            policy_id=policy["notification_policy_id"], opportunity=opportunity,
            route=policy["delivery_target_id"], origin=origin,
        )
    except SpineValidationError as exc:
        raise SpineValidationError("stale_work_instance", "unproved lifecycle slot lineage") from exc
    if not allowed:
        _deny("lifecycle slot has a committed miss or a later success")
    if not current.existing or current.protected_by is not None or current.work_id != row["work_instance_id"]:
        _deny("lifecycle reminder opportunity or work identity no longer matches")
    sample = utc_order(interval.sample())
    cutoff = schedule.get("cutoff_at_utc")
    if (
        utc_order(interval.activated_at_utc) > utc_order(slot)
        or utc_order(slot) > sample
        or (datetime.fromisoformat(sample[0]) - tick).total_seconds() >= 60
        or (cutoff and sample >= utc_order(cutoff))
    ):
        _deny("lifecycle slot is outside this active dispatch interval")


_attempt_scope: ContextVar[tuple[sqlite3.Connection, str] | None] = ContextVar("spine_rendered_attempt_scope", default=None)


@contextmanager
def worker_write(db: sqlite3.Connection, work_id: str, *, rendered_attempt: bool = False) -> Iterator[None]:
    """Order database mutations and invalidation; hold the interval through COMMIT.

    The non-lifecycle rendered-attempt path uses its original writer boundary.
    No lock is held while a transport executes a send.
    """
    if db.in_transaction:
        _deny("worker admission needs an independent writer transaction")
    db.execute("BEGIN IMMEDIATE")
    try:
        lifecycle = is_lifecycle_work(db, work_id)
        with selected_interval(work_id).hold() if lifecycle else nullcontext():
            token = _attempt_scope.set((db, work_id)) if lifecycle and rendered_attempt else None
            try:
                yield
                db.commit()
            finally:
                if token is not None:
                    _attempt_scope.reset(token)
    except BaseException:
        db.rollback()
        raise


def require_rendered_attempt_scope(db: sqlite3.Connection, work_id: str) -> None:
    if not db.in_transaction or _attempt_scope.get() != (db, work_id):
        _deny("lifecycle dispatch is not active outside the serialized rendered-attempt gate")


@dataclass(frozen=True, slots=True)
class SkipClaim:
    """Provisional skip selection for the offline successor, consumed only at rendered attempt start."""

    interval: ActiveInterval
    work_id: str
    attempt_count: int
    next_attempt_at_utc: str | None

    def consume(self, db: sqlite3.Connection) -> None:
        """Run as the pre-write check. The attempt and rendering share this transaction."""
        require_rendered_attempt_scope(db, self.work_id)
        if current_schema_version(db) != RESTORATION_CANDIDATE or selected_interval(self.work_id) is not self.interval:
            _deny("inactive lifecycle claim")
        sample = utc_order(self.interval.sample())
        due = self.next_attempt_at_utc
        if (self.attempt_count > 0) != (due is not None) or (due is not None and sample < utc_order(due)):
            _deny("retry is not due")
        changed = db.execute(
            """UPDATE work_instances SET status='in_progress',attempt_count=attempt_count+1,
                      next_attempt_at_utc=NULL,reason_code='tickerd_processor_started',updated_at_utc=?
               WHERE work_instance_id=? AND status='eligible' AND attempt_count=? AND next_attempt_at_utc IS ?
                 AND target_anchor_role='task_lifecycle'
                 AND EXISTS (SELECT 1 FROM notification_policies p
                             WHERE p.policy_id=work_instances.notification_policy_id AND p.late_handling_kind='skip')
                 AND attempt_count=(SELECT count(*) FROM side_effect_attempts a
                                    WHERE a.work_instance_id=work_instances.work_instance_id)""",
            (sample[0], self.work_id, self.attempt_count, due),
        )
        if changed.rowcount != 1:
            _deny("claim no longer matches work")
