"""Opt-in §7 test. Pass absolute OpenClaw and WhatsApp package roots, optionally --ssh HOST.

The probe loads the installed build with an isolated environment and no
write access. All identities, instructions, replies and ledger contents are
synthetic. Never a plugin install, listener, model invocation or message send.
"""

import argparse
import json
import shlex
import subprocess
from contextlib import closing, contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from select import select
from unittest.mock import patch

from spine import timezones
from spine.commands.trusted_agent_travel_host import TravelChoices
from spine.ledger import connect
from spine.ledger.trusted_agent_travel_storage import verify_private_storage
from tests.test_openclaw_travel import DETAILS, REQUEST, linked, message
from tests.test_subject_timezone_management import FIXTURES as ZONES
from tests.test_travel_host_qualification import ADMISSION, OTHER, REPLIES, ROUTE, START
from tests.test_trusted_agent_timezone_messages import origin
from tests.travel_bridge_vectors import exercise_travel_vectors
from tests.travel_openclaw import Room, interpret, render
from tests.travel_operator import grant, operator_db, revoke
from tests.travel_storage_rehearsal import AUDIT, MESSAGES, TRAVEL, rows


def command(oc, wa, ssh, *, command_only=False, explicit=None):
    here = Path(__file__).parent
    hook = "openclaw_travel_hook.mjs"
    if explicit is not None:
        if command_only or explicit not in (
            "syntax",
            "linked",
            "command",
            "absent",
            "routing",
            "routing-only",
            "routing-mismatch",
            "routing-direct",
        ):
            raise ValueError("unknown explicit protocol control")
        hook = "openclaw_travel_explicit.mjs"
    hook_source = (here / hook).read_text()
    if explicit and explicit.startswith("routing"):
        hook_source += "\n" + (here / "openclaw_travel_routing.mjs").read_text()
    if explicit == "routing-direct":
        hook_source += "\n" + (here / "openclaw_travel_direct.mjs").read_text()
    code = (
        (here / "openclaw_travel_connected.mjs")
        .read_text()
        .replace(
            'import { registerTravel } from "./openclaw_travel_hook.mjs";',
            hook_source,
        )
    )
    for root in (oc, wa):
        if not Path(root).is_absolute() or len(Path(root).parts) < 3 or ".." in Path(root).parts or "*" in root:
            raise ValueError("specify two exact absolute installed package roots")
    state = f"{oc}/.spine-probe-no-state"
    argv = [
        "env",
        "-i",
        "OPENCLAW_LOG_LEVEL=silent",
        f"OPENCLAW_STATE_DIR={state}",
        f"OPENCLAW_CONFIG_PATH={state}/probe.json",
        "/usr/bin/node",
        "--permission",
        f"--allow-fs-read={oc}",
        f"--allow-fs-read={wa}",
        "--input-type=module",
        "-e",
        code,
        oc,
        wa,
    ]
    if command_only:
        argv.append("--command-only")
    if explicit:
        argv.append("--explicit-" + explicit)
    if ssh:
        return [
            "ssh",
            "-T",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=8",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "UpdateHostKeys=no",
            "-o",
            "ClearAllForwardings=yes",
            "--",
            ssh,
            shlex.join(argv),
        ]
    return argv


class ConnectedRoom(Room):
    """Lockstep pipe: dispatch -> hook -> Spine -> recorder -> Spine -> hook -> dispatch."""

    def __init__(self, proc, db):
        super().__init__(db, ADMISSION)
        self.proc = proc
        self.fresh = True
        second = {**ADMISSION["requester"], "sender_ref": OTHER, "subject_id": "subject_jo"}
        self.selected = replace(self.selected, mappings=(*self.selected.mappings, second))

    def exchange(self, data):
        print(json.dumps(data), file=self.proc.stdin, flush=True)
        return read(self.proc)

    def handoff(self, route, response):
        assert self.locked and not self.adapter.db.in_transaction
        assert route == (*ROUTE[:2], self.selected.audience_ref)
        offer = {"route": list(route), "response": response, "at": self.at, "text": render(response)}
        if self.exchange({"offer": offer}) != offer:
            return None
        return super().handoff(route, response)

    def send(self, event, second, *, expect="claimed", fault=None, cold=False):
        self.at = (START + timedelta(seconds=second)).strftime("%Y-%m-%dT%H:%M:%SZ")
        result = self.exchange(dict(event, audience=self.selected.audience_ref, fault=fault, cold=cold or self.fresh))
        self.fresh = False
        return self.finish(event, result, expect)

    def finish(self, event, result, expect):
        turn = result.get("turn")
        if turn:
            result = self.exchange(self.receive(turn))
        label = (event["ctx"].get("MessageSid"), result)
        assert self.proc.poll() is None
        assert not self.locked
        if self.adapter is None:
            assert self.owner is None and not self.enabled and not result["offered"]
        else:
            assert not self.adapter.db.in_transaction
        assert result["allowed"] == (expect != "access"), label
        assert result["resolved"] == int(expect == "ordinary"), label
        assert result["hooks"] == int(turn is not None), label
        if expect == "claimed":
            assert turn and result["consumed"] and turn["eligible"] and result["exact"], label
            if turn["kind"] == "request":
                assert result["authorized"] and not result["control"], label
        elif expect == "reject":
            assert turn and not turn["eligible"] and not result["offered"], label
        elif expect == "stopped":
            # The explicit namespace may stop even when Spine has no turn.
            assert turn and result["intercepted"] and result["exact"] and not result["offered"], label
        elif expect == "guard":
            assert not turn and result["guard"] and not result["intercepted"], label
            assert not any(result[k] for k in ("offered", "commandCalls", "sends", "resolved", "reply", "continuation") if k in result), (
                label
            )
        elif expect == "closed":
            assert turn and result["consumed"] and result["exact"] and not result["offered"], label
            assert not turn["uncontested"] and not turn["otherPrompt"] and turn["replyHandle"] is None, label
            assert turn["sender"] == event["ctx"]["SenderId"] and turn["message"] == event["ctx"]["MessageSid"]
            assert turn["timestamp"] == event["ctx"]["Timestamp"]
        else:
            assert expect in ("ordinary", "access", "duplicate") and not result.get("consumed"), label
        return result


def read(proc):
    if not select([proc.stdout], [], [], 30)[0]:
        raise TimeoutError("isolated module process stalled")
    line = proc.stdout.readline()
    if not line:
        raise RuntimeError("isolated module process stopped")
    return json.loads(line)


@contextmanager
def room_for(proc):
    with closing(operator_db()) as db:
        grant(db)
        room = ConnectedRoom(proc, db)
        try:
            yield room
            with db.atomic_command(write=False):
                verify_private_storage(db)
        finally:
            room.owner.disable()


def round_trip(room):
    db = room.adapter.db
    start, changes = rows(db), db.total_changes
    request = message("origin", 0, REQUEST)
    approve = message("approval", 30, "Approve")
    room.send(request, 0)
    room.send(request, 1, expect="duplicate")
    room.send(message("wrong", 5, "Approve", sender=OTHER), 5)
    room.send(linked("wrong_link", 6, next(iter(room.handles)), sender=OTHER), 6)
    room.send(message("other_person", 6, "Yes", sender=OTHER), 6, expect="ordinary")
    room.send(message("other", 8, "Approve", group="ref_elsewhere"), 8, expect="ordinary")
    assert room.replies == [REPLIES["add_summary"]]
    assert room.transcript == [f"Add temporary timezone for {DETAILS} Approve or decline?"]
    assert db.total_changes == changes and rows(db) == start
    room.send(approve, 30)
    assert len(room.sent) == 2 and all(r.route == ROUTE for r in room.sent)
    receipt = room.replies[-1]
    ref = receipt["receipt_ref"]
    assert receipt == {**REPLIES["add_receipt"], "receipt_ref": ref}
    assert room.transcript[1] == f"Receipt {ref} (changed). Added for {DETAILS}"
    committed, changes = rows(db), db.total_changes
    assert len(committed[TRAVEL]) == 1 and len(committed[MESSAGES]) == 2
    assert len(committed[AUDIT]) == len(start[AUDIT]) + 1
    assert len(committed["subject_timezone_periods"]) == 1
    period = db.execute("SELECT subject_id,status,start_utc,end_utc FROM subject_timezone_periods").fetchone()
    assert tuple(period) == ("subject_lynn", "live", "2027-01-10T05:00:00Z", "2027-01-18T05:00:00Z")
    room.send(approve, 31, expect="duplicate")
    room.send(approve, 32, cold=True)
    room.send(request, 33, cold=True)
    assert room.replies[2:] == [{**receipt, "outcome": "historical_receipt"}] * 2
    room.send(message("approval", 30, "Approve", sender=OTHER), 34, cold=True)
    assert len(room.sent) == 4 and db.total_changes == changes and rows(db) == committed
    print("PASS exact summary + original approval: 1 period, 1 receipt, 1 audit, 2 claims; hot/cold retries")


def entry(room):
    db = room.adapter.db
    before = rows(db)
    with patch("tests.travel_openclaw.interpret", wraps=interpret) as choices:
        for i, body in enumerate(("Meeting at nine", "/traveler", "Approve", "Schedule a dentist appointment")):
            room.send(message(f"ordinary_{i}", i, body), i, expect="ordinary")
        room.send(message("chat", 4, REQUEST, group="ref_elsewhere"), 4, expect="ordinary")
        room.send(message("account", 5, REQUEST, AccountId="ref_other"), 5, expect="ordinary")
        room.send(message("unknown", 6, REQUEST, sender="ref_not_allowed"), 6, expect="access")
        room.send(message("alias", 7, REQUEST.replace("/travel", "/travel:")), 7, expect="reject")
        room.send(message("quote", 8, REQUEST, ReplyToId="ref_reply"), 8, expect="reject")
        for i, form in enumerate(("batch", "edit", "forward"), 9):
            room.send({**message(form, i, REQUEST), "original": False}, i, expect="reject")
        room.send(message("missing", 12, REQUEST, MessageSid=None), 12, expect="reject")
        choices.assert_not_called()
        for i, body in enumerate(("/travel", "/travel yes", REQUEST + "\nuntil Friday"), 13):
            room.send(message(f"unsupported_{i}", i, body), i)
        choices.assert_called_with(REQUEST.removeprefix("/travel ") + "\nuntil Friday")
        room.send(message("no_time", 16, REQUEST, Timestamp=None), 16, expect="reject")
    assert room.replies == [REPLIES["denied"]] * 3 and rows(db) == before
    print("PASS routing and command controls; ordinary messages reached the recording resolver")


def decisions(room):
    db = room.adapter.db
    before = rows(db)
    room.send(message("ask", 0, REQUEST), 0)
    room.send(message("same_time", 0, "Yes"), 1)
    room.send({**message("competing", 2, "Yes"), "uncontested": False}, 2)
    room.send(message("quoted", 3, "Approve", ReplyToId="ref_unknown"), 3, expect="reject")
    room.send(message("decline", 4, "Decline"), 4)
    room.send(message("late", 5, "Approve"), 5, expect="ordinary")
    assert room.replies == [REPLIES["add_summary"], REPLIES["declined"]]
    room.send(message("ask_again", 6, REQUEST), 6)
    # Seed a competing scheduling preview on the actual shared owner, not a second tool.
    preview = origin("ref_schedule")
    preview["origin"].update({**ADMISSION["observation"], "message_ref": "ref_schedule", "occurred_at_utc": room.now()})
    preview["requester"] = ADMISSION["requester"]
    preview["binding"].update(integration_ref=ROUTE[0], conversation_ref=ROUTE[1], binding_id="ref_schedule_binding")
    with room.owner.admit(preview, now=room.now, lookup=lambda key: None) as claim:
        claim.remember({"preview": True})
    room.send(message("ambiguous", 7, "Yes"), 7)
    assert room.replies[2:] == [REPLIES["add_summary"]] and rows(db) == before
    print("PASS decline, ordering, unlinked quote and competing scheduling preview")


def fallback(room):
    before = rows(room.adapter.db)
    room.send(message("failed_command", 0, REQUEST), 0, expect="ordinary", fault="throw")
    room.send(message("propose", 1, REQUEST), 1)
    room.send(message("failed_reply", 2, "Approve"), 2, expect="ordinary", fault="throw")
    assert room.replies == [REPLIES["add_summary"]] and rows(room.adapter.db) == before
    print("OPEN thrown hook reached default resolver for both command and approval; no write")


def ack_faults(room, fault):
    db = room.adapter.db
    before = rows(db)
    question = message("incomplete", 0, "/travel Lynn will be in Toronto. Update her timezone.")
    choices = TravelChoices("Lynn", {"kind": "add_period", "period": {"timezone": "America/Toronto"}})
    with patch.object(room, "interpreter", return_value=choices):
        assert room.send(question, 0, fault=fault)["offered"]
    room.send(message("answer", 1, "Dates: January 10 through 17, 2027."), 1)
    assert room.send(message("missing_ack", 2, REQUEST), 2, fault=fault)["offered"]
    room.send(message("failed_link", 3, "Approve"), 3)
    assert not room.sent and rows(db) == before
    # Let the unresolved prompts age out before the independent receipt
    # case. A missed receipt ack cannot reverse the committed write.
    request = message("confirmed", 910, REQUEST)
    approve = message("authorised", 911, "Approve")
    room.send(request, 910)
    assert room.send(approve, 911, fault=fault)["offered"]
    written = rows(db)
    assert len(written[TRAVEL]) == 1 and room.replies == [REPLIES["add_summary"]]
    room.send(approve, 912, cold=True)
    assert room.replies[-1]["outcome"] == "historical_receipt" and rows(db) == written
    print("PASS", fault, "ack for question, summary and committed receipt")


def authority(room, change, after_commit):
    db = room.adapter.db
    room.send(message("request", 0, REQUEST), 0)
    assert room.replies == [REPLIES["add_summary"]]
    transitioned = []

    def perturb():
        if after_commit and not db.execute(f"SELECT 1 FROM {TRAVEL}").fetchone():
            return
        room.after = None
        room.at = "2027-01-01T16:00:31Z" if after_commit else "2027-01-01T16:00:10Z"
        if change == "revoke":
            revoke(db, at=room.at)
        elif change == "mapping":
            first, second = room.selected.mappings
            room.selected = replace(room.selected, mappings=({**first, "mapping_generation": "8"}, second))
        else:
            assert change == "departure"
            with db:
                db.execute("UPDATE ledger_access_state SET access_epoch=11")
                db.execute(
                    """UPDATE subject_memberships SET status='ended',ends_at_utc=?,current_revision=3
                    WHERE membership_id='membership_lynn'""",
                    (room.at,),
                )
                db.execute("""INSERT INTO subject_membership_revisions
                    SELECT membership_id,current_revision,role,status,starts_at_utc,ends_at_utc,NULL,NULL,NULL,NULL
                    FROM subject_memberships WHERE membership_id='membership_lynn'""")
        transitioned.append(rows(db))

    if after_commit:
        room.after = perturb
    else:
        perturb()
    approve = message("approve", 30, "Approve")
    room.send(approve, 30)
    assert len(transitioned) == 1 and len(transitioned[0][TRAVEL]) == int(after_commit)
    room.send(approve, 32, cold=True)
    assert all(r == REPLIES["denied"] for r in room.replies[1:])
    assert rows(db) == transitioned[0]


def restart(room):
    db = room.adapter.db
    before = rows(db)
    pending = message("pending", 0, REQUEST)
    room.send(pending, 0)
    old = next(iter(room.handles))
    room.replace_owner(through=room.at)
    assert not room.pending
    # Without a replay to "prime" the new owner, a late answer to the
    # discarded prompt still stops at the bridge.
    room.send(message("delayed", 1, "Approve"), 1)
    room.send(pending, 2, cold=True)
    room.send(message("old", 3, "Approve"), 3)
    assert not room.pending and rows(db) == before and room.replies == [REPLIES["add_summary"]]
    request = message("retry", 4, REQUEST)
    room.send(request, 4)
    fresh = next(h for h in room.handles if h != old)
    room.send(message("ambiguous", 5, "Yes"), 5)
    room.send(linked("stale", 6, old), 6)
    room.send(linked("wrong_sender", 7, fresh, sender=OTHER), 7)
    room.send(linked("unrecognized", 8, "ref_not_a_summary"), 8)
    room.send({**message("unrelated", 9, "Yes"), "otherPrompt": True}, 9, expect="ordinary")
    assert len(room.pending) == 1 and rows(db) == before
    assert room.replies == [REPLIES["add_summary"]] * 2
    approval = linked("fresh", 10, fresh)
    room.send(approval, 10)
    committed = rows(db)
    assert len(committed[TRAVEL]) == 1 and len(committed[MESSAGES]) == 2
    receipt = room.replies[-1]
    assert receipt["outcome"] == "receipt" and not room.pending
    room.replace_owner(through=room.at)
    room.send(approval, 11, cold=True)
    assert room.replies[-1] == {**receipt, "outcome": "historical_receipt"} and rows(db) == committed
    print("PASS discarded prompt vetoed stale/bare decisions, fresh native link committed once")


def lost_receipt(room, replacement):
    db = room.adapter.db
    request = message("new", 0, REQUEST)
    approval = message("new_approval", 1, "Approve")
    room.send(request, 0)
    room.send(approval, 1, fault="lost")
    after = rows(db)
    assert len(after[TRAVEL]) == 1 and room.replies == [REPLIES["add_summary"]]
    room.replace_owner(through=room.at)
    room.proc = replacement  # Independent isolated dispatcher, no inherited hook cache.
    room.send(approval, 2, cold=True)
    historical = room.replies[-1]
    assert historical["outcome"] == "historical_receipt"
    room.send(message("new_approval", 1, "Approve", sender=OTHER), 3, cold=True)
    room.send(message("new_approval", 1, "Yes"), 4, cold=True)
    room.send(request, 5, cold=True)
    assert room.replies[1:] == [historical, historical] and rows(db) == after
    revoke(db, at="2027-01-01T16:00:06Z")
    revoked = rows(db)
    room.replace_owner(through="2027-01-01T16:00:06Z")
    room.send(approval, 7, cold=True)
    assert room.replies[-1] == REPLIES["denied"] and rows(db) == revoked
    print("PASS lost receipt: original bare approval and command recovered the same result, no fallback or rewrite")


def no_handoff(room):
    # This source predates ingress and never had an acknowledged prompt.
    # Unlike a retired prompt it cannot compete with the new request.
    room.replace_owner(through=START.strftime("%Y-%m-%dT%H:%M:%SZ"))
    room.send(message("unresolved", 0, REQUEST), 1)
    assert not room.retired and not room.pending and not room.sent
    room.send(message("fresh", 2, REQUEST), 2)
    approval = message("bare", 3, "Approve")
    room.send(approval, 3)
    db = room.adapter.db
    after = rows(db)
    assert len(after[TRAVEL]) == 1 and len(room.sent) == 2
    room.replace_owner(through=room.at)
    room.send(approval, 902, cold=True)
    assert len(room.sent) == 2 and rows(db) == after
    print("PASS no phantom from pre-bound replay; fresh plain approval once; origin expiry withheld replay")


def unproven_recovery(room):
    db = room.adapter.db
    room.send(message("unknown", 0, REQUEST), 0)
    before = rows(db)
    room.replace_owner(through=None)
    room.send(message("unbounded", 1, "Approve"), 1)
    room.replace_owner(through=room.at, routing_intact=False)
    room.send(message("no_routing", 2, "Approve"), 2)
    room.send(message("still_closed", 3, REQUEST), 3)
    room.send(message("elsewhere", 4, "Approve", group="ref_elsewhere"), 4, expect="ordinary")
    room.send({**message("nontravel", 5, "Yes"), "otherPrompt": True}, 5, expect="ordinary")
    assert not room.enabled and not room.pending and len(room.sent) == 1 and rows(db) == before
    print("PASS missing bound or routing proof kept travel closed; unrelated traffic passed through")


def two_dispatchers(room, other):
    """Two independent dispatch processes in flight; serialize at one test owner."""
    db = room.adapter.db
    room.send(message("race_origin", 0, REQUEST), 0)
    approval = message("race_approval", 1, "Approve")
    room.at = "2027-01-01T16:00:01Z"
    workers = (room.proc, other)
    for proc in workers:
        print(json.dumps(dict(approval, audience=room.selected.audience_ref)), file=proc.stdin, flush=True)
    # Both real hooks must be awaiting Spine before either may commit.
    waiting = [read(proc) for proc in workers]
    assert waiting[0] == waiting[1] and waiting[0]["turn"]["kind"] == "approve"
    for proc, response in zip(workers, waiting, strict=True):
        with patch.object(room, "proc", proc):
            room.finish(approval, response, "claimed")
    assert [r["outcome"] for r in room.replies] == ["summary", "receipt", "historical_receipt"]
    assert room.replies[-1]["receipt_ref"] == room.replies[-2]["receipt_ref"]
    assert len(rows(db)[TRAVEL]) == 1 and len(rows(db)[MESSAGES]) == 2
    print("PASS two simultaneous dispatchers, one shared test owner, one write and one historical result")


def restore(room):
    db = room.adapter.db
    request = message("lost_origin", 0, REQUEST)
    approve = message("lost_approval", 1, "Approve")
    with closing(connect()) as earlier:
        db.backup(earlier)
        room.send(request, 0)
        room.send(approve, 1)
        assert len(rows(db)[TRAVEL]) == 1
        room.owner.disable()
        room.send(message("disabled", 2, REQUEST), 2)
        assert len(room.sent) == 2
        # Both the new epoch and the upper bound are test-supplied. Neither
        # can be reconstructed from the older ledger or volatile dedupe.
        with earlier:
            earlier.execute("UPDATE ledger_access_state SET recovery_epoch=3")
        before = rows(earlier)
        room.replace_owner(through=room.at, db=earlier)
        room.selected = replace(room.selected, binding={**room.selected.binding, "recovery_epoch": "3", "generation": "4"})
        room.send(request, 3, cold=True)
        room.send(approve, 4, cold=True)
        assert len(room.sent) == 2 and rows(earlier) == before and not before[TRAVEL]
        room.owner.disable()
        print("PASS disabled owner and older disposable snapshot with simulated recovery epoch and bound")


def two_senders(room, command_only):
    """One overlapping pair. Interrupt B before consent; compare the same late turns."""
    db = room.adapter.db
    before, changes = rows(db), db.total_changes
    other = "/travel Caleb will be in Toronto January 20 through 21, 2027. Update his timezone."
    room.send(message("a", 0, REQUEST), 0)
    room.send(message("b", 1, other, sender=OTHER), 1)
    expected = deepcopy(REPLIES["add_summary"])
    expected["change"]["person"] = "Caleb"
    expected["change"]["start_inclusive"]["local_date"] = "2027-01-20"
    expected["change"]["end_exclusive"]["local_date"] = "2027-01-22"
    assert room.replies == [REPLIES["add_summary"], expected]
    assert room.transcript == [
        f"Add temporary timezone for {DETAILS} Approve or decline?",
        "Add temporary timezone for Caleb: America/Toronto, 2027-01-20 00:00 inclusive "
        "until 2027-01-22 00:00 exclusive. Approve or decline?",
    ]
    a, b = room.handles
    assert room.handles == {a: (*ROUTE[:2], "ref_a"), b: (*ROUTE[:2], "ref_b")}
    assert all(ack.route == ROUTE for ack in room.sent)
    for second, event in enumerate(
        (
            linked("cross_a", 2, b),
            linked("cross_b", 3, a, sender=OTHER),
            {**message("uncertain", 4, "Yes", sender=OTHER), "uncontested": False},
        ),
        2,
    ):
        response = room.send(event, second)
        assert not response["offered"] and not response["resolved"]
        if "replyHandle" in event:
            assert response["nativeReply"]
    assert len(room.pending) == 2 and len(room.sent) == 2
    assert rows(db) == before and db.total_changes == changes

    # A confirms the older summary. B remains pending, not silently selected.
    approval = linked("approve_a", 5, a)
    assert room.send(approval, 5)["nativeReply"]
    receipt = room.replies[-1]
    assert receipt == {**REPLIES["add_receipt"], "receipt_ref": receipt["receipt_ref"]}
    assert list(room.pending) == [room.handles[b]]
    committed, changes = rows(db), db.total_changes
    assert len(committed[TRAVEL]) == 1 and len(committed[AUDIT]) == len(before[AUDIT]) + 1
    assert {row[2] for row in committed[MESSAGES]} == {"ref_a", "ref_approve_a"}
    assert [tuple(r) for r in db.execute("SELECT subject_id,start_utc,end_utc FROM subject_timezone_periods")] == [
        ("subject_lynn", "2027-01-10T05:00:00Z", "2027-01-18T05:00:00Z")
    ]
    room.send(approval, 6, expect="duplicate")
    assert len(room.sent) == 3
    room.send(approval, 7, cold=True)  # bypass volatile dedupe, not the Spine claim
    assert room.replies[3:] == [{**receipt, "outcome": "historical_receipt"}]
    assert all(ack.route == ROUTE for ack in room.sent)
    assert rows(db) == committed and db.total_changes == changes
    print("PASS distinct same-room summaries, crossed links and contested yes refused, older A applied once on repeat")

    room.replace_owner(through=None)  # lose admission, no automatic recovery
    assert not room.enabled and not room.pending
    late = (
        message("late", 9, "Approve", sender=OTHER),
        message("quoted", 10, "Approve", sender=OTHER, ReplyToId=b),
        message("unrelated_yes", 11, "Yes", sender=OTHER),
    )

    # No host-supplied classification or reply mapping after interruption.
    # The third turn is a negative control: a yes to an unrelated question.
    def observe(target, *, guarded):
        for index, event in enumerate(late, 9):
            result = target.send({"ctx": event["ctx"]}, index, expect="closed" if guarded else "ordinary")
            assert not result["offered"] and not result["sends"]
            assert result["hooks"] == int(guarded) and result["resolved"] == int(not guarded)
            if guarded and index == 10:
                assert result["nativeReply"]
        other_chat = message("elsewhere", 12, "Yes", sender=OTHER, group="ref_elsewhere")
        control = target.send({"ctx": other_chat["ctx"]}, 12, expect="ordinary")
        assert not control["hooks"] and not control["offered"] and not control["sends"]
        assert db.total_changes == changes and rows(db) == committed
        assert len(room.sent) == len(room.replies) == 4

    observe(room, guarded=True)
    print("GAP guard retained: 0 late fallbacks, but unrelated same-room yes also intercepted")
    with worker(command_only) as proc:
        isolated = ConnectedRoom(proc, None)
        isolated.fresh = False
        observe(isolated, guarded=False)
        assert not isolated.replies and not isolated.sent
    print("GAP command only: bare and reply-ID approvals reached recording resolver; no new write, disclosure or send")


def qualify(proc):
    with room_for(proc) as room:
        round_trip(room)
    with room_for(proc) as room:
        exercise_travel_vectors(room, room.send, message, audience_drift=True)
        print("PASS clarification, amendment, add/correct/withdraw and selector privacy")
    for case in (entry, decisions, fallback, restart, no_handoff, unproven_recovery, restore):
        with room_for(proc) as room:
            case(room)
    for fault in ("queued", "lost", "altered", "misrouted"):
        with room_for(proc) as room:
            ack_faults(room, fault)
    for change in ("revoke", "mapping", "departure"):
        for after_commit in (False, True):
            with room_for(proc) as room:
                authority(room, change, after_commit)
        print("PASS", change, "before approval and before receipt, including replay")


@contextmanager
def worker(argv):
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
        try:
            print("Pinned installed modules ready", read(child)["ready"])
            yield child
        finally:
            child.stdin.close()
            try:
                child.wait(timeout=6)
            except subprocess.TimeoutExpired:
                child.kill()
                raise
        if child.returncode:
            raise RuntimeError("isolated module process failed")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("openclaw")
    parser.add_argument("whatsapp")
    parser.add_argument("--ssh")
    parser.add_argument("--two-senders", action="store_true", help="Only the overlap and interruption control")
    args = parser.parse_args()
    argv = command(args.openclaw, args.whatsapp, args.ssh)
    with patch.object(timezones, "TZPATH", (str(ZONES.parent / "2026e"),)), worker(argv) as first:
        if args.two_senders:
            with room_for(first) as fixture:
                two_senders(fixture, command(args.openclaw, args.whatsapp, args.ssh, command_only=True))
        else:
            qualify(first)
            with worker(argv) as second:
                with room_for(first) as fixture:
                    lost_receipt(fixture, second)
                with room_for(first) as fixture:
                    two_dispatchers(fixture, second)
