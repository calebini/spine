"""Bounded TZ3 replay against synthetic TZ1 history, including withdrawn trips."""

import unittest
from dataclasses import replace
from unittest.mock import patch

from spine import timezones
from spine.core.errors import SpineValidationError
from spine.ledger import subject_timezone_reads as reads
from spine.ledger.command_evidence import command_receipt, insert_command_receipt
from spine.ledger.receipts import get_command_receipt
from spine.ledger.subject_timezone_resolutions import persist, verify
from spine.services.subject_timezone_resolution import Resolution
from tests import test_subject_timezone_storage as storage


class ResolutionEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        storage.SubjectTimezoneStorageTests.setUpClass()
        cls.addClassCleanup(storage.SubjectTimezoneStorageTests.doClassCleanups)

    def seed(self, *, corrected=False):
        fixture = self.fixture = storage.SubjectTimezoneStorageTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        evidence = fixture.historical_resolution(corrected=corrected)
        self.db = fixture.db
        self.db.execute("BEGIN")
        self.receipt = get_command_receipt(self.db, evidence["command_id"])
        return evidence

    def denied(self, receipt=None):
        with self.assertRaisesRegex(SpineValidationError, "^environment_failure:subject_timezone:") as error:
            verify(self.db, receipt or self.receipt)
        self.assertNotIn("trip-1", str(error.exception))
        self.assertNotIn(storage.PERSON, str(error.exception))

    def test_pinned_sources_survive_withdrawal_without_live_preferences_or_zone_data(self):
        self.seed()
        statements = []
        self.db.set_trace_callback(statements.append)
        with (
            patch.object(timezones, "resolve_timezone", side_effect=AssertionError),
            patch.object(reads, "preference", side_effect=AssertionError),
            patch.object(reads, "point", side_effect=AssertionError),
        ):
            verify(self.db, self.receipt)
        self.db.set_trace_callback(None)
        self.assertTrue(any("subject_timezone_period_revisions" in sql for sql in statements))
        for sql in statements:
            self.assertNotIn("subject_timezone_periods", sql)
            for row in self.db.execute("EXPLAIN QUERY PLAN " + sql):
                self.assertNotIn("SCAN ", row[3])
        self.denied({**self.receipt, "semantic_facts_hash": "0" * 64})

    def test_fk_valid_but_superseded_period_rejected_even_with_identical_zone_and_bounds(self):
        self.seed(corrected=True)
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())
        self.denied()

    def test_writer_requires_both_exact_legs_even_if_the_reference_zone_matches_home(self):
        evidence = self.seed()
        self.fixture.home(7)
        self.fixture.period(8, pid="target")
        start = "2026-12-09T12:00:00Z"
        reference = {"timezone": storage.HOME, "start": {"kind": "utc", "instant": start}, "end": {"kind": "utc", "instant": storage.START}}
        self.fixture.period(9, pid="reference", period=reference, start=start)
        # A new task has the same resolved wall time and uses the existing immutable seed anchor.
        self.db.execute("INSERT INTO coordination_items VALUES ('task','task',1,'active',?,?,NULL)", (storage.NOW, storage.NOW))
        self.db.execute(
            "INSERT INTO coordination_item_versions VALUES ('task',1,'Task',NULL,?,?,NULL,?,?)",
            ("0" * 64, "0" * 64, storage.NOW, storage.PERSON),
        )
        self.db.execute("INSERT INTO task_details (item_id,version,task_status,due_anchor_id) VALUES ('task',1,'open','start')")
        receipt = command_receipt(
            command="schedule.create",
            command_id="task-create",
            actor_subject_id=storage.PERSON,
            action_timestamp_utc=storage.NOW,
            effect="schedule_created",
            item_id="task",
            target_version="0",
            semantic_facts=self.receipt["semantic_facts"],
            result_identity_facts={**self.receipt["result_identity_facts"], "item_id": "task", "command_id": "task-create"},
        )
        receipt["result_identity_facts"]["command_receipt_id"] = receipt["command_receipt_id"]
        insert_command_receipt(self.db, receipt)
        resolution = Resolution(9, evidence["resolved"], ("target", 8), evidence["reference_conversion"], ("reference", 9))
        for bad in (
            replace(resolution, revision=8),
            replace(resolution, reference_period=None),
            replace(resolution, target_period=("trip-1", 2)),
        ):
            with self.assertRaisesRegex(SpineValidationError, "^environment_failure:subject_timezone:"):
                persist(self.db, receipt, bad)
        persist(self.db, receipt, resolution)
        self.assertTrue(self.db.in_transaction)
        verify(self.db, receipt)
        self.db.rollback()
        self.assertIsNone(get_command_receipt(self.db, "task-create"))
        self.assertIsNone(self.db.execute("SELECT 1 FROM subject_timezone_resolutions WHERE item_id='task'").fetchone())

    def test_inconsistent_evidence_and_anchor_give_only_generic_failure(self):
        self.seed()
        self.db.execute("DROP TRIGGER subject_timezone_resolutions_update")
        self.db.execute("DROP TRIGGER subject_timezone_resolutions_delete")
        for sql in (
            "UPDATE subject_timezone_resolutions SET evidence_json=' '||evidence_json",
            "UPDATE subject_timezone_resolutions SET reference_period_id='trip-1',reference_period_revision=2",
            "UPDATE subject_timezone_resolutions SET target_period_id=NULL,target_period_revision=NULL",
            "UPDATE temporal_anchors SET timezone='Europe/Paris'",
            "DELETE FROM subject_timezone_resolutions",
        ):
            with self.subTest(sql=sql):
                self.db.execute("SAVEPOINT damage")
                self.db.execute(sql)
                self.denied()
                self.db.execute("ROLLBACK TO damage")
                self.db.execute("RELEASE damage")
        verify(self.db, self.receipt)
