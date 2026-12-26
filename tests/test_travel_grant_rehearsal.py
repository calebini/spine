"""SPINE-114: synthetic grant seals on disposable upgraded ledgers."""

import sqlite3
import unittest
from contextlib import closing

from spine.core.errors import SpineValidationError
from spine.web.history import record
from tests.travel_grant_rehearsal import ACTOR, AT, GRANT, MANAGE, TRAVEL, revoke_grant, seed_grant, verify_grants
from tests.travel_storage_rehearsal import fresh_db, upgrade


class TravelGrantTests(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(closing(fresh_db()))
        upgrade(self.db)
        self.assertEqual(self.db.execute("PRAGMA recursive_triggers").fetchone()[0], 0)
        with self.db:
            seed_grant(self.db)
        self.root = dict(self.db.execute("SELECT * FROM access_grants WHERE grant_id=?", (GRANT,)).fetchone())
        self.receipt = self.db.execute("SELECT command_receipt_id FROM access_grant_revisions WHERE grant_id=?", (GRANT,)).fetchone()[0]

    def insert_root(self, **changes):
        fields = {**self.root, "grant_id": "other", **changes}
        self.db.execute(f"INSERT INTO access_grants ({','.join(fields)}) VALUES ({','.join(':' + k for k in fields)})", fields)

    def rejected(self, *statements):
        for sql in statements:
            with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                self.db.execute(sql)

    def test_only_active_revision_one_for_an_adopted_group_and_named_agent(self):
        db = self.db
        db.execute("INSERT INTO subject_groups VALUES ('other','Other','active',?,?)", (AT, AT))
        for changes in (
            {"grant_id": None},
            {"grant_id": b"binary"},
            {"resource_kind": "subject_group_timezones"},
            {"resource_id": "missing"},
            {"resource_id": "other"},
            {"resource_owner_revision": 2},
            {"grantee_kind": "subject_group", "grantee_subject_id": None, "grantee_group_id": "group_family"},
            {"grantee_subject_id": ACTOR},
            {"grantee_subject_id": "missing"},
            {"current_revision": 2},
            {"current_revision": 2, "status": "revoked"},
        ):
            with self.subTest(changes=changes), self.assertRaises(sqlite3.IntegrityError):
                self.insert_root(**changes)
        db.rollback()
        for sql in ("UPDATE subject_groups SET status='inactive'", "UPDATE subjects SET status='inactive' WHERE subject_kind='agent'"):
            db.execute(sql)
            with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                self.insert_root()
            db.rollback()

    def test_seal_requires_exact_operation_and_commit_requires_seal(self):
        db = self.db
        self.insert_root()
        self.rejected(
            "INSERT INTO access_grant_operations VALUES ('other',1,'item.read')",
            "INSERT INTO access_grant_operations VALUES ('other',1,'subject_timezone.use')",
            "INSERT INTO access_grant_operations VALUES ('other',1,'subject_timezone.manage')",
            f"INSERT INTO access_grant_operations VALUES ('other',2,'{MANAGE}')",
            "UPDATE access_grants SET status='revoked',current_revision=2 WHERE grant_id='other'",
        )
        with self.assertRaisesRegex(sqlite3.IntegrityError, "invalid travel revision"):
            record(db, "grant", "other", ACTOR, AT, self.receipt)
        db.execute("INSERT INTO access_grant_operations VALUES ('other',1,?)", (MANAGE,))
        with self.assertRaises(sqlite3.IntegrityError):
            db.commit()
        self.assertIsNone(db.execute("SELECT 1 FROM access_grants WHERE grant_id='other'").fetchone())

    def test_other_kinds_cannot_import_the_operation_or_switch_type(self):
        db = self.db
        self.insert_root(resource_kind="item")
        db.execute("INSERT INTO access_grant_operations VALUES ('other',1,'item.read')")
        record(db, "grant", "other", ACTOR, AT, self.receipt)
        self.rejected(
            f"INSERT INTO access_grant_operations VALUES ('other',1,'{MANAGE}')",
            "INSERT INTO access_grant_operations VALUES ('other',1,'subject_timezone.manage')",
            f"UPDATE access_grant_operations SET operation='{MANAGE}' WHERE grant_id='other'",
            f"UPDATE access_grants SET resource_kind='{TRAVEL}' WHERE grant_id='other'",
            f"UPDATE OR REPLACE access_grants SET grant_id='{GRANT}' WHERE grant_id='other'",
            f"UPDATE OR REPLACE access_grant_operations SET grant_id='{GRANT}' WHERE grant_id='other'",
            f"""INSERT OR REPLACE INTO access_grant_operations(rowid,grant_id,revision,operation)
                SELECT rowid,'other',1,'item.edit' FROM access_grant_operations WHERE grant_id='{GRANT}'""",
            f"UPDATE access_grants SET resource_kind='item',current_revision=2,status='revoked' WHERE grant_id='{GRANT}'",
        )
        verify_grants(db)

    def test_deferred_revisions_cannot_be_inherited_from_another_kind(self):
        db = self.db
        self.insert_root(resource_kind="item")
        record(db, "grant", "other", ACTOR, AT, self.receipt)
        db.execute("DELETE FROM access_grants WHERE grant_id='other'")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "invalid travel grant"):
            self.insert_root()

    def test_revocation_after_deactivation_retains_the_original_active_operation(self):
        db = self.db
        with db:
            db.execute("UPDATE subjects SET status='inactive',subject_kind='person' WHERE subject_id='subject_anchor'")
            db.execute("UPDATE subject_groups SET status='inactive'")
            db.execute("UPDATE subject_memberships SET status='ended',ends_at_utc=?", (AT,))
            db.execute("DELETE FROM adopted_access_groups")
            verify_grants(db)
            revoke_grant(db)
        self.rejected(
            f"INSERT INTO access_grant_operations VALUES ('{GRANT}',2,'{MANAGE}')",
            "UPDATE access_grants SET status='active',current_revision=1",
            "UPDATE access_grants SET current_revision=3",
        )
        rows = db.execute("""SELECT revision,status,operation FROM access_grant_revisions
                             LEFT JOIN access_grant_operations USING(grant_id,revision) ORDER BY revision""")
        self.assertEqual(list(map(tuple, rows)), [(1, "active", MANAGE), (2, "revoked", None)])
        self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
        verify_grants(db)

    def test_resources_and_history_resist_replacement_with_recursive_triggers_off(self):
        db = self.db
        db.execute("INSERT INTO subject_groups VALUES ('other','Other','active',?,?)", (AT, AT))
        for revoked in (False, True):
            if revoked:
                revoke_grant(db)
            with self.subTest(revoked=revoked):
                self.rejected(
                    "DELETE FROM subject_groups WHERE group_id='group_family'",
                    "UPDATE subject_groups SET group_id='renamed' WHERE group_id='group_family'",
                    "UPDATE OR REPLACE subject_groups SET group_id='group_family' WHERE group_id='other'",
                    "INSERT OR REPLACE INTO subject_groups SELECT * FROM subject_groups WHERE group_id='group_family'",
                    """INSERT OR REPLACE INTO subject_groups(rowid,group_id,display_name,status,created_at_utc,updated_at_utc)
                       SELECT rowid,'renamed',display_name,status,created_at_utc,updated_at_utc
                       FROM subject_groups WHERE group_id='group_family'""",
                    "UPDATE access_grants SET resource_id='other',current_revision=2,status='revoked'",
                    f"UPDATE access_grants SET grantee_subject_id='{ACTOR}',current_revision=2,status='revoked'",
                )
                for table in ("access_grants", "access_grant_operations", "access_grant_revisions"):
                    self.rejected(
                        f"DELETE FROM {table}",
                        f"UPDATE {table} SET grant_id='other'",
                        f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}",
                    )
                verify_grants(db)

    def test_deep_check_detects_tampering_with_sealed_history(self):
        db = self.db
        with db:
            revoke_grant(db)
        for trigger, damage in (
            ("travel_operation_delete", "DELETE FROM access_grant_operations"),
            ("access_grant_revisions_update", "UPDATE access_grant_revisions SET resource_id='different' WHERE revision=1"),
        ):
            with self.subTest(damage=damage):
                db.execute("BEGIN")
                db.execute(f"DROP TRIGGER {trigger}")
                db.execute(damage)
                self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
                with self.assertRaisesRegex(SpineValidationError, "travel_grant_invariant"):
                    verify_grants(db)
                db.rollback()
