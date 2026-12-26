"""SPINE-114 §8: disposable, single-run, no-tools travel rehearsal. No live target."""

import subprocess
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from spine import timezones
from spine.ledger.trusted_agent_travel_storage import verify_private_storage
from tests.qualify_openclaw_explicit import APPROVE, ASK, DECLINE, NEXT, SECOND, explicit_text, state
from tests.qualify_openclaw_routing import RoutingRoom, direct
from tests.qualify_openclaw_travel import worker
from tests.test_openclaw_travel import DETAILS, NODE, REQUEST, message
from tests.test_subject_timezone_management import FIXTURES as ZONES
from tests.test_travel_host_qualification import OTHER, ROUTE, SENDER
from tests.travel_operator import grant, operator_db, revoke
from tests.travel_storage_rehearsal import AUDIT, MESSAGES, TRAVEL, rows


def driver():
    lab = Path(__file__).with_name("openclaw_travel_pilot_lab.mjs")
    return lab.read_text().replace(
        'import {registerPilot} from "./openclaw_travel_pilot.mjs";',
        lab.with_name("openclaw_travel_pilot.mjs").read_text(),
    )


def pilot_command():
    return ["env", "-i", NODE, "--permission", "--input-type=module", "-e", driver()]


def permission_support():
    if not NODE:
        return False
    probe = """
    for (const key of ["fs.read","fs.write","child","worker","net","addons","ffi"])
      if (process.permission.has(key) !== false) process.exit(1);
    """
    return subprocess.run([NODE, "--permission", "-e", probe], env={}, capture_output=True, timeout=5).returncode == 0


def ordinary_sink(body):
    # Separate local process; no inherited private pipe, ledger, credentials
    # or callbacks. Exercise real permission failures, not an LLM instruction.
    probe = """
    import assert from "node:assert/strict";
    import {readFileSync} from "node:fs";
    for (const resource of ["fs.read","fs.write","child","worker","net","addons","ffi"])
      assert.equal(process.permission.has(resource),false);
    assert.throws(()=>readFileSync(process.argv[1]),{code:"ERR_ACCESS_DENIED"});
    assert.ok(readFileSync(0,"utf8").length);
    console.log("inert");
    """
    child = subprocess.run(
        [NODE, "--permission", "--input-type=module", "-e", probe, __file__],
        env={},
        input=body,
        capture_output=True,
        text=True,
        timeout=5,
        close_fds=True,
    )
    assert child.returncode == 0 and child.stdout == "inert\n" and not child.stderr


class PilotRoom(RoutingRoom):
    def finish(self, event, result, expect):
        if "turn" in result:
            result = self.exchange(self.receive(result["turn"]))
        assert not self.locked and not self.adapter.db.in_transaction
        if not result["enabled"] and self.enabled:
            self.replace_owner(through=None, routing_intact=False)
        assert result["resolved"] == int(expect == "ordinary")
        if result["resolved"]:
            assert not result["hooks"] and not result["offered"] and not result["attempts"]
            ordinary_sink(event["ctx"]["RawBody"])
        return result


class PilotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not permission_support():
            raise unittest.SkipTest("local Node must support filesystem, network and child-process denials")

    def setUp(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(ZONES.parent / "2026e"),)))
        self.enterContext(patch("tests.qualify_openclaw_travel.render", explicit_text))
        self.enterContext(patch("tests.travel_openclaw.render", explicit_text))
        self.db = self.enterContext(closing(operator_db()))
        assert self.db.execute("PRAGMA database_list").fetchone()[2] == ""
        grant(self.db)  # existing synthetic operator fixture only
        proc = self.enterContext(worker(pilot_command()))
        self.room = PilotRoom(proc, self.db)
        self.addCleanup(self.room.owner.disable)
        self.before = state(self.room)

    def tearDown(self):
        with self.db.atomic_command(write=False):
            verify_private_storage(self.db)

    def summary(self, name, second, body=REQUEST, sender=SENDER):
        result = self.room.send(message(name, second, body, sender=sender), second)
        self.assertEqual(result["attempts"], 1)
        self.assertEqual(self.room.replies[-1]["outcome"], "summary")
        self.assertEqual(self.room.sent[-1].route, ROUTE)
        return self.room.outbound

    def refuse(self, event, second, *, ordinary=False):
        before = state(self.room)
        result = self.room.send(event, second, expect="ordinary" if ordinary else "claimed")
        self.assertFalse(result["attempts"])
        self.assertEqual(state(self.room), before)

    def test_exact_two_sender_round_trip(self):
        a = self.summary("a", 0)
        b = self.summary("b", 1, SECOND, OTHER)
        self.assertNotEqual(a, b)
        self.assertEqual(self.room.transcript[0], f"Add temporary timezone for {DETAILS} {ASK}")
        self.assertEqual(state(self.room)[:2], self.before[:2])
        self.refuse(direct("x", 2, APPROVE, a, OTHER), 2)
        self.refuse(direct("y", 3, DECLINE, b), 3)
        self.refuse(message("bare", 4, APPROVE), 4)
        self.refuse(message("plain", 5, "Yes", ReplyToId=a), 5, ordinary=True)
        self.refuse(message("room", 6, APPROVE, group="ref_elsewhere", ReplyToId=a), 6, ordinary=True)
        self.refuse({**direct("amb", 7, APPROVE, a), "uncontested": False}, 7)
        self.refuse(direct("unknown", 8, APPROVE, "key_unknown"), 8)
        decline = direct("no", 9, DECLINE, b, OTHER)
        self.room.send(decline, 9)
        self.assertEqual(self.room.replies[-1]["outcome"], "declined")
        self.refuse(decline, 10)
        self.refuse(direct("late", 11, APPROVE, b, OTHER), 11)
        self.assertEqual(state(self.room)[:2], self.before[:2])
        approve = direct("yes", 12, APPROVE, a)
        self.room.send(approve, 12)
        receipt = self.room.replies[-1]
        self.assertEqual(receipt["outcome"], "receipt")
        before = state(self.room)
        self.room.send(approve, 13)
        self.assertEqual(self.room.replies[-1], {**receipt, "outcome": "historical_receipt"})
        self.assertEqual(state(self.room)[:2], before[:2])
        data = rows(self.db)
        self.assertEqual((len(data[TRAVEL]), len(data[AUDIT]) - len(self.before[1][AUDIT]), len(data[MESSAGES])), (1, 1, 2))
        self.assertEqual(
            [tuple(r) for r in self.db.execute("SELECT start_utc,end_utc FROM subject_timezone_periods")],
            [("2027-01-10T05:00:00Z", "2027-01-18T05:00:00Z")],
        )

    def test_exact_link_never_selects_replacement(self):
        old = self.summary("old", 0)
        self.room.send(direct("close", 1, DECLINE, old), 1)
        fresh = self.summary("new", 2, NEXT)
        for i, verb in enumerate((APPROVE, DECLINE), 3):
            self.refuse(direct(f"late{i}", i, verb, old), i)
            self.refuse(message(f"guess{i}", i, verb), i)
        self.assertEqual(list(self.room.pending), [self.room.handles[fresh]])
        self.room.send(direct("right", 5, APPROVE, fresh), 5)
        self.assertEqual(self.room.replies[-1]["change"]["start_inclusive"]["local_date"], "2027-01-22")
        self.assertEqual(len(rows(self.db)[TRAVEL]), 1)

    def test_authority_is_rechecked(self):
        self.refuse(message("stranger", 0, REQUEST, sender="ref_unmapped"), 0)
        self.refuse(message("no_auth", 1, REQUEST, CommandAuthorized=False), 1)
        self.refuse({**message("copy", 2, REQUEST), "original": False}, 2)
        a = self.summary("a", 3)
        revoke(self.db)
        before = state(self.room)
        self.room.send(direct("after_revoke", 70, APPROVE, a), 70)
        self.assertEqual(state(self.room)[:2], before[:2])
        self.assertFalse(rows(self.db)[TRAVEL])

    def test_expired_or_ambiguous_decision(self):
        a = self.summary("a", 0)
        self.refuse(direct("tied", 0, APPROVE, a), 0)
        self.refuse(direct("alias", 1, "/travel@anchor approve", a), 1)
        self.refuse(direct("expired", 900, APPROVE, a), 900)
        self.assertFalse(self.room.pending)

    def test_conflicting_key_fences_both_senders(self):
        key = self.summary("a", 0)
        self.room.send(message("b", 1, SECOND, sender=OTHER), 1, fault="collision")
        self.assertFalse(self.room.enabled or self.room.pending)
        for i, sender in enumerate((SENDER, OTHER), 2):
            self.refuse(direct(f"collision{i}", i, APPROVE, key, sender), i)
        self.assertEqual(state(self.room)[:2], self.before[:2])

    def test_changed_visible_quote_cannot_confirm(self):
        # A plausible send result does not prove which text was delivered.
        self.room.send(message("a", 0, REQUEST), 0, fault="changed")
        key = self.room.outbound
        self.assertIsNotNone(key)
        for i, verb in enumerate((APPROVE, DECLINE), 1):
            self.refuse(direct(f"changed{i}", i, verb, key), i)
        self.assertFalse(rows(self.db)[TRAVEL])

    def test_missing_hook_falls_back_without_authority(self):
        self.check_fault("missing")

    def test_fault_falls_back_without_authority(self):
        self.check_fault("throw")

    def check_fault(self, fault):
        a = self.summary("before", 0)
        result = self.room.send(direct("lost", 1, APPROVE, a), 1, expect="ordinary", fault=fault)
        self.assertEqual(result.get("failure", False), fault == "throw")
        self.assertFalse(self.room.enabled or self.room.pending)
        self.refuse(direct("later", 2, APPROVE, a), 2)
        self.assertEqual(state(self.room)[:2], self.before[:2])

    def test_unknown_handoff_closes_owner(self):
        self.room.send(message("a", 0, REQUEST), 0, fault="unknown")
        self.assertFalse(self.room.enabled or self.room.pending)
        self.refuse(direct("guess", 1, APPROVE, "key1"), 1)
        self.assertEqual(state(self.room), self.before)

    def test_misrouted_key_closes_owner(self):
        self.room.send(message("a", 0, REQUEST), 0, fault="wrong-room")
        self.assertFalse(self.room.enabled or self.room.pending)
        self.refuse(direct("guess", 1, APPROVE, "key1"), 1)
        self.assertEqual(state(self.room), self.before)

    def test_receipt_loss_does_not_authorize_reexecution(self):
        a = self.summary("a", 0)
        decision = direct("approved", 1, APPROVE, a)
        self.room.send(decision, 1, fault="transport")
        self.assertFalse(self.room.enabled or self.room.pending)
        self.assertEqual(len(rows(self.db)[TRAVEL]), 1)
        self.assertEqual(len(self.room.sent), 1)
        self.refuse(decision, 2)
        self.refuse(direct("replacement", 3, APPROVE, a), 3)
