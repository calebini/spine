"""SPINE-114: real SQLite upgrade/rollback on synthetic SPINE-113 history only."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from spine.commands.subject_timezones import update
from spine.core.errors import SpineValidationError
from spine.ledger import connect, initialize_schema
from spine.ledger import trusted_agent_timezone_evidence as evidence
from spine.ledger.migrate import verify_schema
from spine.ledger.preflight import verify_runtime_schema
from spine.ledger.subject_timezone_migration import verify_timezone_grants
from spine.ledger.task_completion_migration import install_restoration_candidate
from tests import test_trusted_agent_timezone_storage as predecessor
from tests.test_subject_timezone_management import ADMIN, SELF, body, period
from tests.test_subject_timezone_migration import revoke, root, seal
from tests.test_task_completion_reminder_migration import objects
from tests.travel_grant_rehearsal import verify_grants
from tests.travel_history_rehearsal import seed_travel, verify_travel_history
from tests.travel_storage_rehearsal import AT, AUDIT, MESSAGES, SCHEDULE, TRAVEL, fresh_db, rows, upgrade


def local_withdrawal(db):
    request = body("withdraw", 2, {"kind": "withdraw_period", "period_id": "visit"}, access=ADMIN)
    return update(db, request, access=ADMIN)


def populated(test):
    """Reuse the actual 27 fixture, not a second hand-written schedule schema."""
    case = predecessor.RestrictedEvidenceTests()
    test.addCleanup(case.doCleanups)
    with patch("spine.ledger.identity.secrets.token_hex", return_value="a" * 64):
        case.setUp()
    db = case.db
    case.case.trip()
    case.write()
    case.write("ref_direct", confirm=False)
    correction = period("visit", "2026-08-13T00:00:00Z", "2026-08-18T00:00:00Z", "correct_period")
    test.assertFalse(update(db, body("unchanged", 2, correction), access=SELF)["changed"])
    test.assertTrue(local_withdrawal(db)["changed"])
    with db:
        for grant in ("active", "retired"):
            root(db, grant)
            db.execute("INSERT INTO access_grant_operations VALUES (?,1,'subject_timezone.use')", (grant,))
            seal(db, grant)
        revoke(db, "retired")
    verify_schema(db, expected_version=27)
    return case


def state(db):
    return objects(db), rows(db)


def claims(db):
    return [evidence.by_message(db, ("ref_gateway", "ref_testroom", m)) for m in ("ref_question", "ref_yes", "ref_direct")]


class Injected(Exception):
    pass


class StorageTransitionTests(unittest.TestCase):
    def test_exact_parent_fresh_and_populated_upgrade(self):
        with closing(connect()) as wrong:
            initialize_schema(wrong)
            for version in (25, 26):
                if version == 26:
                    install_restoration_candidate(wrong, applied_at_utc=AT)
                before = state(wrong)
                with self.assertRaises(SpineValidationError):
                    upgrade(wrong)
                self.assertEqual(state(wrong), before)

        db = populated(self).db
        before = rows(db)
        self.assertEqual(len(before["access_grant_revisions"]), 3)
        self.assertEqual(len(before[AUDIT]), 4)
        self.assertTrue(before["work_instances"])
        self.assertEqual(len(before[MESSAGES]), 3)
        self.assertEqual(len(before[SCHEDULE]), 2)
        saved = claims(db)
        self.assertEqual(saved[0], saved[1])
        self.assertIsNotNone(saved[0]["confirmation"])
        self.assertIsNone(saved[2]["confirmation"])
        with closing(fresh_db()) as fresh:
            upgrade(fresh)
            upgrade(db)
            self.assertEqual(objects(db), objects(fresh))
            for table in (AUDIT, SCHEDULE, TRAVEL, MESSAGES, "access_grants"):
                self.assertIsNone(fresh.execute(f"SELECT 1 FROM {table}").fetchone())
        self.assertEqual(claims(db), saved)
        self.assertEqual([tuple(r) for r in db.execute("PRAGMA foreign_key_check")], [])
        self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        after = rows(db)
        self.assertEqual(after.pop(TRAVEL), [])
        self.assertTrue(all(r[-1] is None for r in after[AUDIT]))
        self.assertTrue(all(r[-2:] == (r[3], None) for r in after[MESSAGES]))
        after[AUDIT] = [r[:-1] for r in after[AUDIT]]
        after[MESSAGES] = [r[:-2] for r in after[MESSAGES]]
        self.assertEqual(set(after["ledger_schema"]) - set(before["ledger_schema"]), {(28, 28, AT)})
        after["ledger_schema"].remove((28, 28, AT))
        self.assertEqual(after, before)
        # A registered candidate marker is not a public release or a 27.
        verify_schema(db, expected_version=28)
        with self.assertRaises(SpineValidationError):
            verify_runtime_schema(db)
        with self.assertRaises(SpineValidationError):
            verify_runtime_schema(db, expected_version=27)
        with self.assertRaises(SpineValidationError):
            upgrade(db)

    def test_legacy_schedule_blocks_travel_even_on_second_claim(self):
        case = populated(self)
        db = case.db

        # A schema-27 origin wins even over a different sender's approval.
        def other_sender(actor, _):
            actor["requester"]["sender_ref"] = actor["origin"]["sender_ref"] = "ref_sender_b"

        cid = case.write("ref_trip0_approval", confirm=False, modify=other_sender)
        winner = evidence.lookup(db, cid)
        upgrade(db)
        before = state(db)
        db.execute("BEGIN IMMEDIATE")
        try:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable shared message"):
                seed_travel(db, only_add=True)
            # Statement atomicity before the caller rolls back the outer transaction.
            self.assertFalse(db.execute(f"SELECT 1 FROM {TRAVEL}").fetchone())
            self.assertFalse(db.execute(f"SELECT 1 FROM {MESSAGES} WHERE message_ref='ref_trip0_origin'").fetchone())
        finally:
            db.rollback()
        self.assertEqual(state(db), before)
        self.assertEqual(evidence.by_message(db, ("ref_gateway", "ref_testroom", "ref_trip0_approval")), winner)

    def test_travel_blocks_later_schedule_in_either_role_but_not_unrelated_messages(self):
        case = populated(self)
        db = case.db
        upgrade(db)
        saved = claims(db)
        withdrawal = local_withdrawal(db)
        prior = rows(db)
        with db:
            seed_travel(db)
        verify_timezone_grants(db)
        verify_grants(db)
        verify_travel_history(db)
        self.assertEqual(local_withdrawal(db), withdrawal)
        before = state(db)
        for table in (SCHEDULE, "subject_timezone_resolutions", "coordination_items", "work_instances", "side_effect_attempts"):
            self.assertEqual(before[1][table], prior[table])
        with self.assertRaisesRegex(sqlite3.IntegrityError, "Agent evidence constraint failed"):
            case.write("ref_trip0_approval", confirm=False)
        self.assertEqual(state(db), before)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "Agent evidence constraint failed"):
            case.write("ref_distinct", modify=lambda _, follow: follow["observation"].update(message_ref="ref_trip0_origin"))
        self.assertEqual(state(db), before)
        # The old, scheduling-only decoder must not misclassify a travel receipt.
        with self.assertRaises(SpineValidationError):
            evidence.by_message(db, ("ref_gateway", "ref_testroom", "ref_trip0_origin"))
        cid = case.write("ref_distinct", modify=lambda _, follow: follow["observation"].update(message_ref="ref_distinct_yes"))
        for message in ("ref_distinct", "ref_distinct_yes"):
            self.assertEqual(evidence.by_message(db, ("ref_gateway", "ref_testroom", message)), evidence.lookup(db, cid))
        self.assertEqual(claims(db), saved)
        verify_travel_history(db)
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_shared_keys_and_positive_markers_with_both_lanes_present(self):
        db = populated(self).db
        upgrade(db)
        with db:
            seed_travel(db)
        before = state(db)
        self.assertEqual(db.execute("PRAGMA recursive_triggers").fetchone()[0], 0)
        for table in (AUDIT, SCHEDULE, TRAVEL, MESSAGES):
            for sql in (
                f"UPDATE {table} SET command_receipt_id=command_receipt_id",
                f"DELETE FROM {table}",
                f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}",
            ):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError), db:
                    db.execute(sql)
        # Try each unique key separately. REPLACE must not silently evict an old row.
        for column in ("command_receipt_id", "command_id", "receipt_ref"):
            fields = [k if k == column else "'new'" for k in ("command_receipt_id", "command_id", "receipt_ref")]
            with self.subTest(key=column), self.assertRaisesRegex(sqlite3.IntegrityError, "immutable travel link"), db:
                db.execute(f"INSERT OR REPLACE INTO {TRAVEL} SELECT {','.join(fields)},evidence_json FROM {TRAVEL} LIMIT 1")
        for sql, reason in (
            (
                f"INSERT OR REPLACE INTO {AUDIT}(rowid,audit_id,command_receipt_id) SELECT rowid,'new','new' FROM {AUDIT} LIMIT 1",
                "immutable audit rowid",
            ),
            (
                f"INSERT OR REPLACE INTO {MESSAGES} SELECT 'g','c','new',command_receipt_id,role,NULL,travel_receipt_id"
                f" FROM {MESSAGES} WHERE travel_receipt_id IS NOT NULL LIMIT 1",
                "immutable shared message",
            ),
            (
                f"INSERT INTO web_receipt_links(command_receipt_id,command_id) SELECT command_receipt_id,command_id FROM {TRAVEL}",
                "incompatible receipt lane",
            ),
            (
                f"INSERT INTO subject_timezone_resolutions(command_receipt_id) SELECT command_receipt_id FROM {TRAVEL}",
                "incompatible receipt lane",
            ),
        ):
            with self.subTest(sql=sql), self.assertRaisesRegex(sqlite3.IntegrityError, reason), db:
                db.execute(sql)
        # The immediate schedule has exactly one role. Try to invent its second one.
        rid = db.execute(f"SELECT command_receipt_id FROM {MESSAGES} WHERE message_ref='ref_direct'").fetchone()[0]
        trip = db.execute(f"SELECT command_receipt_id FROM {TRAVEL} LIMIT 1").fetchone()[0]
        for schedule, travel, reason in (
            (None, None, "CHECK"),
            (None, trip, "CHECK"),
            (None, rid, "FOREIGN KEY"),
            (rid, None, "unexpected confirmation"),
            (rid, trip, "unexpected confirmation"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(sqlite3.IntegrityError, reason), db:
                db.execute(f"INSERT INTO {MESSAGES} VALUES ('g','c','new',?,'confirmation',?,?)", (rid, schedule, travel))
        self.assertEqual(state(db), before)
        for table, key in (
            (MESSAGES, "integration_ref=? AND conversation_ref=? AND message_ref=?"),
            (MESSAGES, "command_receipt_id=?"),
            (TRAVEL, "command_id=?"),
            (TRAVEL, "command_receipt_id=?"),
            (TRAVEL, "receipt_ref=?"),
            ("subject_timezone_periods", "subject_id=? AND period_id=?"),
        ):
            plan = db.execute(f"EXPLAIN QUERY PLAN SELECT * FROM {table} WHERE {key}", ("fixture",) * key.count("?"))
            self.assertIn(f"SEARCH {table} USING", plan.fetchone()[3])

    def test_schema_or_fk_clean_history_drift_blocks_upgrade(self):
        db = populated(self).db
        guard = "trusted_agent_timezone_messages_delete"
        ddl = db.execute("SELECT sql FROM sqlite_schema WHERE name=?", (guard,)).fetchone()[0]
        with db:
            db.execute(f"DROP TRIGGER {guard}")
            db.execute(f"DELETE FROM {MESSAGES} WHERE role='confirmation'")
            db.execute(ddl)
        verify_runtime_schema(db, expected_version=27)
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        before = state(db)
        with self.assertRaises(SpineValidationError):
            upgrade(db)
        self.assertEqual(state(db), before)
        self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        with closing(fresh_db()) as db:
            db.execute("DROP INDEX access_grants_resource")
            before = state(db)
            with self.assertRaisesRegex(SpineValidationError, "ledger_schema_missing_indexes"):
                upgrade(db)
            self.assertEqual(state(db), before)

    def test_reopen_after_every_write_gate_and_rejected_commit_then_retry(self):
        fixture = populated(self).db
        original = state(fixture)
        saved = claims(fixture)
        withdrawal = local_withdrawal(fixture)
        steps = []
        with closing(connect()) as control:
            fixture.backup(control)
            upgrade(control, steps.append)
            successor = state(control)
        self.assertTrue(any(step.startswith(f"write:INSERT INTO main.{MESSAGES}(") for step in steps))
        self.assertIn("parity", steps)
        self.assertEqual(steps[-4:], ["write:INSERT INTO main.ledger_schema", "catalog", "deep verification", "before commit"])
        for index, fail_at in enumerate([*steps, "commit"]):
            with self.subTest(index=index, step=fail_at), tempfile.TemporaryDirectory() as root:
                path = Path(root) / "recovery.sqlite"
                with closing(connect(path)) as target:
                    fixture.backup(target)
                # Reopen so Spine installs the same connection-local guards as a populated ledger.
                with closing(connect(path)) as db:
                    self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "wal")
                    self.interrupt_upgrade(db, steps, index)
                with closing(connect(path)) as restored:
                    self.assertEqual(state(restored), original)
                    verify_schema(restored, expected_version=27)
                    self.assertEqual(claims(restored), saved)
                    self.assertEqual(local_withdrawal(restored), withdrawal)
                    with self.assertRaises(sqlite3.IntegrityError), restored:
                        restored.execute(f"DELETE FROM {MESSAGES}")
                    with self.assertRaises(sqlite3.IntegrityError), restored:
                        restored.execute("DELETE FROM access_grants WHERE grant_id='retired'")
                    upgrade(restored)
                with closing(connect(path)) as retried:
                    self.assertEqual(state(retried), successor)
                    self.assertEqual(claims(retried), saved)
                    self.assertEqual(local_withdrawal(retried), withdrawal)
                    self.assertEqual(retried.execute("PRAGMA foreign_key_check").fetchall(), [])

    def interrupt_upgrade(self, db, steps, index):
        reached = []

        def interrupt(step):
            reached.append(step)
            if len(reached) - 1 == index:
                raise Injected(step)

        if index == len(steps):
            # The checked connection reinstalls its authorizer just before COMMIT.
            authorize = db._authorize_commit

            def deny_commit(action, arg, *other):
                if action == sqlite3.SQLITE_TRANSACTION and arg == "COMMIT":
                    return sqlite3.SQLITE_DENY
                return authorize(action, arg, *other)

            with patch.object(db, "_authorize_commit", deny_commit), self.assertRaises(sqlite3.DatabaseError) as fault:
                upgrade(db, interrupt)
            self.assertEqual(fault.exception.sqlite_errorcode, sqlite3.SQLITE_AUTH)
        else:
            with self.assertRaises(Injected):
                upgrade(db, interrupt)
        self.assertEqual(reached, steps[: index + 1])
        self.assertFalse(db.in_transaction)
        self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertFalse(db.execute("SELECT 1 FROM sqlite_temp_schema WHERE name LIKE 'old_%'").fetchall())
