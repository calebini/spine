"""Private CAL3 storage rehearsal on disposable schema-23 ledgers only."""

import unittest
from unittest.mock import patch

from spine.core.errors import SpineValidationError
from spine.ledger import connect, create_item_relation, initialize_schema
from spine.ledger.calendar_index_migration import INDEX_NAME, install_calendar_index_candidate, verify_calendar_index
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.migrate import migrate_schema, verify_schema
from spine.ledger.preflight import current_schema_version, verify_runtime_schema
from tests.facet_storage_support import all_rows
from tests.test_ledger_supporting_sets import NOW, SUBJECT_ID, create_task_pair, insert_subject


class CalendarIndexMigrationTests(unittest.TestCase):
    def setUp(self):
        self.db = connect()
        self.addCleanup(self.db.close)
        initialize_schema(self.db)
        self.assertEqual(current_schema_version(self.db), 23)

    def objects(self):
        return {tuple(row) for row in self.db.execute("SELECT type,name,sql FROM sqlite_schema")}

    def populate(self):
        insert_subject(self.db, SUBJECT_ID, "Test owner")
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

    def test_explicit_install_changes_only_the_index_and_replay_is_a_no_op(self):
        self.populate()
        identity = read_ledger_instance_id(self.db)
        rows, objects = all_rows(self.db), self.objects()
        install_calendar_index_candidate(self.db)
        verify_calendar_index(self.db)
        after = self.objects()
        self.assertEqual(objects - after, set())
        self.assertEqual([(t, name) for t, name, _ in after - objects], [("index", INDEX_NAME)])
        cookie = self.db.execute("PRAGMA schema_version").fetchone()[0]
        install_calendar_index_candidate(self.db)
        self.assertFalse(self.db.in_transaction)
        self.assertEqual(self.db.execute("PRAGMA schema_version").fetchone()[0], cookie)
        self.assertEqual(self.objects(), after)
        self.assertEqual(verify_schema(self.db).schema_version, 23)
        self.assertEqual(read_ledger_instance_id(self.db), identity)
        self.assertEqual(all_rows(self.db), rows)

    def test_normal_initialization_preflight_and_migration_never_provision_the_candidate(self):
        initialize_schema(self.db)
        self.assertEqual(migrate_schema(self.db).applied_versions, ())
        verify_runtime_schema(self.db)
        with self.assertRaises(SpineValidationError) as err:
            verify_calendar_index(self.db)
        self.assertEqual(err.exception.code, "ledger_schema_missing_indexes")
        self.assertNotIn(INDEX_NAME, {name for _, name, _ in self.objects()})

    def assert_rejected_without_repair(self, code):
        before = self.objects()
        for check in (verify_calendar_index, install_calendar_index_candidate):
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
                install_calendar_index_candidate(self.db)
        self.assertEqual(err.exception.code, "ledger_schema_object_definition_mismatch")
        self.assertFalse(self.db.in_transaction)
        self.assertEqual(self.objects(), before)

    def test_only_the_released_predecessor_is_accepted(self):
        previous = connect()
        self.addCleanup(previous.close)
        with patch("spine.ledger.sqlite.IMPLEMENTED_LEDGER_SCHEMA_VERSION", 22):
            initialize_schema(previous)
        self.assertEqual(current_schema_version(previous), 22)
        with self.assertRaises(SpineValidationError) as err:
            install_calendar_index_candidate(previous)
        self.assertEqual(err.exception.code, "ledger_schema_version_mismatch")
        self.assertFalse(previous.in_transaction)
        verify_runtime_schema(previous, expected_version=22)

    def test_post_ddl_failure_rolls_back_cleanly_and_allows_retry(self):
        self.populate()
        rows, objects = all_rows(self.db), self.objects()

        def fail_after_create(db, **kwargs):
            self.assertTrue(db.in_transaction)
            verify_calendar_index(db)
            raise RuntimeError("injected post-DDL failure")

        with (
            patch("spine.ledger.calendar_index_migration.verify_schema", fail_after_create),
            self.assertRaisesRegex(RuntimeError, "injected"),
        ):
            install_calendar_index_candidate(self.db)
        self.assertFalse(self.db.in_transaction)
        self.assertEqual(self.objects(), objects)
        self.assertEqual(all_rows(self.db), rows)
        self.assertEqual(self.db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        verify_runtime_schema(self.db, expected_version=23)
        install_calendar_index_candidate(self.db)
        verify_calendar_index(self.db)

    def test_activation_cannot_take_over_an_outer_transaction(self):
        with self.db.atomic_command():
            self.db.execute("SAVEPOINT caller")
            with self.assertRaises(SpineValidationError):
                install_calendar_index_candidate(self.db)
            self.assertTrue(self.db.in_transaction)
            self.db.execute("RELEASE caller")
        with self.assertRaises(SpineValidationError):
            verify_calendar_index(self.db)

    def test_rejects_disabled_foreign_keys_and_missing_predecessor_objects(self):
        self.db.execute("PRAGMA foreign_keys=OFF")
        with self.assertRaises(SpineValidationError):
            install_calendar_index_candidate(self.db)
        self.assertEqual(self.db.execute("PRAGMA foreign_keys").fetchone()[0], 0)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("DROP INDEX coordination_item_relations_active_unique")
        with self.assertRaises(SpineValidationError):
            install_calendar_index_candidate(self.db)
        self.assertFalse(self.db.in_transaction)
        self.assertNotIn(INDEX_NAME, {name for _, name, _ in self.objects()})
