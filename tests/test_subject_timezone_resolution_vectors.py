"""Replay the ratified wall-time witnesses against real preference writes and bounded reads."""

import json
import shutil
import struct
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from spine import timezones
from spine.commands.subject_timezones import update
from spine.core.errors import SpineValidationError
from spine.ledger import connect, initialize_schema
from spine.services.subject_timezone_resolution import resolve_basis
from tests.test_subject_timezone_management import FIXTURES, SELF, body, period
from tests.test_subject_timezone_migration import people

VECTORS = Path(__file__).parent / "fixtures" / "subject_timezones" / "resolution.json"


class SubjectTimezoneResolutionVectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = connect()
        cls.addClassCleanup(cls.template.close)
        initialize_schema(cls.template)
        people(cls.template)
        cls.template.commit()
        cls.cases = json.loads(VECTORS.read_text())

        # Add a fixed zero-offset TZif to the test provider; don't mix host and fixture releases.
        cls.provider = root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        shutil.copytree(FIXTURES, root, dirs_exist_ok=True)
        (root / "Etc").mkdir()
        header = b"TZif\0" + b"\0" * 15 + struct.pack(">6I", 0, 0, 0, 0, 1, 4)
        (root / "Etc/UTC").write_bytes(header + struct.pack(">iBB", 0, 0, 0) + b"UTC\0")
        cls.enterClassContext(patch.object(timezones, "TZPATH", (str(root),)))

    def seed(self, db, home, periods):
        self.template.backup(db)
        changes = [{"kind": "set_home", "timezone": home}] if home else []
        for i, trip in enumerate(periods):
            change = period(f"trip-{i}", trip["start"], trip["end"])
            change["period"]["timezone"] = trip["zone"]
            changes.append(change)
        for revision, change in enumerate(changes):
            update(db, body(f"setup-{revision}", revision, change), access=SELF)

    def check_resolution(self, db, expression, expected, unavailable=()):
        basis = {
            "time_basis": "subject_local",
            "subject_id": "traveller",
            "expression": expression,
            "timezone_database_version": {"kind": "system_current"},
        }
        captured = set()
        capture = timezones.capture_zone

        def selective_capture(timezone, **kwargs):
            captured.add(timezone)
            if timezone in unavailable:
                raise SpineValidationError("invalid_request:timezone", f"unavailable: {timezone}")
            return capture(timezone, **kwargs)

        before = db.total_changes
        with patch.object(timezones, "capture_zone", side_effect=selective_capture), db.atomic_command(write=False):
            if isinstance(expected, str):
                with self.assertRaises(SpineValidationError) as error:
                    resolve_basis(db, basis)
                self.assertEqual(error.exception.code, expected)
                for name in unavailable:
                    self.assertNotIn(name, error.exception.message)
            else:
                answer = resolve_basis(db, basis).resolved
                self.assertEqual({key: answer[key] for key in expected}, expected)
                self.assertEqual(answer["local_time"], expression["local_time"])
                self.assertEqual(answer["timezone_database_version"], "2026c")
                self.assertTrue(captured.isdisjoint(unavailable))
        self.assertEqual(db.total_changes, before)
        return captured

    def test_ratified_resolution_vectors(self):
        for case in self.cases:
            with self.subTest(case=case["id"]), closing(connect()) as db:
                self.seed(db, case["home"], case["periods"])
                self.check_resolution(db, case["expression"], case["expected"], case["unavailable"])

    def test_adjacent_coverage_gap_and_explicit_reuse_of_unavailable_home_zone(self):
        case = next(c for c in self.cases if c["id"] == "unavailable_home_fully_covered")
        (trip,) = case["periods"]
        split = "2026-12-15T00:00:00Z"
        left, right = {**trip, "end": split}, {**trip, "start": split}
        for second, expected in (
            (right, case["expected"]),
            ({**right, "start": "2026-12-15T00:00:01Z"}, "time_unresolved"),
            ({**right, "zone": case["home"]}, "time_unresolved"),
        ):
            with self.subTest(second=second), closing(connect()) as db:
                self.seed(db, case["home"], [second, left])
                observed = self.check_resolution(db, case["expression"], expected, case["unavailable"])
                self.assertEqual(case["home"] in observed, expected == "time_unresolved")

    def test_count_intersections_before_zone_deduplication(self):
        expression = {"kind": "date", "local_date": "2026-12-15", "local_time": "09:00:00"}
        start = datetime.fromisoformat("2026-12-14T09:00:00Z")

        def stamp(minutes):
            return (start + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")

        def trip(i, j):
            return {"zone": "Etc/UTC", "start": stamp(i), "end": stamp(j)}

        # One spanning predecessor and 99 adjacent periods inside the window.
        # A period beginning at its exclusive upper bound is not counted.
        trips = [trip(-1, 1), *(trip(i, i + 1) for i in range(1, 100)), trip(2880, 2881)]
        with closing(connect()) as db:
            self.seed(db, "Europe/Paris", trips)
            self.check_resolution(db, expression, {"timezone": "Europe/Paris", "utc_instant": "2026-12-15T08:00:00Z"})
            change = period("overflow", stamp(100), stamp(101))
            change["period"]["timezone"] = "Etc/UTC"
            update(db, body("too-many", 1 + len(trips), change), access=SELF)
            self.check_resolution(db, expression, "resource_limit")

    def test_one_hundred_distinct_overrides_plus_home_are_all_considered(self):
        def stamp(second):
            return (datetime(2026, 12, 15) + timedelta(seconds=second)).strftime("%Y-%m-%dT%H:%M:%SZ")

        trips = []
        for i in range(100):
            name = f"Etc/Fixture-{i:02d}"
            shutil.copyfile(self.provider / "Etc/UTC", self.provider / name)
            trips.append({"zone": name, "start": stamp(i), "end": stamp(i + 1)})
        with closing(connect()) as db:
            home = "Europe/Paris"
            self.seed(db, home, trips)
            expression = {"kind": "date", "local_date": "2026-12-15", "local_time": "09:00:00"}
            observed = self.check_resolution(db, expression, {"timezone": home, "utc_instant": "2026-12-15T08:00:00Z"})
            self.assertEqual(observed, {home, *(trip["zone"] for trip in trips)})
            self.check_resolution(db, expression, "time_unresolved", [trips[-1]["zone"]])
