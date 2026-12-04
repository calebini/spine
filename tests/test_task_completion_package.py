"""Verify the runtime validators select the ratified local schema fragments."""

import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from spine.commands import task_completion_contracts as package
from spine.core.errors import SpineValidationError

ROOT = Path(__file__).resolve().parents[1]
PACKED = ROOT / "src/spine/contracts/task_completion"
MANIFEST = ROOT / "contracts/task-completion-reminder-fixture-manifest.json"


class TaskCompletionPackageTests(unittest.TestCase):
    def test_exact_offline_closure_and_individual_public_fragments(self):
        run = subprocess.run(
            [sys.executable, str(ROOT / "scripts/sync_task_completion_contracts.py"), "--check"], capture_output=True, text=True, timeout=30
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), package.PINS_SHA256)
        self.assertEqual(hashlib.sha256((PACKED / "pins.v1.json").read_bytes()).hexdigest(), package.PINS_SHA256)
        source = json.loads(MANIFEST.read_bytes())
        web = json.loads((ROOT / "contracts/spine.trusted-web-command-registry.v1.json").read_bytes())
        pins = json.loads((PACKED / "pins.v1.json").read_bytes())
        self.assertEqual(set(source["commands"]), set(pins["commands"]))
        for case in source["wire_fixtures"]:
            value = json.loads((ROOT / source["fixture_root"] / case["file"]).read_bytes())
            command = value.get("command")
            if command not in pins["commands"]:
                continue
            with self.subTest(fixture=case["file"]):
                if case["schema"] == "requests.schema.json":
                    if case["valid"]:
                        package.validate_request(command, value["request"])
                    else:
                        with self.assertRaises(SpineValidationError):
                            package.validate_request(command, value["request"])
                elif case["schema"] == "responses.schema.json" and value.get("ok"):
                    self.assertEqual(package.response_validator(command).is_valid(value), case["valid"])
        for row in web["commands"]:
            if row["command"] in pins["commands"]:
                self.assertNotEqual(
                    row["request_contract_version"],
                    {
                        "schedule.create": "spine.schedule-create.v5",
                        "schedule.show": "spine.schedule-show.v3",
                        "schedule.update": "spine.schedule-update.v5",
                        "notification.opportunities": "spine.notification-opportunities.v2",
                        "notification_work.materialize": "spine.notification-work-materialize.v2",
                    }.get(row["command"], "spine.notification-schedule-authoring.v3"),
                )

    def test_digest_mismatch_and_invalid_calendar_fail_closed(self):
        package._validators.cache_clear()
        self.addCleanup(package._validators.cache_clear)
        with (
            patch.object(package, "PINS_SHA256", "0" * 64),
            self.assertRaisesRegex(SpineValidationError, "environment_failure:runtime_contracts"),
        ):
            package.validate_request("schedule.show", {})
        request = json.loads((ROOT / json.loads(MANIFEST.read_bytes())["fixture_root"] / "direct_create.json").read_bytes())["request"]
        request["notification"]["schedule"]["start_at_utc"] = "2030-02-31T12:00:00Z"
        with self.assertRaisesRegex(SpineValidationError, "invalid_request:notification"):
            package.validate_request("reminder.create", request)
