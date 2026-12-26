"""Opt-in direct reply and host stop experiment. No gateway, sockets or agent.

python -m tests.qualify_openclaw_routing OC_ROOT WA_ROOT [--ssh HOST]
"""

import argparse
from contextlib import closing, contextmanager
from unittest.mock import patch

from spine import timezones
from spine.ledger.trusted_agent_travel_storage import verify_private_storage
from tests.qualify_openclaw_explicit import ALIASES, APPROVE, ASK, BARE, DECLINE, NEXT, SECOND, explicit_text, resolver, state
from tests.qualify_openclaw_travel import ConnectedRoom, command, worker
from tests.test_openclaw_travel import DETAILS, REQUEST, message
from tests.test_subject_timezone_management import FIXTURES as ZONES
from tests.test_travel_host_qualification import OTHER, REPLIES, ROUTE, SENDER
from tests.travel_operator import grant, operator_db
from tests.travel_storage_rehearsal import AUDIT, MESSAGES, TRAVEL, rows


class RoutingRoom(ConnectedRoom):
    """Use only the key returned by installed delivery through the test transport."""

    def exchange(self, data):
        result = super().exchange(data)
        if isinstance(data, dict) and "offer" in data:
            if result == {"sample": True}:
                # Only after the recorded direct send, inside the original
                # release fence. The test clock is frozen for this call.
                assert self.locked and not self.adapter.db.in_transaction
                at = self.now()
                if self.clock_fault == "late":
                    at = "2099-01-01T00:00:00Z"
                elif self.clock_fault == "no-clock":
                    at = None
                result = super().exchange({"at": at})
            self.outbound = result.pop("outboundId") if result else None
        return result

    clock_fault = None

    def reply_handle(self):
        assert self.outbound and self.outbound not in self.handles
        return self.outbound


@contextmanager
def room_for(proc):
    with closing(operator_db()) as db:
        grant(db)
        room = RoutingRoom(proc, db)
        try:
            yield room
            with db.atomic_command(write=False):
                verify_private_storage(db)
        finally:
            room.owner.disable()


def direct(name, second, verb, handle, sender=SENDER):
    # The synthetic inbound wire has a provider stanza ID, not a protected
    # mapping or an inbound origin selected by the requester.
    return message(name, second, verb, ReplyToId=handle, sender=sender)


def emit(room, event, second, outcome, *, cold=False):
    result = room.send(event, second, cold=cold)
    assert result["intercepted"] and not result["guard"] and not result["sends"]
    assert result["native"] == {"providerAccepted": True, "exact": True}, result
    if "direct" in result:
        assert result["direct"] == {"attempts": 1, "clock": True, "projected": True}
    assert room.replies[-1]["outcome"] == outcome and room.sent[-1].route == ROUTE
    if "ReplyToId" in event["ctx"]:
        assert result["nativeReply"] and result["visible"] and result["captured"]
    return room.outbound


def stopped(room, event, second, *, fault=None):
    before = state(room)
    result = room.send(event, second, expect="stopped", fault=fault)
    assert state(room) == before and not result["guard"] and not result["commandCalls"]
    return result


def overlapping(room):
    before = state(room)
    a = emit(room, message("a", 0, REQUEST), 0, "summary")
    b = emit(room, message("b", 1, SECOND, sender=OTHER), 1, "summary")
    assert a != b and room.handles == {a: (*ROUTE[:2], "ref_a"), b: (*ROUTE[:2], "ref_b")}
    assert room.transcript == [
        f"Add temporary timezone for {DETAILS} {ASK}",
        f"Add temporary timezone for Caleb: America/Toronto, 2027-01-20 00:00 inclusive until 2027-01-22 00:00 exclusive. {ASK}",
    ]
    for i, ev in enumerate(
        (
            direct("cross_a", 2, DECLINE, b),
            direct("cross_b", 3, APPROVE, a, OTHER),
            direct("unknown", 4, APPROVE, "ref_unknown"),
            message("no_link", 5, APPROVE),
            {**direct("ambiguous", 6, APPROVE, a), "uncontested": False},
        ),
        2,
    ):
        stopped(room, ev, i)
    for i, fault in enumerate(("id-only", "filtered", "foreign-author", "false-body"), 7):
        result = stopped(room, direct(f"invalid{i}", i, APPROVE, a), i, fault=fault)
        assert not result["captured"]
        assert result["nativeReply"] == (fault in ("foreign-author", "false-body"))
    resolver(room, message("wrong_room", 11, APPROVE, group="ref_elsewhere", ReplyToId=a), 11, stops=True)
    for i, word in enumerate(BARE, 12):
        resolver(room, message(f"plain{i}", i, word), i, stops=False)
    assert len(room.pending) == 2 and state(room)[:2] == before[:2]

    decline = direct("decline_b", 16, DECLINE, b, OTHER)
    emit(room, decline, 16, "declined")
    assert room.replies[-1] == REPLIES["declined"] and state(room)[:2] == before[:2]
    room.send(decline, 17, expect="duplicate")
    declined = state(room)
    room.send(decline, 18, cold=True, expect="stopped")
    stopped(room, direct("late", 19, APPROVE, b, OTHER), 19)
    assert state(room) == declined and list(room.pending) == [room.handles[a]]
    approve = direct("approve_a", 20, APPROVE, a)
    emit(room, approve, 20, "receipt")
    receipt = room.replies[-1]
    assert receipt == {**REPLIES["add_receipt"], "receipt_ref": receipt["receipt_ref"]}
    committed = state(room)
    data = committed[1]
    assert not room.pending and len(data[TRAVEL]) == 1 and len(data[AUDIT]) == len(before[1][AUDIT]) + 1
    assert len(data[MESSAGES]) == 2 and {r[2] for r in data[MESSAGES]} == {"ref_a", "ref_approve_a"}
    room.send(approve, 21, expect="duplicate")
    assert state(room) == committed
    emit(room, approve, 22, "historical_receipt", cold=True)
    assert room.replies[-1] == {**receipt, "outcome": "historical_receipt"}
    assert len(room.sent) == 5 and state(room)[:2] == committed[:2]
    print(
        "PASS native delivery key -> stanza -> hook -> recorded origin; crossed/ambiguous/filtered refused, decline no write, approve once"
    )


def stale_and_delivery(room):
    old = emit(room, message("earlier", 0, REQUEST), 0, "summary")
    emit(room, direct("close", 1, DECLINE, old), 1, "declined")
    before = state(room)
    for i, fault in enumerate(("wrong-route", "same-id", "missing-id"), 2):
        result = room.send(message(f"fault{i}", i, NEXT), i, fault=fault)
        assert result["offered"] and not result["native"]["exact"]
        assert result["native"]["providerAccepted"] == (fault != "missing-id")
        assert not room.pending and state(room) == before
    new = emit(room, message("replacement", 5, NEXT), 5, "summary")
    for i, verb in enumerate((APPROVE, DECLINE), 6):
        stopped(room, direct(f"stale{i}", i, verb, old), i)
        stopped(room, message(f"unlinked{i}", i, verb), i)
    assert list(room.pending) == [room.handles[new]]
    emit(room, direct("fresh", 8, APPROVE, new), 8, "receipt")
    assert room.replies[-1]["change"]["start_inclusive"]["local_date"] == "2027-01-22"
    assert len(rows(room.adapter.db)[TRAVEL]) == 1
    print("PASS enqueue independent of acceptance, wrong route/duplicate/no ID refused; stale could not decide replacement")


def collision(room, *, lost=False):
    a = emit(room, message("a", 0, REQUEST), 0, "summary")
    before = state(room)
    result = room.send(message("b", 1, SECOND, sender=OTHER), 1, fault="collision-lost" if lost else "same-id")
    assert result["native"] == {"providerAccepted": not lost, "exact": False}
    if lost:
        assert result["direct"]["trialId"] == a and result["direct"]["attempts"] == 1
    for i, sender in enumerate((SENDER, OTHER, SENDER, OTHER), 2):
        verb = APPROVE if i < 4 else DECLINE
        assert not stopped(room, direct(f"collision{i}", i, verb, a, sender), i)["captured"]
    assert state(room) == before
    print("PASS conflicting outbound ID: neither sender can decide", "after lost ack" if lost else "")


def failed_direct(room, fault):
    before = state(room)
    room.clock_fault = fault
    result = room.send(message("failed_" + fault, 0, REQUEST), 0, fault=fault)
    trace = result["direct"]
    assert result["offered"] and not result["native"]["exact"] and not result["sends"]
    assert trace["attempts"] == 1 and trace["clock"] == (fault in {"no-clock", "late"})
    assert trace["projected"] == (fault in {"missing-route", "wrong-author", "altered", "padded-id", "no-clock", "late"}), fault
    assert not room.handles and not room.pending and not room.outbound
    for i, verb in enumerate((APPROVE, DECLINE), 1):
        trial = "unknown" if fault == "unknown" else trace["trialId"]
        reply = direct(f"try_{fault}_{i}", i, verb, trial)
        assert not stopped(room, reply, i)["captured"]
    assert state(room) == before


def direct_order(room):
    old = emit(room, message("order", 0, REQUEST), 0, "summary")
    before = state(room)
    for i, verb in enumerate((APPROVE, DECLINE)):
        stopped(room, direct(f"unordered{i}", 0, verb, old), i)
    assert state(room) == before and list(room.pending) == [room.handles[old]]
    for i, verb in enumerate((APPROVE, DECLINE)):
        stopped(room, direct(f"expired{i}", 900 + i, verb, old), 900 + i)
    assert not room.pending and state(room) == before


VARIANTS = (APPROVE, DECLINE, *ALIASES, "/travel@anchor approve", "/TRAVEL@ANCHOR decline")


def guard_cases(room, mode, old):
    before = state(room) if room.adapter else None
    linked_forms = VARIANTS
    for i, body in enumerate((*linked_forms, APPROVE, DECLINE), 10):
        event = direct(f"lost{i}", i, body, old) if i < 10 + len(linked_forms) else message(f"bare{i}", i, body)
        result = room.send(event, i, expect="guard", fault="throw" if mode == "throw" else None)
        assert result["injected"] == (mode == "throw")
    for i, body in enumerate((*BARE, "/traveler", "Please /travel approve"), 21):
        resolver(room, message(f"ordinary{i}", i, body), i, stops=False)
    resolver(room, message("other", 30, "Yes", group="ref_elsewhere"), 30, stops=False)
    assert state(room) == before if before else not room.sent and not room.replies
    print("PASS independent stop:", mode, "exact + aliases including mention; no resolver, command, offer or send; ordinary chat continued")


def lose_guard(room, old):
    # Startup already passed guard_cases. The recording resolver stops
    # after the installed command chain, even if it would continue.
    for index, phase in enumerate(("fault", "absent", "replaced"), 1):
        assert room.exchange({"guardPhase": phase}) == {"phase": phase}
        start = 40 * index
        for i, body in enumerate((*VARIANTS, APPROVE, DECLINE), start):
            event = direct(f"probe{i}", i, body, old) if i < start + len(VARIANTS) else message(f"bare{i}", i, body)
            result = resolver(room, event, i, stops=False)
            assert not result["guard"] and result["stopFault"] == (phase == "fault")
            assert result["peer"] == (phase == "replaced")
        for i, body in enumerate((*BARE, "/traveler", "Please /travel approve"), start + 12):
            result = resolver(room, message(f"plain{i}", i, body), i, stops=False)
            assert not result["guard"] and not result["stopFault"]
        resolver(room, message(f"other{index}", start + 20, "Yes", group="ref_elsewhere"), start + 20, stops=False)
        assert not room.sent and not room.replies
        print("GAP guard", phase, len(VARIANTS) + 2, "resolver entries and continuations, no bridge, offer or send")


def qualify(args):
    def installed(mode):
        return worker(command(args.openclaw, args.whatsapp, args.ssh, explicit=mode))

    with installed("routing-direct") as proc:
        print("Installed direct sendText -> controller -> web send API -> recording socket")
        for case in (overlapping, stale_and_delivery, collision, direct_order):
            with room_for(proc) as room:
                case(room)
        with room_for(proc) as room:
            collision(room, lost=True)
        for fault in (
            "wrong-route",
            "missing-route",
            "wrong-author",
            "altered",
            "padded-id",
            "unknown",
            "missing-id",
            "failed",
            "lost-ack",
            "no-clock",
            "late",
        ):
            with room_for(proc) as room:
                failed_direct(room, fault)
        print("PASS 11 negative handoffs, both decisions refused; no ordering proof or expired link refused")
        print("GAP plausible channel ID and destination with missing route, wrong author, altered text, padded ID or clock failure")
    with installed("routing") as proc:
        for case in (overlapping, stale_and_delivery, collision):
            with room_for(proc) as room:
                case(room)
        with room_for(proc) as room:
            old = emit(room, message("interrupted", 0, REQUEST), 0, "summary")
            room.replace_owner(through=None, routing_intact=False)
            assert not room.enabled and not room.pending
            for i, body in enumerate((APPROVE, DECLINE, *ALIASES), 1):
                stopped(room, direct(f"off{i}", i, body, old), i)
            guard_cases(room, "throw", old)
    for mode in ("routing-only", "routing-mismatch"):
        with installed(mode) as proc:
            room = RoutingRoom(proc, None)
            guard_cases(room, mode, old)
            if mode == "routing-only":
                lose_guard(room, old)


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
