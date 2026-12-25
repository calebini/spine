"""SPINE-112: cooperative generation experiment. Synthetic WAL only; no path inputs."""

import ctypes as c
import fcntl
import hashlib
import json
import os
import signal
import sqlite3
import tempfile
import threading
import time
from contextlib import closing, contextmanager
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import cost_read_fence as fence
import cost_read_ready as r
import cost_read_reuse as reuse
from cost_gate import wal
from cost_read_ready import co, el, ob, work
from cost_recovery_ready import canonical
from setup_native import INT, P, S, check

from spine.ledger import sqlite as ledger_sqlite
from spine.web.read_contracts import read_error

SH, EX = fcntl.LOCK_SH, fcntl.LOCK_EX
CAT = "07ed2cef530fd293d86fbde9d1f6b708468bc835b026bbab65b675b83b2c0a7a"


class Withdrawn(Exception):
    pass


@contextmanager
def lock(root, mode):
    # Fixed independent lock, never unlink/recreate it during a rotation.
    with (root / "lease").open("rb") as f:
        fcntl.flock(f, mode | fcntl.LOCK_NB)
        yield


def agent(root, rx, tx):
    # Started before opening fixture DBs or leases. No inherited lock.
    # This process has no SQLite handle from the parent.
    signal.alarm(220)
    while op := os.read(rx, 1):
        try:
            with lock(root, SH if op == b"s" else EX):
                if op == b"s":
                    key = json.loads((root / "published").read_bytes())
                    path = root / key["slot"] / "db"
                    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
                        db.execute("BEGIN")
                        assert db.execute("PRAGMA user_version").fetchone() == (112,)
                        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
                        os.write(tx, b"s")
                        while True:
                            nested = os.read(rx, 1)
                            if nested == b"e":
                                break
                            assert nested in (b"p", b"r")
                            # Do not upgrade the shared descriptor.
                            try:
                                with lock(root, EX):
                                    os.write(tx, b"!")
                            except BlockingIOError:
                                os.write(tx, b"n")
                        db.rollback()
                elif op == b"x":
                    # Simulate loss of the coordinator before publication.
                    (root / "published").replace(root / "withdrawn")
                    os.write(tx, b"x")
                    os._exit(0)
                elif op in (b"r", b"p"):
                    # Stop before doing any work if accidentally admitted.
                    os.write(tx, b"!")
                    continue
                else:
                    assert op == b"?"
            os.write(tx, b"y")
        except BlockingIOError:
            os.write(tx, b"n")


@contextmanager
def contender(root):
    assert threading.active_count() == 1
    (root / "lease").touch(exist_ok=False)
    rx, send = os.pipe()
    recv, tx = os.pipe()
    pid = os.fork()
    if pid == 0:
        try:
            os.close(send)
            os.close(recv)
            agent(root, rx, tx)
            os._exit(0)
        except BaseException:
            os._exit(2)
    os.close(rx)
    os.close(tx)
    reaped = False

    def ask(op, expected):
        nonlocal reaped
        assert not reaped
        os.write(send, op)
        result = os.read(recv, 1)
        assert result == expected, (op, result)
        if op == b"x":
            status = os.waitpid(pid, 0)[1]
            reaped = True
            assert status == 0

    try:
        ask(b"?", b"y")
        yield ask
    finally:
        os.close(send)
        if not reaped:
            assert os.waitpid(pid, 0)[1] == 0
        os.close(recv)


def file_key(path):
    stat = path.stat(follow_symlinks=False)
    assert path.is_file() and not path.is_symlink() and stat.st_nlink == 1
    return [stat.st_dev, stat.st_ino]


def admit(root, ticket):
    try:
        with (root / "published").open("rb") as pub:
            live = pub.read(1025)
        if len(live) > 1024 or live != ticket:
            raise Withdrawn
        token = json.loads(live)
        assert token["slot"] in ("a", "b")
        path = root / token["slot"] / "db"
        if token["key"] != file_key(path) or token["inventory"] != CAT or token["version"] != sqlite3.sqlite_version:
            raise Withdrawn
        return path
    except FileNotFoundError as e:
        raise Withdrawn from e


def deny(root, ticket):
    with lock(root, SH):
        try:
            admit(root, ticket)
        except Withdrawn:
            return
    raise AssertionError("bad generation admitted")


def programs(db, rows):
    # Conditional VDBE-only derivation, excluding schema loading/prepare.
    # The catalog has one straight-line pass and one Next per row.
    ends = []
    for sql in ("BEGIN", "COMMIT", "ROLLBACK"):
        ops = [row[1] for row in db.execute("EXPLAIN " + sql)]
        assert ops == ["Init", "AutoCommit", "Halt", "Goto"], ops
        ends.append(len(ops))
    plan = list(db.execute("EXPLAIN " + co.env.CAT))
    ops = [row[1] for row in plan]
    assert ops == [
        "Init",
        "OpenRead",
        "Rewind",
        "Column",
        "Column",
        "Column",
        "Column",
        "ResultRow",
        "Next",
        "Halt",
        "Transaction",
        "Goto",
    ], ops
    assert [plan[i][3] for i in (0, 2, 8, 11)] == [10, 9, 3, 1]
    assert rows in (709, 710)
    print("PROGRAM catalog", 6 + 6 * rows, "at", rows, "rows; tx upper", ends)


def publish(root, x, ref, slot, *, refresh=False, stats=None):
    # The source is a separate synthetic test fixture, never a service file.
    # Publish a new name (including separate sidecars), or reverify in place.
    with lock(root, EX):
        marker = root / "published"
        if marker.exists():
            marker.replace(root / "withdrawn")
        path = root / slot / "db"
        new = not path.exists()
        if new:
            path.parent.mkdir()
        with closing(sqlite3.connect(path, timeout=0)) as db:
            if new:
                x.db.backup(db)
            assert db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
            if refresh and not x.api.stat4:
                db.execute("ANALYZE")
                if stats:
                    stats(db, ref[1])
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            co.check(db, ref[0])
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            el.audit(db)
            canonical(db)
            programs(db, len(co.env.catalog(db)))
            if not x.api.stat4 and co.env.STATS in co.env.catalog(db):
                co.env.check_stats(db, ref[1])
            ledger = co.preflight.read_ledger_instance_id(db)
            version = db.execute("PRAGMA schema_version").fetchone()[0]
            incarnation = db.execute("SELECT " + el.df.STAMP).fetchone()[0]
            db.rollback()
        # Under trusted private directory custody; no claim about crash
        # durability, external tickets or persistent storage rollback.
        ticket = json.dumps(
            dict(
                ledger=ledger,
                serial=os.urandom(16).hex(),
                slot=slot,
                version=sqlite3.sqlite_version,
                key=file_key(path),
                inventory=CAT,
                incarnation=incarnation,
                cookie=version,
            ),
            sort_keys=True,
        ).encode()
        tmp = root / "pending"
        tmp.write_bytes(ticket)
        tmp.replace(marker)
        assert admit(root, ticket) == path
        return ticket


def attached(db, path):
    # SQLITE_FCNTL_HAS_MOVED on main, Unix VFS. Never infer identity
    # merely from the input path returned by sqlite3_db_filename.
    f = db.api.lib.sqlite3_file_control
    f.argtypes, f.restype = [P, S, INT, P], INT
    moved = INT(-1)
    check(f(db.db, b"main", 20, c.byref(moved)))
    name = db.api.lib.sqlite3_db_filename
    name.argtypes, name.restype = [P, S], S
    assert moved.value == 0 and Path(os.fsdecode(name(db.db, b"main"))) == path


def factory(root, ticket, ask, events, started, stop):
    t = json.loads(ticket)

    class Guarded(wal.Native):
        stop_before_step = True
        done = False

        def __init__(self, api, path, budget):
            self.path = path
            assert admit(root, ticket) == path
            ask(b"r", b"n")
            events.append("before-open")
            budget.deadline = min(budget.deadline, started + budget.bounds["request_milliseconds"] / 1000)
            try:
                super().__init__(api, path, budget)
                attached(self, path)
            except BaseException:
                # The outer request has no registered handle until construction
                # returns. Even a failed open_v2 can transfer ownership.
                if getattr(self, "db", None):
                    check_close = api.close(self.db)
                    assert not check_close, check_close
                    self.db = None
                    events.append("failed-open-closed")
                raise
            if stop == "sweep":
                # Diagnostic guard only. Leave room for an interrupted tail.
                budget.bounds = dict(budget.bounds, core_sql_vm_steps=74900)

        def execute(self, sql, args=()):
            assert not self.done
            if sql.startswith("PRAGMA busy_timeout="):
                sql = "PRAGMA busy_timeout=0"  # nonwaiting; never reset elapsed allowance
            if sql == "PRAGMA main.schema_version":
                attached(self, self.path)
                assert admit(root, ticket) == self.path
                events.append("check" + str(self.phase))
            if sql == co.env.CAT and self.phase == stop:
                # A deliberately lower injection budget, not product policy.
                self.budget.bounds = dict(self.budget.bounds, core_sql_vm_steps=self.budget.steps["core"] + 200)
            if (
                stop == "late"
                and self.phase == 2
                and sql == r.LIVE == getattr(self, "stop_on_future", None)
                and self.budget.count["directory_pairs"] + 1 == self.budget.passes[0]["directory_pairs"]
            ):
                self.budget.bounds = dict(self.budget.bounds, core_sql_vm_steps=self.budget.steps["core"] + 5)
                events.append("late")
            if (
                stop == "late"
                and self.phase == 2
                and sql == r.NEXT
                and not getattr(self, "stop_on_future", None)
                and self.budget.count["directory_pairs"] == self.budget.passes[0]["directory_pairs"]
            ):
                # Last pair, both reused statements live. Not a real threshold.
                self.budget.bounds = dict(self.budget.bounds, core_sql_vm_steps=self.budget.steps["core"] + 5)
                events.append("late")
            if sql == "ROLLBACK":
                ask(b"p", b"n")
                events.append("rollback")
            rows = super().execute(sql, args)
            if sql == "PRAGMA main.schema_version" and rows[0][0] != t["cookie"]:
                raise read_error("admission_unavailable")
            if "FROM ledger_instance_metadata" in sql:
                assert rows[0][2] == t["ledger"]
            if sql == co.env.CAT:
                # VM_STEP only. Do not equate total callback cost to this.
                assert len(rows) in (709, 710) and self.log[-1][4] <= 6 + 6 * len(rows)
                seen = super().execute("SELECT " + el.df.STAMP)
                assert seen[0][0] == t["incarnation"]
                if stop == "manifest":
                    raise read_error("admission_unavailable")
            return rows

        def close(self):
            super().close()
            if self.phase == 2 or self.core_stop:
                self.finish()

        def finish(self):
            if self.done:
                return
            assert self.released and not self.in_transaction
            assert admit(root, ticket) == self.path
            attached(self, self.path)
            ask(b"p", b"n")
            events.append("closing")
            if stop == "busy-close":
                # Real SQLITE_BUSY on close, induced only by a deliberately
                # unstepped constant program. Keep exclusion through drain.
                stmt, tail = P(), S()
                before = self.ticks
                check(self.api.prepare_v2(self.db, b"SELECT 1", -1, c.byref(stmt), c.byref(tail)))
                try:
                    assert self.api.close(self.db) == sqlite3.SQLITE_BUSY
                    ask(b"p", b"n")
                    events.append("busy")
                finally:
                    check(self.api.finalize(stmt))
                ticks = self.ticks - before
                self.log.append((self.phase, "core", ticks, ticks, 0, 0, 0, 0, "SELECT 1", ()))
                attached(self, self.path)
            super().finish()
            self.done = True
            ask(b"r", b"n")
            events.append("closed")
            if stop in ("close", "busy-close"):
                # Error at release after definite physical close. Not a
                # simulation of releasing a still-live SQLite handle.
                raise read_error("admission_unavailable")

    return Guarded


def costs(db):
    core = [v for v in db.log if v[1] == "core"]
    assert sum(r.upper(v) for v in core) <= 75000
    assert sum(r.upper(v) for v in db.log if v[1] == "optional") <= 25000
    assert not any(v[5] for v in db.log)
    assert all(v[4] <= 4 for v in core if v[8] in ("BEGIN", "COMMIT", "ROLLBACK"))
    sums = []
    for phase in (1, 2):
        subset = [v for v in core if v[0] == phase]
        begin = next((i for i, v in enumerate(subset) if v[8] == "SELECT * FROM ledger_access_state WHERE singleton_id=1"), len(subset))
        sums.append(
            (
                sum(map(r.upper, subset)),
                sum(map(r.upper, subset[:begin])),
                sum(v[2] for v in subset),
                sum(r.upper(v) for v in subset if v[8] in ("COMMIT", "ROLLBACK")),
            )
        )
    return sums


def post(x, root, ask, ticket, tag, cache, *, cursor=False, stop=None, overlap=False, write=False, proofs=100):
    events = []
    started = time.monotonic()

    def gap():
        events.append("gap")
        ask(b"r", b"n")
        ask(b"p", b"n")
        if overlap:
            ask(b"s", b"s")
        if write:
            # Distinct writer, not a lane update. The visibility fence
            # must still observe epoch change or the lease is too strong.
            with lock(root, SH), closing(ledger_sqlite.connect(admit(root, ticket), busy_timeout_ms=0)) as db:
                hook = el.Writer(db)
                orig = ob.ib.refresh

                def refresh(db, ids, g):
                    if hook.writing:
                        orig(db, ids, g)

                with patch.object(ob.ib, "refresh", refresh), ob.tx(db, True):
                    for key in ("read", "edit"):
                        ob.revoke(db, key)
                with db.atomic_command(write=False):
                    el.audit(db)
                assert hook.count["grant"] == 2
                events.append("revoked")

    with lock(root, SH):
        path = admit(root, ticket)
        pager = x.calendar.pager
        save = pager.pager._remember

        def remember(*a, **kw):
            assert events[-1] == "closed"
            events.append("remember")
            return save(*a, **kw)

        def available():
            if stop == "sweep":
                return ("ok", "capacity_exceeded")
            if stop == "stale":
                return "invalid_request"
            if stop in ("close", "busy-close", "manifest"):
                return "admission_unavailable"
            return "access_changed" if write else "capacity_exceeded" if stop else "ok"

        with (
            patch.object(x, "path", path),
            patch.object(pager, "config", replace(pager.config, database=path)),
            patch.object(type(pager.pager), "_remember", lambda _self, *args, **kw: remember(*args, **kw)),
            patch.object(r, "shared", reuse.once),
        ):
            page, b, db = r.query(
                x, tag, cache, cursor=cursor, reader=factory(root, ticket, ask, events, started, stop), race=gap, expect=available()
            )
        assert db.done and events.count("closed") == 1 and events.count("before-open") == 1
        assert admit(root, ticket) == path
        db.served = bool(page)
        if page:
            assert stop in (None, "sweep") and not write and b.proof_rows == proofs
            assert "check2" in events and "gap" in events
        else:
            assert stop or write
            assert "remember" not in events
        if stop in (1, 2, "late"):
            assert "rollback" in events and db.core_stop
        if stop == "late":
            assert "late" in events and not db.pair_programs
        if stop == "busy-close":
            assert "busy" in events
        if write:
            assert "revoked" in events
        assert time.monotonic() - started < 5
    if overlap:
        try:
            with lock(root, EX):
                raise AssertionError("peer still reading")
        except BlockingIOError:
            pass
        ask(b"e", b"y")
    ask(b"?", b"y")
    print("LEASE", tag, "next" if cursor else "first", ",".join(events), costs(db), "tail", db.tail)
    return db


def run():
    # Fork the contender while single threaded, before creating
    # any fixture connections or locking the sidecar. No exec or services.
    with tempfile.TemporaryDirectory() as td, el.layout():
        root = Path(td).resolve()
        with contender(root) as ask:
            ref = co.reference()
            assert hashlib.sha256(repr(sorted(ref[0])).encode()).hexdigest() == CAT
            with ob.fixture(19, True) as x:
                work.seed(x, 18)
                with ob.tx(x.db):
                    ob.add_groups(x.db, [(f"aux{i}", ob.AT, ob.T, False, True) for i in range(5)])
                co.start(x)
                with co.managed(x, ref), fence.cookie():
                    h = el.Writer(x.db)
                    r.extra(x, h, [("repeat0", "directory", "hidden", ob.T)])
                    initial = publish(root, x, ref, "a")
                    cache = {}
                    db = post(x, root, ask, initial, "cold", cache, overlap=True)
                    assert db.done
                    for stop in (1, 2, "close", "busy-close"):
                        post(x, root, ask, initial, "fault-" + str(stop), cache, stop=stop)
                    low = publish(root, x, ref, "a", refresh=True)
                    deny(root, initial)
                    print("REVERIFY only" if x.api.stat4 else "REFRESH", "same file; old ticket refused")
                    for c in (False, True):
                        post(x, root, ask, low, "low", cache, cursor=c)
                    # Replace the synthetic WAL as a unit with different physical
                    # files, identical logical facts and 1000 more hidden ties.
                    r.extra(x, h, [(f"repeat{i}", "directory", "hidden", ob.T) for i in range(1, 1001)])
                    new = publish(root, x, ref, "b", refresh=True)
                    deny(root, low)
                    a, z = map(json.loads, (low, new))
                    assert a["key"] != z["key"] and a["ledger"] == z["ledger"] and a["incarnation"] == z["incarnation"]
                    print("REPLACED old ticket refused; same fixture ledger and incarnation; same cookie", a["cookie"] == z["cookie"])
                    # Negative control: matching bodies + unchanged v1 pager
                    # can still recall an old proof with a NEW lease.
                    post(x, root, ask, new, "v1-old-proof-control", cache, cursor=True)
                    pager = x.calendar.pager
                    fresh = {}
                    with (
                        patch.object(pager, "codec", type(pager.codec)(pager.schemas)),
                        patch.object(pager.pager, "_proofs", type(pager.pager._proofs)()),
                    ):
                        post(x, root, ask, new, "retired", cache, cursor=True, stop="stale")
                        for c in (False, True):
                            post(x, root, ask, new, "high", fresh, cursor=c)
                            k = "next" if c else "first"
                            assert fresh[k]["next_cursor"] != cache[k]["next_cursor"]
                            assert {**fresh[k], "next_cursor": None} == {**cache[k], "next_cursor": None}
                        assert fresh["truth"] == cache["truth"]
                        post(x, root, ask, new, "retired-again", cache, cursor=True, stop="stale")
                        post(x, root, ask, new, "high-fault", fresh, cursor=True, stop=2)
                        post(x, root, ask, new, "late-fault", fresh, cursor=True, stop="late")
                        post(x, root, ask, new, "after-fault", fresh, cursor=True)
                        post(x, root, ask, new, "revoke", fresh, cursor=True, write=True)
                    ask(b"x", b"x")
                    deny(root, new)
                    print("LOST COORDINATOR: withdrawal still blocks after process exit")
                    last = publish(root, x, ref, "b")
                    deny(root, new)
                    with lock(root, SH), closing(sqlite3.connect(admit(root, last).as_uri() + "?mode=ro", uri=True)) as verify:
                        verify.row_factory = sqlite3.Row
                        verify.execute("BEGIN")
                        co.check(verify, ref[0])
                        el.audit(verify)
                        assert verify.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0] == ob.epoch(x) + 1
                        verify.rollback()
                    print("RECOVERY reverified and republished; revocation intact")
