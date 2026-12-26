"""SPINE-114 private registration: isolated ordered steps and matched pre-upgrade backup."""

import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from spine import IMPLEMENTED_LEDGER_SCHEMA_VERSION
from spine.core.errors import SpineValidationError
from spine.ledger import connect
from spine.ledger import trusted_agent_travel_migration as travel
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.migrate import _available_migrations, _migrate_ordered, migrate_schema, verify_schema
from spine.ledger.preflight import current_schema_version, verify_runtime_schema
from spine.ledger.task_completion_capabilities import supports_restoration
from spine.ledger.trusted_agent_travel_storage import verify_private_storage
from tests import test_calendar_index_migration as calendar
from tests.test_task_completion_reminder_migration import objects
from tests.travel_operator import VECTORS, grant, operator, operator_db
from tests.travel_storage_rehearsal import AT, AUDIT, MESSAGES, SCHEDULE, TRAVEL, fresh_db, rows


def qualify(db, *, fresh=False):
    return travel.qualify_travel_chain(db, applied_at_utc=AT, initialize_if_empty=fresh)


class TravelChainTests(unittest.TestCase):
    def populated24(self):
        case = calendar.CalendarIndexMigrationTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        case.populate()
        verify_schema(case.db, expected_version=24)
        return case.db

    def test_candidate_is_not_a_release_and_does_not_change_default_migration(self):
        self.assertEqual(IMPLEMENTED_LEDGER_SCHEMA_VERSION, 25)
        self.assertEqual([v for v, _ in _available_migrations()], list(range(2, 26)))
        with closing(connect()) as db:
            with self.assertRaises(SpineValidationError):
                qualify(db)
            result = qualify(db, fresh=True)
            self.assertTrue(result.initialized and result.verified)
            self.assertEqual((result.before_version, result.applied_versions, result.after_version), (0, (26, 27, 28), 28))
            self.assertFalse(db.execute("SELECT 1 FROM access_grants").fetchall())
            self.assertFalse(db.execute("SELECT 1 FROM ledger_access_state").fetchall())
            before = objects(db), rows(db)
            for old in (verify_runtime_schema, migrate_schema):
                with self.assertRaises(SpineValidationError):
                    old(db)
            self.assertEqual(qualify(db).applied_versions, ())
            self.assertEqual((objects(db), rows(db)), before)
        with closing(connect()) as normal:
            self.assertEqual(migrate_schema(normal, initialize_if_empty=True).after_version, 25)
            self.assertFalse(supports_restoration(normal))
            self.assertEqual(qualify(normal).applied_versions, (26, 27, 28))

    def test_populated_24_wal_backup_matches_predecessor_and_reupgrade(self):
        original = self.populated24()
        identity = read_ledger_instance_id(original)
        before = rows(original)
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        live, backup, restored = (root / f"{stem}.sqlite" for stem in ("source", "snapshot", "restored"))
        with closing(connect(live)) as db, closing(connect(backup)) as target:
            original.backup(db)
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            db.backup(target)
        with closing(connect(backup)) as db:
            verify_schema(db, expected_version=24)
            self.assertEqual(read_ledger_instance_id(db), identity)
            self.assertEqual(rows(db), before)

        with closing(connect()) as fresh:
            qualify(fresh, fresh=True)
            expected_catalog = objects(fresh)
        for path in (live, restored):
            if path == restored:
                with closing(connect(backup)) as source, closing(connect(restored)) as target:
                    source.backup(target)
            with closing(connect(path)) as db:
                verify_schema(db, expected_version=24)
                self.assertEqual((objects(db), rows(db)), (objects(original), before))
                result = qualify(db)
                self.assertEqual((result.before_version, result.applied_versions, result.after_version), (24, (25, 26, 27, 28), 28))
                self.assertFalse(result.initialized)
            with closing(connect(path)) as db:
                self.assertEqual(qualify(db).applied_versions, ())
                self.assertEqual(read_ledger_instance_id(db), identity)
                self.assertEqual(objects(db), expected_catalog)
                after = rows(db)
                for table in (SCHEDULE, MESSAGES, TRAVEL):
                    self.assertEqual(after.pop(table), [])
                self.assertTrue(all(row[-1] is None for row in after[AUDIT]))
                after[AUDIT] = [row[:-1] for row in after[AUDIT]]
                after["ledger_schema"] = [row for row in after["ledger_schema"] if row[1] <= 24]
                self.assertEqual(after, before)
                self.assertEqual(verify_schema(db, expected_version=28).integrity_check, "ok")

    def test_bad_predecessors_or_missing_steps_never_upgrade(self):
        for sql in (
            "CREATE INDEX unexpected ON access_grants(status)",
            "CREATE TEMP VIEW shadow AS SELECT * FROM access_grants",
            "DELETE FROM ledger_schema WHERE schema_version=26",
            "INSERT INTO ledger_schema VALUES(29,'2026-12-23T00:00:00Z')",
        ):
            with self.subTest(sql=sql), closing(fresh_db()) as db:
                with db:
                    db.execute(sql)
                before = objects(db), rows(db)
                with self.assertRaises(SpineValidationError):
                    qualify(db)
                self.assertEqual((objects(db), rows(db)), before)
        db = self.populated24()
        before = objects(db), rows(db)
        with patch.object(travel, "_DDL", "0" * 64), self.assertRaisesRegex(SpineValidationError, "packaged travel DDL"):
            qualify(db)
        with self.assertRaisesRegex(SpineValidationError, "continuous"):
            _migrate_ordered(db, initialize_if_empty=False, verify=True, candidates=((27, self.fail),))
        self.assertEqual((objects(db), rows(db)), before)

    def test_tail_failure_preserves_completed_steps_and_resumes_at_27(self):
        db = self.populated24()
        # A chain is one transaction per migration, NOT one large transaction.
        with (
            patch("spine.ledger.trusted_agent_travel_storage.verify_runtime_schema", side_effect=RuntimeError("tail")),
            self.assertRaisesRegex(RuntimeError, "tail"),
        ):
            qualify(db)
        self.assertEqual(current_schema_version(db), 27)
        verify_schema(db, expected_version=27)
        self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertFalse(db.in_transaction)
        self.assertEqual(qualify(db).applied_versions, (28,))

    def test_restart_requires_private_admission_before_revocation(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / "operator.sqlite"
        with closing(operator_db()) as db, closing(connect(path)) as target:
            grant(db)
            db.backup(target)
        with closing(connect(path)) as reopened:
            self.assertFalse(getattr(reopened, "_recurring_tasks_enabled", False))
            self.assertEqual(qualify(reopened).applied_versions, ())
            local = operator(reopened)
            command = {
                **VECTORS["apply"],
                "command_id": "revoke-travel",
                "expected_access_epoch": "10",
                "plan": local.plan(VECTORS["revoke"]),
            }
            self.assertEqual(local.apply(command)["results"][0]["effect"], "revoked")
        with closing(connect(path)) as db:
            qualify(db)
            with db.atomic_command(write=False):
                verify_private_storage(db)
            self.assertTrue(operator(db).apply(command)["replayed"])
