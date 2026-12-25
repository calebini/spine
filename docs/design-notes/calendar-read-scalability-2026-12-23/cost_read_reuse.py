"""SPINE-112: two programs per directory pass, not a result or connection cache."""

from unittest.mock import patch

import cost_read_fence as fence
import cost_read_ready as r
from cost_read_ready import co, el, ob, work
from setup_native import INT, P, check

uncached = r.shared


def once(directory, targets):
    db = directory.db
    assert db.in_transaction and not getattr(db, "pair_programs", None)
    db.reset_pair, db.clear_pair = db.api.lib.sqlite3_reset, db.api.lib.sqlite3_clear_bindings
    for func in (db.reset_pair, db.clear_pair):
        func.argtypes, func.restype = [P], INT
    db.pair_programs = {r.LIVE: None, r.NEXT: None}
    try:
        return uncached(directory, targets)
    finally:
        before = db.ticks
        results = [db.api.finalize(p) for p in db.pair_programs.values() if p]
        db.pair_programs.clear()
        for rc in results:
            check(rc)
        assert before == db.ticks


def run():
    for extra in (0, 5):
        trial(extra)


def trial(extra):
    with el.layout():
        ref = co.reference()
        with ob.fixture(19, True) as x:
            work.seed(x, 18)
            if extra:
                with ob.tx(x.db):
                    ob.add_groups(x.db, [(f"aux{i}", ob.AT, ob.T, False, True) for i in range(extra)])
            co.start(x)
            cache = {}
            with co.managed(x, ref) as inspect, fence.cookie():
                h = el.Writer(x.db)
                for n in (1, 1001):
                    r.extra(x, h, [(f"repeat{i}", "directory", "hidden", ob.T) for i in (range(1) if n == 1 else range(1, 1001))])
                    if not x.api.stat4:
                        r.analyze(x)
                    print("STAT", inspect())
                    plan = r.pair_plan(x)
                    for fn in (once, uncached):
                        with patch.object(r, "shared", fn):
                            for c in (False, True):
                                p, b, db = r.query(
                                    x,
                                    f"k18+d{extra}/{n}/{fn.__name__}",
                                    cache,
                                    cursor=c,
                                    expect="ok" if fn is once else ("ok", "capacity_exceeded"),
                                )
                                if not p:
                                    print("NEGATIVE refusal", extra, n, c, db.tail)
                                    continue
                                assert b.proof_rows == 90 + 2 * extra
                                assert [row[0] for row in db.log if row[8] == "PRAGMA main.schema_version"] == [1, 2]
                                assert all(a["directory_hits"] == 19 and a["directory_pairs"] == 54 + 3 * extra for a in b.passes)
                                assert not getattr(db, "pair_programs", None)
                                for phase in (1, 2):
                                    rows = [row for row in db.log if row[0] == phase and r.IDX in row[8]]
                                    assert len(rows) == 108 + 6 * extra
                                    positive = [row[2] for row in rows if row[2]]
                                    assert len(positive) == (2 if fn is once else len(rows))
                                    print("PHASE", phase, "positive preps", len(positive), "total", sum(positive), "peak", max(positive))
                                fence.report(db, plan)
                x.clock = ob.T
                # Stop at the existing cursor deadline. Never publish under
                # the old proof, nor choose one of the tied current heads.
                with patch.object(work, "shared", once):
                    r.execute(x, "expired", cursor=cache["first"]["next_cursor"], expect="access_changed")
                    r.execute(x, "ambiguous", expect="admission_unavailable")
