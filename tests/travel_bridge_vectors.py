"""Synthetic §7 conversation for a fresh recording Room. No alternate write path."""

from copy import deepcopy
from dataclasses import replace
from unittest.mock import patch

from spine.commands.trusted_agent_travel_host import TravelChoices
from spine.ledger.trusted_agent_travel_storage import verify_private_storage
from tests.test_travel_host_qualification import REPLIES
from tests.travel_history_rehearsal import WIRE
from tests.travel_storage_rehearsal import MESSAGES, TRAVEL, rows


def exercise_travel_vectors(room, send, message, *, audience_drift=False):
    """Supply only fixed synthetic choices; the host and Spine handle links, authority and receipts."""
    db = room.adapter.db

    def turn(second, text, expected, choices=None):
        count, writes = len(room.sent), db.total_changes
        # A single exact utterance, not a parser or a lookup by inferred prior message.
        with patch.object(room, "interpreter", {text.removeprefix("/travel "): choices}.__getitem__):
            send(message(f"vectors_{second}", second, text), second)
        assert len(room.sent) == count + 1 and not db.in_transaction
        reply = room.sent[-1].response
        if expected["outcome"] == "receipt":
            assert db.total_changes > writes
            expected = {**expected, "receipt_ref": reply["receipt_ref"]}
        else:
            assert db.total_changes == writes
        assert reply == expected
        return reply.get("receipt_ref")

    def instruction(operation):
        return deepcopy(WIRE[operation]["proposal"]["request"]["instruction"])

    def edit(operation, selector, text, seconds):
        choices = TravelChoices("Lynn", {**instruction(operation), "selector": selector})

        def expected(outcome):
            reply = deepcopy(REPLIES[f"{operation}_{outcome}"])
            reply["change"]["selector"] = selector
            return reply

        turn(seconds, text, expected("summary"), choices)
        return turn(seconds + 1, "Approve", expected("receipt"))

    missing = TravelChoices("Lynn", {"kind": "add_period", "period": {"timezone": "America/Toronto"}})
    turn(60, "/travel Lynn will be in Toronto. Update her timezone.", REPLIES["clarify"], missing)
    shorter = instruction("add")
    shorter["period"]["end"]["local_date"] = "2027-01-17"
    first = deepcopy(REPLIES["add_summary"])
    first["change"]["end_exclusive"]["local_date"] = "2027-01-17"
    turn(61, "Dates: Toronto January 10 through 16, 2027.", first, TravelChoices(None, shorter, keep_person=True))
    changed = TravelChoices(None, instruction("add"), keep_person=True)
    turn(62, "Yes, but Toronto January 10 through 17, 2027.", REPLIES["add_summary"], changed)
    added = turn(63, "Approve", REPLIES["add_receipt"])

    # One real selector, first valid but out of scope, then stale after correction.
    withdraw = f"/travel Withdraw Lynn's trip {added}."
    old = TravelChoices("Lynn", {**instruction("withdraw"), "selector": added})
    route = room.selected
    with patch.object(room, "selected", replace(route, binding={**route.binding, "binding_id": "chat_other"})):
        turn(64, withdraw, REPLIES["refusal"], old)
    if audience_drift:
        with patch.object(room, "selected", replace(route, audience_ref="ref_other_audience")):
            turn(65, withdraw, REPLIES["refusal"], old)
    corrected = edit("correct", added, f"/travel Correct Lynn's trip {added} to Toronto January 10 through 18, 2027.", 66)
    turn(68, withdraw, REPLIES["refusal"], old)
    withdrawn = edit("withdraw", corrected, f"/travel Withdraw Lynn's trip {corrected}.", 69)
    assert len({added, corrected, withdrawn}) == 3
    with db.atomic_command(write=False):
        verify_private_storage(db)
        snapshot = rows(db)
        assert len(snapshot[TRAVEL]) == 3 and len(snapshot[MESSAGES]) == 6
        assert db.execute("SELECT COUNT(*) FROM subject_timezone_periods WHERE status='live'").fetchone()[0] == 0
