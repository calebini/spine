"""TA1 on disposable ledgers, with the frozen reminder candidate as sole parent."""

import sqlite3
import unittest
from dataclasses import replace
from unittest.mock import patch

from spine.commands import subject_timezone_schedule as schedule
from spine.core.errors import SpineValidationError
from spine.ledger import connect, initialize_schema
from spine.ledger import trusted_agent_timezone_evidence as evidence
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.migrate import migrate_schema, verify_schema
from spine.ledger.preflight import current_schema_version, verify_runtime_schema
from spine.ledger.task_completion_migration import install_restoration_candidate
from spine.ledger.trusted_agent_timezone_migration import install_agent_timezone_candidate
from spine.services.attempts import prepare_work_attempt
from spine.services.work import start_work
from tests import test_subject_timezone_schedule as local
from tests.test_task_completion_reminder_migration import objects
from tests.test_trusted_agent_timezone_contracts import FIXTURES, command_id, load

AT = "2026-08-14T06:00:00Z"
LINKS = "trusted_agent_timezone_links"
MESSAGES = "trusted_agent_timezone_messages"


def snapshot(db):
    """Include the two WITHOUT ROWID relations as well as all existing ledger rows."""
    return {
        table: sorted((tuple(row) for row in db.execute(f'SELECT * FROM "{table}"')), key=repr)
        for kind, table, _, _ in objects(db) if kind == "table" and not table.startswith("sqlite_")
    }


def upgrade(db):
    install_agent_timezone_candidate(db, applied_at_utc=AT)


class StorageMigrationTests(unittest.TestCase):
    def setUp(self):
        case = local.TimezoneCreateTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        self.db = case.db
        # A pre-existing command can have the *exact* derived ID, not just its prefix.
        actor = load(FIXTURES / "wire.json")["create"]["initiator"]
        actor["binding"]["ledger_instance_id"] = read_ledger_instance_id(self.db)
        self.legacy_id = command_id(actor)
        case.event["command_id"] = self.legacy_id
        case.invoke(case.event)
        work_id = self.db.execute("SELECT work_instance_id FROM work_instances ORDER BY eligible_at_utc LIMIT 1").fetchone()[0]
        with self.db:
            start_work(self.db, work_instance_id=work_id, started_at_utc=AT)
            gate = prepare_work_attempt(
                self.db, work_instance_id=work_id, adapter_name="openclaw", attempted_at_utc=AT,
                request_envelope={"body": "Offline migration fixture"}, idempotency_key="test-upgrade",
            )
            self.assertTrue(gate.may_start_external_write)  # deliberately no adapter

    def test_exact_predecessor_and_complete_preservation_including_prefixed_id(self):
        db = self.db
        with self.assertRaises(SpineValidationError):
            upgrade(db)  # 25 cannot skip 26
        install_restoration_candidate(db, applied_at_utc=AT)
        verify_schema(db, expected_version=26)
        self.assertFalse(evidence.is_agent_receipt(db, self.legacy_id))
        before = snapshot(db)
        self.assertTrue(before["side_effect_attempts"])
        self.assertTrue(before["subject_timezone_resolutions"])
        backup = connect()
        self.addCleanup(backup.close)
        db.backup(backup)
        upgrade(db)
        expected = dict(before)
        expected["ledger_schema"] = sorted([*before["ledger_schema"], (27, AT)], key=repr)
        expected["subject_timezone_resolutions"] = [(*row, None) for row in before["subject_timezone_resolutions"]]
        expected.update({LINKS: [], MESSAGES: []})
        self.assertEqual(snapshot(db), expected)
        self.assertFalse(evidence.is_agent_receipt(db, self.legacy_id))
        with self.assertRaises(SpineValidationError):
            evidence.lookup(db, self.legacy_id)
        with self.assertRaises(sqlite3.IntegrityError), db:
            db.execute("UPDATE subject_timezone_resolutions SET agent_link_receipt_id=command_receipt_id")
        with self.assertRaisesRegex(SpineValidationError, "ledger_schema_unsupported"):
            migrate_schema(db)
        with self.assertRaises(SpineValidationError):
            verify_runtime_schema(db, expected_version=26)
        fresh = connect()
        self.addCleanup(fresh.close)
        initialize_schema(fresh)
        install_restoration_candidate(fresh, applied_at_utc=AT)
        upgrade(fresh)
        self.assertEqual(objects(db), objects(fresh))
        restored = connect()
        self.addCleanup(restored.close)
        backup.backup(restored)
        verify_schema(restored, expected_version=26)
        self.assertEqual(snapshot(restored), before)
        upgrade(restored)
        self.assertEqual(snapshot(restored), expected)

    def test_late_fault_rolls_back_ddl_marker_and_version_then_allows_retry(self):
        db = self.db
        install_restoration_candidate(db, applied_at_utc=AT)
        before = objects(db), snapshot(db)

        def late_fault(connection, **kwargs):
            verify_schema(connection, **kwargs)
            self.assertEqual(kwargs["expected_version"], 27)
            raise RuntimeError("after deep verification")

        with patch("spine.ledger.migrate.verify_schema", late_fault), self.assertRaisesRegex(RuntimeError, "after deep"):
            upgrade(db)
        self.assertFalse(db.in_transaction)
        self.assertEqual((objects(db), snapshot(db)), before)
        verify_schema(db, expected_version=26)
        upgrade(db)
        self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        db.execute("DROP TRIGGER trusted_agent_timezone_messages_delete")
        with self.assertRaises(SpineValidationError):
            verify_runtime_schema(db, expected_version=27)


class RestrictedEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.case = local.TimezoneCreateTests()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.db = self.case.db
        at = self.case.event["created_at_utc"]
        with self.db:
            self.db.execute(
                """INSERT INTO delivery_targets VALUES
                   ('whatsapp-crew','subject_group',NULL,'crew','whatsapp','openclaw',NULL,'crew@example',NULL,'active',?,?)""",
                (at, at),
            )
        self.case.event["delivery"] = {
            "recipient_kind": "subject_group", "recipient_group_id": "crew", "channel": "whatsapp",
            "target": {"resolution": "explicit", "delivery_target_id": "whatsapp-crew"},
        }
        install_restoration_candidate(self.db, applied_at_utc=AT)
        upgrade(self.db)
        self.db.execute("PRAGMA recursive_triggers=OFF")

    def write(self, message="ref_question", *, confirm=True, modify=None, marker_only=False):
        """Supply the TA1 storage boundary inside an actual v6 item transaction, without any host."""
        call = load(FIXTURES / "wire.json")["create"]
        actor = call["initiator"]
        at = self.case.event["created_at_utc"]
        actor["binding"].update(ledger_instance_id=read_ledger_instance_id(self.db), agent_subject_id="owner", owner_group_id="crew")
        actor["origin"].update(occurred_at_utc=at, message_ref=message)
        cid = command_id(actor)
        follow = call["confirmation"] if confirm else None
        if follow:
            follow["confirms_command_id"] = cid
            follow["observation"]["occurred_at_utc"] = at
        else:
            actor["instruction"] = "schedule"
        request = dict(self.case.event, command_id=cid)
        store_resolution = schedule.evidence.persist

        def store(db, receipt, answer):
            store_resolution(db, receipt, answer, agent=True)
            if marker_only:
                return
            owner = (receipt["item_id"], cid, 1, "subject_group", None, "crew", None, cid)
            db.execute("INSERT INTO item_access_owners VALUES (?,?,?,?,?,?,?,?)", owner)
            db.execute("INSERT INTO item_access_owner_revisions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (*owner, at, "owner", receipt["command_receipt_id"]))
            if modify:
                modify(actor, follow)
            evidence.persist(db, receipt, actor, follow)

        context = replace(self.case.fixture.context, subject_timezone_admission=self.case.caller)
        # This fixture inserts at the storage seam on both private layouts.
        version = current_schema_version(self.db)
        self.assertIn(version, (27, 28))
        with patch.object(schedule.core, "IMPLEMENTED_LEDGER_SCHEMA_VERSION", version), patch.object(schedule.evidence, "persist", store):
            schedule.execute(self.db, "schedule.create", request, context, self.case.caller)
        return cid

    def test_paired_and_immediate_claims_have_exact_immutable_indexed_coverage(self):
        db = self.db
        self.assertIsNone(evidence.lookup(db, "missing"))
        cid = self.write()
        self.assertTrue(evidence.is_agent_receipt(db, cid))
        stored = evidence.lookup(db, cid)
        for message in ("ref_question", "ref_yes"):
            self.assertEqual(evidence.by_message(db, ("ref_gateway", "ref_testroom", message)), stored)
        self.assertIsNone(evidence.by_message(db, ("ref_gateway", "ref_other", "ref_yes")))
        direct = evidence.lookup(db, self.write("ref_immediate", confirm=False))
        self.assertIsNone(direct["confirmation"])
        self.assertEqual(db.execute(f"SELECT count(*) FROM {MESSAGES}").fetchone()[0], 3)
        verify_schema(db, expected_version=27)
        for table, field in ((LINKS, "command_id"), (MESSAGES, "role")):
            for sql in (f"UPDATE {table} SET {field}={field}", f"DELETE FROM {table}",
                        f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}"):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError), db:
                    db.execute(sql)
        for table, projection in (
            (LINKS, "'different',command_id,attribution_json"),
            (LINKS, "command_receipt_id,'different',attribution_json"),
            (MESSAGES, "integration_ref,conversation_ref,'ref_other',command_receipt_id,role"),
            (MESSAGES, "integration_ref,conversation_ref,message_ref,'different',role"),
        ):
            with self.subTest(projection=projection), self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"), db:
                db.execute(f"INSERT OR REPLACE INTO {table} SELECT {projection} FROM {table} LIMIT 1")
        for rid, command in (("other", cid), (stored["command_receipt_id"], "other")):
            with self.subTest(command=command), self.assertRaisesRegex(sqlite3.IntegrityError, "incompatible receipt lane"), db:
                db.execute("INSERT INTO web_receipt_links(command_receipt_id,command_id) VALUES (?,?)", (rid, command))
        self.assertEqual(evidence.lookup(db, cid), stored)

    def test_hot_lookup_statements_seek_by_each_key_and_preflight_never_visits_claims(self):
        db = self.db
        cid = self.write()
        trace = []
        db.set_trace_callback(trace.append)
        try:
            verify_runtime_schema(db, expected_version=27)
            self.assertFalse(any("FROM trusted_agent_timezone" in sql for sql in trace))
            trace.clear()
            self.assertTrue(evidence.is_agent_receipt(db, cid))
            self.assertIsNone(evidence.lookup(db, "missing"))
            self.assertEqual(evidence.by_message(db, ("ref_gateway", "ref_testroom", "ref_yes")), evidence.lookup(db, cid))
        finally:
            db.set_trace_callback(None)
        plans = [
            row["detail"] for sql in set(trace) if "trusted_agent_timezone" in sql
            for row in db.execute("EXPLAIN QUERY PLAN " + sql)
        ]
        self.assertFalse(any(plan.startswith("SCAN ") and "CONSTANT" not in plan for plan in plans), plans)
        for key in ("command_id=?", "command_receipt_id=?", "integration_ref=? AND conversation_ref=? AND message_ref=?"):
            self.assertTrue(any("SEARCH" in plan and key in plan for plan in plans), plans)

    def test_deferred_pair_correlation_and_role_collisions_roll_back_every_write(self):
        before = snapshot(self.db)
        with self.assertRaises(sqlite3.IntegrityError):
            self.write(marker_only=True)
        self.assertEqual(snapshot(self.db), before)
        for modify in (
            lambda a, c: a["origin"].update(message_ref="ref_other"),
            lambda a, c: a["binding"].update(owner_group_id="elsewhere"),
            lambda a, c: c["observation"].update(sender_ref="ref_other"),
            lambda a, c: c["observation"].update(occurred_at_utc="2026-08-13T12:15:00Z"),
        ):
            with self.subTest(modify=modify), self.assertRaises(SpineValidationError):
                self.write(modify=modify)
            self.assertEqual(snapshot(self.db), before)
        self.write()
        before = snapshot(self.db)
        for message, confirm in (("ref_yes", False), ("ref_new", True)):
            with self.subTest(message=message), self.assertRaises(sqlite3.IntegrityError):
                self.write(message, confirm=confirm)
            self.assertEqual(snapshot(self.db), before)

    def test_corruption_with_intact_catalog_fails_on_bounded_lookup_and_deep_verification(self):
        db = self.db
        cid = self.write()
        for table, where in ((MESSAGES, "role='confirmation'"), (LINKS, "1")):
            with self.subTest(table=table):
                db.execute("PRAGMA foreign_keys=OFF")
                db.execute("BEGIN")
                try:
                    trigger = table + "_delete"
                    ddl = db.execute("SELECT sql FROM sqlite_schema WHERE name=?", (trigger,)).fetchone()[0]
                    db.execute(f"DROP TRIGGER {trigger}")
                    db.execute(f"DELETE FROM {table} WHERE {where}")
                    db.execute(ddl)
                    verify_runtime_schema(db, expected_version=27)
                    self.assertTrue(evidence.is_agent_receipt(db, cid))
                    with self.assertRaises(SpineValidationError):
                        evidence.lookup(db, cid)
                    with self.assertRaises(SpineValidationError):
                        evidence.by_message(db, ("ref_gateway", "ref_testroom", "ref_question"))
                    with self.assertRaises(SpineValidationError):
                        verify_schema(db, expected_version=27)
                finally:
                    db.rollback()
                    db.execute("PRAGMA foreign_keys=ON")
