"""The CLI accepts timezone authority only from ledger-bound, private adapter configuration."""

import json
import os
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from spine import timezones
from spine.commands.cli import main
from spine.commands.subject_timezone_admission import ACCESS
from spine.commands.subject_timezone_keys import CONTRACT
from spine.ledger import connect
from spine.ledger.identity import read_ledger_instance_id
from tests import test_schedule_create_command as schedules
from tests.facet_storage_support import all_rows
from tests.test_subject_timezone_management import ADMIN, FIXTURES, HOME, VERSION, body
from tests.test_subject_timezone_migration import people
from tests.test_subject_timezone_provisioning import OPERATOR, WIRE

ACCESS_ENV = "SPINE_SUBJECT_TIMEZONE_ACCESS_CONFIG"
KEY_ENV = "SPINE_SUBJECT_TIMEZONE_KEY_CONFIG"


class SubjectTimezoneCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = schedules.ScheduleCreateCommandTests()
        cls.fixture.setUp()
        cls.addClassCleanup(cls.fixture.tearDown)
        people(cls.fixture.connection)
        cls.fixture.connection.commit()
        cls.ledger = read_ledger_instance_id(cls.fixture.connection)

    def setUp(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(FIXTURES),)))
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = directory / "test.sqlite"
        with closing(connect(self.path)) as db:
            self.fixture.connection.backup(db)
        self.access = directory / "access.json"
        self.keys = directory / "keys.json"
        self.authority()
        self.keys.write_text(
            json.dumps(
                {
                    "contract_version": CONTRACT,
                    "key_id": "test-key",
                    "key_generation": "g1",
                    "ledger_instance_id": self.ledger,
                    "secret_hex": "01" * 32,
                }
            )
        )
        self.keys.chmod(0o600)
        self.update = body("timezone-home", 0, HOME, access=ADMIN)
        self.range = {**WIRE["range"]["body"], "subject_id": "traveller"}

    def authority(self, **overrides):
        self.access.write_text(
            json.dumps(
                {
                    "contract_version": ACCESS,
                    "ledger_instance_id": self.ledger,
                    "actor_subject_id": "owner",
                    "mode": "trusted_operator",
                    **overrides,
                }
            )
        )
        self.access.chmod(0o600)

    def cli(self, command, request, *flags, error=None, status=None):
        output = StringIO()
        text = request if isinstance(request, str) else json.dumps(request)
        env = {ACCESS_ENV: str(self.access), KEY_ENV: str(self.keys)}
        with patch.dict(os.environ, env), patch("sys.stdin", StringIO(text)), redirect_stdout(output):
            code = main(["--db", str(self.path), *flags, *command.split(".")])
        result = json.loads(output.getvalue())
        self.assertEqual(result["command"], command)
        self.assertEqual(result["ok"], error is None, result)
        if error is not None:
            self.assertEqual(result["error"]["code"], error, result)
            self.assertNotEqual(code, 0)
        if status is not None or not error:
            self.assertEqual(code, status or 0, result)
        self.assertNotIn(str(self.access), output.getvalue())
        self.assertNotIn("01" * 32, output.getvalue())
        return result

    def snapshot(self):
        with closing(connect(self.path)) as db:
            return all_rows(db)

    def create(self):
        event = self.fixture.event_request()
        event["contract_version"] = "spine.schedule-create.v6"
        event["scheduled_time"] = {
            "time_basis": "subject_local",
            "subject_id": "traveller",
            "expression": {"kind": "date", "local_date": "2026-12-15", "local_time": "09:00:00"},
            "timezone_database_version": {"kind": "system_current"},
        }
        event["materialization"] = {"mode": "none"}
        return event

    def test_explicit_self_and_operator_cannot_be_forged_in_request_or_command_line(self):
        before = self.snapshot()
        self.access.unlink()
        self.cli("subject_timezone.update", self.update, error="access_denied", status=4)
        self.authority(ledger_instance_id="ledger_instance_" + "f" * 64)
        self.cli("subject_timezone.update", self.update, error="access_denied", status=4)
        self.authority(mode="self")
        for request in (self.update, {**self.update, "actor_subject_id": "traveller"}):
            self.cli("subject_timezone.update", request, error="access_denied", status=4)
        self.authority()
        self.cli("subject_timezone.update", self.update, "--openclaw-whatsapp", error="access_denied", status=4)
        self.cli("subject_timezone.update", self.update, "--dry-run", error="invalid_request", status=2)
        forged = {**self.update, "subject_timezone_admission": {"mode": "trusted_operator"}}
        self.cli("subject_timezone.update", forged, error="invalid_request", status=2)
        self.assertEqual(self.snapshot(), before)
        self.authority(actor_subject_id="traveller", mode="self")
        self.cli("subject_timezone.update", body("self-home", 0, HOME))
        page = self.cli("subject_timezone.show", self.range)
        self.assertEqual(page["home_timezone"], "Europe/Paris")
        self.keys.chmod(0o644)
        self.cli("subject_timezone.show", self.range, error="environment_failure", status=7)

    def test_reject_unsafe_json_before_open_and_preserve_legacy_lane(self):
        with patch("spine.commands.cli._open_ledger", side_effect=AssertionError("unexpected ledger access")):
            self.cli("subject_timezone.show", '{"limit":1,"limit":2}', error="invalid_request")
            self.cli("subject_timezone.show", '{"limit":NaN}', error="invalid_request")
            self.cli("subject_timezone.show", '{"limit":1e9999}', error="invalid_request")
            self.cli("subject_timezone.show", '{"subject_id":"\\ud800"}', error="invalid_request")
            self.cli("subject_timezone.show", " " * (1024 * 1024 + 1), error="environment_failure")
        self.access.unlink()
        self.keys.unlink()
        self.cli("schedule.create", self.fixture.event_request())
        self.cli("schedule.create", self.create(), error="access_denied", status=4)

    def test_v4_provisioning_operator_only_and_no_dry_run_apply(self):
        template = WIRE["grant_plan"]["body"]
        grant = {**template["grants"][0], "resource_id": "traveller", "grantee": {"owner_kind": "subject", "owner_subject_id": "delegate"}}
        request = {**template, "expected_access_epoch": "0", "operators": [{**OPERATOR, "subject_id": "owner"}], "grants": [grant]}
        before = self.snapshot()
        self.authority(mode="self")
        self.cli("web_access.plan", request, error="access_denied", status=4)
        self.authority()
        plan = self.cli("web_access.plan", request)
        self.assertTrue(plan["can_apply"])
        apply = {**WIRE["apply"]["body"], "actor_subject_id": "owner", "expected_access_epoch": "0", "plan": plan}
        self.cli("web_access.apply", apply, "--openclaw-whatsapp", error="access_denied", status=4)
        self.cli("web_access.apply", apply, "--dry-run", error="invalid_request", status=2)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.cli("web_access.apply", apply)["access_epoch"], "1")
        self.assertTrue(self.cli("web_access.apply", apply)["replayed"])
        self.authority(actor_subject_id="delegate", mode="self")
        self.cli("subject_timezone.show", self.range, error="access_denied", status=4)

    def test_predecessor_web_provisioning_does_not_consult_timezone_configuration(self):
        self.access.unlink()
        self.keys.unlink()
        before = self.snapshot()
        for version in ("v1", "v2", "v3"):
            request = {
                "contract_version": "spine.trusted-web-provisioning." + version,
                "ledger_id": "test",
                "expected_access_epoch": "0",
                "operators": [{**OPERATOR, "subject_id": "owner"}],
            }
            if version == "v3":
                request["realm_id"] = "realm"
            with self.subTest(version=version):
                result = self.cli("web_access.plan", request)
                self.assertEqual(result["contract_version"], request["contract_version"])
                self.assertTrue(result["can_apply"])
        self.assertEqual(self.snapshot(), before)

    def test_owned_guard_covers_owner_and_preserves_receipt(self):
        from spine.ledger.migrate import verify_schema

        self.cli("subject_timezone.update", self.update)
        config = self.path.with_suffix(".owners")
        scopes = [{"owner_kind": "subject", "owner_subject_id": sid} for sid in ("owner", "traveller")]
        config.write_text(json.dumps({"contract_version": "spine.schedule-owner-access.v1",
            "ledger_instance_id": self.ledger, "actor_subject_id": "owner", "allowed_owner_scopes": scopes}))
        config.chmod(0o600)
        self.enterContext(patch.dict(os.environ, SPINE_SCHEDULE_OWNER_ACCESS_CONFIG=str(config)))
        envelope = {"contract_version": "spine.schedule-owner-resolve.v1", "owner_scope": scopes[0], "request": self.create()}
        preview = self.cli("subject_timezone.resolve", envelope)
        envelope["contract_version"] = "spine.owned-schedule-create.v1"
        envelope["request"]["preview_guard"] = preview["preview_guard"]
        before = self.snapshot()
        self.cli("schedule.create", {**envelope, "owner_scope": scopes[1]}, error="stale_preview")
        self.cli("schedule.create", envelope, "--dry-run")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.cli("schedule.create", envelope)["owner_scope"], scopes[0])
        self.assertEqual(self.cli("schedule.create", envelope)["result"]["effect"], "schedule_create_replay")
        self.cli("schedule.create", {**envelope, "owner_scope": scopes[1]}, error="command_id_conflict")
        with closing(connect(self.path)) as db:
            verify_schema(db)

    def test_resolve_dry_run_guarded_create_and_display_via_cli(self):
        self.cli("subject_timezone.update", self.update)
        event = self.create()
        before = self.snapshot()
        self.cli("schedule.create", event, "--compact", error="invalid_request", status=2)
        self.cli("schedule.create", event, "--openclaw-whatsapp", error="access_denied", status=4)
        preview = self.cli("subject_timezone.resolve", {"contract_version": VERSION, "proposed_create": event})
        self.assertEqual(preview["resolved"]["utc_instant"], "2026-12-15T08:00:00Z")
        hypothetical = self.cli("schedule.create", event, "--dry-run")
        self.assertTrue(hypothetical["dry_run"])
        self.assertNotIn("preview_guard", hypothetical)
        self.assertEqual(self.snapshot(), before)
        guarded = {**event, "preview_guard": preview["preview_guard"]}
        result = self.cli("schedule.create", guarded)
        self.assertEqual(result["item_id"], hypothetical["item_id"])
        self.assertNotIn("preview_guard", result)
        request = {**WIRE["display"]["body"], "item_id": result["item_id"], "subject_id": "traveller"}
        self.assertEqual(self.cli("subject_timezone.display", request)["display"], preview["resolved"])
        self.keys.unlink()
        self.assertEqual(self.cli("schedule.create", guarded)["item_id"], result["item_id"])
