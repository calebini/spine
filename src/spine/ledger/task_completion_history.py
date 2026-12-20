"""Committed exclusions for a continuing lifecycle intent in one ledger snapshot."""

import sqlite3
from collections.abc import Mapping

from spine.core.errors import SpineValidationError
from spine.ledger.notifications import NotificationPolicyResolver, load_current_notification_policies
from spine.ledger.preflight import current_schema_version
from spine.ledger.task_completion_migration import RESTORATION_CANDIDATE


class SlotHistory:
    """Check nominal times across policy origins, independently of wall time and route."""

    def __init__(self, resolver: NotificationPolicyResolver) -> None:
        self._resolver = resolver
        self._db = resolver.connection
        self._enabled = current_schema_version(self._db) == RESTORATION_CANDIDATE
        self._successes: dict[str, tuple[str, str | None]] = {}

    def _verify(self, row: sqlite3.Row, policy_id: str) -> None:
        current = self._resolver.resolve(row["notification_policy_id"])
        if current is None or current["notification_policy_id"] != policy_id:
            raise SpineValidationError("environment_failure:notification_policy_id", "logical slot ancestry not proved")

    def latest_success(self, policy: Mapping[str, object], *, after: str) -> str | None:
        """Seek only later whole-second slots. Reuse checked ranges within this snapshot."""
        if not self._enabled:
            return None
        policy_id = str(policy["notification_policy_id"])
        upper, latest = self._successes.get(policy_id, ("9999-12-31T23:59:59Z", None))
        if latest is not None:
            return latest if latest > after else None
        if after >= upper:
            return None
        row = self._db.execute(
            """SELECT w.notification_policy_id, w.eligible_at_utc
               FROM work_instances w
               WHERE w.work_origin_policy_id IS NOT NULL AND w.item_id=? AND w.notification_intent_id=?
                 AND w.eligible_at_utc>? AND w.eligible_at_utc<=?
                 AND EXISTS (SELECT 1 FROM side_effect_attempts a
                             WHERE a.work_instance_id=w.work_instance_id AND a.attempt_status='succeeded')
               ORDER BY w.eligible_at_utc DESC LIMIT 1""",
            (policy["item_id"], policy["notification_intent_id"], after, upper),
        ).fetchone()
        if row is not None:
            self._verify(row, policy_id)
            latest = row["eligible_at_utc"]
        self._successes[policy_id] = after, latest
        return latest

    def allows(self, policy: Mapping[str, object], slot: str) -> bool:
        if not self._enabled:
            return True
        # Equality still goes through ordinary same-slot identity and attempt protection.
        if self.latest_success(policy, after=slot) is not None:
            return False
        miss = self._db.execute(
            """SELECT notification_policy_id FROM work_instances
               WHERE work_origin_policy_id IS NOT NULL AND item_id=? AND notification_intent_id=?
                 AND eligible_at_utc=? AND status='cancelled' AND reason_code='notification_slot_missed' LIMIT 1""",
            (policy["item_id"], policy["notification_intent_id"], slot),
        ).fetchone()
        if miss is None:
            return True
        self._verify(miss, str(policy["notification_policy_id"]))
        return False


def settle_skip_retry(
    db: sqlite3.Connection, *, work: Mapping[str, object], next_attempt_at_utc: str, updated_at_utc: str, reason_code: str
) -> None:
    """Settle an admitted skip failure even if a later success has closed its slot."""
    with db:
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
        policies = load_current_notification_policies(db, item_id=str(work["item_id"]))
        resolver = NotificationPolicyResolver(db, policies)
        policy = resolver.resolve(str(work["notification_policy_id"]))
        allowed = policy is not None and SlotHistory(resolver).allows(policy, str(work["eligible_at_utc"]))
        changed = db.execute(
            """UPDATE work_instances SET status=?, next_attempt_at_utc=?, updated_at_utc=?, reason_code=?
               WHERE work_instance_id=? AND status='in_progress' AND attempt_count=?""",
            (
                "eligible" if allowed else "failed",
                next_attempt_at_utc if allowed else None,
                updated_at_utc,
                reason_code,
                work["work_instance_id"],
                work["attempt_count"],
            ),
        )
        if changed.rowcount != 1:
            raise SpineValidationError("work_outcome_rejected", "retry no longer owns in-progress work")
