"""Opt-in installed module qualification; no real service, state or data.

python -m tests.qualify_openclaw_host_loss OC_ROOT WA_ROOT [--ssh HOST]
Requires the pinned packages on Linux, Node 22.22.0 and private disposable tmpfs.
"""

import argparse
import multiprocessing
import shlex
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from spine import timezones
from spine.ledger import connect
from spine.ledger.trusted_agent_travel_storage import verify_private_storage
from tests.qualify_openclaw_travel import ConnectedRoom, command, worker
from tests.test_openclaw_travel import REQUEST, message
from tests.test_subject_timezone_management import FIXTURES as ZONES
from tests.test_travel_host_qualification import OTHER, REPLIES
from tests.travel_operator import grant, operator_db
from tests.travel_storage_rehearsal import MESSAGES, TRAVEL, rows

# Only this namespace is writable by Node. The launcher owns no messages or
# host objects, just the temporary directory and the fixed probe source.
NATIVE = """
import os, subprocess, sys, tempfile
oc, wa, code = sys.argv[1:]
with tempfile.TemporaryDirectory(prefix="spine-travel-",dir="/dev/shm") as root:
    assert os.path.realpath(root) == root
    for phase in ("before","after"):
        subprocess.run(["/usr/bin/node","--permission","--allow-fs-read="+oc,"--allow-fs-read="+wa,
                        "--allow-fs-read="+root,"--allow-fs-write="+root,"--input-type=module",
                        "-e",code,oc,wa,phase], check=True,stdin=subprocess.DEVNULL,timeout=40,
                       env={"OPENCLAW_STATE_DIR":root,"OPENCLAW_CONFIG_PATH":root+"/absent.json",
                            "OPENCLAW_LOG_LEVEL":"silent","TMPDIR":root})
"""


def native_queue(oc, wa, ssh):
    transport = command(oc, wa, ssh)
    code = Path(__file__).with_name("openclaw_host_loss.mjs").read_text()
    process = ["env", "-i", "/usr/bin/python3", "-I", "-B", "-c", NATIVE, oc, wa, code]
    if ssh:
        process = [*transport[:-1], shlex.join(process)]
    result = subprocess.run(process, stdin=subprocess.DEVNULL, timeout=100)
    if result.returncode:
        raise RuntimeError("native journal probe failed")


def snapshot(db, committed):
    with db.atomic_command(write=False):
        verify_private_storage(db)
        state = rows(db)
        assert len(state[TRAVEL]) == int(committed)
        assert len(state[MESSAGES]) == 2 * int(committed)
        assert len(state["subject_timezone_periods"]) == int(committed)
        return state


def before_loss(proc, path, committed):
    # The only surviving artifact is the normal synthetic ledger. Do not
    # serialize a host, its observations, approval handles, proposals or clock.
    with closing(operator_db()) as seed, closing(connect(path)) as db:
        grant(seed)
        seed.backup(db)
        room = ConnectedRoom(proc, db)
        room.fresh = False  # genuinely new dispatcher; no dedupe reset
        initial = snapshot(db, False)
        with patch("tests.travel_openclaw.token_hex", return_value="a" * 24):
            room.send(message("request", 0, REQUEST), 0)
        assert list(room.handles) == ["ref_reply_" + "a" * 24]
        assert room.replies == [REPLIES["add_summary"]] and snapshot(db, False) == initial
        if committed:
            room.send(message("decision", 1, "Approve"), 1, fault="lost")
            assert not room.pending and len(room.sent) == 1
        else:
            assert len(room.pending) == 1
        persisted = snapshot(db, committed)
        changes = db.total_changes
        # A future rejection beyond a hypothetical 900s grace interval
        # changes the required upper bound, not even one row in the ledger.
        future = message("future", 1800, REQUEST)
        room.send(future, 2)
        assert room.owner.watermark == "2027-01-01T16:30:00Z"
        assert snapshot(db, committed) == persisted and db.total_changes == changes
        assert len(room.sent) == 1
        # No graceful transfer, recovery callback, or saved admission state.
    print("PASS before loss:", "commit without receipt ack" if committed else "summary only", "and non-durable future fence")


def after_loss(proc, path, committed):
    # Recreate only provider-like input, not any of the independent routing,
    # provenance, ordering or competing-prompt proofs used in the warm test.
    with closing(connect(path)) as db:
        db.execute("PRAGMA query_only=ON")
        initial = snapshot(db, committed)
        changes = db.total_changes
        with (
            patch("tests.travel_openclaw.start", side_effect=AssertionError),
            patch("tests.travel_openclaw.consume", side_effect=AssertionError),
        ):
            room = ConnectedRoom(proc, None)
            room.fresh = False
            assert not (room.observed or room.pending or room.handles or room.retired)

            def deliver(event, second, *, ordinary=False):
                result = room.send({"ctx": event["ctx"]}, second, expect="ordinary" if ordinary else "closed")
                assert not result["offered"]
                return result

            deliver(message("decision", 1, "Approve"), 3)
            deliver(message("request", 0, REQUEST), 4)
            # The wire reply ID is present. It is not a trusted handoff map.
            reply = deliver(message("native", 5, "Approve", ReplyToId="ref_reply_" + "a" * 24), 5)
            assert reply["nativeReply"] is True
            deliver(message("stale", 0, "Yes"), 6)
            deliver(message("competing", 7, "Yes", sender=OTHER), 7)
            deliver(message("fresh", 8, REQUEST), 8)
            deliver(message("answer", 9, "Approve"), 9)
            deliver(message("wrong_room", 10, "Approve", group="ref_elsewhere"), 10, ordinary=True)
            deliver(message("ordinary", 11, "Schedule lunch"), 11, ordinary=True)
            deliver(message("past_window", 915, REQUEST), 915)
            deliver(message("future", 1800, REQUEST), 1800)
            assert not room.enabled and room.owner is None and room.adapter is None
            assert not (room.observed or room.pending or room.sent or room.replies or room.handles)
        assert snapshot(db, committed) == initial and db.total_changes == changes
    print("PASS cold containment:", int(committed), "prior changes; no owner, pending authority, write or reply")


def phase(argv, path, committed, before):
    with patch.object(timezones, "TZPATH", (str(ZONES.parent / "2026e"),)), worker(argv) as proc:
        (before_loss if before else after_loss)(proc, path, committed)


def complete_loss(argv):
    # spawn (not fork): no inherited Python imports, SQLite handles, test
    # host or Node process. The controller carries paths and scenario only.
    spawn = multiprocessing.get_context("spawn")
    with tempfile.TemporaryDirectory(prefix="spine-host-loss-") as directory:
        for committed in (False, True):
            path = Path(directory) / ("committed.sqlite" if committed else "pending.sqlite")
            for before in (True, False):
                child = spawn.Process(target=phase, args=(argv, path, committed, before))
                child.start()
                child.join()
                if child.exitcode != 0:
                    raise RuntimeError("fresh-process probe failed")
                child.close()
    print("BLOCKED native recovery: independent upper bound and protected correlation not established")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("openclaw")
    parser.add_argument("whatsapp")
    parser.add_argument("--ssh")
    args = parser.parse_args()
    native_queue(args.openclaw, args.whatsapp, args.ssh)
    complete_loss(command(args.openclaw, args.whatsapp, args.ssh))
