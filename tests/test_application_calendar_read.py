"""Private CAL1 reads against disposable ledgers, not public response tests."""

import json
import unittest
from contextlib import contextmanager
from dataclasses import replace
from unittest.mock import patch

from spine.commands import handle
from spine.core.schedule import system_timezone_database_version
from spine.ledger.calendar_index_migration import INDEX_NAME, install_calendar_index_candidate
from spine.ledger.relations import create_item_relation
from spine.web.calendar_placement import CalendarSchemas
from spine.web.calendar_read import CalendarBudget, read_calendar_cores
from spine.web.errors import WebError
from spine.web.read_contracts import ReadContracts
from tests import test_independent_activity_read_foundation as helpers
from tests.test_application_calendar_contracts import CASES, CONTRACTS, SCHEMAS, load, wire
from tests.test_application_calendar_integration import example_rows
from tests.test_trusted_web_runtime import AT


def instant(value):
    return {"anchor_kind": "instant_utc", "utc_instant": value}


def civil(day, kind="local_date", zone="America/Toronto"):
    return {"anchor_kind": kind, "local_date": day, "timezone": zone, "timezone_database_version": system_timezone_database_version()}


class MeasuredBudget(CalendarBudget):
    def __init__(self, contracts, config):
        super().__init__(contracts, config=config)
        self.sql = []

    @contextmanager
    def active(self, db):
        db.set_trace_callback(self.sql.append)
        with super().active(db):
            yield


class CalendarReadCase(unittest.TestCase):
    base = helpers.ReadCoreFoundationTests
    ok, provision = base.ok, base.provision
    related, adopt, event, run_command = base.related, base.adopt, base.event, base.run_command

    def setUp(self):
        self.base.setUp(self)
        install_calendar_index_candidate(self.db)

    @classmethod
    def setUpClass(cls):
        cls.reads = ReadContracts(CONTRACTS)
        cls.schemas = CalendarSchemas(SCHEMAS, cls.reads)

    def body(self, **filters):
        body = wire("request")
        del body["expected_access_epoch"], body["request"]["include"], body["request"]["limit"]
        body["request"].update(timezone_database_version=system_timezone_database_version())
        body["request"].update(filters)
        return body

    def read(self, subject="owner", *, budget=None, at=AT, body=None, **filters):
        return read_calendar_cores(
            self.service.config,
            self.reads,
            self.schemas,
            self.body(**filters) if body is None else body,
            selection=lambda: (self.accounts[subject], "select"),
            now=lambda: at,
            budget=budget,
        )

    def create(self, name, kind, **facts):
        request = dict(command_id=name, title=name, actor_subject_id="owner", created_at_utc=AT, **facts)
        return self.ok(handle(kind + ".create", request, self.ctx))["item_id"]

    def appointment(self, name, start, end=None):
        facts = dict(start_anchor=start, all_day=start["anchor_kind"] == "local_date")
        if end:
            facts["end_anchor"] = end
        return self.create(name, "event", **facts)

    def own(self, *items):
        self.provision(
            item_adoptions=[
                dict(
                    operation="create",
                    item_id=item,
                    expected_item_version="1",
                    owner_scope=dict(owner_kind="subject", owner_subject_id="owner"),
                )
                for item in items
            ]
        )

    def seed_example(self):
        case = load(CASES / "integration/consumer.json")
        expected, _ = example_rows(case)
        ids = []
        for row in expected:
            name, p = row["item_id"], row["placement"]
            primary = instant(p["sort_at_utc"])
            if row["item_type"] == "event":
                ids.append(self.appointment(name, primary))
            else:
                extra = {"defer_until_anchor": instant(p["defer"]["until_utc"])} if p["defer"]["until_utc"] else {}
                ids.append(self.create(name, "task", due_anchor=primary, **extra))
        self.own(*ids)
        positions = case["positions"]
        prep, lesson, unassigned = (ids[positions[name] - 1] for name in ("prep", "class", "unassigned"))
        with self.db:
            self.db.execute("INSERT INTO item_subject_roles VALUES('role',?,1,'other','assignee','active',?)", (prep, AT))
        edge = self.connect(prep, lesson)
        return case, expected, ids, prep, lesson, unassigned, edge

    def connect(self, source, target, kind="part_of", **kwargs):
        return create_item_relation(
            self.db,
            source_item_id=source,
            target_item_id=target,
            relation_type=kind,
            created_at_utc=AT,
            created_by_subject_id="owner",
            **kwargs,
        )


class CalendarReadTests(CalendarReadCase):
    def test_normalization_and_admission(self):
        view = self.read().view
        self.assertEqual((view.query["include"], view.query["limit"]), ([], "50"))
        self.assertEqual(view.query_hash, self.read(include=[], limit="50").view.query_hash)
        self.assertEqual(self.read(include=["people", "actions"]).view.query["include"], ["actions", "people"])
        for bad in (
            dict(limit="1\n"),
            dict(limit="101"),
            dict(cursor=wire("page_1")["result"]["next_cursor"]),
            dict(include=["people"] * 2),
            dict(start_date="2026-02-29"),
            dict(timezone_database_version="system_current"),
            dict(timezone="Pacific/Apia", start_date="2011-12-30", end_date_exclusive="2011-12-31"),
            dict(end_date_exclusive="2027-01-13"),
            dict(end_date_exclusive="2026-12-12"),
            dict(item_ids=["secret"]),
            dict(evaluated_at_utc=AT),
        ):
            with self.subTest(bad=bad), self.assertRaises(WebError) as err:
                self.read(**bad)
            self.assertEqual(err.exception.code, "invalid_request")
        with self.assertRaises(WebError) as err:
            self.read(body={**self.body(), "expected_access_epoch": "123"})
        self.assertEqual(err.exception.code, "access_changed")
        with self.assertRaises(WebError) as err:
            self.schemas.normalize(self.body(timezone_database_version="missing"))
        self.assertEqual(err.exception.code, "domain_failure")

    def test_group_discovery_and_grant_deduplication(self):
        self.ok(
            handle(
                "subject_group.upsert",
                dict(command_id="group", actor_subject_id="owner", group_id="group", display_name="Our group", updated_at_utc=AT),
                self.ctx,
            )
        )
        self.provision(
            memberships=[
                dict(operation="create", group_id="group", subject_id=s, role=r, starts_at_utc=AT)
                for s, r in (("owner", "owner"), ("other", "member"))
            ]
        )
        group = dict(owner_kind="subject_group", owner_group_id="group")
        start = instant("2026-12-12T08:00:00Z")
        shared = self.appointment("group-item", start)
        granted = self.appointment("shared-item", start)
        self.provision(item_adoptions=[dict(operation="create", item_id=shared, expected_item_version="1", owner_scope=group)])
        self.own(granted)
        self.provision(
            grants=[
                dict(
                    operation="create",
                    resource_kind="item",
                    resource_id=granted,
                    resource_owner_revision="1",
                    grantee=group,
                    operations=["item.read"],
                    starts_at_utc=AT,
                    ends_at_utc=None,
                )
            ]
        )
        for subject in ("owner", "other"):
            rows = self.read(subject, include=["actions"]).entries
            self.assertCountEqual([row["item_id"] for row in rows], [shared, granted])
            for row in rows:
                actions = row["sections"]["actions"]["value"]["eligibility"]
                self.assertEqual(actions["schedule.cancel"], "eligible" if subject == "owner" else "unmet")
                self.assertEqual(actions["task.complete"], "unsupported")

    def test_no_reverse_binding_lookup_or_hidden_follower_effect(self):
        source = self.run_command("schedule.create", self.event())["result"]["item_id"]
        filters = dict(start_date="2026-08-14", end_date_exclusive="2026-08-15", include=["actions", "linked_items"])
        before = self.read(**filters)
        self.assertEqual([r["item_id"] for r in before.entries], [source])
        self.adopt(self.related(source), "other")
        with patch("spine.web.calendar_read.load_temporal_binding", side_effect=AssertionError):
            self.assertEqual(before, self.read(**filters))

    def test_overlap_points_and_exclusive_midnight(self):
        before = instant("2026-12-11T22:00:00Z")
        start = instant("2026-12-12T00:00:00Z")
        end = instant("2026-12-13T00:00:00Z")
        self.own(
            self.appointment("miss", before, start),
            self.appointment("cross", before, end),
            self.appointment("point", start),
            self.appointment("zero", start, start),
            self.appointment("later", end),
        )
        rows = self.read(limit="1").entries
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["title"], "cross")
        facts = {r["title"]: r["placement"] for r in rows}
        self.assertEqual(facts["cross"]["occupied_start_date"], "2026-12-12")
        self.assertEqual(facts["cross"]["view_local_date"], "2026-12-11")
        self.assertEqual(facts["cross"]["occupied_end_date_exclusive"], "2026-12-13")
        self.assertIsNone(facts["point"]["end_at_utc"])
        self.assertEqual(facts["zero"]["end_at_utc"], start["utc_instant"])

    def test_local_fold_in_pinned_view_and_civil_month(self):
        start = {**civil("2026-11-01", "local_instant"), "local_time": "01:30:00"}
        self.own(self.appointment("fold", start))
        data = self.read(start_date="2026-11-01", end_date_exclusive="2026-12-01", timezone="America/Toronto")
        self.assertEqual((data.view.stop - data.view.start).total_seconds(), (30 * 24 + 1) * 3600)
        p = data.entries[0]["placement"]
        self.assertEqual(p["sort_at_utc"], "2026-11-01T05:30:00Z")
        self.assertEqual(p["expressed"]["primary"]["resolution_kind"], "ambiguous_earliest_instant")
        self.assertEqual(p["view_local_time"], "01:30:00")

    def test_cost_of_two_complete_reads(self):
        case, expected, ids, prep, lesson, unassigned, edge = self.seed_example()
        budget = MeasuredBudget(self.reads, self.service.config)
        for query in case["queries"]:
            data = self.read(budget=budget, at=case["evaluated_at_utc"], include=case["include"], limit=query["limit"])
            self.assertEqual([r["item_id"] for r in data.entries], ids)
            self.assertEqual([r["placement"] for r in data.entries], [r["placement"] for r in expected])
            for row in data.entries:
                sections, item = row["sections"], row["item_id"]
                expected_role = {prep: "assigned", unassigned: "unassigned"}.get(item)
                self.assertEqual(sections["people"]["value"]["responsibility_state"], expected_role)
                self.assertEqual(sections["linked_items"]["value"]["relation_ids"], [edge] if item in (prep, lesson) else [])
            self.assertEqual(
                data.link_map["relations"],
                [dict(relation_id=edge, relation_type="part_of", relation_status="active", source_item_id=prep, target_item_id=lesson)],
            )
            self.assertEqual([r["item_id"] for r in data.link_map["endpoints"]], sorted([prep, lesson]))
        queries = [s for s in budget.sql if "UNION ALL" in s or "AS recurring" in s or "temporal_anchors WHERE" in s]
        self.assertEqual(len(queries), 6)
        plans = [row[3] for sql in queries for row in self.db.execute("EXPLAIN QUERY PLAN " + sql)]
        for index in (
            "item_access_owners_subject",
            "item_access_owners_group",
            "access_grants_subject",
            "access_grants_group",
        ):
            self.assertTrue(any(index in line for line in plans), plans)
        # Fetching the actual revision ID can favor the unique set/version
        # index over the former covering index used by the EXISTS probe.
        self.assertTrue(any("SEARCH rr " in p and "recurrence_set_id=? AND source_item_version" in p for p in plans), plans)
        self.assertFalse(any(line.startswith("SCAN ") for line in plans), plans)
        self.assertLessEqual(budget.steps["core"], 75000)
        optional = [s for s in budget.sql if "WITH roots(id)" in s or "WITH requested(item_id, version)" in s]
        self.assertEqual(len(optional), 4)
        plans = [row[3] for sql in optional for row in self.db.execute("EXPLAIN QUERY PLAN " + sql)]
        self.assertTrue(any("SEARCH" in line and INDEX_NAME in line for line in plans), plans)
        for pair in ("source_item_id=? AND target_item_id=?", "item_id=? AND version=?"):
            self.assertTrue(any("SEARCH" in line and pair in line for line in plans), plans)
        self.assertLessEqual(budget.steps["optional"], 25000)
        self.assertLessEqual(budget.bytes["optional"], 1048576)
        self.assertEqual(len(budget.resources), 41)
        self.assertEqual(budget.proof_rows, 84)
        self.assertFalse(any(s.startswith(("INSERT", "UPDATE", "DELETE")) for s in budget.sql))

    def test_windows_untimed_defer_and_order(self):
        day = "2026-03-08"
        tomorrow = "2026-03-09"
        now = instant(day + "T06:00:00Z")
        bad = dict(anchor_kind="utc_window", window_start_utc=now["utc_instant"], window_end_utc=now["utc_instant"])
        self.own(
            self.create("untimed", "task"),
            self.create("defer-only", "task", defer_until_anchor=now),
            self.create("local", "task", due_anchor=civil(day, "local_window")),
            self.create("utc", "task", due_anchor={**bad, "window_start_utc": day + "T03:00:00Z"}),
            self.create("date", "task", due_anchor=civil(day), defer_until_anchor=now),
            self.create("empty", "task", due_anchor=bad),
        )
        result = self.read(start_date=day, end_date_exclusive=tomorrow, timezone="America/Toronto", at=now["utc_instant"])
        self.assertEqual([r["title"] for r in result.entries], ["utc", "date", "local"])
        self.assertEqual(result.coverage, "incomplete")
        self.assertEqual([r["title"] for r in result.unplaced_items], ["empty"])
        _, dated, local = [r["placement"] for r in result.entries]
        self.assertTrue(dated["all_day"])
        self.assertFalse(local["all_day"])
        self.assertEqual(local["end_at_utc"], tomorrow + "T04:00:00Z")
        self.assertEqual(dated["defer"]["state"], "defer_elapsed")
        self.assertTrue(dated["actionable"])

    def test_skipped_date_does_not_shorten_civil_span(self):
        self.own(
            self.appointment("civil", civil("2011-12-29"), civil("2011-12-31")),
            self.appointment("missing", civil("2011-12-29")),
        )
        result = self.read(start_date="2011-12-29", end_date_exclusive="2012-01-01", timezone="Pacific/Apia")
        self.assertEqual([r["title"] for r in result.unplaced_items], ["missing"])
        self.assertEqual(result.entries[0]["placement"]["occupied_end_date_exclusive"], "2011-12-31")

    def test_protected_binding_precedes_date_filter(self):
        source = self.run_command("schedule.create", self.event())["result"]["item_id"]
        follow = self.related(source)
        copied = self.related(source, "snapshot", "copy")
        self.adopt(follow, "other")
        self.adopt(copied, "other")
        visible = self.appointment("visible", instant("2026-12-12T08:00:00Z"))
        self.adopt(visible, "other")
        with patch("spine.web.calendar_read.binding_state", side_effect=AssertionError):
            for limit in ("1", "100"):
                data = self.read("other", limit=limit)
                self.assertEqual([r["item_id"] for r in data.entries], [visible])
                self.assertEqual(data.coverage, "incomplete")
                self.assertEqual([r["item_id"] for r in data.unplaced_items], [follow])
                self.assertNotIn(source, json.dumps(data.unplaced_items))
                self.assertNotIn("placement", data.unplaced_items[0])
        self.provision(
            grants=[
                dict(
                    operation="create",
                    resource_kind="item",
                    resource_id=source,
                    resource_owner_revision="1",
                    grantee=dict(owner_kind="subject", owner_subject_id="other"),
                    operations=["item.read"],
                    starts_at_utc=AT,
                    ends_at_utc="2026-12-13T00:00:00Z",
                )
            ]
        )
        self.assertEqual(self.read("other").coverage, "complete")
        self.assertEqual(self.read("other", at="2026-12-13T00:00:00Z").coverage, "incomplete")
        self.ok(
            handle(
                "event.update",
                dict(
                    command_id="moved",
                    actor_subject_id="owner",
                    item_id=source,
                    target_version="1",
                    updated_at_utc=AT,
                    patch={"title": "Changed"},
                ),
                self.ctx,
            )
        )
        stale = self.read("other")
        self.assertEqual(stale.coverage, "incomplete")
        self.assertEqual(stale.unplaced_items, data.unplaced_items)

    def test_terminal_and_archive_filters(self):
        start = instant("2026-12-12T00:00:00Z")
        task = self.create("closed", "task", due_anchor=start)
        event = self.appointment("archived", start)
        cancelled = self.appointment("cancelled", start)
        self.own(task, event, cancelled)
        self.ok(
            handle(
                "task.complete",
                dict(command_id="done", actor_subject_id="owner", item_id=task, target_version="1", completed_at_utc=AT),
                self.ctx,
            )
        )
        self.ok(
            handle(
                "item.archive",
                dict(command_id="archive", actor_subject_id="owner", item_id=event, target_version="1", archived_at_utc=AT),
                self.ctx,
            )
        )
        self.ok(
            handle(
                "event.cancel",
                dict(command_id="cancel", actor_subject_id="owner", item_id=cancelled, target_version="1", cancelled_at_utc=AT),
                self.ctx,
            )
        )
        self.assertEqual(self.read().entries, [])
        rows = self.read(include_terminal=True).entries
        self.assertEqual([r["item_id"] for r in rows], [cancelled, task])
        for row in rows:
            self.assertEqual(row["current_version"], "2")
            self.assertFalse(row["placement"]["actionable"])

    def test_series_projects_occurrences_not_a_singleton(self):
        request = self.event()
        request["request"]["scheduled_time"]["recurrence"] = {
            "rules": [
                {
                    "frequency": "DAILY",
                    "interval": "1",
                    "seed": "2026-08-14T10:00:00",
                    "start_bound": "2026-08-14T10:00:00",
                    "end_condition": {"kind": "count", "count": "3"},
                }
            ]
        }
        self.run_command("schedule.create", request)
        self.assertEqual(self.read().entries, [])
        rows = self.read(start_date="2026-08-14", end_date_exclusive="2026-08-18").entries
        self.assertEqual(len(rows), 3)
        self.assertEqual(len({r["placement"]["occurrence"]["occurrence_id"] for r in rows}), 3)
        self.assertEqual(self.read("other").coverage, "complete")

    def test_exact_budget_and_overflow(self):
        budget = CalendarBudget(self.reads, config=self.service.config, clock=lambda: 0)
        for n in range(100):
            budget.resolve("item", str(n))
        budget.resolve("item", "0")
        with self.assertRaises(WebError):
            budget.resolve("item", "100")
        budget.charge_proof(100)
        with self.assertRaises(WebError):
            budget.charge_proof(1)
        budget.steps["core"] = 75000
        budget.check()
        self.assertEqual(budget.progress(), 1)
        self.assertEqual(budget.interruption.code, "capacity_exceeded")

    def test_smaller_host_allowance_aborts_snapshot_without_partial_result(self):
        budget = CalendarBudget(self.reads, config=replace(self.service.config, sql_steps=20))
        with self.assertRaises(WebError) as err:
            self.read(budget=budget)
        self.assertEqual(err.exception.code, "capacity_exceeded")
        self.assertEqual(budget.steps["core"], 21)

    def test_catalog_overflow_precedes_range_and_pagination(self):
        day = instant("2026-12-12T12:00:00Z")
        elsewhere = instant("2026-12-10T12:00:00Z")
        ids = [self.appointment(f"item-{n}", day if n == 0 else elsewhere) for n in range(101)]
        for start in range(0, 101, 40):
            self.own(*ids[start : start + 40])
        for limit in ("1", "100"):
            with self.assertRaises(WebError) as err:
                self.read(limit=limit)
            self.assertEqual(err.exception.code, "capacity_exceeded")
        self.assertEqual(self.read("other").entries, [])
