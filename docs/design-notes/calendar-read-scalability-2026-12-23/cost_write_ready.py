"""SPINE-112: cold locked status-change probe on privately created WAL only.

No paths accepted. The key meter is intentionally narrow: byte lengths of
the active (membership_id,subject_id) input set, not record, page or WAL
cost. All allowances and interruption points are synthetic test inputs.
"""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cost_boundary as b
from cost_boundary import co, el, ew, ledger_sqlite, ob, rg


class Wide(Exception):
    """Known pre-DML refusal, never an interruption/commit notification."""


PREFIX = """SELECT length(CAST(membership_id AS BLOB)), length(CAST(subject_id AS BLOB)),
                   typeof(membership_id),typeof(subject_id)
    FROM subject_memberships INDEXED BY subject_memberships_group_status_idx
    WHERE group_id=? AND status='active' LIMIT ?"""


class Guard(rg.Combined):
    def reserve(self, changes, credits):
        assert changes == {"fan": (False, [])} and self.db._command_write
        # The fixture has one adopted active group to deactivate. Reject any
        # other shape rather than applying a wide-change gate to a direct edit.
        if self.db.execute(el.GROUP, ("fan",)).fetchone()[:4] != (1, 1, 1, 1):
            raise el.df.Fault("not an active adopted preimage")
        self.probe.phase = "prefix"
        # Add group read + length statement + N returned rows + overflow
        # witness to 4 + 6N old posting allowance. No fetching full long IDs.
        room = (credits - 7) // 7
        if room < 0:
            raise el.Blocked
        n = 0
        total = 0
        with closing(self.db.execute(PREFIX, ("fan", room + 1))) as cursor:
            for n, (mid, who, mtype, wtype) in enumerate(cursor, 1):
                if n > room:
                    raise el.Blocked
                if mtype != "text" or wtype != "text" or not mid or not who:
                    raise el.df.Fault("malformed fixture")
                total += mid + who
                if total > self.probe.key_budget:
                    raise Wide
        self.probe.width = total
        self.probe.phase = "reserve"
        super().reserve(changes, credits - 3 - n)
        assert self.history[-1] == [4 + 6 * n] and 7 + 7 * n <= credits
        self.probe.phase = "write"


@contextmanager
def data(ref, width, ended):
    orig = ew.seed

    def seed(x, n, _ended):
        orig(x, n - 1, ended)
        key = "z" * width
        with ob.tx(x.db, True):
            x.db.execute("INSERT INTO subjects VALUES(?,'person','wide','active',?,?)", (key, ob.AT, ob.AT))
            x.db.execute("INSERT INTO subject_memberships VALUES(?,'fan',?,'member','active',?,NULL,1)", (key, key, ob.T))
            ob.member_heads(x.db, [key])

    with patch.object(ew, "seed", seed), b.env(ref, 10) as t:
        yield t


def execute(t, other, catalog, case, credits, key_budget):
    before = ew.state(t.r)
    p = SimpleNamespace(phase="setup", ticks=0, stopped=None, key_budget=key_budget, width=None)
    result = []
    cmd = SimpleNamespace(ctx=t.ctx, x=SimpleNamespace(ok=result.append))

    class Cold(ledger_sqlite.LedgerConnection):
        def __init__(self, *args, **kw):
            super().__init__(*args, **kw)
            self.set_progress_handler(self.charge, 1)
            self.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)

        def charge(self):
            p.ticks += 1
            if (case == "interrupt-prefix" and p.phase == "prefix" or case == "interrupt-seal" and p.phase == "seal") and not p.stopped:
                p.stopped = p.ticks
                return 1
            return 0

    with patch.object(ledger_sqlite, "LedgerConnection", Cold):
        db = ledger_sqlite.connect(t.x.path, busy_timeout_ms=0)
    # Isolate WAL growth in this disposable fixture. Never on a real file.
    assert other.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone() == (0, 0, 0)
    wal = Path(str(t.x.path) + "-wal")
    assert wal.stat().st_size == 0
    with closing(db):
        assert db.getconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE)
        co.check(db, catalog)
        h = Guard(db)
        h.probe = p

        def seal():
            p.phase = "seal"

        h.after = seal
        setup = p.ticks
        p.phase = "admit"
        if case == "busy":
            other.execute("BEGIN IMMEDIATE")
        expect = {"wide": Wide, "rows": el.Blocked}
        try:
            if case in expect:
                with ew.writer.expect(expect[case]):
                    b.flip(cmd, db, h, credits, "disable")
                assert not result
            else:
                b.flip(cmd, db, h, credits, "disable")
                assert len(result) == 1
                if case == "commit":
                    assert result[0]["ok"]
                else:
                    assert not result[0]["ok"] and "environment_failure" in str(result[0]), result
                    if case == "busy":
                        assert not h.history and p.phase == "admit"
                    else:
                        assert p.stopped
        finally:
            other.rollback()
        assert not db.in_transaction and not h.tickets
        done = p.ticks
        size = wal.stat().st_size
        # Lock must be available even before closing the failed writer.
        other.execute("BEGIN IMMEDIATE")
        other.rollback()
    assert p.ticks == done
    ew.verify(t.r)
    if case == "commit":
        assert t.r.execute("SELECT status FROM subject_groups WHERE group_id='fan'").fetchone()[0] == "inactive"
        assert p.width == key_budget
    else:
        assert before == ew.state(t.r)
    print("LOCKED", case, credits, key_budget, setup, done - setup, done - p.stopped if p.stopped else "-", size)
    return done - setup, size


def prefix_programs(db):
    """VDBE execution only. Verify this loop shape; not compile/I/O costs."""
    for label, sql in (("sizes", PREFIX), ("ids", el.ROSTER)):
        traces = []
        for args in (("absent", 11), ("fan", 1), ("fan", 10), ("fan", 11)):
            program = list(db.execute("EXPLAIN " + sql, args))
            names = [row[1] for row in program]
            assert names.count("IdxGT") == names.count("Next") == names.count("SeekGE") == 1
            start = names.index("IdxGT")
            end = names.index("Next")
            assert program[end][3] == start and names[start - 1] == "SeekGE"
            assert names[end - 2 : end] == ["ResultRow", "DecrJumpZero"]
            assert program[start][3] > end and program[end - 1][3] > end
            assert set(names[start + 1 : end - 2]) <= {"DeferredSeek", "Column", "Function", "Cast"}
            assert names[0] == "Init" and names[-1] == "Goto" and program[-1][3] == 1
            assert names[end + 1] == "Halt" and program[0][3] == end + 2
            assert set(names[1:start] + names[end + 2 : -1]) <= {
                "OpenRead",
                "String8",
                "Integer",
                "Variable",
                "IsNull",
                "Affinity",
                "Transaction",
                "MustBeInt",
                "IfNot",
                "SeekGE",
            }
            assert all(row[3] > row[0] for row in program if row[1] in ("IsNull", "IfNot", "SeekGE"))
            # At most one successful iteration per returned row. Count an
            # extra terminal IdxGT, even on an empty range or LIMIT exit.
            per = end - start + 1
            fixed = len(names) - per + 1
            list(db.execute(sql, args))
            with b.rm.meter(db) as count:
                n = len(list(db.execute(sql, args)))
            assert n == (0 if args[0] == "absent" else min(args[1], 10))
            # Callbacks can include prepare/reprepare even on a reused
            # statement. Record any excess rather than treating this
            # execution-only bound as a full reservation.
            traces.append(f"{count[0]}/{fixed}+{per}*{n}({count[0] - fixed - per * n:+d})")
        print("WARM", label, "callbacks/opcode-bound(delta) miss/one/limit/end", *traces)


def run():
    with el.layout():
        ref = co.reference()
        print("LOCKED case credits keyAllowance setup apply afterInterrupt WALbytes")
        sizes = []
        for width, ended in ((7, 0), (7, 1000), (8192, 0)):
            limit = 9 * 14 + width * 2
            with data(ref, width, ended) as t, closing(sqlite3.connect(t.x.path, timeout=0)) as other:
                print("DATA width ended", width, ended)
                if width == 7 and not ended:
                    plan = [r[3] for r in other.execute("EXPLAIN QUERY PLAN " + PREFIX, ("fan", 11))]
                    assert any("SEARCH" in r and "subject_memberships_group_status_idx" in r for r in plan)
                    print("PREFIX", *plan)
                    prefix_programs(other)
                    for case in ("busy", "interrupt-prefix", "interrupt-seal"):
                        execute(t, other, ref[0], case, 77, limit)
                execute(t, other, ref[0], "rows", 76, limit)
                execute(t, other, ref[0], "wide", 77, limit - 1)
                sizes.append(execute(t, other, ref[0], "commit", 77, limit))
        assert sizes[2][1] > sizes[0][1]
        print("STATUS 10 fixed heads; pooled credits and key byte gates held; callbacks do not price WAL")
