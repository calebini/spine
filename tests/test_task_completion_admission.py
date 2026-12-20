"""Real SQLite lease/attempt ordering with a controlled worker clock and no transport."""

import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event
from unittest.mock import patch

from jsonschema import Draft202012Validator

from spine.commands import CommandContext, handle
from spine.commands.task_completion_authoring import execute
from spine.commands.task_completion_reads import schedule_read_snapshot
from spine.core.errors import SpineValidationError
from spine.core.worker_activation import WorkerActivation
from spine.ledger import connect
from spine.ledger.attempts import create_started_attempt
from spine.ledger.notification_renderings import insert_notification_rendering
from spine.ledger.notifications import load_current_notification_policies
from spine.ledger.task_completion_admission import SkipClaim
from spine.ledger.task_completion_migration import install_restoration_candidate
from spine.ledger.task_completion_readback import LifecycleWorkEvidence, read_lifecycle_work_evidence
from spine.ledger.work import get_work_instance
from spine.services.attempts import prepare_work_attempt, record_attempt_failure, record_attempt_success
from spine.services.notification_rendering import resolve_notification_rendering
from spine.services.task_completion_materialization import materialize
from spine.services.work import fail_work, list_eligible_work, retry_work, start_work, succeed_work
from tests.test_task_completion_policy_storage import FIXTURES
from tests.test_task_completion_reminder_contracts import ROOT, load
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

    def attempt(self, db, identity="first", *, before_insert=None, overrides=None, at=SLOT, key=None):
        rendered = resolve_notification_rendering(db, work_row=get_work_instance(db, self.work), attempt_id=identity, attempted_at_utc=at)
        return prepare_work_attempt(
            db,
            work_instance_id=self.work,
            attempt_id=identity,
            attempted_at_utc=at,
            adapter_name="openclaw",
            idempotency_key=key or identity,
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

    def candidate_attempt(self, db, claim):
        interval, work = claim
        selected = SkipClaim(interval, work["work_instance_id"], work["attempt_count"], work["next_attempt_at_utc"])
        with self.activation.bind(interval.identity, interval.activated_at_utc, selected.work_id):
            return self.attempt(
                db, f"openclaw-attempt-{self.work}-{selected.attempt_count + 1}", key=f"openclaw:{self.work}:{selected.attempt_count + 1}",
                before_insert=selected.consume, at=self.now,
            )

    def test_skip_claim_requires_the_selected_row_and_rendered_attempt_transaction(self):
        due = self.candidate_retry()
        (work,) = list_eligible_work(self.db, now_utc=due, activation=self.interval)
        before = list(self.db.iterdump())
        with self.bound(), self.assertRaisesRegex(SpineValidationError, "serialized rendered-attempt"):
            SkipClaim(self.interval, self.work, 1, due).consume(self.db)
        for change in ({"next_attempt_at_utc": SLOT}, {"attempt_count": 2}):
            with self.subTest(change=change), self.assertRaisesRegex(SpineValidationError, "claim no longer matches"):
                self.candidate_attempt(self.db, (self.interval, work | change))
        self.assertEqual(list(self.db.iterdump()), before)

    def test_candidate_first_claim_handoff_at_slot_can_start_once(self):
        install_restoration_candidate(self.db, applied_at_utc=SLOT)
        (selected,) = list_eligible_work(self.db, now_utc=SLOT, activation=self.interval)
        old = self.interval, selected
        before = self.db.total_changes
        self.interval = self.activation.activate()
        with self.assertRaisesRegex(SpineValidationError, "stale_work_instance"):
            self.candidate_attempt(self.db, old)
        self.assertEqual(self.db.total_changes, before)
        (fresh,) = list_eligible_work(self.db, now_utc=SLOT, activation=self.interval)
        claim = self.interval, fresh
        self.assertTrue(self.candidate_attempt(self.db, claim).may_start_external_write)
        self.assertFalse(self.candidate_attempt(self.db, claim).may_start_external_write)
        self.interval = self.activation.activate()
        self.assertEqual(self.listing(), [])
        self.assertEqual(get_work_instance(self.db, self.work)["attempt_count"], 1)

    def candidate_retry(self):
        install_restoration_candidate(self.db, applied_at_utc=SLOT)
        due = "2030-06-15T18:50:05Z"
        (selected,) = list_eligible_work(self.db, now_utc=SLOT, activation=self.interval)
        first = self.candidate_attempt(self.db, (self.interval, selected))
        with self.bound():
            record_attempt_failure(self.db, attempt_id=first.attempt.attempt_id, completed_at_utc=SLOT, reason_code="temporary")
            retry_work(self.db, work_instance_id=self.work, next_attempt_at_utc=due, updated_at_utc=SLOT, reason_code="temporary")
        self.assertEqual(self.listing(), [])
        self.now = due
        return due

    def test_candidate_skip_retry_loses_interval_before_admission(self):
        due = self.candidate_retry()
        (selected,) = list_eligible_work(self.db, now_utc=due, activation=self.interval)
        old = self.interval, selected
        before = list(self.db.iterdump())
        self.now = "2030-06-15T18:50:06Z"
        self.interval = self.activation.activate()
        with self.assertRaisesRegex(SpineValidationError, "stale_work_instance"):
            self.candidate_attempt(self.db, old)
        # A new owner activated after the nominal time cannot recover skip work.
        self.assertEqual(list_eligible_work(self.db, now_utc=self.now, activation=self.interval), [])
        self.assertEqual(list(self.db.iterdump()), before)

    def test_draft_worker_clock_diagnostic_is_closed_and_activation_has_no_lower_bound(self):
        schema = load(ROOT / "contracts/task-completion-grace.draft.json")["worker_clock_diagnostic"]
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        event = {
            "event": "notification_worker_clock_invalid", "phase": "activation",
            "cause": "clock_unavailable", "reactivation_required": True,
        }
        validator.validate(event)
        for phase in ("materialization", "cleanup", "outcome_commit"):
            for cause in ("clock_unavailable", "before_activation"):
                validator.validate(event | {"phase": phase, "cause": cause})
        for invalid in (
            {"event": "other"}, {"phase": "dispatch"}, {"cause": "before_activation"},
            {"cause": "other"}, {"reactivation_required": False}, {"work_instance_id": self.work},
        ):
            self.assertFalse(validator.is_valid(event | invalid))
        for field in event:
            self.assertFalse(validator.is_valid({k: v for k, v in event.items() if k != field}))

    def test_draft_clock_diagnostics_distinguish_invalidation_from_idle_and_stale_work(self):
        # Source-only diagnostic observer. The released selector can swallow a
        # clock failure, so observe the actual invalidation at its source.
        due = self.candidate_retry()
        before = list(self.db.iterdump())
        db = self.db
        validator = Draft202012Validator(load(ROOT / "contracts/task-completion-grace.draft.json")["worker_clock_diagnostic"])
        pending = {}

        class ObservedActivation(WorkerActivation):
            def _sample(self):
                try:
                    return super()._sample()
                except SpineValidationError as error:
                    if self.current is None:
                        # The two fault sites are selection and the serialized attempt gate.
                        phase = "attempt_admission" if db.in_transaction else "selection"
                        cause = "before_activation" if isinstance(error.__cause__, ValueError) else "clock_unavailable"
                        pending.setdefault(phase, cause)
                    raise

        writer_sample = due

        def clock():
            sample = writer_sample if db.in_transaction else self.now
            if sample is None:
                raise OSError("UTC unavailable")
            return sample

        self.activation = ObservedActivation(clock)
        self.now = SLOT
        old = self.activation.activate()
        self.assertEqual(self.listing(), [])  # Healthy, retry not due yet.
        self.now = due
        (selected,) = list_eligible_work(db, now_utc=due, activation=old)
        self.now = SLOT
        self.activation.activate()
        with self.assertRaisesRegex(SpineValidationError, "stale_work_instance"):
            self.candidate_attempt(db, (old, selected))
        self.assertEqual(pending, {})

        early = "2030-06-15T18:49:59Z"
        faults = [(None, "clock_unavailable"), (early, "before_activation")]
        for first, second in (faults, faults[::-1]):
            pending.clear()  # One cycle. A second invalidation in either phase must not replace its first cause.
            for selection, admission in ((first, second), (second, first)):
                for phase in ("selection", "attempt_admission"):
                    self.now = SLOT
                    interval = self.activation.activate()
                    self.now = due
                    (selected,) = list_eligible_work(db, now_utc=due, activation=interval)
                    if phase == "selection":
                        self.now = selection[0]
                        self.assertEqual(list_eligible_work(db, now_utc=due, activation=interval), [])
                    else:
                        # Keep preflight healthy until the admission write owns the lock.
                        writer_sample = admission[0]
                        with self.assertRaisesRegex(SpineValidationError, "stale_work_instance"):
                            self.candidate_attempt(db, (interval, selected))
                    self.assertIsNone(self.activation.current)
                    self.assertFalse(db.in_transaction)
                    self.assertEqual(list(db.iterdump()), before)
                    with self.assertRaisesRegex(SpineValidationError, "stale_work_instance"):
                        interval.sample()
            # Build the proposed log records only after leaving the writer transaction.
            self.assertEqual(pending, {"selection": first[1], "attempt_admission": second[1]})
            for phase, observed in pending.items():
                validator.validate({
                    "event": "notification_worker_clock_invalid", "phase": phase, "cause": observed, "reactivation_required": True,
                })

    def test_candidate_retry_early_at_admission_keeps_its_due_time(self):
        due = self.candidate_retry()
        (selected,) = list_eligible_work(self.db, now_utc=due, activation=self.interval)
        self.now = "2030-06-15T18:50:04Z"
        before = list(self.db.iterdump())
        with self.assertRaisesRegex(SpineValidationError, "retry is not due"):
            self.candidate_attempt(self.db, (self.interval, selected))
        self.assertIs(self.activation.current, self.interval)
        self.assertEqual(list(self.db.iterdump()), before)
        self.now = due
        (fresh,) = list_eligible_work(self.db, now_utc=due, activation=self.interval)
        self.assertEqual((fresh["next_attempt_at_utc"], fresh["attempt_count"]), (due, 1))
        self.assertTrue(self.candidate_attempt(self.db, (self.interval, fresh)).may_start_external_write)
        self.assertEqual(get_work_instance(self.db, self.work)["attempt_count"], 2)

    def test_candidate_retry_rollback_preserves_deadline_for_reader_and_next_selection(self):
        due = self.candidate_retry()

        def state(db):
            return tuple(db.execute(
                """SELECT status,attempt_count,next_attempt_at_utc,
                          (SELECT count(*) FROM side_effect_attempts WHERE attempt_status='failed'),
                          (SELECT count(*) FROM side_effect_attempts WHERE attempt_status='started'),
                          (SELECT count(*) FROM task_completion_renderings)
                   FROM work_instances WHERE work_instance_id=?""", (self.work,),
            ).fetchone())

        # A separate WAL reader sees only committed work, including during the injected failure.
        with tempfile.TemporaryDirectory() as tmp, closing(connect(Path(tmp) / "claim.sqlite")) as writer:
            self.db.backup(writer)
            with closing(connect(Path(tmp) / "claim.sqlite")) as reader:
                pending = ("eligible", 1, due, 1, 0, 1)
                started = ("in_progress", 2, None, 1, 1, 2)

                def fail_after_rendering(connection, **kwargs):
                    insert_notification_rendering(connection, **kwargs)
                    self.assertEqual(state(connection), started)
                    self.assertEqual(state(reader), pending)
                    raise RuntimeError("before commit")

                (selected,) = list_eligible_work(writer, now_utc=due, activation=self.interval)
                with (
                    patch("spine.services.attempts.insert_notification_rendering", fail_after_rendering),
                    self.assertRaisesRegex(RuntimeError, "before commit"),
                ):
                    self.candidate_attempt(writer, (self.interval, selected))
                self.assertFalse(writer.in_transaction)
                self.assertEqual(state(writer), pending)
                (fresh,) = list_eligible_work(writer, now_utc=due, activation=self.interval)
                claim = self.interval, fresh
                self.assertTrue(self.candidate_attempt(writer, claim).may_start_external_write)
                self.assertFalse(self.candidate_attempt(writer, claim).may_start_external_write)
                self.assertEqual(state(reader), started)
                self.assertFalse(list_eligible_work(writer, now_utc=due, activation=self.interval))

    def test_draft_grace_retry_handoff_uses_original_time_and_fresh_interval(self):
        # Source-only case 30. Grace is not stored by the restoration candidate.
        cases = json.loads((FIXTURES.parent / "grace" / "cases.json").read_text())
        retry = cases["retry"]
        nominal = datetime.fromisoformat(retry["eligible_at_utc"])
        end = nominal + timedelta(seconds=int(cases["policy"]["late_handling"]["grace_seconds"]))
        due = retry["next_attempt_at_utc"]
        work = retry["work_instance_id"]
        self.now = due
        old = self.activation.activate()
        self.assertEqual(old.sample(), due)
        self.now = "2030-06-15T09:06:00Z"
        current = self.activation.activate()
        with self.assertRaisesRegex(SpineValidationError, "stale_work_instance"), old.hold():
            self.fail("prior interval admitted")
        with self.activation.bind(current.identity, current.activated_at_utc, work), current.hold():
            sample = datetime.fromisoformat(current.sample())
            self.assertLess(nominal, datetime.fromisoformat(current.activated_at_utc))
            self.assertLessEqual(datetime.fromisoformat(due), sample)
            self.assertLessEqual(sample, end)

    def test_draft_grace_cleanup_needs_a_new_interval_after_clock_regression(self):
        # Case 34. Use real worker intervals with the draft's ten-minute cadence.
        nominal = datetime.fromisoformat("2030-06-15T12:00:00Z")
        next_tick = nominal + timedelta(minutes=10)
        self.now = "2030-06-15T12:20:00Z"
        old = self.activation.activate()
        for self.now in ("2030-06-15T12:10:00Z", "2030-06-15T12:09:00Z"):
            with self.assertRaises(SpineValidationError):
                old.sample()
            self.assertIsNone(self.activation.current)
        for sample, expired in (("12:09:00", False), ("12:10:00", True)):
            with self.subTest(sample=sample):
                self.now = f"2030-06-15T{sample}Z"
                fresh = self.activation.activate()
                self.assertNotEqual(fresh.identity, old.identity)
                self.assertEqual(datetime.fromisoformat(fresh.sample()) >= next_tick, expired)

    def earlier_slot_request(self):
        install_restoration_candidate(self.db, applied_at_utc="2030-06-15T18:39:00Z")
        request = json.loads((FIXTURES / "materialize.json").read_text())["request"]
        request.update(item_id=self.item, actor_subject_id="owner", target_version=str(self.p["item_version"]),
                       range_start_utc="2030-06-15T18:40:00Z", range_end_utc="2030-06-15T18:41:00Z",
                       materialized_at_utc="2030-06-15T18:39:00Z")
        return request

    def test_later_success_while_first_attempt_is_in_flight_prevents_queuing_a_retry(self):
        request = self.earlier_slot_request()
        early = request["range_start_utc"]
        queued = materialize(CommandContext(ledger=self.db), request, now=lambda: request["materialized_at_utc"])
        later = self.work
        (self.work,) = queued["created_work_instance_ids"]
        self.now = early
        self.interval = self.activation.activate()
        with self.bound():
            earlier = self.work
            start_work(self.db, work_instance_id=earlier, started_at_utc=early)
            self.assertTrue(self.attempt(self.db, "early", at=early).may_start_external_write)
            self.now = SLOT
            self.work = later
            with self.bound():
                self.lease(self.db)
                self.assertTrue(self.attempt(self.db, "later").may_start_external_write)
                record_attempt_success(self.db, attempt_id="later", completed_at_utc=SLOT)
            # A correction places the first slot back inside its normal dispatch interval.
            self.now = early
            record_attempt_failure(self.db, attempt_id="early", completed_at_utc=early, reason_code="temporary")
            retry_work(self.db, work_instance_id=earlier, next_attempt_at_utc="2030-06-15T18:40:05Z",
                       updated_at_utc=early, reason_code="temporary")
        row = get_work_instance(self.db, earlier)
        self.assertEqual((row["status"], row["next_attempt_at_utc"], row["reason_code"]), ("failed", None, "temporary"))
        self.assertEqual(dict(self.db.execute("SELECT attempt_id,attempt_status FROM side_effect_attempts")),
                         {"early": "failed", "later": "succeeded"})

    def test_later_success_excludes_earlier_slot_at_selection_admission_and_cleanup(self):
        ctx = CommandContext(ledger=self.db)
        request = self.earlier_slot_request()
        early = request["range_start_utc"]

        def plan(command):
            return materialize(ctx, dict(request, command_id=command), now=lambda: request["materialized_at_utc"])

        # A future queue alone does not close an earlier slot.
        (queued,) = plan("queue")["created_work_instance_ids"]
        self.now = early
        self.interval = self.activation.activate()
        self.assertEqual(self.listing(), [queued])
        self.now = SLOT
        with self.bound():
            self.lease(self.db)
            self.assertTrue(self.attempt(self.db).may_start_external_write)
            record_attempt_success(self.db, attempt_id="first", completed_at_utc=SLOT)
        # The successful attempt is authoritative even before work finalization.
        self.assertEqual(get_work_instance(self.db, self.work)["status"], "in_progress")
        self.work = queued
        self.now = early
        self.interval = self.activation.activate()
        self.assertEqual(self.listing(), [])
        with self.bound(), self.assertRaisesRegex(SpineValidationError, "later success"):
            start_work(self.db, work_instance_id=queued, started_at_utc=early)
        cleanup = plan("corrected")
        self.assertEqual(cleanup["selected_notification_opportunity_ids"], [])
        self.assertEqual(cleanup["cancelled_work_instance_ids"], [queued])
        self.assertEqual(get_work_instance(self.db, queued)["reason_code"], "notification_slot_missed")
        self.assertEqual(plan("fresh")["selected_notification_opportunity_ids"], [])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM side_effect_attempts").fetchone()[0], 1)

    def test_candidate_later_success_blocks_an_unqueued_slot_after_a_route_edit(self):
        req = self.earlier_slot_request()
        with self.bound():
            self.lease(self.db)
            self.assertTrue(self.attempt(self.db).may_start_external_write)
            record_attempt_success(self.db, attempt_id="first", completed_at_utc=SLOT)
            succeed_work(self.db, work_instance_id=self.work, succeeded_at_utc=SLOT)
        current = self.policy(self.p, route="route_2")
        req.update(target_version=str(current["item_version"]), range_end_utc="2030-06-15T19:00:01Z", limit="2")
        result = materialize(CommandContext(ledger=self.db), req, now=lambda: req["materialized_at_utc"])
        self.assertTrue(result["ok"], result)
        self.assertEqual(len(result["selected_notification_opportunity_ids"]), 2)
        (protected,) = result["creation_clock"]["protected_slots"]
        self.assertEqual(protected["predecessor_work_instance_id"], self.work)
        self.assertEqual(dict(self.db.execute("SELECT eligible_at_utc,status FROM work_instances")),
                         {SLOT: "succeeded", "2030-06-15T19:00:00Z": "eligible"})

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

    def edit_cutoff(self, cutoff):
        req = json.loads((FIXTURES / "direct_edit.json").read_text())["request"]
        req.update(
            item_id=self.item,
            actor_subject_id="owner",
            target_version=str(self.p["item_version"]),
            notification_intent_id=self.p["notification_intent_id"],
            notification_policy_id=self.p["notification_policy_id"],
        )
        req["patch"]["notification"]["schedule"].update(interval_seconds="600", cutoff_at_utc=cutoff)
        result = execute("reminder.edit", req, CommandContext(ledger=self.db))
        self.assertTrue(result["ok"], result)
        return result

    def test_exact_cutoff_and_outbound_identity(self):
        self.edit_cutoff("2030-06-15T18:50:12Z")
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

    def queue_retry(self, reason="temporary"):
        with self.bound():
            self.lease(self.db)
            self.assertTrue(self.attempt(self.db).may_start_external_write)
            record_attempt_failure(self.db, attempt_id="first", completed_at_utc=SLOT, reason_code=reason)
            retry_work(self.db, work_instance_id=self.work, next_attempt_at_utc=SLOT, updated_at_utc=SLOT, reason_code=reason)

    def test_unchanged_origin_permits_timely_retry_on_the_original_work(self):
        self.queue_retry("notification_retryable_nonacceptance")
        self.assertEqual(self.listing(), [self.work])
        with self.bound():
            self.lease(self.db)
            self.assertTrue(self.attempt(self.db, "retry").may_start_external_write)
            record_attempt_success(self.db, attempt_id="retry", completed_at_utc=SLOT)
            succeed_work(self.db, work_instance_id=self.work, succeeded_at_utc=SLOT)
        self.assertEqual(
            dict(self.db.execute("SELECT attempt_id,work_instance_id FROM side_effect_attempts")), {"first": self.work, "retry": self.work}
        )
        self.assertEqual(self.work_evidence(), LifecycleWorkEvidence(self.work, "skip", 0, 1, 0, None))

    def work_evidence(self):
        # Exercise the shared evidence on stored skip work. No grace storage or public selector is involved.
        with schedule_read_snapshot(self.db):
            (evidence,) = read_lifecycle_work_evidence(self.db, item_id=self.item, visible_work_ids=[self.work])
            return evidence

    def test_retry_policy_uses_ledger_origin_even_after_edit_reversal(self):
        self.queue_retry()
        self.activation.deactivate()
        stored = get_work_instance(self.db, self.work)

        def inspect(expected):
            before = self.db.total_changes
            self.assertEqual(self.work_evidence(), LifecycleWorkEvidence(self.work, "skip", 0, 0, 0, expected))
            self.assertEqual(get_work_instance(self.db, self.work), stored)
            self.assertEqual(self.db.total_changes, before)

        inspect("same_origin")
        self.advance(int(self.p["item_version"]))  # Title edit copies the policy.
        inspect("same_origin")
        (copy,) = load_current_notification_policies(self.db, item_id=self.item)
        self.assertNotEqual(copy["notification_policy_id"], self.p["notification_policy_id"])
        changed = self.policy(copy, interval="900")
        inspect("invalidated")
        restored = self.policy(changed, interval="600")
        inspect("invalidated")
        self.assertEqual(restored["schedule"], self.p["schedule"])

    def test_task_completion_keeps_retry_origin_without_authorizing_delivery(self):
        self.queue_retry()
        self.stop(self.db, "task.complete")
        self.assertEqual(self.work_evidence().retry_policy, "same_origin")
        self.assertEqual(self.listing(), [])

    def test_disabled_retry_policy_is_invalidated(self):
        self.queue_retry()
        self.stop(self.db, "reminder.disable")
        self.assertEqual(self.work_evidence().retry_policy, "invalidated")

    def test_retry_evidence_never_guesses_from_intent_or_hides_invalid_ancestry(self):
        self.queue_retry()
        self.advance(int(self.p["item_version"]))
        edit = "UPDATE notification_policies SET source_notification_policy_id=? WHERE item_id=? AND version=?"
        current = self.item, int(self.p["item_version"]) + 1
        self.db.execute("BEGIN")
        try:
            self.db.execute(edit, (None, *current))
            self.assertEqual(self.work_evidence().retry_policy, "unknown")
            self.db.execute(edit, ("missing", *current))
            with self.assertRaisesRegex(SpineValidationError, "invalid notification policy lineage"):
                self.work_evidence()
        finally:
            self.db.rollback()

    def test_attempt_evidence_aggregates_all_linked_attempts_without_detail_rows(self):
        self.assertEqual(self.work_evidence(), LifecycleWorkEvidence(self.work, "skip", 0, 0, 0, None))
        self.queue_retry("notification_retryable_nonacceptance")
        self.assertEqual(self.work_evidence(), LifecycleWorkEvidence(self.work, "skip", 0, 1, 0, "same_origin"))
        with self.bound():
            self.lease(self.db)
            self.assertTrue(self.attempt(self.db, "retry").may_start_external_write)
            self.assertEqual(self.work_evidence(), LifecycleWorkEvidence(self.work, "skip", 0, 1, 1, None))
            record_attempt_failure(self.db, attempt_id="retry", completed_at_utc=SLOT, reason_code="notification_delivery_uncertain")
            fail_work(self.db, work_instance_id=self.work, failed_at_utc=SLOT, reason_code="notification_delivery_uncertain")
        self.assertEqual(self.work_evidence(), LifecycleWorkEvidence(self.work, "skip", 1, 1, 0, None))

    def test_evidence_follows_visible_work_order_and_separates_replaced_work(self):
        old = self.work
        self.db.execute("UPDATE work_instances SET status='cancelled' WHERE work_instance_id=?", (old,))
        self.p = self.policy(self.p, interval="900")
        self.work = self.seed_slot(self.p)
        self.db.commit()
        self.queue_retry("notification_retryable_nonacceptance")
        history = LifecycleWorkEvidence(old, "skip", 0, 0, 0, None)
        pending = LifecycleWorkEvidence(self.work, "skip", 0, 1, 0, "same_origin")
        with schedule_read_snapshot(self.db):
            for page in ((history, pending), (pending, history), (history,), ()):
                ids = [row.work_instance_id for row in page]
                self.assertEqual(read_lifecycle_work_evidence(self.db, item_id=self.item, visible_work_ids=ids), page)
            self.assertEqual(read_lifecycle_work_evidence(self.db, item_id="other", visible_work_ids=[self.work]), ())

    def test_cutoff_edit_stales_retry_but_preserves_attempt_protection(self):
        self.queue_retry()
        current = self.edit_cutoff("2030-06-15T18:50:30Z")
        self.assertEqual(self.listing(), [])
        with self.bound(), self.assertRaisesRegex(SpineValidationError, "stale_work_instance"):
            self.lease(self.db)
        req = json.loads((FIXTURES / "materialize.json").read_text())["request"]
        req.update(command_id="plan-after-cutoff", item_id=self.item, actor_subject_id="owner", target_version=current["current_version"],
                   materialized_at_utc=SLOT, range_start_utc=SLOT, range_end_utc="2030-06-15T18:50:01Z")
        reply = materialize(CommandContext(ledger=self.db), req, now=lambda: SLOT)
        self.assertTrue(reply["ok"], reply)
        self.assertEqual(reply["effect"], "notification_work_selection_protected")
        self.assertEqual(reply["creation_clock"]["protected_slots"][0]["predecessor_work_instance_id"], self.work)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM work_instances").fetchone()[0], 1)
        self.assertEqual(dict(self.db.execute("SELECT attempt_id,attempt_status FROM side_effect_attempts")), {"first": "failed"})

    def test_retry_uses_the_same_slot_and_cannot_cross_the_deadline(self):
        self.queue_retry()
        with self.bound():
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
