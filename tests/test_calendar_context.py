"""CAL3 context in disposable ledgers, before any public paging or release."""

from unittest.mock import patch

from spine.commands import handle
from spine.core.canonical_json import canonical_json_bytes
from spine.ledger.calendar_index_migration import INDEX_NAME
from spine.web import calendar_sections
from spine.web.calendar_links import _pair_reserve
from spine.web.errors import WebError
from tests import test_application_calendar_series as series_helpers
from tests.test_application_calendar_read import AT, CalendarReadCase, MeasuredBudget, civil, instant

DAY = "2026-12-12"
WHEN = instant(DAY + "T11:00:00Z")
UNAVAILABLE = {
    "availability": "unavailable",
    "scope": "authorized_only",
    "coverage": "incomplete",
    "reason_code": "context_unavailable",
}


class CalendarContextTests(CalendarReadCase):
    series = series_helpers.CalendarSeriesTests.series
    change = series_helpers.CalendarSeriesTests.change

    def grant(self, item, *, edit=False):
        self.provision(
            grants=[
                dict(
                    operation="create",
                    resource_kind="item",
                    resource_id=item,
                    resource_owner_revision="1",
                    grantee=dict(owner_kind="subject", owner_subject_id="other"),
                    operations=["item.read", "item.edit"] if edit else ["item.read"],
                    starts_at_utc=AT,
                    ends_at_utc=None,
                )
            ]
        )

    def test_not_requested_makes_no_optional_reads(self):
        self.own(self.appointment("class", WHEN))
        budget = MeasuredBudget(self.reads, self.service.config)
        with patch("spine.web.calendar_sections.load_links", side_effect=AssertionError):
            data = self.read(budget=budget)
        sections = data.entries[0]["sections"]
        self.assertEqual(list(sections), list(calendar_sections.ORDER))
        for value in sections.values():
            self.assertEqual(value, {"availability": "not_requested", "scope": "authorized_only"})
        self.assertEqual((budget.steps["optional"], budget.bytes["optional"]), (0, 0))
        self.assertEqual(data.link_map, {"relations": [], "endpoints": []})

    def test_action_precedence_and_root_level_grants(self):
        scheduled = self.appointment("scheduled", dict(civil(DAY, "local_instant"), local_time="12:00:00"))
        all_day = self.appointment("all-day", civil(DAY))
        window = self.create("window", "task", due_anchor=civil(DAY, "local_window"))
        terminal = self.create("closed", "task", due_anchor=WHEN)
        self.own(scheduled, all_day, window, terminal)
        self.ok(
            handle(
                "task.complete",
                dict(command_id="complete", actor_subject_id="owner", item_id=terminal, target_version="1", completed_at_utc=AT),
                self.ctx,
            )
        )
        self.grant(scheduled, edit=True)
        self.grant(window)

        def actions(subject):
            data = self.read(subject, include=["actions"], include_terminal=True)
            result = {}
            for r in data.entries:
                value = r["sections"]["actions"]["value"]
                self.assertEqual(
                    (value["item_id"], value["target_version"], value["target_scope"]), (r["item_id"], r["current_version"], "item")
                )
                result[r["item_id"]] = value["eligibility"]
            return result

        mine = actions("owner")
        self.assertEqual(mine[scheduled], {"schedule.update": "eligible", "schedule.cancel": "eligible", "task.complete": "unsupported"})
        self.assertEqual(mine[all_day]["schedule.update"], "unmet")
        self.assertEqual(mine[window], {"schedule.update": "unmet", "schedule.cancel": "eligible", "task.complete": "eligible"})
        self.assertEqual(set(mine[terminal].values()), {"unmet"})
        shared = actions("other")
        self.assertEqual(shared[scheduled], mine[scheduled])
        self.assertEqual(set(shared[window].values()), {"unmet"})

    def test_unplaced_task_allows_completion_without_disclosing_source(self):
        source = self.run_command("schedule.create", self.event())["result"]["item_id"]
        task = self.related(source)
        self.adopt(task, "other")
        data = self.read("other", include=["actions", "linked_items"])
        self.assertEqual(data.entries, [])
        self.assertEqual(data.link_map, {"relations": [], "endpoints": []})
        (row,) = data.unplaced_items
        self.assertNotIn(source, str(row))
        self.assertEqual(
            row["sections"]["actions"]["value"]["eligibility"],
            {"schedule.update": "not_established", "schedule.cancel": "eligible", "task.complete": "eligible"},
        )
        self.grant(source)
        shared = self.read("other", start_date="2026-08-14", end_date_exclusive="2026-08-15", include=["linked_items"])
        (edge,) = shared.link_map["relations"]
        self.assertEqual((edge["source_item_id"], edge["target_item_id"], edge["relation_type"]), (task, source, "part_of"))
        self.assertNotIn("binding", str(shared.link_map))

    def test_granted_bare_directed_relationships_only_one_hop(self):
        teacher = self.appointment("class", WHEN)
        prep = self.create("prep", "task", due_anchor=instant("2026-12-10T10:00:00Z"))
        waiting = self.create("waiting", "task")
        extra = self.create("not-a-neighbor", "task")
        self.own(teacher, extra)
        self.adopt(prep, "other")
        self.adopt(waiting, "other")
        self.grant(teacher)
        self.grant(extra)
        first = self.connect(prep, teacher, metadata_json="{}")
        second = self.connect(teacher, waiting, "depends_on")
        self.connect(prep, extra, "depends_on")
        self.connect(teacher, extra, relation_status="inactive")
        self.ok(
            handle(
                "item.archive",
                dict(command_id="archive", actor_subject_id="other", item_id=waiting, target_version="1", archived_at_utc=AT),
                self.ctx,
            )
        )
        data = self.read("other", include=["linked_items"])
        self.assertEqual([r["item_id"] for r in data.entries], [teacher])
        self.assertEqual(data.entries[0]["sections"]["linked_items"]["value"]["relation_ids"], sorted([first, second]))
        self.assertEqual([r["item_id"] for r in data.link_map["endpoints"]], sorted([teacher, prep, waiting]))
        endpoint = next(r for r in data.link_map["endpoints"] if r["item_id"] == waiting)
        self.assertEqual(endpoint["status"], "archived")
        self.assertEqual(
            [(r["source_item_id"], r["target_item_id"], r["relation_type"]) for r in data.link_map["relations"]],
            [pair for _, pair in sorted([(first, (prep, teacher, "part_of")), (second, (teacher, waiting, "depends_on"))])],
        )
        reverse = self.read("other", start_date="2026-12-10", end_date_exclusive="2026-12-11", include=["linked_items"])
        self.assertIn(first, reverse.entries[0]["sections"]["linked_items"]["value"]["relation_ids"])
        self.assertNotIn(second, str(reverse.link_map))

    def test_only_hidden_or_opaque_links_equal_absence(self):
        lesson = self.appointment("lesson", WHEN)
        other = self.create("also-readable", "task")
        self.own(lesson, other)
        include = ["actions", "linked_items"]
        before = self.read(include=include)
        self.connect(other, lesson, metadata_json='{"private":true}')
        self.connect(lesson, other, metadata_json="{ }")
        for i in range(12):
            hidden = self.create(f"hidden-{i}", "task")
            self.connect(hidden, lesson)
            self.connect(lesson, hidden, "depends_on")
        self.assertEqual(self.read(include=include), before)
        self.assertEqual(before.entries[0]["sections"]["linked_items"]["value"], {"relation_ids": []})

    def test_occurrences_share_parent_context_and_canonical_endpoint(self):
        item = self.series(DAY + "T10:00:00", name="Course", count=2)
        self.change(item, DAY + "T10:00:00", common_detail_patch={"title": "Substitute"})
        prep = self.create("prep", "task")
        self.own(prep)
        self.connect(prep, item)
        with patch("spine.web.calendar_sections._actions", wraps=calendar_sections._actions) as calls:
            data = self.read(include=list(reversed(calendar_sections.ORDER)), end_date_exclusive="2026-12-14", limit="1")
            calls.assert_called_once()
        a, b = data.entries
        self.assertEqual((a["title"], b["title"]), ("Substitute", "Course"))
        self.assertIs(a["sections"], b["sections"])
        self.assertEqual({s["availability"] for s in a["sections"].values()}, {"available"})
        actions = a["sections"]["actions"]["value"]
        self.assertEqual(actions["target_scope"], "series")
        self.assertEqual(actions["eligibility"]["schedule.update"], "eligible")
        self.assertEqual(actions["target_version"], a["current_version"])
        self.assertEqual(next(r["title"] for r in data.link_map["endpoints"] if r["item_id"] == item), "Course")

    def test_standalone_overflow_never_reconstructed_from_neighbor(self):
        large = self.appointment("large", WHEN)
        small = self.appointment("small", WHEN)
        leaves = [self.create("leaf" + str(i), "task") for i in range(17)]
        self.own(large, small, *leaves)
        shared = self.connect(large, small)
        with self.db:
            self.db.executemany("UPDATE coordination_item_versions SET title=? WHERE item_id=?", [("x" * 4000, k) for k in leaves])
        for leaf in leaves:
            self.connect(leaf, large)
        for limit in ("1", "50"):
            data = self.read(include=["linked_items", "actions"], limit=limit)
            sections = {r["item_id"]: r["sections"] for r in data.entries}
            self.assertEqual(sections[large]["linked_items"], UNAVAILABLE)
            self.assertEqual(sections[large]["actions"]["availability"], "available")
            self.assertEqual(sections[small]["linked_items"]["value"], {"relation_ids": [shared]})
            self.assertEqual([r["item_id"] for r in data.link_map["endpoints"]], sorted([large, small]))
            self.assertEqual([r["relation_id"] for r in data.link_map["relations"]], [shared])

    def test_optional_interrupt_preserves_snapshot_and_recheck_reserve(self):
        self.own(self.appointment("lesson", WHEN))
        budget = MeasuredBudget(self.reads, self.service.config)
        budget.bounds = {**budget.bounds, "optional_sql_vm_steps": 20}
        for n in (1, 2):
            data = self.read(budget=budget, include=["people", "linked_items", "actions"])
            sections = data.entries[0]["sections"]
            self.assertEqual(sections["people"], UNAVAILABLE)
            self.assertEqual(sections["linked_items"], UNAVAILABLE)
            self.assertEqual(sections["actions"]["availability"], "available")
            self.assertEqual(budget.steps["optional"], 10 * n)
            self.assertFalse(budget.interrupted)
            self.assertEqual(data.coverage, "complete")

    def test_missing_or_drifted_index_never_falls_back_or_repairs(self):
        self.own(self.appointment("lesson", WHEN))
        with self.db:
            self.db.execute(f"DROP INDEX {INDEX_NAME}")
        for drifted in (False, True):
            if drifted:
                with self.db:
                    self.db.execute(f"CREATE INDEX {INDEX_NAME} ON coordination_item_relations(source_item_id,target_item_id)")
            # The promoted index is required by runtime preflight, even
            # when the requested projection would not consult its keys.
            before = self.db.execute("PRAGMA schema_version").fetchone()[0]
            for section in ("linked_items", "actions"):
                with self.assertRaises(WebError) as err:
                    self.read(include=[section])
                self.assertEqual(err.exception.code, "admission_unavailable")
            self.assertEqual(self.db.execute("PRAGMA schema_version").fetchone()[0], before)

    def test_empty_and_only_private_at_the_same_pair_budget_boundary(self):
        items = [self.appointment(f"course-{i}", WHEN) for i in range(40)]
        self.own(*items)
        reserve = _pair_reserve(len(items), 0)

        def at_boundary(extra):
            budget = MeasuredBudget(self.reads, self.service.config)
            budget.bounds = {**budget.bounds, "optional_sql_vm_steps": 2 * (reserve + extra)}
            data = self.read(budget=budget, include=["linked_items"])
            self.assertEqual(data.link_map, {"relations": [], "endpoints": []})
            states = [r["sections"]["linked_items"] for r in data.entries]
            self.assertEqual(len(states), len(items))
            if extra:
                self.assertTrue(all(s["value"] == {"relation_ids": []} for s in states))
            else:
                self.assertEqual(states, [UNAVAILABLE] * len(items))
            return data

        before = [at_boundary(extra) for extra in (0, 1)]
        hidden = self.appointment("private", WHEN)
        for item in items:
            self.connect(item, hidden)
            self.connect(hidden, item, "depends_on")
        self.assertEqual(before, [at_boundary(extra) for extra in (0, 1)])

    def test_bare_index_keeps_opaque_edges_out_of_the_sql_budget(self):
        items = [self.appointment(f"course-{i}", WHEN) for i in range(40)]
        self.own(*items)
        edge = self.connect(items[0], items[1], "depends_on")
        hidden = self.appointment("private", WHEN)
        for item in items:
            self.connect(item, hidden, "depends_on")
        budget = MeasuredBudget(self.reads, self.service.config)
        before = self.read(budget=budget, include=["people", "linked_items"])
        self.assertEqual([r["relation_id"] for r in before.link_map["relations"]], [edge])
        with self.db:
            self.db.executemany(
                "INSERT INTO coordination_item_relations VALUES(?,?,?,'part_of','active',?,'owner','{ }')",
                ((f"opaque-{i}-{j}", source, target, AT) for i, source in enumerate(items) for j, target in enumerate(items) if i != j),
            )
        after = self.read(budget=budget, include=["people", "linked_items"])
        self.assertEqual(after, before)
        self.assertLess(budget.steps["optional"], 25000)
        self.assertTrue(all(r["sections"]["linked_items"]["availability"] == "available" for r in after.entries))

    def test_scope_size_and_row_ceilings_count_wrappers_and_never_split_values(self):
        self.own(self.appointment("one", WHEN))
        include = ["actions"]
        base = self.read(include=include).entries[0]["sections"]["actions"]
        size = len(canonical_json_bytes(base))
        for cap, expected in ((size, base), (size - 1, UNAVAILABLE)):
            budget = MeasuredBudget(self.reads, self.service.config)
            budget.bounds = {**budget.bounds, "section_bytes": cap}
            (row,) = self.read(include=include, budget=budget).entries
            self.assertEqual(row["sections"]["actions"], expected)
        budget = MeasuredBudget(self.reads, self.service.config)
        budget.bounds = {**budget.bounds, "optional_total_bytes": 2 * size}
        for _ in range(2):
            (row,) = self.read(include=include, budget=budget).entries
            self.assertEqual(row["sections"]["actions"], base)
        self.assertEqual(budget.bytes["optional"], 2 * size)
        for count in (1000, 1001):
            # Use real projected bucket keys to avoid coupling to status enums.
            policy = self.read(include=["policies"]).entries[0]["sections"]["policies"]["value"]
            policy["count"] = str(count)
            policy["status_counts"]["active"] = str(count)
            with patch("spine.web.calendar_sections.load_evidence", return_value={"policies": {row["item_id"]: (policy, count)}}):
                projection = self.read(include=["policies"]).entries[0]["sections"]["policies"]
            if count == 1000:
                self.assertEqual(projection["value"], policy)
            else:
                self.assertEqual(projection, UNAVAILABLE)

    def test_failed_mandatory_proof_is_not_optional(self):
        self.own(self.appointment("lesson", WHEN))

        def overflow(snapshot, roots):
            snapshot.budget.charge_proof(101)

        with patch("spine.web.calendar_sections.load_people", side_effect=overflow), self.assertRaises(WebError) as err:
            self.read(include=["people"])
        self.assertEqual(err.exception.code, "capacity_exceeded")
