"""Schema-22 slot lineage and the TC1 non-dispatch boundary, without a sender."""

import sqlite3

from spine.core.errors import SpineValidationError
from spine.core.task_completion_reminders import (
    lifecycle_opportunity_id,
    lifecycle_slot_id,
    lifecycle_work_id,
    normalize_task_completion_policy,
    revise_task_completion_policy,
)
from spine.core.worker_activation import WorkerActivation
from spine.ledger.attempts import create_started_attempt
from spine.ledger.notifications import (
    insert_notification_schedule_policy,
    load_current_notification_policies,
    remove_copied_notification_policy,
)
from spine.ledger.work import get_work_instance
from spine.services.attempts import prepare_work_attempt
from spine.services.notification_rendering import resolve_notification_rendering
from spine.services.scheduling import materialize_notification_horizon
from spine.services.work import list_eligible_work
from tests.test_task_completion_policy_storage import STAMP, LifecycleLedgerCase, authoring, context

SLOT = "2030-06-15T18:50:00Z"


class SlotLedgerCase(LifecycleLedgerCase):
    def policy(self, prior=None, interval="600", route="route_1"):
        version = int(prior["item_version"]) if prior else 1

        def author(db, v):
            wire = authoring()
            wire["schedule"]["interval_seconds"] = interval
            facts = context(self.item, str(v), f"author-{v}")
            facts["delivery_target_id"] = route
            if prior is None:
                normalized = normalize_task_completion_policy(wire, **facts)
            else:
                remove_copied_notification_policy(
                    db, item_id=self.item, item_version=v, notification_intent_id=prior["notification_intent_id"]
                )
                del facts["item_id"], wire["authoring_contract"]
                facts["changed_at_utc"] = facts.pop("created_at_utc")
                normalized = revise_task_completion_policy(prior, **facts, **wire)
            insert_notification_schedule_policy(db, normalized=normalized)

        self.db.commit()
        self.advance(version, author)
        return load_current_notification_policies(self.db, item_id=self.item)[0]

    def seed_slot(self, policy, *, status="eligible", count=0):
        # Storage test only; TC1 has no operational materializer for this family.
        timing = policy["schedule"]
        slot = lifecycle_slot_id(start_at_utc=timing["start_at_utc"], interval_seconds=timing["interval_seconds"], eligible_at_utc=SLOT)
        opportunity = lifecycle_opportunity_id(
            item_id=self.item,
            notification_intent_id=policy["notification_intent_id"],
            normalized_notification_schedule_hash=policy["normalized_notification_schedule_hash"],
            notification_schedule_slot_key=slot,
            eligible_at_utc=SLOT,
        )
        origin = self.db.execute(
            "SELECT work_origin_policy_id FROM notification_policies WHERE policy_id=?", (policy["notification_policy_id"],)
        ).fetchone()[0]
        work = lifecycle_work_id(
            notification_opportunity_id=opportunity, delivery_target_id=policy["delivery_target_id"], work_origin_policy_id=origin
        )
        self.db.execute(
            """INSERT INTO work_instances(work_instance_id,item_id,item_version,notification_policy_id,
            notification_policy_item_version,notification_intent_id,notification_opportunity_id,
            normalized_notification_schedule_hash,target_anchor_role,application_scope,delivery_target_id,
            work_kind,eligible_at_utc,status,attempt_count,created_at_utc,updated_at_utc,work_origin_policy_id)
            VALUES(?,?,?,?,?,?,?,?,'task_lifecycle','item',?,'notification_reminder',?,?,?,?,?,?)""",
            (
                work,
                self.item,
                policy["item_version"],
                policy["notification_policy_id"],
                policy["item_version"],
                policy["notification_intent_id"],
                opportunity,
                policy["normalized_notification_schedule_hash"],
                policy["delivery_target_id"],
                SLOT,
                status,
                count,
                STAMP,
                STAMP,
                origin,
            ),
        )
        return work

class SlotStorageTests(SlotLedgerCase):
    def exercise_reversal(self, *, interval="600", route="route_1"):
        a = self.policy()
        original = self.seed_slot(a)
        b = self.policy(a, interval, route)
        with self.assertRaises(sqlite3.IntegrityError):
            self.seed_slot(b)  # Cannot have two runnable identities at a shared instant.
        self.db.execute("UPDATE work_instances SET status='cancelled' WHERE work_instance_id=?", (original,))
        changed = self.seed_slot(b)
        self.db.execute("UPDATE work_instances SET status='cancelled' WHERE work_instance_id=?", (changed,))
        restored_policy = self.policy(b)
        restored = self.seed_slot(restored_policy)
        with self.assertRaises(sqlite3.IntegrityError):
            self.seed_slot(restored_policy)
        self.assertEqual(
            dict(self.db.execute("SELECT work_instance_id,status FROM work_instances")),
            {original: "cancelled", changed: "cancelled", restored: "eligible"},
        )
        self.assertEqual(len({original, changed, restored}), 3)

    def test_cadence_reversal_preserves_cancelled_history(self):
        self.exercise_reversal(interval="900")

    def test_route_reversal_preserves_cancelled_history(self):
        self.exercise_reversal(route="route_2")

    def test_protected_predecessors_block_replacement(self):
        a = self.policy()
        predecessor = self.seed_slot(a, status="in_progress")
        b = self.policy(a, "900")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "protected history"):
            self.seed_slot(b)
        self.db.execute("UPDATE work_instances SET status='failed',attempt_count=1 WHERE work_instance_id=?", (predecessor,))
        with self.assertRaisesRegex(sqlite3.IntegrityError, "protected history"):
            self.seed_slot(b)

    def test_dormant_work_is_neither_scheduled_nor_admitted(self):
        policy = self.policy()
        work = self.seed_slot(policy)
        self.db.commit()
        cycle = materialize_notification_horizon(self.db, evaluated_at_utc=SLOT, horizon_seconds=600, max_items=8)
        self.assertEqual((cycle.items_scanned, cycle.items_repaired, cycle.failures), (0, 0, ()))
        self.assertEqual(list_eligible_work(self.db, now_utc=SLOT), [])
        for gate in (prepare_work_attempt, create_started_attempt):
            with self.assertRaisesRegex(SpineValidationError, "not active"):
                gate(
                    self.db,
                    work_instance_id=work,
                    attempted_at_utc=SLOT,
                    adapter_name="test",
                    idempotency_key="never-send",
                    request_envelope={},
                )
        self.assertEqual(self.db.execute("SELECT count(*) FROM side_effect_attempts").fetchone()[0], 0)

    def test_durable_attempt_alone_protects_the_slot(self):
        a = self.policy()
        predecessor = self.seed_slot(a, status="in_progress", count=1)
        self.db.commit()
        activation = WorkerActivation(lambda: SLOT)
        interval = activation.activate()
        with activation.bind(interval.identity, interval.activated_at_utc, predecessor):
            rendering = resolve_notification_rendering(
                self.db, work_row=get_work_instance(self.db, predecessor), attempt_id="witness", attempted_at_utc=SLOT,
            )
            # Real immutable attempt/rendering evidence, without invoking any adapter.
            prepare_work_attempt(self.db, work_instance_id=predecessor, attempt_id="witness", attempted_at_utc=SLOT,
                                 adapter_name="test", idempotency_key="only-once", notification_rendering=rendering,
                                 request_envelope={"body_text": rendering.body_text, "target_ref": "route_1", "channel_hint": "test",
                                                   "notification_rendering_id": rendering.notification_rendering_id,
                                                   "rendered_content_hash": rendering.rendered_content_hash})
        # Isolate protection by the attempt alone, even if the historical count says zero.
        self.db.execute("UPDATE work_instances SET status='failed',attempt_count=0 WHERE work_instance_id=?", (predecessor,))
        b = self.policy(a, "900")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "protected history"):
            self.seed_slot(b)
