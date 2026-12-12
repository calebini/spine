"""Private timezone key loading, domain separation, guard binding and rotation."""

import json
import os
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from spine import timezones
from spine.commands.subject_timezone_keys import CONTRACT, load_config, preview_guard, read_private_object
from spine.commands.subject_timezones import show, update
from spine.core.errors import SpineValidationError
from spine.ledger import connect, initialize_schema
from spine.ledger.identity import read_ledger_instance_id
from spine.services.subject_timezone_resolution import Resolution
from tests.test_subject_timezone_management import END, FIXTURES, SELF, START, VERSION, body, period
from tests.test_subject_timezone_migration import people

LEDGER = "ledger_instance_" + "1" * 64
OTHER = "ledger_instance_" + "2" * 64
CONFIG = {
    "contract_version": CONTRACT,
    "ledger_instance_id": LEDGER,
    "key_id": "test-key",
    "key_generation": "g1",
    "secret_hex": "ab" * 32,
}
INITIATOR = {"actor_subject_id": "traveller", "account_id": "operator-account"}
INTENT = {"command_id": "new-appointment", "item": {"title": "Dentist"}}
RESOLUTION = Resolution(
    revision=5,
    resolved={"timezone": "Europe/Paris", "timezone_database_version": "2026c", "utc_instant": "2026-12-01T08:00:00Z"},
    target_period=("private-target", 2),
    reference_conversion={"timezone": "America/Toronto", "timezone_database_version": "2026c", "utc_instant": "2026-11-30T06:00:00Z"},
    reference_period=("private-reference", 1),
)


def guard(keys, **overrides):
    kwargs = dict(ledger_id=keys.ledger_instance_id, initiator=INITIATOR, intent=INTENT, resolution=RESOLUTION)
    return preview_guard(keys, **{**kwargs, **overrides})


class SubjectTimezoneKeyTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "timezone.json"

    def install(self, **overrides):
        replacement = self.path.with_suffix(".new")
        replacement.write_text(json.dumps({**CONFIG, **overrides}), encoding="utf-8")
        replacement.chmod(0o600)
        replacement.replace(self.path)

    def rejected(self):
        with self.assertRaises(SpineValidationError) as caught:
            load_config(str(self.path), LEDGER)
        self.assertEqual(caught.exception.code, "environment_failure:subject_timezone_keys")
        self.assertNotIn(str(self.path), str(caught.exception))
        self.assertNotIn(CONFIG["secret_hex"], str(caught.exception))

    def test_require_exact_bounded_private_file_without_symlinks_or_fallback(self):
        self.rejected()
        self.install()
        self.path.chmod(0o644)
        self.rejected()
        self.path.chmod(0o400)
        self.assertNotIn(CONFIG["secret_hex"], repr(load_config(str(self.path), LEDGER)))
        target = self.path.with_suffix(".target")
        self.path.rename(target)
        self.path.symlink_to(target)
        self.rejected()
        self.path.unlink()
        os.mkfifo(self.path, 0o600)
        self.rejected()
        self.install()
        text = self.path.read_text(encoding="utf-8")
        for raw in (text + " " * 8192, '{"key_id":"other",' + text[1:], "[]", "not-json"):
            self.path.write_text(raw, encoding="utf-8")
            self.rejected()
        for bad in (
            {"contract_version": "spine.people-cursor-config.v1"},
            {"ledger_instance_id": OTHER},
            {"extra": True},
            {"key_generation": 1},
            {"key_id": "x\n"},
            {"secret_hex": "af" * 31},
            {"secret_hex": "af" * 65},
            {"secret_hex": "AF" * 32},
        ):
            self.install(**bad)
            self.rejected()

    def test_private_object_reader_accepts_separate_schemas_but_never_ambiguous_json(self):
        self.install()
        self.path.write_bytes(b'{"principal": "operator"}')
        self.assertEqual(read_private_object(str(self.path)), {"principal": "operator"})
        self.rejected()
        for bad in (b'{"nested":{"actor":"a","actor":"b"}}', b'{"value":NaN}', b'{"value":"\xff"}', b"[]"):
            self.path.write_bytes(bad)
            with self.assertRaisesRegex(SpineValidationError, "^environment_failure:subject_timezone_config:"):
                read_private_object(str(self.path))

    def test_only_the_same_scope_and_resolver_selection_can_recreate_the_guard(self):
        self.install()
        keys = load_config(str(self.path), LEDGER)
        token = guard(keys)
        self.assertRegex(token, r"^tzp1\.[a-f0-9]{64}$")
        self.assertNotIn(keys.secret, keys.cursor_key)
        self.assertEqual(token, guard(keys, intent={"preview_guard": token, **dict(reversed(INTENT.items()))}))
        self.assertNotEqual(token, guard(keys, intent={**INTENT, "item": {"title": "Changed"}}))
        self.assertNotEqual(token, guard(keys, initiator={**INITIATOR, "account_id": "other"}))
        with self.assertRaisesRegex(SpineValidationError, "^environment_failure:subject_timezone_keys:"):
            guard(keys, ledger_id=OTHER)
        self.assertNotEqual(token, guard(replace(keys, ledger_instance_id=OTHER)))
        for facts in (
            {"revision": 6},
            {"target_period": ("private-target", 4)},
            {"target_period": None},
            {"reference_period": ("other", 1)},
            {"reference_conversion": None},
            {"resolved": {**RESOLUTION.resolved, "timezone_database_version": "2026e"}},
        ):
            self.assertNotEqual(token, guard(keys, resolution=replace(RESOLUTION, **facts)))

    def test_rotation_invalidates_guards_and_existing_management_cursors(self):
        db = self.enterContext(closing(connect()))
        initialize_schema(db)
        people(db)
        db.commit()
        self.enterContext(patch.object(timezones, "TZPATH", (str(FIXTURES),)))
        for index in (0, 1):
            update(db, body(f"create-{index}", index, period(f"trip-{index}", index, index + 1)), access=SELF)
        ledger = read_ledger_instance_id(db)
        self.install(ledger_instance_id=ledger)
        keys = load_config(str(self.path), ledger)
        token = guard(keys)
        query = {"contract_version": VERSION, "subject_id": "traveller", "start_utc": START, "end_utc": END, "limit": 1}
        query["cursor"] = show(db, query, access=SELF, cursor_key=keys.cursor_key)["next_cursor"]
        second = show(db, query, access=SELF, cursor_key=load_config(str(self.path), ledger).cursor_key)
        self.assertEqual(second["periods"][0]["period_id"], "trip-1")
        for change in ({"key_generation": "g2"}, {"key_id": "next"}, {"secret_hex": CONFIG["secret_hex"] + "00"}):
            self.install(ledger_instance_id=ledger, **change)
            rotated = load_config(str(self.path), ledger)
            self.assertNotEqual(token, guard(rotated))
            with self.assertRaisesRegex(SpineValidationError, "^stale_cursor:"):
                show(db, query, access=SELF, cursor_key=rotated.cursor_key)
