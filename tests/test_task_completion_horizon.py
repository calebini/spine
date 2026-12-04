import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from spine.commands import CommandContext
from spine.commands.task_completion_composites import create
from spine.commands.task_completion_reads import show
from spine.ledger import connect
from spine.services.task_completion_horizon import TaskCompletionHorizon
from spine.services.work import list_eligible_work
from tests.test_task_completion_policy_storage import FIXTURES, LifecycleLedgerCase


class RollingPlannerTests(LifecycleLedgerCase):
    def setUp(self):
        super().setUp()
        req = json.loads((FIXTURES / "create_undated.json").read_text())["request"]
        req["actor_subject_id"] = "owner"
        req["people"] = {"assignees": ["owner"]}
        req["delivery"]["recipient_subject_id"] = "owner"
        req["delivery"]["target"]["delivery_target_id"] = "route_1"
        result = create(req, CommandContext(ledger=self.db), now=lambda: self.fail("policy-only create sampled a clock"))
        self.assertTrue(result["ok"], result)
        self.item = result["item_id"]
        self.planner = TaskCompletionHorizon()

    def cycle(self, at, seconds, *, limit=2):
        result = self.planner.reconcile(self.db, evaluated_at_utc=at, horizon_seconds=seconds, now=lambda: at, max_items=1, page_size=limit)
        self.assertEqual(result.failures, ())
        return result

    def report(self):
        reply = show(CommandContext(ledger=self.db), {"item_id": self.item, "contract_version": "spine.schedule-show.v3"})
        self.assertTrue(reply["ok"], reply)
        return reply

    def test_covered_head_does_not_starve_tail_or_log_idle_cycles(self):
        self.assertEqual(self.report()["work_instances_count"], "0")
        self.assertEqual(self.cycle("2030-06-15T18:18:00Z", 17 * 60).items_repaired, 1)
        head = self.report()["work_instances"]
        self.assertEqual([x["eligible_at_utc"] for x in head], ["2030-06-15T18:20:00Z", "2030-06-15T18:30:00Z"])
        # New process, overlap, one page per cycle. Its first page is already covered.
        self.planner = TaskCompletionHorizon()
        before = self.db.total_changes
        self.assertEqual(self.cycle("2030-06-15T18:19:00Z", 29 * 60).items_repaired, 0)
        self.assertEqual(self.db.total_changes, before)
        self.assertEqual(self.cycle("2030-06-15T18:19:10Z", 29 * 60).items_repaired, 1)
        out = self.report()
        self.assertEqual(out["work_instances_count"], "3")
        self.assertEqual(out["work_instances"][:2], head)
        self.assertEqual(out["work_instances"][-1]["eligible_at_utc"], "2030-06-15T18:40:00Z")
        before = self.db.total_changes
        for sec in ("20", "30", "40"):
            self.cycle("2030-06-15T18:19:" + sec + "Z", 29 * 60)
        self.assertEqual(self.db.total_changes, before)
        self.assertEqual(list_eligible_work(self.db, now_utc="2030-06-15T18:40:00Z"), [])
        self.assertEqual(self.report()["side_effect_attempts_count"], "0")

    def test_completion_cleanup_is_bounded_and_then_quiet(self):
        self.cycle("2030-06-15T18:19:00Z", 30 * 60, limit=8)
        version = self.report()["item"]["current_version"]
        self.call("task.complete", item_id=self.item, target_version=version, completed_at_utc="2030-06-15T18:19:10Z")
        for _ in range(5):
            self.cycle("2030-06-15T18:19:20Z", 30 * 60, limit=1)
        rows = self.report()["work_instances"]
        self.assertEqual(len(rows), 3)
        self.assertTrue(all((row["status"], row["reason_code"]) == ("cancelled", "parent_lifecycle_terminal") for row in rows))
        before = self.db.total_changes
        self.cycle("2030-06-15T18:19:30Z", 30 * 60)
        self.assertEqual(self.db.total_changes, before)

    def test_future_lifecycle_does_not_hide_finite_sibling_within_grace(self):
        self.call(
            "task.complete",
            item_id=self.item,
            target_version=self.report()["item"]["current_version"],
            completed_at_utc="2030-06-15T17:49:00Z",
        )
        req = json.loads((FIXTURES / "create_mixed.json").read_text())["request"]
        req.update(command_id="mixed-grace", actor_subject_id="owner", people={"assignees": ["owner"]})
        req["delivery"]["recipient_subject_id"] = "owner"
        req["delivery"]["target"]["delivery_target_id"] = "route_1"
        req["scheduled_time"]["local_time"] = "17:50:00"
        req["notification_plan"]["custom_additions"][0]["schedule"]["start_at_utc"] = "2031-06-16T17:50:00Z"
        req["materialization"] = {"mode": "none"}
        req["notification_plan"]["custom_additions"][1]["late_handling"] = {"kind": "deliver_within", "grace_seconds": "120"}
        result = create(req, CommandContext(ledger=self.db), now=lambda: self.fail("policy-only clock"))
        self.assertTrue(result["ok"], result)
        self.item = result["item_id"]
        self.assertEqual(self.cycle("2030-06-15T17:51:00Z", 120).items_repaired, 1)
        rows = self.report()["work_instances"]
        due_policy = next(p["notification_policy_id"] for p in result["policies"] if p["policy_key"] == "due")
        self.assertEqual([(r["notification_policy_id"], r["eligible_at_utc"]) for r in rows], [(due_policy, "2030-06-15T17:50:00Z")])
        # A full 366-day horizon plus grace is two legal ranges, not an
        # invalid explicit materialization or a permanently truncated tail.
        self.assertEqual(self.cycle("2030-06-15T17:51:00Z", 366 * 86400).items_repaired, 0)
        self.assertEqual(self.cycle("2030-06-15T17:51:00Z", 366 * 86400).items_repaired, 1)
        self.assertEqual([r["eligible_at_utc"] for r in self.report()["work_instances"]], ["2030-06-15T17:50:00Z", "2031-06-16T17:50:00Z"])

    def test_independent_planners_materialize_once(self):
        start = "2030-06-15T18:19:00Z"
        barrier = Barrier(2)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.sqlite"
            db = connect(path)
            try:
                self.db.backup(db)
            finally:
                db.close()

            def cycle():
                db = connect(path)
                try:
                    barrier.wait(timeout=10)
                    return TaskCompletionHorizon().reconcile(
                        db, evaluated_at_utc=start, horizon_seconds=120, now=lambda: start, max_items=1
                    )
                finally:
                    db.close()

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = [pool.submit(cycle) for _ in range(2)]
                outcomes = [job.result(timeout=15) for job in results]
            self.assertTrue(all(not r.failures for r in outcomes), outcomes)
            self.assertEqual(sum(r.items_repaired for r in outcomes), 1)
            db = connect(path)
            try:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM work_instances").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM side_effect_attempts").fetchone()[0], 0)
            finally:
                db.close()
