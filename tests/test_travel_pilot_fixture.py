"""Private /travel pilot: synthetic-only ledger, scoped provisioning and host exercise."""

import unittest
from contextlib import closing
from unittest.mock import patch

from spine import timezones
from spine.commands.trusted_agent_travel_host import TravelChoices, consume
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.trusted_agent_travel_storage import MANAGE, TRAVEL, verify_private_storage
from spine.runtime.travel_pilot_fixture import create_fixture
from tests.test_subject_timezone_management import FIXTURES as ZONES
from tests.test_travel_host_qualification import ORIGIN, OTHER, SENDER, event
from tests.travel_host import Host, start


class PilotFixtureTests(unittest.TestCase):
    def test_isolated_runs_and_no_external_grantees(self):
        identities = set()
        for now in ("2026-12-24T11:00:00Z", "2027-01-02T00:00:00Z"):
            db, route = create_fixture(now)
            with closing(db), db.atomic_command(write=False):
                self.assertEqual(db.execute("PRAGMA database_list").fetchone()["file"], "")
                self.assertEqual(read_ledger_instance_id(db), route.binding["ledger_instance_id"])
                identities.add(read_ledger_instance_id(db))
                self.assertEqual([person["sender_ref"] for person in route.mappings], [SENDER, OTHER])
                self.assertTrue(all(person["verified"] is False and person["account"] is None for person in route.mappings))
                grants = db.execute(
                    """SELECT resource_kind,resource_id,grantee_subject_id,operation,starts_at_utc
                       FROM access_grants JOIN access_grant_operations USING(grant_id)"""
                )
                self.assertEqual(list(map(tuple, grants)), [(TRAVEL, "group_family", "subject_anchor", MANAGE, now)])
                self.assertIsNone(db.execute("SELECT 1 FROM subject_timezone_audit").fetchone())
                verify_private_storage(db)
        self.assertEqual(len(identities), 2)

    def test_fresh_binding_supports_both_authorized_senders_with_real_private_commands(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(ZONES.parent / "2026e"),)))
        db, route = create_fixture("2026-12-24T11:00:00Z")
        self.enterContext(closing(db))
        host = Host(ORIGIN["admission"])
        host.selected = route
        owner, adapter = start(db, host)
        self.addCleanup(owner.disable)
        for i, (sender, target) in enumerate(((SENDER, "Caleb"), (OTHER, "Lynn"))):
            key = f"ref_origin_{i}"
            host.at = "2027-01-01T16:00:10Z"
            choices = TravelChoices(target, ORIGIN["instruction"])
            consume(adapter, event(key, 0, sender=sender), lambda choices=choices: choices)
            self.assertEqual(host.replies[-1]["outcome"], "summary")
            approve = event(f"ref_approve_{i}", 10, "approve", target=key, sender=sender)
            consume(adapter, approve)
            self.assertEqual(host.replies[-1]["outcome"], "receipt")
            consume(adapter, approve)
            self.assertEqual(host.replies[-1]["outcome"], "historical_receipt")
        self.assertEqual(db.execute("SELECT count(*) FROM subject_timezone_periods").fetchone()[0], 2)
        with db.atomic_command(write=False):
            verify_private_storage(db)
