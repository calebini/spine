"""Offline SPINE-114 host boundary exercises. No gateway, sender or transport."""

import unittest
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from spine import timezones
from spine.commands.trusted_agent_travel_host import TravelChoices, TravelEvent, consume
from spine.ledger.trusted_agent_travel_storage import verify_private_storage
from tests.test_subject_timezone_management import FIXTURES as ZONES
from tests.test_trusted_agent_travel_period_contracts import FIXTURES, read
from tests.travel_history_rehearsal import WIRE
from tests.travel_host import Host, start
from tests.travel_operator import grant, operator_db
from tests.travel_storage_rehearsal import MESSAGES, TRAVEL, rows

REPLIES = read(FIXTURES / "responses.json")
ORIGIN = WIRE["add"]["proposal"]["request"]
ADMISSION = ORIGIN["admission"]
ROUTE = ("ref_gateway", "ref_testroom", "ref_family")
SENDER, OTHER = "ref_sender_a", "ref_sender_b"
START = datetime.fromisoformat(ADMISSION["observation"]["occurred_at_utc"])


def event(name, seconds, kind="request", *, target=None, sender=SENDER):
    occurred = (START + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return TravelEvent(*ROUTE, sender, name, occurred, "original", kind, kind != "request", (*ROUTE[:2], target) if target else None)


class HostHandoffTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(ZONES.parent / "2026e"),)))
        self.db = self.enterContext(closing(operator_db()))
        grant(self.db)
        self.host = Host(ADMISSION)
        second = {**ADMISSION["requester"], "sender_ref": OTHER, "subject_id": "subject_jo"}
        self.host.selected = replace(self.host.selected, mappings=(*self.host.selected.mappings, second))
        self.start(self.host.at)
        self.origin = event("ref_first", 0)
        self.approve = event("ref_approval", 30, "approve", target="ref_first")
        self.add = TravelChoices("Lynn", deepcopy(ORIGIN["instruction"]))
        self.choose = Mock(return_value=self.add)
        # Dispatch must terminate in this path even on failure. The host
        # itself still needs independent qualification against shell bypass.
        for target in ("spine.commands.handle", "subprocess.Popen"):
            attempted = self.enterContext(patch(target, side_effect=AssertionError))
            self.addCleanup(attempted.assert_not_called)

    def start(self, through):
        self.owner, self.adapter = start(self.db, self.host, at=through)
        self.addCleanup(self.owner.disable)

    def receive(self, source, choices=None):
        self.host.at = max(self.host.at, source.occurred_at_utc)
        self.assertIsNone(consume(self.adapter, source, choices))
        self.assertFalse(self.db.in_transaction)

    def check_outcomes(self, *expected, commits=0):
        self.assertEqual([r["outcome"] for r in self.host.replies], list(expected))
        with self.db.atomic_command(write=False):
            verify_private_storage(self.db)
        state = rows(self.db)
        self.assertEqual(len(state[TRAVEL]), commits)
        self.assertEqual(len(state[MESSAGES]), commits * 2)

    def test_one_bound_callback_and_only_exact_safe_output_to_the_pinned_audience(self):
        entered = []

        def interpret():
            entered.append((self.db.in_transaction, self.host.locked))
            return self.add

        before = rows(self.db)
        with patch.object(self.host, "handoff", wraps=self.host.handoff) as sink:
            self.receive(self.origin, interpret)
            self.receive(self.origin, interpret)
            self.assertEqual(entered, [(False, False)])
            self.assertEqual(rows(self.db), before)
            sink.assert_called_once_with(ROUTE, REPLIES["add_summary"])
            self.receive(self.approve)
            self.check_outcomes("summary", "receipt", commits=1)
            expected = {**REPLIES["add_receipt"], "receipt_ref": self.host.replies[-1]["receipt_ref"]}
            self.assertEqual(self.host.replies[-1], expected)
            sink.assert_called_with(ROUTE, expected)

    def test_unbound_route_missing_sender_and_ambiguous_mappings_do_not_run_the_interpreter(self):
        before = rows(self.db)
        for i, overrides in enumerate(
            (
                {"integration_ref": "ref_other"},
                {"conversation_ref": "ref_other"},
                {"audience_ref": "ref_other"},
                {"sender_ref": "ref_unknown"},
                {"message_ref": ""},
                {"form": "coalesced"},
                {"form": "forwarded"},
            )
        ):
            with self.subTest(overrides=overrides):
                self.receive(replace(event("ref_invalid", i), **overrides), self.choose)
        mapping = self.host.selected
        self.host.selected = replace(mapping, mappings=(*mapping.mappings, mapping.mappings[0]))
        self.receive(event("ref_ambiguous", 8), self.choose)
        self.choose.assert_not_called()
        self.assertEqual(self.host.replies, [])
        self.assertEqual(rows(self.db), before)

    def test_interleaved_requests_never_select_the_latest_sender_or_rebind_the_original(self):
        self.receive(self.origin, self.choose)
        self.receive(replace(self.origin, sender_ref=OTHER), self.choose)
        self.choose.assert_called_once_with()
        self.receive(event("ref_separate", 2, sender=OTHER), self.choose)
        self.receive(event("ref_wrong", 3, "approve", sender=OTHER, target="ref_first"))
        self.receive(event("ref_third", 4), self.choose)
        self.receive(event("ref_ambiguous", 5, "approve"))
        self.check_outcomes("summary", "summary", "summary")
        self.receive(event("ref_reject", 6, "decline", sender=OTHER, target="ref_separate"))
        self.receive(self.approve)
        self.check_outcomes("summary", "summary", "summary", "declined", "receipt", commits=1)

    def test_equal_seconds_need_explicit_causality(self):
        self.receive(self.origin, self.choose)
        self.receive(replace(event("ref_unordered", 0, "approve"), follows_handoff=False))
        self.check_outcomes("summary")
        self.receive(self.approve)
        self.check_outcomes("summary", "receipt", commits=1)

    def test_equal_seconds_with_protected_order_are_eligible(self):
        self.receive(self.origin, self.choose)
        self.receive(event("ref_same_second", 0, "approve", target="ref_first"))
        self.check_outcomes("summary", "receipt", commits=1)

    def test_quoted_edited_forwarded_coalesced_or_unordered_sources_and_mixed_approval(self):
        self.receive(self.origin, self.choose)
        for i, form in enumerate(("quoted", "edited", "forwarded", "coalesced", "original")):
            with self.subTest(form=form):
                self.receive(replace(event(f"ref_bad_{i}", i, "approve"), form=form, follows_handoff=form != "original"))
        self.receive(event("ref_incompatible", 6, "approve"), self.choose)
        self.choose.assert_called_once_with()
        self.check_outcomes("summary")

    def test_amended_terms_are_never_confirmation_and_need_a_fresh_summary(self):
        self.receive(self.origin, self.choose)
        revision = deepcopy(self.add.instruction)
        revision["period"]["end"]["local_date"] = "2027-01-19"
        self.receive(event("ref_yes_but", 1, "amend"), lambda: TravelChoices(None, revision, keep_person=True))
        self.receive(self.approve)
        self.check_outcomes("summary", "summary")
        self.receive(event("ref_final", 31, "approve", target="ref_yes_but"))
        self.check_outcomes("summary", "summary", "receipt", commits=1)
        self.assertEqual(self.host.replies[-1]["change"]["end_exclusive"]["local_date"], "2027-01-19")

    def test_untrusted_input_cannot_replace_the_sender_target_or_reply_routing(self):
        for i, field in enumerate(("admission", "actor_subject_id", "target_subject_id", "audience_ref", "decision")):
            with self.subTest(field=field):
                injected = replace(self.add, instruction={**self.add.instruction, field: "ref_alternate"})
                self.receive(event(f"ref_bad_{i}", i), lambda injected=injected: injected)
                self.assertEqual(self.host.replies[-1], REPLIES["denied"])
        self.receive(event("ref_approval", 15, "approve"))
        self.check_outcomes(*(["denied"] * 5))

    def test_changed_audience_during_interpretation_withholds_all_output(self):
        def rebind():
            self.host.selected = replace(self.host.selected, audience_ref="ref_other")
            return self.add

        self.receive(self.origin, rebind)
        self.receive(self.approve)
        self.check_outcomes()

    def test_edit_refusal_is_uniform_even_when_the_private_roster_cannot_select(self):
        unknown = {"kind": "withdraw_period", "selector": "T-" + "0" * 32}
        for i, proposal in enumerate(
            (TravelChoices("Lynn", unknown), TravelChoices("Lynn", {**unknown, "selector": 42}), TravelChoices(None, unknown))
        ):
            self.receive(event(f"ref_other_{i}", i), lambda proposal=proposal: proposal)
        with self.db:
            self.db.execute(
                "INSERT INTO subject_memberships VALUES "
                "('duplicate','group_family','subject_lynn','member','active','2026-11-30T00:00:00Z',NULL,1)"
            )
        self.receive(event("ref_unavailable", 4), lambda: TravelChoices("Lynn", unknown))
        self.assertEqual(self.host.replies, [REPLIES["refusal"]] * 4)
        self.assertFalse(rows(self.db)[TRAVEL])

    def test_ambiguous_name_requires_a_new_origin_and_distinct_confirmation(self):
        with self.db:
            self.db.execute("UPDATE subjects SET display_name='Lynn' WHERE subject_id='subject_caleb'")
        self.receive(self.origin, self.choose)
        self.assertEqual(self.host.replies[-1]["field"], "person")
        self.receive(event("ref_no_approval", 1, "approve"))
        with self.db:
            self.db.execute("UPDATE subjects SET display_name='Caleb' WHERE subject_id='subject_caleb'")
        self.receive(event("ref_answer", 3, "answer", target="ref_first"), self.choose)
        self.receive(self.approve)  # Points to the superseded question, not the new proposal.
        self.check_outcomes("clarify", "summary")
        self.receive(event("ref_final", 31, "approve", target="ref_answer"))
        self.check_outcomes("clarify", "summary", "receipt", commits=1)

    def test_failed_or_queue_only_handoff_never_enables_a_decision_or_question_link(self):
        for i, result in enumerate((None, "enqueued", RuntimeError("unavailable"))):
            with self.subTest(result=result), patch.object(self.host, "handoff", side_effect=[result, result]):
                first = event(f"ref_summary_{i}", i * 5)
                second = event(f"ref_question_{i}", i * 5 + 1)
                self.receive(first, self.choose)
                self.receive(second, lambda: replace(self.add, person=None))
                self.receive(event(f"ref_ok_{i}", i * 5 + 2, "approve", target=first.message_ref))
                self.receive(event(f"ref_answer_{i}", i * 5 + 3, "answer", target=second.message_ref), self.choose)
        self.assertEqual(self.choose.call_count, 3)
        self.check_outcomes()

    def test_approval_expires_and_disabled_or_replaced_bindings_cannot_redispatch(self):
        self.receive(self.origin, self.choose)
        self.receive(event("ref_expired", 900, "approve", target="ref_first"))
        self.receive(event("ref_fresh", 901), self.choose)
        old = self.host.selected
        self.host.selected = replace(old, binding={**old.binding, "generation": "4"})
        self.receive(event("ref_old", 903, "approve", target="ref_fresh"))
        self.owner.disable()
        self.receive(event("ref_disabled", 904), self.choose)
        self.assertEqual(self.choose.call_count, 2)
        self.check_outcomes("summary", "summary")

    def test_restart_recovers_only_committed_messages_after_a_lost_receipt(self):
        self.receive(self.origin, self.choose)
        self.receive(event("ref_unresolved", 15), self.choose)
        with patch.object(self.host, "handoff", return_value=None):
            self.receive(self.approve)
        self.check_outcomes("summary", "summary", commits=1)
        committed = rows(self.db)
        self.owner.disable()
        # This controlled source has seen no events later than this exact approval.
        self.start(self.approve.occurred_at_utc)
        self.receive(event("ref_lost", 32, "approve", target="ref_unresolved"))
        self.receive(self.origin)
        self.receive(self.approve)
        self.check_outcomes("summary", "summary", "historical_receipt", "historical_receipt", commits=1)
        self.assertEqual(rows(self.db), committed)
