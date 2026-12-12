"""SPINE-111 offline wire and temporal witnesses, not a calendar implementation.

ZoneInfo checks the published examples' arithmetic only; it cannot qualify
the release's tzdb pins, access proofs, cost bounds or recurrence engine.
"""

import json
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

SCHEMAS = Path(__file__).parents[1] / "contracts/schemas"
PLACEMENTS = Path(__file__).parent / "fixtures/application_calendar/placements"
DAY = timedelta(days=1)
FORMATS = FormatChecker()


@FORMATS.checks("spine-local-date-time", raises=ValueError)
def local_datetime(value):
    return not isinstance(value, str) or datetime.fromisoformat(value).isoformat() == value


def fixture(name):
    return json.loads((PLACEMENTS / f"{name}.json").read_text())


def instants(wall, zone):
    candidates = {wall.replace(tzinfo=ZoneInfo(zone), fold=f).astimezone(UTC) for f in (0, 1)}
    return sorted(t for t in candidates if t.astimezone(ZoneInfo(zone)).replace(tzinfo=None) == wall)


def midnight(day, zone):
    options = instants(datetime.combine(day, datetime.min.time()), zone)
    assert len(options) == 1, "no unique view midnight"
    return options[0]


def instant(anchor):
    utc = datetime.fromisoformat(anchor["utc_instant"])
    if anchor["anchor_kind"] == "local_instant":
        wall = datetime.fromisoformat(anchor["local_date"] + "T" + anchor["local_time"])
        options = instants(wall, anchor["timezone"])
        assert options and utc == options[0]
        assert anchor["resolution_kind"] == ("unambiguous" if len(options) == 1 else "ambiguous_earliest_instant")
    return utc


def bounds(facts):
    """Keep civil spans in dates and timed spans in UTC instants."""
    primary, end = facts["primary"], facts["end"]
    kind = primary["anchor_kind"]
    if end:
        assert kind == end["anchor_kind"] and primary.get("timezone") == end.get("timezone")
    if kind == "local_date":
        first = date.fromisoformat(primary["local_date"])
        stop = date.fromisoformat(end["local_date"]) if end else first + DAY
        assert stop > first
        return first, stop
    if kind in {"local_window", "utc_window"}:
        start, stop = (datetime.fromisoformat(primary[k]) for k in ("window_start_utc", "window_end_utc"))
        assert start < stop, "empty due window must be unplaced"
        if kind == "local_window":
            zone = primary["timezone"]
            day = start.astimezone(ZoneInfo(zone)).date()
            assert (start, stop) == (midnight(day, zone), midnight(day + DAY, zone))
        return start, stop
    start, stop = instant(primary), instant(end) if end else None
    assert stop is None or start <= stop
    return start, stop


def overlaps(start, end, lower, upper):
    return lower <= start < upper if end is None or start == end else start < upper and end > lower


def assert_placement(placement, *, view_zone, range_start, range_end, evaluated_at_utc):
    """Cross-field oracle for a schema-valid placement and known fixture view."""
    first, stop = date.fromisoformat(range_start), date.fromisoformat(range_end)
    zone = ZoneInfo(view_zone)
    before, after = placement["original"], placement["expressed"]
    occ = placement["occurrence"]
    if occ is None:
        assert before == after
    else:
        for field in ("anchor_kind", "timezone", "timezone_database_version"):
            assert before["primary"].get(field) == after["primary"].get(field)
    bounds(before)
    lower, upper = midnight(first, view_zone), midnight(stop, view_zone)
    if placement["all_day"]:
        # A skipped interior date must not shorten the expressed civil span.
        occupied_start, occupied_stop = bounds(after)
        assert overlaps(occupied_start, occupied_stop, first, stop)
        start, end = midnight(occupied_start, view_zone), midnight(occupied_stop, view_zone)
    else:
        start, end = bounds(after)
        assert overlaps(start, end, lower, upper)
        occupied_start = start.astimezone(zone).date()
        last = end - timedelta(seconds=1) if end is not None and end > start else start
        occupied_stop = last.astimezone(zone).date() + DAY
    assert datetime.fromisoformat(placement["sort_at_utc"]) == start
    local = start.astimezone(zone)
    assert placement["view_local_date"] == local.date().isoformat()
    assert placement["view_local_time"] == local.time().isoformat()
    if end is not None:
        assert datetime.fromisoformat(placement["end_at_utc"]) == end
        assert placement["view_end_local"] == end.astimezone(zone).replace(tzinfo=None).isoformat()
    assert placement["occupied_start_date"] == max(first, occupied_start).isoformat()
    assert placement["occupied_end_date_exclusive"] == min(stop, occupied_stop).isoformat()
    defer = placement["defer"]
    if defer and defer["until_utc"] is not None:
        assert defer["state"] == ("deferred" if defer["until_utc"] > evaluated_at_utc else "defer_elapsed")
    # A positive conclusion also needs the parent lifecycle, checked at page scope.
    if (occ and not occ["actionable"]) or (defer and defer["state"] == "deferred"):
        assert not placement["actionable"]


class CalendarPlacementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        types = json.loads((SCHEMAS / "trusted-web-read-types.schema.json").read_text())
        schema = json.loads((SCHEMAS / "application-calendar/placement.schema.json").read_text())
        Draft202012Validator.check_schema(schema)
        registry = Registry().with_resource(types["$id"], Resource.from_contents(types))
        cls.validator = Draft202012Validator(schema, registry=registry, format_checker=FORMATS)
        cls.vectors = fixture("selection_vectors")

    def check_placement(self, name, body):
        self.validator.validate(body)
        zone, first, stop, now = self.vectors["placements"][name]
        assert_placement(body, view_zone=zone, range_start=first, range_end=stop, evaluated_at_utc=now)

    def test_wire_and_projection(self):
        for name in self.vectors["placements"]:
            with self.subTest(name=name):
                self.check_placement(name, fixture(name))
        self.assertFalse(self.validator.is_valid(fixture("invalid_event_window")))
        with self.assertRaisesRegex(AssertionError, "empty due window"):
            self.check_placement("task_deferred", fixture("invalid_equal_due_window"))

    def test_reject_cross_field_drift(self):
        for name, updates in (
            ("event_overlap", {"occupied_start_date": "2026-12-11"}),
            ("event_overlap", {"sort_at_utc": "2026-12-12T00:00:00Z"}),
            ("all_day", {"occupied_end_date_exclusive": "2026-03-11"}),
            ("all_day", {"end_at_utc": "2026-03-10T08:00:00Z"}),
            ("local_window", {"defer": {"state": "deferred", "until_utc": "2026-03-08T00:00:00Z"}, "actionable": False}),
        ):
            with self.subTest(name=name, updates=updates), self.assertRaises(AssertionError):
                self.check_placement(name, fixture(name) | updates)

    def test_typed_bounds_and_invalid_dates(self):
        for name, updates in (
            ("all_day", {"all_day": False}),
            ("event_overlap", {"occurrence": {}}),
            ("event_overlap", {"view_end_local": "2026-02-29T12:00:00"}),
            ("task_deferred", {"actionable": True}),
            ("task_deferred", {"defer": None}),
            ("moved_dst", {"view_local_date": "2026-02-30"}),
            ("moved_dst", {"origin_id": "private"}),
            ("local_window", {"occurrence": fixture("moved_dst")["occurrence"]}),
        ):
            with self.subTest(name=name, updates=updates):
                self.assertFalse(self.validator.is_valid(fixture(name) | updates))
        moved = fixture("moved_dst")
        for change in ({"timezone_database_version": "system_current"}, {"local_date": "2026-02-29"}, {"anchor_role": "task_due"}):
            moved["original"]["primary"] = fixture("moved_dst")["original"]["primary"] | change
            self.assertFalse(self.validator.is_valid(moved))

    def test_defer_does_not_change_occurrence_lifecycle(self):
        task = fixture("task_deferred")
        occurrence = fixture("moved_dst")["occurrence"] | {"occurrence_key": "task-selector", "occurrence_id": "task-occurrence"}
        self.check_placement("task_deferred", task | {"occurrence": occurrence})
        completed = occurrence | {"actionable": False, "lifecycle": "completed"}
        self.check_placement("task_deferred", task | {"occurrence": completed})
        self.assertFalse(self.validator.is_valid(fixture("moved_dst") | {"actionable": False, "occurrence": completed}))
        self.assertFalse(self.validator.is_valid(task | {"occurrence": occurrence | {"actionable": False}}))

    def test_cancelled_event_cannot_be_actionable(self):
        event = fixture("moved_dst")
        event["occurrence"].update(lifecycle="cancelled", actionable=False)
        self.assertTrue(event["actionable"])
        self.assertFalse(self.validator.is_valid(event))
        self.check_placement("moved_dst", event | {"actionable": False})

    def test_exclusive_boundary_and_zero_duration(self):
        for start, end, expected in self.vectors["utc_boundaries"]:
            self.assertEqual(overlaps(start, end, "2026-12-12T00:00:00Z", "2026-12-13T00:00:00Z"), expected)
        event = fixture("event_overlap")
        for zero in (True, False):
            point = {"anchor_role": "event_start", "anchor_kind": "instant_utc", "utc_instant": "2026-12-12T00:00:00Z"}
            facts = {"primary": point, "end": point | {"anchor_role": "event_end"} if zero else None}
            event.update(
                original=facts,
                expressed=facts,
                sort_at_utc=point["utc_instant"],
                view_local_date="2026-12-12",
                view_local_time="00:00:00",
                end_at_utc=point["utc_instant"] if zero else None,
                view_end_local="2026-12-12T00:00:00" if zero else None,
            )
            self.check_placement("event_overlap", event)

    def test_view_midnight_and_count_gap(self):
        missing = self.vectors["missing_midnight"]
        for day in missing["range"]:
            midnight(date.fromisoformat(day), missing["zone"])
        day = date.fromisoformat(missing["authored"]["local_date"])
        midnight(day, missing["authored"]["timezone"])
        self.assertEqual(missing["expected"], "unplaced")
        with self.assertRaisesRegex(AssertionError, "no unique"):
            midnight(day, missing["zone"])
        case = self.vectors["count_across_gap"]
        valid = [wall for wall in case["daily"] if instants(datetime.fromisoformat(wall), case["zone"])]
        counted = valid[: int(case["count"])]
        self.assertEqual([x for x in counted if x not in case["excluded"]], case["expected"])

    def test_skipped_original_date_does_not_unplace_a_moved_civil_occurrence(self):
        case = self.vectors["missing_midnight"]
        event = fixture("all_day")
        event.update(case["moved"])
        event["original"]["primary"].update(case["authored"])
        event["original"]["end"] = None
        event["expressed"]["primary"]["local_date"] = event["view_local_date"]
        event["expressed"]["end"] = None
        args = {
            "view_zone": case["zone"], "range_start": case["range"][0], "range_end": case["range"][1],
            "evaluated_at_utc": "2011-12-29T12:00:00Z",
        }
        self.validator.validate(event)
        assert_placement(event, **args)
        # The same missing date still prevents placement when it is the effective date.
        with self.assertRaisesRegex(AssertionError, "no unique"):
            assert_placement(event | {"expressed": event["original"]}, **args)

    def test_explicit_civil_end_across_skipped_view_date(self):
        case = self.vectors["missing_midnight"]
        span = case["moved_across_skip"]
        event = fixture("all_day")
        event["occurrence"] = case["moved"]["occurrence"]
        event["original"]["primary"].update(case["authored"])
        event["original"]["end"]["local_date"] = span["original_end_date"]
        event["expressed"]["primary"]["local_date"], event["expressed"]["end"]["local_date"] = span["expressed_dates"]
        event.update(span["expected"])
        args = {
            "view_zone": case["zone"], "range_start": case["range"][0], "range_end": case["range"][1],
            "evaluated_at_utc": "2011-12-29T12:00:00Z",
        }
        self.validator.validate(event)
        assert_placement(event, **args)
        with self.assertRaises(AssertionError):
            assert_placement(event | {"occupied_end_date_exclusive": "2011-12-30"}, **args)

    def test_local_window_and_fall_fold(self):
        window = fixture("local_window")
        for field in ("original", "expressed"):
            window[field]["primary"]["window_end_utc"] = "2026-03-09T05:00:00Z"
        with self.assertRaises(AssertionError):
            bounds(window["expressed"])
        anchor = fixture("moved_dst")["expressed"]["primary"] | {
            "local_date": "2026-11-01",
            "utc_instant": "2026-11-01T05:30:00Z",
            "resolution_kind": "ambiguous_earliest_instant",
        }
        self.assertEqual(instant(anchor), datetime.fromisoformat(anchor["utc_instant"]))
        with self.assertRaises(AssertionError):
            instant(anchor | {"utc_instant": "2026-11-01T06:30:00Z"})

    def test_end_in_series_basis_across_dst(self):
        moved = fixture("moved_dst")
        original, expressed = moved["original"], moved["expressed"]
        zone = expressed["primary"]["timezone"]
        start = instant(expressed["primary"])

        def wall(anchor):
            return datetime.fromisoformat(anchor["local_date"] + "T" + anchor["local_time"])

        inherited = wall(expressed["primary"]) + (wall(original["end"]) - wall(original["primary"]))
        ends = {"inherit": instants(inherited, zone)[0], "replace": instant(expressed["end"]), "clear": None}
        view, first, stop, _ = self.vectors["placements"]["moved_dst"]
        for case in self.vectors["dst_end_variants"]:
            end = ends[case["mode"]]
            self.assertEqual(end and end.strftime("%Y-%m-%dT%H:%M:%SZ"), case["end_at_utc"])
            self.assertEqual(
                overlaps(start, end, midnight(date.fromisoformat(first), view), midnight(date.fromisoformat(stop), view)), case["included"]
            )

    def test_distant_exceptions(self):
        v = self.vectors["distant_exceptions"]
        # A fixed daily example, not expansion from the seed or a rank algorithm.
        original = {f"2026-12-{day}T10:00:00Z" for day in (12, 13, 14)}
        original.update(v["moves"], v["end_overrides"], v["additions"])
        original.difference_update(v["exclusions"])
        duration = datetime.fromisoformat(v["rule"]["end"]) - datetime.fromisoformat(v["rule"]["start"])
        selected = []
        for key in original:
            start = v["moves"].get(key, key)
            end = v["end_overrides"].get(key, (datetime.fromisoformat(start) + duration).strftime("%Y-%m-%dT%H:%M:%SZ"))
            if overlaps(start, end, v["range_start"], v["range_end"]):
                selected.append((start, key))
        self.assertEqual([key for _, key in sorted(selected)], v["expected_originals"])
        prior, current = v["prior_move_identity"], v["current_move_identity"]
        self.assertEqual(current["occurrence_key"], prior["occurrence_key"])
        self.assertNotEqual(current["recurrence_revision_id"], prior["recurrence_revision_id"])
        self.assertNotEqual(current["occurrence_id"], prior["occurrence_id"])
