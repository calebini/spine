"""SPINE-110 TZ1: rehearse the grant rebuild on disposable schema-23 ledgers."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from spine.core.errors import SpineValidationError
from spine.ledger import connect, initialize_schema
from spine.ledger.migrate import _available_migrations, migrate_schema, verify_schema
from spine.ledger.preflight import current_schema_version, verify_runtime_schema
from spine.web.history import record
from tests import test_rendering_delivery as delivery
from tests.facet_storage_support import NOW, all_rows, receipt
from tests.test_task_completion_reminder_migration import objects

PREFERENCES = "subject_timezone_preferences"
USE = "subject_timezone.use"


def people(db):
    db.executemany("INSERT INTO subjects VALUES (?,'person',?,'active',?,?)", [
        (name, name, NOW, NOW) for name in ("delegate", "traveller")
    ])
    db.execute("INSERT INTO subject_groups VALUES ('crew','Crew','active',?,?)", (NOW, NOW))


def root(db, key="tz", kind=PREFERENCES, resource="traveller", *, group=False, owner_revision=1):
    # Match the existing provisioning writer's positional column order.
    grantee = ("subject_group", None, "crew") if group else ("subject", "delegate", None)
    db.execute(
        "INSERT INTO access_grants VALUES (?,1,?,?,?,?,?,?,'active',?,NULL,?,'owner')",
        (key, kind, resource, owner_revision, *grantee, NOW, "create-" + key),
    )


def seal(db, key="tz", *, revoked=False):
    command = ("revoke-" if revoked else "create-") + key
    record(db, "grant", key, "owner", NOW, receipt(db, command))


def revoke(db, key="tz"):
    db.execute("UPDATE access_grants SET status='revoked',current_revision=2 WHERE grant_id=?", (key,))
    seal(db, key, revoked=True)


def populated_predecessor(db):
    """Copy a recurring event with real work and a prepared attempt. No adapter call."""
    with (
        patch("spine.ledger.sqlite.IMPLEMENTED_LEDGER_SCHEMA_VERSION", 23),
        patch("spine.commands.core.IMPLEMENTED_LEDGER_SCHEMA_VERSION", 23),
    ):
        delivery.RenderingDeliveryTests.setUpClass()
        fixture = delivery.RenderingDeliveryTests()
        fixture.setUp()
        try:
            event, _ = fixture.event(recurrence=True)
            fixture.prepare(fixture.message(fixture.work(event, start=True)))
            fixture.profile(pinned=False)
            fixture.db.commit()
            fixture.db.backup(db)
        finally:
            fixture.tearDown()

    people(db)
    resources = {
        "item": event["item_id"],
        "item_archetype": fixture.archetype["item_archetype_id"],
        "notification_profile": db.execute("SELECT notification_profile_id FROM notification_profiles").fetchone()[0],
        "facet_schema": db.execute("SELECT facet_schema_id FROM facet_schemas").fetchone()[0],
        "notification_rendering_definition": db.execute(
            "SELECT notification_rendering_definition_id FROM notification_rendering_definitions"
        ).fetchone()[0],
    }
    for kind, resource in resources.items():
        root(db, kind, kind, resource, group=kind == "item")
        for operation in (("item.read", "item.edit") if kind == "item" else ("catalog.read", "catalog.use")):
            db.execute("INSERT INTO access_grant_operations VALUES (?,1,?)", (kind, operation))
        seal(db, kind)
    revoke(db, "item_archetype")
    db.execute("CREATE INDEX extra_root_index ON access_grants(resource_owner_revision)")
    db.execute("CREATE INDEX extra_operation_index ON access_grant_operations(operation)")
    db.execute("CREATE TRIGGER extra_guard BEFORE DELETE ON access_grants BEGIN SELECT RAISE(ABORT,'keep grants'); END")
    db.execute("""CREATE TRIGGER extra_no_copy AFTER INSERT ON access_grant_operations
                  BEGIN SELECT RAISE(ABORT,'do not replay inserts'); END""")
    db.execute("CREATE VIEW extra_operations AS SELECT * FROM access_grants JOIN access_grant_operations USING(grant_id)")
    db.execute("""CREATE TRIGGER extra_indirect BEFORE DELETE ON subjects
                  WHEN EXISTS (SELECT 1 FROM extra_operations WHERE grantee_subject_id=OLD.subject_id)
                  BEGIN SELECT RAISE(ABORT,'indirect dependency'); END""")
    db.commit()
    verify_schema(db, expected_version=23)


class SubjectTimezoneMigrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = connect()
        cls.addClassCleanup(source.close)
        populated_predecessor(source)
        cls.source = source

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "upgrade.sqlite"
        with closing(sqlite3.connect(self.path)) as empty:
            self.source.backup(empty)
        self.db = self.enterContext(closing(connect(self.path)))
        self.before = all_rows(self.db)
        self.schema = objects(self.db)

    def assert_predecessor(self, db):
        self.assertFalse(db.in_transaction)
        self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertEqual(verify_schema(db, expected_version=23).schema_version, 23)
        self.assertEqual(objects(db), self.schema)
        self.assertEqual(all_rows(db), self.before)

    def assert_rolled_back(self):
        self.assert_predecessor(self.db)
        self.assertFalse(self.db.execute("SELECT 1 FROM sqlite_temp_schema WHERE name LIKE 'tz_old_%'").fetchall())
        with closing(connect(self.path)) as reopened:
            self.assert_predecessor(reopened)

    def test_populated_upgrade_once_preserves_history_objects_extensions_and_backup(self):
        self.assertIn((24, "0024_subject_timezone_storage.sql"), _available_migrations())
        for table in ("ledger_access_state", "recurrence_sets", "archetype_facet_bindings", "work_instances",
                      "side_effect_attempts", "notification_renderings"):
            self.assertTrue(self.before[table], table)
        self.assertEqual(len(self.before["access_grant_revisions"]), 6)
        backup = self.path.with_name("backup.sqlite")
        with closing(sqlite3.connect(backup)) as snapshot:
            self.db.backup(snapshot)

        result = migrate_schema(self.db)
        self.assertEqual((result.before_version, result.applied_versions, result.after_version), (23, (24, 25, 26), 26))
        self.assertTrue(result.verified)
        self.assertEqual(self.db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertEqual(migrate_schema(self.db).applied_versions, ())
        after = all_rows(self.db)
        self.assertEqual(after["ledger_schema"].pop()[0], 26)
        self.assertEqual(after["ledger_schema"].pop()[0], 25)
        self.assertEqual(after["ledger_schema"].pop()[0], 24)
        for table in list(after.keys() - self.before.keys()):
            rows = after.pop(table)
            if not table.startswith("calendar_"):
                self.assertEqual(rows, [], table)
        self.assertEqual(after, self.before)
        self.assertEqual(self.db.execute("SELECT count(*) FROM extra_operations").fetchone()[0], 10)
        extras = [row for row in self.schema if row[1].startswith("extra_")]
        self.assertEqual([row for row in objects(self.db) if row[1].startswith("extra_")], extras)
        with closing(connect()) as fresh:
            initialize_schema(fresh)
            self.assertEqual(verify_schema(fresh).schema_version, 26)
            self.assertEqual([row for row in objects(self.db) if not row[1].startswith("extra_")], objects(fresh))
        with self.assertRaisesRegex(SpineValidationError, "ledger_schema_version_mismatch"):
            verify_runtime_schema(self.db, expected_version=23)

        restored = self.path.with_name("restored.sqlite")
        with closing(connect(backup)) as snapshot, closing(sqlite3.connect(restored)) as empty:
            self.assert_predecessor(snapshot)
            snapshot.backup(empty)
        with closing(connect(restored)) as recovered:
            self.assert_predecessor(recovered)

    def test_local_only_upgrade_adds_no_preference_grant_or_access_epoch(self):
        with closing(connect()) as db:
            with patch("spine.ledger.sqlite.IMPLEMENTED_LEDGER_SCHEMA_VERSION", 23):
                initialize_schema(db)
            people(db)
            db.commit()
            self.assertEqual(migrate_schema(db).applied_versions, (24, 25, 26))
            for table, rows in all_rows(db).items():
                if table.startswith("subject_timezone_") or table in ("ledger_access_state", "access_grants", "access_grant_operations"):
                    self.assertFalse(rows, table)

    def test_upgrade_preserves_revision_one_checks_and_both_resource_guards(self):
        db = self.db
        migrate_schema(db)
        for kind in ("facet_schema", "notification_rendering_definition"):
            with self.subTest(kind=kind):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("UPDATE access_grants SET resource_owner_revision=2 WHERE resource_kind=?", (kind,))
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("UPDATE access_grants SET resource_id='missing' WHERE resource_kind=?", (kind,))
                with self.assertRaises(sqlite3.IntegrityError):
                    root(db, "invalid", kind, "missing")

    def test_unpreservable_connection_local_dependency_aborts_without_dropping_it(self):
        self.db.execute("""CREATE TEMP TRIGGER extra_temp BEFORE INSERT ON main.access_grant_operations
                           BEGIN SELECT RAISE(ABORT,'connection local'); END""")
        with self.assertRaisesRegex(SpineValidationError, "cannot preserve connection-local grant objects"):
            migrate_schema(self.db)
        self.assert_rolled_back()
        self.assertIsNotNone(self.db.execute("SELECT 1 FROM sqlite_temp_schema WHERE name='extra_temp'").fetchone())

    def test_missing_or_drifted_required_objects_fail_preflight(self):
        migrate_schema(self.db)
        self.db.execute("BEGIN")
        self.db.execute("DROP TRIGGER timezone_operation_insert")
        with self.assertRaisesRegex(SpineValidationError, "ledger_schema_missing_triggers"):
            verify_runtime_schema(self.db)
        self.db.rollback()
        self.db.execute("DROP INDEX subject_timezone_live_start")
        self.db.execute("CREATE INDEX subject_timezone_live_start ON subject_timezone_periods(subject_id)")
        with self.assertRaisesRegex(SpineValidationError, "ledger_schema_object_definition_mismatch"):
            verify_runtime_schema(self.db)

    def test_failure_after_version_recording_rolls_back_even_without_post_upgrade_verification(self):
        checks = []

        def verify(db, *, expected_version=None):
            checks.append((current_schema_version(db), db.in_transaction))
            result = verify_schema(db, expected_version=expected_version)
            if result.schema_version == 24:
                raise RuntimeError("injected successor check failure")
            return result

        with patch("spine.ledger.migrate.verify_schema", verify), self.assertRaisesRegex(RuntimeError, "successor check"):
            migrate_schema(self.db, verify=False)
        self.assertEqual(checks, [(23, True), (24, True)])
        self.assert_rolled_back()

    def test_faults_during_copy_dependency_restore_version_recording_and_commit_are_atomic(self):
        db = self.db
        original = db._authorize_commit
        for denied in (
            (sqlite3.SQLITE_INSERT, "access_grants"),
            (sqlite3.SQLITE_INSERT, "access_grant_operations"),
            (sqlite3.SQLITE_CREATE_INDEX, "extra_operation_index"),
            (sqlite3.SQLITE_INSERT, "ledger_schema"),
            (sqlite3.SQLITE_TRANSACTION, "COMMIT"),
        ):
            def authorize(action, name, *args, failure=denied):
                if (action, name) == failure:
                    return sqlite3.SQLITE_DENY
                return original(action, name, *args)

            with self.subTest(denied=denied):
                # The connection reinstalls its authorizer just before each COMMIT.
                db.set_authorizer(authorize)
                try:
                    with patch.object(db, "_authorize_commit", authorize), self.assertRaisesRegex(sqlite3.DatabaseError, "not authorized"):
                        migrate_schema(db)
                finally:
                    db.set_authorizer(original)
                self.assert_rolled_back()

    def test_keyed_parity_rejects_changed_operation_despite_matching_row_count(self):
        from spine.ledger.subject_timezone_migration import _verify_parity

        def damage(db):
            db.execute("UPDATE access_grant_operations SET operation='item.edit' WHERE grant_id='facet_schema' AND operation='catalog.use'")
            _verify_parity(db)

        with (
            patch("spine.ledger.subject_timezone_migration._verify_parity", damage),
            self.assertRaisesRegex(SpineValidationError, "grant migration changed rows"),
        ):
            migrate_schema(self.db)
        self.assert_rolled_back()
