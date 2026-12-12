"""Private recurring-range witnesses on disposable ledgers."""

from datetime import datetime, timedelta
from unittest.mock import patch

from spine.commands import handle
from spine.core.occurrences import expand_recurrence_set
from spine.core.schedule import system_timezone_database_version
from spine.ledger.recurrence import load_current_recurrence_set
from spine.web.calendar_read import CalendarBudget
from spine.web.errors import WebError
from tests.test_application_calendar_read import AT, CalendarReadCase, MeasuredBudget, civil, instant


class CalendarSeriesTests(CalendarReadCase):
    def series(self, seed, *, end=None, name="series", count=90, zone="America/New_York", task=False, defer=None, additions=(), **rule):
        basis = "instant_utc" if seed.endswith("Z") else "local_instant" if "T" in seed else "local_date"

        def anchor(value):
            if basis == "instant_utc":
                return instant(value)
            if basis == "local_date":
                return civil(value, zone=zone)
            return dict(civil(value[:10], basis, zone), local_time=value[11:])

        primary = anchor(seed)
        recurrence = dict(
            time_basis=basis,
            rules=[dict({"frequency": "DAILY"}, seed=seed, start_bound=seed, end_condition={"kind": "count", "count": str(count)}, **rule)],
        )
        if basis != "instant_utc":
            recurrence.update(timezone=zone, timezone_database_version=system_timezone_database_version())
        if additions:
            recurrence["rdates"] = [{"scheduled_fact": fact} for fact in additions]
        primary["recurrence_set"] = recurrence
        if task:
            extra = dict(defer_until_anchor=anchor(defer)) if defer else {}
            item = self.create(name, "task", due_anchor=primary, **extra)
        else:
            item = self.appointment(name, primary, anchor(end) if end else None)
        self.adopt(item)
        return item

    def change(self, item, original, *, remove=False, **changes):
        rec = load_current_recurrence_set(self.db, item_id=item)
        basis = rec["time_basis"]
        stop = datetime.fromisoformat(original) + timedelta(days=1)
        end = stop.date().isoformat() if basis == "local_date" else stop.isoformat().replace("+00:00", "Z")
        raw = expand_recurrence_set(rec, range_start=original, range_end=end).occurrences[0]
        self.assertEqual(raw["original_scheduled_fact"], original)
        action = "remove" if remove else "override"
        req = dict(
            command_id=action + str(rec["revision_number"]),
            actor_subject_id="owner",
            item_id=item,
            target_version=rec["source_item_version"],
            recurrence_set_id=rec["recurrence_set_id"],
            recurrence_revision_id=rec["recurrence_revision_id"],
            target_occurrence_key=raw["occurrence_key"],
            reason_code="calendar_test",
            **changes,
        )
        req["removed_at_utc" if remove else "overridden_at_utc"] = AT
        self.ok(handle("recurrence.instance." + action, req, self.ctx))
        return raw

    def test_distant_exceptions_union_and_revision_identity(self):
        item = self.series("2026-11-01T10:00:00Z", end="2026-11-01T11:00:00Z", additions=["2026-12-13T10:00:00Z"])
        self.change(item, "2026-11-01T10:00:00Z", event_detail_patch={"end_scheduled_fact": "2026-12-12T01:00:00Z"})
        old = self.change(
            item,
            "2026-11-02T10:00:00Z",
            expressed_scheduled_fact="2026-12-12T09:00:00Z",
            common_detail_patch={"title": "New title", "source_ref": "PRIVATE"},
        )
        self.change(item, "2026-12-12T10:00:00Z", expressed_scheduled_fact="2026-12-16T09:00:00Z")
        self.change(item, "2026-12-14T10:00:00Z", remove=True)
        budget = MeasuredBudget(self.reads, self.service.config)
        for _ in range(2):
            with patch("spine.web.calendar_series.expand_recurrence_set", wraps=expand_recurrence_set) as calls:
                rows = self.read(end_date_exclusive="2026-12-15", budget=budget).entries
                self.assertEqual(len(calls.call_args_list), 3)
                for call in calls.call_args_list[1:]:
                    window = call.kwargs
                    self.assertEqual(
                        datetime.fromisoformat(window["range_end"]) - datetime.fromisoformat(window["range_start"]), timedelta(seconds=1)
                    )
            self.assertEqual([r["title"] for r in rows], ["series", "New title", "series"])
            self.assertNotIn("PRIVATE", str(rows))
            extended, moved, merged = [r["placement"] for r in rows]
            self.assertEqual(extended["end_at_utc"], "2026-12-12T01:00:00Z")
            self.assertEqual(extended["occupied_start_date"], "2026-12-12")
            self.assertEqual(moved["occurrence"]["occurrence_key"], old["occurrence_key"])
            self.assertNotEqual(moved["occurrence"]["occurrence_id"], old["occurrence_id"])
            self.assertEqual(moved["end_at_utc"], "2026-12-12T10:00:00Z")
            self.assertEqual(moved["original"]["end"]["utc_instant"], "2026-11-02T11:00:00Z")
            self.assertEqual(merged["sort_at_utc"], "2026-12-13T10:00:00Z")
            rec = load_current_recurrence_set(self.db, item_id=item)
            union = expand_recurrence_set(rec, range_start="2026-12-13T00:00:00Z", range_end="2026-12-14T00:00:00Z").occurrences[0]
            self.assertEqual(union["origin_kind"], "union")
            self.assertEqual(merged["occurrence"]["occurrence_id"], union["occurrence_id"])
        self.assertEqual(budget.definition_rows, 14)
        definitions = [s for s in budget.sql if "c.recurrence_revision_id IN" in s]
        self.assertEqual(len(definitions), 10)
        for sql in definitions:
            plan = [r[3] for r in self.db.execute("EXPLAIN QUERY PLAN " + sql)]
            self.assertTrue(any(line.startswith("SEARCH c ") for line in plan), plan)
            self.assertFalse(any(line.startswith("SCAN ") for line in plan), plan)

    def test_batch_selector_identity_and_arithmetic_seek_from_old_seeds(self):
        items = []
        for frequency, selectors in (
            ("WEEKLY", {"by_weekday": ["SA", "SU"]}),
            ("MONTHLY", {"by_month_day": ["12", "13"]}),
            ("YEARLY", {"by_month": ["12"], "by_month_day": ["12", "13"]}),
        ):
            items.append(self.series("1990-12-12", name=frequency, count=5000, frequency=frequency, **selectors))
        expected = {}
        for item in items:
            rec = load_current_recurrence_set(self.db, item_id=item)
            raw = expand_recurrence_set(rec, range_start="2026-12-12", range_end="2026-12-14").occurrences
            self.assertEqual(len(raw), 2)
            expected[item] = [o["occurrence_id"] for o in raw]
        budget = MeasuredBudget(self.reads, self.service.config)
        rows = self.read(end_date_exclusive="2026-12-14", budget=budget).entries
        for item in items:
            self.assertEqual([r["placement"]["occurrence"]["occurrence_id"] for r in rows if r["item_id"] == item], expected[item])
        self.assertEqual(sum("FROM recurrence_rule_selectors" in s for s in budget.sql), 1)
        self.assertLess(budget.recurrence_work, 100)

    def test_count_after_gap_and_exclusion_and_fall_fold(self):
        item = self.series("2026-03-07T02:30:00", count=2)
        self.change(item, "2026-03-07T02:30:00", remove=True)
        rows = self.read(start_date="2026-03-09", end_date_exclusive="2026-03-11").entries
        self.assertEqual([r["placement"]["sort_at_utc"] for r in rows], ["2026-03-09T06:30:00Z"])
        self.series("2026-10-31T01:30:00", count=2, name="fold")
        rows = self.read(start_date="2026-11-01", end_date_exclusive="2026-11-03").entries
        self.assertEqual([r["placement"]["sort_at_utc"] for r in rows], ["2026-11-01T05:30:00Z"])

    def test_move_across_dst_inherit_replace_clear(self):
        original = "2026-03-07T01:30:00"
        item = self.series(original, end="2026-03-07T03:30:00", count=1, frequency="WEEKLY", by_weekday=["SA"])
        view = dict(start_date="2026-03-08", end_date_exclusive="2026-03-09", timezone="America/Los_Angeles")
        for change, expected in (
            ({}, "2026-03-08T07:30:00Z"),
            ({"event_detail_patch": {"end_scheduled_fact": "2026-03-08T04:30:00"}}, "2026-03-08T08:30:00Z"),
            ({"event_detail_patch": {"end_scheduled_fact": None}}, None),
        ):
            self.change(item, original, expressed_scheduled_fact="2026-03-08T01:30:00", **change)
            eastern = self.read(**{**view, "timezone": "America/New_York"}).entries
            self.assertEqual(len(eastern), 1)
            p = eastern[0]["placement"]
            self.assertEqual(p["original"]["end"]["utc_instant"], "2026-03-07T08:30:00Z")
            self.assertEqual(p["end_at_utc"], expected)
            self.assertEqual(len(self.read(**view).entries), int(expected == "2026-03-08T08:30:00Z"))

    def test_earlier_starts_and_additions(self):
        self.series("2026-12-10", end="2026-12-13", count=1, name="civil")
        self.series("2026-12-11T23:00:00Z", end="2026-12-12T01:00:00Z", count=1, name="utc")
        self.series("2026-12-11T17:00:00", end="2026-12-11T20:00:00", count=1, name="wall", additions=["2026-12-12T11:00:00"])
        rows = self.read().entries
        self.assertEqual([r["title"] for r in rows], ["civil", "wall", "utc", "wall"])
        self.assertTrue(all(r["placement"]["occupied_start_date"] == "2026-12-12" for r in rows))
        self.assertEqual(rows[1]["placement"]["sort_at_utc"], "2026-12-11T22:00:00Z")

    def test_parent_and_overlay_lifecycle_do_not_rewrite_each_other(self):
        item = self.series("2026-12-11T12:00:00Z", task=True, defer="2026-12-11T09:00:00Z", count=3)
        self.change(item, "2026-12-12T12:00:00Z", lifecycle="completed")
        self.change(item, "2026-12-13T12:00:00Z", task_detail_patch={"defer_until_scheduled_fact": None})
        filters = dict(start_date="2026-12-11", end_date_exclusive="2026-12-14")
        rows = self.read(**filters).entries
        self.assertEqual(len(rows), 2)
        first, last = [r["placement"] for r in rows]
        self.assertFalse(first["actionable"])
        self.assertTrue(first["occurrence"]["actionable"])
        self.assertEqual(last["defer"]["state"], "not_deferred")
        self.assertTrue(last["actionable"])
        self.ok(
            handle(
                "task.complete",
                dict(command_id="done", actor_subject_id="owner", item_id=item, target_version="3", completed_at_utc=AT),
                self.ctx,
            )
        )
        self.assertEqual(self.read(**filters).entries, [])
        rows = self.read(**filters, include_terminal=True).entries
        self.assertTrue(all(not r["placement"]["actionable"] and r["detail_status"] == "done" for r in rows))
        self.assertEqual([r["placement"]["occurrence"]["actionable"] for r in rows], [True, False, True])
        self.assertEqual([r["placement"]["occurrence"]["lifecycle"] for r in rows], ["active", "completed", "active"])
        self.assertEqual(rows[1]["placement"]["defer"]["until_utc"], "2026-12-12T09:00:00Z")

    def test_cancelled_override_and_sibling(self):
        item = self.series("2026-12-12T10:00:00Z", count=2)
        self.change(item, "2026-12-12T10:00:00Z", lifecycle="cancelled")
        self.assertEqual(self.read().entries, [])
        rows = self.read(end_date_exclusive="2026-12-14", include_terminal=True).entries
        self.assertEqual([r["placement"]["actionable"] for r in rows], [False, True])
        self.assertEqual(rows[0]["placement"]["occurrence"]["lifecycle"], "cancelled")

    def test_skipped_midnight_suppresses_previously_placed_sibling(self):
        item = self.series("2011-12-28", count=4, zone="Asia/Tokyo")
        result = self.read(start_date="2011-12-28", end_date_exclusive="2012-01-01", timezone="Pacific/Apia")
        self.assertEqual(result.entries, [])
        self.assertEqual(result.coverage, "incomplete")
        self.assertEqual([r["item_id"] for r in result.unplaced_items], [item])
        row = result.unplaced_items[0]
        self.assertNotIn("2011-12", str(row))
        self.assertEqual(row["recurrence"]["source_item_version"], "1")
        self.assertNotIn("placement", row)

    def test_unsplit_window_limit(self):
        seed = datetime(2016, 12, 6)
        start = seed.isoformat() + "Z"
        self.series(start, end=(seed + timedelta(days=3659)).isoformat() + "Z", count=1)
        self.assertEqual(self.read().coverage, "complete")
        with self.assertRaises(WebError) as err:
            self.read(end_date_exclusive="2026-12-14")
        self.assertEqual(err.exception.code, "capacity_exceeded")

    def test_cumulative_definition_and_expansion_maxima(self):
        self.series("2026-12-12T12:00:00Z", count=1)
        budget = CalendarBudget(self.reads, config=self.service.config)
        budget.definition_rows = 996
        self.read(budget=budget)
        cost = budget.recurrence_work
        self.assertGreater(cost, 0)
        self.read(budget=budget)
        self.assertEqual(budget.definition_rows, 1000)
        self.assertEqual(budget.recurrence_work, 2 * cost)
        with self.assertRaises(WebError) as err:
            self.read(budget=budget)
        self.assertEqual(err.exception.code, "capacity_exceeded")
        for extra in (0, 1):
            budget = CalendarBudget(self.reads, config=self.service.config)
            budget.recurrence_work = 100000 - cost + extra
            if not extra:
                self.assertEqual(len(self.read(budget=budget).entries), 1)
                self.assertEqual(budget.recurrence_work, 100000)
            else:
                with self.assertRaises(WebError) as err:
                    self.read(budget=budget)
                self.assertEqual(err.exception.code, "capacity_exceeded")

    def test_combined_row_limit_resets_for_a_new_snapshot(self):
        budget = CalendarBudget(self.reads, config=self.service.config)
        for _ in range(2):
            data = self.read(budget=budget)
            for _ in range(999):
                data.append({"placement": {}})
            data.append({"time": {}})
            self.assertEqual(data.coverage, "incomplete")
            with self.assertRaises(WebError) as err:
                data.append({"placement": {}})
            self.assertEqual(err.exception.code, "capacity_exceeded")
