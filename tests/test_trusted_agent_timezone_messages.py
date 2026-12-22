"""SPINE-113 correlation with synthetic UTC clocks, messages and trusted receipt lookups."""

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from threading import Barrier

from spine.core.errors import SpineValidationError
from spine.services.trusted_agent_timezone_messages import MessageOwner, command_id, message_key

FIXTURES = Path(__file__).parent / "fixtures" / "trusted_agent_timezones"
WIRE = json.loads((FIXTURES / "wire.json").read_text())
SEQUENCES = json.loads((FIXTURES / "sequences.json").read_text())
LEDGER = WIRE["link"]["initiator"]["binding"]["ledger_instance_id"]
START = SEQUENCES["overflow"]["initial_watermark"]


def instant(clock):
    return "2027-01-11T" + clock + "Z"


def origin(message="ref_question", clock="15:00:00"):
    snapshot = deepcopy(WIRE["preview"]["initiator"])
    snapshot["origin"].update(message_ref=message, occurred_at_utc=instant(clock))
    return snapshot


def yes(message="ref_yes"):
    confirmation = deepcopy(WIRE["create"]["confirmation"])
    confirmation["observation"]["message_ref"] = message
    return confirmation


class MessageTests(unittest.TestCase):
    def setUp(self):
        self.owner = MessageOwner(LEDGER, now=START, recovered_through=START)
        self.addCleanup(self.owner.disable)
        self.claims = {}

    def admit(self, source, answer=None, at="15:00:00", *, clarifies=None):
        return self.owner.admit(source, answer, now=lambda: instant(at), lookup=self.claims.get, clarifies=clarifies)

    def denied(self, *args, **kwargs):
        with self.assertRaisesRegex(SpineValidationError, "^access_denied:"), self.admit(*args, **kwargs):
            self.fail("An inadmissible message reached dispatch.")

    def test_exact_owner_snapshot_and_preview_reuse(self):
        observation = origin()
        answer = deepcopy(WIRE["private_answer"])
        self.assertEqual(command_id(LEDGER, observation["origin"]), WIRE["link"]["command_id"])
        with self.admit(observation) as claim:
            self.assertEqual(claim.command_id, WIRE["link"]["command_id"])
            self.assertIsNone(claim.pending)
            claim.remember(answer)
        observation["requester"]["mapping_generation"] = "9"
        answer.clear()
        self.denied(observation)
        other = origin()
        other["origin"]["sender_ref"] = other["requester"]["sender_ref"] = "ref_other"
        self.denied(other)
        with self.admit(origin()) as duplicate:
            self.assertEqual(duplicate.pending, WIRE["private_answer"])
            changed = duplicate.pending
            changed.clear()
            with self.assertRaises(SpineValidationError):
                duplicate.remember(changed)
            duplicate.remember(duplicate.pending)
        with self.admit(origin(), yes(), "15:02:00") as commit:
            self.assertEqual(commit.pending, WIRE["private_answer"])
            self.assertEqual(commit.command_id, WIRE["link"]["command_id"])
            commit.check(instant("15:14:59"))
            with self.assertRaises(SpineValidationError):
                commit.check(instant("15:15:00"))
        with self.assertRaises(SpineValidationError):
            commit.check(instant("15:15:00"))
        # Confirmation must keep its own marker for another two minutes.
        self.denied(origin("ref_yes", "15:02:00"), at="15:15:01")

    def test_sender_mixups_and_incompatible_callbacks_do_not_replace_owner(self):
        other = origin("ref_lynn")
        other["requester"].update(sender_ref="ref_other", subject_id="subject_lynn")
        other["origin"]["sender_ref"] = "ref_other"
        with self.admit(origin()) as first:
            first.remember({"pending": "a"})
        with self.admit(other) as second:
            second.remember({"pending": "b"})
        for field in ("sender_ref", "conversation_ref", "integration_ref"):
            bad = yes("ref_" + field)
            bad["observation"][field] = "ref_other"
            self.denied(origin(), bad, "15:02:00")
        bad = yes("ref_changed")
        bad["requester"]["mapping_generation"] = "9"
        self.denied(origin(), bad, "15:02:00")
        self.denied(origin(), yes("ref_lynn"), "15:02:00")
        self.denied(origin(), yes("ref_question"), "15:02:00")
        changed = origin()
        changed["binding"]["generation"] = "5"
        changed_answer = yes("ref_rebound")
        changed_answer["binding_generation"] = "5"
        self.denied(changed, changed_answer, "15:02:00")
        # A rejected, unmarked confirmation fences other unknown messages
        # with that same timestamp. A later source timestamp is required.
        self.denied(origin(), yes(), "15:02:00")
        observed = yes("ref_later")
        observed["observation"]["occurred_at_utc"] = instant("15:02:01")
        with self.admit(origin(), observed, "15:02:01") as authorized:
            self.assertEqual(authorized.pending, {"pending": "a"})
            authorized.invalidate()
        self.denied(origin(), observed, "15:02:01")
        self.denied(origin(), yes("ref_another"), "15:02:01")
        self.denied(origin(), at="15:02:01")
        with self.admit(other, at="15:02:01") as remaining:
            self.assertEqual(remaining.pending, {"pending": "b"})

    def test_immutable_callback_and_failed_dispatch_leave_only_closed_markers(self):
        source = origin()
        with self.assertRaises(SpineValidationError), self.admit(source) as callback:
            callback.remember({"preview": "a"})
            source["requester"]["subject_id"] = "changed"
            callback.check(instant("15:00:01"))
        self.denied(origin(), at="15:00:01")
        with self.assertRaises(RuntimeError), self.admit(origin("ref_lost"), at="15:00:01") as rejected:
            rejected.ask({"explicit_choices": []})
            raise RuntimeError("no release")
        self.denied(origin("ref_next", "15:00:02"), at="15:00:02", clarifies=rejected.command_id)
        self.denied(origin("ref_lost"), at="15:00:02")

    def test_redelivery_recovers_only_a_verified_prior_after_restart(self):
        for obs in (origin()["origin"], yes()["observation"]):
            self.claims[message_key(obs)] = WIRE["link"]
        self.owner.recover(now=instant("15:03:00"), recovered_through=instant("15:02:00"))
        for confirmation in (None, yes()):
            with self.admit(origin(), confirmation, "15:14:59") as replay:
                self.assertEqual(replay.prior, WIRE["link"])
                self.assertIsNone(replay.pending)
                self.assertEqual(replay.command_id, WIRE["link"]["command_id"])
                with self.assertRaises(SpineValidationError):
                    replay.remember({"new": "choice"})
        self.denied(origin(), yes("ref_different"), "15:14:59")
        self.denied(origin("ref_yes", "15:02:00"), at="15:14:59")
        self.denied(origin(clock="15:00:03"), at="15:14:59")
        self.denied(origin(), yes(), "15:15:00")

    def test_question_closes_origin_and_only_one_new_message_consumes_it(self):
        details = SEQUENCES["date_clarification"]["question"]
        source = origin(details["message_ref"], "14:59:00")
        source["instruction"] = details["instruction"]
        choices = {"selected": {"time": "09:00:00"}}
        with self.admit(source, at="14:59:00") as question:
            self.assertEqual(question.command_id, details["command_id"])
            question.ask(choices)
        choices.clear()
        self.denied(source, at="14:59:01")
        mixed = origin("ref_mixed", "14:59:04")
        mixed["requester"]["subject_id"] = "other"
        self.denied(mixed, at="14:59:04", clarifies=question.command_id)
        with self.admit(origin(), clarifies=question.command_id) as fresh:
            self.assertNotEqual(fresh.command_id, question.command_id)
            self.assertEqual(fresh.question, {"selected": {"time": "09:00:00"}})
            self.assertIsNone(fresh.pending)
            fresh.remember({"preview": "ok"})
        self.denied(origin("ref_new"), clarifies=question.command_id)
        with self.admit(origin(), clarifies=question.command_id) as duplicate:
            self.assertEqual(duplicate.pending, {"preview": "ok"})
            self.assertIsNone(duplicate.question)
            duplicate.remember(duplicate.pending)
        with self.admit(origin(), yes(), "15:02:00") as commit:
            self.assertEqual(commit.command_id, fresh.command_id)

    def test_consumed_answer_is_not_reopened_after_error_or_expiry(self):
        with self.admit(origin()) as question:
            question.ask({"choice": "09:00"})
        with self.admit(origin("ref_switch"), clarifies=question.command_id) as switched:
            switched.invalidate()
        self.denied(origin("ref_again"), clarifies=question.command_id)
        with self.admit(origin("ref_old")) as old:
            old.ask({"choice": "09:00"})
        self.denied(origin("ref_late", "15:15:00"), at="15:15:00", clarifies=old.command_id)

    def test_linked_target_switch_closes_only_the_exact_matching_preview(self):
        sibling = origin("ref_sibling")
        with self.admit(origin()) as first:
            first.remember({"preview": "first"})
        with self.admit(sibling) as second:
            second.remember({"preview": "second"})
        for field in ("binding", "requester"):
            other = origin("ref_wrong_" + field)
            other[field]["generation" if field == "binding" else "mapping_generation"] = "999"
            self.denied(other, clarifies=first.command_id)
        with self.admit(origin()) as retained:
            self.assertEqual(retained.pending, {"preview": "first"})
            retained.remember(retained.pending)
        self.denied(origin("ref_switch", "15:01:00"), at="15:01:00", clarifies=first.command_id)
        self.denied(origin(), yes(), "15:02:00")
        self.denied(origin(), at="15:02:00")
        with self.admit(sibling, at="15:02:00") as unaffected:
            self.assertEqual(unaffected.pending, {"preview": "second"})

    def test_ledger_wide_capacity_and_future_rejection_bound_across_restart(self):
        case = SEQUENCES["overflow"]
        for restart in (False, True):
            with self.subTest(restart=restart):
                self.owner.disable()
                self.owner = MessageOwner(LEDGER, now=START, recovered_through=START)
                self.addCleanup(self.owner.disable)
                for n in range(256):
                    current = origin(f"ref_slot_{n}", "09:59:59" if n else "09:45:06")
                    current["binding"]["binding_id"] = f"binding_{n}"
                    with self.admit(current, at="09:59:59"):
                        pass  # Even closed markers consume a slot.
                for step in case["deliveries"]:
                    if "restart_upper_bound" in step:
                        if restart:
                            self.owner.disable()
                            self.owner = MessageOwner(
                                LEDGER, now=instant(step["now"]), recovered_through=instant(step["restart_upper_bound"])
                            )
                            self.addCleanup(self.owner.disable)
                    elif step["expect"] == "disabled":
                        with self.assertRaises(SpineValidationError):
                            self.owner.reject(None, now=instant(step["now"]))
                        self.denied(origin("ref_after", "10:00:10"), at="10:00:10")
                        break
                    elif step["expect"] == "reject":
                        self.denied(origin(step["message"], step["source"]), at=step["now"])
                    else:
                        with self.admit(origin(step["message"], step["source"]), at=step["now"]):
                            pass
                    self.assertEqual(self.owner.watermark, instant(step["watermark"]))

    def test_unmarked_early_rejections_and_recovery(self):
        self.owner.reject(None, now=instant("14:59:58"), upper_bound=instant("15:00:00"))
        self.denied(origin())
        self.owner.reject(origin(clock="15:02:00")["origin"], now=instant("15:00:00"))
        self.owner.recover(now=instant("15:00:01"), recovered_through=instant("15:02:00"))
        self.denied(origin(clock="15:02:00"), at="15:02:00")
        self.denied(origin("ref_rollback"), at="15:01:59")
        self.denied(origin("ref_later", "15:04:00"), at="15:04:00")

    def test_lookup_failure_or_nested_admission_cannot_open_another_operation(self):
        source = origin()

        def malformed_lookup(_):
            source["origin"]["message_ref"] = "ref_changed"

        with self.assertRaises(SpineValidationError), self.owner.admit(source, now=instant("15:00:00"), lookup=malformed_lookup):
            self.fail("Lookup changed the observation.")
        self.denied(origin())
        with self.admit(origin("ref_next", "15:00:01"), at="15:00:01"):
            self.denied(origin("ref_nested", "15:00:01"), at="15:00:01")
        self.denied(origin("ref_nested", "15:00:01"), at="15:00:01")

    def test_unbounded_timestamp_disables_the_owner(self):
        source = origin()
        del source["origin"]["occurred_at_utc"]
        self.denied(source)
        self.denied(origin(clock="15:00:01"), at="15:00:01")

    def test_ownership_change_preserves_fence_and_cannot_resurrect_pending(self):
        with self.assertRaises(SpineValidationError):
            MessageOwner(LEDGER, now=START, recovered_through=START)
        with self.admit(origin()) as pending:
            pending.remember({"pending": "a"})
        self.owner.disable()
        self.denied(origin())
        new = MessageOwner(LEDGER, now=instant("15:00:00"), recovered_through=self.owner.watermark)
        self.addCleanup(new.disable)
        self.owner = new
        self.denied(origin())
        self.denied(origin(), yes(), "15:02:00")

    def test_concurrent_retries_observe_one_commit_even_if_handoff_fails(self):
        barrier = Barrier(8)
        incoming = WIRE["immediate_create"]["initiator"]
        now = incoming["origin"]["occurred_at_utc"]
        result = {"initiator": incoming, "confirmation": None, "command_id": command_id(LEDGER, incoming["origin"])}

        def dispatch(_):
            barrier.wait(timeout=10)
            with self.owner.admit(incoming, None, now=now, lookup=self.claims.get) as attempt:
                if attempt.prior is not None:
                    return "replay"
                self.claims[message_key(incoming["origin"])] = result
                return "committed_no_reply"

        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(dispatch, range(8)))
        self.assertEqual(outcomes.count("committed_no_reply"), 1)
        self.assertEqual(outcomes.count("replay"), 7)

    def test_expired_markers_do_not_prevent_legitimate_new_instructions(self):
        with self.admit(origin()) as first:
            first.remember({"pending": "old"})
        boundary = (datetime.fromisoformat(instant("15:00:00")) + timedelta(seconds=900)).strftime("%H:%M:%S")
        self.denied(origin(), at=boundary)
        with self.admit(origin("ref_fresh", "15:15:01"), at="15:15:01") as fresh:
            self.assertNotEqual(first.command_id, fresh.command_id)
            self.assertIsNone(fresh.pending)
