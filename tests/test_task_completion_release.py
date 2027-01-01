"""Task-completion release witnesses. Only disposable ledgers and fake transport."""

import io
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from dataclasses import replace
from datetime import datetime
from importlib.metadata import distribution
from pathlib import Path
from unittest.mock import patch

from spine.commands import CommandContext, handle
from spine.commands.cli import main
from spine.commands.task_completion_composites import create as private_create
from spine.commands.task_completion_contracts import response_validator
from spine.commands.task_completion_reads import show as private_show
from spine.core.task_completion_contracts import SELECTORS
from spine.ledger import connect, initialize_schema
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.migrate import migrate_schema, verify_schema
from spine.ledger.preflight import verify_runtime_schema
from tests.test_task_completion_policy_storage import FIXTURES

AT = "2030-06-15T18:19:00Z"
SLOT = "2030-06-15T18:20:00Z"
CONTRACT = "spine.notification-rendering.task-lifecycle.v1"


class TaskCompletionRenderingMigrationTests(unittest.TestCase):
    def test_idle_selection_seeks_each_disjoint_queue_without_scanning_future_work(self):
        from spine.services.work import _DUE_WORK_SQL

        with closing(connect()) as db:
            initialize_schema(db)
            plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + _DUE_WORK_SQL, (AT, AT, SLOT, SLOT, SLOT))]
        self.assertTrue(any("SEARCH" in op and "work_instances_finite_eligible_due_idx" in op for op in plan), plan)
        self.assertTrue(any("SEARCH" in op and "work_instances_eligible_due_idx" in op and ">" in op for op in plan), plan)
        self.assertFalse(any("SCAN" in op or "TEMP B-TREE" in op for op in plan), plan)

    def test_existing_lifecycle_work_is_not_backfilled_or_dispatched_on_upgrade_or_failed_upgrade(self):
        from tests.test_task_completion_slot_storage import SlotLedgerCase

        h = SlotLedgerCase()
        self.addCleanup(h.doCleanups)
        with patch("spine.ledger.sqlite.IMPLEMENTED_LEDGER_SCHEMA_VERSION", 22):
            h.setUp()
        work_id = h.seed_slot(h.policy())
        h.db.commit()
        before = list(h.db.iterdump())

        def refuse_version_insert(action, table, column, database, source):
            if action == sqlite3.SQLITE_INSERT and table == "ledger_schema":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        h.db.set_authorizer(refuse_version_insert)
        try:
            with self.assertRaises(sqlite3.DatabaseError):
                migrate_schema(h.db)
        finally:
            h.db.set_authorizer(None)
        self.assertFalse(h.db.in_transaction)
        self.assertFalse(h.db._lifecycle_renderings_enabled)
        self.assertEqual(list(h.db.iterdump()), before)
        verify_runtime_schema(h.db, expected_version=22)
        self.assertEqual(migrate_schema(h.db).applied_versions, (23, 24, 25, 26))
        self.assertTrue(h.db._lifecycle_renderings_enabled)
        self.assertEqual(verify_schema(h.db).schema_version, 26)
        self.assertEqual(h.db.execute("SELECT COUNT(*) FROM side_effect_attempts").fetchone()[0], 0)
        self.assertEqual(h.db.execute("SELECT COUNT(*) FROM task_completion_renderings").fetchone()[0], 0)
        self.assertEqual(
            [tuple(r) for r in h.db.execute("SELECT work_instance_id,status,attempt_count FROM work_instances")], [(work_id, "eligible", 0)]
        )


def create_request(timed):
    req = json.loads((FIXTURES / "create_undated.json").read_text())["request"]
    req["actor_subject_id"] = "owner"
    req["people"]["assignees"] = ["owner"]
    req["delivery"] = {
        "recipient_kind": "subject",
        "recipient_subject_id": "owner",
        "channel": "whatsapp",
        "target": {"resolution": "explicit", "delivery_target_id": "offline-route"},
    }
    if timed:
        req["scheduled_time"] = json.loads((FIXTURES / "create_mixed.json").read_text())["request"]["scheduled_time"]
    return req


def bootstrap_route(cli):
    cli(
        "delivery_target.upsert",
        {
            "command_id": "tc3-seed-route",
            "actor_subject_id": "owner",
            "delivery_target_id": "offline-route",
            "owner_kind": "subject",
            "owner_subject_id": "owner",
            "channel": "whatsapp",
            "adapter_name": "openclaw",
            "target_ref": "offline-release-sink",
            "updated_at_utc": AT,
        },
    )


class TaskCompletionDeliveryReleaseTests(unittest.TestCase):
    def exercise(self, *, timed, public):
        from tickerd import RuntimeMode

        from spine.adapters import OpenClawNotificationProcessor, SpineTickerdWorkAdapter
        from spine.core.worker_activation import WorkerActivation
        from spine.runtime.worker import FakeOpenClawSender
        from spine.services.task_completion_horizon import TaskCompletionHorizon
        from tests.test_tickerd_adapter import cycle_envelope

        with tempfile.TemporaryDirectory(prefix="spine-completion-release-") as directory:
            path = Path(directory) / "offline.sqlite"
            with closing(connect(path)) as worker:
                initialize_schema(worker)

                def cli(command, request):
                    output = io.StringIO()
                    with patch("sys.stdin", io.StringIO(json.dumps(request))), redirect_stdout(output):
                        code = main(["--db", str(path), "--input", "-", *command.split(".")])
                    self.assertEqual(code, 0, output.getvalue())
                    response = json.loads(output.getvalue())
                    self.assertTrue(response["ok"], response)
                    if command in SELECTORS and request.get("contract_version") == SELECTORS[command]:
                        response_validator(command).validate(response)
                    return response

                cli(
                    "subject.upsert",
                    {
                        "command_id": "tc3-owner",
                        "actor_subject_id": "owner",
                        "subject_id": "owner",
                        "subject_kind": "person",
                        "display_name": "Owner",
                        "updated_at_utc": AT,
                    },
                )
                bootstrap_route(cli)
                request = create_request(timed)
                if public:
                    created = cli("schedule.create", request)
                else:
                    with closing(connect(path)) as author:
                        created = private_create(request, CommandContext(ledger=author), now=lambda: self.fail("policy-only clock"))
                self.assertTrue(created["ok"], created)
                item_id = created["item_id"]

                def show():
                    query = {"item_id": item_id, "contract_version": "spine.schedule-show.v3"}
                    if public:
                        return cli("schedule.show", query)
                    with closing(connect(path)) as reader:
                        response = private_show(CommandContext(ledger=reader), query)
                    self.assertTrue(response["ok"], response)
                    return response

                self.assertEqual(show()["work_instances_count"], "0")
                self.assertEqual(bool(show()["scheduled_times"]), timed)
                current = AT
                activation = WorkerActivation(now=lambda: current)
                fake = FakeOpenClawSender(Path(directory) / "fake-send.jsonl")
                observed = []

                def send(message):
                    # The normal processor must already have committed both rows.
                    # Capture evidence here; assert it outside the processor, which
                    # would convert a sender assertion into a transport failure.
                    observed.append((message, show()))
                    return fake(message)

                adapter = SpineTickerdWorkAdapter(
                    worker,
                    runtime_mode="active",
                    processor=OpenClawNotificationProcessor(sender=send),
                    activation=activation,
                    task_completion=TaskCompletionHorizon(),
                    materialization_horizon_seconds=22 * 60,
                    scheduler_actor_subject_id="owner",
                )
                adapter.read_mode()

                def envelope():
                    instant = datetime.fromisoformat(current)
                    return replace(cycle_envelope(), runtime_mode=RuntimeMode.ACTIVE, scheduled_tick_ts=instant, actual_start_ts=instant)

                self.assertTrue(adapter.reconcile(envelope(), max_batches=1).ok)
                planned = show()
                slots = [SLOT, "2030-06-15T18:30:00Z", "2030-06-15T18:40:00Z"]
                self.assertEqual([w["eligible_at_utc"] for w in planned["work_instances"]], slots)
                self.assertEqual(planned["side_effect_attempts_count"], "0")
                interval = activation.current
                self.assertIsNotNone(interval)
                for number, tick in enumerate(("2030-06-15T18:20:10Z", "2030-06-15T18:30:10Z"), 1):
                    current = tick
                    selected = adapter.list_work_items(envelope(), limit=5)
                    self.assertEqual(len(selected), 1)
                    adapter.process_work_item(selected[0], envelope(), side_effects_allowed=True)
                    self.assertIs(activation.current, interval)
                    self.assertEqual(len(observed), number)
                    message, seen = observed[-1]
                    self.assertEqual(message.target_ref, "offline-release-sink")
                    self.assertEqual(message.body_text, "Reminder: Unpack the books")
                    (attempt,) = [a for a in seen["side_effect_attempts"] if a["attempt_id"] == message.attempt_id]
                    self.assertEqual(attempt["attempt_status"], "started")
                    self.assertEqual(attempt["work_instance_id"], planned["work_instances"][number - 1]["work_instance_id"])
                    evidence = attempt["notification_rendering"]
                    self.assertEqual((evidence["rendering_contract"], evidence["body_text"]), (CONTRACT, message.body_text))
                    delivered = show()["side_effect_attempts"]
                    self.assertEqual(len(delivered), number)
                    self.assertTrue(all(a["attempt_status"] == "succeeded" for a in delivered))
                    (sent,) = [a for a in delivered if a["attempt_id"] == message.attempt_id]
                    self.assertEqual(sent["notification_rendering"], evidence)
                self.assertEqual(len({a["attempt_id"] for a in delivered}), 2)
                self.assertEqual(len({a["work_instance_id"] for a in delivered}), 2)
                rows = worker.execute("SELECT notification_intent_id,notification_opportunity_id FROM work_instances").fetchall()
                self.assertEqual(len({r[0] for r in rows}), 1)
                self.assertEqual(len({r[1] for r in rows}), 3)
                cli(
                    "task.complete",
                    {
                        "command_id": "tc3-complete",
                        "actor_subject_id": "owner",
                        "item_id": item_id,
                        "target_version": seen["item"]["current_version"],
                        "completed_at_utc": current,
                    },
                )
                current = "2030-06-15T18:40:02Z"
                self.assertFalse(adapter.list_work_items(envelope(), limit=5))
                self.assertTrue(adapter.reconcile(envelope(), max_batches=1).ok)
                self.assertFalse(adapter.list_work_items(envelope(), limit=5))
                final = show()
                self.assertEqual([w["status"] for w in final["work_instances"]], ["succeeded", "succeeded", "cancelled"])
                self.assertEqual(final["side_effect_attempts"], delivered)
                self.assertEqual(len(fake.sends_path.read_text().splitlines()), 2)

    def test_worker_before_public_activation_using_private_authoring(self):
        for timed in (False, True):
            with self.subTest(timed=timed):
                self.exercise(timed=timed, public=False)

    def test_trusted_local_cli_to_supervised_adapter_and_back(self):
        for timed in (False, True):
            with self.subTest(timed=timed):
                self.exercise(timed=timed, public=True)


def verify_installed_tc3_migration(case, runtime, work, env):
    """Use the non-editable wheel prepared by the shared release smoke."""
    # The existing base smoke installs Spine without dependencies deliberately.
    # Provision just jsonschema's already-installed distributions offline, from
    # their recorded files (same Python ABI). No checkout or other site-packages
    # is placed on PYTHONPATH, and no experimental runtime is fetched.
    purelib = Path(
        subprocess.check_output(
            [str(runtime / "bin/python"), "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
            cwd=work,
            env=env,
            text=True,
        ).strip()
    )
    case.assertTrue(purelib.resolve().is_relative_to(runtime.resolve()))
    dependencies = ["attrs", "jsonschema", "jsonschema-specifications", "rpds-py", "referencing"]
    if sys.version_info < (3, 13):
        dependencies.append("typing-extensions")
    for package in dependencies:
        dist = distribution(package)
        case.assertTrue(dist.files)
        for file in dist.files:
            path = Path(file)
            if path.is_absolute() or ".." in path.parts or "__pycache__" in path.parts:
                continue  # entrypoint scripts and caches are not needed
            destination = purelib / path
            destination.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(dist.locate_file(file), destination)
    path = work / "task-completion-predecessor.sqlite"
    with closing(connect(path)) as predecessor:
        with patch("spine.ledger.sqlite.IMPLEMENTED_LEDGER_SCHEMA_VERSION", 21):
            initialize_schema(predecessor)
        ctx = CommandContext(ledger=predecessor)
        stamp = "2030-06-15T18:00:00Z"
        subject = handle(
            "subject.upsert",
            {
                "command_id": "tc3-seed-subject",
                "actor_subject_id": "owner",
                "subject_id": "owner",
                "subject_kind": "person",
                "display_name": "Owner",
                "updated_at_utc": stamp,
            },
            ctx,
        )
        case.assertTrue(subject["ok"], subject)
        task = handle(
            "task.create",
            {
                "command_id": "tc3-seed-task",
                "actor_subject_id": "owner",
                "title": "Predecessor task",
                "created_at_utc": stamp,
            },
            ctx,
        )
        case.assertTrue(task["ok"], task)
        instance = read_ledger_instance_id(predecessor)

    def run(program, *args, request=None):
        result = subprocess.run(
            [str(runtime / "bin" / program), "--db", str(path), *args],
            input=None if request is None else json.dumps(request),
            cwd=work,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        case.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)

    migration = run("spine-ledger-migrate")
    case.assertEqual((migration["before_version"], migration["applied_versions"], migration["after_version"]), (21, [22, 23, 24, 25, 26], 26))
    case.assertTrue(migration["verified"])
    case.assertFalse(migration["initialized"])
    deep = run("spine-ledger-migrate", "--verify-only")
    case.assertEqual((deep["schema_version"], deep["integrity_check"], deep["foreign_key_errors"]), (26, "ok", 0))
    case.assertTrue(deep["ledger_invariants_ok"])
    shown = run(
        "spine-command",
        "--input",
        "-",
        "schedule",
        "show",
        request={
            "contract_version": "spine.schedule-show.v2",
            "item_id": task["item_id"],
        },
    )
    case.assertTrue(shown["ok"], shown)
    case.assertEqual((shown["item"]["current_common"]["title"], shown["scheduled_times"]), ("Predecessor task", []))
    case.assertEqual((shown["work_instances_count"], shown["side_effect_attempts_count"]), ("0", "0"))
    with closing(connect(path)) as after:
        case.assertEqual(read_ledger_instance_id(after), instance)

    def cli(command, request):
        result = run("spine-command", "--input", "-", *command.split("."), request=request)
        if command in SELECTORS and request.get("contract_version") == SELECTORS[command]:
            response_validator(command).validate(result)
        return result

    bootstrap_route(cli)
    made = cli("schedule.create", create_request(timed=False))
    case.assertTrue(made["ok"], made)
    view = cli("schedule.show", {"contract_version": "spine.schedule-show.v3", "item_id": made["item_id"]})
    case.assertEqual((view["scheduled_times"], view["work_instances_count"], view["side_effect_attempts_count"]), ([], "0", "0"))
    case.assertEqual(view["notification_policies"][0]["schedule"]["kind"], "repeat_while_open")

    def fixture(name, **changes):
        req = json.loads((FIXTURES / (name + ".json")).read_text())["request"] | changes
        if "command_id" in req:
            req["command_id"] = "wheel-" + name
        return req

    # Reach every new request selector through the installed entrypoint, not
    # just through Python calls or by checking its advertised version strings.
    opportunities = cli("notification.opportunities", fixture("opportunities", item_id=made["item_id"]))
    case.assertEqual(opportunities["response_contract"], "spine.notification-opportunities.v2")
    case.assertEqual([o["eligible_at_utc"] for o in opportunities["opportunities"]], ["2030-06-15T18:40:00Z"])
    materialized = cli("notification_work.materialize", fixture("materialize", item_id=made["item_id"], actor_subject_id="owner"))
    case.assertEqual(materialized["response_contract"], "spine.notification-work-materialize.v2")
    timed = cli("schedule.create", create_request(timed=True) | {"command_id": "tc3-timed-create"})
    moved = cli("schedule.update", fixture("update_due_bounded", item_id=timed["item_id"], actor_subject_id="owner"))
    case.assertEqual(moved["response_contract"], "spine.schedule-update-response.v5")
    initial = cli(
        "reminder.create",
        fixture(
            "direct_create",
            item_id=task["item_id"],
            actor_subject_id="owner",
            recipient_subject_id="owner",
            delivery_target_id="offline-route",
            channel="whatsapp",
        ),
    )
    prior = initial
    for command in ("edit", "disable"):
        req = fixture(
            "direct_" + command,
            item_id=task["item_id"],
            actor_subject_id="owner",
            target_version=prior["current_version"],
            notification_policy_id=prior["notification_policy_id"],
            notification_intent_id=prior["notification_intent_id"],
        )
        prior = cli("reminder." + command, req)
        case.assertEqual(prior["response_contract"], "spine.notification-schedule-authoring-response.v3")
        case.assertEqual(prior["notification_intent_id"], initial["notification_intent_id"])
