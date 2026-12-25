"""SPINE-112: isolate the remaining ob_slot scan risk under ordinary ANALYZE.

Not a canonical backfill, budget certificate or substitute reader.
"""

import sqlite3
from contextlib import closing

import cost_priced as priced
from cost_reservation import co, el, ob


def run():
    with el.layout():
        ref = co.reference()
        priced.lab.inventory(ref)
    ib = ob.ib
    now = ib.second(ob.BEFORE)
    later = ib.second(ob.T)
    primary = "(kind,who,level,slot)"
    alt_members = f"""SELECT ref FROM ob_slot WHERE {primary} >= (?1,?2,-1,0) AND
             {primary} <= (?1,?2,-1,?3) LIMIT 101"""
    alt_next = f"""SELECT slot FROM ob_slot WHERE {primary} >= (?1,?2,-1,?3+1) AND
             (kind,who,level) <= (?1,?2,-1) ORDER BY kind,who,level,slot LIMIT 1"""
    with closing(sqlite3.connect(":memory:", cached_statements=0)) as db:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_QPSG, True)
        for sql in ib.DDL:
            db.execute(sql)
        db.execute("PRAGMA automatic_index=ON")
        sqls = [ib.MEMBERS.format(101), ib.NEXT, alt_members, alt_next]
        for n in (1, 77, 78, 1000, 10000):
            for count in (1, 2):
                db.execute("DELETE FROM ob_slot")
                # One or two distinct subjects shared across unrelated groups;
                # one posting per membership, not more than two per group.
                db.executemany(
                    "INSERT INTO ob_slot VALUES('directory',?,-1,?,?)",
                    [(f"person{j}", later, f"m{i}-{j}") for i in range(n) for j in range(count)],
                )
                db.execute("ANALYZE")
                stat = db.execute("SELECT stat FROM sqlite_stat1 WHERE idx='ob_slot'").fetchone()[0]
                # Stall the stats, not eligibility: add one current and many
                # same-second and later starts for the key used in the test.
                db.executemany("INSERT INTO ob_slot VALUES('directory','person0',-1,?,?)", [(now, "current"), (later + 1, "after")])
                summary = []
                for sql in sqls:
                    args = ("directory", "person0", now)
                    plan = list(db.execute("EXPLAIN QUERY PLAN " + sql, args))
                    shape = " | ".join(p[3] for p in plan)
                    summary.append("skip" if "ANY(" in shape else "scan" if "SCAN" in shape else "seek")
                    if n == 10000:
                        print("EQP", count, shape)
                    if sql in (alt_members, alt_next):
                        ops = list(db.execute("EXPLAIN " + sql, args))
                        assert [row[5] for row in ops if row[1] == "SeekGE"] == ["4"]
                        assert [row[5] for row in ops if row[1] == "IdxGT"] == ["4" if sql == alt_members else "3"]
                        assert len(plan) == 1 and "SEARCH" in shape and "ANY(" not in shape
                costs = []

                def tick(costs=costs):
                    costs[-1] += 1
                    return 0

                db.set_progress_handler(tick, 1)
                for person in ("other", "person0"):
                    for i, sql in enumerate(sqls):
                        costs.append(0)
                        rows = list(db.execute(sql, ("directory", person, now)))
                        assert rows == ([] if person == "other" else [(later,)] if i % 2 else [("current",)])
                db.set_progress_handler(None, 0)
                print("SLOTS", n, count, stat, summary, "miss then hit", costs)
                for instant in (now - 1, now, later, later + 1):
                    for left, right in zip(sqls[:2], sqls[2:], strict=True):
                        args = ("directory", "person0", instant)
                        a, b = [list(db.execute(q, args)) for q in (left, right)]
                        if len(a) == 101:
                            assert len(b) == 101
                        else:
                            assert sorted(a) == sorted(b)
