"""Ordered, index-only calendar upgrade on populated disposable ledgers."""

import unittest
from unittest.mock import patch

from spine import timezones
from spine.commands.subject_timezones import ManagementAccess, update
from spine.core.errors import SpineValidationError
from spine.ledger import connect, create_item_relation, initialize_schema
from spine.ledger.calendar_index_migration import INDEX_NAME, install_calendar_index, verify_calendar_index
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.migrate import migrate_schema, verify_schema
from spine.ledger.preflight import current_schema_version, verify_runtime_schema
from tests.facet_storage_support import all_rows
from tests.test_ledger_supporting_sets import NOW, SUBJECT_ID, create_task_pair, insert_subject
from tests.test_subject_timezone_management import FIXTURES, HOME, body, period


class CalendarIndexMigrationTests(unittest.TestCase):
    def setUp(self):
        self.db = connect()
        self.addCleanup(self.db.close)
        with patch("spine.ledger.sqlite.IMPLEMENTED_LEDGER_SCHEMA_VERSION", 24):
            initialize_schema(self.db)
        self.assertEqual(current_schema_version(self.db), 24)

    def objects(self):
        return {tuple(row) for row in self.db.execute("SELECT type,name,sql FROM sqlite_schema")}

    def populate(self):
        insert_subject(self.db, SUBJECT_ID, "Test owner")
        # Author the predecessor's real preferences, travel history, audit and
        # receipts through the same TZ1 writer; no current-schema routing override.
        access = ManagementAccess(SUBJECT_ID)
        with patch.object(timezones, "TZPATH", (str(FIXTURES),)):
            for revision, change in enumerate((HOME, period("trip"), period("trip", 11, 13, "correct_period"))):
                request = body(f"timezone-{revision}", revision, change, subject=SUBJECT_ID, access=access)
                result = update(self.db, request, access=access)
                self.assertEqual(result["revision"], str(revision + 1))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM subject_timezone_period_revisions").fetchone()[0], 2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM subject_timezone_audit").fetchone()[0], 3)
        create_task_pair(self.db)
        for kind, source, target, metadata, status in (
            ("depends_on", "task-dependent", "task-prerequisite", None, "active"),
            ("part_of", "task-dependent", "task-prerequisite", "{}", "active"),
            ("part_of", "task-prerequisite", "task-dependent", '{"private":true}', "active"),
            ("depends_on", "task-prerequisite", "task-dependent", None, "inactive"),
        ):
            create_item_relation(
                self.db,
                source_item_id=source,
                target_item_id=target,
                relation_type=kind,
                metadata_json=metadata,
                relation_status=status,
                created_at_utc=NOW,
                created_by_subject_id=SUBJECT_ID,
            )

    def test_upgrade_changes_only_the_index_and_version_and_replay_is_a_no_op(self):
        self.populate()
        identity = read_ledger_instance_id(self.db)
        rows, objects = all_rows(self.db), self.objects()
        install_calendar_index(self.db, applied_at_utc=NOW)
        verify_calendar_index(self.db)
        after25 = self.objects()
        self.assertEqual(objects - after25, set())
        self.assertEqual([(t, name) for t, name, _ in after25 - objects], [("index", INDEX_NAME)])
        result = migrate_schema(self.db)
        self.assertEqual((result.before_version, result.applied_versions, result.after_version), (25, (26,), 26))
        self.assertTrue(result.verified)
        after = self.objects()
        cookie = self.db.execute("PRAGMA schema_version").fetchone()[0]
        self.assertEqual(migrate_schema(self.db).applied_versions, ())
        self.assertFalse(self.db.in_transaction)
        self.assertEqual(self.db.execute("PRAGMA schema_version").fetchone()[0], cookie)
        self.assertEqual(self.objects(), after)
        self.assertEqual(verify_schema(self.db).schema_version, 26)
        self.assertEqual(read_ledger_instance_id(self.db), identity)
        current = all_rows(self.db)
        history = current.pop("ledger_schema")
        self.assertEqual(history[:-2], rows.pop("ledger_schema"))
        self.assertEqual([h[0] for h in history[-2:]], [25, 26])
        self.assertEqual({name: current[name] for name in rows}, rows)

    def test_fresh_and_upgraded_ledgers_require_the_same_index_without_read_repair(self):
        fresh = connect()
        self.addCleanup(fresh.close)
        initialize_schema(fresh)
        verify_calendar_index(fresh)
        migrate_schema(self.db)
        self.assertEqual({tuple(r) for r in fresh.execute("SELECT type,name,sql FROM sqlite_schema")}, self.objects())
        self.db.execute(f"DROP INDEX {INDEX_NAME}")
        with self.assertRaisesRegex(SpineValidationError, "missing required index"):
            verify_runtime_schema(self.db)
        self.assertNotIn(INDEX_NAME, {name for _, name, _ in self.objects()})

    def test_exact_rehearsed_index_can_be_adopted(self):
        from importlib import resources

        self.db.execute(resources.files("spine.ledger.migrations").joinpath("0025_calendar_bare_links.sql").read_text())
        before = self.objects()
        install_calendar_index(self.db, applied_at_utc=NOW)
        self.assertEqual(self.objects(), before)
        self.assertEqual(migrate_schema(self.db).applied_versions, (26,))

    def assert_rejected_without_repair(self, code):
        before = self.objects()
        for check in (verify_calendar_index, migrate_schema):
            with self.assertRaises(SpineValidationError) as err:
                check(self.db)
            self.assertEqual(err.exception.code, code)
            self.assertFalse(self.db.in_transaction)
            self.assertEqual(self.objects(), before)

    def test_name_collision_never_replaces_existing_object(self):
        self.db.execute(f"CREATE TABLE {INDEX_NAME}(protected_value TEXT)")
        self.assert_rejected_without_repair("ledger_schema_object_type_mismatch")

    def test_same_name_and_key_prefix_without_bare_predicate_are_not_sufficient(self):
        self.db.execute(
            f"CREATE INDEX {INDEX_NAME} ON coordination_item_relations(source_item_id,target_item_id,relation_id,relation_type) "
            "WHERE relation_status = 'active'"
        )
        self.assert_rejected_without_repair("ledger_schema_object_definition_mismatch")

    def test_refuses_unpinned_packaged_ddl_before_execution(self):
        before = self.objects()
        with patch("spine.ledger.calendar_index_migration.resources.files") as files:
            files.return_value.joinpath.return_value.read_text.return_value = "CREATE INDEX wrong ON subjects(display_name);"
            with self.assertRaises(SpineValidationError) as err:
                install_calendar_index(self.db, applied_at_utc=NOW)
        self.assertEqual(err.exception.code, "ledger_schema_object_definition_mismatch")
        self.assertFalse(self.db.in_transaction)
        self.assertEqual(self.objects(), before)

    def test_only_the_immediate_predecessor_is_accepted(self):
        for version in (22, 23):
            with self.subTest(version=version):
                previous = connect()
                self.addCleanup(previous.close)
                with patch("spine.ledger.sqlite.IMPLEMENTED_LEDGER_SCHEMA_VERSION", version):
                    initialize_schema(previous)
                with self.assertRaises(SpineValidationError) as err:
                    install_calendar_index(previous, applied_at_utc=NOW)
                self.assertEqual(err.exception.code, "ledger_schema_version_mismatch")
                self.assertFalse(previous.in_transaction)
                verify_runtime_schema(previous, expected_version=version)
                with self.assertRaisesRegex(SpineValidationError, "ledger_schema_missing_indexes"):
                    verify_calendar_index(previous)

    def test_schema_23_crosses_timezone_storage_before_calendar_index(self):
        previous = connect()
        self.addCleanup(previous.close)
        with patch("spine.ledger.sqlite.IMPLEMENTED_LEDGER_SCHEMA_VERSION", 23):
            initialize_schema(previous)
        insert_subject(previous, SUBJECT_ID, "Test owner")
        create_task_pair(previous)
        identity, before = read_ledger_instance_id(previous), all_rows(previous)
        self.assertNotIn("subject_timezone_revisions", before)
        result = migrate_schema(previous)
        self.assertEqual((result.before_version, result.applied_versions, result.after_version), (23, (24, 25, 26), 26))
        self.assertTrue(result.verified)
        self.assertEqual(read_ledger_instance_id(previous), identity)
        verify_calendar_index(previous)
        after = all_rows(previous)
        self.assertEqual(after["subject_timezone_revisions"], [])
        self.assertEqual([r[0] for r in after["ledger_schema"][-3:]], [24, 25, 26])
        after["ledger_schema"] = after["ledger_schema"][:-3]
        self.assertEqual({name: after[name] for name in before}, before)
        self.assertEqual(migrate_schema(previous).applied_versions, ())

    def test_post_ddl_failure_rolls_back_cleanly_and_allows_retry(self):
        self.populate()
        rows, objects = all_rows(self.db), self.objects()

        def fail_after_create(db, **kwargs):
            self.assertTrue(db.in_transaction)
            verify_calendar_index(db)
            raise RuntimeError("injected post-DDL failure")

        with (
            patch("spine.ledger.migrate.verify_schema", fail_after_create),
            self.assertRaisesRegex(RuntimeError, "injected"),
        ):
            migrate_schema(self.db)
        self.assertFalse(self.db.in_transaction)
        self.assertEqual(self.objects(), objects)
        self.assertEqual(all_rows(self.db), rows)
        self.assertEqual(self.db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        verify_runtime_schema(self.db, expected_version=24)
        self.assertEqual(migrate_schema(self.db).applied_versions, (25, 26))
        verify_calendar_index(self.db)

    def test_activation_cannot_take_over_an_outer_transaction(self):
        with self.db.atomic_command():
            self.db.execute("SAVEPOINT caller")
            with self.assertRaises(SpineValidationError):
                migrate_schema(self.db)
            self.assertTrue(self.db.in_transaction)
            self.db.execute("RELEASE caller")
        with self.assertRaises(SpineValidationError):
            verify_calendar_index(self.db)

    def test_rejects_disabled_foreign_keys_and_missing_predecessor_objects(self):
        self.db.execute("PRAGMA foreign_keys=OFF")
        with self.assertRaises(SpineValidationError):
            install_calendar_index(self.db, applied_at_utc=NOW)
        self.assertEqual(self.db.execute("PRAGMA foreign_keys").fetchone()[0], 0)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("DROP INDEX coordination_item_relations_active_unique")
        with self.assertRaises(SpineValidationError):
            migrate_schema(self.db)
        self.assertFalse(self.db.in_transaction)
        self.assertNotIn(INDEX_NAME, {name for _, name, _ in self.objects()})
