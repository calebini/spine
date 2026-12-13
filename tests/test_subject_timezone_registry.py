"""TZ3 trusted-local capabilities, preflight failure and predecessor isolation."""

import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from spine import IMPLEMENTED_CONTRACT_VERSIONS
from spine.commands.cli import main
from spine.commands.registry import (
    COMMAND_RUNTIME_CONTRACT_REGISTRY,
    SUBJECT_TIMEZONE_COMMANDS,
    WORKER_REQUIRED_CONTRACT_VERSIONS,
    WRITE_COMMANDS,
    frozen_web_required_contract_versions,
    missing_runtime_contract_versions,
)
from spine.web.contracts import registry

FAMILY = "spine.subject-timezones.v1"
ACCESS = "spine.subject-timezone-access.v1"
KEYS = "spine.subject-timezone-keys.v1"
PROVISIONING = "spine.trusted-web-provisioning.v4"
CREATE = {
    FAMILY,
    ACCESS,
    KEYS,
    "spine.schedule-create.v6",
    "spine.schedule-create-response.v6",
    "spine.schedule-create-receipt.v6",
    "spine.subject-timezone-resolution-evidence.v1",
}
TZ3 = CREATE | {PROVISIONING}
PINS = {
    "subject_timezone.show": {FAMILY, ACCESS, KEYS},
    "subject_timezone.update": {FAMILY, ACCESS},
    "subject_timezone.resolve": CREATE,
    "subject_timezone.display": {FAMILY, ACCESS},
    "schedule.create": CREATE,
    "web_access.plan": {FAMILY, ACCESS, PROVISIONING},
    "web_access.apply": {FAMILY, ACCESS, PROVISIONING},
}


class SubjectTimezoneRegistryTests(unittest.TestCase):
    def test_timezone_prerequisites_are_local_and_do_not_change_worker_or_http_pins(self):
        self.assertEqual(SUBJECT_TIMEZONE_COMMANDS, {name for name in PINS if name.startswith("subject_timezone.")})
        self.assertEqual(SUBJECT_TIMEZONE_COMMANDS & WRITE_COMMANDS, {"subject_timezone.update"})
        self.assertTrue(TZ3 <= IMPLEMENTED_CONTRACT_VERSIONS)
        for name, entry in COMMAND_RUNTIME_CONTRACT_REGISTRY.items():
            with self.subTest(command=name):
                self.assertEqual(TZ3.intersection(entry.required_contract_versions), PINS.get(name, set()))
        self.assertEqual(
            COMMAND_RUNTIME_CONTRACT_REGISTRY["subject_timezone.resolve"].required_contract_versions,
            COMMAND_RUNTIME_CONTRACT_REGISTRY["schedule.create"].required_contract_versions,
        )
        self.assertTrue(TZ3.isdisjoint(WORKER_REQUIRED_CONTRACT_VERSIONS))
        web, _ = registry()
        self.assertTrue(SUBJECT_TIMEZONE_COMMANDS.isdisjoint(web))
        self.assertTrue(TZ3.isdisjoint(frozen_web_required_contract_versions("schedule.create")))

    def test_missing_local_versions_fail_before_opening_a_ledger(self):
        versions = (IMPLEMENTED_CONTRACT_VERSIONS - TZ3) | {"spine.subject-timezones.v2", "spine.schedule-create.v7"}
        with patch("spine.commands.registry.IMPLEMENTED_CONTRACT_VERSIONS", versions):
            for name, missing in PINS.items():
                with self.subTest(command=name):
                    self.assertEqual(missing_runtime_contract_versions(name), tuple(sorted(missing)))
                    result = StringIO()
                    with redirect_stdout(result):
                        code = main(["--db", "/definitely/not/a/ledger.sqlite", *name.split(".")])
                    error = json.loads(result.getvalue())["error"]
                    self.assertEqual(code, 7)
                    self.assertEqual((error["code"], error["field"]), ("environment_failure", "runtime_contracts"))
                    self.assertIn(", ".join(sorted(missing)), error["message"])
