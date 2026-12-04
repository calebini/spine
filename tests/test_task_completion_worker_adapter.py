"""Worker callback boundaries and deterministic lifecycle rendering (disposable ledgers only)."""

import json
import unittest
from dataclasses import replace
from datetime import datetime
from unittest.mock import Mock

from spine.adapters.openclaw import OpenClawNotificationProcessor
from spine.adapters.tickerd import SpineTickerdWorkAdapter
from spine.commands import CommandContext
from spine.commands.task_completion_composites import create
from spine.core.errors import SpineValidationError
from spine.core.task_completion_rendering import decode_lifecycle, render_lifecycle
from spine.core.worker_activation import WorkerActivation
from spine.runtime.worker import _AvailabilityGate
from spine.services.task_completion_horizon import TaskCompletionHorizon
from tests.test_task_completion_policy_storage import FIXTURES, LifecycleLedgerCase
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
