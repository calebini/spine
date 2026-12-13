"""End-to-end subject-local scheduling on disposable, populated ledgers."""

import unittest
from dataclasses import replace
from unittest.mock import patch

from spine import timezones
from spine.commands import handle
from spine.commands import subject_timezone_schedule as schedule
from spine.commands.subject_timezone_admission import Admission
from spine.commands.subject_timezone_keys import TimezoneKeys
from spine.commands.subject_timezones import update
from spine.core.errors import SpineValidationError
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.migrate import verify_schema
from tests import test_schedule_create_command as schedules
from tests.facet_storage_support import all_rows
from tests.test_subject_timezone_management import ADMIN, FIXTURES, HOME, KEY, SELF, VERSION, body, period
from tests.test_subject_timezone_migration import people


class TimezoneCreateTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(FIXTURES),)))
        self.fixture = schedules.ScheduleCreateCommandTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.db = self.fixture.connection
        with self.db:
            people(self.db)
        update(self.db, body("pref", 0, HOME), access=SELF)
        ledger = read_ledger_instance_id(self.db)
        self.caller = Admission(ledger, ADMIN, keys=TimezoneKeys("local", "1", ledger, KEY))
        self.event = self.local(self.fixture.event_request())

    @staticmethod
    def local(request):
        request["contract_version"] = "spine.schedule-create.v6"
        basis = request["scheduled_time"]
        basis["expression"] = {"kind": "date", "local_date": basis.pop("local_date"), "local_time": basis.pop("local_time")}
        del basis["timezone"]
        basis.update(time_basis="subject_local", subject_id="traveller")
        return request

    def trip(self):
        change = period("visit", "2026-08-13T00:00:00Z", "2026-08-18T00:00:00Z")
        update(self.db, body("trip", 1, change), access=SELF)

    def invoke(self, request, *, preview=False, dry=False, caller=None, error=None):
        context = replace(self.fixture.context, subject_timezone_admission=caller or self.caller, dry_run=dry)
        before = all_rows(self.db) if preview or dry or error else None
        if preview:
            result = handle("subject_timezone.resolve", {"contract_version": VERSION, "proposed_create": request}, context)
        else:
            result = handle("schedule.create", request, context)
        if before is not None:
            self.assertEqual(before, all_rows(self.db))
        if error:
            self.assertEqual(result.get("error", {}).get("code"), error, result)
        else:
            self.assertTrue(result["ok"], result)
        return result

    def guarded(self):
        return {**self.event, "preview_guard": self.invoke(self.event, preview=True)["preview_guard"]}

    def test_preview_guard_pins_intent_generation_and_preference_but_dry_run_does_not(self):
        request = self.guarded()
        self.assertEqual(self.invoke(request, dry=True)["scheduled_time"]["utc_instant"], "2026-08-14T08:00:00Z")
        self.invoke({**request, "item": {**request["item"], "title": "Changed"}}, error="stale_preview")
        new_keys = replace(self.caller.keys, key_generation="2")
        self.invoke(request, caller=replace(self.caller, keys=new_keys), error="stale_preview")
        self.trip()
        self.invoke(request, error="stale_preview")
        result = self.invoke(self.event)
        self.assertEqual(result["scheduled_time"]["utc_instant"], "2026-08-14T14:00:00Z")
        self.assertEqual(result["materialization"]["work_instance_count"], "6")
        verify_schema(self.db)

    def test_relative_request_records_both_legs_and_does_not_disclose_the_trip(self):
        self.trip()
        self.event["scheduled_time"]["expression"] = {
            "kind": "relative_day",
            "day": "tomorrow",
            "reference_utc": "2026-08-12T23:00:00Z",
            "local_time": "10:00:00",
        }
        request = self.guarded()
        result = self.invoke(request)
        self.assertEqual(result["scheduled_time"]["utc_instant"], "2026-08-14T14:00:00Z")
        self.assertNotIn("visit", str(result))
        row = self.db.execute("SELECT reference_period_id, target_period_id FROM subject_timezone_resolutions").fetchone()
        self.assertEqual(tuple(row), (None, "visit"))
        verify_schema(self.db)

    def test_sql_budget_is_installed_and_restored_even_on_interrupt(self):
        def long_query(db, basis):
            progress.return_value = 1
            db.execute("SELECT COUNT(*) FROM sqlite_schema a CROSS JOIN sqlite_schema b").fetchone()
            self.fail("long statement escaped its limit")

        self.db.execute("PRAGMA busy_timeout=3456")
        progress = self.enterContext(patch.object(schedule.PeopleBudget, "progress"))
        for preview in (True, False):
            progress.return_value = 0
            with patch.object(schedule, "resolve_basis", side_effect=long_query) as conversion:
                self.invoke(self.event, preview=preview, error="environment_failure")
                conversion.assert_called_once()
            self.assertEqual(self.db.execute("PRAGMA busy_timeout").fetchone()[0], 3456)
            self.assertGreater(self.db.execute("SELECT COUNT(*) FROM sqlite_schema WHERE name IS NOT NULL").fetchone()[0], 0)

    def test_recurring_task_keeps_seed_and_roles_when_preferences_change(self):
        request = self.local(self.fixture.task_request())
        del request["item"]["task_detail"]["subject_roles"]
        request["people"] = {"assignees": ["owner"]}
        result = self.invoke(request)
        self.assertIn("recurrence", result)
        self.assertEqual(result["scheduled_time"]["timezone"], "Europe/Paris")
        before = all_rows(self.db)
        self.trip()
        replay = self.invoke(request)
        self.assertEqual(replay["recurrence"], result["recurrence"])
        self.assertEqual(replay["scheduled_time"], result["scheduled_time"])
        for table, rows in all_rows(self.db).items():
            if not table.startswith("subject_timezone_") and table != "command_receipts":
                self.assertEqual(rows, before[table], table)
        verify_schema(self.db)

    def test_rollback_after_private_link_and_on_nested_projection_leak(self):
        real_persist = schedule.evidence.persist
        real_response = schedule.core._schedule_create_response

        def fail(db, receipt, answer):
            real_persist(db, receipt, answer)
            for table in ("subject_timezone_resolutions", "coordination_items", "work_instances"):
                self.assertIsNotNone(db.execute(f"SELECT 1 FROM {table}").fetchone())
            raise SpineValidationError("environment_failure", "injected")

        def leak(*args, **kwargs):
            result = real_response(*args, **kwargs)
            self.assertIn("archetype", result)
            result["archetype"] = {"extra": [{"time_basis": "subject_local"}]}
            return result

        for target, name, inject in ((schedule.evidence, "persist", fail), (schedule.core, "_schedule_create_response", leak)):
            with self.subTest(name=name), patch.object(target, name, side_effect=inject) as callback:
                self.invoke(self.event, error="environment_failure")
                callback.assert_called_once()
        self.assertEqual(self.invoke(self.event)["effect"], "schedule_created")

    def test_replay_needs_original_evidence_not_new_resolution(self):
        request = self.guarded()
        result = self.invoke(request)
        self.trip()
        before = all_rows(self.db)
        with patch.object(schedule, "resolve_basis", side_effect=AssertionError):
            replay = self.invoke(self.event, caller=replace(self.caller, keys=None))
            self.assertEqual(replay["effect"], "schedule_create_replay")
            self.assertEqual(replay["scheduled_time"], result["scheduled_time"])
            changed = {**request, "scheduled_time": {**request["scheduled_time"], "subject_id": "delegate"}}
            self.invoke(changed, error="command_id_conflict")
            self.invoke({**changed, "actor_subject_id": "traveller"}, caller=replace(self.caller, access=SELF), error="access_denied")
        self.assertEqual(all_rows(self.db), before)
        verify_schema(self.db)
