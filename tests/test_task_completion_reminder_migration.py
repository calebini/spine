"""Rehearse the schema-21 upgrade with finite reminder history, without any send."""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from spine.commands import CommandContext, handle
from spine.ledger import connect, initialize_schema
from spine.ledger.migrate import migrate_schema, verify_schema
from spine.ledger.preflight import verify_runtime_schema
from spine.services.attempts import prepare_work_attempt, record_attempt_success
from spine.services.work import cancel_work, list_eligible_work, start_work, succeed_work
from tests import test_schedule_show_command as finite

AT = "2026-08-14T13:59:00Z"


def objects(db):
    return [tuple(row) for row in db.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name"
    )]


def old_columns(db):
    # Preserve values of all old columns, including JSON evidence and empty tables.
    # New family-specific columns may legitimately be present after migration.
    return {name: [r[1] for r in db.execute(f'PRAGMA table_info("{name}")')]
            for kind, name, _, _ in objects(db) if kind == "table"}


def old_data(db, columns):
    result = {}
    for table, names in columns.items():
        projection = ",".join(f'"{name}"' for name in names)
        query = f'SELECT {projection} FROM "{table}"'
        if table == "ledger_schema":
            query += " WHERE schema_version <= 21"
        result[table] = [tuple(row) for row in db.execute(f"{query} ORDER BY {projection}")]
    return result


class TaskCompletionMigrationTests(unittest.TestCase):
    def setUp(self):
        # This is the TC1 populated 21 -> 22 (including rollback) witness.
        # Keep exercising that exact checkpoint after the active schema advances.
        for field in ("spine.ledger.migrate.CURRENT_SCHEMA_VERSION", "spine.ledger.preflight.CURRENT_SCHEMA_VERSION",
                      "spine.ledger.sqlite.IMPLEMENTED_LEDGER_SCHEMA_VERSION", "spine.commands.core.IMPLEMENTED_LEDGER_SCHEMA_VERSION"):
            self.enterContext(patch(field, 22))
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / "disposable.sqlite"
        self.db = connect(self.path)
        self.addCleanup(self.db.close)
        with patch("spine.ledger.sqlite.IMPLEMENTED_LEDGER_SCHEMA_VERSION", 21):
            initialize_schema(self.db)
        verify_runtime_schema(self.db, expected_version=21)
        ctx = CommandContext(ledger=self.db)
        fixture = finite.ScheduleShowCommandTests()
        fixture._bootstrap(ctx)
        history = fixture._schedule_request(command_id="migration-history")
        # A v2 bounded create guards its replay against later attempts on its
        # original work. Keep a second untouched command as the replay canary.
        self.request = fixture._schedule_request(command_id="migration-replay")
        with patch("spine.commands.core.IMPLEMENTED_LEDGER_SCHEMA_VERSION", 21):
            created = handle("schedule.create", history, ctx)
            replayable = handle("schedule.create", self.request, ctx)
        self.assertTrue(created["ok"], created)
        self.assertTrue(replayable["ok"], replayable)
        self.receipt = replayable["receipt"]
        keys = created["materialization"]["work_instance_ids"]
        self.assertEqual(len(keys), 6)
        self.succeeded, self.cancelled, self.pending = keys[:3]
        self.gate = self.admit(self.db, self.succeeded)
        record_attempt_success(self.db, attempt_id=self.gate.attempt.attempt_id, completed_at_utc=AT)
        succeed_work(self.db, work_instance_id=self.succeeded, succeeded_at_utc=AT, reason_code="delivered")
        cancel_work(self.db, work_instance_id=self.cancelled, cancelled_at_utc=AT,
                    reason_code="notification_policy_disabled")
        self.db.commit()
        self.columns = old_columns(self.db)
        self.before = old_data(self.db, self.columns)
        self.schema = objects(self.db)

    @staticmethod
    def admit(db, work_id):
        start_work(db, work_instance_id=work_id, started_at_utc=AT)
        return prepare_work_attempt(
            db, work_instance_id=work_id, adapter_name="openclaw", attempted_at_utc=AT,
            request_envelope={"body": "Offline finite reminder fixture"},
            idempotency_key=f"migration-attempt-{work_id}",
        )

    def test_populated_upgrade_preserves_ledger_replay_and_pending_work(self):
        result = migrate_schema(self.db)
        self.assertEqual((result.before_version, result.applied_versions, result.after_version), (21, (22,), 22))
        self.assertTrue(result.verified)
        fresh = connect()
        self.addCleanup(fresh.close)
        initialize_schema(fresh)
        self.assertEqual(objects(self.db), objects(fresh))
        self.assertEqual(old_data(self.db, self.columns), self.before)

        # Reopen as the upgraded runtime would; no connection-local migration
        # state may be necessary to read, replay, or attempt existing finite work.
        db = connect(self.path)
        self.addCleanup(db.close)
        verification = verify_schema(db)
        self.assertEqual((verification.integrity_check, verification.foreign_key_errors), ("ok", 0))
        self.assertEqual(migrate_schema(db).applied_versions, ())
        replay = handle("schedule.create", self.request, CommandContext(ledger=db))
        self.assertTrue(replay["ok"], replay)
        self.assertEqual((replay["effect"], replay["receipt"]), ("schedule_create_replay", self.receipt))
        self.assertEqual(old_data(db, self.columns), self.before)
        eligible = {row["work_instance_id"] for row in list_eligible_work(db, now_utc=AT)}
        self.assertIn(self.pending, eligible)
        self.assertTrue(eligible.isdisjoint({self.succeeded, self.cancelled}))
        gate = self.admit(db, self.pending)
        self.assertTrue(gate.may_start_external_write)
        self.assertNotIn(self.pending, {row["work_instance_id"] for row in list_eligible_work(db, now_utc=AT)})
        # The real adapter is never invoked. The two durable attempts belong to
        # distinct original work rows; migration itself authored neither one.
        owners = db.execute("SELECT work_instance_id FROM side_effect_attempts").fetchall()
        self.assertCountEqual([row[0] for row in owners], [self.succeeded, self.pending])

    def test_late_fault_restores_populated_predecessor_and_usable_connection(self):
        # Authorizer injects a real SQLite failure at the final version insert,
        # after schema replacement, rather than mocking the migration itself.
        failed = []

        def deny_version_insert(action, table, column, database, source):
            if action == sqlite3.SQLITE_INSERT and table == "ledger_schema":
                failed.append(table)
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        self.db.set_authorizer(deny_version_insert)
        try:
            with self.assertRaises(sqlite3.DatabaseError):
                migrate_schema(self.db)
        finally:
            self.db.set_authorizer(None)
        self.assertEqual(failed, ["ledger_schema"])
        self.assertFalse(self.db.in_transaction)
        self.assertEqual(self.db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        verify_runtime_schema(self.db, expected_version=21)
        self.assertEqual(objects(self.db), self.schema)
        self.assertEqual(old_data(self.db, self.columns), self.before)
        with patch("spine.commands.core.IMPLEMENTED_LEDGER_SCHEMA_VERSION", 21):
            replay = handle("schedule.create", self.request, CommandContext(ledger=self.db))
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(replay["receipt"], self.receipt)
        self.assertEqual(migrate_schema(self.db).applied_versions, (22,))

    def test_upgraded_finite_rows_keep_original_guards(self):
        migrate_schema(self.db)
        # None of the new nullable fields make an old opportunity anchorless,
        # give finite timing a lifecycle start, or relax its unique route binding.
        with self.assertRaises(sqlite3.IntegrityError), self.db:
            self.db.execute("UPDATE work_instances SET target_scheduled_fact=NULL WHERE work_instance_id=?",
                            (self.pending,))
        with self.assertRaises(sqlite3.IntegrityError), self.db:
            self.db.execute("UPDATE notification_schedules SET start_at_utc=?", (AT,))
        columns = old_columns(self.db)["work_instances"]
        projection = ", ".join("'duplicate-finite-id'" if name == "work_instance_id"
                               else f'"{name}"' for name in columns)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "UNIQUE"), self.db:
            self.db.execute(f"INSERT INTO work_instances SELECT {projection} FROM work_instances "
                            "WHERE work_instance_id=?", (self.pending,))
        self.assertEqual(old_data(self.db, self.columns), self.before)
