"""SPINE-112: fixed-program pricing exercise, not a calendar admission path."""

import io
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing, redirect_stdout
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from unittest.mock import patch

import cost_reservation as lab
import cost_vdbe as vdbe
from cost_reservation import CURRENT, FUTURE, co, el, gen, ob, r, reuse


def branch(rows, start, end):
    # one visit, cut at Next; unknown forward outcomes take the longer arm
    paths = {end: 1}
    for pc in reversed(range(start, end)):
        op, target = rows[pc][1], rows[pc][3]
        if op == "Goto":
            paths[pc] = 1 + paths[target]
        elif op in ("IdxGT", "Once", "IfNot", "Gt", "Ge", "Lt", "Le", "ElseEq", "DecrJumpZero"):
            assert pc < target <= end + 1
            paths[pc] = 1 + max(paths[pc + 1], paths.get(target, 0))
        else:
            paths[pc] = 1 + paths[pc + 1]
    return paths[start]


# Check two-sided seeks with *all* four components in the lower key.
# BINARY, nonnull canonical TEXT. Appending U+0000 is the immediate
# successor for this comparison, never a stored or returned timestamp.
def program(db, sql):
    rows = list(db.execute("EXPLAIN " + sql, ("group", "other", ob.AT)))
    ops = [row[1] for row in rows]
    seek, back, nextpc, end = (ops.index(op) for op in ("SeekGE", "IdxGT", "Next", "Halt"))
    assert rows[nextpc][3] == back and rows[seek][5] == "4" and rows[back][5] == ("4" if sql == CURRENT else "3")
    assert rows[back][3] == rows[seek][3] == nextpc + 1 == end
    assert ops.count("Next") == ops.count("SeekGE") == ops.count("IdxGT") == ops.count("Halt") == 1
    assert rows[0][3] == end + 1 and rows[-1][1] == "Goto" and rows[-1][3] == 1
    assert set(ops) <= set(
        [
            "Init",
            "Noop",
            "Integer",
            "OpenRead",
            "Variable",
            "String8",
            "IsNull",
            "Affinity",
            "SeekGE",
            "IdxGT",
            "DeferredSeek",
            "Column",
            "Gt",
            "ElseEq",
            "ZeroOrNull",
            "Goto",
            "Ge",
            "IfNot",
            "Lt",
            "Le",
            "ResultRow",
            "DecrJumpZero",
            "Next",
            "Halt",
            "Transaction",
            "Once",
            "Function",
            "Concat",
        ]
    )
    assert all(
        t > i
        for i, op, _, t, *_ in rows[:-1]
        if op in ("Goto", "IfNot", "IfNull", "IsNull", "Once", "DecrJumpZero", "Gt", "Ge", "Lt", "Le", "ElseEq")
    )
    assert ops[nextpc - 2 : nextpc] == ["ResultRow", "DecrJumpZero"]
    assert rows[nextpc - 1][3] == end
    assert [(row[2], row[3]) for row in rows if row[1] == "Integer" and row[3] == rows[nextpc - 1][2]] == [
        (2 if sql == CURRENT else 1, rows[nextpc - 1][2])
    ]
    # One terminating bound test even on a miss. On a hit, price
    # the longest forward path plus Next. No discarded seek candidates
    # under the exact row-value comparison above.
    return len(ops) - (nextpc - back), branch(rows, back, nextpc)


def pair(db):
    db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_QPSG, True)
    fields = list(db.execute("pragma index_xinfo(ready_pairs)"))[:4]
    assert [row[2] for row in fields] == ["group_id", "status", "subject_id", "starts_at_utc"]
    assert all(row[3:5] == (0, "BINARY") for row in fields)
    counts = {}
    for q in (CURRENT, FUTURE):
        plan = list(db.execute("EXPLAIN QUERY PLAN " + q, ("group", "other", ob.AT)))
        assert len(plan) == 1 and "SEARCH" in plan[0][3] and r.IDX in plan[0][3], plan
        counts[q] = program(db, q)
    return counts


sample_sql = {}  # diagnostic EQP inputs only; never consulted by admission


def metadata(x, root, ticket, ref):
    with gen.lock(root, gen.SH), closing(sqlite3.connect(gen.admit(root, ticket).as_uri() + "?mode=ro", uri=True)) as db:
        stats = co.env.check_stats(db, ref[1]) if co.env.STATS in co.env.catalog(db) else 0
        bounds = pair(db)
        if (
            stats == 466
            and db.execute("SELECT MIN(LENGTH(stat)) FROM sqlite_stat1").fetchone()[0] == 19
            and db.execute("SELECT MIN(LENGTH(stat)) FROM sqlite_stat1 WHERE idx='ready_pairs'").fetchone()[0] == 99
        ):
            # Isolate all-max synthetic plans from the public probe.
            assert sample_sql
            plans = set()
            for sql, args in sample_sql.items():
                if sql.lstrip().upper().startswith(("SELECT", "WITH")):
                    for row in db.execute("EXPLAIN QUERY PLAN " + sql, args):
                        if "SCAN" in row[3] or "ANY(" in row[3] or "TEMP B-TREE" in row[3]:
                            plans.add(row[3])
            print("FULL WIDTH pair programs", list(bounds.values()), "sample shapes", len(sample_sql), "EQP", sorted(plans))
            return stats, {}
        return stats, {q: base + hits * (2 if q == CURRENT else 1) for q, (base, hits) in bounds.items()}


def isolate(ref):
    # Reconstitute the standalone table and index, no operational rows.
    ddl = next(sql for typ, name, _, sql in ref[0] if typ == "table" and name == "subject_memberships")
    with closing(sqlite3.connect(":memory:", cached_statements=0)) as db:
        db.execute(ddl)
        db.execute(r.DDL)
        for size in (1, 1000, 10000):
            db.execute("DELETE FROM subject_memberships")
            db.executemany(
                "INSERT INTO subject_memberships VALUES(?,?,?,'member','ended',?,?,1)",
                [(str(i), "a", "person", ob.AT, ob.T) for i in range(size)],
            )
            db.execute("ANALYZE")
            data = [("g", "other", time) for time in (ob.BEFORE, ob.T, ob.LATER)]
            data.extend([("g", "other", ob.T)] * 1000)
            data.extend([("g", f"other{i}", ob.T) for i in range(1000)])
            db.executemany(
                "INSERT INTO subject_memberships VALUES(?,?,?,'member','active',?,NULL,1)",
                [(f"fixture{i}", *row) for i, row in enumerate(data)],
            )
            costs = []

            def callback(costs=costs):
                costs[-1] += 1
                return 0

            bounds = pair(db)
            db.set_progress_handler(callback, 1)
            for now in (ob.BEFORE, ob.T, ob.LATER):
                for person in ("other", "others", "other999"):
                    for sql in (CURRENT, FUTURE):
                        costs.append(0)
                        rows = list(db.execute(sql, ("g", person, now)))
                        starts = sorted(t for g, s, t in data if s == person)
                        if sql == CURRENT:
                            assert [v[5] for v in rows] == [t for t in starts if t <= now][:2]
                        else:
                            assert [v[0] for v in rows] == [t for t in starts if t > now][:1]
            db.set_progress_handler(None, 0)
            print("RANGE historical live/equal/future miss, duplicate +1000", size, list(bounds.values()), costs)
        db.execute("DELETE FROM subject_memberships")

        def instant(i):
            return (datetime(2020, 1, 1) + timedelta(minutes=i)).isoformat() + "Z"

        db.executemany(
            "INSERT INTO subject_memberships VALUES(?,?,?,'member','ended',?,?,1)",
            [(str(i), "a", "person", instant(2 * i), instant(2 * i + 1)) for i in range(10000)],
        )
        db.execute("ANALYZE")
        print("DISTINCT nonoverlap", db.execute("SELECT stat FROM sqlite_stat1 WHERE idx='ready_pairs'").fetchone()[0], lab.details(db)[:2])
        pair(db)


def partial_price(k, a, h, m):
    # Program arithmetic for two named fixture families. No statistics,
    # private populations, actual visits or early exits as inputs. This
    # is NOT usable admission: additional terms are explicitly unpriced.
    multi = m == 3
    assert (multi and h == 3) or (m == 1 and h == 0 and a == 0)
    callers = k + a if multi else k - 1
    targets = k + 1 if multi else k - 1
    return (
        4278
        + 89 * m * callers
        + 41 * (targets + 2)
        + 34
        + 5 * (callers + 2)
        + 22 * (k + 2)
        + 634 * k
        + 5 * (h + 1)
        + 15 * (1 + int(multi))
        + 96 * callers
        + (18 + 211 * h if h else 0)
    )


def subset(db, trace, k, a, h, m):
    # No interpolation across plans, hits or statistics. For the
    # supported UTC fixtures only, successful traces share these drivers.
    execs = Counter()
    for _, lane, _prep, _ticks, vm, reprep, _scan, _nrows, sql, args in trace:
        if lane != "core":
            continue
        assert not reprep
        if sql in (CURRENT, FUTURE):
            kind = "pair"
        elif sql == co.env.CAT or sql in ("BEGIN", "COMMIT", "ROLLBACK"):
            kind = "catalog"
        else:
            kind = vdbe.shape(sql, args)[0] or ("select" if sql.startswith("WITH ") else "setup")
        execs[kind] += vm
    proof = pair(db)
    curr, nxt = proof[CURRENT], proof[FUTURE]
    P = (k + a) * m
    # Both visits in the stopping pair even if a duplicate was NOT
    # one of the expected hits. No credit for the skipped future arm.
    # Per phase aggregate over all current target proofs, not a forecast
    # that depends on the number of hidden future ties.
    pc = P * sum([curr[0], *nxt]) + curr[1] * (k + 3)
    if m == 1:
        pc = (k - 1) * sum([curr[0], *nxt]) + curr[1] * (k + 1)
    certificate = Counter(pair=pc, catalog=4266 + 12)
    totals = Counter()
    missing = set()
    shapes = set()
    for _, lane, prep, ticks, vm, _reprep, scan, _hits, sql, args in trace:
        if lane != "core":
            continue
        totals["callbacks"] += max(ticks, prep + vm)
        totals["prepare"] += max(prep, ticks - vm)
        name, keys = vdbe.shape(sql, args)
        if name not in ("members", "point", "start", "grants", "recheck"):
            continue
        try:
            assert not scan
            fixed, key, per = vdbe.terms(db, name, keys, sql, args)
        except (ValueError, AssertionError, StopIteration) as exc:
            missing.add((name, str(exc)[:65]))
            continue
        shapes.add((name, fixed, key, per))
        # Sum over the disjoint posting streams; allow the terminal probe,
        # one membership overrun and a 5-operation defensive head.
        if name == "members":
            count = (k - 1 if args[0] == "member" else 1 + a) if m == 3 else (k - 1 if args[0] == "member" else 0)
            certificate[name] += fixed + per * (count + 1)
        elif name == "start":
            certificate[name] += fixed + per
        elif name == "point":
            certificate[name] += fixed + key * 39
        else:
            certificate[name] += fixed + key * keys + (5 * keys * per if name == "grants" else 0)
    if "point" not in {a for a, _ in missing}:
        certificate["point"] += next(hh for label, _, _, hh in shapes if label == "point") * (h + 1)
    for name, value in certificate.items():
        assert value >= execs[name], (name, value, execs[name])
    assert not missing, missing
    known = sum(certificate.values())
    assert known == partial_price(k, a, h, m), (certificate, known, partial_price(k, a, h, m), shapes)
    unknown = sum((execs - certificate).values())
    return known, unknown, totals["prepare"], totals["callbacks"], sorted(shapes)


def evaluate(tag, logs, k, a, n):
    for i, handle in enumerate(logs):
        if tag.startswith("ties/"):
            for entry in handle.log:
                sample_sql[entry[8]] = entry[9]
        assert [(v[8], len(v[9])) for v in handle.log] == [(v[8], len(v[9])) for v in logs[0].log]
        price_page(tag + ("/next" if i else "/first"), handle, k, a, n)


def price_page(tag, db, k, a, n):
    h, m = (3, 3) if n not in (30, 40, 46) or not tag.startswith("base") else (0, 1)
    with closing(sqlite3.connect(db.path.as_uri() + "?mode=ro", uri=True, cached_statements=0)) as sql:
        charges = [subset(sql, [v for v in db.log if v[0] == i], k, a, h, m) for i in [1, 2]]
    assert charges[0][-1] == charges[1][-1]
    if tag.endswith("/a/cold/first"):
        print("PROGRAM", tag, charges[0][-1])
    rest = 75000 - sum(p[0] for p in charges)
    print("PRICED", tag, *(p[:4] for p in charges), "residual", rest, "less unpriced sample", rest - sum(p[1] + p[2] for p in charges))
    # No credit for the observed costs of unproved terms.


def truth(x):
    directory = lab.work.PeopleDirectory(x.db, lab.work.OracleBudget(), observed_at_utc=x.clock, subject="owner")
    labels = {"other": directory.label("other")}
    return (
        ob.oracle(x.db, x.clock, targets=("other",)),
        (directory.proof(), directory.metadata, sorted(directory.transitions)),
        labels,
        set(x.ids),
    )


def basic(ref, root, ask, n):
    k = 9 if n == 30 else 2
    expected = 2 * (n + k + k - 1 + 1)
    with ob.fixture(n) as x, patch.object(lab.work, "truth", truth):
        if n == 30:
            x.private = ob.catalog.grow(x, 1000, ob.PRIVATE)
            with ob.tx(x.db):
                ob.add_groups(
                    x.db,
                    [(f"g{i}", ob.AT, ob.AT, True, True) for i in range(7)] + [(f"p{i}", ob.LATER, ob.AT, True, True) for i in range(200)],
                )
        co.start(x)
        with co.managed(x, ref), gen.fence.cookie():
            h = el.Writer(x.db)
            cache = {}
            first = 7 if n == 40 else 1
            prev = 0
            for slot, count in zip(("a", "b"), (first, first + 1), strict=True):
                if n == 30:
                    if slot == "b":
                        lab.pressure("edge", x, h)
                else:
                    with r.change(x, h):
                        ob.batch(
                            x.db,
                            [
                                (f"tie{i}", x.extra[i % 9], ob.SELF if i % 2 == 0 else ob.GROUP, ob.T, None, "read")
                                for i in range(prev, count)
                            ],
                        )
                    prev = count
                pager = x.calendar.pager
                fresh = {}
                with (
                    patch.object(pager, "codec", type(pager.codec)(pager.schemas)),
                    patch.object(pager.pager, "_proofs", type(pager.pager._proofs)()),
                ):
                    for form in ("cold",) if x.api.stat4 else ("cold", "real"):
                        tag = f"base{n}/{slot}/{form}"
                        with redirect_stdout(io.StringIO()):
                            ticket = gen.publish(root, x, ref, slot, refresh=form == "real")
                        _, plan = metadata(x, root, ticket, ref)
                        logs = [lab.record(x, root, ask, ticket, tag, fresh, expected, plan, cursor=c) for c in (False, True)]
                        evaluate(tag, logs, k, 0, n)
                        if cache:
                            assert fresh["truth"] == cache["truth"]
                            for key in ("first", "next"):
                                assert {**cache[key], "next_cursor": None} == {**fresh[key], "next_cursor": None}
                    cache = fresh


def run():
    with el.layout(), patch.object(reuse, "uncached", partial(reuse.uncached, debit_current=True)):
        ref = co.reference()
        lab.inventory(ref)
        isolate(ref)
        with (
            patch.object(r, "LIVE", CURRENT),
            patch.object(r, "NEXT", FUTURE),
            patch.object(lab, "metadata", metadata),
            patch.object(lab, "analyze", evaluate),
        ):
            for case, n, k, a in [
                ("ties", 6, 18, 0),
                ("raw", 6, 2, 32),
                ("inactive", 20, 11, 0),
                ("base", 30, 9, 0),
                ("base", 40, 2, 0),
                ("base", 46, 2, 0),
            ]:
                reserve = partial_price(k, a, 0, 1) if case == "base" else partial_price(k, a, 3, 3)
                print("PARTIAL before open", case, n, k, a, reserve, reserve, "unpriced room", 75000 - 2 * reserve, flush=True)
                with tempfile.TemporaryDirectory() as td, gen.contender(Path(td).resolve()) as ask:
                    if case == "base":
                        basic(ref, Path(td).resolve(), ask, n)
                    else:
                        lab.one(Path(td).resolve(), ask, ref, case, n, k, a)
