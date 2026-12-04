"""TC2 private read and exact arithmetic; no scheduler or external worker needed."""

import unittest
from itertools import islice

from spine.commands import CommandContext
from spine.core.errors import SpineValidationError
from spine.core.notifications import normalize_notification_policy
from spine.core.task_completion_opportunities import lifecycle_slots, opportunity_order, utc_order
from spine.core.task_completion_reminders import normalize_task_completion_policy
from spine.ledger.notifications import insert_notification_schedule_policy
from spine.services.task_completion_opportunities import SELECTOR, read_opportunities
from tests.test_task_completion_policy_storage import STAMP, LifecycleLedgerCase, authoring, context


def t(clock):
    return f"2030-06-15T{clock}Z"


class RollingSeekTests(unittest.TestCase):
    def test_seek_across_millennia_precise_floor_and_exclusive_cutoff(self):
        bounds = dict(
            start_at_utc="0001-01-01T00:00:00Z",
            interval_seconds="60",
            cutoff_at_utc="9999-12-31T23:59:00Z",
            range_end_utc="9999-12-31T23:59:59Z",
        )
        self.assertEqual(list(lifecycle_slots(range_start_utc="9999-12-31T23:57:00.000000001Z", **bounds)), ["9999-12-31T23:58:00Z"])
        self.assertEqual(utc_order(t("18:20:00")), utc_order(t("18:20:00.000000000")))
        self.assertLess(utc_order(t("18:20:00.000000001")), utc_order(t("18:20:00.00000001")))
        with self.assertRaises(SpineValidationError):
            utc_order(t("18:20:00.000+01:00"))

    def test_open_ended_iterator_is_lazy_and_never_ends_at_horizon(self):
        bounds = dict(start_at_utc=t("18:20:00"), interval_seconds="600", cutoff_at_utc=None)
        first = list(islice(lifecycle_slots(range_start_utc=STAMP, range_end_utc="9999-12-31T23:59:59Z", **bounds), 3))
        second = list(lifecycle_slots(range_start_utc=t("18:40:00"), range_end_utc=t("19:00:00"), **bounds))
        self.assertEqual(first, [t("18:20:00"), t("18:30:00"), t("18:40:00")])
        self.assertEqual(second, [first[-1], t("18:50:00")])


class LifecycleOpportunityReads(LifecycleLedgerCase):
    def seed(self, *, timed=False, finite_at=None):
        if timed:
            self.item = self.call(
                "task.create",
                command_id="timed",
                title="Books",
                created_at_utc=STAMP,
                due_anchor={"anchor_kind": "instant_utc", "utc_instant": t("19:00:00")},
            )["item_id"]
        wire = authoring()

        def insert(db, version):
            insert_notification_schedule_policy(db, normalized=normalize_task_completion_policy(wire, **context(self.item, str(version))))
            if finite_at:
                finite = {
                    "authoring_contract": "spine.notification-schedule-authoring.v1",
                    "target": {"anchor_role": "task_due", "application_scope": "item"},
                    "schedule": {"kind": "once", "at": {"kind": "absolute_utc", "at_utc": finite_at}},
                    "late_handling": {"kind": "deliver_within", "grace_seconds": "60"},
                }
                insert_notification_schedule_policy(
                    db, normalized=normalize_notification_policy(finite, **context(self.item, str(version), "finite"))
                )

        self.advance(1, insert)

    def read(self, **params):
        r = {
            "contract_version": SELECTOR,
            "item_id": self.item,
            "evaluated_at_utc": STAMP,
            "range_start_utc": STAMP,
            "range_end_utc": t("19:00:00"),
            "limit": "1000",
        } | params
        return read_opportunities(CommandContext(ledger=self.db), r)

    def test_historical_read_works_without_due_anchor_and_never_writes(self):
        self.seed()
        writes = self.db.total_changes
        result = self.read(evaluated_at_utc=t("18:40:00"), include_diagnostics=True)
        self.assertTrue(result["ok"], result)
        self.assertEqual([r["eligible_at_utc"] for r in result["opportunities"]], [t("18:40:00"), t("18:50:00")])
        self.assertEqual([r["eligible_at_utc"] for r in result["diagnostics"]], [t("18:20:00"), t("18:30:00")])
        self.assertTrue(
            all("target_at_utc" not in r and "target_scheduled_fact" not in r and r["actionable"] for r in result["opportunities"])
        )
        self.assertEqual(result, self.read(evaluated_at_utc=t("18:40:00"), include_diagnostics=True))
        # Later inquiry into the same historical interval uses its explicit eval, not today's clock.
        self.assertEqual(len(self.read()["opportunities"]), 4)
        self.assertEqual(self.db.total_changes, writes)

    def test_cross_policy_cursor_ties_and_changed_bindings(self):
        self.seed(timed=True, finite_at=t("18:20:00"))
        full = self.read()["opportunities"]
        page = self.read(limit="1")
        cursor = page["next_cursor"]
        rows = list(page["opportunities"])
        while page["has_more"]:
            page = self.read(limit="1", cursor=page["next_cursor"])
            rows.extend(page["opportunities"])
        self.assertEqual(full, rows)
        self.assertEqual(len(rows), 5)
        self.assertEqual(list(map(opportunity_order, rows)), sorted(map(opportunity_order, rows)))
        for field, value in (
            ("range_end_utc", t("18:59:59")),
            ("evaluated_at_utc", t("18:00:01")),
            ("limit", "2"),
            ("notification_intent_id", rows[0]["notification_intent_id"]),
        ):
            self.assertEqual(self.read(**({"cursor": cursor, "limit": "1"} | {field: value}))["error"]["code"], "stale_cursor")
        self.advance(2)  # Identical schedule semantics do not make a prior version's cursor current.
        self.assertEqual(self.read(cursor=cursor, limit="1")["error"]["field"], "cursor")

    def test_creation_floor_is_not_applied_to_finite_sibling(self):
        self.seed(timed=True, finite_at=t("18:40:01"))
        request = {
            "contract_version": SELECTOR,
            "item_id": self.item,
            "evaluated_at_utc": t("18:39:00"),
            "range_start_utc": t("18:40:00"),
            "range_end_utc": t("18:42:00"),
            "limit": "1",
        }
        self.db.execute("BEGIN IMMEDIATE")
        page = read_opportunities(
            CommandContext(ledger=self.db), request, lifecycle_floor_utc=t("18:40:01.000000001"), actionable_only=True
        )
        self.assertTrue(self.db.in_transaction)
        self.db.rollback()
        self.assertFalse(page["has_more"])
        self.assertEqual([r["anchor_role"] for r in page["opportunities"]], ["task_due"])

    def test_expired_finite_sibling_keeps_its_original_skip_diagnostic(self):
        self.seed(timed=True, finite_at=t("18:19:00"))
        result = self.read(evaluated_at_utc=t("18:41:00"), include_diagnostics=True)
        self.assertEqual(
            [d["eligible_at_utc"] for d in result["diagnostics"] if d["diagnostic_code"] == "late_slot_skipped"],
            [t("18:19:00"), t("18:20:00"), t("18:30:00"), t("18:40:00")],
        )
        self.assertEqual([r["eligible_at_utc"] for r in result["opportunities"]], [t("18:50:00")])

    def test_completed_and_archived_readback_use_task_predicate_order(self):
        self.seed()
        self.call("task.complete", item_id=self.item, target_version="2", completed_at_utc=t("18:01:00"))
        rows = self.read()["opportunities"]
        self.assertTrue(rows)
        self.assertTrue(all((r["lifecycle"], r["actionable"], r["reason_code"]) == ("completed", False, "task_not_open") for r in rows))
        self.call("item.archive", item_id=self.item, target_version="3", archived_at_utc=t("18:02:00"))
        rows = self.read()["opportunities"]
        self.assertTrue(rows)
        self.assertTrue(all((r["lifecycle"], r["actionable"], r["reason_code"]) == ("archived", False, "item_inactive") for r in rows))
