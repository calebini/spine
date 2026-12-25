"""Larger STAT4 control. Keep the metered and projected totals separate."""

import ctypes as c
import os
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import native_cost as nc
import plans
from catalog import AT, GROUP, PRIVATE, SELF, bare, fixture, grow
from measurement import sample
from probe import inspect, record

from spine.ledger import preflight
from spine.ledger.calendar_index_migration import _INDEX
from spine.ledger.transactions import LedgerConnection
from spine.web import calendar_read, read_context


def once(x, mode):
    """Only reuse the *same* index expectation on the same live read transaction."""
    seen = []
    checked = []
    assert _INDEX in preflight.expected_schema_objects()

    def admit(db):
        result = preflight.verify_runtime_schema(db)
        assert db.in_transaction and not seen
        seen.append(db)
        return result

    def consume(db):
        assert db.in_transaction and seen.pop() is db
        checked.append(db)

    with patch.object(read_context, "verify_runtime_schema", admit), patch.object(calendar_read, "verify_calendar_index", consume):
        result = sample(x, mode)
    if result[0] is not None:
        assert not seen and len(checked) == 2 and checked[0] is not checked[1]
    return result


def plans_after(x):
    db = nc.P()
    nc.check(nc.open_ro(os.fsencode(x.path), c.byref(db), 1, None))
    try:
        print("first schema read", nc.meter(db, "SELECT format FROM calendar_projection WHERE singleton=1", ()))
        for name in plans.SQL:
            sql = plans.statement(name, 2)
            result = nc.meter(db, sql, [1] * sql.count("?"))
            print(name, result, " | ".join(plans.prove(x.db, name, 2, 1001)))
            assert result[0] <= plans.prepare_allowance(name)
    finally:
        nc.check(nc.close(db))


def two_transactions(x, mode="both", **kwargs):
    """Compare one cold schema load. Never share a transaction or a prepared statement."""
    events = []

    class Counted(LedgerConnection):
        def close(self):
            assert not self.in_transaction
            events.append("end")

    target = Path(x.path).resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(target, uri=True, factory=Counted, cached_statements=0)

    def connect(path, **options):
        assert path == target and options == dict(factory=LedgerConnection, uri=True)
        assert not db.in_transaction
        events.append("begin")
        return db

    driver = SimpleNamespace(connect=connect, Error=sqlite3.Error, OperationalError=sqlite3.OperationalError, Row=sqlite3.Row)
    try:
        with patch.object(read_context, "sqlite3", driver):
            result = sample(x, mode, **kwargs)
        assert events == ["begin", "end"] * 2 and (result[0] is None) == kwargs.get("epoch_race", False)
        return result
    finally:
        sqlite3.Connection.close(db)


def hidden():
    with fixture(GROUP, 40, edge=False) as x:
        other = grow(x, 41, PRIVATE)[0]
        baseline = {}
        for mode in ("empty", "private", "opaque"):
            if mode == "private":
                for i, item in enumerate(x.ids):
                    bare(x, item, other, f"private-{i}")
                    bare(x, other, item, f"in-{i}", "depends_on")
            if mode == "opaque":
                with x.db:
                    x.db.executemany(
                        "INSERT INTO coordination_item_relations VALUES(?,?,?,'part_of','active',?,'owner','{ }')",
                        [(f"opaque-{i}-{j}", s, t, AT) for i, s in enumerate(x.ids) for j, t in enumerate(x.ids) if s != t],
                    )
            with x.db:
                x.db.execute("ANALYZE")
            db = nc.P()
            nc.check(nc.open_ro(os.fsencode(x.path), c.byref(db), 1, None))
            try:
                print(mode, "cold", nc.meter(db, "SELECT format FROM calendar_projection WHERE singleton=1", ()))
            finally:
                nc.check(nc.close(db))
            r, b = once(x, "both")
            if r:
                record("once-" + mode, x, b)
            else:
                print("once-" + mode, "capacity_exceeded", b.steps)
            for extra in (0, 1):
                r, b = two_transactions(x, room=plans.reserve("owner", 160, 1) + extra)
                inspect(x, r, "both", x.ids, [], available=extra > 0)
                assert baseline.setdefault(extra, r) == r
                assert sum(p["core"] + p["core_padding"] for p in b.passes) <= 75000
                if extra:
                    record(f"two-tx-{mode}-{extra}", x, b)
                else:
                    assert all(p["reserved"] == 3165 and p["owner_n"] == 0 for p in b.passes)
                    print(mode, "at fence: unavailable, no seeks", b.steps)


def run(key):
    with fixture(key, 40) as x:
        for size in (40, 1000):
            grow(x, size)
            with x.db:
                x.db.execute("ANALYZE")
            if size == 1000 and key == GROUP:
                plans_after(x)
            for mode in ("links", "both"):
                r, b = sample(x, mode)
                if r is None:
                    print("capacity_exceeded", key, size, mode, b.steps)
                else:
                    record(mode, x, b)
                old = r
                r, b = once(x, mode)
                if old:
                    assert old == r
                inspect(x, r, mode, x.ids, ["edge"])
                record("once-" + mode, x, b)
                print(
                    "start ticks",
                    [p["start_vm"] for p in b.passes],
                    "core with charges fits",
                    sum(p["core"] + p["core_padding"] for p in b.passes) <= 75000,
                )
                second, b = two_transactions(x, mode)
                assert r == second and sum(p["core"] + p["core_padding"] for p in b.passes) <= 75000
                record("two-tx-" + mode, x, b)

        def mutate():
            with x.db:
                x.db.execute("UPDATE ledger_access_state SET access_epoch=access_epoch+1 WHERE singleton_id=1")

        pager = x.calendar.pager
        with patch.object(pager, "read", wraps=pager.read) as read:
            original = pager.__class__.read
            read.side_effect = lambda *a, **kw: original(pager, *a, **{**kw, "before_release": mutate})
            r, b = two_transactions(x, epoch_race=True)
            assert r is None and len(b.passes) == 2
            print("epoch changed between transactions: no release", key)


if __name__ == "__main__":
    hidden()
    for key in (GROUP, SELF):
        run(key)
