"""Private composite rehearsal; never dispatch or register scheduling successors."""
import copy
import json

from spine.commands import CommandContext, handle
from spine.commands.task_completion_composites import create, update
from tests import test_task_completion_reminder_contracts as wire
from tests.test_task_completion_policy_storage import FIXTURES, LifecycleLedgerCase


class CompositeAuthoringTests(LifecycleLedgerCase):
    @classmethod
    def setUpClass(cls):
        wire.TaskCompletionContracts.setUpClass()
        cls.validator = wire.TaskCompletionContracts().validator("responses.schema.json#/$defs/create")

    def request(self, name):
        req = json.loads((FIXTURES / f"{name}.json").read_text())["request"]
        req["actor_subject_id"] = "owner"
        req["people"] = {"assignees": ["owner"]}
        req["delivery"]["recipient_subject_id"] = "owner"
        req["delivery"]["target"]["delivery_target_id"] = "route_1"
        return req

    def test_mixed_policy_readback_preserves_finite_grace(self):
        req = self.request("create_mixed")
        req["materialization"] = {"mode": "none"}
        additions = req["notification_plan"]["custom_additions"]
        additions[1]["late_handling"] = {"kind": "deliver_within", "grace_seconds": "60"}
        ctx = CommandContext(ledger=self.db)
        created = handle("schedule.create", req, ctx)
        self.assertTrue(created["ok"], created)
        result = handle("schedule.show", {"item_id": created["item_id"], "contract_version": "spine.schedule-show.v3"}, ctx)
        self.assertTrue(result["ok"], result)
        wire.TaskCompletionContracts().validator("responses.schema.json#/$defs/show").validate(result)
        policies = {p["target"]["anchor_role"]: p for p in result["notification_policies"]}
        self.assertEqual(result["notification_policies_count"], "2")
        for role, expected in zip(("task_lifecycle", "task_due"), additions, strict=True):
            self.assertEqual(policies[role]["target"], {"anchor_role": role, "application_scope": "item"})
            for key in ("schedule", "late_handling"):
                self.assertEqual(policies[role][key], expected[key])

    def test_undated_atomic_create_and_original_replay(self):
        req = self.request("create_undated")
        ctx = CommandContext(ledger=self.db)
        def never():
            self.fail("policy-only create or committed replay sampled a materialization clock")
        self.assertFalse(handle("schedule.create", req, CommandContext(ledger=self.db, transport_metadata={"adapter": "web"}))["ok"])
        before = self.db.execute("SELECT COUNT(*) FROM temporal_anchors").fetchone()[0]
        preview = create(req, CommandContext(ledger=self.db, dry_run=True), now=never)
        self.assertTrue(preview.get("dry_run"), preview)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM notification_policies").fetchone()[0], 0)
        result = create(req, ctx, now=never)
        self.assertTrue(result["ok"], result)
        self.validator.validate(result)
        self.assertEqual(preview, result | {"dry_run": True})
        self.assertNotIn("scheduled_time", result)
        self.assertNotIn("creation_clock", result["receipt"])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM temporal_anchors").fetchone()[0], before)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM work_instances").fetchone()[0], 0)
        replay = create(req, CommandContext(ledger=self.db, dry_run=True), now=never)
        self.assertEqual(replay, result | {"effect":"schedule_create_replay"})
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM command_receipts WHERE command_id=?", (req["command_id"],)).fetchone()[0], 1)

    def test_undated_bounded_finite_or_multiple_lifecycle_refuse_atomically(self):
        for name in ("invalid_bounded_undated", "invalid_finite_undated", "invalid_second_stream", "invalid_recurring_lifecycle"):
            req = self.request(name)
            before = self.db.total_changes
            with self.subTest(name=name):
                result = create(req, CommandContext(ledger=self.db), now=lambda:"2030-06-15T18:39:00Z")
                self.assertFalse(result["ok"], result)
                self.assertEqual(self.db.total_changes, before)

    def test_timed_create_trusted_sample_only_applies_to_lifecycle_and_replay_is_frozen(self):
        req = self.request("create_finite_before_sample")
        ctx = CommandContext(ledger=self.db)
        samples = iter(["2030-06-15T18:40:00Z", "2030-06-15T18:40:30Z"])
        # Two eligible opportunities at preview time. A combined limit of one must
        # roll the whole outer transaction back, not write half the work.
        preview = create(req, CommandContext(ledger=self.db, dry_run=True), now=lambda: next(samples))
        self.assertFalse(preview["ok"], preview)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM notification_policies").fetchone()[0], 0)
        result = create(req, ctx, now=lambda: next(samples))
        self.assertTrue(result["ok"], result)
        self.validator.validate(result)
        self.assertEqual([x["policy_key"] for x in result["materialization"]["opportunity_work"]], ["due"])
        self.assertEqual(result["receipt"]["creation_clock"]["trusted_at_utc"], "2030-06-15T18:40:30Z")
        replay = create(req, ctx, now=lambda: self.fail("a replay sampled the clock"))
        self.assertEqual(replay, result | {"effect":"schedule_create_replay"})

    def test_due_change_reconciles_finite_and_lifecycle_work_in_one_receipt(self):
        create_req = self.request("create_mixed")
        ctx = CommandContext(ledger=self.db)
        first = create(create_req, ctx, now=lambda: "2030-06-15T18:40:30Z")
        self.assertTrue(first["ok"], first)
        req = json.loads((FIXTURES / "update_due_bounded.json").read_text())["request"]
        req.update(item_id=first["item_id"], actor_subject_id="owner")
        samples = iter(["2030-06-15T18:48:01Z"])
        result = update(req, ctx, now=lambda: next(samples))
        self.assertTrue(result["ok"], result)
        wire.TaskCompletionContracts().validator("responses.schema.json#/$defs/update").validate(result)
        self.assertEqual(result["changed_dimensions"], ["scheduled_time"])
        self.assertEqual(result["work_reconciliation"]["cancelled_work_instance_ids"], first["materialization"]["work_instance_ids"])
        self.assertEqual(result["materialization"]["opportunity_work"][0]["eligible_at_utc"], "2030-06-15T18:50:00Z")
        self.assertEqual(result["receipt"]["creation_clock"]["trusted_at_utc"], "2030-06-15T18:48:01Z")
        replay = update(req, ctx, now=lambda: self.fail("replay sampled again"))
        self.assertEqual(replay, result | {"effect": "schedule_update_replay"})

    def test_edit_shares_attempted_nominal_slot_and_materializes_the_uncovered_tail(self):
        create_req = self.request("create_mixed")
        create_req["materialization"]["limit"] = "2"
        ctx = CommandContext(ledger=self.db)
        first = create(create_req, ctx, now=lambda: "2030-06-15T18:39:59Z")
        self.assertTrue(first["ok"], first)
        previous = next(p for p in first["policies"] if p["policy_key"] == "while_open")
        witness = next(w["work_instance_id"] for w in first["materialization"]["opportunity_work"] if w["policy_key"] == "while_open")
        # Test-only lease seed, not a worker or dispatch path.
        with self.db:
            self.db.execute("UPDATE work_instances SET status='in_progress' WHERE work_instance_id=?", (witness,))
        req = json.loads((FIXTURES / "update_mixed_protected.json").read_text())["request"]
        req.update(item_id=first["item_id"], actor_subject_id="owner")
        entry = req["patch"]["notification_plan"]["custom_additions"][0]
        for key in ("notification_policy_id", "notification_intent_id"):
            entry[key] = previous[key]
        protected = copy.deepcopy(req)
        protected["materialization"]["range"]["range_end_local"] = "2030-06-15T18:41:00"
        preview = update(protected, CommandContext(ledger=self.db, dry_run=True), now=lambda: "2030-06-15T18:40:00Z")
        self.assertTrue(preview["ok"], preview)
        wire.TaskCompletionContracts().validator("responses.schema.json#/$defs/update").validate(preview)
        self.assertEqual(preview["materialization"]["state"], "completed_all_protected")
        self.assertEqual(preview["materialization"]["opportunity_count"], "1")
        self.assertEqual(preview["materialization"]["work_instance_ids"], [])
        self.assertEqual(preview["receipt"]["creation_clock"]["protected_slots"][0]["predecessor_work_instance_id"], witness)
        result = update(req, ctx, now=lambda: "2030-06-15T18:40:00Z")
        self.assertTrue(result["ok"], result)
        wire.TaskCompletionContracts().validator("responses.schema.json#/$defs/update").validate(result)
        self.assertEqual(result["materialization"]["opportunity_count"], "2")
        self.assertEqual(result["materialization"]["work_instance_count"], "1")
        self.assertEqual(result["materialization"]["opportunity_work"][0]["eligible_at_utc"], "2030-06-15T19:00:00Z")
        self.assertEqual(result["receipt"]["creation_clock"]["protected_slots"][0]["predecessor_work_instance_id"], witness)
        self.assertEqual(result["work_reconciliation"]["protected_stale_work_instance_ids"], [witness])
        self.assertEqual(update(req, ctx, now=lambda: self.fail("replay sampled again")), result | {"effect": "schedule_update_replay"})

    def test_due_edit_retains_unattempted_future_lifecycle_row_and_disallows_anchorless_update(self):
        create_req = self.request("create_mixed")
        create_req["materialization"]["limit"] = "2"
        ctx = CommandContext(ledger=self.db)
        first = create(create_req, ctx, now=lambda: "2030-06-15T18:39:59Z")
        self.assertTrue(first["ok"], first)
        survivor = next(w["work_instance_id"] for w in first["materialization"]["opportunity_work"] if w["policy_key"] == "while_open")
        req = json.loads((FIXTURES / "update_due_bounded.json").read_text())["request"]
        req.update(item_id=first["item_id"], actor_subject_id="owner", materialization={"mode": "none"})
        result = update(req, ctx, now=lambda: "2030-06-15T18:39:59Z")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["work_reconciliation"]["retained_work_instance_ids"], [survivor])
        self.assertNotIn("creation_clock", result["receipt"])
        status = self.db.execute("SELECT status FROM work_instances WHERE work_instance_id=?", (survivor,)).fetchone()[0]
        self.assertEqual(status, "eligible")
        undated_req = self.request("create_undated") | {"command_id": "undated-policy"}
        undated = create(undated_req, ctx, now=lambda: self.fail("no sample needed"))
        req.update(item_id=undated["item_id"], command_id="update-undated")
        refusal = update(req, ctx, now=lambda: self.fail("not admitted"))
        self.assertFalse(refusal["ok"], refusal)
        self.assertEqual(refusal["error"]["field"], "primary_schedule.anchor_kind")

    def test_committed_update_overflow_restores_pointer_policy_work_and_audit(self):
        create_req = self.request("create_mixed")
        ctx = CommandContext(ledger=self.db)
        first = create(create_req, ctx, now=lambda: "2030-06-15T18:40:30Z")
        self.assertTrue(first["ok"], first)
        req = json.loads((FIXTURES / "update_due_bounded.json").read_text())["request"]
        req.update(item_id=first["item_id"], actor_subject_id="owner")
        req["materialization"]["range"]["range_end_local"] = "2030-06-15T19:11:00"

        def snapshot():
            tables = ("coordination_item_versions", "notification_policies", "work_instances",
                      "command_receipts", "audit_log", "temporal_anchors")
            return [self.db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0] for table in tables]

        before = snapshot()
        result = update(req, ctx, now=lambda: "2030-06-15T18:48:01Z")
        self.assertFalse(result["ok"], result)
        self.assertEqual((result["error"]["code"], result["error"]["field"]), ("invalid_request", "materialization.limit"))
        self.assertEqual(snapshot(), before)
        version = self.db.execute("SELECT current_version FROM coordination_items WHERE item_id=?", (first["item_id"],)).fetchone()[0]
        self.assertEqual(version, 1)
        status = self.db.execute("SELECT status FROM work_instances WHERE item_id=?", (first["item_id"],)).fetchone()[0]
        self.assertEqual(status, "eligible")

    def test_closed_successor_authoring_shapes_do_not_admit_profiles_or_recurrence(self):
        from spine.commands import people_candidate

        valid = self.request("create_mixed")
        ctx = CommandContext(ledger=self.db)
        for path, key, value in (
            ((), "unexpected", 1),
            (("item",), "ownership", {"kind": "group"}),
            (("people",), "participants", ["owner"]),
            (("notification_plan",), "mode", "archetype_default"),
            (("notification_plan", "custom_additions", 0), "presentation", {"kind": "ordinary"}),
            (("scheduled_time",), "recurrence", {}),
        ):
            request = copy.deepcopy(valid)
            node = request
            for name in path:
                node = node[name]
            node[key] = value
            with self.subTest(path=path, key=key):
                refusal = create(request, ctx, now=lambda: self.fail("not admitted"))
                self.assertFalse(refusal["ok"], refusal)
        self.assertFalse(people_candidate.accepts("schedule.create", valid))
        task = create(valid | {"materialization": {"mode": "none"}}, ctx, now=lambda: self.fail("policy only"))
        req = json.loads((FIXTURES / "update_due_bounded.json").read_text())["request"]
        req.update(item_id=task["item_id"], actor_subject_id="owner")
        req["patch"]["scheduled_time"]["recurrence"] = {}
        self.assertFalse(update(req, ctx, now=lambda: self.fail("not admitted"))["ok"])
        self.assertFalse(people_candidate.accepts("schedule.update", req))
