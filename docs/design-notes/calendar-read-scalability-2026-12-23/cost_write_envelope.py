"""SPINE-112 whole-command observations; synthetic, separately created WALs only.

No input paths. Instrument actual v4 plan/apply and group upsert with the lab
roster and posting checks. Measure from before a fresh connection through
close, not dispatch of any transport. Diagnostics use independent connections.
The structural gate is deliberately NOT a VM, storage or lock-time price.
"""

import hashlib
import sqlite3
import struct
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cost_boundary as b
import cost_write_ready as locked
import cost_writer_proof as fixture
from cost_recovery_ready import canonical, snapshot

CAT = "07ed2cef530fd293d86fbde9d1f6b708468bc835b026bbab65b675b83b2c0a7a"
PHASES = ("setup", "admit", "prefix", "reserve", "write", "publish", "seal", "finish", "tail", "close")


class Gate(b.rg.Combined):
    """Add a pooled, locked-or-snapshot preflight to the existing trial.

    Count group classification once per group. Only broaden to a roster
    length prefix if the group's active/adopted posting lane changes.
    Bytes here count the old full roster key pairs ONLY; not the command
    body, candidate IDs, existing planner reads or DML bytes.
    """

    def reserve(self, changes, credits):
        assert self.db.in_transaction and bool(self.db._command_write) == self.p.write
        p = self.p
        p.phase = "prefix"
        need = sum(3 + 6 * len(ids) for _, ids in changes.values())
        if need > credits:
            raise b.el.Blocked
        extra = len(changes)
        for gid, (status, ids) in sorted(changes.items()):
            row = self.db.execute(b.el.GROUP, (gid,)).fetchone()
            if not row or row[:2] != row[2:4] or not row[4]:
                raise b.el.df.Fault("bad group preimage")
            old = b.el.lane(*row[:2])
            new = b.el.lane(row[0] if status is None else status, row[1] or bool(ids))
            if old == new:
                continue
            # One length seek + witness, one ID seek + witness.
            need += 4
            extra += 2
            per = 6 + bool(old) + bool(new)
            if need > credits:
                raise b.el.Blocked
            room = min(100, (credits - need) // per)
            with closing(self.db.execute(locked.PREFIX, (gid, room + 1))) as cursor:
                for i, (mid, who, mtype, wtype) in enumerate(cursor, 1):
                    if i > room:
                        raise b.el.Blocked
                    if mtype != "text" or wtype != "text" or not mid or not who:
                        raise b.el.df.Fault("malformed fixture")
                    p.width += mid + who
                    if p.width > p.byte_room:
                        raise locked.Wide
                    extra += 1
                    need += per
        p.phase = "reserve"
        super().reserve(changes, credits - extra)
        assert need == extra + sum(self.history[-1]) <= credits
        p.need = need
        p.phase = "write"

    def flush(self):
        self.p.phase = "publish"
        super().flush()
        self.p.phase = "finish"


def connection(p):
    class Cold(b.ledger_sqlite.LedgerConnection):
        def __init__(self, *args, **kw):
            super().__init__(*args, **kw)
            self.set_progress_handler(self.charge, 1)
            self.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)

        def charge(self):
            p.steps[p.phase] += 1
            if p.stop == p.phase and not p.interrupted:
                p.interrupted = sum(p.steps.values())
                p.phase = "finish"
                return 1
            return 0

        def execute(self, sql, *args, **kw):
            p.submitted += 1
            if sql == "BEGIN IMMEDIATE":
                start = time.monotonic_ns()
                try:
                    cur = super().execute(sql, *args, **kw)
                finally:
                    p.wait = time.monotonic_ns() - start
                p.lock = start
                return cur
            cur = super().execute(sql, *args, **kw)
            if sql == b.rg.ROSTER:
                # The stock planner fetches SELECT * before the posting
                # guard runs. Count bytes of its first two relevant keys.
                def observe(cursor, row):
                    record = sqlite3.Row(cursor, row)
                    p.planner += sum(len(record[k].encode()) for k in ("membership_id", "subject_id"))
                    return record

                cur.row_factory = observe
            return cur

    return Cold


def wal(path, page):
    """Physical frames in a freshly truncated synthetic WAL, not VFS I/O."""
    size = path.stat().st_size
    if not size:
        return 0, 0, 0
    assert (size - 32) % (page + 24) == 0
    seen = set()
    commits = 0
    with path.open("rb") as f:
        assert struct.unpack_from(">I", f.read(32), 8)[0] == page
        for _ in range((size - 32) // (page + 24)):
            pg, end = struct.unpack_from(">II", f.read(24))
            seen.add(pg)
            commits += bool(end)
            f.seek(page, 1)
    return size, len(seen), commits


def tree(db):
    if not db.execute("SELECT sqlite_compileoption_used('ENABLE_DBSTAT_VTAB')").fetchone()[0]:
        return {}
    return {
        name: (leaves, interior, overflow)
        for name, leaves, interior, overflow in db.execute("""SELECT name,
            SUM(pagetype='leaf'),SUM(pagetype='internal'),SUM(pagetype='overflow')
            FROM dbstat GROUP BY name""")
    }


def invoke(t, db, h, body, credits):
    ctx = replace(t.ctx, ledger=db)
    if body is None:
        result = []
        cmd = SimpleNamespace(ctx=ctx, x=SimpleNamespace(ok=result.append))
        b.flip(cmd, db, h, credits, "status")
        return result[0]
    apply = "plan" in body
    with b.rg.candidate(h, apply=body if apply else None, credits=credits):
        return b.handle("web_access.apply" if apply else "web_access.plan", body, ctx)


def measure(t, other, catalog, tag, body, credits, byte_room=0, *, expect="ok", busy=None, stop=None, spill=False):
    """Time includes Python instrumentation. Diagnostic setup/oracles excluded."""
    before = snapshot(t.r)
    old = tree(other)
    page = other.execute("PRAGMA page_size").fetchone()[0]
    assert other.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone() == (0, 0, 0)
    path = Path(str(t.x.path) + "-wal")
    assert path.stat().st_size == 0
    if busy is not None:
        other.execute("BEGIN IMMEDIATE")
    p = SimpleNamespace(
        write=body is None or "plan" in body,
        phase="setup",
        steps=dict.fromkeys(PHASES, 0),
        byte_room=byte_room,
        width=0,
        need=0,
        interrupted=None,
        stop=stop,
        submitted=0,
        planner=0,
        wait=0,
        lock=0,
    )
    try:
        start = time.monotonic_ns()
        with patch.object(b.ledger_sqlite, "LedgerConnection", connection(p)):
            db = b.ledger_sqlite.connect(t.x.path, busy_timeout_ms=busy or 0)
        with closing(db):
            if spill:
                db.execute("PRAGMA cache_size=8")
                assert db.execute("PRAGMA cache_spill").fetchone()[0]
            b.co.check(db, catalog)
            h = Gate(db)
            h.p = p

            def seal():
                p.phase = "seal"

            h.after = seal
            p.phase = "admit"
            try:
                result = invoke(t, db, h, body, credits)
                code = result.get("error", {}).get("code", "ok")
            except (b.el.Blocked, locked.Wide) as exc:
                result = None
                code = type(exc).__name__
            returned = time.monotonic_ns()
            p.phase = "tail"
            assert not db.in_transaction and not h.tickets
            assert code == expect, (tag, result)
            assert bool(p.interrupted) == bool(stop)
            if busy is not None:
                assert not p.lock and not h.history
            elif p.write:
                assert p.lock
            p.phase = "close"
        closed = time.monotonic_ns()
    finally:
        other.rollback()
    # Competing writer can acquire and fresh readers can reconstruct after
    # every close. This checkpoint is not part of the command or its price.
    other.execute("BEGIN IMMEDIATE")
    other.rollback()
    size, pages, commits = wal(path, page)
    changed = p.write and code == "ok" and not result.get("replayed")
    assert commits == int(changed)
    assert (snapshot(t.r) != before) == changed
    if changed:
        assert p.need == credits and p.width == byte_room
    with closing(sqlite3.connect(t.x.path, timeout=0)) as fresh:
        fresh.row_factory = sqlite3.Row
        fresh.execute("BEGIN")
        canonical(fresh)
        b.el.audit(fresh)
        assert fresh.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    new = tree(other)
    grew = {k: (v, new[k]) for k, v in old.items() if new[k][0] > v[0]}
    total = sum(p.steps.values())
    lock = returned - p.lock if p.lock else 0
    print(
        "COMMAND",
        tag,
        code,
        *p.steps.values(),
        "total",
        total,
        "postInterrupt",
        total - p.interrupted if stop else "-",
        "submitted",
        p.submitted,
        "rosterBytes",
        p.planner,
        p.width,
        "credits",
        p.need,
        "walBytes/distinct/marks",
        size,
        pages,
        commits,
        "us begin/lockedUpper/close/all",
        p.wait // 1000,
        lock // 1000,
        (closed - returned) // 1000,
        (closed - start) // 1000,
    )
    if grew:
        print("LEAVES", tag, "before->after leaf/internal/overflow", grew)
    return result, size, total, p.planner, grew


def one(ref, width):
    with fixture.data(ref, 100, width=width) as t, closing(sqlite3.connect(t.x.path, timeout=0)) as other:
        t.version = 4

        def call(tag, *args, **kw):
            return measure(t, other, ref[0], f"{width}-{tag}", *args, **kw)

        n = 99 * 14 + 2 * width
        plan = b.request(t, [b.revoke()])
        proposal, _, _, read, _ = call("revoke-plan", plan, 9)
        assert read == n
        req = b.body(proposal, "member")
        if width == 7:
            call("grow", b.request(t, [b.create()]), 9, expect=b.CAP)
            stale = b.body(call("peer-plan", b.request(t, [b.role(2, "admin")]), 9)[0], "peer")
            for wait in (0, 4):
                call(f"busy{wait}", req, 9, expect="environment_failure", busy=wait)
        call("revoke", req, 9)
        assert len(b.roster(t.r)) == 99 and "fan0001" not in b.roster(t.r)
        if width == 7:
            call("stale", stale, 9, expect="access_changed")
            assert call("replay", req, 0)[0]["replayed"]
        # Status preflight under the actual write lock after the revoke.
        call("status-short", None, 700, n - 15, expect="Wide")
        call("status", None, 700, n - 14)
        return read


def pair(ref, width, spill, refresh=False):
    with fixture.data(ref, 100, width=width, pair=True) as t, closing(sqlite3.connect(t.x.path, timeout=0)) as other:
        t.version = 4
        if refresh:
            assert not other.execute("SELECT sqlite_compileoption_used('ENABLE_STAT4')").fetchone()[0]
            other.execute("ANALYZE")
            assert b.co.env.catalog(other) == ref[0] | {b.co.env.STATS}
            print("FRESH stat1", b.co.env.check_stats(other, ref[1]))
        print("CONTROL width/cache8/refreshed", width, spill, refresh)

        def call(tag, *args, **kw):
            return measure(t, other, ref[0], f"pair-{width}-{tag}", *args, **kw, spill=spill)

        n = 199 * 14 + 2 * width
        ops = [dict(operation="set", membership_id="alt-owner", role="admin", expected_revision="1"), b.create("new0"), b.revoke()]
        plan = b.request(t, ops)
        call("short", plan, 1631, n, expect="Blocked")
        proposal, _, _, read, _ = call("plan", plan, 1632, n)
        assert read == n and proposal["can_apply"]
        req = b.body(proposal, "adopt")
        call("short-locked", req, 1631, n, expect="Blocked")
        call("byte-locked", req, 1632, n - 1, expect="Wide")
        if spill:
            for stage in ("prefix", "publish", "seal"):
                call("stop-" + stage, req, 1632, n, stop=stage, expect="environment_failure")
        _, size, total, _, grew = call("adopt", req, 1632, n)
        assert b.roster(t.r, "alt")["owner"] == "admin"
        fan = b.roster(t.r)
        assert len(fan) == 100 and "new0" in fan and "fan0001" not in fan
        assert call("replay", req, 0)[0]["replayed"]
        return size, total, bool(grew)


def stale(ref):
    """Isolate the old provisioning roster SQL on the matching table
    and all its indexes. No FK graph, locks, writer or synthetic stats.
    """
    stock = b.rg.ROSTER
    indexed = stock.replace(" WHERE", " INDEXED BY subject_memberships_group_status_idx WHERE")
    insert = "INSERT INTO subject_memberships VALUES(?,?,?,?,?,?,?,1)"
    with closing(sqlite3.connect(":memory:", cached_statements=0)) as db:
        rows = [r for r in ref[0] if r[2] == "subject_memberships" and r[0] in ("table", "index") and r[3]]
        for *_, sql in sorted(rows, reverse=True):
            db.execute(sql)
        db.execute(insert, ("first", "g", "x", "member", "ended", b.ob.AT, b.ob.T))
        db.execute("ANALYZE")
        db.executemany(insert, [(f"h{i}", "g", f"s{i}", "member" if i else "owner", "active", b.ob.AT, None) for i in range(100)])
        for stage in ("tiny", "stale", "fresh"):
            if stage == "stale":
                db.executemany(insert, [(f"z{i}", "g", f"p{i}", "member", "ended", b.ob.AT, b.ob.T) for i in range(1000)])
            if stage == "fresh":
                db.execute("ANALYZE")
            answers = []
            for q in (stock, indexed, b.el.ROSTER, locked.PREFIX):
                args = ("g",) if q in (stock, indexed) else ("g", 101)
                plan = db.execute("EXPLAIN QUERY PLAN " + q, args).fetchone()[3]
                with b.rm.meter(db) as cnt:
                    found = sorted(db.execute(q, args))
                assert len(found) == 100
                answers.append(found)
                print("ROSTER", stage, len(answers), cnt[0], plan)
            assert answers[0] == answers[1] and [r[0] for r in answers[0]] == [r[0] for r in answers[2]]
        return not db.execute("SELECT sqlite_compileoption_used('ENABLE_STAT4')").fetchone()[0]


def run():
    with b.el.layout():
        ref = b.co.reference()
        assert hashlib.sha256(repr(sorted(ref[0])).encode()).hexdigest() == CAT
        print("COMMAND phases (callbacks):", *PHASES)
        print("DIRECT stock planner key bytes", one(ref, 7), one(ref, 8192))
        print("PAIR WAL/callbacks/leaf growth", pair(ref, 7, False), pair(ref, 8192, False), pair(ref, 8192, True))
        if stale(ref):
            print("REFRESHED PAIR", pair(ref, 7, False, refresh=True))
