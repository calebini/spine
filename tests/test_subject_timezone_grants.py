"""Synthetic TZ1 storage witnesses only; provisioning and live authority are TZ2."""

import sqlite3
import unittest
from contextlib import closing

from spine.core.errors import SpineValidationError
from spine.ledger import connect, initialize_schema
from spine.ledger.migrate import verify_schema
from spine.ledger.preflight import verify_runtime_schema
from tests.facet_storage_support import NOW
from tests.test_subject_timezone_migration import PREFERENCES, USE, people, revoke, root, seal


def insert_use(db, revision=1):
    db.execute("INSERT INTO access_grant_operations VALUES ('tz',?,?)", (revision, USE))


def grant(db):
    root(db)
    insert_use(db)
    seal(db)
    db.commit()


def bypass_trigger(db, name, statement):
    """Simulate damage independently of the guard under test; restore exact DDL."""
    ddl = db.execute("SELECT sql FROM sqlite_schema WHERE type='trigger' AND name=?", (name,)).fetchone()[0]
    db.execute(f'DROP TRIGGER "{name}"')
    db.execute(statement)
    db.execute(ddl)


class SubjectTimezoneGrantTests(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(closing(connect()))
        initialize_schema(self.db)
        self.db.execute("INSERT INTO subjects VALUES ('owner','person','Owner','active',?,?)", (NOW, NOW))
        people(self.db)
        self.db.commit()

    def assert_retained(self):
        # No preferences or other FKs point at traveller. Retain the resource
        # even though its grantor and grantee are two other subjects.
        self.assertIsNone(self.db.execute("SELECT 1 FROM subject_timezone_revisions").fetchone())
        for sql in ("DELETE FROM subjects", "UPDATE subjects SET subject_id='renamed'"):
            with self.assertRaisesRegex(sqlite3.IntegrityError, "timezone grant retains resource"):
                self.db.execute(sql + " WHERE subject_id='traveller'")

    def test_active_and_revoked_grants_retain_resource_and_seal_even_empty_history(self):
        db = self.db
        grant(db)
        self.assert_retained()
        revoke(db)
        db.commit()
        self.assert_retained()
        with self.assertRaises(sqlite3.IntegrityError):
            insert_use(db, 2)
        for statement in (
            "INSERT OR REPLACE INTO access_grant_operations VALUES ('tz',1,'subject_timezone.use')",
            "UPDATE access_grant_operations SET revision=2",
            "DELETE FROM access_grant_operations",
            "DELETE FROM access_grants",
            "UPDATE access_grants SET status='active',current_revision=1",
        ):
            with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                db.execute(statement)
        db.commit()
        rows = db.execute("""SELECT revision,status,operation FROM access_grant_revisions
                             LEFT JOIN access_grant_operations USING(grant_id,revision) ORDER BY revision""")
        self.assertEqual(list(map(tuple, rows)), [(1, "active", USE), (2, "revoked", None)])
        verify_schema(db)

    def test_revoke_after_inactivation_or_kind_loss_preserves_history(self):
        db = self.db
        for key, change in (("inactive", "status='inactive'"), ("non-person", "subject_kind='agent'")):
            with self.subTest(change=change):
                root(db, key)
                db.execute("INSERT INTO access_grant_operations VALUES (?,1,?)", (key, USE))
                seal(db, key)
                db.execute(f"UPDATE subjects SET {change} WHERE subject_id='traveller'")
                db.commit()
                verify_schema(db)
                revoke(db, key)
                db.commit()
                verify_schema(db)
                self.assert_retained()
                db.execute("UPDATE subjects SET status='active',subject_kind='person' WHERE subject_id='traveller'")

    def test_creation_requires_eligible_exact_resource_active_named_grantee_and_owner_revision_one(self):
        db = self.db
        for change in (
            "DELETE FROM subjects WHERE subject_id='traveller'",
            "UPDATE subjects SET status='inactive' WHERE subject_id='traveller'",
            "UPDATE subjects SET subject_kind='agent' WHERE subject_id='traveller'",
            "UPDATE subjects SET status='inactive' WHERE subject_id='delegate'",
        ):
            db.execute(change)
            with self.subTest(change=change), self.assertRaises(sqlite3.IntegrityError):
                root(db)
            db.rollback()
        with self.assertRaises(sqlite3.IntegrityError):
            root(db, group=True)
        with self.assertRaises(sqlite3.IntegrityError):
            root(db, owner_revision=2)

    def test_sealing_checks_exact_active_and_revoked_operation_sets(self):
        db = self.db
        root(db)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "invalid timezone grant revision"):
            seal(db)
        db.rollback()
        grant(db)
        db.execute("UPDATE access_grants SET current_revision=2,status='revoked'")
        with self.assertRaises(sqlite3.IntegrityError):
            insert_use(db, 2)
        bypass_trigger(db, "timezone_operation_insert", "INSERT INTO access_grant_operations VALUES ('tz',2,'subject_timezone.use')")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "invalid timezone grant revision"):
            seal(db, revoked=True)

    def test_incomplete_or_disagreeing_grant_history_cannot_be_committed(self):
        db = self.db
        root(db)
        insert_use(db)
        with self.assertRaises(sqlite3.IntegrityError):
            db.commit()
        self.assertIsNone(db.execute("SELECT 1 FROM access_grants").fetchone())
        grant(db)
        db.execute("UPDATE access_grants SET current_revision=2,status='revoked'")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "invalid timezone grant revision"):
            db.execute("""INSERT INTO access_grant_revisions
                          SELECT grantor_subject_id,grant_id,2,resource_kind,'owner',resource_owner_revision,grantee_kind,
                                 grantee_subject_id,grantee_group_id,'revoked',starts_at_utc,ends_at_utc,created_by_command_id,
                                 changed_at_utc,changed_by_subject_id,command_receipt_id
                          FROM access_grant_revisions WHERE grant_id='tz' AND revision=1""")

    def test_timezone_root_cannot_reuse_another_kinds_deferred_history(self):
        db = self.db
        root(db, "tz", "item", "ordinary")
        seal(db)
        # History -> root is deferred. Do not let a different root inherit
        # an already sealed item revision rather than inserting its own use.
        db.execute("DELETE FROM access_grants WHERE grant_id='tz'")
        self.assertIsNotNone(db.execute("SELECT 1 FROM access_grant_revisions WHERE grant_id='tz'").fetchone())
        with self.assertRaises(sqlite3.IntegrityError):
            root(db)

    def test_mismatched_operations_retargeting_and_kind_switches_are_denied(self):
        db = self.db
        root(db, "other", "item", "ordinary")
        db.execute("INSERT INTO access_grant_operations VALUES ('other',1,'item.read')")
        seal(db, "other")
        root(db)
        for operation in ("catalog.use", "item.read", "subject_timezone.manage"):
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO access_grant_operations VALUES ('tz',1,?)", (operation,))
        with self.assertRaises(sqlite3.IntegrityError):
            insert_use(db, 2)
        insert_use(db)
        seal(db)
        db.commit()
        for statement in (
            "INSERT INTO access_grant_operations VALUES ('other',1,'subject_timezone.use')",
            "UPDATE access_grant_operations SET grant_id='other',operation='item.edit' WHERE grant_id='tz'",
            "UPDATE access_grant_operations SET grant_id='tz' WHERE grant_id='other'",
            "UPDATE access_grant_operations SET operation='subject_timezone.use' WHERE grant_id='other'",
            "UPDATE access_grants SET resource_kind='item',status='revoked',current_revision=2 WHERE grant_id='tz'",
            f"UPDATE access_grants SET resource_kind='{PREFERENCES}',resource_id='traveller' WHERE grant_id='other'",
            "UPDATE access_grants SET resource_id='owner',status='revoked',current_revision=2 WHERE grant_id='tz'",
            "UPDATE access_grants SET grantee_subject_id='owner',status='revoked',current_revision=2 WHERE grant_id='tz'",
        ):
            with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                db.execute(statement)

    def test_missing_historical_operation_is_detected_by_deep_verification_only(self):
        db = self.db
        grant(db)
        revoke(db)
        db.commit()
        bypass_trigger(db, "timezone_operation_delete", "DELETE FROM access_grant_operations WHERE revision=1")
        db.commit()
        verify_runtime_schema(db)
        with self.assertRaisesRegex(SpineValidationError, "ledger_subject_timezone_grant_invariant"):
            verify_schema(db)
