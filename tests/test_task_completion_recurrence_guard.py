"""A recurrence mutation must not silently convert a standalone lifecycle stream."""

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from spine.commands import CommandContext, handle
from spine.commands.task_completion_authoring import execute
from spine.commands.task_completion_composites import create
from spine.ledger import connect
from spine.ledger.notifications import load_current_notification_policies
from spine.ledger.recurrence import load_current_recurrence_header
from spine.services.schedule_policies import update_policies
from tests.test_task_completion_policy_storage import FIXTURES, LifecycleLedgerCase


class LifecycleRecurrenceGuardTests(LifecycleLedgerCase):
    def test_existing_schedule_update_rejects_recurrence_until_stream_disabled(self):
        req = json.loads((FIXTURES / "create_mixed.json").read_text())["request"]
        req.update(command_id="enroll", actor_subject_id="owner", people={"assignees": ["owner"]})
        req["delivery"]["recipient_subject_id"] = "owner"
        req["delivery"]["target"]["delivery_target_id"] = "route_1"
        req["materialization"] = {"mode": "none"}
        req["notification_plan"]["custom_additions"] = req["notification_plan"]["custom_additions"][:1]
        ctx = CommandContext(ledger=self.db)
        first = create(req, ctx, now=lambda: self.fail("unexpected materialization"))
        self.assertTrue(first["ok"], first)
        self.item = first["item_id"]
        policy = load_current_notification_policies(self.db, item_id=self.item)[0]
        update = {
            "contract_version": "spine.schedule-update.v2",
            "command_id": "make-recurring",
            "actor_subject_id": "owner",
            "updated_at_utc": "2030-06-15T18:11:00Z",
            "item_id": self.item,
            "target_version": "1",
            "patch": {
                "recurrence": {
                    "mode": "replace",
                    "rules": [
                        {
                            "frequency": "DAILY",
                            "interval": "1",
                            "seed": "2030-06-15T18:41:00",
                            "start_bound": "2030-06-15T18:41:00",
                            "end_condition": {"kind": "unbounded"},
                        }
                    ],
                }
            },
            "materialization": {"mode": "none"},
        }
        before = tuple(self.db.iterdump())
        rejected = handle("schedule.update", update, ctx)
        self.assertFalse(rejected["ok"], rejected)
        self.assertEqual((rejected["error"]["code"], rejected["error"]["field"]), ("invalid_request", "patch.recurrence"))
        self.assertEqual(tuple(self.db.iterdump()), before)
        self.assertIsNone(load_current_recurrence_header(self.db, item_id=self.item))

        # A writer forgetting the early check must still fail at commit. Force
        # it to copy the active lifecycle policy despite proposing recurrence.
        def unchecked(*args, **kw):
            return update_policies(*args, **(kw | {"recurring": False, "completion": True}))

        with patch("spine.commands.core._schedule_update_normalize_policies", unchecked):
            rejected = handle("schedule.update", update, ctx)
        self.assertFalse(rejected["ok"], rejected)
        self.assertEqual(rejected["error"]["field"], "patch.recurrence")
        self.assertEqual(tuple(self.db.iterdump()), before)
        atomic = {
            **update,
            "command_id": "replace-both",
            "patch": {
                **update["patch"],
                "notification_plan": {
                    "action": "clear",
                    "custom_additions": [
                        {
                            "policy_key": "due",
                            "schedule": {"kind": "once", "at": {"kind": "target_offset", "offset_basis": "elapsed", "offset_seconds": "0"}},
                            "late_handling": {"kind": "skip"},
                        }
                    ],
                },
            },
        }
        # Exercise the actual atomic commit in a second disposable ledger.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "atomic.sqlite"
            db = connect(path)
            self.db.backup(db)
            db.close()
            db = connect(path)
            try:
                result = handle("schedule.update", atomic, CommandContext(ledger=db))
                self.assertTrue(result["ok"], result)
                self.assertIsNotNone(load_current_recurrence_header(db, item_id=self.item))
                statuses = {p["target"]["anchor_role"]: p["status"] for p in load_current_notification_policies(db, item_id=self.item)}
                self.assertEqual(statuses, {"task_lifecycle": "disabled", "task_due": "active"})
            finally:
                db.close()
        disable = json.loads((FIXTURES / "direct_disable.json").read_text())["request"]
        disable.update(
            item_id=self.item,
            target_version="1",
            actor_subject_id="owner",
            notification_intent_id=policy["notification_intent_id"],
            notification_policy_id=policy["notification_policy_id"],
        )
        disabled = execute("reminder.disable", disable, ctx)
        self.assertTrue(disabled["ok"], disabled)
        update["target_version"] = "2"
        allowed = handle("schedule.update", update, ctx)
        self.assertTrue(allowed["ok"], allowed)
        self.assertIsNotNone(load_current_recurrence_header(self.db, item_id=self.item))
        self.assertEqual(load_current_notification_policies(self.db, item_id=self.item)[0]["status"], "disabled")
