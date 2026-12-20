"""One logical lifecycle slot, shared by planning and serialized admission."""

import sqlite3
from dataclasses import dataclass

from spine.core.errors import SpineValidationError
from spine.core.task_completion_reminders import lifecycle_work_id
from spine.ledger.notifications import NotificationPolicyResolver
from spine.ledger.preflight import current_schema_version
from spine.ledger.task_completion_migration import RESTORATION_CANDIDATE


@dataclass(frozen=True)
class SlotWork:
    work_id: str
    source: str | None
    existing: bool
    protected_by: str | None


def resolve_slot_work(
    db: sqlite3.Connection,
    resolver: NotificationPolicyResolver,
    *,
    logical: tuple[str, str, str],
    policy_id: str,
    opportunity: str,
    route: str,
    origin: str,
) -> SlotWork:
    """Follow exact source edges, never timestamps, retry counts or row order."""
    rows = db.execute(
        """SELECT w.work_instance_id,w.notification_policy_id,w.work_origin_policy_id,w.notification_opportunity_id,
                  w.delivery_target_id,w.status,w.attempt_count,w.source_work_instance_id,w.generation_source_kind,
                  w.generation_source_ref,w.reason_code,
                  EXISTS (SELECT 1 FROM side_effect_attempts a WHERE a.work_instance_id=w.work_instance_id) AS attempted
           FROM work_instances w WHERE w.work_origin_policy_id IS NOT NULL AND w.item_id=?
           AND w.notification_intent_id=? AND w.eligible_at_utc=?""",
        logical,
    )
    children: dict[str | None, sqlite3.Row] = {}
    protected: set[str] = set()
    for row in rows:
        same = (row["notification_opportunity_id"], row["delivery_target_id"], row["work_origin_policy_id"]) == (
            opportunity, route, origin
        )
        started = row["status"] == "in_progress" or row["attempt_count"] or row["attempted"]
        if not (same or started):
            continue
        descendant = resolver.resolve(row["notification_policy_id"])
        if descendant is None or descendant["notification_policy_id"] != policy_id:
            raise SpineValidationError("environment_failure:notification_policy_id", "logical slot ancestry not proved")
        if started:
            protected.add(row["work_instance_id"])
        if same:
            source = row["source_work_instance_id"]
            if source in children:
                raise SpineValidationError("environment_failure:work_instance_id", "ambiguous lifecycle lineage")
            children[source] = row

    parent: str | None = None
    restoration_allowed = None
    while True:
        work_id = lifecycle_work_id(
            notification_opportunity_id=opportunity, delivery_target_id=route,
            work_origin_policy_id=origin, source_work_instance_id=parent,
        )
        work = children.pop(parent, None)
        if work is None:
            break
        if work["work_instance_id"] != work_id or (
            parent is not None and (work["generation_source_kind"] != "work_instance" or work["generation_source_ref"] is not None)
        ):
            raise SpineValidationError("environment_failure:work_instance_id", "invalid lifecycle work identity")
        if work["status"] != "cancelled":
            break
        if work_id in protected:
            return SlotWork(work_id, parent, False, min(protected))
        if restoration_allowed is None:
            restoration_allowed = current_schema_version(db) == RESTORATION_CANDIDATE
        if work["reason_code"] != "notification_routing_changed" or not restoration_allowed:
            raise SpineValidationError("environment_failure:work_instance_id", "cancelled lifecycle identity cannot be reused")
        parent = work_id
    if children:
        raise SpineValidationError("environment_failure:work_instance_id", "disconnected lifecycle lineage")
    protected.discard(work_id)
    witness = min(protected, default=None)
    return SlotWork(work_id, parent, work is not None, witness)
