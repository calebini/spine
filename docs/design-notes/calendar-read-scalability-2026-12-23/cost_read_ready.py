"""SPINE-112 synthetic paired replay only; v1 test HTTP + lab readers, never production."""

import sqlite3
from contextlib import closing, contextmanager
from itertools import product
from unittest.mock import patch

import cost_owned as co
import eligibility_lane as el
from cost_gate import execute, ob, work

from spine.web.read_contracts import read_error

IDX = "ready_pairs"
DDL = f"CREATE INDEX {IDX} ON subject_memberships(group_id,status,subject_id,starts_at_utc)"
PREFIX = f"""FROM subject_memberships INDEXED BY {IDX}
 WHERE group_id=? AND status='active' AND subject_id=? AND starts_at_utc"""
LIVE = "SELECT * " + PREFIX + "<=? LIMIT 2"
NEXT = "SELECT starts_at_utc " + PREFIX + ">? ORDER BY starts_at_utc LIMIT 1"


@contextmanager
def extended():
    # All three readiness runs, including the two writer trials, use this inventory.
    base = el.build

    def extend(x, *, mixed=False):
        with ob.tx(x.db):
            x.db.execute(DDL)
        base(x, mixed=mixed)

    with patch.object(el, "build", extend):
        yield


def shared(directory, targets, *, debit_current=False, lookup=None):
    """Fixed pair seeks; retain the exact D-02 current witness and future set."""
    b, db, now = directory.budget, directory.db, directory.now
    assert b.phase == "optional"
    b.phase = "core"
    t = b.steps["core"]
    try:
        extra, when = ob.ib.membership(db, ("directory", directory.subject), now, b)
        b.charge_proof(len(extra))
        members = b.caller.member_rows | extra
        assert len(members) == len(extra) + len(b.caller.member_rows)
        future = ob.ib.earliest(when, b.caller.member_start)
        if future:
            directory.transitions.add(future)
        found = {person: [] for person in targets}
        groups = set()
        for g, person in product(sorted(members), targets):
            args = (g, person, now)
            if lookup:
                rows, later = lookup(db, args)
            else:
                rows = db.execute(LIVE, args).fetchall()
            b.count.update(directory_pairs=1, directory_hits=len(rows))
            if len(rows) > 1:
                raise read_error("admission_unavailable")
            if rows:
                if debit_current:
                    # The group x target product is distinct within each phase.
                    b.charge_proof(1)
                found[person].append({"group": {"group_id": g, "status": "active"}, "caller": [members[g]], "target": [dict(rows[0])]})
                groups.add(g)
            if not lookup:
                later = db.execute(NEXT, args).fetchone()
            if later:
                directory.transitions.add(later[0])
        b.caller.labels = sorted(groups)
        return found
    finally:
        b.count["directory_vm"] = b.steps["core"] - t
        b.phase = "optional"


@contextmanager
def change(x, h):
    # Different synthetic worlds, same epoch. Not a writer shortcut.
    with h.maintenance(), x.db.atomic_command():
        yield
        for table in ("df_dirty", "old_pair", "fresh"):
            x.db.execute("DELETE FROM " + table)
    with x.db.atomic_command(write=False):
        el.audit(x.db)


def extra(x, h, rows):
    with change(x, h):
        x.db.executemany("INSERT INTO subject_memberships VALUES(?,?,?,'member','active',?,NULL,1)", rows)
        ob.member_heads(x.db, [r[0] for r in rows])


def analyze(x):
    with closing(sqlite3.connect(x.path)) as db:
        db.execute("ANALYZE")


def upper(row):
    return max(row[3], row[2] + row[4])


def query(x, tag, cache, *, cursor=False, race=None, original=False, expect="ok", **kw):
    before = work.truth(x), ob.epoch(x)
    assert cache.setdefault("truth", before) == before
    ref = before[0]
    key = "next" if cursor else "first"
    token = cache["first"]["next_cursor"] if cursor else None
    with patch.object(work, "shared", work.shared if original else shared):
        p, b, db = execute(x, tag + "/" + key, cursor=token, race=race, expect=expect, **kw)
    if p:
        assert cache.setdefault(key, p) == p
        assert [r["rights"] for r in b.passes] == [ref[0], ref[0]] and b.dir_checks == [ref[1], ref[1]]
        assert b.transition == ref[0]["deadline"]
        assert cache.setdefault("proof", b.proof_rows) == b.proof_rows
    core = [sum(upper(r) for r in db.log if r[0] == i and r[1] == "core") for i in [1, 2]]
    pair = [r for r in db.log if IDX in r[8]]
    print(
        "DETAIL",
        tag,
        key,
        *core,
        sum(core),
        "pair",
        len(pair),
        sum(upper(r) for r in pair),
        "hits",
        *[c["directory_hits"] for c in b.passes],
        "reloads",
        sum(r[5] for r in db.log),
        "tail",
        db.tail,
    )
    return p, b, db


def directory(ref):
    with ob.fixture(5, True) as x:
        work.seed(x, 2)
        with ob.tx(x.db):
            ob.add_groups(x.db, [(f"aux{i}", ob.AT, ob.T, False, True) for i in range(35)])
        co.start(x)
        cache = {}
        with co.managed(x, ref) as inspect:
            h = el.Writer(x.db)
            more = [(f"tie{i}-{s}", f"aux{i}", s, ob.T) for i, s in product(range(35), ("hidden", "guest"))]
            extra(x, h, more[:61])
            for n in (100, 101):
                if n == 101:
                    extra(x, h, more[61:62])
                for c in (False, True):
                    p, b, _ = query(x, f"prior-{n}", cache, cursor=c, original=True, expect="ok" if n == 100 else "admission_unavailable")
                    assert b.passes[0]["directory_hits"] == n
                    if p:
                        assert b.proof_rows == 100
                    p, b, db = query(x, f"exact-{n}", cache, cursor=c)
                    assert p and b.proof_rows == 100 and all(r["directory_pairs"] == 111 for r in b.passes)
            # Non-adopted pair with many tied starts and a later start:
            # earliest only per pair, as in the independent oracle.
            extra(x, h, [(f"later{i}", "aux0", "guest", ob.T if i % 2 else ob.LATER) for i in range(1000)])
            for state in ("plain",) if x.api.stat4 else ("plain", "stat"):
                if state == "stat":
                    analyze(x)
                    print("stat1", inspect())
                for c in (False, True):
                    query(x, "ties1000-" + state, cache, cursor=c)
            # Duplicate *current* evidence is not a harmless tie.
            extra(x, h, [(f"bad{i}", "aux0", "guest", ob.AT) for i in range(2)])
            with patch.object(work, "shared", shared):
                execute(x, "duplicate-current", expect="admission_unavailable")
            print("PAIR truth and pages equal incl exact D-02; duplicate current refused")
    # One real additional current caller group, not a future tie.
    with ob.fixture(5, True) as x:
        work.seed(x, 2)
        with ob.tx(x.db):
            ob.add_groups(x.db, [(f"aux{i}", ob.AT, ob.T, False, True) for i in range(36)])
        co.start(x)
        with co.managed(x, ref), patch.object(work, "shared", shared):
            _, b, _ = execute(x, "actual-proof-excess", expect="capacity_exceeded")
            assert b.proof_rows > 100 or b.passes[-1]["member_hit"] > 100 - b.proof_rows


def pair_plan(x):
    limits = []
    with closing(sqlite3.connect(x.path)) as db:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_QPSG, True)
        for q, n in [(LIVE, 2), (NEXT, 1)]:
            args = ("group", "other", ob.AT)
            plan = list(db.execute("EXPLAIN QUERY PLAN " + q, args))
            assert len(plan) == 1 and IDX in plan[0][3] and plan[0][3].count("?") == 4, plan
            rows = list(db.execute("EXPLAIN " + q, args))
            (back,) = [r for r in rows if r[1] == "Next"]
            ops = [r[1] for r in rows]
            assert ops.count("ResultRow") == ops.count("DecrJumpZero") == ops.count("Integer") == 1
            assert rows[ops.index("Integer")][2] == n and rows[ops.index("Integer")][3] == rows[ops.index("DecrJumpZero")][2]
            assert rows[back[3]][1] == "IdxGT" and back[3] < ops.index("ResultRow") < ops.index("DecrJumpZero") < back[0]
            assert ops[-1] == "Goto" and rows[-1][3] == 1 and rows[0][3] == rows[-2][0]
            assert set(ops) <= {
                "Init",
                "Noop",
                "Integer",
                "OpenRead",
                "Variable",
                "IsNull",
                "String8",
                "Affinity",
                "SeekGE",
                "SeekGT",
                "IdxGT",
                "DeferredSeek",
                "Column",
                "ResultRow",
                "DecrJumpZero",
                "Next",
                "Halt",
                "Transaction",
                "Goto",
            }, ops
            assert all(r[3] > r[0] for r in rows if r[1] in ("IsNull", "SeekGE", "SeekGT", "IdxGT", "DecrJumpZero"))
            # n visits including the possible last bound test on a miss.
            limits.append(len(rows) + (n - 1) * (back[0] - back[3] + 1))
    print("PAIR VM only", *limits)
    return dict(zip([LIVE, NEXT], limits, strict=True))


def stress_stats(x, ref):
    # Shape stress under the syntactic inventory, not claimed ANALYZE output.
    assert not x.api.stat4
    with closing(sqlite3.connect(x.path)) as admin, admin:
        admin.execute("ANALYZE")
        admin.execute("DELETE FROM sqlite_stat1")
        admin.executemany(
            "INSERT INTO sqlite_stat1 VALUES(?,?,?)", [(table, index, " ".join(["1"] * width)) for (table, index), width in ref[1].items()]
        )
        assert co.env.check_stats(admin, ref[1]) == len(ref[1])


def shadow(n, k, d):
    # Conditional sensitivity only. Charge both cold loads, rebuilt main
    # manifest and two pair queries per directory driver (not per hit).
    p = 3 * (k - 1 + d)
    original = co.cost_terms.reserve(n, k, 3, d, 3)
    diff = 13 * 710 + 5 * 466 - 12 * 633 - 5 * 455 + (100 - 26) * p - 51 * ((p + 99) // 100)
    return tuple(v + diff for v in original)


def pressure(ref, k):
    n = 30 if k == 9 else 20
    with ob.fixture(n - 1, True) as x:
        work.seed(x, k)
        if k == 9:
            hidden = ob.catalog.grow(x, 1000, ob.PRIVATE)
            with ob.tx(x.db):
                ob.add_groups(x.db, [(f"pend{i}", ob.LATER, ob.AT, True, True) for i in range(200)])
        co.start(x)
        cache = {}
        with co.managed(x, ref) as inspect:
            h = el.Writer(x.db)
            tag = f"k{k}"
            reserve = shadow(n, k, 1)
            print("SHADOW", tag, *reserve, sum(reserve))

            def pair(case, reload=None):
                plan = pair_plan(x)
                for c in (False, True):
                    p, b, db = query(x, tag + "/" + case, cache, cursor=c, race=reload, expect=("ok", "capacity_exceeded"))
                    if p:
                        assert all(len([r for r in db.log if r[0] == i and IDX in r[8]]) == 6 * k for i in (1, 2))
                        for r in db.log:
                            if IDX in r[8]:
                                assert r[4] <= plan[r[8]] and not r[5] and not r[6] and r[2] <= 16, r[:8]
                        assert b.proof_rows == 2 * (n + k + 7)
                    else:
                        print("DIAGNOSTIC refusal", case, "stop", b.steps["core"], "cleanup", db.tail)

            pair("clean")
            if k in (9, 18):
                with change(x, h):
                    # Insert both private bare and opaque edges, or a full
                    # rejected-grant and pending-membership control.
                    if k == 9:
                        for i, item in enumerate(hidden):
                            for rid, s, t, kind in [(f"out-{i}", x.ids[0], item, "part_of"), (f"in-{i}", item, x.ids[0], "depends_on")]:
                                x.db.execute(
                                    "INSERT INTO coordination_item_relations VALUES(?,?,?,?,'active',?,'owner',NULL)",
                                    (rid, s, t, kind, ob.AT),
                                )
                                el.df.pg.edge(x.db, rid)
                        x.db.executemany(
                            "INSERT INTO coordination_item_relations VALUES(?,?,?,'part_of','active',?,'owner','{ }')",
                            [
                                (f"opaque-{i}-{j}", s, t, ob.AT)
                                for i, s in enumerate(x.ids)
                                for j, t in enumerate(x.ids)
                                if s != t and (i, j) != (0, 1)
                            ],
                        )
                    else:
                        ob.batch(
                            x.db,
                            [
                                (f"reject{i}", x.extra[2], ob.SELF, ob.AT, None, ["revoked", "missing", "stale", "wrong"][i % 4])
                                for i in range(1000)
                            ],
                        )
                        ob.add_groups(x.db, [(f"pending{i}", ob.LATER, ob.AT, True, True) for i in range(1000)])
                        for i in range(1000):
                            el.g.refresh_group(x.db, f"pending{i}")
                pair("pressure")
            if not x.api.stat4:
                analyze(x)
                print("REFRESH", inspect())
                pair("real")
                stress_stats(x, ref)
                print("DENSE", inspect())
                pair("dense")
                if k in (14, 18):
                    # Force a different schema cookie between snapshots. A
                    # negative control, never permission to refresh online.
                    def churn():
                        with closing(sqlite3.connect(x.path)) as admin, admin:
                            admin.execute("CREATE TABLE artificial_cookie(x)")
                            admin.execute("DROP TABLE artificial_cookie")

                    pair("churn", churn)
                    assert inspect() == len(ref[1])
            if k == 9:
                # Changes to authority still invalidate continuation.
                x.clock = ob.T
                with patch.object(work, "shared", shared):
                    execute(x, "deadline", cursor=cache["first"]["next_cursor"], expect="access_changed")
                    p, b, _ = execute(x, "renewed", limit=100)
                    co.base.check(x, b, p, work.truth(x), continuation=False)
            if k == 14:
                for c in (False, True):

                    class Early(co.Early):
                        def __init__(self, *args):
                            super().__init__(*args)
                            self.budget.bounds = dict(self.budget.bounds, core_sql_vm_steps=30000)

                    _, b, db = query(x, "interrupt", cache, cursor=c, reader=Early, expect="capacity_exceeded")
                    assert db.released
                    assert sum(upper(r) for r in db.log if r[1] == "core") <= 75000


def run():
    with el.layout():
        ref = co.reference()
        directory(ref)
        for k in (14, 15, 18, 9):
            pressure(ref, k)
