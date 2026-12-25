"""SPINE-112: receipt-scoped proof audit on a fixed lab layout, not a v2 endpoint.

Refuse to call shadow forecasts admission. Log whole phases, including faults.
The observed SQL families and statistical corners are not a compiler proof.
"""

import hashlib
import io
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing, redirect_stdout
from functools import partial
from pathlib import Path
from unittest.mock import patch

import cost_generation as gen
from cost_generation import co, el, fence, ob, r, reuse, work


def digest(obj):
    return hashlib.sha256(repr(obj).encode()).hexdigest()


def inventory(ref):
    sizes = ref[1]
    assert digest(sorted(ref[0])) == gen.CAT and len(sizes) == 466
    with closing(sqlite3.connect(":memory:")) as db:
        flags = sorted(row[0] for row in db.execute("PRAGMA compile_options"))
        if sqlite3.sqlite_version == "3.45.1":
            assert digest(flags) == "198124932355f50de13dd67c8422c68c00ab18c9a39c148fb2047abea2e00acd"
    assert (
        digest(sorted((t, i or "", v) for (t, i), v in sizes.items())) == "c275741cf10c1657458a49318fc862b5b133d23f119212b02f5999e469cf58e4"
    )
    with closing(sqlite3.connect(":memory:")) as db:
        print("COMPILER", db.execute("SELECT sqlite_source_id()").fetchone()[0], len(flags), digest(flags))
    print(
        "STAT KEYS SHA, max words/field/total ASCII values, key bytes excl enc/headers",
        digest(sorted((t, i or "", v) for (t, i), v in sizes.items())),
        max(sizes.values()),
        20 * max(sizes.values()) - 1,
        sum(20 * v - 1 for v in sizes.values()),
        sum(len(t) + len(i or "") for t, i in sizes),
    )


def fill(kind, db, sizes):
    # Entire syntactic envelope, not claims about what ANALYZE emits.
    data = []
    top = str(2**63 - 1)
    for (table, index), n in sizes.items():
        w = {"ones": ["1"] * n, "wide": [top] * n, "skew": [top] + ["1"] * (n - 1), "zero": ["0"] * n}[kind]
        data.append((table, index, " ".join(w)))
    with db:
        db.execute("DELETE FROM sqlite_stat1")
        db.executemany("INSERT INTO sqlite_stat1 VALUES(?,?,?)", sorted(data, key=repr))
        assert co.env.check_stats(db, sizes) == 466
    db.execute("ANALYZE sqlite_schema")


def pressure(case, x, h):
    if case == "ties":
        r.extra(x, h, [(f"repeat{i}", "directory", "hidden", ob.T) for i in range(1, 1001)])
    elif case == "raw":
        r.extra(x, h, [("more", "aux31", "guest", ob.T)])
    elif case == "inactive":
        with r.change(x, h):
            ob.add_groups(x.db, [(f"off{i}", ob.AT, ob.AT, True, False) for i in range(1000)])
            for i in range(1000):
                el.g.refresh_group(x.db, f"off{i}")
    elif case == "reject":
        with r.change(x, h):
            ob.batch(
                x.db,
                [(f"reject{i}", x.extra[2], ob.SELF, ob.AT, None, ["revoked", "missing", "stale", "wrong"][i % 4]) for i in range(1000)],
            )
            ob.add_groups(x.db, [(f"pending{i}", ob.LATER, ob.AT, True, True) for i in range(1000)])
            for i in range(1000):
                el.g.refresh_group(x.db, f"pending{i}")
    elif case.startswith("edge"):
        with r.change(x, h):
            for i, item in enumerate(x.private):
                for rid, s, t, k in [(f"out-{i}", x.ids[0], item, "part_of"), (f"in-{i}", item, x.ids[0], "depends_on")]:
                    x.db.execute("INSERT INTO coordination_item_relations VALUES(?,?,?,?,'active',?,'owner',NULL)", (rid, s, t, k, ob.AT))
                    el.df.pg.edge(x.db, rid)
            x.db.executemany(
                "INSERT INTO coordination_item_relations VALUES(?,?,?,'part_of','active',?,'owner','{ }')",
                [(f"opaque-{i}-{j}", s, t, ob.AT) for i, s in enumerate(x.ids) for j, t in enumerate(x.ids) if i != j and (i, j) != (0, 1)],
            )
    else:
        raise AssertionError(case)


KEY = "(group_id,status,subject_id,starts_at_utc)"
ORDER = " ORDER BY group_id,status,subject_id,starts_at_utc"
TABLE = " FROM subject_memberships INDEXED BY ready_pairs WHERE "
LOW = "(?1,'active',?2,'')"
NOW = "(?1,'active',?2,?3)"
BOUND = "(group_id,status,subject_id)<=(?1,'active',?2)"
CURRENT = "SELECT *" + TABLE + KEY + ">=" + LOW + " AND " + KEY + "<=" + NOW + ORDER + " LIMIT 2"
FUTURE = "SELECT starts_at_utc" + TABLE + KEY + ">=(?1,'active',?2,?3||char(0)) AND " + BOUND + ORDER + " LIMIT 1"


def details(db):
    args = ("group", "other", ob.AT)

    def plan(q):
        return " | ".join(row[3] for row in db.execute("EXPLAIN QUERY PLAN " + q, args))

    # No extra parameters, no change to the equality or order predicates.
    hint = r.LIVE.replace("group_id=?", "likelihood(group_id=?,0.000001)")
    between = r.LIVE.replace("group_id=?", "group_id BETWEEN ?1 AND ?1 AND group_id=?1")
    return tuple(map(plan, [r.LIVE, r.NEXT, hint, between, CURRENT, FUTURE]))


def real_plans(ref):
    # Isolate a table, not a calendar. No FKs/writers. Ended historical
    # keys can cluster independently of the active-head limit.
    ddl = next(sql for typ, name, _, sql in ref[0] if typ == "table" and name == "subject_memberships")
    with closing(sqlite3.connect(":memory:", cached_statements=0)) as db:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_QPSG, True)
        db.execute(ddl)
        db.execute(r.DDL)
        for size in (1, 2, 4, 8, 16, 32, 64, 100, 1000, 10000):
            db.execute("DELETE FROM subject_memberships")
            db.executemany(
                "INSERT INTO subject_memberships VALUES(?,?,?,'member','ended',?,?,1)",
                [(str(i), "a", "person", ob.AT, ob.T) for i in range(size)],
            )
            db.execute("ANALYZE")
            stat = db.execute("SELECT stat FROM sqlite_stat1 WHERE idx='ready_pairs'").fetchone()[0]
            before = details(db)
            db.executemany(
                "INSERT INTO subject_memberships VALUES(?,?,?,'member','active',?,NULL,1)",
                [(f"fixture{i}", f"z{i}", "person", ob.AT) for i in range(1000)],
            )
            assert before == details(db)
            costs = []

            def callback(costs=costs):
                costs[-1] += 1
                return 0

            db.set_progress_handler(callback, 1)
            for sql in (
                r.LIVE,
                r.NEXT,
                r.LIVE.replace("group_id=?", "likelihood(group_id=?,0.000001)"),
                r.LIVE.replace("group_id=?", "group_id BETWEEN ?1 AND ?1 AND group_id=?1"),
                CURRENT,
                FUTURE,
            ):
                costs.append(0)
                assert not db.execute(sql, ("group", "other", ob.AT)).fetchall()
            db.set_progress_handler(None, 0)
            print("MINI ended-only ANALYZE stale", stat, *(p.split()[0] for p in before), costs)
            if size == 10000:
                print("MINI plans", before)
                for sql in (CURRENT, FUTURE):
                    ops = list(db.execute("EXPLAIN " + sql, ("group", "other", ob.AT)))
                    print(
                        "TUPLE",
                        len(ops),
                        " ".join(
                            f"{row[0]}/{row[1]}/{row[3]}/{row[5]}"
                            for row in ops
                            if row[1] in ("SeekGE", "SeekGT", "Next", "IdxGT", "Goto", "Rewind", "ResultRow", "DecrJumpZero", "IfNot")
                        ),
                    )


def metadata(x, root, ticket, ref):
    with gen.lock(root, gen.SH), patch.object(x, "path", gen.admit(root, ticket)):
        with closing(sqlite3.connect(x.path.as_uri() + "?mode=ro", uri=True)) as db:
            stats = co.env.check_stats(db, ref[1]) if co.env.STATS in co.env.catalog(db) else 0
            db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_QPSG, True)
            plans = details(db)
            if not all(p.startswith("SEARCH ") and p.count("?") == 4 for p in plans[:2]):
                print("UNSUPPORTED PAIR", plans)
                return stats, {}
        with redirect_stdout(io.StringIO()):
            plan = r.pair_plan(x)
        assert plan[r.LIVE] <= 43 and plan[r.NEXT] <= 21
    return stats, plan


def record(x, root, ask, ticket, tag, cache, proofs, plan, *, cursor=False, stop=None, write=False, overlap=False):
    captured = io.StringIO()
    try:
        with redirect_stdout(captured):
            db = gen.post(x, root, ask, ticket, tag, cache, cursor=cursor, stop=stop, write=write, proofs=proofs, overlap=overlap)
    except BaseException:
        print(captured.getvalue())
        raise
    b = db.budget
    if stop == "excess":
        assert b.proof_rows > 100 or b.passes[-1]["member_hit"] > 100 - b.proof_rows, (tag, b.proof_rows)
    if not stop and not write:
        assert b.proof_rows == proofs
        assert cache["proof"] == proofs
        page = cache["next" if cursor else "first"]
        if page["next_cursor"]:
            assert x.calendar.pager.codec.decode(page["next_cursor"])["authorization_valid_until_utc"] == b.transition
        assert all(e["item_id"] in cache["truth"][0][-1] for e in page["entries"])
    assert not db.tail or stop or write
    by_phase = gen.costs(db)
    for v in db.log:
        if v[8] in plan:
            assert v[4] <= plan[v[8]] and not v[6]
    print(
        "TRIAL",
        tag,
        int(cursor),
        b.proof_rows,
        *(v[0] for v in by_phase),
        sum(r.upper(v) for v in db.log if v[1] == "optional"),
        sum(v[2] for v in db.log),
        sum(v[5] for v in db.log),
        db.tail,
        *(p["directory_hits"] for p in b.passes),
    )
    return db


def one(root, ask, ref, case, n, k, a):
    proofs = 2 * (n + 2 * k + 8 + a)
    print("SHAPE", case, n, k, a, "proof demand", proofs, "directory pairs/phase", 3 * (k + a), flush=True)
    with ob.fixture(n - 1, True) as x:
        work.seed(x, k)
        if case.startswith("edge"):
            x.private = ob.catalog.grow(x, 1000, ob.PRIVATE)
        with ob.tx(x.db):
            if a:
                ob.add_groups(x.db, [(f"aux{i}", ob.AT, ob.T, False, True) for i in range(a)])
            if case.startswith("edge"):
                ob.add_groups(x.db, [(f"pend{i}", ob.LATER, ob.AT, True, True) for i in range(200)])
        co.start(x)
        with co.managed(x, ref), fence.cookie():
            h = el.Writer(x.db)
            if case == "raw":
                r.extra(x, h, [(f"tie{i}-{s}", f"aux{i}", s, ob.T) for i in range(32) for s in ("hidden", "guest")])
            if case == "ties":
                r.extra(x, h, [("repeat0", "directory", "hidden", ob.T)])
            old = {}
            pager = x.calendar.pager
            previous = None
            for slot in ("a", "b") if case in ("raw", "ties", "edge", "edge9", "reject", "inactive") else ("a",):
                if slot == "b":
                    pressure(case, x, h)
                if case == "raw":
                    raw = x.db.execute(
                        "SELECT COUNT(*) FROM subject_memberships WHERE subject_id IN ('guest','hidden','other') "
                        "AND (group_id IN ('group','directory') OR group_id LIKE 'aux%') AND status='active'"
                    ).fetchone()[0]
                    assert raw == 100 + int(slot == "b"), raw
                    print("RAW current + future", raw)
                cache = {}
                forms = ["cold"]
                if not x.api.stat4:
                    forms.append("real")
                    if case == "ties":
                        forms.extend(["ones", "zero", "skew", "wide", "real"])
                with (
                    patch.object(pager, "codec", type(pager.codec)(pager.schemas)),
                    patch.object(pager.pager, "_proofs", type(pager.pager._proofs)()),
                ):
                    for sequence, form in enumerate(forms):
                        tag = f"{case}/{slot}/{form}"
                        with redirect_stdout(io.StringIO()):
                            ticket = gen.publish(
                                root, x, ref, slot, refresh=form != "cold", stats=None if form in ("cold", "real") else partial(fill, form)
                            )
                        if previous:
                            gen.deny(root, previous)
                        previous = ticket
                        stats, plan = metadata(x, root, ticket, ref)
                        print("STATE", tag, stats, flush=True)
                        call = partial(record, x, root, ask, ticket)
                        if not plan:
                            assert form in ("wide", "skew", "zero", "ones")
                            call(tag + "/manifest-only", cache, proofs, plan, stop="manifest")
                            continue
                        if old and "first" in old and form == "cold":
                            call(tag + "/stale", old, proofs, plan, cursor=True, stop="stale")
                        logs = []
                        for c in (False, True) if proofs <= 100 else (False,):
                            db = call(
                                tag,
                                cache,
                                proofs,
                                plan,
                                cursor=c,
                                stop="excess" if proofs > 100 else None,
                                overlap=tag == "ties/a/cold" and not c,
                            )
                            logs.append(db)
                            if case == "raw":
                                assert [p["directory_hits"] for p in db.budget.passes] == [3, 3]
                            if old and "first" in old:
                                key = "next" if c else "first"
                                assert {**cache[key], "next_cursor": None} == {**old[key], "next_cursor": None}
                                assert old[key]["next_cursor"] != cache[key]["next_cursor"]
                        if proofs == 100:
                            analyze(tag, logs, k, a, n)
                        if case == "ties" and slot == "b" and sequence == len(forms) - 1:
                            for stop in (1, 2, "late", "busy-close", "close"):
                                call(tag + "/" + str(stop), cache, proofs, plan, cursor=True, stop=stop)
                            call(tag + "/revoke", cache, proofs, plan, cursor=True, write=True)
                    if old:
                        assert old["truth"] == cache["truth"]
                    old = cache


def analyze(tag, logs, k, a, n):
    db = logs[0]
    rows = [(v[0], v[1], v[8], tuple(type(u).__name__ for u in v[9])) for v in db.log]
    assert all([(v[0], v[1], v[8], tuple(type(u).__name__ for u in v[9])) for v in handle.log] == rows for handle in logs)
    print("TRACE", tag, digest(rows)[:16], len(rows), max(len(t[-1]) for t in rows), gen.costs(db), "shadow", r.shadow(n, k, a + 1))
    if tag == "ties/a/cold":
        for ident, count in Counter(rows).items():
            print("SQL", ident[0], ident[1], count, len(ident[3]), " ".join(ident[2].split())[:75])


def run():
    with el.layout(), patch.object(reuse, "uncached", partial(reuse.uncached, debit_current=True)):
        ref = co.reference()
        inventory(ref)
        real_plans(ref)
        print("TRIAL tag cursor proofs upper(A,R,optional) prep reprepare tail directory_hits")
        for case, n, k, a in [
            ("ties", 20, 11, 0),
            ("raw", 6, 2, 32),
            ("edge", 30, 6, 0),
            ("edge9", 30, 9, 0),
            ("reject", 6, 18, 0),
            ("over", 6, 2, 33),
            ("old", 20, 18, 5),
        ]:
            with tempfile.TemporaryDirectory() as td, gen.contender(Path(td).resolve()) as ask:
                one(Path(td).resolve(), ask, ref, case, n, k, a)
