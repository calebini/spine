"""Cross the v4 grant, live scope, people and conversion seams without a public command."""

import os
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from spine import timezones
from spine.commands.subject_timezone_resolution import resolve_for_scope
from spine.commands.subject_timezones import ManagementAccess, show, update
from spine.core.errors import SpineValidationError
from spine.ledger import connect, initialize_schema
from spine.runtime.timezone_baselines import provision
from spine.services.subject_timezone_resolution import resolve_basis
from spine.web import provisioning
from spine.web import timezone_provisioning as v4
from tests.test_subject_timezone_management import FIXTURES, HOME, KEY, body, period
from tests.test_subject_timezone_provisioning import ADMIN, AT, OPERATOR, WIRE

LYNN = ManagementAccess("subject_lynn")
CALEB = ManagementAccess("subject_caleb")
MINE = {"owner_kind": "subject", "owner_subject_id": CALEB.actor_subject_id}
GROUP = {"owner_kind": "subject_group", "owner_group_id": "crew"}
DATE = {"kind": "date", "local_date": "2026-12-15", "local_time": "09:00:00"}
RELATIVE = {"kind": "relative_day", "day": "tomorrow", "reference_utc": "2026-12-13T23:15:00Z", "local_time": "09:00:00"}
GRANT = WIRE["grant_plan"]["body"]["grants"][0]


def basis(expression=DATE):
    return {
        "subject_id": LYNN.actor_subject_id,
        "time_basis": "subject_local",
        "expression": expression,
        "timezone_database_version": {"kind": "system_current"},
    }


class SubjectTimezoneResolutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = connect()
        cls.addClassCleanup(cls.template.close)
        initialize_schema(cls.template)
        for access in (ADMIN, CALEB, LYNN):
            name = access.actor_subject_id
            cls.template.execute("INSERT INTO subjects VALUES (?,'person',?,'active',?,?)", (name, name, AT, AT))
        cls.template.execute("INSERT INTO subject_groups VALUES ('crew','Crew','active',?,?)", (AT, AT))
        cls.template.commit()

    def setUp(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(FIXTURES),)))
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "timezone.sqlite"
        with closing(connect(self.path)) as restored:
            self.template.backup(restored)
        self.db = self.enterContext(closing(connect(self.path)))
        self.change(HOME, 0)
        self.provision(
            "setup", operators=[{**OPERATOR, "subject_id": a.actor_subject_id, "display_name": a.actor_subject_id} for a in (CALEB, LYNN)]
        )
        self.account = self.db.execute(
            "SELECT account_id FROM account_subject_bindings WHERE subject_id=?", (CALEB.actor_subject_id,)
        ).fetchone()[0]

    def change(self, value, revision, db=None):
        request = body(f"pref-{revision}", revision, value, subject=LYNN.actor_subject_id, access=LYNN)
        update(db or self.db, request, access=LYNN)

    def provision(self, cid, db=None, **fields):
        db = db or self.db
        epoch = str(provisioning.epoch(db))
        proposal = {**WIRE["grant_plan"]["body"], "grants": [], "expected_access_epoch": epoch, **fields}
        if not proposal["grants"]:
            del proposal["grants"]
        plan = v4.plan(db, proposal, access=ADMIN)
        self.assertTrue(plan["can_apply"], plan["conflicts"])
        request = {**WIRE["apply"]["body"], "command_id": cid, "plan": plan, "expected_access_epoch": epoch}
        return v4.apply(db, request, access=ADMIN)["results"]

    def roster(self):
        self.provision(
            "join",
            memberships=[
                {"operation": "create", "group_id": "crew", "subject_id": person.actor_subject_id, "role": role, "starts_at_utc": AT}
                for person, role in [(CALEB, "owner"), (LYNN, "member")]
            ],
        )

    def resolve(self, expression=DATE, **options):
        inputs = dict(access=CALEB, account_id=self.account, owner=MINE, associated_subjects=(), now=lambda: AT)
        return resolve_for_scope(self.db, basis(expression), **{**inputs, **options})

    def test_operator_grant_cross_scope_is_not_authority_to_assign_manage_or_inspect(self):
        with self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
            self.resolve()
        issued = self.provision("grant", grants=[GRANT])
        before = self.db.total_changes
        resolved = self.resolve()
        self.assertEqual(
            resolved,
            {
                "local_date": "2026-12-15",
                "local_time": "09:00:00",
                "timezone": "Europe/Paris",
                "timezone_database_version": "2026c",
                "utc_instant": "2026-12-15T08:00:00Z",
                "offset_seconds": "3600",
            },
        )
        for options in (
            {"associated_subjects": (LYNN.actor_subject_id,)},
            {"owner": GROUP},
            {"account_id": None},
            {"access": ADMIN},
            {"access": LYNN},
            {"owner": {"owner_kind": "subject", "owner_subject_id": LYNN.actor_subject_id}},
        ):
            with self.subTest(options=options), self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
                self.resolve(**options)
        with self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
            show(self.db, WIRE["range"]["body"], access=CALEB, cursor_key=KEY)
        with self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
            update(self.db, body("no", 1, HOME, subject=LYNN.actor_subject_id, access=CALEB), access=CALEB)
        self.assertEqual(self.db.total_changes, before)
        self.provision("revoke", grants=[{**WIRE["revoke"]["body"]["grants"][0], "grant_id": issued[0]["row_ids"][0]}])
        with self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
            self.resolve()
        self.assertEqual(self.resolve(access=ADMIN, account_id=None, owner=None), resolved)

    def test_shared_roster_and_group_ownership_are_not_use_authority(self):
        self.roster()
        with self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
            self.resolve(owner=GROUP)
        self.provision("grant", grants=[GRANT])
        self.assertEqual(self.resolve(owner=GROUP, associated_subjects=(LYNN.actor_subject_id,)), self.resolve())

    def before_release(self, action):
        def clock():
            nonlocal calls
            calls += 1
            if calls == 2:
                with closing(connect(self.path)) as writer:
                    action(writer)
            return AT

        calls = 0
        return clock

    def test_expiry_at_release_precedes_success_or_private_clarification(self):
        until = "2026-12-01T00:01:00Z"
        self.provision("grant", grants=[{**GRANT, "ends_at_utc": until}])
        # A much later appointment is not a reason to reject a currently authorized conversion.
        self.assertEqual(self.resolve()["utc_instant"], "2026-12-15T08:00:00Z")
        with self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
            self.resolve(now=iter([AT, until]).__next__)
        self.change({"kind": "clear_home"}, 1)
        with self.assertRaisesRegex(SpineValidationError, "^date_required:"):
            self.resolve(RELATIVE)
        with self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
            self.resolve(RELATIVE, now=iter([AT, until]).__next__)

    def test_recheck_preference_and_revoke_at_release(self):
        issued = self.provision("grant", grants=[GRANT])
        with self.assertRaisesRegex(SpineValidationError, "^stale_preview:"):
            self.resolve(now=self.before_release(lambda db: self.change({"kind": "clear_home"}, 1, db)))
        self.change(HOME, 2)
        revoke = {**WIRE["revoke"]["body"]["grants"][0], "grant_id": issued[0]["row_ids"][0]}
        with self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
            self.resolve(now=self.before_release(lambda db: self.provision("withdraw", db=db, grants=[revoke])))

    def test_selected_scope_and_additional_people_must_still_be_valid(self):
        self.roster()
        self.provision("grant", grants=[GRANT])
        mid = self.db.execute("SELECT membership_id FROM subject_memberships WHERE subject_id=?", (LYNN.actor_subject_id,)).fetchone()[0]
        revoke = {"operation": "revoke", "membership_id": mid, "expected_revision": "1", "ends_at_utc": "2026-12-01T00:01:00Z"}
        with self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
            self.resolve(
                owner=GROUP,
                associated_subjects=(LYNN.actor_subject_id,),
                now=self.before_release(lambda db: self.provision("leave", db=db, memberships=[revoke])),
            )
        self.assertEqual(self.resolve(owner=GROUP), self.resolve())

        def disable(db):
            db.execute("UPDATE web_operators SET eligible=0 WHERE account_id=?", (self.account,))
            db.commit()

        with self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
            self.resolve(now=self.before_release(disable))

    def test_relative_reference_and_target_select_different_sources_with_one_release(self):
        self.change(period("visit", "2026-12-14T12:00:00Z", "2026-12-18T00:00:00Z"), 1)
        self.change(period("later", "2027-01-02T00:00:00Z", "2027-01-03T00:00:00Z"), 2)
        with (
            patch.object(timezones, "system_timezone_database_version", return_value="2026c") as select,
            self.db.atomic_command(write=False),
        ):
            result = resolve_basis(self.db, basis(RELATIVE))
        select.assert_called_once_with()
        self.assertEqual(result.revision, 3)
        self.assertEqual(result.target_period, ("visit", 2))
        self.assertIsNone(result.reference_period)
        self.assertEqual(result.reference_conversion["local_date"], "2026-12-14")
        self.assertEqual(result.resolved["utc_instant"], "2026-12-15T14:00:00Z")
        self.assertEqual(self.resolve(RELATIVE, access=ADMIN, owner=None, account_id=None), result.resolved)
        self.assertIsNone(self.db.execute("SELECT 1 FROM subject_timezone_resolutions").fetchone())

        capture = timezones.capture_zone

        def switch(name):
            captured = capture(name)
            return replace(captured, metadata_sha256="changed") if name == "America/Toronto" else captured

        with patch.object(timezones, "capture_zone", side_effect=switch), self.assertRaisesRegex(SpineValidationError, "^time_unresolved:"):
            self.resolve(RELATIVE, access=ADMIN, owner=None, account_id=None)

    def test_explicit_compatible_pin_does_not_log_private_zones_or_relabel_the_runtime(self):
        catalog = self.path.with_name("fixture-baseline.json")
        provision(
            root=FIXTURES,
            expected_version="2026c",
            zones=["Europe/Paris"],
            catalog=catalog,
            build_id="fixture",
            origin="disposable fixture",
            artifact_sha256="b" * 64,
        )
        request = {**basis(), "timezone_database_version": {"kind": "explicit", "version": "2026c"}}
        with (
            patch.dict(os.environ, {"SPINE_TIMEZONE_BASELINES": str(catalog)}),
            patch.object(timezones, "TZPATH", (str(FIXTURES.parent / "2026e"),)),
            patch.object(timezones, "_version", return_value="2026e-rearguard"),
            self.db.atomic_command(write=False),
            self.assertNoLogs("spine.timezones", level="WARNING"),
        ):
            self.assertEqual(resolve_basis(self.db, request).resolved["timezone_database_version"], "2026c")
            # A suffixed label cannot be expressed as a v1 instant. Never strip
            # the suffix or silently pick a different release.
            with self.assertRaisesRegex(SpineValidationError, "^time_unresolved:"):
                resolve_basis(self.db, basis())
            with self.assertRaisesRegex(SpineValidationError, "^date_required:"):
                resolve_basis(self.db, basis(RELATIVE))

    def test_no_implicit_clock_or_other_subject_for_an_invalid_basis(self):
        with self.assertRaisesRegex(SpineValidationError, "^invalid_request:"):
            self.resolve({"kind": "relative_day", "day": "today", "local_time": "08:00:00"})
        with self.assertRaisesRegex(SpineValidationError, "^invalid_request:"):
            self.resolve({**DATE, "local_date": "2026-02-29"})
        with self.assertRaisesRegex(RuntimeError, "snapshot"):
            resolve_basis(self.db, basis())
