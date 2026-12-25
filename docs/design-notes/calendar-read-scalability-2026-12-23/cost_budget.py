"""SPINE-112: cold and reservation counterexamples, disposable schemas only."""

import hashlib
from collections import Counter

import reader_target
from cost_gate import execute, ob, start, trial, w, work

from spine.ledger import preflight


def inventory(x):
    db = x.db
    names = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'")}
    compiled = {o.name for o in preflight.expected_schema_objects()}
    proposed = {o.name for o in x.expected}
    assert compiled < proposed and proposed == names, (sorted(names - proposed), sorted(proposed - names))
    rows = [tuple(r) for r in db.execute("SELECT type,name,sql FROM sqlite_schema ORDER BY name")]
    # Upper envelope for a normal full ANALYZE: one row per secondary index
    # and at most one per table (including WITHOUT ROWID primary keys).
    max_stats = sum(t in ("table", "index") for t, _, _ in rows)
    print(
        "MANIFEST compiled,trial,total,stat1Ceiling,hash",
        len(compiled),
        len(proposed),
        len(rows),
        max_stats,
        hashlib.sha256(repr(rows).encode()).hexdigest(),
    )
    print("PLUS", sorted(proposed - compiled))
    return len(rows)


def terms(name, db, b, n, k, h):
    costs = [Counter(), Counter()]
    caps = trial.ceilings(n, k, h)
    for tx, lane, _prep, total, _vm, _replan, _scan, _rows, sql, args in db.log:
        if lane != "core":
            continue
        key = reader_target.component(tx, lane, " ".join(sql.split()), list(args))
        costs[tx - 1][key] += total
    for i, c in enumerate(costs):
        print(
            "TERM",
            name,
            i + 1,
            " ".join(f"{key}={value}/{caps[key]}" for key, value in sorted(c.items())),
            "excess",
            dict(c - Counter(caps)),
        )


def cold():
    with ob.fixture(19, True) as x:
        work.seed(x, 18)
        start(x)
        inventory(x)
        before = work.truth(x)
        plain, b, db = execute(x, "cold/first")
        work.validate(x, b, plain, before)
        terms("cold", db, b, 20, 18, 3)
        nxt, _, _ = execute(x, "cold/next", cursor=plain["next_cursor"])
        p, b, db = execute(
            x, "cold/reprepare", cursor=plain["next_cursor"], race=lambda: w.old.analyze(x), expect=("ok", "capacity_exceeded")
        )
        assert work.truth(x) == before
        if p:
            assert p == nxt
            work.validate(x, b, p, before)
        else:
            assert b.steps["core"] > 75000
        terms("reload", db, b, 20, 18, 3)
        print("RELOAD schema/stat1", *[x.db.execute("SELECT count(*) FROM " + t).fetchone()[0] for t in ("sqlite_schema", "sqlite_stat1")])
        # Include the draft expiry controls and a proxy for the +30 schema
        # records/+2 stat1 rows in the test writer seal. Not final DDL!
        from grant_window import EXPIRY_DDL

        with x.db:
            for stmt in EXPIRY_DDL.rstrip(";").split(";"):
                x.db.execute(stmt)
            for i in range(2):
                x.db.execute(f"CREATE TABLE sensitivity{i}(v INTEGER)")
                x.db.execute(f"INSERT INTO sensitivity{i} VALUES(0)")
            for i in range(28):
                x.db.execute(f"CREATE TRIGGER sensitivity_t{i} AFTER DELETE ON sensitivity0 BEGIN SELECT 1; END")
        x.expected = tuple(
            (
                *x.expected,
                *(
                    preflight.SchemaObjectExpectation(t, n, hashlib.sha256(sql.encode()).hexdigest())
                    for t, n, sql in x.db.execute(
                        "SELECT type,name,sql FROM sqlite_schema WHERE name LIKE 'sensitivity%' OR name LIKE 'pilot_grants_%'"
                    )
                ),
            )
        )
        assert len(x.expected) == 450
        w.old.analyze(x)
        for tag in ("expanded", "reload"):
            p, b, db = execute(
                x, "proxy/" + tag, race=(lambda: w.old.analyze(x)) if tag == "reload" else None, expect=("ok", "capacity_exceeded")
            )
            if p:
                assert p == plain
            terms(tag, db, b, 20, 18, 3)
        # A non-colliding object is permitted by the runtime preflight.
        # Counterfactual worlds differ only in a fixture-local auxiliary row.
        with x.db:
            x.db.execute("CREATE TABLE unrelated(v INTEGER)")
            for i in range(755):
                x.db.execute(f"CREATE INDEX unrelated{i} ON unrelated(v)")
        for phase in ("empty", "one"):
            if phase == "one":
                with x.db:
                    x.db.execute("INSERT INTO unrelated VALUES(1)")
            w.old.analyze(x)
            assert before == work.truth(x)
            print("EXTRAS", phase, *[x.db.execute("SELECT count(*) FROM " + t).fetchone()[0] for t in ("sqlite_schema", "sqlite_stat1")])
            for pg, token in (("first", None), ("next", plain["next_cursor"])):
                p, b, db = execute(x, "extra/" + phase + "/" + pg, cursor=token, expect=("ok", "capacity_exceeded"))
                if p:
                    assert p == (nxt if token else plain)
                else:
                    assert b.steps["core"] > 75000
                    print("STOP", b.steps["core"], "cleanup", db.tail, "last", [(r[8][:18], r[3], r[4]) for r in db.log[-2:]])
                terms(phase, db, b, 20, 18, 3)


def authority():
    for k, h in [(2, 42), (2, 99), (2, 100), (18, 3), (18, 6)]:
        with ob.fixture(5) as x:
            start(x)
            with ob.tx(x.db):
                ob.add_groups(x.db, [(f"g{i}", ob.AT, ob.AT, True, True) for i in range(k - 2)])
                ob.batch(x.db, [(f"g{i}", x.ids[0], ob.SELF, ob.AT, None, "edit") for i in range(h)])
            w.old.analyze(x)
            ref = ob.oracle(x.db, x.clock, targets=("other",))
            page, b, db = execute(x, f"active/{k}/{h}", expect=("ok", "capacity_exceeded"))
            assert bool(page) == (2 * (5 + k + h + 1) <= 100)
            if page:
                assert all(p["rights"] == ref and p["visits"] == h for p in b.passes)
            terms("contrib", db, b, 5, k, h)
    for count in (1, 9, 10, 101):
        with ob.fixture(5, True) as x:
            work.seed(x, 2)
            start(x)
            with ob.tx(x.db):
                ob.add_groups(x.db, [(f"aux{i}", ob.AT, ob.AT, False, True) for i in range(count)])
            w.old.analyze(x)
            p, b, db = execute(x, f"directory/{count}", expect="capacity_exceeded" if count == 101 else "ok")
            if p:
                ref = work.truth(x)
                assert [r["rights"] for r in b.passes] == [ref[0], ref[0]] and b.dir_checks == [ref[1], ref[1]]
            terms("directory", db, b, 6, 2, 3)


def run():
    cold()
    authority()
