"""Opt-in SPINE-114 experiment, not an adopted protocol or an operating hook.

python -m tests.qualify_openclaw_explicit OC_ROOT WA_ROOT [--ssh HOST]
Uses the isolated installed-module driver with four fixed registration modes.
"""

import argparse
from unittest.mock import patch

from spine import timezones
from tests.qualify_openclaw_travel import ConnectedRoom, command, room_for, worker
from tests.test_openclaw_travel import DETAILS, REQUEST, linked, message
from tests.test_subject_timezone_management import FIXTURES as ZONES
from tests.test_travel_host_qualification import OTHER, REPLIES, ROUTE
from tests.travel_openclaw import render
from tests.travel_storage_rehearsal import AUDIT, MESSAGES, TRAVEL, rows

APPROVE, DECLINE = "/travel approve", "/travel decline"
ASK = "Reply to this summary with /travel approve or /travel decline."
SECOND = "/travel Caleb will be in Toronto January 20 through 21, 2027. Update his timezone."
NEXT = REQUEST.replace("10 through 17", "22 through 23")
ALIASES = ("/TRAVEL approve", "/travel: decline", "/travel\tapprove", "/travel approve\nnot really", "/travel@anchor decline")
BARE = ("Yes", "No", "Approve", "Decline")


def explicit_text(reply):
    return render(reply).replace("Approve or decline?", ASK)


def state(room):
    db = room.adapter.db
    return db.total_changes, rows(db), len(room.sent), len(room.replies)


def decision(room, event, second, *, outcome=None, cold=False):
    """Measure positive handoff separately from namespace interception."""
    old = len(room.sent)
    result = room.send(event, second, expect="claimed" if outcome else "stopped", cold=cold)
    assert result["intercepted"] and result["authorized"] and not result["resolved"]
    assert not result["commandCalls"] and not result["sends"]
    assert result["offered"] == bool(outcome)
    assert len(room.sent) == old + int(bool(outcome))
    if "ReplyToId" in event["ctx"]:
        assert result["nativeReply"]
    if outcome:
        assert room.sent[-1].route == ROUTE and room.replies[-1]["outcome"] == outcome


def resolver(room, event, second, *, stops, throw=False):
    """Reaching replyResolver and continuing past handleCommands are different."""
    result = room.send(event, second, expect="ordinary", fault="throw" if throw else None)
    assert result["resolved"] == 1 and not result["hooks"] and not result["intercepted"]
    assert result["injected"] == throw and result["commandCalls"] == int(stops), result
    assert result["continuation"] is not stops and not result.get("reply"), result
    assert not result["offered"] and not result["sends"]
    return result


def overlap(room):
    db = room.adapter.db
    before = state(room)
    room.send(message("a", 0, REQUEST), 0)
    room.send(message("b", 1, SECOND, sender=OTHER), 1)
    a, b = room.handles
    assert room.handles == {a: (*ROUTE[:2], "ref_a"), b: (*ROUTE[:2], "ref_b")}
    assert room.transcript == [
        f"Add temporary timezone for {DETAILS} {ASK}",
        f"Add temporary timezone for Caleb: America/Toronto, 2027-01-20 00:00 inclusive until 2027-01-22 00:00 exclusive. {ASK}",
    ]
    assert room.replies[0] == REPLIES["add_summary"] and all(ack.route == ROUTE for ack in room.sent)
    pending = state(room)
    assert pending[:2] == before[:2]
    for i, body in enumerate(BARE, 2):
        resolver(room, message(f"bare{i}", i, body), i, stops=False)
    resolver(room, message("elsewhere", 6, "Yes", group="ref_elsewhere"), 6, stops=False)
    # Registration is per channel, not per group; the catch handler is inert.
    resolver(room, linked("wrong_room", 7, a, text=APPROVE, group="ref_elsewhere"), 7, stops=True)
    for i, event in enumerate(
        (
            linked("cross_a", 8, b, text=DECLINE),
            linked("cross_b", 9, a, text=APPROVE, sender=OTHER),
            linked("unknown", 10, "ref_not_a_summary", text=APPROVE),
            message("unproven", 11, APPROVE, ReplyToId=a),
            {**linked("contested", 12, a, text=DECLINE), "uncontested": False},
            message("unlinked", 13, APPROVE),
            message("no_link_b", 14, DECLINE, sender=OTHER),
        ),
        8,
    ):
        decision(room, event, i)
    for i, body in enumerate((*ALIASES, "/travel approve please", "/travel yes", "/travel DECLINE"), 15):
        decision(room, linked(f"alias{i}", i, a, text=body), i)
    assert len(room.pending) == 2 and state(room) == pending
    print("PASS exact summaries, wrong room/sender, crossed, unproven, contested and malformed; bare chat continued")

    decline = linked("decline_b", 25, b, text=DECLINE, sender=OTHER)
    decision(room, decline, 25, outcome="declined")
    assert room.replies[-1] == REPLIES["declined"]
    declined = state(room)
    assert declined[:2] == before[:2] and list(room.pending) == [room.handles[a]]
    room.send(decline, 26, expect="duplicate")
    decision(room, decline, 27, cold=True)
    decision(room, linked("after_no", 28, b, text=APPROVE, sender=OTHER), 28)
    assert state(room) == declined

    approve = linked("approve_a", 30, a, text=APPROVE)
    decision(room, approve, 30, outcome="receipt")
    receipt = room.replies[-1]
    assert receipt == {**REPLIES["add_receipt"], "receipt_ref": receipt["receipt_ref"]}
    committed = state(room)
    data = committed[1]
    assert len(data[TRAVEL]) == 1 and len(data[AUDIT]) == len(before[1][AUDIT]) + 1
    assert len(data[MESSAGES]) == 2 and {row[2] for row in data[MESSAGES]} == {"ref_a", "ref_approve_a"}
    assert [tuple(row) for row in db.execute("SELECT subject_id,start_utc,end_utc FROM subject_timezone_periods")] == [
        ("subject_lynn", "2027-01-10T05:00:00Z", "2027-01-18T05:00:00Z")
    ]
    room.send(approve, 31, expect="duplicate")
    assert state(room) == committed
    decision(room, approve, 32, outcome="historical_receipt", cold=True)
    assert room.replies[-1] == {**receipt, "outcome": "historical_receipt"}
    decision(room, linked("late_no", 33, a, text=DECLINE), 33)
    assert not room.pending and state(room)[:2] == committed[:2] and len(room.sent) == 5
    print("PASS decline once, no write or replay disclosure; approval once, one same-receipt historical replay")


def stale(room, *, strict, verb):
    # A user reacts to a closed trip AFTER a replacement summary. Both
    # intents have identical command bytes. The event has a new source ID.
    room.send(message("old", 0, REQUEST), 0)
    old = next(iter(room.handles))
    decision(room, linked("close", 1, old, text=DECLINE), 1, outcome="declined")
    room.send(message("replacement", 2, NEXT), 2)
    fresh = next(reversed(room.handles))
    before = state(room)
    decision(room, linked("wrong_link", 3, old, text=verb), 3)
    assert state(room) == before
    # This optimistic "uncontested" attestation is synthetic, not a way
    # to establish which trip the person meant in the unlinked message.
    outcome = "receipt" if verb == APPROVE else "declined"
    decision(room, message("late", 4, verb), 4, outcome=None if strict else outcome)
    if strict:
        assert state(room) == before and list(room.pending) == [room.handles[fresh]]
        decision(room, linked("right", 5, fresh, text=verb), 5, outcome=outcome)
    assert not room.pending
    if verb == APPROVE:
        assert room.replies[-1]["change"]["start_inclusive"]["local_date"] == "2027-01-22"
        assert len(rows(room.adapter.db)[TRAVEL]) == 1
    else:
        assert state(room)[:2] == before[:2]
    print("PASS exact-only protected replacement" if strict else "GAP syntax-only applied to replacement", verb)


def ambiguous(room):
    # Even the syntax-only control must refuse two live same-sender choices.
    for i, verb in enumerate((APPROVE, DECLINE)):
        decision(room, message(f"none{i}", i, verb), i)
    room.send(message("one", 2, REQUEST), 2)
    room.send(message("two", 3, NEXT), 3)
    before = state(room)
    for i, verb in enumerate((APPROVE, DECLINE), 4):
        decision(room, message(f"guess{i}", i, verb), i)
    assert len(room.pending) == 2 and state(room) == before
    print("PASS syntax-only refused missing and multiple pending choices")


def interruption(room):
    # Positive control only: owner replacement with a surviving test host
    # and an independent fixture bound. No automatic recovery or carryover.
    room.send(message("before", 0, REQUEST), 0)
    old = next(iter(room.handles))
    room.replace_owner(through=room.at)
    assert not room.pending
    room.send(message("new", 1, NEXT), 1)
    new = next(reversed(room.handles))
    before = state(room)
    for i, verb in enumerate((APPROVE, DECLINE), 2):
        decision(room, linked(f"old{i}", i, old, text=verb), i)
        decision(room, message(f"plain{i}", i, verb), i)
    assert state(room) == before and list(room.pending) == [room.handles[new]]
    decision(room, linked("fresh", 4, new, text=APPROVE), 4, outcome="receipt")
    assert room.replies[-1]["change"]["start_inclusive"]["local_date"] == "2027-01-22"
    assert len(rows(room.adapter.db)[TRAVEL]) == 1

    room.send(message("expiring", 5, SECOND, sender=OTHER), 5)
    expiring = next(reversed(room.handles))
    before = state(room)
    decision(room, linked("expired", 905, expiring, text=APPROVE, sender=OTHER), 905)
    decision(room, linked("expired_no", 906, expiring, text=DECLINE, sender=OTHER), 906)
    assert not room.pending and state(room) == before
    print("PASS simulated proven handover: fresh exact link only; expiry at 900s")


def disable(room):
    room.send(message("interrupted", 0, REQUEST), 0)
    old = next(iter(room.handles))
    before = state(room)
    room.replace_owner(through=None, routing_intact=False)
    assert not room.enabled and not room.pending and not room.handles
    for i, verb in enumerate((APPROVE, DECLINE), 1):
        for event in (message(f"late{i}", i, verb), message(f"old_id{i}", i, verb, ReplyToId=old)):
            decision(room, {"ctx": event["ctx"]}, i)
    decision(room, message("new_unproven", 3, NEXT), 3)
    for i, body in enumerate(BARE, 4):
        resolver(room, message(f"ordinary{i}", i, body), i, stops=False)
    assert not room.enabled and not room.pending and state(room) == before
    print("PASS uncertain owner kept closed, no offers or writes; unrelated plain answers continued")
    return old


def fallback(room, old, *, mode):
    # Same late provider-shaped inputs, no independent attestation after loss.
    # Neither a registered catch handler nor a resolver can call the writer.
    assert not room.enabled and not room.pending
    before = len(room.sent), len(room.replies)
    results = []
    for i, body in enumerate((APPROVE, DECLINE, *ALIASES), 10):
        event = message(f"fallback{i}", i, body)
        stops = mode != "absent" and not body.startswith("/travel@")
        results.append(resolver(room, {"ctx": event["ctx"]}, i, stops=stops, throw=mode == "throw"))
    for i, verb in enumerate((APPROVE, DECLINE), 20):
        event = message(f"reply{i}", i, verb, ReplyToId=old)
        results.append(resolver(room, {"ctx": event["ctx"]}, i, stops=mode != "absent", throw=mode == "throw"))
    assert (len(room.sent), len(room.replies)) == before
    print(
        mode,
        "resolver:",
        sum(r["resolved"] for r in results),
        "registered stops:",
        sum(r["commandCalls"] for r in results),
        "continuations:",
        sum(r["continuation"] for r in results),
        "offers/replies/sends: 0",
    )


def qualify(args):
    def installed(mode):
        return worker(command(args.openclaw, args.whatsapp, args.ssh, explicit=mode))

    for mode in ("syntax", "linked"):
        with installed(mode) as proc:
            for verb in (APPROVE, DECLINE):
                with room_for(proc) as room:
                    stale(room, strict=mode == "linked", verb=verb)
            if mode == "syntax":
                with room_for(proc) as room:
                    ambiguous(room)
                continue
            for case in (overlap, interruption):
                with room_for(proc) as room:
                    case(room)
            with room_for(proc) as room:
                old = disable(room)
                before = state(room)
                fallback(room, old, mode="throw")
                assert state(room) == before

    for mode in ("command", "absent"):
        with installed(mode) as proc:
            # Only the synthetic outbound ID is reproduced. No owner, host
            # evidence or pending proposal is available to these controls.
            fallback(ConnectedRoom(proc, None), old, mode=mode)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("openclaw")
    parser.add_argument("whatsapp")
    parser.add_argument("--ssh")
    with (
        patch.object(timezones, "TZPATH", (str(ZONES.parent / "2026e"),)),
        patch("tests.qualify_openclaw_travel.render", explicit_text),
        patch("tests.travel_openclaw.render", explicit_text),
    ):
        qualify(parser.parse_args())
