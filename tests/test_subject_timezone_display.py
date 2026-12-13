"""Internal TZ2 selected-anchor reads on disposable ledgers, with no public dispatch."""

import json
import tempfile
import unittest
from contextlib import closing
from datetime import timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from spine import timezones
from spine.commands import CommandContext, handle
from spine.commands.subject_timezone_display import display
from spine.commands.subject_timezones import ManagementAccess, update
from spine.core.errors import SpineValidationError
from spine.ledger import connect
from spine.web.provisioning import apply, plan
from tests import test_schedule_create_command as schedules
from tests.facet_storage_support import all_rows
from tests.test_agent_command_contract_mvp import event_request, task_request
from tests.test_subject_timezone_grants import grant
from tests.test_subject_timezone_management import ADMIN, CLEAR, FIXTURES, HOME, SELF, at, body, period
from tests.test_subject_timezone_migration import NOW, people, revoke, root, seal

VECTORS = FIXTURES.parent.parent / "subject_timezones"
WIRE = json.loads((VECTORS / "wire.json").read_text())
DELEGATE = ManagementAccess("delegate")
UTC_START = {"anchor_kind": "instant_utc", "utc_instant": at(10)}
UTC_END = {"anchor_kind": "instant_utc", "utc_instant": at(12)}


class SubjectTimezoneDisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = schedules.ScheduleCreateCommandTests()
        cls.seed.setUp()
        cls.addClassCleanup(cls.seed.tearDown)
        people(cls.seed.connection)
        cls.seed.connection.commit()

    def setUp(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(FIXTURES),)))
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "display.sqlite"
        with closing(connect(self.path)) as restored:
            self.seed.connection.backup(restored)
        self.db = self.enterContext(closing(connect(self.path)))
        self.ctx = CommandContext(ledger=self.db)
        update(self.db, body("home", 0, HOME), access=SELF)

    def create(self, command, request, **fields):
        result = handle(command, {**request, "actor_subject_id": "owner", **fields}, self.ctx)
        self.assertTrue(result["ok"], result)
        return result["item_id"]

    def read(self, item, role="event_start", *, subject="traveller", access=ADMIN, now=lambda: NOW, account_id=None):
        request = dict(WIRE["display"]["body"], subject_id=subject, item_id=item, anchor=role)
        return display(self.db, request, access=access, account_id=account_id, now=now)

    def test_receipt_pin_survives_different_current_offset_then_display_unavailable(self):
        case = next(row for row in json.loads((VECTORS / "transitions.json").read_text()) if row["id"] == "display_release_offsets")
        offsets = case["offset_seconds_by_release"]
        event = self.seed.event_request()
        event["scheduled_time"].update(timezone="Europe/Paris", local_date="2026-12-15", local_time="09:00:00")
        event["materialization"] = {"mode": "none"}
        update(self.db, body("trip", 1, period("visit", "2026-12-14T00:00:00Z", "2026-12-16T00:00:00Z")), access=SELF)
        decode = timezones._decode_zone

        def synthetic_a(name, data):
            return timezone(timedelta(seconds=offsets["2026a"])) if name == "America/Toronto" else decode(name, data)

        with patch.object(timezones, "_version", return_value="2026a"), patch.object(timezones, "_decode_zone", synthetic_a):
            item = self.create("schedule.create", event)
            self.assertEqual(self.read(item)["display"]["local_time"], "04:00:00")
        before = all_rows(self.db)
        with patch.object(timezones, "TZPATH", (str(FIXTURES.parent / "2026e"),)):
            self.assertEqual(self.read(item), dict(WIRE["converted"]["body"], item_id=item))
        with patch.object(timezones, "TZPATH", ()):
            self.assertEqual(self.read(item), dict(WIRE["canonical_only"]["body"], item_id=item))
        self.assertEqual(all_rows(self.db), before)

    def test_selected_utc_start_end_and_due_choose_effective_period_at_instant(self):
        event = self.create("event.create", event_request("event"), start_anchor=UTC_START, end_anchor=UTC_END)
        task = self.create("task.create", task_request("task"), due_anchor=UTC_START)
        update(self.db, body("trip", 1, period("trip")), access=SELF)
        for item, role, anchor, zone in (
            (event, "event_start", UTC_START, "America/Toronto"),
            (event, "event_end", UTC_END, "Europe/Paris"),
            (task, "task_due", UTC_START, "America/Toronto"),
        ):
            with self.subTest(role=role):
                result = self.read(item, role)
                self.assertEqual(result["canonical"], {"kind": "utc", "utc_instant": anchor["utc_instant"]})
                self.assertEqual(result["display"]["timezone"], zone)
                self.assertEqual(result["display"]["utc_instant"], anchor["utc_instant"])

    def test_date_only_and_undated_never_invent_an_instant(self):
        date = dict(anchor_kind="local_date", local_date="2026-12-15", timezone="Europe/Paris", timezone_database_version="2026c")
        event = self.create("event.create", event_request("all-day"), all_day=True, start_anchor=date)
        task = self.create("task.create", task_request("undated"))
        with patch("spine.commands.subject_timezone_display.display_instant", side_effect=AssertionError):
            self.assertEqual(self.read(event), dict(WIRE["date"]["body"], item_id=event))
            self.assertEqual(self.read(task, "task_due"), dict(WIRE["undated"]["body"], item_id=task))
        for item, role in ((task, "event_start"), (event, "task_due"), (event, "event_end")):
            with self.subTest(role=role), self.assertRaisesRegex(SpineValidationError, "^invalid_request:"):
                self.read(item, role)

    def selected_reader(self, item):
        version = "spine.trusted-web-provisioning.v1"
        request = dict(
            contract_version=version,
            ledger_id="display",
            expected_access_epoch="0",
            operators=[
                dict(operation="create", subject_id=s, display_name=s, activation_basis="trusted_local_approval")
                for s in ("owner", "delegate")
            ],
            item_adoptions=[
                dict(
                    operation="create",
                    item_id=item,
                    expected_item_version="1",
                    owner_scope=dict(owner_kind="subject", owner_subject_id="owner"),
                )
            ],
        )
        proposed = plan(self.db, request)
        self.assertTrue(proposed["can_apply"], proposed)
        apply(
            self.db,
            dict(
                contract_version=version,
                command_id="adopt",
                actor_subject_id="owner",
                action_timestamp_utc=NOW,
                expected_access_epoch="0",
                plan=proposed,
            ),
        )
        account = self.db.execute("SELECT account_id FROM account_subject_bindings WHERE subject_id='delegate'").fetchone()[0]
        return dict(account_id=account, access=DELEGATE)

    def allow_item(self, item):
        root(self.db, "read", "item", item)
        self.db.execute("INSERT INTO access_grant_operations VALUES ('read',1,'item.read')")
        seal(self.db, "read")
        self.db.commit()

    def at_release(self, action):
        calls = iter((False, True))

        def clock():
            if next(calls):
                with closing(connect(self.path)) as writer:
                    action(writer)
                    writer.commit()
            return NOW

        return clock

    def test_selected_actor_cannot_borrow_a_different_identity_or_scope(self):
        item = self.create("event.create", event_request("event"))
        reader = self.selected_reader(item)
        grant(self.db)
        for caller in (reader, dict(access=DELEGATE), dict(reader, access=ADMIN), dict(reader, access=ManagementAccess("owner"))):
            with self.subTest(caller=caller), self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
                self.read(item, **caller)
        self.allow_item(item)
        self.assertIsNotNone(self.read(item, **reader)["display"])
        for subject in ("not-known", "owner"):
            self.assertIsNone(self.read(item, subject=subject, **reader)["display"])
        with self.assertRaisesRegex(SpineValidationError, "^invalid_request:"):
            display(self.db, dict(WIRE["display"]["body"], item_id=item, trusted_operator=True), **reader)

    def test_self_use_still_requires_item_read_and_current_account_eligibility(self):
        item = self.create("event.create", event_request("event"))
        reader = self.selected_reader(item)
        update(self.db, body("my-home", 0, HOME, "delegate", DELEGATE), access=DELEGATE)
        with self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
            self.read(item, subject="delegate", **reader)
        self.allow_item(item)
        self.assertEqual(self.read(item, subject="delegate", **reader)["display"]["timezone"], "Europe/Paris")
        clock = self.at_release(lambda db: db.execute("UPDATE subjects SET status='inactive' WHERE subject_id='delegate'"))
        with self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
            self.read(item, now=clock, subject="delegate", **reader)

    def test_item_read_without_use_is_canonical_only_even_when_use_lost_just_before_release(self):
        item = self.create("event.create", event_request("event"))
        reader = self.selected_reader(item)
        self.allow_item(item)
        with patch("spine.commands.subject_timezone_display.display_instant", side_effect=AssertionError):
            original = self.read(item, **reader)
        self.assertIsNone(original["display"])
        grant(self.db)
        self.assertIsNotNone(self.read(item, **reader)["display"])
        self.assertEqual(self.read(item, now=self.at_release(revoke), **reader), original)
        self.assertEqual(self.read(item, **reader), original)

    def test_revoked_item_read_before_release_withholds_both_projections(self):
        item = self.create("event.create", event_request("event"))
        reader = self.selected_reader(item)
        self.allow_item(item)
        grant(self.db)
        self.assertIsNotNone(self.read(item, **reader)["display"])
        with self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
            self.read(item, now=self.at_release(lambda db: revoke(db, "read")), **reader)

    def test_concurrent_preference_clear_does_not_disclose_outdated_conversion(self):
        item = self.create("event.create", event_request("event"))
        clock = self.at_release(lambda db: update(db, body("clear", 1, CLEAR), access=SELF))
        released = self.read(item, now=clock)
        self.assertIsNone(released["display"])
        self.assertEqual(released, self.read(item))

    def test_concurrent_reschedule_returns_only_current_version_then_next_read_converts_new_instant(self):
        item = self.create("event.create", event_request("event"), start_anchor=UTC_START)

        def move(db):
            request = dict(
                command_id="move",
                item_id=item,
                actor_subject_id="owner",
                target_version=1,
                rescheduled_at_utc="2026-06-07T10:00:00Z",
                all_day=False,
                start_anchor=UTC_END,
            )
            result = handle("event.reschedule", request, CommandContext(ledger=db))
            self.assertTrue(result["ok"], result)

        released = self.read(item, now=self.at_release(move))
        self.assertEqual(released["item_version"], "2")
        self.assertEqual(released["canonical"], {"kind": "utc", "utc_instant": at(12)})
        self.assertIsNone(released["display"])
        self.assertEqual(self.read(item)["display"]["utc_instant"], at(12))

    def test_without_authoring_snapshot_resolve_only_with_the_canonical_pin(self):
        anchor = dict(
            anchor_kind="local_instant",
            local_date="2026-12-15",
            local_time="09:00:00",
            timezone="Europe/Paris",
            timezone_database_version="2026c",
        )
        item = self.create("event.create", event_request("event"), start_anchor=anchor)
        result = self.read(item)
        self.assertEqual(result["canonical"]["value"], result["display"])
        self.assertEqual(result["display"]["utc_instant"], "2026-12-15T08:00:00Z")
        with patch.object(timezones, "TZPATH", ()), self.assertRaisesRegex(SpineValidationError, "^time_unresolved:"):
            self.read(item)
