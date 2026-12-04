import copy
import json

from spine.commands import CommandContext, handle
from spine.commands.task_completion_authoring import execute
from tests.test_task_completion_policy_storage import FIXTURES, STAMP, LifecycleLedgerCase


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
