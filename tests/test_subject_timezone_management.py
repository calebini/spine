"""Exercise internal TZ1 management, not public assignment, conversion or scheduling."""

import json
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from importlib import resources
from pathlib import Path
from unittest.mock import patch

from spine import IMPLEMENTED_CONTRACT_VERSIONS, timezones
from spine.commands.registry import COMMAND_RUNTIME_CONTRACT_REGISTRY
from spine.commands.subject_timezones import ManagementAccess, show, update
from spine.core.errors import SpineValidationError
from spine.ledger import connect, initialize_schema
from spine.ledger import subject_timezone_reads as reads
from spine.ledger.migrate import migrate_schema, verify_schema
from tests.facet_storage_support import all_rows
from tests.test_subject_timezone_grants import grant
from tests.test_subject_timezone_migration import NOW, people, populated_predecessor

VERSION = "spine.subject-timezones.v1"
KEY = b"t" * 32
SELF = ManagementAccess("traveller")
ADMIN = ManagementAccess("owner", trusted_operator=True)
CLEAR = {"kind": "clear_home"}
HOME = {"kind": "set_home", "timezone": "Europe/Paris"}
DAY = "2026-12-01"
START = DAY + "T00:00:00Z"
END = "2026-12-02T00:00:00Z"
FIXTURES = Path(__file__).parent / "fixtures" / "timezones" / "2026c"


def at(hour):
    return f"{DAY}T{hour:02d}:00:00Z"


def period(pid, start=10, end=12, kind="add_period"):
    return {
        "kind": kind,
        "period_id": pid,
        "period": {
            "timezone": "America/Toronto",
            "start": {"kind": "utc", "instant": at(start) if isinstance(start, int) else start},
            "end": {"kind": "utc", "instant": at(end) if isinstance(end, int) else end},
        },
    }


def zoned(date=DAY, clock="11:00:00"):
    return {
        "kind": "zoned_local",
        "local_date": date,
        "local_time": clock,
        "timezone": "Europe/Paris",
        "timezone_database_version": "2026c",
    }


def body(command, revision, change, subject="traveller", access=SELF):
    return {
        "contract_version": VERSION,
        "command_id": command,
        "actor_subject_id": access.actor_subject_id,
        "subject_id": subject,
        "expected_revision": str(revision),
        "change": change,
    }


class TimezoneManagementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = connect()
        cls.addClassCleanup(cls.template.close)
        initialize_schema(cls.template)
        cls.template.execute("INSERT INTO subjects VALUES ('owner','person','Owner','active',?,?)", (NOW, NOW))
        people(cls.template)
        cls.template.commit()

    def setUp(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(FIXTURES),)))
        self.db = self.enterContext(closing(connect()))
        self.template.backup(self.db)

    def write(self, command, revision, change, *, subject="traveller", access=SELF):
        return update(self.db, body(command, revision, change, subject, access), access=access)

    def read(self, *, access=SELF, key=KEY, **fields):
        query = {"contract_version": VERSION, "subject_id": "traveller", "start_utc": START, "end_utc": END, "limit": 1}
        return show(self.db, {**query, **fields}, access=access, cursor_key=key)

    def count(self, table="subject_timezone_audit"):
        return self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    def error(self, code):
        return self.assertRaisesRegex(SpineValidationError, "^" + code + ":")

    def test_installed_schemas_match_source_and_runtime_declarations(self):
        source = Path(__file__).parents[1] / "contracts" / "schemas" / "subject-timezones"
        for name in ("commands.v1.schema.json", "resolution-evidence.v1.schema.json"):
            packaged = resources.files("spine.contracts").joinpath("subject-timezone-" + name)
            self.assertEqual(packaged.read_bytes(), (source / name).read_bytes())
        self.assertIn(VERSION, IMPLEMENTED_CONTRACT_VERSIONS)
        self.assertIn("spine.schedule-create.v6", IMPLEMENTED_CONTRACT_VERSIONS)
        self.assertIn(VERSION, COMMAND_RUNTIME_CONTRACT_REGISTRY["subject_timezone.update"].required_contract_versions)

    def test_existing_schedule_grants_work_and_attempts_never_follow_preferences(self):
        with closing(connect()) as db:
            populated_predecessor(db)
            migrate_schema(db)
            before = all_rows(db)
            self.assertTrue(before["work_instances"] and before["side_effect_attempts"])
            for i, change in enumerate((HOME, period("p"), {"kind": "withdraw_period", "period_id": "p"}, CLEAR)):
                update(db, body(f"pref-{i}", i, change), access=SELF)
            after = all_rows(db)
            for table, rows in before.items():
                if not table.startswith("subject_timezone_") and table != "command_receipts":
                    self.assertEqual(rows, after[table], table)
            self.assertEqual(len(after["command_receipts"]), len(before["command_receipts"]) + 4)
            verify_schema(db)

    def test_revision_zero_noops_versioning_and_replay(self):
        self.assertEqual(self.read()["revision"], "0")
        empty = self.write("empty", 0, CLEAR)
        self.assertFalse(empty["changed"])
        self.assertEqual(self.count("subject_timezone_revisions"), 0)
        self.assertTrue(self.write("home", 0, HOME)["changed"])
        self.assertFalse(self.write("same", 1, HOME)["changed"])
        self.assertEqual(self.read()["home_timezone"], "Europe/Paris")
        for rev in (0, "9" * 5000):
            with self.error("version_conflict"):
                self.write("old", rev, HOME)
        self.assertEqual(self.write("clear", 1, CLEAR)["revision"], "2")
        self.assertEqual(empty, self.write("empty", 0, CLEAR))
        with self.error("command_id_conflict"):
            self.write("empty", 0, HOME)
        self.assertIsNone(self.read()["home_timezone"])
        self.assertEqual(self.count(), 4)
        self.assertEqual(self.count("command_receipts"), 4)
        self.assertEqual(self.count("subject_timezone_revisions"), 2)
        verify_schema(self.db)

    def test_adjacent_move_across_neighbors_withdraw_and_never_reuse(self):
        self.write("home", 0, HOME)
        self.write("a", 1, period("a"))
        self.write("b", 2, period("b", 12, 14))
        self.assertEqual(reads.point(self.db, "traveller", at(12))["period_id"], "b")
        self.assertIsNone(reads.point(self.db, "traveller", at(14)))
        for start, end in ((8, 11), (11, 13), (9, 17), (12, 14)):
            with self.error("period_conflict"):
                self.write("invalid", 3, period("c", start, end))
        with self.error("period_conflict"):
            self.write("invalid", 3, period("a", 11, 13, "correct_period"))
        move = period("a", 14, 16, "correct_period")
        self.write("move", 3, move)
        self.assertFalse(self.write("same", 4, move)["changed"])
        self.assertEqual(self.read()["periods"][0]["period_id"], "b")
        withdraw = {"kind": "withdraw_period", "period_id": "a"}
        self.write("remove", 4, withdraw)
        for change in (period("a"), move, withdraw):
            with self.error("period_conflict"):
                self.write("invalid", 5, change)
        self.write("other", 0, period("a"), subject="owner", access=ADMIN)
        self.assertEqual(self.read()["home_timezone"], "Europe/Paris")
        self.assertEqual(self.count("subject_timezone_period_revisions"), 5)
        verify_schema(self.db)

    def test_endpoint_evidence_and_replay_need_no_current_zone_after_withdrawal(self):
        change = period("a")
        change["period"]["start"] = zoned()
        first = self.write("add", 0, change)
        row = reads.current_period(self.db, "traveller", "a")
        self.assertEqual(row["start_utc"], at(10))
        self.assertEqual(json.loads(row["start_conversion_json"])["offset_seconds"], "3600")
        self.assertIsNone(row["end_conversion_json"])
        self.assertEqual(self.read()["periods"][0]["period"], change["period"])
        self.assertTrue(self.write("basis", 1, period("a", kind="correct_period"))["changed"])
        self.write("again", 2, {**change, "kind": "correct_period"})
        with patch.object(timezones, "TZPATH", ()):
            self.write("withdraw", 3, {"kind": "withdraw_period", "period_id": "a"})
            self.assertEqual(self.write("add", 0, change), first)
            self.assertEqual(self.read()["periods"], [])
            verify_schema(self.db)

    def test_bad_zones_dates_folds_gaps_and_empty_ranges_never_write(self):
        for day in ("2026-03-29", "2026-10-25"):
            change = period("p")
            change["period"]["start"] = zoned(day, "02:30:00")
            with self.error("time_unresolved"):
                self.write("bad", 0, change)
        for change in (period("p", 12, 12), period("p", "2026-02-29T01:00:00Z"), {**HOME, "timezone": "Wrong/Zone"}):
            with self.error("invalid_request"):
                self.write("bad", 0, change)
        with self.error("invalid_request"):
            self.write("bad\n", 0, CLEAR)
        with self.error("invalid_request"):
            self.write("bad", 0, {**HOME, "trusted_operator": True})
        self.assertEqual(self.count("command_receipts"), 0)

    def test_self_operator_and_use_only_are_distinct_and_active_at_release(self):
        grant(self.db)
        user = ManagementAccess("delegate")
        with self.error("access_denied"):
            self.write("delegate", 0, HOME, access=user)
        with self.error("access_denied"):
            self.read(access=user)
        with self.error("access_denied"):
            update(self.db, body("fake", 0, HOME, access=ADMIN), access=SELF)
        self.write("ok", 0, HOME, access=ADMIN)
        self.assertEqual(self.read()["home_timezone"], "Europe/Paris")
        real = ManagementAccess.check
        checks = []

        def revoke(access, db, subject):
            checks.append(db.in_transaction)
            if not db.in_transaction:
                db.execute("UPDATE subjects SET status='inactive' WHERE subject_id='traveller'")
                db.commit()
            real(access, db, subject)

        with patch.object(ManagementAccess, "check", revoke), self.error("access_denied"):
            self.read()
        self.assertEqual(checks, [True, False])
        with self.error("access_denied"):
            self.write("ok", 0, HOME, access=ADMIN)
        self.db.execute("UPDATE subjects SET status='active',subject_kind='agent' WHERE subject_id='traveller'")
        self.db.commit()
        with self.error("access_denied"):
            self.read(access=ADMIN)
        self.assertEqual(self.count(), 1)
        verify_schema(self.db)

    def test_global_receipt_disclosure_before_conflict(self):
        self.db = self.enterContext(closing(connect()))
        populated_predecessor(self.db)
        migrate_schema(self.db)
        before = all_rows(self.db)
        prior = self.db.execute("SELECT command_id,item_id FROM command_receipts WHERE command='schedule.create'").fetchone()
        taken = prior["command_id"]
        checks = []
        readable = set()

        def disclosure(db, command_id, actor):
            checks.append((command_id, actor, db.in_transaction))
            row = db.execute(
                "SELECT item_id FROM command_receipts WHERE command_id=? AND actor_subject_id=?", (command_id, actor)
            ).fetchone()
            return row is not None and row["item_id"] in readable

        operator = ManagementAccess("owner", True, disclosure)
        with self.error("access_denied"):
            self.write(taken, 0, HOME, access=ADMIN)
        with self.error("access_denied"):
            self.write(taken, 0, HOME, access=operator)
        readable.add(prior["item_id"])
        with self.error("command_id_conflict"):
            self.write(taken, 0, HOME, access=operator)
        with self.error("access_denied"):
            self.write(taken, 0, HOME, access=ManagementAccess("traveller", False, disclosure))
        self.assertEqual(checks, [(taken, "owner", True)] * 2)
        self.assertEqual(all_rows(self.db), before)

    def test_timezone_collision_requires_management_of_original_subject(self):
        self.write("mine", 0, HOME, access=ADMIN)
        with self.error("access_denied"):
            self.write("mine", 0, CLEAR, subject="owner", access=ManagementAccess("owner"))
        with self.error("command_id_conflict"):
            self.write("mine", 0, CLEAR, subject="owner", access=ADMIN)
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.count("command_receipts"), 1)

    def test_damaged_original_receipt_never_reveals_success_or_conflict(self):
        self.write("old", 0, HOME)
        self.db.execute("UPDATE command_receipts SET semantic_facts_hash=? WHERE command_id='old'", ("0" * 64,))
        self.db.commit()
        for change in (HOME, CLEAR):
            with self.error("access_denied"):
                self.write("old", 0, change)
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.count("command_receipts"), 1)

    def test_one_row_pages_bound_to_ledger_caller_window_and_revision(self):
        self.write("first", 0, period("private", 7, 10))
        self.write("second", 1, period("other", 11, 12))
        self.write("third", 2, period("third", 13, 14))
        query = {"start_utc": at(8)}
        before = self.db.total_changes
        first = self.read(**query)
        token = first["next_cursor"]
        self.assertIsNotNone(token)
        self.assertEqual(first["periods"][0]["period_id"], "private")
        for value in ("private", DAY, "Toronto", "traveller"):
            self.assertNotIn(value, token)
        second = self.read(**query, cursor=token)
        self.assertEqual(second["periods"][0]["period_id"], "other")
        last = self.read(**query, cursor=second["next_cursor"])
        self.assertEqual(last["periods"][0]["period_id"], "third")
        self.assertIsNone(last["next_cursor"])
        self.assertIsNone(self.read(**query, end_utc=at(9))["next_cursor"])
        for patch_fields in (
            {"limit": 2},
            {"start_utc": at(9)},
            {"end_utc": at(13)},
            {"key": b"r" * 32},
            {"access": ADMIN},
            {"cursor": token[:-1] + "!"},
            {"cursor": "not-a-token"},
        ):
            with self.subTest(patch_fields=patch_fields), self.error("stale_cursor"):
                self.read(**{**query, "cursor": token, **patch_fields})
        with patch("spine.commands.subject_timezones.read_ledger_instance_id", return_value="other"), self.error("stale_cursor"):
            self.read(**query, cursor=token)

        self.read(end_utc="2027-12-02T00:00:00Z")
        for invalid in ({"limit": 1.0}, {"limit": 101}, {"end_utc": START}, {"end_utc": "2027-12-02T00:00:01Z"}):
            with self.error("invalid_request"):
                self.read(**invalid)
        self.assertEqual(self.db.total_changes, before)
        self.write("home", 3, HOME)
        with self.error("stale_cursor"):
            self.read(**query, cursor=token)

    def corrupt_pointer(self):
        db = self.db
        db.execute("DROP TRIGGER subject_timezone_periods_update")
        db.execute("UPDATE subject_timezone_periods SET revision=2,start_utc=?,end_utc=? WHERE period_id='P'", (at(10), at(12)))
        db.commit()
        self.assertEqual(list(db.execute("PRAGMA foreign_key_check")), [])

    def test_fk_valid_stale_projection_must_fail_before_home_fallback_and_page_release(self):
        self.write("home", 0, HOME)
        self.write("P", 1, period("P"))
        self.write("move", 2, period("P", 20, 22, "correct_period"))
        self.write("valid", 3, period("early", 8, 9))
        self.corrupt_pointer()
        for attempt in (
            lambda: self.read(start_utc=at(10), end_utc=at(12)),
            lambda: self.read(start_utc=at(8), end_utc=at(13)),
            lambda: self.read(start_utc=at(17)),
            lambda: reads.point(self.db, "traveller", at(21)),
            lambda: self.write("add", 4, period("later", 18, 19)),
            lambda: self.write("withdraw", 4, {"kind": "withdraw_period", "period_id": "P"}),
        ):
            statements = []
            self.db.set_trace_callback(statements.append)
            try:
                with self.error("environment_failure:subject_timezone"):
                    attempt()
            finally:
                self.db.set_trace_callback(None)
            self.assertTrue(any("period_id='P' ORDER BY revision DESC LIMIT 1" in sql for sql in statements))
        self.assertEqual(self.count(), 4)

    def test_rollback_after_every_write_including_silently_omitted_projection(self):
        for table in (
            "command_receipts",
            "subject_timezone_audit",
            "subject_timezone_revisions",
            "subject_timezone_period_revisions",
            "subject_timezone_periods",
        ):
            with self.subTest(table=table):
                self.db.execute(f"CREATE TEMP TRIGGER fault AFTER INSERT ON {table} BEGIN SELECT RAISE(ABORT,'fault'); END")
                with self.assertRaisesRegex(sqlite3.IntegrityError, "fault"):
                    self.write("failed", 0, period("P"))
                self.db.execute("DROP TRIGGER fault")
                self.assertEqual(self.count("command_receipts"), 0)
                self.assertEqual(self.count(table), 0)
                self.assertEqual(self.read()["revision"], "0")
        self.db.execute("CREATE TEMP TRIGGER omit BEFORE INSERT ON subject_timezone_periods BEGIN SELECT RAISE(IGNORE); END")
        with self.error("environment_failure:subject_timezone"):
            self.write("failed", 0, period("P"))
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.count("command_receipts"), 0)
        verify_schema(self.db)

    def test_two_connections_compete_for_same_revision_and_retry(self):
        with tempfile.TemporaryDirectory() as work:
            for same in (False, True):
                path = Path(work) / f"race-{same}.sqlite"
                with closing(connect(path)) as db:
                    self.template.backup(db)
                gate = threading.Barrier(2)

                def writer(identifier, path=path, gate=gate):
                    with closing(connect(path)) as db:
                        gate.wait(timeout=10)
                        try:
                            return update(db, body(identifier, 0, period(identifier)), access=SELF)
                        except SpineValidationError as exc:
                            return exc.code

                with ThreadPoolExecutor(max_workers=2) as pool:
                    results = list(pool.map(writer, ("a", "a" if same else "b")))
                if same:
                    self.assertEqual(results[0], results[1])
                    self.assertTrue(results[0]["changed"])
                else:
                    self.assertEqual(results.count("version_conflict"), 1)
                with closing(connect(path)) as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM subject_timezone_audit").fetchone()[0], 1)
                    self.assertEqual(reads.preference(db, "traveller"), (1, None))
                    verify_schema(db)

    def test_candidate_budget_counts_periods_not_zones_including_predecessor_and_uses_indexes(self):
        def minute(i):
            return (datetime.fromisoformat(START) + timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M:%SZ")

        rev = 0
        for i in range(-20, 101):
            self.write(f"add{i}", rev, period(str(i), minute(i * 2), minute(i * 2 + 2)))
            rev += 1
        for i in range(-20, -10):
            self.write(f"withdraw{i}", rev, {"kind": "withdraw_period", "period_id": str(i)})
            rev += 1
        for i in range(10):
            self.write(f"change{i}", rev, period("-9", minute(-18), minute(-16 - i % 2), "correct_period"))
            rev = reads.preference(self.db, "traveller")[0]
            self.write(f"other{i}", i, period(str(i), minute(i * 2), minute(i * 2 + 2)), access=ADMIN, subject="owner")
        statements = []
        self.db.set_trace_callback(statements.append)
        try:
            self.assertEqual(len(reads.candidate_periods(self.db, "traveller", minute(1), minute(200))), 100)
            with self.error("resource_limit"):
                reads.candidate_periods(self.db, "traveller", minute(1), minute(201))
            reads.point(self.db, "traveller", minute(2))
            reads.check_neighbors(self.db, "traveller", minute(202), minute(203), replacing="100")
        finally:
            self.db.set_trace_callback(None)
        histories = [sql for sql in statements if "FROM subject_timezone_period_revisions" in sql]
        self.assertLessEqual(len(histories), 206)
        for sql in statements:
            self.assertIn("LIMIT ", sql)
            self.assertNotIn("OFFSET ", sql)
            plan = " ".join(r[3] for r in self.db.execute("EXPLAIN QUERY PLAN " + sql))
            self.assertIn("SEARCH", plan)
            self.assertNotIn("TEMP B-TREE", plan)
            if "FROM subject_timezone_periods " in sql:
                self.assertIn("subject_timezone_live_start", plan)
            else:
                self.assertIn("period_id=?", plan)
        verify_schema(self.db)
