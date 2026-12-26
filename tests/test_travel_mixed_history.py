"""SPINE-114 mixed-ledger verification on the disposable, unregistered successor only."""

import unittest
from contextlib import closing
from unittest.mock import patch

from spine.commands import CommandContext, handle
from spine.commands.subject_timezones import ManagementAccess, update
from spine.commands.trusted_agent_timezone import PrivateAdapter
from spine.core.canonical_json import canonical_json_text
from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json
from spine.ledger import trusted_agent_timezone_evidence as schedule
from spine.ledger import trusted_agent_travel_evidence as travel
from spine.ledger.subject_timezone_storage import verify_storage
from spine.ledger.trusted_agent_travel_storage import verify_private_storage
from spine.web.errors import WebError
from spine.web.service import WebService
from tests import test_trusted_agent_timezone_adapter as scheduling
from tests.test_subject_timezone_management import HOME, body
from tests.test_travel_storage_rehearsal import claims, local_withdrawal, populated, state
from tests.test_trusted_agent_travel_period_contracts import COMMITS, key
from tests.travel_grant_rehearsal import revoke_grant
from tests.travel_history_rehearsal import WIRE, _home, _people, seed_travel, verify_travel_history
from tests.travel_storage_rehearsal import fresh_db, upgrade


def write(db, name, *, override=None):
    """Send frozen inputs and synthetic conversion results to the persistence seam."""
    link = override or WIRE[name]
    proposal = link["proposal"]
    interval = proposal["interval"]
    period = (
        WIRE["correct"]["proposal"]["request"]["instruction"]["period"]
        if name == "withdraw"
        else proposal["request"]["instruction"]["period"]
    )
    delta = {
        "period_id": proposal["period_id"],
        "status": "withdrawn" if name == "withdraw" else "live",
        "period_json": canonical_json_text(period),
        "start_utc": interval["start"]["utc_instant"],
        "end_utc": interval["end"]["utc_instant"],
        "start_conversion_json": canonical_json_text(interval["start"]),
        "end_conversion_json": canonical_json_text(interval["end"]),
    }
    return travel.persist(
        db,
        proposal,
        link["approval"],
        action_timestamp_utc=link["action_timestamp_utc"],
        receipt_ref=link["receipt_ref"],
        home="Europe/Paris" if name in ("add", "correct") else "Europe/London",
        delta=delta if link["changed"] else None,
    )


class TravelMixedHistoryTests(unittest.TestCase):
    def test_scheduling_after_upgrade_still_claims_both_messages_and_replays(self):
        case = scheduling.AdapterTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        upgrade(case.db)
        case.adapter = PrivateAdapter(case.db, case.host, case.owner)
        case.send(case.preview, "preview")
        case.confirm()
        case.check_vector(False)
        tagged = case.db.execute(
            """SELECT role FROM trusted_agent_timezone_messages
               WHERE schedule_receipt_id=command_receipt_id AND travel_receipt_id IS NULL"""
        )
        self.assertCountEqual([row[0] for row in tagged], ["origin", "confirmation"])
        before = state(case.db)
        case.send(case.preview, "replayed")
        case.confirm("replayed")
        with case.db.atomic_command(write=False):
            verify_private_storage(case.db)
        self.assertEqual(state(case.db), before)

    def test_travel_id_is_private_even_if_other_lanes_allow_conflict_disclosure(self):
        db = self.enterContext(closing(fresh_db()))
        upgrade(db)
        with db:
            seed_travel(db, only_add=True)
        before = state(db)
        cid = WIRE["add"]["proposal"]["command_id"]
        allowed = ManagementAccess("subject_lynn", disclose_other=lambda *_: True)
        with self.assertRaisesRegex(SpineValidationError, "^access_denied:"):
            update(db, body(cid, 2, HOME, "subject_lynn", allowed), access=allowed)
        preview = scheduling.load(scheduling.FIXTURES / "wire.json")["preview"]
        request = {**preview["request"]["proposed_create"], "command_id": cid}
        result = handle("schedule.create", request, CommandContext(ledger=db))
        self.assertEqual(result["error"]["code"], "access_denied")
        with self.assertRaises(WebError) as caught:
            WebService.command(None, db, None, "schedule.create", {"request": request}, {"access_mode": "write"})
        self.assertEqual(caught.exception.code, "command_id_unavailable")
        self.assertEqual(state(db), before)

    def test_write_and_read_all_frozen_vectors_amid_local_and_scheduling_history(self):
        db = populated(self).db
        withdrawal = local_withdrawal(db)
        schedule_claims = claims(db)
        upgrade(db)
        with db:
            _people(db)
            _home(db, 0, "Europe/Paris", "2026-12-31T12:00:00Z")
        for name in COMMITS:
            with self.subTest(name=name), db:
                db.execute("BEGIN IMMEDIATE")
                if name == "unchanged":
                    _home(db, 3, "Europe/London", "2027-01-03T12:00:00Z")
                self.assertEqual(write(db, name), WIRE[name])
                verify_private_storage(db)
        verify_travel_history(db)
        self.assertEqual(claims(db), schedule_claims)
        self.assertEqual(local_withdrawal(db), withdrawal)
        with db:
            revoke_grant(db)
            db.execute("UPDATE subjects SET status='inactive' WHERE subject_id='subject_anchor'")
            db.execute("UPDATE ledger_access_state SET access_epoch=access_epoch+1")
            db.execute("""UPDATE subject_memberships SET status='ended',ends_at_utc='2027-02-01T00:00:00Z',current_revision=3
                          WHERE membership_id='membership_lynn'""")
            db.execute("""INSERT INTO subject_membership_revisions
                          SELECT membership_id,current_revision,role,status,starts_at_utc,ends_at_utc,NULL,NULL,NULL,NULL
                          FROM subject_memberships WHERE membership_id='membership_lynn'""")
        before = state(db)
        with patch("spine.timezones.TZPATH", ()), patch("spine.timezones.capture_zone", side_effect=AssertionError):
            verify_storage(db)
            schedule.verify_deep(db)
            for name in COMMITS:
                link = WIRE[name]
                cid = link["proposal"]["command_id"]
                self.assertTrue(travel.is_travel_receipt(db, cid))
                self.assertTrue(schedule.is_agent_receipt(db, cid))
                self.assertEqual(travel.by_selector(db, link["receipt_ref"]), link)
                self.assertEqual(travel.lookup(db, cid), link)
                with self.assertRaises(SpineValidationError):
                    schedule.lookup(db, cid)
                for source in (link["proposal"]["request"], link["approval"]):
                    message = key(source["admission"]["observation"])
                    self.assertEqual(travel.by_message(db, message), link)
                    with self.assertRaises(SpineValidationError):
                        schedule.by_message(db, message)
        for link in schedule_claims:
            self.assertFalse(travel.is_travel_receipt(db, link["command_id"]))
            with self.assertRaises(SpineValidationError):
                travel.lookup(db, link["command_id"])
        for ref in ("ref_question", "ref_yes", "ref_direct"):
            with self.assertRaises(SpineValidationError):
                travel.by_message(db, ("ref_gateway", "ref_testroom", ref))
        self.assertEqual(state(db), before)

    def test_selector_is_not_replay_or_a_chain_read(self):
        db = self.enterContext(closing(fresh_db()))
        upgrade(db)
        with db:
            seed_travel(db)
        trace = []
        db.set_trace_callback(trace.append)
        try:
            self.assertEqual(travel.by_selector(db, WIRE["withdraw"]["receipt_ref"]), WIRE["withdraw"])
        finally:
            db.set_trace_callback(None)
        self.assertEqual(sum("WHERE receipt_ref=" in sql for sql in trace), 1)
        self.assertFalse(any("FROM subject_timezone_periods " in sql for sql in trace))
        for sql in trace:
            for row in db.execute("EXPLAIN QUERY PLAN " + sql):
                if row["detail"].startswith("SCAN "):
                    self.assertEqual(row["detail"], "SCAN ledger_instance_metadata")
        self.assertIsNone(travel.by_selector(db, "T-" + "0" * 32))
        self.assertIsNone(travel.lookup(db, "unused"))
        self.assertIsNone(travel.by_message(db, ("ref_gateway", "ref_testroom", "ref_unused")))

    def test_unrelated_selector_cannot_be_sealed_even_with_recomputed_hash(self):
        db = self.enterContext(closing(fresh_db()))
        upgrade(db)
        with db:
            seed_travel(db, only_add=True)
        old = state(db)
        link = WIRE["correct"]
        proposal = link["proposal"]
        request = proposal["request"]
        for field, value in (
            ("instruction", {**request["instruction"], "selector": "T-" + "0" * 32}),
            ("admission", {**request["admission"], "audience_ref": "ref_other"}),
        ):
            edit = {**proposal, "request": {**request, field: value}}
            approval = {**link["approval"], "proposal_sha256": hash_canonical_json(edit)}
            approval["admission"] = {**edit["request"]["admission"], "observation": approval["admission"]["observation"]}
            with self.subTest(field=field), self.assertRaises(SpineValidationError), db:
                db.execute("BEGIN IMMEDIATE")
                write(db, "correct", override={**link, "proposal": edit, "approval": approval})
            self.assertEqual(state(db), old)

    def test_detect_fk_clean_partial_or_mismatched_join_without_current_state(self):
        db = self.enterContext(closing(fresh_db()))
        upgrade(db)
        with db:
            seed_travel(db)
        for guard, sql, name in (
            ("travel_link_update", "UPDATE trusted_agent_travel_links SET evidence_json='{}'", "add"),
            ("travel_link_update", "UPDATE trusted_agent_travel_links SET evidence_json=evidence_json || ' '", "correct"),
            (
                "trusted_agent_timezone_messages_delete",
                "DELETE FROM trusted_agent_timezone_messages WHERE role='confirmation'",
                "unchanged",
            ),
            (
                "subject_timezone_audit_update",
                "UPDATE subject_timezone_audit SET before_revision=3 WHERE before_revision=after_revision",
                "unchanged",
            ),
            ("subject_timezone_revisions_update", "UPDATE subject_timezone_revisions SET home_timezone='UTC' WHERE revision=3", "correct"),
            ("subject_membership_revisions_update", "UPDATE subject_membership_revisions SET role='member' WHERE revision=2", "correct"),
            ("access_grant_revisions_update", "UPDATE access_grant_revisions SET resource_id='group_other'", "withdraw"),
            ("travel_operation_delete", "DELETE FROM access_grant_operations", "add"),
            (
                "subject_timezone_period_revisions_update",
                "UPDATE subject_timezone_period_revisions SET end_utc='2027-01-20T05:00:00Z' WHERE status='withdrawn'",
                "withdraw",
            ),
            (None, "UPDATE command_receipts SET result_identity_facts_json='{}' WHERE effect='subject_timezone_unchanged'", "unchanged"),
            (None, "UPDATE command_receipts SET command='subject_timezone.update' WHERE command='subject_timezone.travel.change'", "add"),
        ):
            with self.subTest(guard=guard, name=name):
                db.execute("BEGIN")
                try:
                    if guard:
                        db.execute(f"DROP TRIGGER {guard}")
                    self.assertGreater(db.execute(sql).rowcount, 0)
                    self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
                    cid = WIRE[name]["proposal"]["command_id"]
                    self.assertTrue(schedule.is_agent_receipt(db, cid))
                    with self.assertRaises(SpineValidationError):
                        travel.lookup(db, cid)
                    with self.assertRaises(SpineValidationError):
                        verify_storage(db)
                    with self.assertRaises(SpineValidationError):
                        schedule.verify_deep(db)
                finally:
                    db.rollback()

    def test_missing_origin_never_reopens_a_source_in_either_lane(self):
        db = populated(self).db
        upgrade(db)
        with db:
            seed_travel(db)
        db.execute("DROP TRIGGER trusted_agent_timezone_messages_delete")
        db.execute("DELETE FROM trusted_agent_timezone_messages WHERE role='origin'")
        for method in (schedule.by_message, travel.by_message):
            for ref in ("ref_question", "ref_trip0_origin"):
                with self.subTest(lane=method.__module__, ref=ref), self.assertRaises(SpineValidationError):
                    method(db, ("ref_gateway", "ref_testroom", ref))
