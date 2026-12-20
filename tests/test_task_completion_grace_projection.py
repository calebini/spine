"""SPINE-105 lifecycle grace timing and committed history checks. No worker or database."""

import unittest
from dataclasses import replace
from itertools import islice

from spine.core.errors import SpineValidationError
from spine.core.task_completion_grace import GraceSchedule, grace_retry_due
from spine.core.task_completion_retries import GraceAttemptCheck
from tests.test_task_completion_reminder_contracts import ROOT, load


def stamp(hms):
    return f"2030-06-15T{hms}Z"


class MissedSlotProjectionTests(unittest.TestCase):
    def test_proposed_schema_26_miss_excludes_the_logical_slot_across_origins(self):
        # A committed 18:40 miss survives a return to 18:39. All examples otherwise pass their own timing gates.
        original = dict(item="books", intent="repeat", nominal="18:40", origin="A", route="one", id="tick")
        sibling = dict(item="books", intent="finite", nominal="18:41", id="due")
        later = original | {"nominal": "18:50", "id": "next"}
        history = [
            original | {"reason_code": "notification_slot_missed"},
            later | {"reason_code": "notification_routing_changed"},
        ]

        def slot(row):
            return row["item"], row["intent"], row["nominal"]

        misses = {slot(row) for row in history if row["reason_code"] == "notification_slot_missed"}

        def page(rows, limit, *, fresh=True):
            ids = [row["id"] for row in rows if not fresh or slot(row) not in misses]
            return ids[:limit], len(ids) > limit

        def explicit(ids, requested):
            if not set(requested).issubset(ids):
                return "semantic_conflict", "notification_opportunity_ids"
            return [identity for identity in ids if identity in requested]

        for kind in ("skip", "deliver_within"):
            for binding in (original, original | {"origin": "B", "route": "two"}, original | {"origin": "C"}):
                with self.subTest(kind=kind, origin=binding["origin"]):
                    tick = binding | {"kind": kind}
                    self.assertIn(slot(tick), misses)  # Also bars a previously selected row at admission.
                    self.assertEqual(page([tick], 1), ([], False))  # Nothing to repair automatically.
                    self.assertEqual(page([tick, sibling], 1, fresh=False), (["tick"], True))
                    self.assertEqual(page([tick, sibling], 1), (["due"], False))  # Complete mixed selection.
                    self.assertEqual(page([tick, later], 1), (["next"], False))
                    ids, _ = page([tick, sibling, later], 2)
                    for requested in (["tick"], ["tick", "due"]):
                        self.assertEqual(explicit(ids, requested), ("semantic_conflict", "notification_opportunity_ids"))
                    self.assertEqual(explicit(ids, ["due"]), ["due"])
        self.assertEqual(page([original | {"item": "other"}], 1), (["tick"], False))
        self.assertEqual(page([original | {"intent": "new"}], 1), (["tick"], False))
        self.assertEqual(page([original | {"origin": "D", "id": "changed-cadence"}], 1), ([], False))


class GraceProjectionTests(unittest.TestCase):
    def test_exact_delivery_and_retry_boundaries_across_the_utc_domain(self):
        earliest = "0001-01-01T00:00:00Z"
        latest = "9999-12-31T23:59:59Z"
        timing = GraceSchedule(earliest, 60, 59, earliest)
        # No construction of an out-of-domain next tick or scan of missed centuries.
        self.assertEqual(timing.due_slot(latest), "9999-12-31T23:59:00Z")
        self.assertIsNone(timing.due_slot("9999-12-31T23:59:59.000000001Z"))
        self.assertEqual(grace_retry_due(earliest, 1), "0001-01-01T00:00:01Z")
        self.assertIsNone(grace_retry_due(latest, 1))
        self.assertIsNone(grace_retry_due("invalid", 1))
        self.assertEqual(grace_retry_due(stamp("09:00:00.999999999"), 1), stamp("09:00:01"))
        with self.assertRaises(SpineValidationError):
            timing.planning_ranges(evaluated_at_utc=latest, horizon_seconds=1)

    def test_invalid_timing_and_unbounded_ranges_are_rejected(self):
        start = stamp("09:00:00")
        fields = dict(start_at_utc=start, interval_seconds=60, grace_seconds=1, origin_effective_at_utc=start)
        for invalid in (
            {"start_at_utc": stamp("09:00:00.1")},
            {"interval_seconds": 59},
            {"interval_seconds": 31557601},
            {"grace_seconds": True},
            {"grace_seconds": 0},
            {"grace_seconds": 31557601},
            {"origin_effective_at_utc": "invalid"},
            {"cutoff_at_utc": start},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(SpineValidationError):
                GraceSchedule(**(fields | invalid))
        timing = GraceSchedule(**fields)
        for horizon in (0, True, 366 * 86400 + 1):
            with self.subTest(horizon=horizon), self.assertRaises(SpineValidationError):
                timing.planning_ranges(evaluated_at_utc=start, horizon_seconds=horizon)
        for end in (start, "2031-06-16T09:00:00.000000001Z"):
            with self.subTest(end=end), self.assertRaises(SpineValidationError):
                next(timing.slots(range_start_utc=start, range_end_utc=end, evaluated_at_utc=start, trusted_at_utc=start))

    def test_retry_delay_runs_from_the_last_attempt_start_and_admission_rechecks_due_time(self):
        cases = load(ROOT / "tests/fixtures/task_completion_reminders/grace/cases.json")
        policy, retry, examples = cases["policy"], cases["retry"], cases["delayed_retry"]
        first = retry["attempts"][0]
        refusal = first["attempt_status"], first["reason_code"]
        nominal = retry["eligible_at_utc"]
        due = retry["next_attempt_at_utc"]
        exclusions = {"later_success", "missed", "timing_edit"}

        def schedule(case):
            sample = case.get("refusal_at", examples["refusal_at"])
            count = 2 if "second_start" in case else 1
            timing = GraceSchedule(
                policy["schedule"]["start_at_utc"],
                int(case.get("interval", policy["schedule"]["interval_seconds"])),
                int(policy["late_handling"]["grace_seconds"]),
                cases["origin_effective_at_utc"],
                stamp(case["cutoff"]) if "cutoff" in case else None,
            )
            check = GraceAttemptCheck(
                schedule=timing,
                eligible_at_utc=nominal,
                status="in_progress",
                attempt_count=count,
                attempt_outcomes=(refusal,) * count,
                authority_verified=case.get("at_commit") not in exclusions,
                limit=count + case.get("remaining", 1),
                activated_at_utc=stamp(case["activation"]) if "activation" in case else nominal,
                sampled_at_utc=stamp(sample) if sample is not None else None,
            )
            start = case.get("second_start", case.get("admitted_at"))
            result = check.after_refusal(
                attempted_at_utc=stamp(start) if start else first["attempted_at_utc"],
                delay_seconds=case.get("delay_seconds", examples["delay_seconds"]),
            )
            return replace(check, status=result.status), result

        for case in examples["scheduling"]:
            with self.subTest(case=case):
                _, result = schedule(case)
                self.assertEqual(result.reason_code, case["expected"])
                if case["expected"] == first["reason_code"]:
                    pending = stamp(case["expected_due"]) if "expected_due" in case else due
                    self.assertEqual((result.status, result.next_attempt_at_utc), ("eligible", pending))
                else:
                    self.assertEqual((result.status, result.next_attempt_at_utc), ("failed", None))
                if case.get("refusal_at", "") is None:
                    self.assertEqual(result.clock_fault, "clock_unavailable")
                elif case.get("activation") and case["refusal_at"] < case["activation"]:
                    self.assertEqual(result.clock_fault, "before_activation")
                else:
                    self.assertIsNone(result.clock_fault)

        for case in examples["starts"]:
            with self.subTest(case=case):
                check, result = schedule(case)
                self.assertEqual(result.next_attempt_at_utc, due)
                selection = replace(check, sampled_at_utc=stamp(case["selection"]))
                admission = replace(
                    check, sampled_at_utc=stamp(case["admission"]), authority_verified=case.get("after_selection") not in exclusions
                )
                selected = selection.start_denial(next_attempt_at_utc=due) is None
                admitted = selected and admission.start_denial(next_attempt_at_utc=due) is None
                self.assertEqual((selected, admitted), (case["selected"], case["admitted"]))
                if "reselect" in case:
                    fresh = replace(check, sampled_at_utc=stamp(case["reselect"]))
                    self.assertIsNone(fresh.start_denial(next_attempt_at_utc=result.next_attempt_at_utc))

    def test_refusal_commit_and_admission_use_their_own_durable_history(self):
        # Case 31. Both the 12:08 sample and 12:09 retry are within the 12:00 window.
        cases = load(ROOT / "tests/fixtures/task_completion_reminders/grace/cases.json")
        nominal = stamp("12:00:00")
        for case in cases["refusal_commit"]:
            with self.subTest(case=case):
                commit = GraceAttemptCheck(
                    schedule=GraceSchedule(nominal, 600, 21600, cases["origin_effective_at_utc"]),
                    eligible_at_utc=nominal,
                    status="in_progress",
                    attempt_count=1,
                    attempt_outcomes=(("failed", "notification_retryable_nonacceptance"),),
                    authority_verified=case["later_success"] != "before",
                    limit=1 + case["remaining"],
                    activated_at_utc=nominal,
                    sampled_at_utc=stamp("12:08:00"),
                )
                result = commit.after_refusal(attempted_at_utc=stamp("12:04:00"), delay_seconds=300)
                self.assertEqual((result.status, result.reason_code), (case["status"], case["reason"]))
                admission = replace(
                    commit, status=result.status, sampled_at_utc=stamp("12:09:00"), authority_verified=case["later_success"] == "none"
                )
                denied = admission.start_denial(next_attempt_at_utc=result.next_attempt_at_utc)
                self.assertEqual(denied is not None, case["blocked_at_start"])

    def test_automatic_recovery_rechecks_tick_without_extending_the_sweep(self):
        cases = load(ROOT / "tests/fixtures/task_completion_reminders/grace/cases.json")
        timing = GraceSchedule(stamp("09:00:00"), 600, 21600, cases["origin_effective_at_utc"])
        for case in cases["automatic_window"]:
            with self.subTest(case=case):
                plan = stamp(case["plan"])
                ((start, end),) = timing.planning_ranges(evaluated_at_utc=plan, horizon_seconds=case["horizon"])
                slots = timing.slots(range_start_utc=start, range_end_utc=end, evaluated_at_utc=plan, trusted_at_utc=stamp(case["sample"]))
                expected = [stamp(case["expected"])] if case["expected"] else []
                self.assertEqual(list(slots), expected + [stamp(t) for t in case.get("future", [])])

    def test_long_horizon_splits_recovery_and_never_extends_it_on_recheck(self):
        timing = GraceSchedule(stamp("09:00:00"), 600, 21600, stamp("08:00:00"))
        seconds = 366 * 86400
        evaluation = stamp("09:00:01")
        # A single second of lookback takes this request from the last fitting range to the first split.
        self.assertEqual(
            timing.planning_ranges(evaluated_at_utc=evaluation, horizon_seconds=seconds - 1),
            ((stamp("09:00:00"), "2031-06-16T09:00:00Z"),),
        )
        recovery, future = timing.planning_ranges(evaluated_at_utc=evaluation, horizon_seconds=seconds)
        self.assertEqual(recovery, (stamp("09:00:00"), evaluation))
        self.assertEqual(future, (evaluation, "2031-06-16T09:00:01Z"))
        for sample, expected in ((evaluation, [stamp("09:00:00")]), (stamp("09:10:00"), [])):
            slots = timing.slots(range_start_utc=recovery[0], range_end_utc=recovery[1], evaluated_at_utc=evaluation, trusted_at_utc=sample)
            self.assertEqual(list(slots), expected)
        slots = timing.slots(range_start_utc=future[0], range_end_utc=future[1], evaluated_at_utc=evaluation, trusted_at_utc=evaluation)
        self.assertEqual(list(islice(slots, 2)), [stamp("09:10:00"), stamp("09:20:00")])

    def test_historical_read_filters_every_slot_before_paging(self):
        today = stamp("09:00:00")
        tomorrow, third = "2030-06-16T09:00:00Z", "2030-06-17T09:00:00Z"

        def read(evaluation, origin, end="2030-06-18T09:00:00Z"):
            timing = GraceSchedule(today, 86400, 21600, origin)
            return timing.slots(range_start_utc=today, range_end_utc=end, evaluated_at_utc=evaluation, trusted_at_utc=evaluation)

        # Today's tick looks future at 08:00 and due at 10:00, but predates the current origin in both reads.
        noon = stamp("12:00:00")
        for evaluation in (stamp("08:00:00"), stamp("10:00:00")):
            with self.subTest(evaluation=evaluation):
                rows = read(evaluation, noon)
                self.assertEqual(next(rows), tomorrow)
                self.assertEqual(list(rows), [third])
                self.assertEqual(list(read(evaluation, noon, tomorrow)), [])
        self.assertEqual(list(read(today, today)), [today, tomorrow, third])
        self.assertEqual(list(read(today, stamp("09:00:00.000000001"))), [tomorrow, third])

    def test_regression_rechecks_the_current_tick_against_committed_history(self):
        # Ten-minute cadence, six-hour grace, one open task. Only the latest due tick can start.
        ticks = ("11:50", "12:00", "12:10", "12:20")

        def candidates(sample, history):
            """Potential start now and future ticks eligible for new work, independent of readback."""
            latest = max(t for t in ticks if t <= sample)
            successes = [t for intent, t, fact in history if intent == "books" and fact == "succeeded"]
            missed = {t for intent, t, fact in history if intent == "books" and fact == "notification_slot_missed"}
            allowed = [t for t in ticks if t > max(successes, default="") and t not in missed]
            return latest if latest in allowed else None, [t for t in allowed if t > sample]

        self.assertEqual(candidates("12:10", [])[0], "12:10")
        # A fresh sample can move back across the tick when nothing was recorded.
        self.assertEqual(candidates("12:09", [])[0], "12:00")
        later = [("books", "12:10", "succeeded")]
        self.assertEqual(candidates("12:09", later), (None, ["12:20"]))
        # Even 12:00 now looks future. A prior success still bars creating it.
        self.assertEqual(candidates("11:59", later), (None, ["12:20"]))
        missed = [("books", "12:00", "notification_slot_missed")]
        self.assertEqual(candidates("12:09", missed), (None, ["12:10", "12:20"]))
        self.assertEqual(candidates("11:59", missed), ("11:50", ["12:10", "12:20"]))
        for intent, fact in (("books", "caller_time"), ("books", "queued"), ("other", "succeeded")):
            with self.subTest(fact=fact, intent=intent):
                history = [(intent, "12:10", fact)]
                self.assertEqual(candidates("12:09", history)[0], "12:00")

    def test_later_success_survives_switches_between_skip_and_grace(self):
        # Same task. UTC returned to 11:59 before the edit and activation. Both branches could otherwise start at noon.
        def excluded(row, success):
            return row["intent"] == success["intent"] and row["nominal"] < success["nominal"]

        for old, new in (("skip", "deliver_within"), ("deliver_within", "skip")):
            with self.subTest(old=old, new=new):
                success = dict(intent="repeat", kind=old, nominal="12:10")
                noon = dict(intent="repeat", kind=new, nominal="12:00")
                sibling = dict(intent="finite", kind="deliver_within", nominal="12:00")
                later = noon | {"nominal": "12:20"}

                selected = [row for row in (noon, sibling, later) if row["nominal"] >= "11:59" and not excluded(row, success)]
                self.assertEqual(selected, [sibling, later])
                # Independent runs with a queued row, a protected row and a selection predating the success commit.
                protected = noon | {"attempt_count": 1}
                cleanup = [row for row in (noon, protected, sibling, later) if not row.get("attempt_count") and excluded(row, success)]
                self.assertEqual(cleanup, [noon])
                admitted = [row for row in (noon, protected, sibling) if row["nominal"] == "12:00" and not excluded(row, success)]
                self.assertEqual(admitted, [sibling])
