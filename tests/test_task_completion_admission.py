"""Real SQLite lease/attempt ordering with a controlled worker clock and no transport."""

import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

from spine.commands import CommandContext, handle
from spine.commands.task_completion_authoring import execute
from spine.core.errors import SpineValidationError
from spine.core.worker_activation import WorkerActivation
from spine.ledger import connect
from spine.ledger.attempts import create_started_attempt
from spine.ledger.task_completion_migration import install_restoration_candidate
from spine.ledger.work import get_work_instance
from spine.services.attempts import prepare_work_attempt, record_attempt_failure, record_attempt_success
from spine.services.notification_rendering import resolve_notification_rendering
from spine.services.task_completion_materialization import materialize
from spine.services.work import list_eligible_work, retry_work, start_work, succeed_work
from tests.test_task_completion_policy_storage import FIXTURES
from tests.test_task_completion_slot_storage import SLOT, SlotLedgerCase


class LifecycleAdmissionTests(SlotLedgerCase):
    def setUp(self):
        super().setUp()
        self.db.execute("UPDATE delivery_targets SET adapter_name='openclaw' WHERE delivery_target_id='route_1'")
        self.db.commit()
        self.p = self.policy()
        self.work = self.seed_slot(self.p)
        self.db.commit()
        self.now = SLOT
        self.activation = WorkerActivation(now=lambda: self.now)
        self.interval = self.activation.activate()

    def bound(self):
        return self.activation.bind(self.interval.identity, self.interval.activated_at_utc, self.work)

    def listing(self):
        return [r["work_instance_id"] for r in list_eligible_work(self.db, now_utc=SLOT, activation=self.activation.current)]

    def lease(self, db):
        return start_work(db, work_instance_id=self.work, started_at_utc=SLOT)

    def attempt(self, db, identity="first", *, before_insert=None, overrides=None):
        rendered = resolve_notification_rendering(db, work_row=get_work_instance(db, self.work), attempt_id=identity, attempted_at_utc=SLOT)
        return prepare_work_attempt(
            db,
            work_instance_id=self.work,
            attempt_id=identity,
            attempted_at_utc=SLOT,
            adapter_name="openclaw",
            idempotency_key=identity,
            request_envelope={
                "body_text": rendered.body_text,
                "target_ref": "route_1",
                "channel_hint": "test",
                "notification_rendering_id": rendered.notification_rendering_id,
                "rendered_content_hash": rendered.rendered_content_hash,
                **(overrides or {}),
            },
            notification_rendering=rendered,
            pre_write_check=before_insert,
        )

    def test_restored_row_alone_can_start_and_protected_slot_cannot_fork(self):
        old = self.work
        self.db.execute("UPDATE work_instances SET status='cancelled',reason_code='notification_routing_changed'")
        self.db.commit()
        install_restoration_candidate(self.db, applied_at_utc="2030-06-15T18:49:00Z")
        request = json.loads((FIXTURES / "materialize.json").read_text())["request"]
        request.update(item_id=self.item, actor_subject_id="owner", materialized_at_utc=SLOT,
                       range_start_utc=SLOT, range_end_utc="2030-06-15T18:50:01Z")

        def plan(command):
            req = dict(request, command_id=command, target_version=str(self.p["item_version"]))
            reply = materialize(CommandContext(ledger=self.db), req, now=lambda: SLOT)
            self.assertTrue(reply["ok"], reply)
            return reply

        (restored,) = plan("restore")["created_work_instance_ids"]
        self.assertEqual(self.listing(), [restored])
        with self.bound(), self.assertRaises(SpineValidationError):
            self.lease(self.db)
        self.work = restored
        with self.bound():
            self.lease(self.db)
            self.assertTrue(self.attempt(self.db).may_start_external_write)
        self.p = self.policy(self.p, route="route_2")
        for stage in ("in-progress", "attempted"):
            result = plan(stage)
            self.assertEqual(result["effect"], "notification_work_selection_protected")
            self.assertEqual(result["creation_clock"]["protected_slots"][0]["predecessor_work_instance_id"], restored)
            if stage == "in-progress":
                with self.bound():
                    record_attempt_success(self.db, attempt_id="first", completed_at_utc=SLOT)
                    succeed_work(self.db, work_instance_id=restored, succeeded_at_utc=SLOT)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM work_instances").fetchone()[0], 2)
        self.assertEqual(dict(self.db.execute("SELECT work_instance_id,status FROM work_instances")),
                         {old: "cancelled", restored: "succeeded"})
        self.assertEqual([r[0] for r in self.db.execute("SELECT work_instance_id FROM side_effect_attempts")], [restored])

    def test_exact_bounds_reactivation_and_no_evidence(self):
        self.now = "2030-06-15T18:50:10.000000001Z"
        self.assertFalse(list_eligible_work(self.db, now_utc="2030-06-15T18:49:59Z", activation=self.interval))
        self.assertEqual(self.listing(), [self.work])
        self.now = "2030-06-15T18:50:59.999999999Z"
        self.assertEqual(self.listing(), [self.work])
        self.now = "2030-06-15T18:51:00Z"
        self.assertEqual(self.listing(), [])
        self.now = SLOT
        with self.bound():
            self.lease(self.db)
            for gate in (create_started_attempt, prepare_work_attempt):
                with self.assertRaisesRegex(SpineValidationError, "stale_work_instance"):
                    gate(
                        self.db,
                        work_instance_id=self.work,
                        attempted_at_utc=SLOT,
                        adapter_name="test",
                        idempotency_key="no-unrendered",
                        request_envelope={},
                    )
            self.activation.deactivate()
            new = self.activation.activate()
            self.assertEqual(new.activated_at_utc, self.interval.activated_at_utc)
            self.assertNotEqual(new.identity, self.interval.identity)
            with self.assertRaisesRegex(SpineValidationError, "stale_work_instance"):
                self.attempt(self.db)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM side_effect_attempts").fetchone()[0], 0)

    def test_recovery_misses_even_by_fraction_and_bad_clock_never_admits(self):
        self.now = "2030-06-15T18:50:00.000000001Z"
        self.activation.activate()
        before = self.db.total_changes
        self.assertEqual(self.listing(), [])
        self.now = "bad"
        self.assertEqual(self.listing(), [])
        self.assertIsNone(self.activation.current)
        with self.assertRaisesRegex(SpineValidationError, "clock"):
            self.activation.activate()
        self.assertIsNone(self.activation.current)
        self.assertEqual(self.db.total_changes, before)

    def test_exact_cutoff_and_outbound_identity(self):
        req = json.loads((FIXTURES / "direct_edit.json").read_text())["request"]
        req.update(
            item_id=self.item,
            actor_subject_id="owner",
            target_version=str(self.p["item_version"]),
            notification_intent_id=self.p["notification_intent_id"],
            notification_policy_id=self.p["notification_policy_id"],
        )
        req["patch"]["notification"]["schedule"].update(interval_seconds="600", cutoff_at_utc="2030-06-15T18:50:12Z")
        result = execute("reminder.edit", req, CommandContext(ledger=self.db))
        self.assertTrue(result["ok"], result)
        from spine.ledger.notifications import load_current_notification_policies

        self.db.execute("UPDATE work_instances SET status='cancelled' WHERE work_instance_id=?", (self.work,))
        self.work = self.seed_slot(load_current_notification_policies(self.db, item_id=self.item)[0])
        self.db.commit()
        self.now = "2030-06-15T18:50:11.999999999Z"
        self.assertEqual(self.listing(), [self.work])
        with self.bound():
            self.lease(self.db)
            for overrides in ({"body_text": "wrong"}, {"target_ref": "other destination"}, {"channel_hint": "other"}):
                with self.subTest(overrides=overrides), self.assertRaisesRegex(SpineValidationError, "persistence_conflict"):
                    self.attempt(self.db, overrides=overrides)
            self.now = "2030-06-15T18:50:12Z"
            with self.assertRaisesRegex(SpineValidationError, "stale_work_instance"):
                self.attempt(self.db)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM side_effect_attempts").fetchone()[0], 0)

    def test_retry_uses_the_same_slot_and_cannot_cross_the_deadline(self):
        with self.bound():
            self.lease(self.db)
            self.assertTrue(self.attempt(self.db).may_start_external_write)
            record_attempt_failure(self.db, attempt_id="first", completed_at_utc=SLOT, reason_code="temporary")
            retry_work(self.db, work_instance_id=self.work, next_attempt_at_utc=SLOT, updated_at_utc=SLOT, reason_code="temporary")
            self.lease(self.db)
            self.now = "2030-06-15T18:50:59.999999999Z"

            def at_deadline(_db):
                self.now = "2030-06-15T18:51:00Z"

            with self.assertRaisesRegex(SpineValidationError, "stale_work_instance"):
                self.attempt(self.db, "retry", before_insert=at_deadline)
        rows = self.db.execute("SELECT attempt_id,attempt_status FROM side_effect_attempts").fetchall()
        self.assertEqual([tuple(r) for r in rows], [("first", "failed")])

    def stop(self, db, operation):
        base = {"item_id": self.item, "target_version": str(self.p["item_version"]), "command_id": "stop", "actor_subject_id": "owner"}
        if operation in ("reminder.disable", "reminder.edit"):
            req = json.loads((FIXTURES / ("direct_" + operation.split(".")[1] + ".json")).read_text())["request"]
            req.update(
                **base, notification_policy_id=self.p["notification_policy_id"], notification_intent_id=self.p["notification_intent_id"]
            )
            result = execute(operation, req, CommandContext(ledger=db))
        else:
            stamp = {"task.complete": "completed_at_utc", "task.cancel": "cancelled_at_utc", "item.archive": "archived_at_utc"}[operation]
            result = handle(operation, {**base, stamp: SLOT}, CommandContext(ledger=db))
        self.assertTrue(result["ok"], result)

    def test_stop_and_attempt_in_both_serialized_orders(self):
        for operation in ("task.complete", "task.cancel", "item.archive", "reminder.disable", "reminder.edit"):
            for stop_first in (True, False):
                with self.subTest(operation=operation, stop_first=stop_first), tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "copy.sqlite"
                    bootstrap = connect(path)
                    self.db.backup(bootstrap)
                    bootstrap.close()
                    worker, writer = connect(path), connect(path)
                    try:
                        with self.bound():
                            self.lease(worker)
                            if stop_first:
                                self.stop(writer, operation)
                                with self.assertRaisesRegex(SpineValidationError, "stale_work_instance"):
                                    self.attempt(worker)
                                self.assertEqual(worker.execute("SELECT COUNT(*) FROM side_effect_attempts").fetchone()[0], 0)
                            else:
                                self.assertTrue(self.attempt(worker).may_start_external_write)
                                self.stop(writer, operation)
                                record_attempt_success(worker, attempt_id="first", completed_at_utc=SLOT)
                                self.assertEqual(
                                    succeed_work(worker, work_instance_id=self.work, succeeded_at_utc=SLOT).status, "succeeded"
                                )
                                self.assertEqual(
                                    worker.execute("SELECT attempt_status FROM side_effect_attempts").fetchone()[0], "succeeded"
                                )
                    finally:
                        worker.close()
                        writer.close()

    def test_writer_wait_until_exclusive_end_does_not_admit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wait.sqlite"
            db = connect(path)
            self.db.backup(db)
            db.close()
            db = connect(path)
            waiting = Event()
            try:
                with self.bound():
                    self.lease(db)
                db.execute("BEGIN IMMEDIATE")

                def try_start():
                    worker = connect(path)
                    try:
                        worker.set_trace_callback(lambda s: waiting.set() if s == "BEGIN IMMEDIATE" else None)
                        with self.bound(), self.assertRaisesRegex(SpineValidationError, "stale_work_instance"):
                            self.attempt(worker)
                    finally:
                        worker.close()

                with ThreadPoolExecutor(max_workers=1) as pool:
                    future = pool.submit(try_start)
                    try:
                        self.assertTrue(waiting.wait(timeout=5), "attempt did not reach independent writer lock")
                        self.now = "2030-06-15T18:51:00Z"
                    finally:
                        db.rollback()
                    future.result(timeout=10)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM side_effect_attempts").fetchone()[0], 0)
            finally:
                db.close()
