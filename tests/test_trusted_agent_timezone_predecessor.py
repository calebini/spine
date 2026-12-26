"""SPINE-113: the private 26 → 27 migration must preserve SPINE-105's four gates."""

import unittest

from spine.commands import CommandContext
from spine.ledger.notifications import NotificationPolicyResolver
from spine.ledger.preflight import current_schema_version
from spine.ledger.task_completion_capabilities import supports_restoration
from spine.ledger.task_completion_history import SlotHistory
from spine.ledger.trusted_agent_timezone_migration import install_agent_timezone_candidate
from spine.ledger.trusted_agent_travel_migration import qualify_travel_chain
from spine.ledger.work import get_work_instance
from spine.services.attempts import record_attempt_failure, record_attempt_success
from spine.services.task_completion_materialization import materialize
from spine.services.work import list_eligible_work, retry_work, start_work
from tests import test_task_completion_admission as admission
from tests.test_task_completion_slot_storage import SLOT


class ReminderPredecessorTests(unittest.TestCase):
    def setUp(self):
        # Existing in-memory reminder fixture: one queued 18:50 slot and no transport.
        self.case = admission.LifecycleAdmissionTests()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.db = self.case.db
        self.assertEqual(current_schema_version(self.db), 25)
        self.assertFalse(supports_restoration(self.db))
        self.request = self.case.earlier_slot_request()  # Installs the real 26 candidate.
        self.assertEqual(current_schema_version(self.db), 26)
        self.assertTrue(supports_restoration(self.db))

    def upgrade(self):
        install_agent_timezone_candidate(self.db, applied_at_utc=SLOT)
        self.assertEqual(current_schema_version(self.db), 27)
        self.assertTrue(supports_restoration(self.db))

    def test_selected_skip_remains_admissible_exactly_once(self):
        case = self.case
        (selected,) = list_eligible_work(self.db, now_utc=SLOT, activation=case.interval)
        self.upgrade()
        claim = case.interval, selected
        self.assertTrue(case.candidate_attempt(self.db, claim).may_start_external_write)
        self.assertFalse(case.candidate_attempt(self.db, claim).may_start_external_write)
        self.assertEqual(get_work_instance(self.db, case.work)["attempt_count"], 1)

    def test_cancelled_route_restores_one_child_across_upgrade(self):
        self.db.execute("UPDATE work_instances SET status='cancelled',reason_code='notification_routing_changed'")
        self.db.commit()
        self.upgrade()
        self.request.update(range_start_utc=SLOT, range_end_utc="2030-06-15T18:50:01Z", materialized_at_utc=SLOT)
        context = CommandContext(ledger=self.db)
        first = materialize(context, self.request, now=lambda: SLOT)
        (replacement,) = first["created_work_instance_ids"]
        row = get_work_instance(self.db, replacement)
        self.assertEqual((row["source_work_instance_id"], row["status"]), (self.case.work, "eligible"))
        again = materialize(context, dict(self.request, command_id="recheck"), now=lambda: SLOT)
        self.assertEqual(again["created_work_instance_ids"], [])
        self.assertEqual(self.case.listing(), [replacement])

    def test_committed_miss_stays_closed_across_upgrade(self):
        self.db.execute("UPDATE work_instances SET status='cancelled',reason_code='notification_slot_missed'")
        self.db.commit()
        policy = self.case.p
        for schema in (26, 27):
            with self.subTest(schema=schema):
                if schema == 27:
                    self.upgrade()
                history = SlotHistory(NotificationPolicyResolver(self.db, [policy]))
                self.assertFalse(history.allows(policy, SLOT))
                self.assertTrue(history.allows(policy, "2030-06-15T19:00:00Z"))

    def test_pre_upgrade_later_success_prevents_requeue_after_clock_correction(self):
        case = self.case
        early = self.request["range_start_utc"]
        queued = materialize(CommandContext(ledger=self.db), self.request, now=lambda: self.request["materialized_at_utc"])
        later = case.work
        (earlier,) = queued["created_work_instance_ids"]
        case.work = earlier
        case.now = early
        case.interval = case.activation.activate()
        with case.bound():
            start_work(self.db, work_instance_id=earlier, started_at_utc=early)
            self.assertTrue(case.attempt(self.db, "early", at=early).may_start_external_write)
            case.now, case.work = SLOT, later
            with case.bound():
                case.lease(self.db)
                self.assertTrue(case.attempt(self.db, "later").may_start_external_write)
                record_attempt_success(self.db, attempt_id="later", completed_at_utc=SLOT)
            self.upgrade()
            case.now = early
            record_attempt_failure(self.db, attempt_id="early", completed_at_utc=early, reason_code="temporary")
            retry_work(
                self.db,
                work_instance_id=earlier,
                next_attempt_at_utc="2030-06-15T18:40:05Z",
                updated_at_utc=early,
                reason_code="temporary",
            )
        row = get_work_instance(self.db, earlier)
        self.assertEqual((row["status"], row["next_attempt_at_utc"]), ("failed", None))


class TravelPredecessorTests(ReminderPredecessorTests):
    """Same four real reminder paths across the private 26 → 27 → 28 chain."""

    def upgrade(self):
        result = qualify_travel_chain(self.db, applied_at_utc=SLOT)
        self.assertEqual(result.applied_versions, (27, 28))
        self.assertEqual(current_schema_version(self.db), 28)
        self.assertTrue(supports_restoration(self.db))
