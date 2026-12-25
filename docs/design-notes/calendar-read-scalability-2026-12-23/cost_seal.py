"""Join the two disposable labs, not a shipping manifest or writer."""

import hashlib
from contextlib import contextmanager
from unittest.mock import patch

import cost_terms
import cost_vdbe
import writer_gate as writer
from cost_budget import inventory, preflight, terms
from cost_gate import execute, ob, start, trial, w, wal, work
from grant_window import EXPIRY_DDL

from spine.web.read_contracts import read_error


def install(x):
    db = x.db
    with db:
        for stmt in EXPIRY_DDL.rstrip(";").split(";"):
            db.execute(stmt)
        db.execute("CREATE TABLE lab_gate(ready INTEGER)")
        db.execute("INSERT INTO lab_gate VALUES(NULL)")
        assert writer.rm.certify(db, ob.epoch(x))
    assert writer.install(db) == 29
    x.expected += tuple(
        preflight.SchemaObjectExpectation(t, n, hashlib.sha256(sql.encode()).hexdigest())
        for t, n, sql in db.execute(
            "SELECT type,name,sql FROM sqlite_schema WHERE name='lab_gate' OR name LIKE 'wg_%' OR name LIKE 'pilot_grants_%'"
        )
    )
    assert len(x.expected) == 450
    assert inventory(x) == 632
    assert writer.ready(db)


@contextmanager
def sealed():
    check = trial.setup.manifest

    def validate(db, expected):
        check(db, expected)
        if not writer.ready(db):
            raise read_error("admission_unavailable")

    with patch.object(trial.setup, "manifest", validate):
        yield


def combined():
    for k in (16, 18):
        with ob.fixture(19, True) as x:
            work.seed(x, k)
            start(x)
            install(x)
            with sealed():
                first, b, db = execute(x, f"seal/{k}/cold")
                work.validate(x, b, first, work.truth(x))
                nxt, b, db = execute(
                    x, f"seal/{k}/reload", cursor=first["next_cursor"], race=lambda: w.old.analyze(x), expect=("ok", "capacity_exceeded")
                )
                if nxt:
                    work.validate(x, b, nxt, work.truth(x))
                else:
                    assert b.steps["core"] > 75000 and db.tail
                    assert x.db.execute("SELECT sqlite_compileoption_used('ENABLE_STAT4')").fetchone()[0]
                terms("seal/reload", db, b, 20, k, 3)
                for tag, token, prior in (("first", None, first), ("next", first["next_cursor"], nxt)):
                    page, b, db = execute(x, f"seal/{k}/stats/{tag}", cursor=token, expect=("ok", "capacity_exceeded"))
                    if page:
                        work.validate(x, b, page, work.truth(x))
                        assert not prior or prior == page
                    else:
                        assert b.steps["core"] > 75000 and db.tail
                        assert x.db.execute("SELECT sqlite_compileoption_used('ENABLE_STAT4')").fetchone()[0]
                    terms("seal/stats", db, b, 20, k, 3)

                def bypass():
                    # Fault injection on disposable canonical state only. The
                    # operation disappears at unchanged epoch but leaves dirt.
                    epoch = ob.epoch(x)
                    x.db.execute("PRAGMA foreign_keys=OFF")
                    try:
                        with x.db:
                            assert (
                                x.db.execute("DELETE FROM access_grant_operations WHERE grant_id='edit' AND operation='item.edit'").rowcount
                                == 1
                            )
                    finally:
                        x.db.execute("PRAGMA foreign_keys=ON")
                    assert not writer.ready(x.db) and ob.epoch(x) == epoch

                if not page:
                    # Independent seal test after local STAT4 pressure: use
                    # the smaller request. Not a reader retry or workaround.
                    continue
                execute(x, f"seal/{k}/bypass", race=bypass, expect="admission_unavailable")
                execute(x, f"seal/{k}/dirty", expect="admission_unavailable")


class Headroom(wal.Native):
    # Diagnostic only. Four callbacks left before 75k so a normal interrupt
    # at limit+1 and the observed three-step rollback can both fit.
    def __init__(self, api, path, budget):
        super().__init__(api, path, budget)
        budget.bounds = dict(budget.bounds, core_sql_vm_steps=74996)


def cleanup():
    with ob.fixture(19, True) as x:
        work.seed(x, 18)
        start(x)
        install(x)
        # Reproduce the auxiliary-statistics pressure with the actual seal
        # and a second case forcing an assembly-side stop.
        with x.db:
            x.db.execute("CREATE TABLE unrelated(v INTEGER)")
            x.db.execute("INSERT INTO unrelated VALUES(1)")
        prev = 0
        with sealed():
            stat4 = x.db.execute("SELECT sqlite_compileoption_used('ENABLE_STAT4')").fetchone()[0]
            for n in (755, 1360) if stat4 else (755, 1360, 2110):
                with x.db:
                    for i in range(prev, n):
                        x.db.execute(f"CREATE INDEX unrelated{i} ON unrelated(v)")
                prev = n
                w.old.analyze(x)
                _, b, db = execute(x, f"cleanup/{n}", reader=Headroom, expect=("capacity_exceeded", "admission_unavailable"))
                print(
                    "STOP",
                    n,
                    "callbacks",
                    db.ticks,
                    "charged core",
                    b.steps["core"],
                    "tail",
                    db.tail,
                    "last",
                    [(r[0], r[8][:18], r[3], r[4]) for r in db.log[-2:]],
                )
                if db.tail > 3:
                    assert stat4 and b.interrupted
                else:
                    assert b.steps["core"] + db.tail <= 75000
                print(
                    "AUDIT",
                    n,
                    "nonnegative VM/prep residual",
                    sum(max(0, (r[2] or 0) + (r[4] or 0) - r[3]) for r in db.log if r[1] == "core"),
                )
                # Distinct diagnostic: leave a larger sample allowance,
                # not a new product threshold or general interrupt bound.
                if not stat4 or db.tail > 3:
                    _, b, db = execute(x, f"early/{n}", reader=Early, expect="capacity_exceeded")
                    upper = sum(max(r[3], (r[2] or 0) + (r[4] or 0)) for r in db.log if r[1] == "core")
                    print("EARLY", n, "incl tail/max of both meters", upper, "stop phase", db.log[-1][0])
                    assert upper <= 75000


class Early(wal.Native):
    stop_before_step = True

    def __init__(self, api, path, budget):
        super().__init__(api, path, budget)
        budget.bounds = dict(budget.bounds, core_sql_vm_steps=74744)


def run():
    cost_vdbe.run()
    combined()
    cleanup()
    cost_terms.directory()
