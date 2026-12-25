"""SPINE-112: isolate what the final-head guard does (and doesn't) bound.

Run only via the extended synthetic layout. Credits count submitted statements
and prefix witnesses, not CPU, locks, WAL, byte reservations or maintenance policy.
"""

import sqlite3
from contextlib import closing, contextmanager
from unittest.mock import patch

import cost_boundary as b
import cost_write_ready as locked
from cost_boundary import co, el, ew, ob


@contextmanager
def data(ref, n, *, width=7, pair=False):
    """Cold status change, or two first adoptions sharing the same subjects."""
    seed0 = ew.seed

    def seed(x, count, ended):
        assert count == n and ended == 0
        seed0(x, n - 1, ended)
        key = "z" * width
        with ob.tx(x.db, True):
            x.db.execute("INSERT INTO subjects VALUES(?,'person','wide','active',?,?)", (key, ob.AT, ob.AT))
            x.db.execute("INSERT INTO subject_memberships VALUES(?,'fan',?,'member','active',?,NULL,1)", (key, key, ob.LATER))
            ob.member_heads(x.db, [key])
            if pair:
                ob.add_groups(x.db, [("alt", ob.AT, ob.AT, False, True)])
                rows = [(f"alt{i:04}", f"fan{i:04}", ob.LATER) for i in range(n - 2)]
                x.db.executemany("INSERT INTO subject_memberships VALUES(?,'alt',?,'member','active',?,NULL,1)", rows)
                ob.member_heads(x.db, [mid for mid, _, _ in rows])

    with patch.object(ew, "seed", seed), b.env(ref, n, adopted=not pair) as t:
        assert len(b.roster(t.r)) == n
        if pair:
            assert len(b.roster(t.r, "alt")) == n
        yield t


def prefixes(db):
    """Recheck the two existing simple loop forms at the 100+1 witness."""
    for sql in (locked.PREFIX, el.ROSTER):
        args = ("fan", 101)
        program = list(db.execute("EXPLAIN " + sql, args))
        names = [row[1] for row in program]
        start, end = names.index("IdxGT"), names.index("Next")
        assert program[end][3] == start
        assert names.count("IdxGT") == names.count("SeekGE") == names.count("Next") == 1
        assert names[start - 1] == "SeekGE" and names[end - 2 : end] == ["ResultRow", "DecrJumpZero"]
        assert names[end + 1] == "Halt" and program[0][3] == end + 2 and program[-1][3] == 1
        assert set(names[start + 1 : end - 2]) <= {"DeferredSeek", "Column", "Function", "Cast"}
        assert set(names[1:start] + names[end + 2 : -1]) <= {
            "OpenRead",
            "String8",
            "Integer",
            "Variable",
            "IsNull",
            "Affinity",
            "Transaction",
            "MustBeInt",
            "IfNot",
            "SeekGE",
        }
        assert all(row[3] > row[0] for row in program if row[1] in ("IsNull", "IfNot", "SeekGE", "IdxGT", "DecrJumpZero"))
        per = end - start + 1
        fixed = len(names) - per + 1
        list(db.execute(sql, args))
        with b.rm.meter(db) as count:
            n = len(list(db.execute(sql, args)))
        assert n == 100
        print("FAN warm callbacks/exec-only bound/fixed/per", count[0], fixed + n * per, fixed, per)


def status(ref):
    sizes = []
    print("LOCKED case credits keyAllowance setup apply afterInterrupt WALbytes")
    for n, width in ((99, 7), (101, 7), (100, 7), (100, 8192)):
        with data(ref, n, width=width) as t, closing(sqlite3.connect(t.x.path, timeout=0)) as other:
            # One pending start is counted. Test a synthetic fit, not a budget recommendation.
            print("FAN active-status incl one pending, last ID width", n, width)
            credits = 7 + 7 * min(n, 100)
            total = 14 * (n - 1) + 2 * width
            if n > 100:
                # A legacy preimage can exceed the new planner capacity. Bound
                # even this prefix and stop; no repair, no status flip.
                b.plan(t, b.revoke(), error=b.CAP)
                locked.execute(t, other, ref[0], "rows", credits, total)
                continue
            if n == 100 and width == 7:
                prefixes(other)
                for case in ("busy", "interrupt-prefix", "interrupt-seal"):
                    locked.execute(t, other, ref[0], case, credits, total)
            locked.execute(t, other, ref[0], "rows", credits - 1, total)
            locked.execute(t, other, ref[0], "wide", credits, total - 1)
            result = locked.execute(t, other, ref[0], "commit", credits, total)
            if n == 100:
                sizes.append(result)
    assert sizes[1][1] > sizes[0][1]
    print("FAN 100 width 7/8192 apply WAL", *sizes)


def pooled(ref):
    with data(ref, 100, pair=True) as t:
        t.version = 4
        other = dict(operation="set", membership_id="alt-owner", role="admin", expected_revision="1")
        ops = [other, b.create("new0"), b.revoke()]
        # Each first adoption moves directory -> member: 4 + 6D + 7N.
        # D=1 role edit in alt; D=2 net swap in fan. Direct keys are
        # deliberately charged even when also visited by the prefix.
        pool = [710, 716]
        t.credits = sum(pool)
        b.plan(t, *ops[:-1], error=b.CAP)
        req = b.body(b.plan(t, *ops), "two-full-groups")
        results = [t.steps]
        assert t.h.history[-1] == pool
        t.credits -= 1
        b.plan(t, *ops, error=b.NOTICE)
        results.append(t.steps)
        b.apply(t, req, b.NOTICE)
        results.append(t.steps)
        assert t.h.history[-1] == pool[:1]
        t.credits += 1
        b.apply(t, req)
        results.append(t.steps)
        assert t.h.history[-1] == pool
        assert b.roster(t.r, "alt")["owner"] == "admin"
        fan = b.roster(t.r)
        assert len(fan) == 100 and "new0" in fan and "fan0001" not in fan
        t.credits = 0
        assert b.apply(t, req)["replayed"]
        results.append(t.steps)
        print("POOLED v4 credits", pool, "warm callbacks plan/refuse-plan/refuse-apply/apply/replay", *results)


def run():
    with el.layout():
        ref = co.reference()
        assert len(ref[0]) == 709
        status(ref)
        pooled(ref)
