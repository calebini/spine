"""SPINE-112: program checks and mixed-HTTP controls on a single layout.
Cost-only fixtures; no claim that the narrow writer can reconstruct mixed times.
"""

import sqlite3
from contextlib import ExitStack, closing
from datetime import datetime, timedelta
from unittest.mock import patch

import cost_endpoint as endpoint
import cost_read_envelope as env
from cost_generation import co, el, fence, ob, r, wal
from cost_read_envelope import gen, lab


def stale(ref):
    ddl = next(sql for typ, name, _, sql in ref[0] if typ == "table" and name == "subject_memberships")
    with closing(sqlite3.connect(":memory:", cached_statements=0)) as db:
        db.execute(ddl)
        db.execute(r.DDL)
        db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_QPSG, True)

        def stamp(i):
            return (datetime(2020, 1, 1) + timedelta(minutes=i)).isoformat() + "Z"

        for size in (1, 1000, 10000):
            db.execute("DELETE FROM subject_memberships")
            db.executemany(
                "INSERT INTO subject_memberships VALUES(?,?,?,'member','ended',?,?,1)",
                [(str(i), "a", "person", stamp(i * 2), stamp(i * 2 + 1)) for i in range(size)],
            )
            db.execute("ANALYZE")
            db.executemany(
                "INSERT INTO subject_memberships VALUES(?,?,?,'member','active',?,NULL,1)",
                [(f"fixture{i}", f"g{i // 50}", f"s{i % 50}", ob.AT) for i in range(1000)],
            )
            for tag in ("stale", "refresh"):
                if tag == "refresh":
                    db.execute("ANALYZE")
                for name, sql in (("ordered", env.DATES), ("point", env.POINT)):
                    args = ("z", "s1", ob.AT)
                    eqp = [a[3] for a in db.execute("EXPLAIN QUERY PLAN " + sql, args)]
                    try:
                        cost = env.program_price(db, sql)
                    except (AssertionError, ValueError):
                        cost = "unsupported"
                    ticks = 0

                    def charge():
                        nonlocal ticks
                        ticks += 1
                        return 0

                    db.set_progress_handler(charge, 1)
                    assert not list(db.execute(sql, args))
                    miss = ticks
                    assert list(db.execute(sql, ("g0", "s1", ob.AT)))[0][0] == ob.AT
                    db.set_progress_handler(None, 0)
                    print("DISTRIBUTION", size, tag, name, cost, miss, ticks - miss, eqp)
                    assert name != "ordered" or cost != "unsupported"


class Done(Exception):
    """Stop after the read controls; these manually built projections are not writers."""


def mixed(ref, kind, private=0):
    shape = co.shape
    runner = endpoint if kind == "container" else shape
    original = runner.start
    grow = co.w.grow
    visible = []
    request = shape.request

    def observe(x, tag, **kw):
        page, b, counters = request(x, tag, **kw)
        if tag == "next":
            assert not counters["location_scan"]
            visible.append((page["entries"], page["unplaced_items"], b.proof_rows))
        return page, b, counters

    reports = []

    # Install exactly the same persistent layout. Use independently asserted
    # shape expectations, NOT the point-only projection verifier.
    def manual(x, *, mixed):
        assert mixed
        with (
            ob.tx(x.db),
            patch.object(el.g, "install", el.rebuild),
            patch.object(el.df, "require", lambda role: require(role).replace("df_writer_v1", el.FN)),
        ):
            x.db.execute(r.DDL)
            for sql in co.EXPIRY_DDL.rstrip(";").split(";"):
                x.db.execute(sql)
            el.df.install(x.db, existing=True, project=False)
            assert el.rm.check(x.db)

    require = el.df.require

    class Native(wal.Native):
        def execute(self, sql, args=()):
            rows = super().execute(sql, args)
            if sql == co.env.CAT:
                assert super().execute("SELECT " + el.df.STAMP)[0][0]
            return rows

        def finish(self):
            super().finish()
            terms = gen.costs(self)
            optional = [sum(r.upper(v) for v in self.log if v[0] == phase and v[1] == "optional") for phase in (1, 2)]
            assert max(optional) <= 12500 and not self.tail
            print("PHASES", kind, terms, optional, "reprepare", sum(v[5] for v in self.log))
            reports.append(terms)

    def start(x):
        original(x)
        if private:
            with ob.ib.indexed():
                grow(x, private, ob.PRIVATE)
        stack.enter_context(co.managed(x, ref, mixed=True))
        stack.enter_context(fence.cookie())

    def stop(*args, **kw):
        raise Done

    execute = endpoint.execute

    def before(x, tag, **kw):
        if tag.endswith("/edge-lost"):
            raise Done
        return execute(x, tag, reader=Native, **kw)

    def update(x):
        if not x.api.stat4:
            r.analyze(x)
        else:
            print("Local only: excluded STAT4 build, repeated no-stat control")

    with (
        ExitStack() as stack,
        patch.object(runner, "start", start),
        patch.object(co, "build", manual),
        patch.object(wal, "Native", Native),
        patch.object(endpoint, "execute", before),
    ):
        stack.enter_context(patch.object(co.w.old, "analyze", update))
        stack.enter_context(patch.object(shape, "request", observe))
        try:
            if kind == "container":
                endpoint.run()
            else:
                with co.w.revised(), co.w.fixture(ob.SELF, 0, edge=False, role=False) as x, patch.object(co.w, "grow", stop):
                    shape.mixed(x)
        except Done:
            assert len(reports) == (6 if kind == "container" else 5), len(reports)
        else:
            raise AssertionError("unscoped writer")
    return visible


def run():
    with el.layout():
        ref = co.reference()
        lab.inventory(ref)
        stale(ref)
        mixed(ref, "container")
        controls = []
        for n in (0, 1536, 1537):
            print("PRIVATE", n, flush=True)
            controls.append(mixed(ref, "times", n))
        assert controls[1] == controls[2] and len(controls[1]) == 1
        print("PRIVATE pair equal pinned continuation + proofs")
