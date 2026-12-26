"""SPINE-114 historical joins and deferred marker on synthetic storage only."""

import json
import sqlite3
import unittest
from unittest.mock import patch

from spine.core.canonical_json import canonical_json_text
from spine.core.errors import SpineValidationError
from spine.ledger.command_evidence import insert_command_receipt
from spine.ledger.receipts import get_command_receipt
from tests.test_trusted_agent_travel_period_contracts import FIXTURES, read
from tests.travel_grant_rehearsal import revoke_grant
from tests.travel_history_rehearsal import WIRE, _change, _people, _receipt, seed_travel, verify_travel_history
from tests.travel_storage_rehearsal import fresh_db, upgrade


class TravelHistoryTests(unittest.TestCase):
    def setUp(self):
        self.db = fresh_db()
        self.addCleanup(self.db.close)
        upgrade(self.db)
        verify_travel_history(self.db)

    def test_interleaved_local_edit_no_change_and_tombstone_survive_loss_of_authority(self):
        db = self.db
        with db:
            db.execute("BEGIN IMMEDIATE")
            seed_travel(db)
            verify_travel_history(db)
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0], 10)
        for table in ("subject_timezone_resolutions", "web_receipt_links", "coordination_items", "work_instances", "side_effect_attempts"):
            self.assertFalse(db.execute(f"SELECT 1 FROM {table}").fetchone())
        self.assertEqual(
            [tuple(r) for r in db.execute("SELECT revision,home_timezone FROM subject_timezone_revisions ORDER BY revision")],
            [(1, "Europe/Paris"), (2, "Europe/Paris"), (3, "Europe/Paris"), (4, "Europe/London"), (5, "Europe/London")],
        )
        self.assertEqual(
            [tuple(r) for r in db.execute("SELECT revision,status FROM subject_timezone_period_revisions ORDER BY revision")],
            [(2, "live"), (3, "live"), (5, "withdrawn")],
        )
        self.assertEqual(tuple(db.execute("SELECT revision,status FROM subject_timezone_periods").fetchone()), (5, "withdrawn"))

        # Independent decoded witness: unchanged correction is aggregate 4, still trip revision 3.
        claims = read(FIXTURES / "claims.json")
        rid = claims["command_receipt"]["command_receipt_id"]
        receipt = get_command_receipt(db, claims["command_receipt"]["command_id"])
        del receipt["semantic_facts"]
        self.assertEqual(dict(receipt, item_id=None, target_version=None), claims["command_receipt"])
        audit = dict(db.execute("SELECT * FROM subject_timezone_audit WHERE command_receipt_id=?", (rid,)).fetchone())
        audit["change"] = json.loads(audit.pop("change_json"))
        for field in ("before_revision", "after_revision"):
            audit[field] = str(audit[field])
        self.assertEqual(audit, claims["audit"])
        rows = db.execute("SELECT * FROM trusted_agent_timezone_messages WHERE travel_receipt_id=? ORDER BY role DESC", (rid,))
        self.assertEqual([dict(r) for r in rows], claims["messages"])
        with db:
            revoke_grant(db)
            db.execute("UPDATE subjects SET status='inactive' WHERE subject_id='subject_anchor'")
            db.execute("""UPDATE subject_memberships SET status='ended',ends_at_utc='2027-02-01T00:00:00Z',current_revision=3
                          WHERE membership_id='membership_lynn'""")
            db.execute("""INSERT INTO subject_membership_revisions
                          SELECT membership_id,current_revision,role,status,starts_at_utc,ends_at_utc,NULL,NULL,NULL,NULL
                          FROM subject_memberships WHERE membership_id='membership_lynn'""")
            db.execute("UPDATE ledger_access_state SET access_epoch=access_epoch+1")
        with patch("spine.timezones.TZPATH", ()):
            verify_travel_history(db)

    def test_audit_marker_command_and_period_constraints_and_deferred_reverse_fk(self):
        db, link = self.db, WIRE["add"]
        rid = link["command_receipt_id"]
        change = canonical_json_text(_change(link["proposal"]))
        insert = """INSERT INTO subject_timezone_audit VALUES
                    (:audit_id,:command_receipt_id,'subject_lynn',:actor_subject_id,:authority,:action_timestamp_utc,1,2,:body,:marker)"""
        travel = "trusted_agent_travel"
        with db:
            _people(db)
            insert_command_receipt(db, _receipt(link))
        for authority, body, marker in (
            (travel, change, None),
            (travel, change, "other"),
            (travel, '{"kind":"clear_home"}', rid),
            (travel, "{}", rid),
            ("trusted_operator", change, rid),
            ("trusted_operator", change, None),
        ):
            with self.subTest(authority=authority, marker=marker, body=body), self.assertRaises(sqlite3.IntegrityError), db:
                db.execute(insert, dict(link, authority=authority, body=body, marker=marker))
                self.fail("invalid travel audit passed insert checks")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "FOREIGN KEY"), db:
            db.execute(insert, dict(link, authority=travel, body=change, marker=rid))
            for field in ("receipt_ref", "audit_id", "executor_subject_id", "semantic_facts_hash"):
                with self.subTest(field=field), self.assertRaises(sqlite3.IntegrityError):
                    db.execute(
                        "INSERT INTO trusted_agent_travel_links VALUES (?,?,?,?)",
                        (
                            rid,
                            link["proposal"]["command_id"],
                            link["receipt_ref"],
                            canonical_json_text({**link, field: "other"}),
                        ),
                    )
            self.assertFalse(db.execute("SELECT 1 FROM trusted_agent_timezone_messages").fetchone())
        self.assertFalse(db.execute("SELECT 1 FROM subject_timezone_audit").fetchone())
        with self.assertRaises(AssertionError):
            verify_travel_history(db)  # command without either marker or link

    def test_deep_check_rejects_referentially_valid_corruption(self):
        db = self.db
        with db:
            seed_travel(db)
        for guard, sql in (
            (
                "travel_link_update",
                """UPDATE trusted_agent_travel_links
                SET evidence_json=json_set(evidence_json,'$.approval.decision','decline')""",
            ),
            ("trusted_agent_timezone_messages_delete", "DELETE FROM trusted_agent_timezone_messages WHERE role='confirmation'"),
            ("subject_timezone_audit_update", "UPDATE subject_timezone_audit SET before_revision=3 WHERE before_revision=after_revision"),
            ("subject_timezone_revisions_update", "UPDATE subject_timezone_revisions SET home_timezone='UTC' WHERE revision=4"),
            ("subject_membership_revisions_update", "UPDATE subject_membership_revisions SET role='member' WHERE revision=2"),
            ("access_grant_revisions_update", "UPDATE access_grant_revisions SET resource_id='group_other'"),
            ("travel_operation_delete", "DELETE FROM access_grant_operations"),
            (
                "subject_timezone_period_revisions_update",
                """UPDATE subject_timezone_period_revisions
                SET end_utc='2027-01-20T05:00:00Z' WHERE status='withdrawn'""",
            ),
            (None, "UPDATE command_receipts SET result_identity_facts_json='{}' WHERE effect='subject_timezone_unchanged'"),
        ):
            with self.subTest(guard=guard):
                db.execute("BEGIN IMMEDIATE")
                try:
                    if guard:
                        db.execute(f"DROP TRIGGER {guard}")
                    self.assertGreater(db.execute(sql).rowcount, 0)
                    self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
                    with self.assertRaises((AssertionError, SpineValidationError)):
                        verify_travel_history(db)
                finally:
                    db.rollback()
        verify_travel_history(db)
