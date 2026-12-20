"""Private TC2 storage/clock boundaries. No registry, worker or adapter calls."""

import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from threading import Event

from spine.commands import CommandContext
from spine.commands.task_completion_authoring import execute as author
from spine.core.errors import SpineValidationError
from spine.core.notifications import normalize_notification_policy
from spine.ledger import connect
from spine.ledger.notifications import insert_notification_schedule_policy
from spine.services.task_completion_materialization import SELECTOR, apply_materialization, materialize
from tests import test_task_completion_slot_storage as storage
from tests.test_task_completion_policy_storage import STAMP, LifecycleLedgerCase, authoring, context


def t(clock):
    return f"2030-06-15T{clock}Z"


class MaterializationTests(LifecycleLedgerCase):
    policy = storage.SlotStorageTests.policy

    def request(self, cmd="first", at="18:39:00", start="18:40:00", end="18:50:01", limit=3):
        return {
            "contract_version": SELECTOR,
            "command_id": cmd,
            "actor_subject_id": "owner",
            "item_id": self.item,
            "target_version": str(
                self.db.execute("SELECT current_version FROM coordination_items WHERE item_id=?", (self.item,)).fetchone()[0]
            ),
            "materialized_at_utc": t(at),
            "range_start_utc": t(start),
            "range_end_utc": t(end),
            "limit": str(limit),
        }

    def apply(self, req, clock="18:39:30", **kwargs):
        result = materialize(CommandContext(ledger=self.db), req, now=lambda: t(clock), **kwargs)
        self.assertTrue(result["ok"], result)
        return result

    def count(self, table):
        return self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    def test_fractional_clock_dry_run_commit_replay_and_overlap(self):
        self.policy()
        req = self.request()
        ctx = CommandContext(ledger=self.db)
        preview = materialize(replace(ctx, dry_run=True), req, now=lambda: t("18:40:00"))
        self.assertTrue(preview["ok"], preview)
        self.assertEqual(len(preview["created_work_instance_ids"]), 2)
        self.assertEqual(self.count("work_instances"), 0)

        def clock():
            self.assertTrue(self.db._command_write)
            self.assertTrue(self.db.in_transaction)
            return t("18:40:00.000000001")

        committed = materialize(ctx, req, now=clock)
        self.assertTrue(committed["ok"], committed)
        self.assertEqual(len(committed["created_work_instance_ids"]), 1)
        self.assertEqual(committed["creation_clock"]["effective_floor_utc"], t("18:40:00.000000001"))
        self.assertEqual(materialize(ctx, req, now=lambda: self.fail("replay sampled a clock")), committed)
        overlap = self.apply(self.request("again"), "18:45:00")
        self.assertEqual(overlap["retained_work_instance_ids"], committed["created_work_instance_ids"])
        self.assertEqual(self.count("side_effect_attempts"), 0)

    def test_future_caller_time_never_expires_queued_work(self):
        self.policy()
        queued = self.apply(self.request(at="18:33:00", end="18:42:00"), "18:33:00")
        for clock in ("18:39:00", "18:40:59", "18:41:00"):
            reply = self.apply(self.request("sample-" + clock, at="18:41:30", end="18:42:00"), clock)
            self.assertEqual(reply["selected_notification_opportunity_ids"], [])
            expired = clock == "18:41:00"
            self.assertEqual(reply["cancelled_work_instance_ids"], queued["created_work_instance_ids"] if expired else [])
            row = self.db.execute("SELECT status,reason_code FROM work_instances").fetchone()
            self.assertEqual(tuple(row), ("cancelled", "notification_slot_missed") if expired else ("eligible", None))

    def test_cancel_only_then_zero_automatic_writes(self):
        self.policy()
        first = self.apply(self.request(end="18:40:10"))
        cancelled = self.apply(self.request("late", end="18:41:30"), "18:41:00")
        self.assertEqual(cancelled["effect"], "notification_work_cancelled_only")
        self.assertEqual(cancelled["cancelled_work_instance_ids"], first["created_work_instance_ids"])
        self.assertEqual(self.db.execute("SELECT reason_code FROM work_instances").fetchone()[0], "notification_slot_missed")
        before = self.db.total_changes
        idle = self.apply(self.request("idle", end="18:41:30"), "18:41:00", automatic=True)
        self.assertNotIn("command_receipt_id", idle)
        self.assertEqual(self.db.total_changes, before)

    def test_same_slot_cadence_reversal_and_protection(self):
        a = self.policy()

        def req(cmd):
            return self.request(cmd, start="18:50:00", end="18:50:01")

        first = self.apply(req("A"))
        b = self.policy(a, "900")
        changed = self.apply(req("B"))
        self.assertEqual(changed["cancelled_work_instance_ids"], first["created_work_instance_ids"])
        restored_policy = self.policy(b)
        restored = self.apply(req("restored"))
        self.assertEqual(restored["cancelled_work_instance_ids"], changed["created_work_instance_ids"])
        self.assertNotEqual(first["created_work_instance_ids"], restored["created_work_instance_ids"])
        (work,) = restored["created_work_instance_ids"]
        self.db.execute("UPDATE work_instances SET attempt_count=1,status='failed' WHERE work_instance_id=?", (work,))
        self.policy(restored_policy, "900")
        protected = self.apply(req("protected"))
        self.assertEqual(protected["effect"], "notification_work_selection_protected")
        self.assertNotIn("audit_id", protected)
        self.assertEqual(
            protected["creation_clock"]["protected_slots"],
            [{"notification_opportunity_id": protected["selected_notification_opportunity_ids"][0], "predecessor_work_instance_id": work}],
        )
        self.assertEqual(self.count("work_instances"), 3)

    def test_composite_limit_before_changes_and_no_unlocked_sampling(self):
        self.policy()
        args = dict(item_id=self.item, evaluated_at_utc=t("18:39:00"), range_start_utc=t("18:40:00"), range_end_utc=t("18:51:00"), limit=1)
        with self.assertRaisesRegex(SpineValidationError, "serialized write"):
            apply_materialization(self.db, **args, now=lambda: self.fail("unlocked sample"))
        with self.assertRaisesRegex(SpineValidationError, "Complete selected set exceeds limit"), self.db.atomic_command():
            apply_materialization(self.db, **args, now=lambda: t("18:39:00"))
        self.assertEqual(self.count("work_instances"), 0)
        with self.db.atomic_command():
            result = apply_materialization(self.db, **args, now=lambda: t("18:40:30"))
        self.assertEqual(len(result["opportunity_work"]), 1)
        self.assertEqual(result["opportunity_work"][0]["eligible_at_utc"], t("18:50:00"))

    def test_mixed_limit_counts_lifecycle_only_after_creation_floor(self):
        self.item = self.call(
            "task.create",
            command_id="timed",
            title="Timed",
            created_at_utc=STAMP,
            due_anchor={"anchor_kind": "instant_utc", "utc_instant": t("18:40:10")},
        )["item_id"]
        self.policy()

        def finite(db, v):
            wire = authoring()
            wire.update(
                authoring_contract="spine.notification-schedule-authoring.v1",
                target={"anchor_role": "task_due", "application_scope": "item"},
                schedule={"kind": "once", "at": {"kind": "target_offset", "offset_basis": "elapsed", "offset_seconds": "0"}},
            )
            insert_notification_schedule_policy(db, normalized=normalize_notification_policy(wire, **context(self.item, str(v), "finite")))

        self.advance(2, finite)
        args = dict(item_id=self.item, evaluated_at_utc=t("18:39:00"), range_start_utc=t("18:40:00"), range_end_utc=t("18:42:00"), limit=1)
        with self.assertRaisesRegex(SpineValidationError, "Complete selected set exceeds limit"), self.db.atomic_command():
            apply_materialization(self.db, **args, now=lambda: t("18:40:00"))
        with self.db.atomic_command():
            result = apply_materialization(self.db, **args, now=lambda: t("18:40:30"))
        self.assertEqual([w["eligible_at_utc"] for w in result["opportunity_work"]], [t("18:40:10")])
        self.assertEqual(self.db.execute("SELECT target_anchor_role FROM work_instances").fetchone()[0], "task_due")

    def test_archived_cleanup_only_private_automatic(self):
        self.policy()
        first = self.apply(self.request())["created_work_instance_ids"]
        self.call("item.archive", item_id=self.item, target_version="2", archived_at_utc=t("18:39:40"))
        direct = materialize(CommandContext(ledger=self.db), self.request("guard"), now=lambda: t("18:39:41"))
        self.assertFalse(direct["ok"])
        cleaned = self.apply(self.request("auto"), "18:39:41", automatic=True)
        self.assertEqual(cleaned["effect"], "notification_work_cancelled_only")
        self.assertEqual(cleaned["cancelled_work_instance_ids"], first)
        self.assertEqual(self.db.execute("SELECT DISTINCT reason_code FROM work_instances").fetchall()[0][0], "parent_lifecycle_terminal")

    def test_competing_writers_sample_only_after_previous_commit(self):
        self.policy()
        req = self.request()
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "slots.sqlite"
            db = connect(path)
            try:
                self.db.backup(db)
                waiting = Event()

                def second():
                    other = connect(path)
                    try:
                        other.set_trace_callback(lambda stmt: waiting.set() if stmt == "BEGIN IMMEDIATE" else None)

                        def sample():
                            self.assertEqual(other.execute("SELECT count(*) FROM work_instances").fetchone()[0], 2)
                            return t("18:40:00.01")

                        return materialize(CommandContext(ledger=other), dict(req, command_id="racing"), now=sample)
                    finally:
                        other.close()

                with ThreadPoolExecutor(max_workers=1) as executor:
                    with db.atomic_command():
                        future = executor.submit(second)
                        self.assertTrue(waiting.wait(timeout=5), "contending writer did not reach lock")
                        before = apply_materialization(
                            db,
                            item_id=self.item,
                            evaluated_at_utc=req["materialized_at_utc"],
                            range_start_utc=req["range_start_utc"],
                            range_end_utc=req["range_end_utc"],
                            limit=3,
                            now=lambda: t("18:39:50"),
                        )
                    after = future.result(timeout=10)
                self.assertTrue(after["ok"], after)
                self.assertEqual(len(before["created_work_instance_ids"]), 2)
                self.assertEqual(after["created_work_instance_ids"], [])
                self.assertEqual(len(after["retained_work_instance_ids"]), 1)
                self.assertEqual(after["creation_clock"]["effective_floor_utc"], t("18:40:00.01"))
            finally:
                db.close()

    def test_edit_and_materialization_contend_in_both_lock_orders(self):
        self.call(
            "delivery_target.upsert", command_id="race-route", delivery_target_id="race-route", owner_kind="subject",
            owner_subject_id="owner", channel="test", adapter_name="openclaw", target_ref="never-send", updated_at_utc=STAMP,
        )
        prior = self.policy(route="race-route")
        req = self.request(start="18:50:00", end="18:50:01")  # shared slot at both cadences
        timing = authoring()
        timing["schedule"]["interval_seconds"] = "900"
        edit = {
            "contract_version": timing["authoring_contract"],
            "item_id": self.item,
            "target_version": req["target_version"],
            "command_id": "edit",
            "actor_subject_id": "owner",
            "updated_at_utc": t("18:39:00"),
            "notification_intent_id": prior["notification_intent_id"],
            "notification_policy_id": prior["notification_policy_id"],
            "patch": {"notification": timing},
        }

        def editor(db):
            return author("reminder.edit", edit, CommandContext(ledger=db))

        def planner(db):
            return materialize(CommandContext(ledger=db), req, now=lambda: t("18:39:00"))

        def verify_order(edit_first):
            with tempfile.TemporaryDirectory() as root:
                path = Path(root) / "race.sqlite"
                with closing(connect(path)) as seed:
                    self.db.backup(seed)
                db = connect(path)
                try:
                    committing, contending = Event(), Event()

                    def second():
                        other = connect(path)
                        try:
                            self.assertTrue(committing.wait(5))
                            other.set_trace_callback(lambda s: contending.set() if s == "BEGIN IMMEDIATE" else None)
                            return (planner if edit_first else editor)(other)
                        finally:
                            other.close()

                    def hold_commit(sql):
                        if sql == "COMMIT" and not committing.is_set():
                            committing.set()
                            contending.wait(5)

                    with ThreadPoolExecutor(max_workers=1) as pool:
                        second_result = pool.submit(second)
                        db.set_trace_callback(hold_commit)
                        first = (editor if edit_first else planner)(db)
                        db.set_trace_callback(None)
                        second_value = second_result.result(timeout=10)
                    self.assertTrue(contending.is_set())
                    changed, planned = (first, second_value) if edit_first else (second_value, first)
                    self.assertTrue(changed["ok"], changed)
                    if edit_first:
                        self.assertEqual(planned["error"]["code"], "stale_version")
                    else:
                        self.assertTrue(planned["ok"], planned)
                        self.assertEqual(len(planned["created_work_instance_ids"]), 1)

                    current = req | {"command_id": "reconcile", "target_version": changed["current_version"]}
                    result = materialize(CommandContext(ledger=db), current, now=lambda: t("18:39:00"))
                    self.assertTrue(result["ok"], result)
                    statuses = dict(db.execute("SELECT work_instance_id,status FROM work_instances"))
                    (replacement,) = result["created_work_instance_ids"]
                    self.assertEqual([wid for wid, status in statuses.items() if status == "eligible"], [replacement])
                    self.assertEqual(len(statuses), 1 if edit_first else 2)
                    if not edit_first:
                        (old,) = planned["created_work_instance_ids"]
                        self.assertEqual(statuses[old], "cancelled")
                    self.assertEqual(db.execute("SELECT count(*) FROM side_effect_attempts").fetchone()[0], 0)
                finally:
                    db.close()

        for edit_first in (True, False):
            with self.subTest(edit_first=edit_first):
                verify_order(edit_first)
