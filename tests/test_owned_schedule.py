"""Private schema-26 ledger, two scoped Calendar v2 clients and no sender."""

import json
import os
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from spine.calendar.postings import write_items
from spine.commands import handle
from spine.commands.cli import main
from spine.core.errors import SpineValidationError
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.migrate import verify_schema
from tests import test_calendar_v2_lite as calendar
from tests.facet_storage_support import all_rows
from tests.test_task_completion_release import create_request

EXAMPLE = Path(__file__).parents[1] / "examples/owned-schedule.json"
GROUP = {"owner_kind": "subject_group", "owner_group_id": "stage-whatsapp-group"}
PERSON = {"owner_kind": "subject", "owner_subject_id": "alice"}
ACTOR = "stage-anchor-agent"


class OwnedScheduleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schemas = {}
        for path in (EXAMPLE.parents[1] / "contracts/schemas").rglob("*.schema.json"):
            doc = json.loads(path.read_text())
            if "$id" in doc and "$schema" in doc:
                schemas[doc["$id"]] = Resource.from_contents(doc)
        cls.registry = Registry().with_resources(schemas.items())

    def validate(self, name, value):
        uri = f"https://cortext.local/spine/contracts/schemas/{name}.schema.json"
        Draft202012Validator({"$ref": uri}, registry=self.registry).validate(value)

    def setUp(self):
        # The existing Calendar fixture's Alice and Bob represent Caleb and Lynn.
        self.clients = calendar.CalendarV2LiteTests()
        self.addCleanup(self.clients.doCleanups)
        self.clients.setUp()
        self.db = self.clients.db
        config = self.clients.db_path.with_suffix(".json")
        config.write_text(
            json.dumps(
                {
                    "contract_version": "spine.schedule-owner-access.v1",
                    "ledger_instance_id": read_ledger_instance_id(self.db),
                    "actor_subject_id": ACTOR,
                    "allowed_owner_scopes": [
                        GROUP,
                        PERSON,
                        {"owner_kind": "subject", "owner_subject_id": "absent"},
                    ],
                }
            )
        )
        config.chmod(0o600)
        self.validate("schedule-owner-access.v1", json.loads(config.read_text()))
        self.ctx = replace(self.clients.ctx, schedule_owner_config=str(config))

        def seed(command, **fields):
            calendar._ok(
                handle(
                    command,
                    dict(
                        command_id=self.clients._next_cmd(),
                        actor_subject_id="alice",
                        updated_at_utc=calendar.AT,
                        **fields,
                    ),
                    self.ctx,
                )
            )

        seed("subject.upsert", subject_id=ACTOR, subject_kind="agent", display_name="Anchor")
        seed("subject_group.upsert", group_id=GROUP["owner_group_id"], display_name="Stage Ops")
        self.clients._provision(
            memberships=[
                dict(
                    operation="create",
                    group_id=GROUP["owner_group_id"],
                    subject_id=subject,
                    role=role,
                    starts_at_utc="2026-01-01T00:00:00Z",
                )
                for subject, role in (("alice", "owner"), ("bob", "member"))
            ]
        )
        for target, scope in (("stage-whatsapp-target", GROUP), ("private-target", PERSON)):
            seed(
                "delivery_target.upsert",
                delivery_target_id=target,
                channel="whatsapp",
                adapter_name="openclaw",
                target_ref="offline-" + target,
                **scope,
            )

    def cli(self, request, *args):
        output = StringIO()
        with (
            patch.dict(os.environ, SPINE_SCHEDULE_OWNER_ACCESS_CONFIG=self.ctx.schedule_owner_config),
            patch("sys.stdin", StringIO(json.dumps(request))),
            redirect_stdout(output),
        ):
            code = main(["--db", self.ctx.ledger_path, *args, "schedule", "create"])
        self.assertEqual(code, 0, output.getvalue())
        result = calendar._ok(json.loads(output.getvalue()))
        self.validate("owned-schedule-create-request-v1", request)
        self.validate("owned-schedule-create-response-v1", result)
        return result

    def test_scoped_calendar_and_independent_delivery(self):
        visible = {"alice": set(), "bob": set()}
        for mode in ("none", "group", "private-owner", "private-route"):
            envelope = json.loads(EXAMPLE.read_text())
            req = envelope["request"]
            req["command_id"] = mode
            if mode == "none":
                req["notification_plan"]["custom_additions"] = []
                req["materialization"] = {"mode": "none"}
            if mode == "private-owner":
                envelope["owner_scope"] = PERSON
            if mode == "private-route":
                req["delivery"] = dict(
                    recipient_kind="subject",
                    recipient_subject_id="alice",
                    channel="whatsapp",
                    target=dict(resolution="explicit", delivery_target_id="private-target"),
                )
            before = all_rows(self.db)
            self.assertTrue(self.cli(envelope, "--dry-run")["dry_run"])
            self.assertEqual(before, all_rows(self.db))
            epoch = self.db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0]
            response = self.cli(envelope)
            self.assertEqual(
                self.db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0], epoch + 1
            )
            self.assertEqual(response["owner_scope"], envelope["owner_scope"])
            item = response["result"]["item_id"]
            visible["alice"].add(item)
            if mode != "private-owner":
                visible["bob"].add(item)
            read = {
                "contract_version": "spine.owned-schedule-show.v1",
                "request": {"contract_version": "spine.schedule-show.v1", "item_id": item},
            }
            self.validate("owned-schedule-show-request-v1", read)
            show = calendar._ok(handle("schedule.show", read, self.ctx))
            self.validate("owned-schedule-show-response-v1", show)
            self.assertEqual(show["owner_scope"], envelope["owner_scope"])
            targets = [
                row[0]
                for row in self.db.execute(
                    "SELECT delivery_target_id FROM notification_policies WHERE item_id=?", (item,)
                )
            ]
            self.assertEqual(targets, [] if mode == "none" else [req["delivery"]["target"]["delivery_target_id"]])
            self.assertEqual(
                self.db.execute("SELECT count(*) FROM work_instances WHERE item_id=?", (item,)).fetchone()[0],
                len(targets),
            )
            after = all_rows(self.db)
            self.assertEqual(self.cli(envelope)["result"]["effect"], "schedule_create_replay")
            for conflict in (req, {**envelope, "owner_scope": PERSON if mode != "private-owner" else GROUP}):
                self.assertEqual(
                    handle("schedule.create", conflict, self.ctx)["error"]["code"], "semantic_conflict"
                )
            self.assertEqual(after, all_rows(self.db))
        for subject, expected in visible.items():
            result = self.clients._range(
                subject=subject, start_date="2035-02-13", end_date_exclusive="2035-02-16"
            )["result"]
            self.assertEqual({entry["item_id"] for entry in result["entries"]}, expected)
        self.assertEqual(self.db.execute("SELECT count(*) FROM side_effect_attempts").fetchone()[0], 0)
        self.assertEqual(verify_schema(self.db).schema_version, 26)

    def test_denials_and_late_failure(self):
        request = json.loads(EXAMPLE.read_text())
        before = all_rows(self.db)
        for scope, code in (
            ({}, "invalid_request"),
            ({**PERSON, "owner_group_id": "extra"}, "invalid_request"),
            ({**PERSON, "owner_subject_id": "absent"}, "referenced_row_not_found"),
            ({**PERSON, "owner_subject_id": "bob"}, "access_denied"),
        ):
            result = handle("schedule.create", {**request, "owner_scope": scope}, self.ctx)
            self.assertEqual(result["error"]["code"], code, result)
        self.assertFalse(handle("schedule.create", request, self.clients.ctx)["ok"])

        def fail_after_index(db, items):
            write_items(db, items)
            for table in ("calendar_item", "item_access_owner_revisions", "notification_policies", "work_instances"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 1)
            raise SpineValidationError("environment_failure:calendar_index", "offline")

        with patch("spine.calendar.postings.write_items", side_effect=fail_after_index) as fail:
            self.assertFalse(handle("schedule.create", request, self.ctx)["ok"])
            fail.assert_called_once()
        self.assertEqual(before, all_rows(self.db))

    def test_inactive_and_revoked_owners(self):
        from spine.commands.subject_timezone_keys import read_private_object

        envelope = json.loads(EXAMPLE.read_text())
        config = read_private_object(self.ctx.schedule_owner_config)
        before = all_rows(self.db)
        revoked = {**config, "allowed_owner_scopes": [PERSON]}
        with patch("spine.commands.schedule_ownership.read_private_object", side_effect=[config, revoked]):
            result = handle("schedule.create", envelope, self.ctx)
            self.assertEqual(result["error"]["code"], "access_denied")
        self.assertEqual(before, all_rows(self.db))
        with self.db:
            self.db.execute("UPDATE subjects SET status='inactive' WHERE subject_id='alice'")
        before = all_rows(self.db)
        result = handle("schedule.create", {**envelope, "owner_scope": PERSON}, self.ctx)
        self.assertEqual(result["error"]["code"], "semantic_conflict")
        self.assertEqual(before, all_rows(self.db))

    def test_legacy_replay_and_missing_or_wrong_admission(self):
        envelope = json.loads(EXAMPLE.read_text())
        legacy = calendar._ok(handle("schedule.create", envelope["request"], self.ctx))
        before = all_rows(self.db)
        self.assertEqual(handle("schedule.create", envelope, self.ctx)["error"]["code"], "semantic_conflict")
        self.assertEqual(
            calendar._ok(handle("schedule.create", envelope["request"], self.ctx))["item_id"], legacy["item_id"]
        )
        path = Path(self.ctx.schedule_owner_config)
        config = json.loads(path.read_text())
        for field in ("actor_subject_id", "ledger_instance_id"):
            path.write_text(json.dumps({**config, field: "another"}))
            self.assertEqual(handle("schedule.create", envelope, self.ctx)["error"]["code"], "access_denied")
        self.assertEqual(before, all_rows(self.db))

    def test_builder_output(self):
        from tests.test_schedule_operator_tools import ScheduleOperatorToolsTests

        envelope = json.loads(EXAMPLE.read_text())
        builder = ScheduleOperatorToolsTests().builder_request()
        builder.update(actor_subject_id=ACTOR, delivery=envelope["request"]["delivery"])
        envelope["request"] = calendar._ok(handle("schedule.build", builder, self.ctx))["schedule_create_request"]
        self.assertEqual(self.cli(envelope)["owner_scope"], GROUP)
        verify_schema(self.db)

    def test_owned_successors(self):
        for version in (3, 4, 5):
            envelope = json.loads(EXAMPLE.read_text())
            req = envelope["request"]
            req.update(contract_version=f"spine.schedule-create.v{version}", command_id=f"owned-{version}")
            if version == 4:
                req["people"] = {"participants": ["alice"]}
            if version == 5:
                task = create_request(False)
                task.update(actor_subject_id=ACTOR, people={"assignees": ["alice"]}, delivery=req["delivery"])
                envelope["request"] = task
            self.cli(envelope, "--dry-run")
            self.cli(envelope)
            self.assertEqual(self.cli(envelope)["result"]["effect"], "schedule_create_replay")
            conflict = handle("schedule.create", {**envelope, "owner_scope": PERSON}, self.ctx)
            self.assertEqual(conflict["error"]["code"], "semantic_conflict", conflict)
        verify_schema(self.db)
