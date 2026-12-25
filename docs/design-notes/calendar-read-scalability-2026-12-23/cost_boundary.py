"""SPINE-112: stock vs injected net-roster/repair on disposable WAL only.
No input paths. Real web_access command handlers, synthetic trusted caller.
"""

import sqlite3
from contextlib import closing, contextmanager, nullcontext
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

import cost_owned as co
import eligibility_lane as el
import eligibility_writer as ew
import roster_guard as rg
from cost_owned import ob
from durable_fence import ib, rm

from spine.commands import core, handle
from spine.commands.subject_timezone_admission import Admission
from spine.commands.subject_timezones import ManagementAccess
from spine.ledger import sqlite as ledger_sqlite
from spine.ledger.identity import read_ledger_instance_id
from spine.web import provisioning as p
from spine.web import timezone_provisioning as v4
from spine.web.ownership_package import packaged

CAP = "capacity_exceeded"


def packages():
    packaged()
    v4._documents()


def create(s="other", gid="fan"):
    return dict(operation="create", subject_id=s, group_id=gid, role="member", starts_at_utc=ob.LATER)


def revoke(i=1, rev="1"):
    return dict(operation="revoke", membership_id=f"fan{i:04}", expected_revision=rev, ends_at_utc=ob.T)


def role(i, r):
    return dict(operation="set", membership_id=f"fan{i:04}", expected_revision="1", role=r)


def roster(db, gid="fan"):
    rows = db.execute("SELECT subject_id,role FROM subject_memberships WHERE group_id=? AND status='active'", (gid,)).fetchall()
    assert len(rows) == len(dict(rows)) and sum(r[1] == "owner" for r in rows) == 1
    return dict(rows)


def facts(db):
    # Independent committed-state witness; outside all cost meters.
    return tuple(
        tuple(sorted(map(tuple, db.execute("SELECT * FROM " + table))))
        for table in (
            "subject_groups",
            "subject_memberships",
            "subject_membership_revisions",
            "adopted_access_groups",
            "ledger_access_state",
            "access_audit_log",
            "command_receipts",
            "web_operators",
            "ob_slot",
        )
    )


@contextmanager
def env(ref, n, *, stock=False, adopted=True, second=False, duplicate=False):
    with patch.object(ib, "indexed", nullcontext), ob.fixture(3, True) as x:
        ew.seed(x, n, 0)
        db = x.db
        with ob.tx(db, True):
            db.executemany(
                "INSERT INTO subjects VALUES(?,'person',?,'active',?,?)", [(f"new{i}", f"test{i}", ob.AT, ob.AT) for i in range(100)]
            )
            if adopted:
                db.execute("INSERT INTO adopted_access_groups VALUES('fan')")
            if second:
                ob.add_groups(db, [("alt", ob.AT, ob.AT, False, True)])
            if duplicate:
                db.execute("INSERT INTO subject_memberships VALUES('dup','fan','fan0001','member','active',?,NULL,1)", (ob.T,))
                ob.member_heads(db, ["dup"])
        co.start(x)
        ctx = replace(
            x.ctx,
            transport_metadata={"adapter": "cli"},
            subject_timezone_admission=Admission(read_ledger_instance_id(db), ManagementAccess("owner", trusted_operator=True)),
        )
        with nullcontext() if stock else co.managed(x, ref), closing(sqlite3.connect(x.path)) as second_db:
            second_db.row_factory = sqlite3.Row
            second_db.execute("PRAGMA query_only=ON")
            h = None if stock else rg.Combined(db)
            session = SimpleNamespace(x=x, db=db, r=second_db, ctx=ctx, h=h, version=1, credits=64, recover=False)
            yield session
            if h:
                ew.verify(second_db)


def request(t, ops):
    args = dict(
        contract_version=f"spine.trusted-web-provisioning.v{t.version}",
        ledger_id="test-ledger",
        expected_access_epoch=str(ob.epoch(t.x)),
        memberships=ops,
    )
    if t.version >= 3:
        args["realm_id"] = "local"
    return args


def run_command(t, body, *, write=False, error=None, ctx=None):
    before = facts(t.r)
    gate = rg.candidate(t.h, apply=body if write else None, recover=t.recover, credits=t.credits) if t.h else nullcontext()
    with gate, rm.meter(t.db) as count:
        try:
            result = handle("web_access.apply" if write else "web_access.plan", body, ctx or t.ctx)
        except el.Blocked:
            result = {"ok": False, "error": {"code": "lab_maintenance_required"}}
    t.steps = count[0]
    assert not t.db.in_transaction
    if not write or error or result.get("replayed"):
        assert facts(t.r) == before
    if t.h:
        ew.verify(t.r)
    actual = result.get("error", {}).get("code")
    assert actual == error and result["ok"] == (error is None), (t.version, error, actual, result.get("error"))
    return result


def plan(t, *ops, error=None, conflict=None):
    result = run_command(t, request(t, list(ops)), error=error)
    if not error:
        assert result["can_apply"] == (not conflict), result.get("conflicts")
        if conflict:
            assert conflict in {c["code"] for c in result["conflicts"]}, result
    return result


def body(proposal, cmd):
    return dict(
        contract_version=proposal["contract_version"],
        plan=proposal,
        command_id=cmd,
        expected_access_epoch=proposal["normalized_plan"]["expected_access_epoch"],
        actor_subject_id="owner",
        action_timestamp_utc=ob.T,
    )


def apply(t, req, error=None, ctx=None):
    before = ob.epoch(t.x)
    response = run_command(t, req, write=True, error=error, ctx=ctx)
    changed = bool(not error and response["changed"] and not response.get("replayed"))
    assert ob.epoch(t.x) == before + int(changed)
    return response


def actual(ref):
    for v in (1, 2, 3, 4):
        with env(ref, 100, stock=True) as t:
            t.version = v
            proposal = plan(t, create())
            cmd = body(proposal, "stock-grow")
            assert apply(t, cmd)["changed"] and len(roster(t.r)) == 101
            for op in (revoke(), role(2, "admin")):
                plan(t, op, error=CAP)
            # A committed pre-guard receipt must bypass replanning entirely.
            with rg.candidate(SimpleNamespace(db=t.db), apply=cmd, credits=0):
                assert apply(t, cmd)["replayed"]
                apply(t, {**cmd, "action_timestamp_utc": ob.LATER}, "command_id_unavailable")
            print("CURRENT", v, "100->101 success; revoke and role refused; replay OK")
    with env(ref, 100, stock=True) as t:
        proposal = plan(t, *(create(f"new{i}") for i in range(99)))
        assert len(proposal["references"]) == 100
        apply(t, body(proposal, "max-burst"))
        assert len(roster(t.r)) == 199
        plan(t, revoke(), error=CAP)
        print("CURRENT v1 100+99=199, 100 references, subsequent revoke refused")


def net(ref):
    with env(ref, 99, second=True) as t:
        # A stock-valid plan must be refused at apply as well as future planning.
        old = handle("web_access.plan", request(t, [create(), create("owner")]), t.ctx)
        assert old["can_apply"]
        for v in (1, 2, 3, 4):
            t.version = v
            plan(t, create(), create("owner"), error=CAP)
        t.version = 1
        apply(t, body(old, "net-guard"), CAP)
        stale = body(plan(t, role(2, "admin")), "stale")
        grow = body(plan(t, create()), "net-guard")
        apply(t, grow)
        assert len(roster(t.r)) == 100
        apply(t, stale, "access_changed")
        for v in (1, 2, 3, 4):
            t.version = v
            plan(t, create("owner"), error=CAP)
        # A reduction in a different group cannot fund growth in this one.
        plan(t, create("owner"), dict(operation="revoke", membership_id="alt-owner", expected_revision="1", ends_at_utc=ob.T), error=CAP)
        for op, code in [
            (role(0, "member"), "owner_required"),
            (role(1, "owner"), "owner_required"),
            (revoke(0), "owner_required"),
            (revoke(1, "2"), "stale_reference"),
            (create(), "duplicate_target"),
        ]:
            plan(t, op, conflict=code)
        plan(t, revoke(), role(1, "member"), conflict="duplicate_target")
        failed = plan(t, role(2, "admin"), revoke(0), conflict="owner_required")
        apply(t, body(failed, "batch"), "domain_conflict")
        # A temporary intermediate size of 101 is irrelevant. No partial apply.
        proposal = plan(t, create("owner"), revoke())
        assert proposal == plan(t, revoke(), create("owner"))
        swapped = body(proposal, "batch")
        apply(t, swapped)
        assert len(roster(t.r)) == 100 and "fan0001" not in roster(t.r)
        plan(t, role(1, "member"), conflict="invalid_state")
        assert apply(t, swapped)["replayed"]
        handoff = body(plan(t, role(0, "admin"), role(2, "owner")), "handoff")
        apply(t, handoff)
        assert roster(t.r)["fan0002"] == "owner"
        apply(t, body(plan(t, revoke(3)), "reduce"))
        assert len(roster(t.r)) == 99
        apply(t, body(plan(t, create("new1"), create("new0"), revoke(4)), "net-plus-one"))
        assert len(roster(t.r)) == 100
        # No privileged v4 via an absent operator, actor mismatch or stale plan.
        denied = replace(t.ctx, subject_timezone_admission=None)
        run_command(t, request(t, [revoke(5)]), error="access_denied", ctx=denied)
        req = body(plan(t, revoke(5)), "v4")
        apply(t, {**req, "actor_subject_id": "other"}, "identity_unavailable")
        apply(t, {**req, "plan": {**req["plan"], "plan_hash": "a" * 64}}, "domain_conflict")
        print("NET v1-4 growth refused, stale/actor/hash guards, 99->100, v4 exchange, handoff, revoke, mixed net growth, replay OK")


def repair(ref):
    # Explicitly separate hypothesis, never enabled for an ordinary request.
    with env(ref, 101) as t:
        plan(t, revoke(), error=CAP)
        t.recover = True
        for op in (revoke(0), revoke(1, "2"), role(1, "admin"), create()):
            plan(t, op, error=CAP)
        t.version = 4
        req = body(plan(t, revoke()), "repair")
        before = ew.state(t.r)

        def abort():
            assert ew.state(t.r) == before and not el.df.ready(t.db)
            raise el.df.Fault("after slots")

        with patch.object(t.h, "after", abort), ew.writer.expect(el.df.Fault):
            apply(t, req)
        assert ew.state(t.r) == before and not t.db.in_transaction
        apply(t, req)
        assert len(roster(t.r)) == 100 and "fan0001" not in roster(t.r)
        t.recover = False
        t.credits = 0
        assert apply(t, req)["replayed"]
        t.credits = 8
        apply(t, body(plan(t, revoke(2)), "ordinary"))
        assert len(roster(t.r)) == 99
        print("REDUCE v4 101->100 post-slot rollback, retry, receipt replay, normal 100->99 OK")
    for n, opts in [(100, {"duplicate": True}), (101, {"adopted": False})]:
        with env(ref, n, **opts) as t:
            t.recover = True
            plan(t, revoke(), error=CAP)
    for n in (102, 149, 150):
        with env(ref, n) as t:
            t.recover = True
            t.credits = 302
            ops = [revoke(i) for i in range(1, n - 99)]
            plan(t, *ops[:-1], error=CAP)
            if n == 150:
                plan(t, *ops, error=CAP)
                assert len(roster(t.r)) == 150
                continue
            proposal = plan(t, *ops)
            assert len(proposal["references"]) == 1 + 2 * len(ops)
            apply(t, body(proposal, "reduce"))
            assert len(roster(t.r)) == 100
            print("REDUCE", n, "->100 refs", len(proposal["references"]), "warm apply callbacks", t.steps)
    with env(ref, 100) as t:
        plan(t, *(revoke(i) for i in range(1, 51)), error=CAP)
    print("REDUCE refused owner, role, growth, stale revision, duplicate subject, unadopted, excess survivors and 50 revokes")


def first_adopt(ref):
    for v in (3, 4):
        with env(ref, 10, stock=True, adopted=False) as t:
            t.version = v
            apply(t, body(plan(t, role(1, "member")), "same-role"), "domain_conflict")
            assert not t.r.execute("SELECT 1 FROM adopted_access_groups WHERE group_id='fan'").fetchone()
            apply(t, body(plan(t, role(1, "admin")), "role-change"))
            print("CURRENT", v, "first adoption via unchanged role plan OK, apply domain_conflict; role change applied")


NOTICE = "lab_maintenance_required"


def bundle(ref):
    for n, second, ch, need in [(10, False, [80], 80), (5, True, [24, 45], 69)]:
        with env(ref, n, adopted=False, second=second) as t:
            t.version = 4
            ops = [role(1, "admin")]
            if second:
                ops.append(dict(operation="set", membership_id="alt-owner", role="admin", expected_revision="1"))
            t.credits = 64
            plan(t, *ops, error=NOTICE)
            t.credits = need
            proposal = plan(t, *ops)
            req = body(proposal, "adopt")
            assert t.h.history[-1] == ch
            before = ew.state(t.r)
            t.credits = need - 1
            plan(t, *ops, error=NOTICE)
            bad = {**req, "plan": {**proposal, "plan_hash": "a" * 64}}
            apply(t, bad, "domain_conflict")
            for _ in range(2):
                apply(t, req, NOTICE)
            assert ew.state(t.r) == before
            t.credits = need
            apply(t, req)
            assert t.h.history[-1] == ch and roster(t.r)["fan0001"] == "admin"
            if second:
                assert roster(t.r, "alt")["owner"] == "admin"
            t.credits = 0
            assert apply(t, req)["replayed"]
            t.credits = 8
            apply(t, body(plan(t, create()), "direct"))
            assert t.h.history[-1] == [8] and len(roster(t.r)) == n + 1
            print("POOL v4", ch, "one less refused plan/apply, unchanged on retry; exact fit, replay, direct edit 8")


def flip(t, db, h, credits, cmd):
    # Inject after actual request validation and replay, before domain DML.
    original = core._compatible_replay

    def gate(command, cid, semantic, ctx):
        receipt = original(command, cid, semantic, ctx)
        assert db._command_write and db.in_transaction and ctx.ledger is db
        if receipt is None:
            assert command == "subject_group.upsert" and semantic["group_id"] == "fan"
            h.reserve({"fan": (semantic["status"] == "active", [])}, credits)
        return receipt

    with patch.object(core, "_compatible_replay", gate):
        t.x.ok(ew.writer.upsert(SimpleNamespace(ctx=replace(t.ctx, ledger=db)), "fan", "inactive", cmd))


def cold(t, cat, n, credits, case):
    # Separate fresh file handle each time, not an OS cache flush.
    before = ew.state(t.r)
    marks = [0]
    ticks = 0

    def tick():
        nonlocal ticks
        ticks += 1
        return 0

    class Measured(ledger_sqlite.LedgerConnection):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.set_progress_handler(tick, 1)

    with patch.object(ledger_sqlite, "LedgerConnection", Measured):
        db = ledger_sqlite.connect(t.x.path)
    with closing(db):
        co.check(db, cat)
        h = rg.Combined(db)
        marks.append(ticks)
        refuse = case == "excess"
        with ew.writer.expect(el.Blocked) if refuse else nullcontext(), db.atomic_command(write=False):
            h.reserve({"fan": (False, [])}, credits)
            assert h.history[-1] == [4 + 6 * n]
        marks.append(ticks)

        def abort():
            assert not el.df.ready(db) and ew.state(t.r) == before
            raise el.df.Fault("after slots")

        if case == "abort":
            h.after = abort
        error = el.Blocked if refuse else el.df.Fault if case == "abort" else None
        # Even when plan refused, test independent direct apply refusal.
        with ew.writer.expect(error) if error else nullcontext():
            flip(t, db, h, credits, "disable")
        marks.append(ticks)
        assert not db.in_transaction
        if error:
            assert ew.state(t.r) == before
        else:
            assert h.history[-1] == [4 + 6 * n]
            assert t.r.execute("SELECT status FROM subject_groups WHERE group_id='fan'").fetchone()[0] == "inactive"
            saved = ew.state(t.r)
            attempts = len(h.history)
            flip(t, db, h, 0, "disable")
            assert len(h.history) == attempts and ew.state(t.r) == saved
        marks.append(ticks)
    marks.append(ticks)
    ew.verify(t.r)
    print("COLD", n, credits, case, *[b - a for a, b in zip(marks[:-1], marks[1:], strict=True)])


def status_cases(ref):
    print("COLD n credits case setup preview apply replay close (progress callbacks only)")
    for n in (10, 100, 1000):
        with env(ref, n) as t:
            need = 4 + 6 * n
            cold(t, ref[0], n, min(need - 1, 64), "excess")
            cold(t, ref[0], n, need, "abort")
            cold(t, ref[0], n, need, "commit")
    with env(ref, 10) as t:
        with t.db.atomic_command(write=False):
            t.h.reserve({"fan": (False, [])}, 64)
        apply(t, body(plan(t, create()), "join"))
        saved = ew.state(t.r)
        for _ in range(2):
            with ew.writer.expect(el.Blocked):
                flip(t, t.db, t.h, 64, "blocked")
            assert ew.state(t.r) == saved
        print("STATUS 10 fit then future join, 11 refused twice at apply; no change, ask for maintenance review")


def run(mode):
    with el.layout(), patch.object(p, "os", SimpleNamespace(environ={})):
        ref = co.reference()
        if mode == "boundary":
            actual(ref)
            net(ref)
            repair(ref)
            first_adopt(ref)
        else:
            bundle(ref)
            status_cases(ref)
