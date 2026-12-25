"""SPINE-112: cold and invalidation discriminators, synthetic files only."""

import ctypes as c
import io
import sqlite3
import tempfile
import time
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import cost_generation as gen
import cost_reservation as lab
from cost_generation import co, el, ob, work
from setup_native import INT, P, Reader, S, check

QUERY = (
    "SELECT membership_id FROM subject_memberships INDEXED BY ready_pairs "
    "WHERE group_id=? AND status='active' ORDER BY subject_id,starts_at_utc LIMIT ?"
)
PROFILE = c.CFUNCTYPE(INT, c.c_uint, P, P, P)


class Debit:
    interrupted = False
    phase = "core"
    bounds = {"request_milliseconds": 5000}
    deadline = float("inf")

    def __init__(self, cut=None):
        self.cut = cut
        self.steps = {"core": 0}

    def progress(self):
        self.steps["core"] += 1
        self.interrupted = self.steps["core"] == self.cut
        return int(self.interrupted)


class Cold(Reader):
    stop_before_step = True


def inspect_load(api, path, tag, n, s):
    db = Cold(api, path, Debit())
    traces = []
    profile = api.lib.sqlite3_trace_v2
    profile.argtypes = [P, c.c_uint, PROFILE, P]
    text = api.lib.sqlite3_sql
    text.argtypes = [P]
    text.restype = S

    @PROFILE
    def track(event, ctx, stmt, duration):
        traces.append(((text(stmt) or b"")[:72], api.stmt_status(stmt, 4, 0)))
        return 0

    check(profile(db.db, 2, track, None))
    try:
        # Measure prepare vs identical warm prepare. No SQL from trace callback.
        for _ in range(2):
            db.execute(QUERY, ("group", 2))
        a, b = db.log
        print(
            "LOAD",
            tag,
            n,
            s,
            "prep",
            a[2],
            b[2],
            "delta",
            a[2] - b[2],
            "residual",
            a[2] - b[2] - 7 * n - 5 * s,
            "exec",
            a[4],
            b[4],
            "profile",
            traces[:4],
        )
        assert a[4] == b[4] and not a[5] and not b[5] and len(traces) >= 2
    finally:
        db.finish()
    for cut in (1, max(2, a[2] // 2), max(3, a[2] - 1)):
        db = Cold(api, path, Debit(cut))
        try:
            db.execute(QUERY, ("group", 2))
            raise AssertionError("interrupted prepare returned a result")
        except sqlite3.OperationalError:
            assert db.core_stop and not db.in_transaction and db.log[-1][7] == 0
            print("CUT", tag, cut, "prep/callback/vm/tail", *db.log[-1][2:5], db.tail)
        finally:
            db.finish()


def stale(api, path, writer):
    # OUTSIDE generation discipline, on purpose. Detect what the driver
    # would silently spend, and distinguish legacy refusal from retry.
    for legacy in (False, True):
        db = Cold(api, path, Debit())
        prep = api.lib.sqlite3_prepare if legacy else api.prepare_v2
        prep.argtypes = api.prepare_v2.argtypes
        stmt = P()
        try:
            check(prep(db.db, QUERY.encode(), -1, c.byref(stmt), None))
            reset = api.lib.sqlite3_reset
            reset.argtypes = [P]
            reset.restype = INT
            binds = []
            for g, count in (("x", 1), ("group", 2), ("x" * 128, 101), ("group", 1)):
                before = db.ticks
                check(api.bind_text(stmt, 1, g.encode(), -1, P(-1)))
                check(api.bind_int64(stmt, 2, count))
                while (rc := api.step(stmt)) == 100:
                    pass
                assert rc == 101
                check(reset(stmt))
                binds.append((db.ticks - before, api.stmt_status(stmt, 4, 1), api.stmt_status(stmt, 5, 1)))
            assert not any(t[-1] for t in binds)
            writer.execute("CREATE INDEX injected_mismatch ON subjects(subject_id)")
            before = db.ticks
            rc = api.step(stmt)
            replans = api.stmt_status(stmt, 5, 0)
            vm = api.stmt_status(stmt, 4, 0)
            end = api.finalize(stmt)
            stmt = P()
            print("BYPASS", int(legacy), binds, "step/end/reprepare/charged/vm", rc, end, replans, db.ticks - before, vm)
            if legacy:
                assert (rc, end, replans) == (sqlite3.SQLITE_ERROR, sqlite3.SQLITE_SCHEMA, 0)
            else:
                assert rc == 100 and replans == 1
        finally:
            if stmt:
                api.finalize(stmt)
            db.finish()
            writer.execute("DROP INDEX IF EXISTS injected_mismatch")


def failed(root, ask, x, ticket):
    with gen.lock(root, gen.SH):
        path = gen.admit(root, ticket)
        for opened in (False, True):
            events = []
            cls = gen.factory(root, ticket, ask, events, time.monotonic(), None)
            open_v2 = x.api.open_v2

            def reject(p, ptr, flags, vfs, opened=opened, open_v2=open_v2):
                assert flags == 1
                return open_v2(p if opened else p + b".absent", ptr, flags, vfs)

            with patch.object(x.api, "open_v2", reject), patch.object(gen, "attached", side_effect=gen.Withdrawn):
                try:
                    cls(x.api, path, Debit())
                    raise AssertionError("unexpected registration")
                except (gen.Withdrawn, RuntimeError) as err:
                    assert isinstance(err, gen.Withdrawn) == opened
                    assert events == ["before-open", "failed-open-closed"], events
                    print("OPEN", str(err) or "attachment withdrawn", events)
            ask(b"p", b"n")
    ask(b"?", b"y")


def run():
    with tempfile.TemporaryDirectory() as td, el.layout():
        root = Path(td).resolve()
        with gen.contender(root) as ask:
            ref = co.reference()
            lab.inventory(ref)
            with ob.fixture(5, True) as x:
                work.seed(x, 3)
                co.start(x)
                with co.managed(x, ref):
                    with redirect_stdout(io.StringIO()):
                        ticket = gen.publish(root, x, ref, "a")
                    failed(root, ask, x, ticket)
                    # Only private, UNPUBLISHED synthetic source from here.
                    with closing(sqlite3.connect(x.path, isolation_level=None)) as writer:
                        assert writer.execute("PRAGMA journal_mode").fetchone() == ("wal",)
                        states = ("plain",) if x.api.stat4 else ("plain", "real", "wide", "zero", "skew", "ones")
                        for tag in states:
                            if tag == "real":
                                writer.execute("ANALYZE")
                            elif tag != "plain":
                                lab.fill(tag, writer, ref[1])
                            n = writer.execute("SELECT COUNT(*) FROM sqlite_schema").fetchone()[0]
                            s = writer.execute("SELECT COUNT(*) FROM sqlite_stat1").fetchone()[0] if tag != "plain" else 0
                            inspect_load(x.api, x.path, tag, n, s)
                        stale(x.api, x.path, writer)
