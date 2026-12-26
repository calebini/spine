"""SPINE-114 private authorization and no-write proposal gates on synthetic ledgers."""

import unittest
from contextlib import closing
from copy import deepcopy
from unittest.mock import patch

from spine import timezones
from spine.commands.subject_timezones import ManagementAccess, update
from spine.commands.trusted_agent_travel_access import TravelRefusal, authorize, proposal
from spine.web.history import record
from tests import travel_grant_rehearsal as grants
from tests.test_subject_timezone_management import FIXTURES as ZONES
from tests.test_subject_timezone_management import body
from tests.test_trusted_agent_travel_period_contracts import FIXTURES, read
from tests.travel_grant_rehearsal import ACTOR, AT, GRANT, MANAGE, revoke_grant
from tests.travel_history_rehearsal import TARGET, WIRE, _home, _people, seed_travel
from tests.travel_storage_rehearsal import fresh_db, upgrade

NOW = WIRE["add"]["action_timestamp_utc"]
EDIT = WIRE["correct"]["action_timestamp_utc"]
RESPONSES = read(FIXTURES / "responses.json")
CASES = read(FIXTURES / "sequences.json")


def request(action="add"):
    return deepcopy(WIRE[action]["proposal"]["request"])


class TravelAccessTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(ZONES.parent / "2026e"),)))
        self.db = self.enterContext(closing(fresh_db()))
        upgrade(self.db)

    def rejected(self, req, expected="denied", now=EDIT, **kwargs):
        writes = self.db.total_changes
        with self.assertRaises(TravelRefusal) as caught:
            proposal(self.db, req, now, **kwargs)
        self.assertEqual(caught.exception.response, RESPONSES[expected])
        self.assertEqual(self.db.total_changes, writes)

    def test_exact_frozen_add_and_recheck_no_write_or_shared_mutable_request(self):
        with self.db:
            _people(self.db)
            _home(self.db, 0, "Europe/Paris", "2026-12-31T12:00:00Z")
        writes = self.db.total_changes
        req = request()
        answer, home, delta = proposal(self.db, req, NOW)
        self.assertEqual(answer, WIRE["add"]["proposal"])
        self.assertEqual(home, "Europe/Paris")
        self.assertEqual(delta["end_utc"], "2027-01-18T05:00:00Z")
        self.assertEqual(proposal(self.db, req, NOW, pinned=answer), (answer, home, delta))
        req["instruction"]["period"]["timezone"] = "Europe/Paris"
        self.assertEqual(answer, WIRE["add"]["proposal"])
        self.rejected(req, pinned=answer)
        self.assertEqual(self.db.total_changes, writes)

    def test_agent_grant_pin_survives_an_earlier_entrant_but_not_revocation(self):
        db = self.db
        with db:
            _people(db)
            db.execute(
                """INSERT INTO access_grants SELECT 'aaa',1,resource_kind,resource_id,1,'subject',
                grantee_subject_id,NULL,'active',?,NULL,created_by_command_id,grantor_subject_id FROM access_grants""",
                (NOW,),
            )
            db.execute("INSERT INTO access_grant_operations VALUES ('aaa',1,?)", (MANAGE,))
            receipt = db.execute("SELECT command_receipt_id FROM access_grant_revisions WHERE grant_id=?", (GRANT,)).fetchone()[0]
            record(db, "grant", "aaa", ACTOR, AT, receipt)
        initial = proposal(db, request(), "2027-01-01T16:00:00Z")[0]
        self.assertEqual(initial["authority"]["grant_id"], GRANT)
        self.assertEqual(proposal(db, request(), NOW)[0]["authority"]["grant_id"], "aaa")
        self.assertEqual(proposal(db, request(), NOW, pinned=initial)[0], initial)
        with db:
            revoke_grant(db)
        self.rejected(request(), pinned=initial)
        # Disclosure re-evaluates current authority, not the old grant or access epoch.
        self.assertEqual(authorize(db, request()["admission"], NOW, target=TARGET, label="Lynn")["grant_id"], "aaa")

    def test_expiry_is_exclusive_on_trusted_clock_not_the_trip_clock(self):
        grant = grants._FIXTURE["plan"]["grants"][0]
        with patch.dict(grant, starts_at_utc="2027-01-01T16:00:00Z", ends_at_utc=NOW), self.db:
            _people(self.db)
        self.rejected(request(), now="2027-01-01T15:59:59Z")
        frozen = proposal(self.db, request(), "2027-01-01T16:00:00Z")[0]
        self.assertEqual(proposal(self.db, request(), "2027-01-01T16:01:00Z", pinned=frozen)[0], frozen)
        self.rejected(request(), now=NOW, pinned=frozen)
        with self.assertRaises(TravelRefusal):
            authorize(self.db, request()["admission"], NOW, target=TARGET)

    def test_departure_is_an_unusable_edit_rejoining_cannot_revive_a_summary(self):
        db = self.db
        req = request("correct")
        with db:
            seed_travel(db, only_add=True)
        frozen = proposal(db, req, EDIT)[0]
        with db:
            db.execute("UPDATE ledger_access_state SET access_epoch=11")
            db.execute(
                """UPDATE subject_memberships SET status='ended',ends_at_utc=?,current_revision=3
                          WHERE membership_id='membership_lynn'""",
                (NOW,),
            )
            db.execute("""INSERT INTO subject_membership_revisions
                          SELECT membership_id,current_revision,role,status,starts_at_utc,ends_at_utc,NULL,NULL,NULL,NULL
                          FROM subject_memberships WHERE membership_id='membership_lynn'""")
        authorize(db, req["admission"], EDIT, pinned=frozen["authority"])
        self.rejected(req, "refusal", pinned=frozen)
        with db:
            db.execute("UPDATE ledger_access_state SET access_epoch=12")
            db.execute("INSERT INTO subject_memberships VALUES ('new','group_family',?,'member','active',?,NULL,1)", (TARGET, EDIT))
            db.execute("INSERT INTO subject_membership_revisions VALUES ('new',1,'member','active',?,NULL,NULL,NULL,NULL,NULL)", (EDIT,))
        self.rejected(req, pinned=frozen)
        fresh = proposal(db, req, EDIT)[0]
        self.assertEqual(fresh["authority"]["target_membership"]["membership_id"], "new")

    def test_source_roster_label_revision_and_realm_drift(self):
        db = self.db
        with db:
            _people(db)
        frozen = proposal(db, request(), NOW)[0]
        for sql in (
            "DELETE FROM adopted_access_groups",
            "UPDATE ledger_access_state SET realm_id='other'",
            "UPDATE ledger_access_state SET recovery_epoch=2",
            "UPDATE ledger_access_state SET access_epoch=11",
            "UPDATE subjects SET status='inactive' WHERE subject_id='subject_caleb'",
            "UPDATE subject_groups SET status='inactive'",
            "UPDATE subjects SET display_name='Changed' WHERE subject_id='subject_lynn'",
            "UPDATE subject_memberships SET role='admin' WHERE membership_id='membership_anchor'",
            "UPDATE subject_memberships SET current_revision=3 WHERE membership_id='membership_lynn'",
            "INSERT INTO subject_memberships VALUES "
            "('second','group_family','subject_lynn','member','active','2026-12-01T00:00:00Z',NULL,1)",
        ):
            with self.subTest(sql=sql):
                db.execute(sql)
                self.rejected(request(), pinned=frozen)
                db.rollback()
        with self.assertRaises(TravelRefusal):
            authorize(db, request()["admission"], NOW, target=TARGET, label="Other")
        for target in ("subject_anchor", "subject_caleb", "absent"):
            self.rejected({**request(), "target_subject_id": target})

    def test_edit_precedence_before_normalization(self):
        with self.db:
            seed_travel(self.db, only_add=True)
        for case, edit, selector, target, faults, expected in CASES["edit_gate"]:
            if "unsafe" in faults:  # no host handoff at all
                continue
            with self.subTest(case=case):
                req = request(edit)
                edit_data = req["instruction"]
                if "replacement" in faults:
                    edit_data["period"] = request()["instruction"]["period"]
                if "unadmitted" in faults:
                    req["admission"]["binding"]["realm_id"] = "other"
                if selector == "omitted":
                    del edit_data["selector"]
                elif selector == "malformed":
                    edit_data["selector"] = "bad"
                elif selector == "missing_row":
                    edit_data["selector"] = "T-" + "0" * 32
                else:
                    edit_data["selector"] = WIRE["add"]["receipt_ref"]
                if target == "ineligible":
                    req["target_subject_id"] = "subject_caleb"
                elif target != "eligible":
                    del req["target_subject_id"]
                if expected == "normalize":
                    result = proposal(self.db, req, EDIT)[0]
                    self.assertEqual(result["selected_period_revision"], "2")
                else:
                    self.rejected(req, expected)

    def test_stale_selection_is_not_aggregate_drift_or_an_overwrite(self):
        with self.db:
            seed_travel(self.db, only_add=True)
        # New sender and generation may select the same version.
        req = request("correct")
        frozen = proposal(self.db, req, EDIT)[0]
        self.assertEqual(frozen, WIRE["correct"]["proposal"])
        for field in ("binding_id", "integration_ref", "conversation_ref"):
            bad = deepcopy(req)
            bad["admission"]["binding"][field] = "ref_other"
            if field != "binding_id":
                bad["admission"]["observation"][field] = "ref_other"
            self.rejected(bad, "refusal")
        bad = deepcopy(req)
        bad["admission"]["audience_ref"] = "ref_other"
        self.rejected(bad, "refusal")
        with self.db:
            _home(self.db, 2, "Europe/London", "2027-01-02T12:00:00Z")
        self.rejected(req, pinned=frozen)
        unchanged = deepcopy(req)
        unchanged["instruction"]["period"] = request()["instruction"]["period"]
        snapshot, home, delta = proposal(self.db, unchanged, EDIT)
        self.assertEqual(
            (snapshot["expected_revision"], snapshot["selected_period_revision"], home, delta), ("3", "2", "Europe/London", None)
        )
        changed = proposal(self.db, req, EDIT)[0]
        change = {"kind": "correct_period", "period_id": frozen["period_id"], "period": req["instruction"]["period"]}
        access = ManagementAccess(TARGET)
        update(self.db, body("private", 3, change, TARGET, access), access=access)
        self.rejected(req, "refusal", pinned=changed)

    def test_withdrawal_copies_historical_interval_without_live_zone_resolution(self):
        with self.db:
            seed_travel(self.db, only_add=True)
        req = request("withdraw")
        req["instruction"]["selector"] = WIRE["add"]["receipt_ref"]
        with patch.object(timezones, "TZPATH", ()):
            frozen, _, delta = proposal(self.db, req, EDIT)
        self.assertEqual(frozen["interval"], WIRE["add"]["proposal"]["interval"])
        self.assertEqual(delta["status"], "withdrawn")
        change = {"kind": "withdraw_period", "period_id": frozen["period_id"]}
        access = ManagementAccess(TARGET)
        update(self.db, body("private", 2, change, TARGET, access), access=access)
        self.rejected(req, "refusal", pinned=frozen)

    def test_dst_gaps_folds_versions_utc_and_no_home(self):
        with self.db:
            _people(self.db)
        req = request()
        interval = req["instruction"]["period"]
        interval["start"]["local_date"] = "2027-03-14"
        interval["start"]["local_time"] = "02:30:00"
        interval["end"]["local_date"] = "2027-11-07"
        interval["end"]["local_time"] = "01:30:00"
        self.rejected(req, "clarify_start")
        interval["start"]["local_time"] = "03:30:00"
        self.rejected(req, "clarify_end")
        interval["end"]["local_time"] = "02:30:00"
        interval["start"] = {"kind": "utc", "instant": "2027-03-14T05:00:00Z"}
        frozen, home, delta = proposal(self.db, req, NOW)
        self.assertEqual(frozen["interval"]["start"], interval["start"])
        self.assertIsNone(home)
        self.assertIsNone(delta["start_conversion_json"])
        interval["end"]["local_time"] = "01:30:00"
        self.rejected(req, pinned=frozen)
        interval["end"]["timezone_database_version"] = "9999z"
        self.rejected(req)

    def test_clarify_missing_choices_and_reject_overlaps_and_home_edits(self):
        with self.db:
            seed_travel(self.db, only_add=True)
        req = request()
        req["admission"]["observation"]["message_ref"] = "ref_distinct"
        self.rejected(req)  # independently keyed add overlaps the saved trip
        del req["instruction"]["period"]["start"]
        self.rejected(req, "clarify_start")
        del req["instruction"]["period"]["end"]
        self.rejected(req, "clarify")
        req["instruction"] = {"kind": "set_home", "timezone": "Europe/Paris"}
        self.rejected(req)
