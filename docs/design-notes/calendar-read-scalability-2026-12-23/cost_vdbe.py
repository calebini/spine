"""SPINE-112: conditional VM_STEP ceilings for observed WAL programs only.

Use the actual post-pin SQL from the disposable HTTP candidate, EXPLAIN
again on a distinct read-only QPSG connection to the same file. Never run
EXPLAIN inside the request meter. Excludes parsing/prepare, schema changes,
busy, interrupt, cleanup, and B-tree page cost. Not an admission algorithm.

Count addresses, not cycles: charge the entire outside once (plus final
consumer Yield), the entire consumer per input tuple including all forward
branches and the terminating index check, and one complete Next interval
per visited hit. For left extensions Seek jumps directly to IfPos on a miss,
then NullRow(s) + Goto back to Integer 1 force exactly one match. Only
IfPos can execute a second time for that join. A scalar operation aggregate
is inline (BeginSubrtn and Return with no Gosub); count all its operation
rows, not just emitted grant heads. No new tuple/operation cap is imposed.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

import reader_api as lab

PREFIX = {
    "point": (4,),
    "start": (4,),
    "members": (4,),
    "grants": (1, 2, 1, 2),
    "recheck": (1, 2, 1, 1),
    "labels": (3,),
    "owner": (4,),
    "pair": (2,),
    "verify": (1, 1, 1),
}
STRAIGHT = {
    "Transaction",
    "Noop",
    "Integer",
    "OpenRead",
    "Copy",
    "Column",
    "Variable",
    "Affinity",
    "DeferredSeek",
    "String8",
    "Null",
    "NullRow",
    "And",
    "Cast",
    "AggStep",
    "AggFinal",
}
FORWARD = {"IfEmpty", "NotNull", "IsNull", "Eq", "Ne", "IfPos", "IdxGE", "IdxGT", "SeekGT", "SeekGE", "DecrJumpZero"}


def shape(sql, args):
    q = " ".join(sql.split())
    if "ob_slot" in q:
        if q.startswith("WITH driver("):
            return "point", 39
        return ("start" if q.startswith("SELECT slot") else "members"), 0
    if q.startswith("WITH chosen(id)"):
        return ("grants" if "access_grants a" in q else "recheck"), len(args)
    if q.startswith("WITH chosen(gid,person)"):
        return "labels", len(args) // 2
    if q.startswith("WITH q(id,k,o,s)"):
        return "owner", len(args) // 4
    if q.startswith("WITH q(s,t)"):
        return "pair", len(args) // 2
    if q.startswith("WITH q(id)") and "coordination_item_relations" in q:
        return "verify", len(args)
    return None, None


def terms(db, name, n, sql, args):
    plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + sql, args)]
    searches = [s for s in plan if s.startswith("SEARCH ")]
    assert tuple(s.count("?") for s in searches) == PREFIX[name], searches
    expected = {"labels": "subject_memberships_group_status_idx", "pair": "calendar_bare_relation_endpoints_idx"}
    index = expected.get(name, "sqlite_autoindex_" if name in {"recheck", "verify", "grants"} else "PRIMARY KEY")
    assert all(index in s for s in searches), searches
    assert all("AUTOMATIC" not in p and "TEMP" not in p for p in plan), plan
    assert all(not p.startswith("SCAN ") or "CONSTANT ROW" in p or p in ("SCAN c", "SCAN d", "SCAN q") for p in plan), plan
    rows = db.execute("EXPLAIN " + sql, args).fetchall()
    ops = [r[1] for r in rows]
    stop = ops.index("Halt")
    assert ops.count("Halt") == ops.count("ResultRow") == 1
    assert rows[-1][1:4] == ("Goto", 0, 1) and rows[0][1] == "Init" and rows[0][3] > stop
    if name == "verify":
        # 3.45.1 emits Next after each owner PK seek. At most one extra
        # IdxGT on the successor (no second matching row). Check uniqueness.
        assert ops.count("Next") in (0, 2)
        assert all("sqlite_autoindex_item_access_owners_1" in q for q in searches[1:])
        assert any(r[1:3] == ("sqlite_autoindex_item_access_owners_1", 1) for r in db.execute("PRAGMA index_list(item_access_owners)"))
        assert [r[2] for r in db.execute("PRAGMA index_info(sqlite_autoindex_item_access_owners_1)")] == ["item_id"]
    else:
        assert ops.count("Next") == int(name != "recheck")
    assert ops.count("BeginSubrtn") == ops.count("Return") == int(name == "grants")
    outer, per, hit = len(ops), 0, 0
    driver = None
    if n:
        end = ops.index("EndCoroutine")
        driver = ops.index("Yield", end)
        assert ops[:2] == ["Init", "InitCoroutine"] and rows[1][3] == end + 1
        assert ops[2:end].count("Yield") == n and set(ops[2:end]) <= {"Variable", "Integer", "Yield"}
        assert (end - 2) % n == 0 and rows[driver][3] == stop
        assert ops[stop - 1] == "Goto" and rows[stop - 1][3] == driver
        outer -= end - 2 + stop - driver - 1
        per = (end - 2) // n + stop - driver
    flags = 0
    for pc, op, reg, target, *_ in rows[1:-1]:
        if op in STRAIGHT or op in {"Halt", "ResultRow", "InitCoroutine", "EndCoroutine", "BeginSubrtn", "Return", "Yield"}:
            continue
        if op == "Next":
            assert target < pc and ops[target] in {"IdxGT", "IdxGE"} and rows[target][2] == reg
            if name == "verify":
                assert ops[target] == "IdxGT" and rows[target][3] == pc + 1 and ops[target - 1] == "SeekGE"
                per += 1
                continue
            loop = ops[target : pc + 1]
            assert "ResultRow" in loop or ("AggStep" in loop and name == "grants")
            hit = len(loop)
            if n:
                per -= hit - 1
            else:
                outer -= hit - 1
        elif op == "Goto" and target < pc:
            if target == driver and pc == stop - 1:
                continue
            assert ops[target] == "Integer" and rows[target][2] == 1
            guard = rows[target][3]
            start = next(r[0] for r in rows[target:pc] if r[1] == "IfPos" and r[2] == guard and r[3] > pc)
            assert set(ops[start + 1 : pc]) == {"NullRow"}
            assert any(r[1] == "SeekGE" and r[3] == start for r in rows[1:target])
            flags += 1
        else:
            assert op in FORWARD | {"Goto"} and target > pc, (op, target)
    assert flags == ops.count("IfPos")
    return outer, per + flags, hit


def inspect(db, trace):
    seen = {}
    for _tx, _lane, prep, _total, vm, retry, scan, rows, sql, args in trace:
        name, n = shape(sql, args)
        if not name or retry or scan:
            if name:
                print("VDBE UNSUPPORTED", name, "retry/scan", retry, scan)
            continue
        try:
            base, key, hit = terms(db, name, n, sql, args)
        except (AssertionError, ValueError, StopIteration, sqlite3.Error) as err:
            print("VDBE UNSUPPORTED", name, str(err)[:150])
            if name == "verify":
                print("PLAN", [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + sql, args)])
                print("CODE", " ".join(f"{r[0]}/{r[1]}/{r[3]}" for r in db.execute("EXPLAIN " + sql, args)))
            continue
        # Current eligible read/edit grants have 1 or 2 operations, NOT
        # one per header. PK + schema 25 CHECK admit at most five; no
        # such 2-operation assumption for a rejected/distorted head.
        h = 2 * n if name == "grants" else rows
        cap = base + key * n + hit * h
        if vm > cap:
            print("VDBE UNDER", name, vm, cap)
        signature = (name, base, key, hit)
        if signature not in seen or vm >= seen[signature][0]:
            seen[signature] = vm, cap, n, h, prep
    return tuple(sorted(k + v for k, v in seen.items()))


def run():
    assert __debug__
    print("VDBE linked", sqlite3.sqlite_version, "conditional fixed + perKey*K + perHit*H; grants H<=2K eligible / 5K defensive")
    print("VDBE name fixed perKey perHit sampleVM cap K H samplePrepOutside")
    with lab.ob.fixture(6, True) as x:
        x.api = lab.wal.engine("linked")
        lab.work.seed(x, 3)
        lab.baseline(x)
        last = None
        for stats in ("plain", "analyzed"):
            if stats == "analyzed":
                lab.w.old.analyze(x)
            _, _, trace = lab.trial.request(x, x.api, Path(x.path), "linked", lab.truth(x), 100)
            with closing(sqlite3.connect(Path(x.path).as_uri() + "?mode=ro", uri=True, cached_statements=0)) as db:
                db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_QPSG, True)
                out = inspect(db, trace.log)
            if last == out:
                print("VDBE", stats, "same")
            else:
                print("VDBE", stats, "missing", sorted(set(PREFIX) - {r[0] for r in out}))
                for row in out:
                    print("VDBE", *row)
            last = out


if __name__ == "__main__":
    run()
