"""SPINE-114: an offline chat host exercises authority provisioned only via v5."""

import unittest
from contextlib import closing
from copy import deepcopy
from unittest.mock import patch

from spine import timezones
from spine.ledger.trusted_agent_travel_storage import verify_private_storage
from tests.test_subject_timezone_management import FIXTURES as ZONES
from tests.test_trusted_agent_travel_period_contracts import FIXTURES, read
from tests.travel_history_rehearsal import WIRE, verify_travel_history
from tests.travel_host import Host, send, start
from tests.travel_operator import VECTORS, grant, operator, operator_db, revoke
from tests.travel_storage_rehearsal import MESSAGES, TRAVEL, rows

REPLIES = read(FIXTURES / "responses.json")


def preferences(snapshot):
    return {k: v for k, v in snapshot.items() if k.startswith("subject_timezone_") or k in (MESSAGES, TRAVEL)}


class TravelProvisioningIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(ZONES.parent / "2026e"),)))
        self.db = self.enterContext(closing(operator_db()))
        self.add = deepcopy(WIRE["add"])
        self.host = Host(self.add["proposal"]["request"]["admission"])
        owner, self.adapter = start(self.db, self.host)
        self.addCleanup(owner.disable)

    def propose(self):
        existing = preferences(rows(self.db))
        self.assertEqual(grant(self.db), VECTORS["applied"])
        before = rows(self.db)
        self.assertEqual(preferences(before), existing)
        self.assertTrue(send(self.adapter, self.add))
        self.assertEqual(self.host.replies, [REPLIES["add_summary"]])
        self.assertEqual(rows(self.db), before)

    def replace_revoked_grant(self, at):
        self.host.at = at
        local = operator(self.db, now=self.host.now)
        plan = local.plan({**VECTORS["plan"], "expected_access_epoch": "11"})
        request = {
            **VECTORS["apply"],
            "plan": plan,
            "expected_access_epoch": "11",
            "command_id": "replace-travel",
            "action_timestamp_utc": at,
        }
        result = local.apply(request)
        self.assertEqual(result["access_epoch"], "12")
        self.assertNotEqual(result["results"][0]["row_ids"], VECTORS["applied"]["results"][0]["row_ids"])

    def test_denial_before_grant_cannot_be_reopened_by_granting(self):
        before = rows(self.db)
        self.assertTrue(send(self.adapter, self.add))
        self.assertEqual(self.host.replies, [REPLIES["denied"]])
        self.assertEqual(rows(self.db), before)
        self.host.at = "2027-01-01T16:00:20Z"
        local = operator(self.db, now=self.host.now)
        plan = local.plan(VECTORS["plan"])
        result = local.apply({**VECTORS["apply"], "plan": plan, "action_timestamp_utc": self.host.at})
        self.assertEqual(result, VECTORS["applied"])
        granted = rows(self.db)
        self.assertFalse(send(self.adapter, self.add))
        self.assertFalse(send(self.adapter, self.add, "approve"))
        self.assertEqual(rows(self.db), granted)

    def test_revocation_invalidates_pending_approval_without_touching_preferences(self):
        self.propose()
        pending = preferences(rows(self.db))
        revoked = revoke(self.db)
        self.assertEqual(revoked["access_epoch"], "11")
        self.assertEqual(revoked["results"][0]["effect"], "revoked")
        before = rows(self.db)
        self.assertEqual(preferences(before), pending)
        self.assertTrue(send(self.adapter, self.add, "approve"))
        self.assertEqual(self.host.replies[-1], REPLIES["denied"])
        self.assertFalse(send(self.adapter, self.add, "approve"))
        self.assertFalse(before[TRAVEL] or before[MESSAGES] or before["subject_timezone_periods"])
        self.assertEqual(rows(self.db), before)

    def test_operator_revocation_between_commit_and_handoff_withholds_receipt(self):
        self.propose()
        revoked = []

        def after_fence():
            if not self.db.execute(f"SELECT 1 FROM {TRAVEL}").fetchone():
                return
            self.host.after = None
            self.host.at = "2027-01-01T16:01:02Z"
            revoked.append(revoke(self.db, at=self.host.at)["access_epoch"])

        self.host.after = after_fence
        self.assertTrue(send(self.adapter, self.add, "approve"))
        self.assertEqual(revoked, ["11"])
        self.assertEqual(self.host.replies, [REPLIES["add_summary"], REPLIES["denied"]])
        self.assertEqual(len(rows(self.db)[TRAVEL]), 1)
        with self.db.atomic_command(write=False):
            verify_private_storage(self.db)

    def test_new_grant_cannot_approve_an_old_proposal(self):
        self.propose()
        revoke(self.db, at="2027-01-01T16:00:30Z")
        self.replace_revoked_grant("2027-01-01T16:00:40Z")
        before = rows(self.db)
        self.assertTrue(send(self.adapter, self.add, "approve"))
        self.assertEqual(self.host.replies[-1], REPLIES["denied"])
        self.assertEqual(rows(self.db), before)

    def test_revocation_blocks_both_replays_and_new_edits_but_preserves_the_trip(self):
        self.propose()
        with patch("spine.commands.trusted_agent_travel.secrets.token_hex", return_value=self.add["receipt_ref"][2:]):
            self.assertTrue(send(self.adapter, self.add, "approve"))
        self.assertEqual(self.host.replies[-1], REPLIES["add_receipt"])
        saved = rows(self.db)
        self.assertEqual(len(saved[TRAVEL]), 1)
        self.assertEqual(len(saved[MESSAGES]), 2)
        for decision in (None, "approve"):
            self.assertTrue(send(self.adapter, self.add, decision))
            self.assertEqual(self.host.replies[-1], {**REPLIES["add_receipt"], "outcome": "historical_receipt"})
        self.assertEqual(rows(self.db), saved)

        self.host.at = "2027-01-01T16:01:02Z"
        revoke(self.db, at=self.host.at)
        revoked = rows(self.db)
        self.assertEqual(preferences(revoked), preferences(saved))
        for decision in (None, "approve"):
            self.assertTrue(send(self.adapter, self.add, decision))
            self.assertEqual(self.host.replies[-1], REPLIES["denied"])
        # A current selector does not substitute for authority on a fresh edit.
        correction = deepcopy(self.add)
        request = correction["proposal"]["request"]
        request["instruction"] = WIRE["correct"]["proposal"]["request"]["instruction"]
        request["admission"]["observation"].update(message_ref="ref_new_edit", occurred_at_utc=self.host.at)
        self.assertTrue(send(self.adapter, correction))
        self.assertEqual(self.host.replies[-1], REPLIES["denied"])
        self.assertEqual(rows(self.db), revoked)
        with self.db.atomic_command(write=False):
            verify_private_storage(self.db)
            verify_travel_history(self.db)

        # In contrast to pending approvals, historical disclosure uses current authority.
        self.replace_revoked_grant("2027-01-01T16:01:03Z")
        before = rows(self.db)
        self.assertTrue(send(self.adapter, self.add, "approve"))
        self.assertEqual(self.host.replies[-1], {**REPLIES["add_receipt"], "outcome": "historical_receipt"})
        self.assertEqual(rows(self.db), before)
