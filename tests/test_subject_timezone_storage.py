"""TZ1 synthetic storage tests: no resolver or schedule.create v6 command is invoked."""

import json
import sqlite3
import unittest
from pathlib import Path

from spine.core.canonical_json import canonical_json_text
from spine.core.errors import SpineValidationError
from spine.core.hashing import command_derived_id, hash_canonical_json
from spine.core.subject_timezone_contracts import validate
from spine.ledger import connect, initialize_schema
from spine.ledger.command_evidence import command_receipt, insert_command_receipt
from spine.ledger.migrate import verify_schema
from spine.ledger.subject_timezone_storage import verify_storage

NOW = "2026-12-01T04:05:06Z"
PERSON = "subject_lynn"
HOME = "Europe/Paris"
START, END = "2026-12-10T12:00:00Z", "2026-12-17T12:00:00Z"
TRIP = {
    "timezone": "America/Toronto",
    "start": {"kind": "utc", "instant": START},
    "end": {"kind": "utc", "instant": END},
}
EVIDENCE = Path(__file__).parent / "fixtures" / "subject_timezones" / "restricted-evidence.json"


class SubjectTimezoneStorageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = connect()
        cls.addClassCleanup(cls.template.close)
        initialize_schema(cls.template)

    def setUp(self):
        # Use the real schema with synthetic rows, independent of production writers.
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.template.backup(self.db)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("INSERT INTO subjects VALUES (?,'person','Lynn','active',?,?)", (PERSON, NOW, NOW))
        self.audit_number = 0

    def audit(self, change, before, after, *, home=HOME):
        self.audit_number += 1
        command = "subject_timezone.update"
        cid = f"synthetic-{self.audit_number}"
        aid = command_derived_id(command=command, command_id=cid, prefix="audit", row_role="audit", request_path="/audit")
        receipt = command_receipt(
            command=command,
            command_id=cid,
            actor_subject_id=PERSON,
            action_timestamp_utc=NOW,
            effect="subject_timezone_updated" if after != before else "subject_timezone_unchanged",
            semantic_facts={
                "contract_version": "spine.subject-timezones.v1",
                "subject_id": PERSON,
                "actor_subject_id": PERSON,
                "expected_revision": str(before),
                "change_sha256": hash_canonical_json(change),
            },
            result_identity_facts={"subject_id": PERSON, "revision": str(after), "changed": after != before, "audit_id": aid},
        )
        insert_command_receipt(self.db, receipt)
        self.db.execute(
            "INSERT INTO subject_timezone_audit VALUES (?,?,?,?,'self',?,?,?,?)",
            (aid, receipt["command_receipt_id"], PERSON, PERSON, NOW, before, after, canonical_json_text(change)),
        )
        if after != before:
            self.db.execute("INSERT INTO subject_timezone_revisions VALUES (?,?,?,?)", (PERSON, after, home, aid))

    def home(self, revision=1, zone=HOME):
        self.audit({"kind": "set_home", "timezone": zone}, revision - 1, revision, home=zone)

    def period(self, revision, *, pid="trip-1", kind="add_period", period=TRIP, start=START, conversion=None, project=True):
        withdrawn = kind == "withdraw_period"
        change = {"kind": kind, "period_id": pid}
        if not withdrawn:
            change["period"] = period
        self.audit(change, revision - 1, revision)
        status = "withdrawn" if withdrawn else "live"
        end = period["end"]["instant"]
        self.db.execute(
            "INSERT INTO subject_timezone_period_revisions VALUES (?,?,?,?,?,?,?,?,NULL)",
            (PERSON, pid, revision, status, canonical_json_text(period), start, end, conversion),
        )
        if project:
            if kind == "add_period":
                self.db.execute("INSERT INTO subject_timezone_periods VALUES (?,?,?,?,?,?)", (PERSON, pid, revision, status, start, end))
            else:
                self.db.execute(
                    "UPDATE subject_timezone_periods SET revision=?,status=?,start_utc=?,end_utc=? WHERE subject_id=? AND period_id=?",
                    (revision, status, start, end, PERSON, pid),
                )

    def test_guards_for_immutable_history_projection_and_sequence(self):
        self.home()
        self.period(2)
        for table in (
            "subject_timezone_revisions",
            "subject_timezone_audit",
            "subject_timezone_period_revisions",
            "subject_timezone_periods",
        ):
            for statement in (
                f"DELETE FROM {table}",
                f"UPDATE {table} SET subject_id=subject_id",
                f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}",
            ):
                with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                    self.db.execute(statement)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "revision"):
            self.home(4)

    def test_overlapping_neighbors_rejected_at_insert_and_during_correction(self):
        self.home()
        self.period(2)
        other = {**TRIP, "start": {"kind": "utc", "instant": END}, "end": {"kind": "utc", "instant": "2026-12-20T12:00:00Z"}}
        self.period(3, pid="adjacent", period=other, start=END)
        verify_storage(self.db)
        for pid, kind, start in (("trip-1", "correct_period", START), ("insert", "add_period", "2026-12-11T00:00:00Z")):
            self.db.execute("SAVEPOINT candidate")
            with self.subTest(kind=kind), self.assertRaisesRegex(sqlite3.IntegrityError, "neighbor"):
                self.period(4, pid=pid, kind=kind, period={**other, "start": {"kind": "utc", "instant": start}}, start=start)
            self.db.execute("ROLLBACK TO candidate")
            self.db.execute("RELEASE candidate")
        verify_storage(self.db)

    def test_stale_history_pointer_and_missing_tombstone_detected_without_fk_errors(self):
        self.home()
        self.period(2)
        self.period(3, kind="withdraw_period", project=False)
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        with self.assertRaisesRegex(SpineValidationError, "stale timezone projection"):
            verify_schema(self.db)
        self.db.execute("DROP TRIGGER subject_timezone_periods_delete")
        self.db.execute("DELETE FROM subject_timezone_periods")
        with self.assertRaisesRegex(SpineValidationError, "incomplete timezone projection"):
            verify_storage(self.db)

    def test_deep_check_replays_history_not_only_the_final_disjoint_set(self):
        self.home()
        self.period(2)
        # A bad overlapping add followed by withdrawal could escape a CURRENT-only scan.
        self.period(3, pid="overlap", project=False)
        self.period(4, pid="overlap", kind="withdraw_period", project=False)
        self.db.execute("DROP TRIGGER subject_timezone_periods_insert")
        self.db.execute("INSERT INTO subject_timezone_periods VALUES (?,'overlap',4,'withdrawn',?,?)", (PERSON, START, END))
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        with self.assertRaisesRegex(SpineValidationError, "overlapping historical"):
            verify_storage(self.db)

    def test_conversion_arithmetic_uses_stored_offsets_even_for_old_release(self):
        self.home()
        wall = {"local_date": "2026-12-10", "local_time": "13:00:00", "timezone": HOME, "timezone_database_version": "1900z"}
        period = {**TRIP, "start": {"kind": "zoned_local", **wall}}
        conversion = {**wall, "utc_instant": START, "offset_seconds": "3600"}
        self.period(2, period=period, conversion=canonical_json_text(conversion))
        self.audit({"kind": "correct_period", "period_id": "trip-1", "period": period}, 2, 2)
        verify_storage(self.db)
        self.db.execute("DROP TRIGGER subject_timezone_period_revisions_update")
        self.db.execute(
            "UPDATE subject_timezone_period_revisions SET start_conversion_json=?",
            (canonical_json_text({**conversion, "offset_seconds": "7200"}),),
        )
        with self.assertRaisesRegex(SpineValidationError, "conversion arithmetic"):
            verify_storage(self.db)

    def test_noop_history_rechecked_and_receipt_integrity_enforced(self):
        self.audit({"kind": "clear_home"}, 0, 0)
        self.home()
        self.audit({"kind": "set_home", "timezone": HOME}, 1, 1)
        self.period(2)
        verify_storage(self.db)
        self.db.execute("SAVEPOINT bad")
        self.audit({"kind": "clear_home"}, 2, 2)
        with self.assertRaisesRegex(SpineValidationError, "no-change"):
            verify_storage(self.db)
        self.db.execute("ROLLBACK TO bad")
        self.db.execute("UPDATE command_receipts SET semantic_facts_hash=? WHERE command_id='synthetic-2'", ("f" * 64,))
        with self.assertRaisesRegex(SpineValidationError, "receipt"):
            verify_storage(self.db)

    def test_packaged_evidence_validates_inherited_recurrence_offline(self):
        evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
        start = "2026-12-11T09:00:00"
        rule = {"frequency": "WEEKLY", "seed": start, "start_bound": start, "end_condition": {"kind": "unbounded"}}
        evidence["requested_basis"]["recurrence"] = {"rules": [rule]}
        validate("evidence", evidence)
        rule["frequency"] = "invalid"
        with self.assertRaises(SpineValidationError):
            validate("evidence", evidence)

    def historical_resolution(self, *, corrected=False):
        """Trip at revision 2 selected at revision 4, using home for the reference."""
        self.home()
        self.period(2)
        if corrected:
            longer = {**TRIP, "end": {"kind": "utc", "instant": "2026-12-18T12:00:00Z"}}
            self.period(3, kind="correct_period", period=longer)
            self.period(4, kind="correct_period")
        else:
            self.home(3, "Europe/Berlin")
            self.home(4)
        evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
        evidence["preference_revision"] = "4"
        item = evidence["item_id"]
        self.db.execute("INSERT INTO coordination_items VALUES (?,'event',1,'active',?,?,NULL)", (item, NOW, NOW))
        self.db.execute(
            "INSERT INTO coordination_item_versions VALUES (?,1,'Test',NULL,?,?,NULL,?,?)",
            (item, "0" * 64, "0" * 64, NOW, PERSON),
        )
        self.db.execute(
            """INSERT INTO temporal_anchors
               (anchor_id,anchor_kind,local_date,local_time,timezone,timezone_database_version,created_at_utc)
               VALUES ('start','local_instant','2026-12-11','09:00:00','America/Toronto','2026e',?)""",
            (NOW,),
        )
        self.db.execute("INSERT INTO event_details VALUES (?,1,'scheduled',0,'start',NULL,NULL,NULL)", (item,))
        receipt = command_receipt(
            command="schedule.create",
            command_id=evidence["command_id"],
            actor_subject_id=PERSON,
            action_timestamp_utc=NOW,
            effect="schedule_created",
            item_id=item,
            target_version="0",
            semantic_facts={"contract_version": "spine.schedule-create.v6", "scheduled_time": evidence["requested_basis"]},
            result_identity_facts={
                "command_id": evidence["command_id"],
                "item_id": item,
                "current_version": "1",
                "scheduled_time": {"anchor_id": "start", "time_basis": "local_instant", **evidence["resolved"]},
            },
        )
        receipt["result_identity_facts"]["command_receipt_id"] = receipt["command_receipt_id"]
        insert_command_receipt(self.db, receipt)
        self.db.execute(
            "INSERT INTO subject_timezone_resolutions VALUES (?,?,1,?,4,'trip-1',2,NULL,NULL,?)",
            (receipt["command_receipt_id"], item, PERSON, canonical_json_text(evidence)),
        )
        self.period(5, kind="withdraw_period")
        self.home(6, "Europe/London")
        self.db.commit()
        return evidence

    def test_fk_valid_but_superseded_period_id_is_not_a_valid_source(self):
        self.historical_resolution(corrected=True)
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        with self.assertRaisesRegex(SpineValidationError, "incorrect historical period source"):
            verify_storage(self.db)
        # Revision 4 has identical contents to revision 2; only the former is current at 4.
        self.db.execute("DROP TRIGGER subject_timezone_resolutions_update")
        self.db.execute("UPDATE subject_timezone_resolutions SET target_period_revision=4")
        verify_storage(self.db)

    def test_historical_source_retained_and_immutable_after_withdrawal(self):
        self.historical_resolution()
        verify_storage(self.db)
        self.assertFalse(self.db.in_transaction)
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        for operation in (
            "DELETE FROM subject_timezone_resolutions",
            "UPDATE subject_timezone_resolutions SET preference_revision=1",
            "INSERT OR REPLACE INTO subject_timezone_resolutions SELECT * FROM subject_timezone_resolutions",
        ):
            with self.subTest(operation=operation), self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
                self.db.execute(operation)
        self.db.execute("DROP TRIGGER subject_timezone_resolutions_update")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE subject_timezone_resolutions SET target_period_revision=NULL")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE subject_timezone_resolutions SET target_period_revision=5")
        verify_storage(self.db)

    def test_wrong_source_leg_release_receipt_and_anchor_fail_closed(self):
        evidence = self.historical_resolution()
        self.db.execute("DROP TRIGGER subject_timezone_resolutions_update")
        self.db.execute("DROP TRIGGER subject_timezone_resolutions_delete")
        other_release = {**evidence, "reference_conversion": {**evidence["reference_conversion"], "timezone_database_version": "2026d"}}
        for sql, params in (
            ("UPDATE subject_timezone_resolutions SET target_period_id=NULL,target_period_revision=NULL", ()),
            ("UPDATE subject_timezone_resolutions SET reference_period_id='trip-1',reference_period_revision=2", ()),
            ("UPDATE subject_timezone_resolutions SET evidence_json=?", (canonical_json_text(other_release),)),
            ("UPDATE subject_timezone_resolutions SET evidence_json=?", (canonical_json_text({**evidence, "extra": "private"}),)),
            ("UPDATE temporal_anchors SET timezone='Europe/Paris'", ()),
            ("UPDATE command_receipts SET result_identity_facts_json='{}' WHERE command='schedule.create'", ()),
            ("DELETE FROM subject_timezone_resolutions", ()),
        ):
            with self.subTest(sql=sql):
                self.db.execute("SAVEPOINT corrupt")
                self.db.execute(sql, params)
                self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])
                with self.assertRaisesRegex(SpineValidationError, "environment_failure:subject_timezone") as raised:
                    verify_storage(self.db)
                self.assertNotIn("trip-1", str(raised.exception))
                self.db.execute("ROLLBACK TO corrupt")
                self.db.execute("RELEASE corrupt")
        verify_storage(self.db)
