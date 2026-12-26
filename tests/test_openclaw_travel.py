"""Synthetic /travel round trip through JS callbacks and Spine's real private adapter."""

import shutil
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch

from spine import timezones
from spine.ledger.trusted_agent_travel_storage import verify_private_storage
from tests.test_subject_timezone_management import FIXTURES as ZONES
from tests.test_travel_host_qualification import ADMISSION, OTHER, REPLIES, ROUTE, SENDER, START
from tests.travel_openclaw import Room, interpret, synthetic_gateway
from tests.travel_operator import grant, operator_db, revoke
from tests.travel_storage_rehearsal import AUDIT, MESSAGES, TRAVEL, rows

NODE = shutil.which("node")
REQUEST = "/travel Lynn will be in Toronto January 10 through 17, 2027. Update her timezone."
DETAILS = "Lynn: America/Toronto, 2027-01-10 00:00 inclusive until 2027-01-18 00:00 exclusive."


def message(name, seconds, text, *, sender=SENDER, group=ROUTE[1], **ctx):
    return {
        # Synthetic host attestations, not fields claimed to exist on a real gateway.
        "original": True,
        "admitted": True,
        "uncontested": True,
        "originatingChannel": "whatsapp",
        "originatingAccountId": ROUTE[0],
        "originatingTo": group,
        "ctx": {
            "AccountId": ROUTE[0],
            "From": group,
            "Provider": "whatsapp",
            "ChatType": "group",
            "SenderId": sender,
            "MessageSid": "ref_" + name,
            "Timestamp": int(START.timestamp() + seconds) * 1000,
            "RawBody": text,
            "CommandAuthorized": text.startswith("/"),
            **ctx,
        },
    }


def linked(name, seconds, handle, *, text="Approve", **kwargs):
    """Synthetic original typed reply with independent, matching native metadata."""
    return {**message(name, seconds, text, ReplyToId=handle, **kwargs), "replyHandle": handle}


@unittest.skipUnless(NODE, "Node required for the offline OpenClaw hook")
class OpenClawTravelTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(ZONES.parent / "2026e"),)))
        self.db = self.enterContext(closing(operator_db()))
        grant(self.db)
        self.room = Room(self.db, ADMISSION)
        self.addCleanup(lambda: self.room.owner.disable())
        second = {**ADMISSION["requester"], "sender_ref": OTHER, "subject_id": "subject_jo"}
        self.room.selected = replace(self.room.selected, mappings=(*self.room.selected.mappings, second))
        self.dispatch = self.enterContext(synthetic_gateway(NODE, self.room))
        self.choose = self.enterContext(patch("tests.travel_openclaw.interpret", wraps=interpret))
        self.before = rows(self.db)
        self.request = message("origin", 0, REQUEST)
        self.approve = message("approval", 30, "Approve")

    def send(self, event, now, *, handled=True):
        self.room.at = (START + timedelta(seconds=now)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertIs(self.dispatch(event), handled)
        self.assertFalse(self.db.in_transaction)
        self.assertTrue(all(ack.route == ROUTE for ack in self.room.sent))

    def test_summary_original_sender_approval_and_exact_replay(self):
        before_writes = self.db.total_changes
        self.send(self.request, 0)
        self.send(self.request, 1)
        self.send(message("wrong", 5, "Approve", sender=OTHER), 5)
        self.send(linked("wrong_link", 6, next(iter(self.room.handles)), sender=OTHER), 6)
        self.send(message("other_person", 6, "Yes", sender=OTHER), 6, handled=False)
        self.send({**message("nontravel", 7, "Approve", sender=OTHER), "otherPrompt": True}, 7, handled=False)
        self.send(message("other", 8, "Approve", group="ref_elsewhere"), 8, handled=False)
        self.assertEqual(self.room.replies, [REPLIES["add_summary"]])
        self.assertEqual(self.room.transcript, [f"Add temporary timezone for {DETAILS} Approve or decline?"])
        self.assertEqual(self.db.total_changes, before_writes)
        self.assertEqual(rows(self.db), self.before)

        self.send(self.approve, 30)
        receipt = self.room.replies[-1]
        self.assertRegex(receipt["receipt_ref"], r"^T-[0-9a-f]{32}$")
        self.assertEqual(receipt, {**REPLIES["add_receipt"], "receipt_ref": receipt["receipt_ref"]})
        self.assertEqual(self.room.transcript[1], f"Receipt {receipt['receipt_ref']} (changed). Added for {DETAILS}")
        self.assertEqual(len(self.room.sent), 2)
        with self.db.atomic_command(write=False):
            verify_private_storage(self.db)
        after = rows(self.db)
        self.assertEqual(len(after[TRAVEL]), 1)
        self.assertEqual(len(after[MESSAGES]), 2)
        self.assertEqual(len(after[AUDIT]), len(self.before[AUDIT]) + 1)
        self.assertEqual(len(after["subject_timezone_periods"]), 1)
        period = self.db.execute("SELECT subject_id,status,start_utc,end_utc FROM subject_timezone_periods").fetchone()
        self.assertEqual(tuple(period), ("subject_lynn", "live", "2027-01-10T05:00:00Z", "2027-01-18T05:00:00Z"))

        writes = self.db.total_changes
        self.send(self.approve, 31)
        self.send(self.request, 32)
        self.choose.assert_called_once_with(REQUEST.removeprefix("/travel "))
        self.assertEqual(self.room.replies[2:], [{**receipt, "outcome": "historical_receipt"}] * 2)
        self.assertTrue(all(text.startswith("Historical receipt ") for text in self.room.transcript[2:]))
        self.send(message("approval", 30, "Approve", sender=OTHER), 33)
        self.assertEqual(len(self.room.sent), 4)
        self.assertEqual(self.db.total_changes, writes)
        self.assertEqual(rows(self.db), after)

    def test_command_is_not_approval_and_normalization_cannot_drop_changed_terms(self):
        self.send(message("extra", 0, REQUEST + "\nuntil Friday", CommandBody=REQUEST), 0)
        self.send(self.request, 1)
        self.send(message("prefixed", 2, "/travel yes"), 2)
        self.send(message("quoted", 3, "Approve", ReplyToIdFull="ref_unknown"), 3)
        self.assertEqual(self.room.replies, [REPLIES["denied"], REPLIES["add_summary"], REPLIES["denied"]])
        self.assertEqual(rows(self.db), self.before)

    def test_no_handoff_means_no_confirmation(self):
        with patch.object(self.room, "handoff", return_value=None):
            self.send(self.request, 0)
        self.send(self.approve, 30)
        self.assertFalse(self.room.sent)
        self.assertEqual(rows(self.db), self.before)

    def test_receipt_replay_needs_current_authority(self):
        self.send(self.request, 0)
        self.send(self.approve, 30)
        self.assertEqual(self.room.replies[-1]["outcome"], "receipt")
        revoke(self.db)
        after_revoke = rows(self.db)
        self.send(self.approve, 61)
        self.assertEqual(self.room.replies[-1], REPLIES["denied"])
        self.assertEqual(rows(self.db), after_revoke)

    def test_unrelated_messages_and_ineligible_sources(self):
        for event in (
            message("other", 0, REQUEST, group="ref_elsewhere"),
            message("ordinary", 1, "Tell me about Toronto"),
            message("lookalike", 2, "/traveler"),
            message("plain", 3, "Yes"),
            message("other_reply", 3, "Yes", ReplyToId="ref_unrelated"),
        ):
            self.send(event, 3, handled=False)
        for event in (
            message("forged", 4, REQUEST, SenderId=None),
            message("unauthorized", 5, REQUEST, CommandAuthorized=False),
            message("alias", 6, REQUEST.replace("/travel", "/travel:")),
            message("quote", 7, REQUEST, ReplyToId="ref_other"),
            {**message("merged", 8, REQUEST), "original": False},
            {**message("redirect", 9, REQUEST), "originatingTo": "ref_elsewhere"},
        ):
            self.send(event, 9)
        self.choose.assert_not_called()
        self.assertFalse(self.room.sent)
        self.assertEqual(rows(self.db), self.before)

    def test_decline_and_amendment_never_approve_the_old_summary(self):
        for offset, text in enumerate(("Decline", "Yes, but until Friday")):
            at = offset * 10
            self.send(message(f"start{at}", at, REQUEST), at)
            self.send(message(f"reply{at}", at + 1, text), at + 1)
            self.send(message(f"again{at}", at + 2, "Approve"), at + 2, handled=False)
        self.assertEqual([r["outcome"] for r in self.room.replies], ["summary", "declined", "summary", "denied"])
        self.assertEqual(rows(self.db), self.before)

    def test_unproven_or_ambiguous_decisions_cannot_write(self):
        self.send(self.request, 0)
        self.send(message("early", 0, "Approve"), 1)
        self.send({**message("other_prompt", 2, "Yes"), "uncontested": False}, 2)
        self.send(message("another", 4, REQUEST), 4)
        self.send(self.approve, 30)
        self.assertEqual(self.room.replies, [REPLIES["add_summary"]] * 2)
        self.assertEqual(rows(self.db), self.before)

    def test_revocation_after_summary_defeats_approval(self):
        self.send(self.request, 0)
        revoke(self.db, at="2027-01-01T16:00:20Z")
        after_revoke = rows(self.db)
        self.send(self.approve, 30)
        self.assertEqual(self.room.replies, [REPLIES["add_summary"], REPLIES["denied"]])
        self.assertEqual(rows(self.db), after_revoke)

    def test_owner_replacement_discards_pending_not_route_or_explicit_fresh_confirmation(self):
        self.send(self.request, 0)
        old = next(iter(self.room.handles))
        owner = self.room.owner
        self.room.replace_owner(through=self.room.at)
        self.assertIsNot(self.room.owner, owner)
        self.assertFalse(self.room.pending)
        self.send(message("delayed", 1, "Approve"), 1)
        self.send(self.request, 2)
        self.assertFalse(self.room.pending)
        self.send(message("new", 3, REQUEST), 3)
        fresh = next(h for h in self.room.handles if h != old)
        self.send(message("ambiguous", 4, "Yes"), 4)
        self.send(linked("stale", 5, old), 5)
        self.send(linked("unknown", 6, "ref_unknown"), 6)
        self.send(linked("wrong", 7, fresh, sender=OTHER), 7)
        self.send(linked("other", 8, fresh, group="ref_elsewhere"), 8, handled=False)
        self.send(linked("early", 3, fresh), 9)
        self.send({**linked("mismatch", 10, fresh), "replyHandle": old}, 10)
        self.send(linked("quoted", 11, fresh, ReplyToBody="Approve"), 11)
        self.send(linked("stale", 5, fresh), 12)  # Cannot retarget a rejected observation.
        self.send({**message("nontravel", 13, "Yes"), "otherPrompt": True}, 13, handled=False)
        self.assertEqual(rows(self.db), self.before)
        self.assertEqual(len(self.room.pending), 1)
        approval = linked("fresh", 14, fresh)
        self.send(approval, 14)
        self.assertEqual(self.room.replies[-1]["outcome"], "receipt")
        committed = rows(self.db)
        self.assertEqual(len(committed[TRAVEL]), 1)
        self.room.replace_owner(through=self.room.at)
        self.send(approval, 15)
        self.assertEqual(self.room.replies[-1], {**self.room.replies[-2], "outcome": "historical_receipt"})
        self.assertEqual(rows(self.db), committed)
        self.assertEqual(self.choose.call_count, 2)

    def test_lost_receipt_retry_is_not_a_decision_on_the_next_summary(self):
        self.send(self.request, 0)
        with patch.object(self.room, "handoff", return_value=None):
            self.send(self.approve, 30)
        after = rows(self.db)
        self.assertEqual(len(after[TRAVEL]), 1)
        self.room.replace_owner(through=self.room.at)
        self.send(message("new", 31, REQUEST.replace("10 through 17", "20 through 21")), 31)
        self.send(message("approval", 30, "Approve ", sender=SENDER), 32)
        self.send(message("approval", 30, "Approve", sender=OTHER), 33)
        self.assertEqual(len(self.room.sent), 2)
        self.send(self.approve, 34)
        self.assertEqual(self.room.replies[-1]["outcome"], "historical_receipt")
        self.assertEqual(rows(self.db), after)
        self.assertEqual(len(self.room.pending), 1)
        self.send(message("decision", 35, "Approve"), 35)
        self.assertEqual(len(rows(self.db)[TRAVEL]), 2)
        self.assertEqual(self.choose.call_count, 2)

    def test_unknown_pre_restart_request_cannot_mint_a_phantom_prompt(self):
        self.room.replace_owner(through=START.strftime("%Y-%m-%dT%H:%M:%SZ"))
        self.send(self.request, 1)
        self.choose.assert_not_called()
        self.assertFalse(self.room.pending or self.room.retired)
        self.send(message("fresh", 2, REQUEST), 2)
        self.send(self.approve, 30)
        self.assertEqual([r["outcome"] for r in self.room.replies], ["summary", "receipt"])
        self.assertEqual(len(rows(self.db)[TRAVEL]), 1)

    def test_origin_expiry_does_not_turn_delayed_approval_into_a_new_reply(self):
        self.send(self.request, 0)
        self.send(self.approve, 30)
        after = rows(self.db)
        self.room.replace_owner(through=self.room.at)
        self.send(self.approve, 900)
        self.assertNotIn((*ROUTE[:2], "ref_origin"), self.room.observed)
        self.assertIn((*ROUTE[:2], "ref_approval"), self.room.observed)
        self.assertEqual(len(self.room.sent), 2)  # No historical disclosure outside origin window.
        self.send(message("plain", 930, "Yes"), 930, handled=False)
        self.assertFalse(self.room.observed or self.room.handles)
        self.assertEqual(rows(self.db), after)

    def test_unknown_bound_or_missing_route_proof_stays_closed(self):
        self.send(self.request, 0)
        self.room.replace_owner(through=None)
        self.send(self.approve, 30)
        self.room.replace_owner(through="")
        self.assertFalse(self.room.enabled)
        self.send(message("second", 31, REQUEST), 31)
        self.room.replace_owner(through=self.room.at, routing_intact=False)
        self.room.replace_owner(through=self.room.at)  # A clock doesn't reconstruct lost evidence.
        self.send(self.approve, 32)
        self.send(message("new", 33, REQUEST), 33)
        self.send(message("ordinary", 34, "Please get bread"), 34, handled=False)
        self.assertFalse(self.room.enabled or self.room.pending)
        self.assertEqual(len(self.room.sent), 1)
        self.assertEqual(rows(self.db), self.before)

    def test_future_rejection_survives_handover(self):
        self.send(message("future", 100, REQUEST), 0)
        self.room.replace_owner(through=self.room.at)
        self.send(message("at_bound", 100, REQUEST), 100)
        self.choose.assert_not_called()
        self.send(message("after_bound", 101, REQUEST), 101)
        self.assertEqual(self.room.replies, [REPLIES["add_summary"]])

    def test_multiple_summaries_only_consume_the_selected_one(self):
        self.send(self.request, 0)
        first = next(iter(self.room.handles))
        self.send(message("second", 1, REQUEST.replace("10 through 17", "21 through 22")), 1)
        second = next(h for h in self.room.handles if h != first)
        self.send(message("guess", 2, "Yes"), 2)
        self.send({**linked("contradiction", 3, second), "otherPrompt": True}, 3)
        self.assertEqual(rows(self.db), self.before)
        self.assertEqual(len(self.room.pending), 2)
        self.send(linked("decline", 4, first, text="Decline"), 4)
        self.assertEqual(len(self.room.pending), 1)
        self.send(linked("stale", 5, first), 5)
        self.assertEqual(rows(self.db), self.before)
        self.send(linked("selected", 6, second), 6)
        self.assertEqual(self.room.replies[-1]["outcome"], "receipt")
        self.assertEqual(self.room.replies[-1]["change"]["start_inclusive"]["local_date"], "2027-01-21")
        self.assertEqual(len(rows(self.db)[TRAVEL]), 1)
