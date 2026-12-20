import copy
import json
import unittest
from pathlib import Path

from spine.commands import CommandContext, handle
from spine.core.errors import SpineValidationError
from spine.core.notifications import normalize_notification_policy
from spine.core.task_completion_reminders import (
    lifecycle_opportunity_id,
    lifecycle_slot_id,
    lifecycle_work_id,
    normalize_task_completion_policy,
    revise_task_completion_policy,
)
from spine.ledger import connect, initialize_schema
from spine.ledger.items import create_next_item_version
from spine.ledger.notifications import (
    insert_notification_schedule_policy,
    load_current_notification_policies,
    load_notification_policies_at_version,
    remove_copied_notification_policy,
)

FIXTURES = Path(__file__).parent / "fixtures" / "task_completion_reminders" / "contracts"
STAMP = "2030-06-15T18:00:00Z"


def authoring():
    return json.loads((FIXTURES / "direct_create.json").read_text())["request"]["notification"]


def context(item="task_books", version="1", command="create"):
    return dict(
        item_id=item,
        item_version=version,
        command_id=command,
        created_at_utc=STAMP,
        recipient_kind="subject",
        recipient_id="owner",
        channel="test",
        delivery_target_id="route_1",
    )


class LifecycleNormalizationTests(unittest.TestCase):
    def test_computed_lifecycle_identity_vectors(self):
        for case in json.loads((FIXTURES / "identity_vectors.json").read_text()):
            facts = json.loads(case["preimage"])
            with self.subTest(case=case["name"]):
                if "schedule" in facts:
                    wire = authoring()
                    wire["schedule"] = facts["schedule"]
                    result = normalize_task_completion_policy(wire, **context())
                    self.assertEqual(result.schedule_hash_preimage, facts)
                    identity = result.value["normalized_notification_schedule_hash"]
                else:
                    for field in ("canonical_json_version", "contract_version", "normalization_version", "derivation_version"):
                        del facts[field]
                    if "schedule_kind" in facts:
                        del facts["schedule_kind"]
                        identity = lifecycle_slot_id(**facts)
                    elif "notification_schedule_slot_key" in facts:
                        del facts["target"]
                        identity = lifecycle_opportunity_id(**facts)
                    else:
                        identity = lifecycle_work_id(**facts)
                self.assertEqual(identity, case["result"])

    def test_authoring_union_stays_closed_and_finite_normalizer_is_unchanged(self):
        valid = authoring()
        with self.assertRaises(SpineValidationError):
            normalize_notification_policy(valid, **context())
        for path, replacement in (
            (("authoring_contract",), "spine.notification-schedule-authoring.v1"),
            (("schedule", "cutoff_at_utc"), None),
            (("schedule", "cutoff_at_utc"), STAMP),
            (("schedule", "interval_seconds"), "060"),
            (("schedule", "interval_seconds"), "59"),
            (("schedule", "interval_seconds"), "31557601"),
            (("schedule", "interval_seconds"), 600),
            (("schedule", "start_at_utc"), "2030-06-15T18:20:00.01Z"),
            (("schedule", "kind"), "once"),
            (("late_handling",), {"kind": "deliver_within", "grace_seconds": "60"}),
            (("target", "anchor_role"), "task_due"),
            (("target", "application_scope"), "each_occurrence"),
        ):
            wire = copy.deepcopy(valid)
            (wire if len(path) == 1 else wire[path[0]])[path[-1]] = replacement
            with self.subTest(path=path, replacement=replacement), self.assertRaises(SpineValidationError):
                normalize_task_completion_policy(wire, **context())


class LifecycleLedgerCase(unittest.TestCase):
    def setUp(self):
        self.db = connect()
        self.addCleanup(self.db.close)
        initialize_schema(self.db)
        self.call("subject.upsert", subject_id="owner", subject_kind="person", display_name="Owner", updated_at_utc=STAMP)
        for route in ("route_1", "route_2"):
            self.call(
                "delivery_target.upsert",
                command_id=route,
                delivery_target_id=route,
                owner_kind="subject",
                owner_subject_id="owner",
                channel="test",
                adapter_name="test",
                target_ref=route,
                updated_at_utc=STAMP,
            )
        self.item = self.call("task.create", title="Books", created_at_utc=STAMP)["item_id"]

    def call(self, cmd, **fields):
        response = handle(cmd, {"command_id": cmd, "actor_subject_id": "owner", **fields}, CommandContext(ledger=self.db))
        self.assertTrue(response["ok"], response)
        return response

    def advance(self, version, extension=None):
        create_next_item_version(
            self.db,
            item_id=self.item,
            target_version=version,
            title=f"Books {version + 1}",
            created_at_utc=STAMP,
            created_by_subject_id="owner",
            supporting_command_id=f"v{version + 1}",
            insert_canonical_extension=extension,
        )


class LifecycleStorageTests(LifecycleLedgerCase):
    def test_completion_copies_history_but_cannot_author_an_active_edit(self):
        def enroll(db, version):
            insert_notification_schedule_policy(
                db, normalized=normalize_task_completion_policy(authoring(), **context(self.item, str(version)))
            )

        self.advance(1, enroll)
        first = load_current_notification_policies(self.db, item_id=self.item)[0]
        self.call("task.complete", item_id=self.item, target_version="2", completed_at_utc=STAMP)
        terminal = load_current_notification_policies(self.db, item_id=self.item)[0]
        self.assertEqual(terminal["source_notification_policy_id"], first["notification_policy_id"])
        self.assertEqual(terminal["status"], "active")  # not itself evidence that a task is actionable

        def change_timing(db, version):
            remove_copied_notification_policy(
                db, item_id=self.item, item_version=version, notification_intent_id=terminal["notification_intent_id"]
            )
            revised = revise_task_completion_policy(
                terminal,
                item_version=str(version),
                command_id="edit",
                changed_at_utc=STAMP,
                recipient_kind="subject",
                recipient_id="owner",
                channel="test",
                delivery_target_id="route_1",
                target=terminal["target"],
                schedule={**terminal["schedule"], "interval_seconds": "900"},
                late_handling={"kind": "skip"},
            )
            insert_notification_schedule_policy(db, normalized=revised)

        with self.assertRaisesRegex(SpineValidationError, "standalone open task"):
            self.advance(3, change_timing)
        self.assertEqual(load_current_notification_policies(self.db, item_id=self.item), [terminal])

    def test_internal_author_create_copy_edit_reverse_disable(self):
        wire = authoring()
        wire["schedule"]["cutoff_at_utc"] = "2030-06-15T19:00:00Z"

        def create(db, v):
            insert_notification_schedule_policy(db, normalized=normalize_task_completion_policy(wire, **context(self.item, str(v))))

        self.advance(1, create)

        def policy():
            return load_current_notification_policies(self.db, item_id=self.item)[0]

        def origin():
            return self.db.execute(
                "SELECT work_origin_policy_id FROM notification_policies WHERE policy_id=?", (policy()["notification_policy_id"],)
            ).fetchone()[0]

        original = policy()
        self.assertEqual(original["schedule"], wire["schedule"])
        self.assertEqual(original["contract_version"], "spine.notification-schedule.contract.v2")
        self.assertEqual(origin(), original["notification_policy_id"])
        self.advance(2)
        self.assertNotEqual(policy()["notification_policy_id"], original["notification_policy_id"])
        self.assertEqual(origin(), original["notification_policy_id"])
        origins = {origin()}
        for version, interval, route, status in (
            (3, "900", "route_1", "active"),
            (4, "600", "route_1", "active"),
            (5, "600", "route_2", "active"),
            (6, "600", "route_1", "active"),
            (7, "600", "route_1", "disabled"),
        ):
            prior = policy()

            def replace(db, v, prior=prior, route=route, interval=interval, status=status):
                remove_copied_notification_policy(
                    db, item_id=self.item, item_version=v, notification_intent_id=prior["notification_intent_id"]
                )
                revised = revise_task_completion_policy(
                    prior,
                    item_version=str(v),
                    command_id=f"v{v}",
                    changed_at_utc=STAMP,
                    recipient_kind="subject",
                    recipient_id="owner",
                    channel="test",
                    delivery_target_id=route,
                    target=prior["target"],
                    schedule={**prior["schedule"], "interval_seconds": interval},
                    late_handling={"kind": "skip"},
                    status=status,
                )
                insert_notification_schedule_policy(db, normalized=revised)

            self.advance(version, replace)
            self.assertEqual(policy()["notification_intent_id"], original["notification_intent_id"])
            self.assertNotIn(origin(), origins)
            origins.add(origin())
        self.assertEqual(policy()["status"], "disabled")
        self.assertEqual(policy()["schedule"], wire["schedule"])
        self.assertEqual(load_notification_policies_at_version(self.db, item_id=self.item, item_version=2), [original])
        self.assertEqual(self.db.execute("SELECT count(*) FROM work_instances").fetchone()[0], 0)

    def test_resulting_task_rejects_duplicate_active_policy_without_partial_write(self):
        wire = authoring()
        wire["schedule"]["cutoff_at_utc"] = "2030-06-15T18:20:01Z"

        def duplicate(db, v):
            for key in ("first", "second"):
                insert_notification_schedule_policy(
                    db, normalized=normalize_task_completion_policy(wire, **context(self.item, str(v), key))
                )

        with self.assertRaisesRegex(SpineValidationError, "already has an active"):
            self.advance(1, duplicate)
        self.assertEqual(self.db.execute("SELECT count(*) FROM notification_policies").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT current_version FROM coordination_items").fetchone()[0], 1)

    def test_internal_authoring_rejects_event_recurring_task_and_terminal_states(self):
        recurrence = {
            "time_basis": "instant_utc",
            "rules": [
                {
                    "frequency": "DAILY",
                    "interval": "1",
                    "seed": STAMP,
                    "start_bound": STAMP,
                    "end_condition": {"kind": "count", "count": "3"},
                }
            ],
        }
        recurring = self.call(
            "task.create",
            command_id="series",
            title="Series",
            created_at_utc=STAMP,
            due_anchor={"anchor_kind": "instant_utc", "utc_instant": STAMP, "recurrence_set": recurrence},
        )
        event = self.call(
            "event.create",
            title="Event",
            created_at_utc=STAMP,
            all_day=False,
            start_anchor={"anchor_kind": "instant_utc", "utc_instant": STAMP},
        )
        invalid = [(event["item_id"], "1"), (recurring["item_id"], "1")]
        for action, stamp in (
            ("task.complete", "completed_at_utc"),
            ("task.cancel", "cancelled_at_utc"),
            ("item.archive", "archived_at_utc"),
        ):
            subject = self.call("task.create", command_id=action + "-task", title="Task", created_at_utc=STAMP)
            self.call(action, item_id=subject["item_id"], target_version="1", **{stamp: STAMP})
            v = self.db.execute("SELECT current_version FROM coordination_items WHERE item_id=?", (subject["item_id"],)).fetchone()[0]
            invalid.append((subject["item_id"], str(v)))
        for item, version in invalid:
            with self.subTest(item=item), self.assertRaisesRegex(SpineValidationError, "standalone open task"):
                insert_notification_schedule_policy(
                    self.db, normalized=normalize_task_completion_policy(authoring(), **context(item, version))
                )
        self.assertEqual(self.db.execute("SELECT count(*) FROM notification_policies").fetchone()[0], 0)

    def test_successor_selectors_are_advertised_but_not_admitted_from_web(self):
        from spine import IMPLEMENTED_CONTRACT_VERSIONS

        bindings = {"item_id": self.item, "actor_subject_id": "owner", "recipient_subject_id": "owner", "delivery_target_id": "route_1"}
        writes_before = self.db.total_changes
        for name in ("direct_create", "direct_edit", "direct_disable", "opportunities", "materialize", "create_undated", "update", "show"):
            fixture = json.loads((FIXTURES / f"{name}.json").read_text())
            request = fixture["request"]
            request.update({k: v for k, v in bindings.items() if k in request})
            with self.subTest(command=fixture["command"]):
                self.assertIn(request["contract_version"], IMPLEMENTED_CONTRACT_VERSIONS)
                response = handle(fixture["command"], request, CommandContext(ledger=self.db, transport_metadata={"adapter": "web"}))
                self.assertFalse(response["ok"], response)
                self.assertEqual(self.db.total_changes, writes_before)


class GeneratedTaskExclusionTests(unittest.TestCase):
    def test_governed_or_unobserved_detach_denied_but_proved_independent_child_allowed(self):
        from spine.ledger.temporal_bindings import retire_temporal_binding
        from spine.services.mutation_propagation import propagate
        from tests import test_recurring_task_commands as commands
        from tests import test_recurring_task_reconcile as pages

        fixture = pages.RecurringTaskReconcileTests()
        fixture.contracts = commands.contracts()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        rule = fixture.created()["result"]["rule"]
        fixture.reconcile(rule)
        item, version, binding_id = fixture.db.execute(
            "SELECT g.task_item_id,i.current_version,g.temporal_binding_id FROM related_task_generations g "
            "JOIN coordination_items i ON i.item_id=g.task_item_id LIMIT 1"
        ).fetchone()

        def enroll(db, v):
            insert_notification_schedule_policy(
                db,
                normalized=normalize_task_completion_policy(authoring(), **(context(item, str(v)) | {"delivery_target_id": "owner-route"})),
            )

        with self.assertRaisesRegex(SpineValidationError, "standalone open task"):
            enroll(fixture.db, version)
        with fixture.db.atomic_command(write=True):
            retire_temporal_binding(fixture.db, temporal_binding_id=binding_id, command_id="detach", retired_at_utc=fixture.now)
            propagate(fixture.db, binding_id=binding_id)
        with self.assertRaisesRegex(SpineValidationError, "standalone open task"):
            enroll(fixture.db, version)
        fixture.reconcile(rule, "observe-detach")
        # The retained generation is history; only an observed disposition and
        # retired binding together release a child from its rule.
        current = fixture.db.execute("SELECT current_version FROM coordination_items WHERE item_id=?", (item,)).fetchone()[0]
        create_next_item_version(
            fixture.db,
            item_id=item,
            target_version=current,
            created_at_utc=STAMP,
            created_by_subject_id="owner",
            supporting_command_id="independent-enrollment",
            insert_canonical_extension=enroll,
        )
        self.assertEqual(len(load_current_notification_policies(fixture.db, item_id=item)), 1)
