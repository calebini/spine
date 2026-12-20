"""Worker callback boundaries and deterministic lifecycle rendering (disposable ledgers only)."""

import json
import os
import tempfile
import unittest
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime
from unittest.mock import Mock

from spine.adapters.openclaw import OpenClawNotificationProcessor, _normalize_gateway_failure_response
from spine.adapters.tickerd import SpineTickerdWorkAdapter
from spine.commands import CommandContext
from spine.commands.task_completion_composites import create
from spine.core.errors import SpineValidationError
from spine.core.task_completion_grace import GraceSchedule
from spine.core.task_completion_rendering import decode_lifecycle, render_lifecycle
from spine.core.task_completion_retries import GraceAttemptCheck, GraceExchange
from spine.core.worker_activation import WorkerActivation
from spine.runtime.tickerd_runner import SpineRunnerPaths
from spine.runtime.worker import FakeOpenClawSender, _AvailabilityGate, run_spine_worker
from spine.services.task_completion_horizon import TaskCompletionHorizon
from tests.test_task_completion_policy_storage import FIXTURES, LifecycleLedgerCase
from tests.test_task_completion_release import bootstrap_route, create_request
from tests.test_tickerd_adapter import TICKERD_AVAILABLE, cycle_envelope


class RenderingTests(unittest.TestCase):
    source = {
        "attempt_id": "attempt",
        "work_instance_id": "work",
        "notification_opportunity_id": "op",
        "notification_intent_id": "intent",
        "item_id": "item",
        "rendered_item_version": "3",
        "item_type": "task",
        "anchor_role": "task_lifecycle",
        "title": " Take   out\n the books ",
        "eligible_at_utc": "2030-06-15T18:20:00Z",
        "attempted_at_utc": "2030-06-15T18:20:10Z",
    }

    def test_title_only_has_its_own_immutable_evidence_and_no_due_fact(self):
        rendered = render_lifecycle(self.source)
        self.assertEqual(rendered.body_text, "Reminder: Take out the books")
        self.assertEqual(rendered.phrase_kind, "task_title")
        # A future wording, normalization or preimage change needs another version;
        # round-tripping today's decoder alone wouldn't catch them drifting together.
        self.assertEqual(rendered.rendering_input_hash, "6dbd96e82efbd017a60b91f3ef1b046845ad903c2a2b7d7ee8d500061b17254d")
        self.assertEqual(rendered.rendered_content_hash, "9c6393805169ed046e4ef011213099223b09cf599526eac587e85b7445b2cbb3")
        self.assertEqual(
            rendered.notification_rendering_id, "notification_rendering_32988f828d6ba0b18356ef1325660975cd022a1ee054c83e0544fbf24215c50a"
        )
        for representation in (rendered.as_view(), rendered.as_persistence()):
            self.assertEqual(decode_lifecycle(representation), rendered)
            self.assertNotIn("target_scheduled_fact", representation)
            self.assertNotIn("display_timezone", representation)
            for change in (
                {"body_text": "another title"},
                {"rendered_content_hash": "0" * 64},
                {"rendered_item_version": "2"},
                {"target_at_utc": self.source["eligible_at_utc"]},
            ):
                with self.assertRaises(SpineValidationError):
                    decode_lifecycle(representation | change)
        for change in (
            {"target_at_utc": self.source["eligible_at_utc"]},
            {"anchor_role": "task_due"},
            {"title": "\n"},
            {"title": "a" * 1015},
            {"title": "hello\x00world"},
        ):
            with self.assertRaises(SpineValidationError):
                render_lifecycle(self.source | change)


class GraceBindingTests(unittest.TestCase):
    """Pure decisions with a synthetic binding and disposable in-memory state."""

    def setUp(self):
        self.retry = json.loads((FIXTURES.parent / "grace" / "cases.json").read_text())["retry"]
        start = self.retry["eligible_at_utc"]
        self.due = self.retry["next_attempt_at_utc"]
        self.refusal = ("failed", "notification_retryable_nonacceptance")
        self.pending = GraceAttemptCheck(
            schedule=GraceSchedule(start, 86400, 21600, start),
            eligible_at_utc=start,
            status="eligible",
            attempt_count=1,
            attempt_outcomes=(self.refusal,),
            authority_verified=True,
            limit=2,
            activated_at_utc=start,
            sampled_at_utc=self.due,
        )

    def test_only_a_proven_temporary_refusal_can_schedule_another_attempt(self):
        first, second = self.retry["attempts"]
        self.assertEqual(first["provider_idempotency_key"], second["provider_idempotency_key"])
        request = {"binding": "route_1", "attempt_id": first["attempt_id"]}
        refusal = request | {"complete": True, "authoritative": True, "accepted": False, "rejection": "temporary"}
        uncertain = "notification_delivery_uncertain"

        def classify(reply):
            # Only this synthetic binding treats a receipt as proof of success.
            return GraceExchange(
                binding=reply.get("binding"),
                attempt_id=reply.get("attempt_id"),
                complete=reply.get("complete", False),
                authoritative=reply.get("authoritative", False),
                accepted=reply.get("accepted"),
                confirmed_success=bool(reply.get("receipt")),
                rejection=reply.get("rejection"),
            ).classify(**request)

        self.assertEqual(classify(refusal), first["reason_code"])
        success = request | {"complete": True, "authoritative": True, "accepted": True, "receipt": "accepted-id"}
        self.assertEqual(classify(success), "succeeded")
        self.assertEqual(classify(success | {"rejection": "temporary"}), uncertain)
        self.assertEqual(classify(success | {"receipt": None}), uncertain)
        self.assertEqual(classify({}), uncertain)
        self.assertEqual(classify(refusal | {"rejection": "permanent"}), "terminal")
        self.assertEqual(classify(refusal | {"rejection": "unspecified"}), "terminal")
        for change in (
            {"attempt_id": second["attempt_id"]},
            {"attempt_id": None, "provider_key": first["provider_idempotency_key"]},
            {"binding": "route_2"},
            {"complete": False},
            {"authoritative": False},
            {"accepted": None},
            {"receipt": "accepted-id"},
            {"accepted": True},
        ):
            with self.subTest(change=change):
                self.assertEqual(classify(refusal | change), uncertain)
        # A gateway error can include a suggested retry time without proving non-acceptance.
        for text in ("gateway timeout", "generic transport error", "rate limited"):
            result = _normalize_gateway_failure_response(
                stderr=text, stdout="", created_at_utc=first["attempted_at_utc"], retry_delay_seconds=300
            )
            self.assertEqual(classify(request | vars(result)), uncertain)

    def test_limit_denial_warns_once_per_binding_and_preserves_a_fresh_start(self):
        # Otherwise eligible first send or pending retry, same open daily slot and worker.
        binding = "route_1"
        ids = [row["attempt_id"] for row in self.retry["attempts"]]
        warnings = {}
        starts = []
        send = Mock()

        def try_start(selection, admission):
            for phase, current in (("selection", selection), ("attempt_admission", admission)):
                check = replace(self.pending, limit=current, attempt_count=len(starts), attempt_outcomes=(self.refusal,) * len(starts))
                reason = check.start_denial(next_attempt_at_utc=self.due if starts else None)
                if reason is not None:
                    warnings.setdefault(binding, (phase, reason))
                    return
            starts.append(ids[len(starts)])
            send(starts[-1])

        for count, limit, cause in ((0, None, "missing"), (0, 0, "invalid"), (1, None, "missing"), (1, True, "invalid"), (1, 1, "spent")):
            with self.subTest(count=count, limit=limit):
                starts[:] = ids[:count]
                send.reset_mock()
                try_start(2, limit)
                try_start(limit, 2)
                self.assertEqual(warnings, {binding: ("attempt_admission", cause)})
                self.assertEqual(starts, ids[:count])
                send.assert_not_called()
                warnings.clear()
                try_start(2, 2)  # Fresh selection after repair, still inside grace.
                send.assert_called_once_with(ids[count])
                self.assertEqual(starts, ids[: count + 1])
                self.assertEqual(warnings, {})

    def test_limit_repair_never_reopens_a_terminal_refusal(self):
        for limit, reason in (
            (1, "notification_retry_exhausted"),
            (None, "notification_retry_unavailable"),
            (1.5, "notification_retry_unavailable"),
        ):
            with self.subTest(limit=limit):
                check = replace(self.pending, status="in_progress", limit=limit)
                result = check.after_refusal(attempted_at_utc=check.eligible_at_utc, delay_seconds=300)
                self.assertEqual((result.status, result.reason_code, result.next_attempt_at_utc), ("failed", reason, None))
                repaired = replace(check, status=result.status, limit=3)
                self.assertEqual(repaired.start_denial(next_attempt_at_utc=self.due), "ineligible")
                with self.assertRaises(SpineValidationError):
                    repaired.after_refusal(attempted_at_utc=check.eligible_at_utc, delay_seconds=300)

    def test_every_committed_start_requires_explicit_temporary_refusal(self):
        for prior in (
            (),
            (("started", None),),
            (("rejected", None),),
            (("succeeded", None),),
            (("failed", None),),
            (("failed", "openclaw_gateway_transient"),),
            (("failed", "notification_delivery_uncertain"),),
            (("succeeded", self.refusal[1]),),
        ):
            with self.subTest(prior=prior):
                check = replace(self.pending, limit=3, attempt_count=2, attempt_outcomes=prior + (self.refusal,))
                self.assertEqual(check.start_denial(next_attempt_at_utc=self.due), "ineligible")
                commit = replace(check, status="in_progress")
                result = commit.after_refusal(attempted_at_utc=self.due, delay_seconds=300)
                self.assertEqual(
                    (result.status, result.reason_code, result.next_attempt_at_utc), ("failed", "notification_retry_unavailable", None)
                )

    def test_a_delay_cannot_move_a_missing_or_foreign_attempt_into_the_current_slot(self):
        commit = replace(self.pending, status="in_progress")
        for start in ("invalid", "2030-06-15T08:59:59Z"):
            result = commit.after_refusal(attempted_at_utc=start, delay_seconds=300)
            self.assertEqual((result.reason_code, result.next_attempt_at_utc), ("notification_retry_unavailable", None))

    def test_missing_due_time_unresolved_work_or_clock_fault_denies_before_any_budget_warning(self):
        check = replace(self.pending, limit=1)
        for status in ("in_progress", "failed", "cancelled", "succeeded"):
            self.assertEqual(replace(check, status=status).start_denial(next_attempt_at_utc=self.due), "ineligible")
        for pending in (None, "invalid", "2030-06-14T09:05:00Z", "2030-06-15T09:04:59.900Z"):
            self.assertEqual(check.start_denial(next_attempt_at_utc=pending), "ineligible")
        first = replace(check, attempt_count=0, attempt_outcomes=())
        self.assertEqual(first.start_denial(next_attempt_at_utc=self.due), "ineligible")
        self.assertEqual(replace(check, sampled_at_utc=check.eligible_at_utc).start_denial(next_attempt_at_utc=self.due), "early")
        for sample, fault in (
            (None, "clock_unavailable"),
            ("bad", "clock_unavailable"),
            ("2030-06-15T08:59:59.999999999Z", "before_activation"),
        ):
            with self.subTest(sample=sample):
                invalid = replace(check, sampled_at_utc=sample)
                self.assertEqual(invalid.start_denial(next_attempt_at_utc=self.due), fault)
                commit = replace(invalid, status="in_progress")
                result = commit.after_refusal(attempted_at_utc=check.eligible_at_utc, delay_seconds=300)
                self.assertEqual((result.reason_code, result.clock_fault), ("notification_retry_exhausted", fault))


@unittest.skipUnless(TICKERD_AVAILABLE, "tickerd dependency unavailable")
class WorkerCallbacks(LifecycleLedgerCase):
    def setUp(self):
        super().setUp()
        self.at = "2030-06-15T18:19:00Z"
        self.clock = WorkerActivation(lambda: self.at)
        self.sender = Mock(side_effect=AssertionError("unexpected external call"))
        self.adapter = SpineTickerdWorkAdapter(
            self.db,
            runtime_mode="active",
            processor=OpenClawNotificationProcessor(self.sender),
            activation=self.clock,
            task_completion=TaskCompletionHorizon(),
            materialization_horizon_seconds=1300,
        )

    def envelope(self, mode="active"):
        from tickerd import RuntimeMode

        return replace(cycle_envelope(), actual_start_ts=datetime.fromisoformat(self.at), runtime_mode=RuntimeMode(mode))

    def test_reconcile_mixed_item_once_and_invalidate_old_selection_without_leasing(self):
        req = json.loads((FIXTURES / "create_mixed.json").read_text())["request"]
        req.update(actor_subject_id="owner", people={"assignees": ["owner"]}, materialization={"mode": "none"})
        req["delivery"]["recipient_subject_id"] = "owner"
        req["delivery"]["target"]["delivery_target_id"] = "route_1"
        result = create(req, CommandContext(ledger=self.db), now=lambda: self.at)
        self.assertTrue(result["ok"], result)
        self.assertIsNone(self.clock.current)
        self.adapter.read_mode()
        interval = self.clock.current
        self.adapter.read_mode()
        self.assertIs(interval, self.clock.current)
        result = self.adapter.reconcile(self.envelope(), max_batches=1)
        self.assertEqual((result.ok, result.items_scanned, result.items_repaired), (True, 1, 1))
        before = self.db.total_changes
        self.assertEqual(self.adapter.reconcile(self.envelope(), max_batches=1).items_repaired, 0)
        self.assertEqual(self.db.total_changes, before)
        self.at = "2030-06-15T18:20:00Z"
        (selected,) = self.adapter.list_work_items(self.envelope(), limit=5)
        self.assertEqual(selected.payload["worker_interval_id"], interval.identity)
        self.assertEqual(self.adapter.list_work_items(self.envelope("suspended"), limit=5), ())
        self.assertIsNone(self.clock.current)
        self.adapter.read_mode()
        self.assertNotEqual(interval.identity, self.clock.current.identity)
        self.assertEqual(self.adapter.process_work_item(selected, self.envelope(), side_effects_allowed=True).status, "blocked")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM side_effect_attempts").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT SUM(attempt_count) FROM work_instances").fetchone()[0], 0)
        self.sender.assert_not_called()

    def test_contender_cannot_mark_a_miss_until_it_owns_the_shared_lock(self):
        from tickerd.locks import FileLockBackend, OwnershipError
        from tickerd.types import OwnerInfo

        bootstrap_route(lambda command, body: self.call(command, **body))
        self.call("schedule.create", **create_request(False))
        with tempfile.TemporaryDirectory() as state:
            paths = SpineRunnerPaths.from_state_dir(state)
            lock = FileLockBackend(paths.lock_path, paths.owner_path)
            sender = FakeOpenClawSender(paths.state_dir / "fake-send.jsonl")
            owner = replace(self.adapter, processor=OpenClawNotificationProcessor(sender=sender), scheduler_actor_subject_id="owner")

            def acquire(stack, identity, clock):
                info = OwnerInfo(owner_id=identity, pid=os.getpid(), hostname="localhost", started_at_utc=datetime.fromisoformat(self.at))
                lease = lock.acquire(info, timeout_ms=0, stale_after_ms=60000)
                stack.callback(lease.release)
                stack.callback(clock.deactivate)

            with ExitStack() as stack:
                acquire(stack, "A", self.clock)
                owner.read_mode()
                self.assertTrue(owner.reconcile(self.envelope(), max_batches=1).ok)
                self.at = "2030-06-15T18:20:10Z"
                (selected,) = owner.list_work_items(self.envelope(), limit=5)
                before = self.db.total_changes
                with self.assertRaises(OwnershipError):
                    run_spine_worker(self.db, state_dir=state, max_cycles=1, install_signal_handlers=False, openclaw_sender_mode="fake")
                self.assertEqual(self.db.total_changes, before)
                owner.process_work_item(selected, self.envelope(), side_effects_allowed=True)
                self.assertEqual(len(sender.sends_path.read_text().splitlines()), 1)
                # Leave the next slot unattempted when A releases the lock.
                self.at = "2030-06-15T18:30:10Z"
                (pending,) = owner.list_work_items(self.envelope(), limit=5)

            with ExitStack() as stack:
                clock = WorkerActivation(lambda: self.at)
                acquire(stack, "B", clock)
                successor = replace(owner, activation=clock, task_completion=TaskCompletionHorizon())
                successor.read_mode()
                self.assertTrue(successor.reconcile(self.envelope(), max_batches=1).ok)
                self.assertEqual(successor.list_work_items(self.envelope(), limit=5), ())
                row = self.db.execute(
                    "SELECT status,reason_code,attempt_count FROM work_instances WHERE work_instance_id=?",
                    (pending.payload["work_instance_id"],),
                ).fetchone()
                self.assertEqual(tuple(row), ("cancelled", "notification_slot_missed", 0))
                self.assertEqual(self.db.execute("SELECT COUNT(*) FROM side_effect_attempts").fetchone()[0], 1)
                self.assertEqual(len(sender.sends_path.read_text().splitlines()), 1)

    def test_precycle_safety_denial_or_exception_invalidates_interval(self):
        from tickerd import SafetyDecision

        for decision in (SafetyDecision.suspend("test"), SafetyDecision.terminate_nonzero("test")):
            self.clock.ensure_active()
            obj = Mock()
            obj.evaluate.return_value = decision
            self.assertIs(_AvailabilityGate(obj, self.clock).evaluate(None), decision)
            self.assertIsNone(self.clock.current)
        self.clock.ensure_active()
        obj.evaluate.side_effect = RuntimeError
        with self.assertRaises(RuntimeError):
            _AvailabilityGate(obj, self.clock).evaluate(None)
        self.assertIsNone(self.clock.current)
