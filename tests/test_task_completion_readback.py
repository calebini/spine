from spine.commands import CommandContext, handle
from spine.commands.task_completion_reads import show
from tests import test_task_completion_reminder_contracts as contracts
from tests.test_task_completion_slot_storage import SLOT, SlotLedgerCase


class TaskCompletionReadbackTests(SlotLedgerCase):
    @classmethod
    def setUpClass(cls):
        oracle = contracts.TaskCompletionContracts
        oracle.setUpClass()
        cls.validator = oracle().validator("responses.schema.json#/$defs/show")

    def read(self, **fields):
        result = show(CommandContext(ledger=self.db), {"contract_version": "spine.schedule-show.v3", "item_id": self.item, **fields})
        self.assertTrue(result["ok"], result)
        self.validator.validate(result)
        return result

    def test_undated_readback_and_frozen_refusal_before_projection(self):
        ctx = CommandContext(ledger=self.db)
        self.assertTrue(handle("schedule.show", {"item_id": self.item}, ctx)["ok"])
        policy = self.policy()
        work_id = self.seed_slot(policy)
        self.db.execute(
            "UPDATE work_instances SET status='cancelled',reason_code='notification_slot_missed' WHERE work_instance_id=?", (work_id,)
        )
        self.db.commit()
        for command, extra in (
            ("schedule.show", {"include": [], "work_instances_limit": "0"}),
            ("schedule.show", {"contract_version": "spine.schedule-show.v2"}),
            ("item.show", {"notification_policies_limit": "0"}),
        ):
            with self.subTest(command=command, extra=extra):
                result = handle(command, {"item_id": self.item, **extra}, ctx)
                self.assertEqual(set(result), {"command", "ok", "error"})
                self.assertEqual((result["error"]["code"], result["error"]["field"]), ("unsupported_contract_version", "contract_version"))
                self.assertIn("spine.schedule-show.v3", result["error"]["message"])
        result = self.read()
        self.assertEqual(result["scheduled_times"], [])
        self.assertEqual(result["notification_policies"][0]["schedule"], policy["schedule"])
        self.assertEqual(result["notification_policies"][0]["presentation"], {"kind": "ordinary"})
        self.assertEqual(result["work_instances"][0]["eligible_at_utc"], SLOT)
        self.assertEqual(result["work_instances"][0]["reason_code"], "notification_slot_missed")
        self.assertEqual(result["side_effect_attempts"], [])
        self.assertFalse(self.db.in_transaction)
        empty = self.read(notification_policies_limit="0", work_instances_limit=0, side_effect_attempts_limit="0")
        for section, total in (("notification_policies", 1), ("work_instances", 1), ("side_effect_attempts", 0)):
            self.assertEqual(
                (empty[section], empty[section + "_count"], empty[section + "_limit"], empty[section + "_truncated"]),
                ([], str(total), "0", total > 0),
            )
        admitted = handle("schedule.show", {"item_id": self.item, "contract_version": "spine.schedule-show.v3"}, ctx)
        self.assertEqual(admitted, result)

    def test_private_read_never_finishes_callers_transaction(self):
        self.policy()
        self.db.execute("BEGIN IMMEDIATE")
        self.read(include=[])
        self.assertTrue(self.db.in_transaction)
        self.db.rollback()
