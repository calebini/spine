import copy
import json
import sqlite3
import unittest
from datetime import datetime
from unittest.mock import patch

from spine.commands import CommandContext, handle
from spine.commands.task_completion_authoring import execute
from spine.core.errors import SpineValidationError
from spine.core.task_completion_reminders import lifecycle_work_id
from spine.core.worker_activation import WorkerActivation
from spine.ledger.migrate import migrate_schema, verify_schema
from spine.ledger.notifications import NotificationPolicyResolver, load_current_notification_policies
from spine.ledger.preflight import verify_runtime_schema
from spine.ledger.task_completion_lineage import resolve_slot_work
from spine.ledger.task_completion_migration import RESTORATION_CANDIDATE, install_restoration_candidate
from spine.services.task_completion_horizon import TaskCompletionHorizon
from spine.services.task_completion_materialization import materialize
from spine.services.work import list_eligible_work
from tests.test_task_completion_materialization import t
from tests.test_task_completion_policy_storage import FIXTURES, STAMP, LifecycleLedgerCase


class RestorationUpgradeTests(unittest.TestCase):
    def test_outage_and_uncovered_later_slot_on_the_ordered_upgrade_path(self):
        case = PrivateDirectAuthoring()
        self.addCleanup(case.doCleanups)
        # Pin the current harness to the original catalog for authoring only.
        with (
            patch("spine.ledger.sqlite.IMPLEMENTED_LEDGER_SCHEMA_VERSION", 23),
            patch("spine.commands.core.IMPLEMENTED_LEDGER_SCHEMA_VERSION", 23),
            patch("spine.commands.task_completion_runtime.IMPLEMENTED_LEDGER_SCHEMA_VERSION", 23),
            patch("spine.ledger.preflight.CURRENT_SCHEMA_VERSION", 23),
        ):
            case.setUp()
            verify_runtime_schema(case.db, expected_version=23)
            body, _, queued = case.queue()
            case.cancel_for_route(body, "18:33:01")
            case.toggle("active", "18:33:02")
            restore = dict(body, command_id="restore", materialized_at_utc=t("18:33:03"))
            error = materialize(CommandContext(ledger=case.db), restore, now=lambda: t("18:33:03"))["error"]
            self.assertEqual((error["code"], error["field"]), ("environment_failure", "work_instance_id"))
            with self.assertRaisesRegex(SpineValidationError, "ledger_schema_version_mismatch"):
                install_restoration_candidate(case.db, applied_at_utc=t("18:33:04"))

        self.assertEqual(migrate_schema(case.db).applied_versions, (24, 25, 26))
        planner = TaskCompletionHorizon()

        def sweep(at):
            return planner.reconcile(case.db, evaluated_at_utc=t(at), now=lambda: t(at), horizon_seconds=1050,
                                     max_items=1, actor_subject_id="owner")

        for at in ("18:33:05", "18:39:59"):
            (failure,) = sweep(at).failures
            self.assertEqual(failure["error"], error)
            self.assertEqual(dict(case.db.execute("SELECT eligible_at_utc,status FROM work_instances")), {t("18:40:00"): "cancelled"})
        later = sweep("18:40:01")
        self.assertEqual((later.failures, later.items_repaired), ((), 1))
        self.assertEqual(dict(case.db.execute("SELECT eligible_at_utc,status FROM work_instances")),
                         {t("18:40:00"): "cancelled", t("18:50:00"): "eligible"})
        install_restoration_candidate(case.db, applied_at_utc=t("18:40:02"))
        self.assertEqual(case.plan(body, "queue", "18:33:00"), queued)
        # Upgrading after the missed nominal instant cannot authorize catch-up.
        before = case.db.total_changes
        self.assertEqual(sweep("18:40:03").failures, ())
        self.assertEqual(case.db.total_changes, before)


class PrivateDirectAuthoring(LifecycleLedgerCase):
    def setUp(self):
        super().setUp()
        for route in ("claw", "claw2"):
            self.call(
                "delivery_target.upsert",
                command_id=route,
                delivery_target_id=route,
                owner_kind="subject",
                owner_subject_id="owner",
                channel="test",
                adapter_name="openclaw",
                target_ref=route,
                updated_at_utc=STAMP,
            )

    def request(self, name, prior=None):
        req = json.loads((FIXTURES / f"direct_{name}.json").read_text())["request"]
        req.update(item_id=self.item, actor_subject_id="owner", command_id=name)
        if name == "create":
            req.update(delivery_target_id="claw", recipient_subject_id="owner")
        if prior:
            req.update(
                target_version=prior["current_version"], **{k: prior[k] for k in ("notification_policy_id", "notification_intent_id")}
            )
        return req

    def cmd(self, name, req, *, dry=False):
        return execute("reminder." + name, req, CommandContext(ledger=self.db, dry_run=dry))

    def queue(self, *, slot="18:40:00", cutoff=None):
        req = self.request("create")
        if cutoff:
            req["notification"]["schedule"]["cutoff_at_utc"] = t(cutoff)
        created = self.call("reminder.create", **req)
        body = json.loads((FIXTURES / "materialize.json").read_text())["request"]
        body.update(item_id=self.item, actor_subject_id="owner", target_version=created["current_version"],
                    range_start_utc=t(slot), range_end_utc=t("18:51:01" if cutoff else "18:42:00"))
        queued = self.plan(body, "queue", "18:33:00")
        self.assertEqual(len(queued["created_work_instance_ids"]), 1)
        return body, created, queued

    def plan(self, body, command, at):
        req = dict(body, command_id=command, materialized_at_utc=t(at))
        reply = materialize(CommandContext(ledger=self.db), req, now=lambda: t(at))
        self.assertTrue(reply["ok"], reply)
        return reply

    def toggle(self, status, at):
        self.call("delivery_target.upsert", command_id="target-" + at, delivery_target_id="claw",
                  owner_kind="subject", owner_subject_id="owner", channel="test", adapter_name="openclaw",
                  target_ref="claw", status=status, updated_at_utc=t(at))

    def cancel_for_route(self, body, at):
        self.toggle("inactive", at)
        reply = self.plan(body, "cancel-" + at, at)
        self.assertEqual(reply["effect"], "notification_work_cancelled_only")
        return reply["cancelled_work_instance_ids"]

    def test_restoration_after_cancellation_migrates_history_and_replays(self):
        body, policy, queued = self.queue()
        (root,) = queued["created_work_instance_ids"]
        self.assertEqual(self.cancel_for_route(body, "18:33:01"), [root])
        self.toggle("active", "18:33:02")
        restore = dict(body, command_id="restore", materialized_at_utc=t("18:33:02"))
        ctx = CommandContext(ledger=self.db)
        # Reproduce on the frozen predecessor, then submit that same failed request after upgrade.
        verify_runtime_schema(self.db, expected_version=26)
        failure = materialize(ctx, restore, now=lambda: t("18:33:02"))["error"]
        self.assertEqual((failure["code"], failure["field"]), ("environment_failure", "work_instance_id"))
        cycle = TaskCompletionHorizon().reconcile(
            self.db, evaluated_at_utc=t("18:33:02"), horizon_seconds=480, max_items=1,
            now=lambda: t("18:33:02"), actor_subject_id="owner",
        )
        self.assertEqual(cycle.failures, ({"operation": "materialize", "item_id": self.item, "error": failure},))
        self.assertEqual(cycle.items_repaired, 0)
        self.assertEqual(self.plan(body, "queue", "18:33:00"), queued)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM work_instances").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM command_receipts WHERE command_id='restore'").fetchone()[0], 0)
        original = dict(self.db.execute("SELECT * FROM work_instances").fetchone())
        self.assertEqual((original["status"], original["reason_code"], original["attempt_count"]),
                         ("cancelled", "notification_routing_changed", 0))
        data = [s for s in self.db.iterdump() if s.startswith("INSERT INTO") and '"ledger_schema"' not in s]
        install_restoration_candidate(self.db, applied_at_utc=t("18:33:02"))
        self.assertEqual(data, [s for s in self.db.iterdump() if s.startswith("INSERT INTO") and '"ledger_schema"' not in s])
        with self.assertRaisesRegex(SpineValidationError, "ledger_schema_version_mismatch"):
            verify_runtime_schema(self.db)
        with self.assertRaisesRegex(SpineValidationError, "ledger_schema_unsupported"):
            migrate_schema(self.db)

        first = self.plan(body, "restore", "18:33:02")
        (child,) = first["created_work_instance_ids"]
        self.assertEqual(self.plan(body, "overlap", "18:33:03")["retained_work_instance_ids"], [child])
        self.assertEqual(self.cancel_for_route(body, "18:33:04"), [child])
        self.toggle("active", "18:33:05")
        (tip,) = self.plan(body, "restore-again", "18:33:05")["created_work_instance_ids"]
        self.assertEqual(self.plan(body, "overlap-again", "18:33:06")["retained_work_instance_ids"], [tip])
        before = self.db.total_changes
        self.assertEqual(materialize(ctx, restore, now=lambda: self.fail("replay sampled time")), first)
        self.assertEqual(self.plan(body, "queue", "18:33:00"), queued)
        self.assertEqual(self.db.total_changes, before)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM notification_policies").fetchone()[0], 1)
        rows = {r["work_instance_id"]: dict(r) for r in self.db.execute("SELECT * FROM work_instances")}
        self.assertEqual(rows[root], original)
        self.assertEqual(len(rows), 3)
        for key, source in ((root, None), (child, root), (tip, child)):
            row = rows[key]
            self.assertEqual(row["status"], "eligible" if key == tip else "cancelled")
            self.assertEqual(row["source_work_instance_id"], source)
            self.assertEqual(row["notification_policy_id"], policy["notification_policy_id"])
            self.assertEqual(row["work_origin_policy_id"], policy["notification_policy_id"])
            self.assertEqual(row["notification_opportunity_id"], original["notification_opportunity_id"])
            self.assertEqual(key, lifecycle_work_id(
                notification_opportunity_id=original["notification_opportunity_id"], delivery_target_id="claw",
                work_origin_policy_id=policy["notification_policy_id"], source_work_instance_id=source,
            ))
        self.assertEqual(self.db.execute("SELECT count(*) FROM side_effect_attempts").fetchone()[0], 0)
        self.assertEqual(verify_schema(self.db, expected_version=RESTORATION_CANDIDATE).schema_version, RESTORATION_CANDIDATE)

    def test_restoration_follows_exact_copy_and_rejects_broken_ancestry(self):
        body, policy, queued = self.queue()
        self.cancel_for_route(body, "18:33:01")
        self.toggle("active", "18:33:02")
        self.advance(int(policy["current_version"]))
        self.db.commit()
        body.update(target_version=str(int(policy["current_version"]) + 1))
        install_restoration_candidate(self.db, applied_at_utc=t("18:33:03"))
        (restored,) = self.plan(body, "copied", "18:33:04")["created_work_instance_ids"]
        row = self.db.execute("SELECT * FROM work_instances WHERE work_instance_id=?", (restored,)).fetchone()
        self.assertNotEqual(row["notification_policy_id"], policy["notification_policy_id"])
        self.assertEqual(row["work_origin_policy_id"], policy["notification_policy_id"])
        self.assertEqual(row["source_work_instance_id"], queued["created_work_instance_ids"][0])
        self.assertEqual(self.plan(body, "again", "18:33:05")["retained_work_instance_ids"], [restored])
        # Model a proposed policy with the same intent and origin but no exact source edge.
        (copy,) = load_current_notification_policies(self.db, item_id=self.item)
        del copy["source_notification_policy_id"]
        with self.assertRaisesRegex(SpineValidationError, "logical slot ancestry not proved"):
            resolve_slot_work(
                self.db, NotificationPolicyResolver(self.db, [copy]),
                logical=(self.item, row["notification_intent_id"], row["eligible_at_utc"]),
                policy_id=row["notification_policy_id"], opportunity=row["notification_opportunity_id"],
                route=row["delivery_target_id"], origin=row["work_origin_policy_id"],
            )

    def test_candidate_constraints_preserve_cancelled_rows_and_reject_forks(self):
        body, _, queued = self.queue()
        self.cancel_for_route(body, "18:33:01")
        self.toggle("active", "18:33:02")
        install_restoration_candidate(self.db, applied_at_utc=t("18:33:03"))
        (child,) = self.plan(body, "restored", "18:33:04")["created_work_instance_ids"]
        (root,) = queued["created_work_instance_ids"]
        with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable cancelled"):
            self.db.execute("UPDATE work_instances SET status='eligible' WHERE work_instance_id=?", (root,))
        with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable lifecycle"):
            self.db.execute("UPDATE work_instances SET source_work_instance_id=NULL WHERE work_instance_id=?", (child,))
        self.db.rollback()
        self.assertEqual(self.cancel_for_route(body, "18:33:05"), [child])
        row = dict(self.db.execute("SELECT * FROM work_instances WHERE work_instance_id=?", (child,)).fetchone())
        row.update(work_instance_id="fork", status="eligible", reason_code=None)
        insert = f"INSERT INTO work_instances ({','.join(row)}) VALUES ({','.join(':' + k for k in row)})"
        with self.assertRaisesRegex(sqlite3.IntegrityError, "UNIQUE constraint failed: work_instances.source_work_instance_id"):
            self.db.execute(insert, row)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "invalid lifecycle restoration source"):
            self.db.execute(insert, row | {"notification_opportunity_id": "unrelated"})

    def test_candidate_automatic_repair_when_cancelled_tip_is_the_only_slot(self):
        # No missing later slot can independently trigger this materialization.
        self.assert_automatic_repair(480, [t("18:40:00")])

    def test_candidate_automatic_repair_then_idle_and_trusted_local_overlap(self):
        self.assert_automatic_repair(1050, [t("18:40:00"), t("18:50:00")])

    def assert_automatic_repair(self, horizon_seconds, expected_slots):
        install_restoration_candidate(self.db, applied_at_utc=STAMP)
        # Rehearse the proposed selector on the candidate without promoting the default runtime.
        with patch("spine.commands.task_completion_runtime.IMPLEMENTED_LEDGER_SCHEMA_VERSION", RESTORATION_CANDIDATE):
            body, _, queued = self.queue()
            self.cancel_for_route(body, "18:33:01")
            self.toggle("active", "18:33:02")
            planner = TaskCompletionHorizon()

            def cycle():
                return planner.reconcile(self.db, evaluated_at_utc=t("18:33:03"), horizon_seconds=horizon_seconds, max_items=1,
                                         now=lambda: t("18:33:03"), actor_subject_id="owner")

            result = cycle()
            self.assertFalse(result.failures)
            self.assertEqual(result.items_repaired, 1)
            self.assertEqual([r[0] for r in self.db.execute(
                "SELECT eligible_at_utc FROM work_instances WHERE status='eligible' ORDER BY eligible_at_utc"
            )], expected_slots)
            before = self.db.total_changes
            result = cycle()
            self.assertFalse(result.failures)
            self.assertEqual(result.items_repaired, 0)
            self.assertEqual(self.db.total_changes, before)
            with patch("spine.services.task_completion_materialization.datetime", wraps=datetime) as clock:
                clock.now.return_value = datetime.fromisoformat(t("18:33:04"))
                req = dict(body, command_id="overlap", materialized_at_utc=t("18:33:04"))
                reply = self.call("notification_work.materialize", **req)
            self.assertEqual(reply["creation_clock"]["trusted_at_utc"], t("18:33:04.000000"))
            self.assertEqual(reply["effect"], "notification_work_all_retained")
            (tip,) = reply["retained_work_instance_ids"]
            row = self.db.execute("SELECT source_work_instance_id FROM work_instances WHERE work_instance_id=?", (tip,)).fetchone()
            self.assertEqual(row[0], queued["created_work_instance_ids"][0])

    def test_candidate_rollback_leaves_schema_25_and_all_data(self):
        self.queue()
        before = list(self.db.iterdump())
        with (
            patch("spine.ledger.migrate.verify_schema", side_effect=SpineValidationError("fault", "after DDL")),
            self.assertRaisesRegex(SpineValidationError, "after DDL"),
        ):
            install_restoration_candidate(self.db, applied_at_utc=t("18:33:02"))
        self.assertFalse(self.db.in_transaction)
        self.assertEqual(list(self.db.iterdump()), before)
        verify_schema(self.db, expected_version=26)
        install_restoration_candidate(self.db, applied_at_utc=t("18:33:02"))

    def test_candidate_rejects_existing_unproven_source(self):
        self.queue()
        self.db.execute("UPDATE work_instances SET source_work_instance_id=work_instance_id,generation_source_kind='work_instance'")
        self.db.commit()
        with self.assertRaisesRegex(SpineValidationError, "unexpected lifecycle work ancestry"):
            install_restoration_candidate(self.db, applied_at_utc=t("18:33:02"))
        verify_runtime_schema(self.db, expected_version=26)

    def test_in_progress_predecessor_alone_blocks_new_origin(self):
        body, prior, queued = self.queue()
        self.db.execute("UPDATE work_instances SET status='in_progress',attempt_count=0")
        self.db.commit()
        req = self.request("edit", prior)
        req.update(command_id="switch", patch={"delivery_target_id": "claw2"}, updated_at_utc=t("18:33:01"))
        edited = self.call("reminder.edit", **req)
        body["target_version"] = edited["current_version"]
        install_restoration_candidate(self.db, applied_at_utc=t("18:33:02"))
        protected = self.plan(body, "protected", "18:33:03")
        self.assertEqual(protected["effect"], "notification_work_selection_protected")
        self.assertEqual(protected["creation_clock"]["protected_slots"][0]["predecessor_work_instance_id"],
                         queued["created_work_instance_ids"][0])
        self.assertEqual([r[0] for r in self.db.execute("SELECT status FROM work_instances")], ["in_progress"])

    def test_restore_with_protected_cancelled_row_does_not_replace(self):
        body, _, queued = self.queue()
        self.db.execute("UPDATE work_instances SET attempt_count=1,status='cancelled',reason_code='notification_routing_changed'")
        self.db.commit()
        install_restoration_candidate(self.db, applied_at_utc=t("18:33:02"))
        reply = self.plan(body, "protected", "18:33:03")
        self.assertEqual(reply["created_work_instance_ids"], [])
        (witness,) = reply["creation_clock"]["protected_slots"]
        self.assertEqual(witness["predecessor_work_instance_id"], queued["created_work_instance_ids"][0])

    def test_restore_before_cleanup_retains_original(self):
        body, _, queued = self.queue()
        self.toggle("inactive", "18:33:01")
        self.toggle("active", "18:33:02")
        reply = self.plan(body, "retain", "18:33:03")
        self.assertEqual(reply["effect"], "notification_work_all_retained")
        self.assertEqual(reply["retained_work_instance_ids"], queued["created_work_instance_ids"])

    def test_restore_by_explicit_policy_edits_has_three_origins(self):
        body, prior, _ = self.queue()
        for target, at in (("claw2", "18:33:01"), ("claw", "18:33:02")):
            req = self.request("edit", prior)
            req.update(command_id="switch-" + target, patch={"delivery_target_id": target}, updated_at_utc=t(at))
            prior = self.call("reminder.edit", **req)
            body.update(target_version=prior["current_version"])
            self.assertEqual(self.plan(body, "plan-" + target, at)["effect"], "notification_work_reconciled")
        rows = self.db.execute("SELECT status,work_origin_policy_id,source_work_instance_id FROM work_instances").fetchall()
        self.assertEqual(sorted(r[0] for r in rows), ["cancelled", "cancelled", "eligible"])
        self.assertEqual(len({r[1] for r in rows}), 3)
        self.assertTrue(all(r[2] is None for r in rows))

    def test_direct_reversal_before_reconciliation_invalidates_original_work(self):
        body, prior, queued = self.queue()
        (original,) = queued["created_work_instance_ids"]
        for target, at in (("claw2", "18:33:01"), ("claw", "18:33:02")):
            req = self.request("edit", prior)
            req.update(command_id="switch-" + target, patch={"delivery_target_id": target}, updated_at_utc=t(at))
            prior = self.call("reminder.edit", **req)
        body["target_version"] = prior["current_version"]
        self.assertEqual(dict(self.db.execute("SELECT work_instance_id,status FROM work_instances")), {original: "eligible"})
        # A stale A row cannot start even if the worker reaches the slot before cleanup.
        interval = WorkerActivation(lambda: t("18:40:00")).activate()
        self.assertEqual(list_eligible_work(self.db, now_utc=t("18:40:00"), activation=interval), [])
        result = self.plan(body, "after-reversal", "18:40:00")
        self.assertEqual(result["cancelled_work_instance_ids"], [original])
        (replacement,) = result["created_work_instance_ids"]
        self.assertNotEqual(original, replacement)
        rows = {r["work_instance_id"]: r for r in self.db.execute("SELECT * FROM work_instances")}
        self.assertEqual(set(rows), {original, replacement})
        self.assertEqual(rows[original]["reason_code"], "notification_schedule_superseded")
        self.assertEqual(rows[replacement]["work_origin_policy_id"], prior["notification_policy_id"])
        self.assertIsNone(rows[replacement]["source_work_instance_id"])
        self.assertEqual(self.plan(body, "overlap", "18:40:00")["retained_work_instance_ids"], [replacement])
        (ready,) = list_eligible_work(self.db, now_utc=t("18:40:00"), activation=interval)
        self.assertEqual(ready["work_instance_id"], replacement)

    def test_clock_before_activation_cannot_commit_a_missed_slot(self):
        body, _, queued = self.queue()
        now = t("18:42:00")
        worker = WorkerActivation(lambda: now)
        old = worker.activate()

        def cleanup(interval):
            return materialize(
                CommandContext(ledger=self.db), dict(body, command_id="cleanup-" + now, materialized_at_utc=now),
                automatic=True, now=interval.sample, activation_at_utc=interval.activated_at_utc,
            )

        before = self.db.total_changes
        # The first sample is at expiry but invalidates the interval. A further
        # correction inside the dispatch window cannot revive the old owner.
        for now in (t("18:41:00"), t("18:40:30")):
            result = cleanup(old)
            self.assertFalse(result["ok"], now)
            self.assertEqual((result["error"]["code"], result["error"]["field"]), ("environment_failure", "creation_clock"))
            self.assertIsNone(worker.current)
            self.assertFalse(self.db.in_transaction)
            self.assertEqual(self.db.total_changes, before)

        fresh = worker.activate()
        self.assertNotEqual(fresh.identity, old.identity)
        self.assertEqual(self.db.total_changes, before)
        now = t("18:41:01")
        result = cleanup(fresh)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["creation_clock"]["trusted_at_utc"], now)
        self.assertEqual(result["cancelled_work_instance_ids"], queued["created_work_instance_ids"])
        self.assertEqual(self.db.execute("SELECT reason_code FROM work_instances").fetchone()[0], "notification_slot_missed")

    def check_cutoff(self, cutoff, before, end):
        body, _, queued = self.queue(slot="18:50:00", cutoff=cutoff)
        self.assertEqual(self.plan(body, "before", before)["cancelled_work_instance_ids"], [])
        self.assertEqual(self.db.execute("SELECT status FROM work_instances").fetchone()[0], "eligible")
        self.assertEqual(self.plan(body, "end", end)["cancelled_work_instance_ids"], queued["created_work_instance_ids"])
        self.assertEqual(self.db.execute("SELECT reason_code FROM work_instances").fetchone()[0], "notification_slot_missed")

    def test_cutoff_inside_tolerance(self):
        self.check_cutoff("18:50:30", "18:50:29", "18:50:30")

    def test_cutoff_after_tolerance(self):
        self.check_cutoff("18:55:00", "18:50:59", "18:51:00")

    def test_exact_fixture_responses_and_historical_replay(self):
        responses = {}
        previous = None
        for name in ("create", "edit", "disable"):
            req = self.request(name, previous)
            self.assertFalse(handle("reminder." + name, req, CommandContext(ledger=self.db, transport_metadata={"adapter": "web"}))["ok"])
            preview = self.cmd(name, req, dry=True)
            actual = self.cmd(name, req)
            self.assertTrue(actual["ok"], actual)
            self.assertEqual(preview, actual | {"dry_run": True})
            shape = json.loads((FIXTURES / f"direct_{name}_success.json").read_text())
            self.assertEqual(set(actual), set(shape))
            for key in ("notification", "response_contract", "effect"):
                self.assertEqual(actual[key], shape[key])
            previous = actual
            responses[name] = (req, actual)
        for name, (req, result) in responses.items():
            self.assertEqual(result, self.cmd(name, req))
            self.assertEqual(result, self.cmd(name, req, dry=True))
            corrupt = req | {"actor_subject_id": "missing"}
            self.assertFalse(self.cmd(name, corrupt)["ok"])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM work_instances").fetchone()[0], 0)

    def test_noop_replay_duplicate_and_frozen_edits(self):
        create = self.request("create")
        created = self.cmd("create", create)
        self.assertTrue(created["ok"], created)
        duplicate = create | {"if_absent": True, "target_version": "2", "command_id": "duplicate"}
        result = self.cmd("create", duplicate)
        self.assertEqual((result["effect"], result["created"]), ("reminder_duplicate_noop", False))
        omitted = {k: v for k, v in duplicate.items() if k != "if_absent"}
        self.assertFalse(self.cmd("create", omitted)["ok"])
        edit = self.request("edit", created)
        old = {k: v for k, v in edit.items() if k != "contract_version"} | {"patch": {"delivery_target_id": "claw2"}}
        self.assertFalse(handle("reminder.edit", old, CommandContext(ledger=self.db))["ok"])
        old_disable = {k: v for k, v in self.request("disable", created).items() if k != "contract_version"}
        self.assertFalse(handle("reminder.disable", old_disable, CommandContext(ledger=self.db))["ok"])
        self.assertEqual(self.cmd("edit", edit | {"patch": {"channel": "test"}, "command_id": "noop"})["effect"], "reminder_edit_noop")
        changed = self.cmd("edit", edit)
        self.assertTrue(changed["ok"], changed)
        reroute = self.request("edit", changed) | {"patch": {"delivery_target_id": "claw2"}, "command_id": "reroute"}
        routed = self.cmd("edit", reroute)
        self.assertEqual(routed["notification"], changed["notification"])
        clear = self.request("edit", routed) | {"patch": {"notification": create["notification"]}, "command_id": "clear-cutoff"}
        cleared = self.cmd("edit", clear)
        self.assertNotIn("cutoff_at_utc", cleared["notification"]["schedule"])
        disabled = self.cmd("disable", self.request("disable", cleared))
        noop = self.cmd("disable", self.request("disable", disabled) | {"command_id": "noop-disable"})
        self.assertEqual((noop["effect"], noop["disabled"]), ("reminder_disable_noop", False))
        self.assertNotIn("audit_id", noop)

    def test_malformed_timing_and_two_active_intents_are_atomic(self):
        create = self.request("create")
        created = self.cmd("create", create)
        self.assertTrue(created["ok"], created)
        invalid = copy.deepcopy(self.request("edit", created))
        invalid["patch"]["notification"]["target"]["extra"] = "no"
        self.assertFalse(self.cmd("edit", invalid)["ok"])
        second = copy.deepcopy(create) | {"target_version": "2", "command_id": "second"}
        second["notification"]["schedule"]["interval_seconds"] = "900"
        self.assertFalse(self.cmd("create", second)["ok"])
        for cmd in ("edit", "second"):
            self.assertIsNone(self.db.execute("SELECT 1 FROM command_receipts WHERE command_id=?", (cmd,)).fetchone())
        self.assertEqual(self.db.execute("SELECT current_version FROM coordination_items WHERE item_id=?", (self.item,)).fetchone()[0], 2)
