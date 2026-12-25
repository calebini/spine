"""SPINE-112 family scope: disposable roster SQL and v4 writer controls only.

Run inside cost_gate's extended() inventory. All allowances below are
fixture cuts, never operating limits. The only substituted planner SQL is
the roster read, not individual reference lookups or bootstrap admission.
"""

import sqlite3
from contextlib import closing, contextmanager
from types import SimpleNamespace
from unittest.mock import patch

import cost_boundary as b
from cost_boundary import ob, rg

GROUPS = {"house": 4, "extended": 8, "team": 18, "fan": 100}
INDEX = "subject_memberships_group_status_idx"
PREFIX = f" FROM subject_memberships INDEXED BY {INDEX} WHERE group_id=? AND status='active' LIMIT 101"
WIDTH = "SELECT typeof(subject_id),octet_length(subject_id),typeof(role),octet_length(role)" + PREFIX
SLIM = "SELECT subject_id,role" + PREFIX


def diagnose(db, tag, group, size):
    """Meter only the three roster statements. No EXPLAIN/oracle charge in these samples."""
    out = []
    for sql in (rg.ROSTER, WIDTH, SLIM):
        args = (group,)
        (plan,) = [row[3] for row in db.execute("EXPLAIN QUERY PLAN " + sql, args)]
        if sql != rg.ROSTER:
            assert f"SEARCH subject_memberships USING INDEX {INDEX} (group_id=? AND status=?)" in plan, plan
            ops = [r[1] for r in db.execute("EXPLAIN " + sql, args)]
            assert ops.count("SeekGE") == ops.count("IdxGT") == ops.count("Next") == 1
            assert not {"Rewind", "Sort", "SorterOpen"}.intersection(ops)
        with b.rm.meter(db) as count:
            rows = db.execute(sql, args).fetchall()
        assert len(rows) == size
        out.append((plan.split()[0], count[0], rows))
    stock, width, slim = out
    expected = [(r["subject_id"], r["role"]) for r in stock[2]]
    assert sorted(expected) == sorted(map(tuple, slim[2]))
    total = sum(len(v.encode()) for row in expected for v in row)
    assert total == sum(r[1] + r[3] for r in width[2])
    print("FAMILY roster", tag, size, stock[0], stock[1], "prefix+narrow", width[1], slim[1], "bytes", total)
    return expected, total, (width[1], slim[1])


def standalone(ref):
    """Tiny real ANALYZE then ended-history stress, same table/index DDL.
    No FK graph or command here; local STAT4 is not the supported layout.
    """
    rows = [r for r in ref[0] if r[2] == "subject_memberships" and r[0] in ("table", "index") and r[3]]
    insert = "INSERT INTO subject_memberships VALUES(?,?,?,?,?,?,?,1)"
    with closing(sqlite3.connect(":memory:", cached_statements=0)) as db:
        db.row_factory = sqlite3.Row
        for *_, sql in sorted(rows, reverse=True):
            db.execute(sql)
        db.execute(insert, ("first", "g", "x", "member", "ended", ob.AT, ob.T))
        db.execute("ANALYZE")
        for size in (4, 8, 18, 100):
            db.execute("DELETE FROM subject_memberships WHERE group_id='g' AND membership_id!='first'")
            db.executemany(insert, [(f"h{i}", "g", f"s{i}", "member" if i else "owner", "active", ob.AT, None) for i in range(size)])
            base = diagnose(db, "tiny", "g", size)
            db.executemany(insert, [(f"z{i}", "g", f"p{i}", "member", "ended", ob.AT, ob.T) for i in range(1000)])
            assert diagnose(db, "stale", "g", size) == base


@contextmanager
def trial(ref, ended, stage):
    seed = b.ew.seed

    def populate(x, n, _):
        db = x.db
        if stage == "stale":
            db.execute("ANALYZE subject_memberships")
        seed(x, n - 1, ended)
        with ob.tx(db, True):
            db.execute("INSERT INTO subject_memberships VALUES('pending','fan','other','member','active',?,NULL,1)", (ob.LATER,))
            ob.member_heads(db, ["pending"])
            ob.add_groups(db, [(g, ob.AT, ob.AT, g != "legacy", True) for g in ("house", "extended", "team", "legacy")])
            rows = [(f"{g}-{i}", g, f"fan{i:04}", ob.AT) for g, count in GROUPS.items() if g != "fan" for i in range(count - 2)]
            db.executemany("INSERT INTO subject_memberships VALUES(?,?,?,'member','active',?,NULL,1)", rows)
            ob.member_heads(db, [r[0] for r in rows])
        # Refresh the unpublished fixture only. Once the writer is armed,
        # its authorizer correctly refuses ANALYZE on that connection.
        if stage == "fresh":
            db.execute("ANALYZE subject_memberships")

    with patch.object(b.ew, "seed", populate), b.env(ref, 100) as t:
        t.version = 4
        assert len(b.roster(t.r)) == 100
        yield t


@contextmanager
def project(t, room):
    """Guard bytes BEFORE materializing the two roster fields used by plan.
    Re-enter on locked apply. No cross-transaction cache or admission
    based on the off-meter diagnostic; room is a synthetic cut.
    """
    execute = t.db.execute
    calls = []

    def read(sql, *args, **kw):
        if sql != rg.ROSTER:
            return execute(sql, *args, **kw)
        assert t.db.in_transaction
        calls.append("locked" if t.db._command_write else "plan")
        used = 0
        with closing(execute(WIDTH, *args, **kw)) as cursor:
            for n, (st, size, rt, role) in enumerate(cursor, 1):
                if st != "text" or rt != "text" or not size or not role:
                    raise b.el.df.Fault("bad projection")
                used += size + role
                if n > 100 or used > room:
                    rg.refuse()
        with closing(execute(SLIM, *args, **kw)) as cursor:
            rows = cursor.fetchall()
        assert used == sum(len(v.encode()) for row in rows for v in row)
        calls.append("fetched")
        return SimpleNamespace(fetchall=lambda: rows)

    with patch.object(t.db, "execute", read):
        yield calls


def change(gid, i=0):
    return dict(operation="set", membership_id=f"{gid}-{i}", expected_revision="1", role="admin")


@contextmanager
def classify(t):
    """Only membership-only shapes; no real notice or group-status path.
    b.rg.candidate first handles conflicts, replay and matching plan hash.
    """
    intents = rg.intents
    visits = []

    def online(db, result, cid):
        assert db is t.db and db.in_transaction
        visits.append("locked" if db._command_write else "plan")
        changes = intents(db, result, cid)
        plan = result["normalized_plan"]
        assert not any(plan[k] for k in b.p.ARRAYS if k != "memberships")
        ops = plan["memberships"]
        if len(changes) != 1 or not db.execute(b.el.GROUP, (next(iter(changes)),)).fetchone()[1]:
            raise b.el.Blocked
        actions = sorted(op["operation"] for op in ops)
        if len(ops) == 1 or actions == ["create", "revoke"]:
            return changes
        if actions == ["set", "set"]:
            transfers = []
            for op in ops:
                old = db.execute("SELECT role FROM subject_memberships WHERE membership_id=?", (op["membership_id"],)).fetchone()
                transfers.append((old[0] == "owner", op["role"] == "owner"))
            if sorted(transfers) == [(False, True), (True, False)]:
                return changes
        raise b.el.Blocked

    with patch.object(rg, "intents", online):
        yield visits


def operations(t):
    with project(t, 4096), classify(t) as visits:
        swap = [b.create("new0"), b.revoke()]
        proposal = b.plan(t, *swap)
        assert proposal == b.plan(t, *reversed(swap))
        stale = b.body(b.plan(t, b.role(2, "admin")), "stale")
        b.plan(t, b.revoke(0), conflict="owner_required")
        b.plan(t, b.create("new0"), error=b.CAP)
        req = b.body(proposal, "swap")
        b.apply(t, req)
        assert len(b.roster(t.r)) == 100 and "new0" in b.roster(t.r)
        b.apply(t, stale, "access_changed")
        b.apply(t, b.body(b.plan(t, b.role(0, "admin"), b.role(2, "owner")), "handoff"))
        assert b.roster(t.r)["fan0002"] == "owner"
        assert visits == ["plan", "plan", "plan", "locked", "plan", "locked"]
    with project(t, 4096):
        for ops in (
            [dict(operation="set", membership_id="legacy-owner", expected_revision="1", role="member")],
            [change("team"), change("team", 1)],
            [change("team"), change("house")],
        ):
            # Simulate previously authorized plans. Locked classification
            # still refuses, leaving no applied change or blocked receipt.
            prior = b.body(b.plan(t, *ops), "blocked")
            with classify(t) as visits:
                b.plan(t, *ops, error=b.NOTICE)
                for _ in range(2):
                    b.apply(t, prior, b.NOTICE)
                assert visits == ["plan", "locked", "locked"]
        with classify(t) as visits:
            assert b.apply(t, req)["replayed"]
            b.apply(t, b.body(b.plan(t, b.revoke(3)), "remove"))
            assert visits == ["plan", "locked"]
        assert len(b.roster(t.r)) == 99 and "fan0003" not in b.roster(t.r)
    print("FAMILY pending 100/101, owner guard, swap, handoff, replay, stale, revoke and forced maintenance refusals OK")


def run():
    assert __debug__
    with b.el.layout():
        ref = b.co.reference()
        assert len(ref[0]) == 709
        standalone(ref)
        with closing(sqlite3.connect(":memory:")) as control:
            stat4 = control.execute("SELECT sqlite_compileoption_used('ENABLE_STAT4')").fetchone()[0]
        print("FAMILY WAL roster callbacks; STAT4 local proxy omits WAL ANALYZE:", stat4)
        compared = {}
        for ended in (0, 1000):
            for stage in ["plain"] if stat4 else ["stale", "fresh"]:
                with trial(ref, ended, stage) as t:
                    for g, size in GROUPS.items():
                        rows, need, pair = diagnose(t.db, f"WAL-{stage}-{ended}", g, size)
                        baseline = sorted(rows), need, pair
                        assert compared.setdefault((stage, g), baseline) == baseline
                        op = b.revoke() if g == "fan" else change(g)
                        oracle = b.plan(t, op)
                        with project(t, need) as calls:
                            assert oracle == b.plan(t, op)
                            assert calls == ["plan", "fetched"]
                        if g == "house":
                            with project(t, need - 1) as calls:
                                b.plan(t, op, error=b.CAP)
                                b.apply(t, b.body(oracle, "width"), b.CAP)
                                assert calls == ["plan", "locked"]
                    if ended:
                        operations(t)


if __name__ == "__main__":
    import cost_read_ready

    with patch.object(ob.ib, "G_CHECK", b.co.work.CHECK), cost_read_ready.extended():
        run()
