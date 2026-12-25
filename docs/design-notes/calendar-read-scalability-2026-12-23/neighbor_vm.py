"""Check the exact 3.53.2 owner seek program and independent native counters."""

import ctypes
import os
import sqlite3

import native_cost as nc
import plans
from catalog import GROUP, PRIVATE, fixture, grow
from owned_neighbors import TERMS, bare, revised


def shape(db, n, limit):
    eqp, code = plans.explain(db, "owner", n, limit)
    assert eqp[-1] == "SEARCH n USING PRIMARY KEY (root_id=? AND owner_kind=? AND owner_id=? AND side=?)"
    # Reject any new loop, residual filter, sorter or scan. A miss can
    # execute one final IdxGT; Next loops only on emitted rows.
    prefix = ["Init", "InitCoroutine"] + (["Variable"] * 4 + ["Yield"]) * n
    setup = ["EndCoroutine", "Integer", "OpenRead", "InitCoroutine"]
    driver = ["Yield"] + ["Copy"] * 4 + ["Affinity", "SeekGE"]
    repeat = ["IdxGT"] + ["Column"] * 5 + ["ResultRow", "DecrJumpZero", "Next"]
    ops = prefix + setup + driver + repeat + ["Goto", "Halt", "Transaction", "Goto"]
    assert [r[1] for r in code] == ops
    start = len(prefix) + len(setup)
    fence = start + len(driver)
    end = fence + len(repeat)
    assert code[0][3] == end + 2 and code[-1][3] == 1
    assert code[1][3:5] == (len(prefix) + 1, 2)
    assert code[start][3] == code[end - 2][3] == end + 1
    assert code[fence - 1][3] == code[fence][3] == end
    assert code[fence - 1][5] == code[fence][5] == "4"
    assert code[end - 1][3] == fence and code[end][3] == start
    assert code[len(prefix) + 1][2] == limit
    # Prefix initialization, setup, exhaustion yield, halt + transaction + goto;
    # four variables and yield, driver, final fence and goto; one loop per row.
    assert (2 + len(setup) + 1 + 3, 5 + len(driver) + 2, len(repeat)) == TERMS
    return eqp[-1]


def measure(x, cases, label, stats):
    handle = nc.P()
    nc.check(nc.open_ro(os.fsencode(x.path), ctypes.byref(handle), 1, None))
    try:
        cold = nc.meter(handle, "SELECT format,incarnation FROM calendar_projection WHERE singleton=1", ())
        count = peak = max_vm = 0
        min_slack = None
        for n in range(1, plans.BATCH + 1):
            for limit in (1, 9, 1001):
                search = shape(x.db, n, limit)
                sql = plans.statement("owner", n, limit)
                for key, hits in cases:
                    prep, run, repeat = nc.meter(handle, sql, key * n)
                    rows, ticks, vm, reprepare, _ = run
                    assert rows == min(n * hits, limit)
                    assert run == repeat and ticks == vm and not reprepare
                    bound = TERMS[0] + TERMS[1] * n + TERMS[2] * rows
                    assert vm <= bound and prep <= plans.prepare_allowance("owner"), (key, prep, vm, bound)
                    min_slack = bound - vm if min_slack is None else min(min_slack, bound - vm)
                    count += 1
                    peak, max_vm = max(peak, prep), max(max_vm, vm)
        print(label, stats, "cold", cold[0], "cases", count, "max prepare", peak, "max VM", max_vm, "min slack", min_slack, search)
    finally:
        nc.check(nc.close(handle))


if __name__ == "__main__":
    print("SQLite", sqlite3.sqlite_version)
    with revised(), fixture(GROUP, 40, edge=False) as x:
        first, *middle, last = sorted(x.ids)
        misses = [((value, *GROUP, "out"), 0) for value in ("!", middle[0], "~")]
        for stats in (False, True):
            if stats:
                x.db.execute("ANALYZE")
            measure(x, misses, "empty", stats)
    with revised(), fixture(GROUP, 40, edge=False) as x:
        # Guarantee known first/last positions even with real generated IDs.
        others = grow(x, 1000, PRIVATE)
        first, *middle, last = sorted(x.ids)
        for index, other in enumerate(others):
            bare(x, first, other, f"hidden-{index}")
        for index, other in enumerate(middle[:31]):
            bare(x, first, other, f"edge-{index}")
        for index, other in enumerate(middle[:4]):
            bare(x, last, other, f"last-{index}")
        end = tuple(x.db.execute(
            "SELECT root_id,owner_kind,owner_id,side FROM calendar_neighbor ORDER BY 1 DESC,2 DESC,3 DESC,4 DESC LIMIT 1"
        ).fetchone())
        cases = [
            (("!", *GROUP, "out"), 0), ((first, *GROUP, "in"), 0), (("~", *GROUP, "out"), 0),
            ((first, *GROUP, "out"), 31), ((last, *GROUP, "out"), 4),
            (end, 4 if end[0] == last else 1), ((first, *PRIVATE, "out"), 960),
        ]
        for stats in (False, True):
            if stats:
                x.db.execute("ANALYZE")
            measure(x, cases, "mixed", stats)
