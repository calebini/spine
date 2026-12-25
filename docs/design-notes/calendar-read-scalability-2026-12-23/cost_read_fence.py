"""Additional targeted gate probes only. Runs under cost_read_ready.extended()."""

import sqlite3
from contextlib import closing, contextmanager
from itertools import product
from unittest.mock import patch

import cost_read_ready as r
from cost_read_ready import co, el, ob, read_error, work


@contextmanager
def cookie():
    # Probe inside each actual transaction. This is a tripwire, not file
    # identity, an ABA detector, or an excuse to omit either full check.
    manifest = co.trial.setup.manifest

    def checked(db, expected):
        assert db.in_transaction
        version = db.execute("PRAGMA main.schema_version").fetchone()[0]
        if db.phase == 1:
            db.schema_cookie = version
        elif db.schema_cookie != version:
            raise read_error("admission_unavailable")
        return manifest(db, expected)

    with patch.object(co.trial.setup, "manifest", checked):
        yield


def report(db, plan):
    rows = [row for row in db.log if r.IDX in row[8]]
    diffs = [row[4] - plan[row[8]] for row in rows]
    print(
        "PAIR max VM excess vs program",
        max(diffs, default="-"),
        "peak prepare",
        max((row[2] for row in rows), default="-"),
        "cookie debit",
        sum(r.upper(row) for row in db.log if "schema_version" in row[8] and row[8].startswith("PRAGMA")),
    )
    assert all(not row[5] and not row[6] for row in rows)
    assert not diffs or max(diffs) <= 0


def cookie_fault(ref):
    with ob.fixture(19, True) as x:
        work.seed(x, 18)
        co.start(x)
        cache = {}
        with co.managed(x, ref) as inspect, cookie():
            if not x.api.stat4:
                r.stress_stats(x, ref)
                assert inspect() == 466

            def churn():
                with closing(sqlite3.connect(x.path)) as admin, admin:
                    admin.execute("CREATE TABLE artificial_cookie(x)")
                    admin.execute("DROP TABLE artificial_cookie")

            for c in (False, True):
                p, b, db = r.query(x, "cookie-baseline", cache, cursor=c)
                assert p and b.proof_rows == 90
                _, b, db = r.query(x, "cookie-churn", cache, cursor=c, race=churn, expect="admission_unavailable")
                assert sum(r.upper(row) for row in db.log if row[1] == "core") <= 75000
                assert not [row for row in db.log if row[0] == 2 and "FROM main.sqlite_schema" in row[8]]
                assert db.released and not db.tail
                report(db, {r.LIVE: 43, r.NEXT: 21})
            # The next fresh connection still admits an unchanged inventory.
            # No production reuse of tickets after offline maintenance.
            r.query(x, "cookie-return", cache, cursor=True)


def directory(ref):
    # A second shape leaves room even if each actual target membership
    # were also debited in addition to the v1 label-proof charges.
    with ob.fixture(5, True) as x:
        work.seed(x, 2)
        with ob.tx(x.db):
            ob.add_groups(x.db, [(f"aux{i}", ob.AT, ob.T, False, True) for i in range(32)])
        co.start(x)
        cache = {}
        with co.managed(x, ref) as inspect, cookie():
            h = el.Writer(x.db)
            r.extra(x, h, [(f"tie{i}-{s}", f"aux{i}", s, ob.T) for i, s in product(range(32), ("hidden", "guest"))])
            print("PAIR conditional reserve", r.shadow(6, 2, 33))
            for n in (100, 101, 1101):
                if n == 101:
                    r.extra(x, h, [("one-more", "directory", "hidden", ob.T)])
                if n == 1101:
                    r.extra(x, h, [(f"repeat{i}", "aux0", "guest", ob.T if i % 2 else ob.LATER) for i in range(1000)])
                for state in ("plain",) if x.api.stat4 else ("real", "dense"):
                    if state == "real":
                        r.analyze(x)
                    elif state == "dense":
                        r.stress_stats(x, ref)
                    print("STAT", state, inspect())
                    plan = r.pair_plan(x)
                    for c in (False, True):
                        if n <= 101 and state != "dense":
                            _, b, _ = r.query(
                                x, f"old-{n}", cache, cursor=c, original=True, expect="ok" if n == 100 else "admission_unavailable"
                            )
                            assert b.passes[0]["directory_hits"] == n
                        p, b, db = r.query(x, f"tight-{n}-{state}", cache, cursor=c)
                        assert p and b.proof_rows == 94
                        assert all(a["directory_hits"] == 3 and a["directory_pairs"] == 102 for a in b.passes)
                        assert b.proof_rows + sum(a["directory_hits"] for a in b.passes) == 100
                        report(db, plan)
            # Same epoch, different per-pair next transition set, with
            # identical aggregate deadline. No global proof reuse.
            r.extra(x, h, [("different", "group", "guest", ob.AFTER)])
            new = work.truth(x)
            assert new[0] == cache["truth"][0][0] and new[1][:2] == cache["truth"][0][1][:2]
            assert new[1][2] != cache["truth"][0][1][2]
            with patch.object(work, "shared", r.shared):
                r.execute(x, "changed-D02", cursor=cache["first"]["next_cursor"], expect="access_changed")
                r.execute(x, "same-second-D02", expect="access_changed")
            # A different issuance second avoids the preserved proof-family collision.
            x.clock = "2026-09-09T23:59:01Z"
            r.query(x, "new-D02", {})
            print("D02 same rights and deadline; real change to set invalidated continuation")


def run():
    with el.layout():
        ref = co.reference()
        cookie_fault(ref)
        directory(ref)
