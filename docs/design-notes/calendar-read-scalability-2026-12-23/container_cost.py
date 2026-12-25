"""SPINE-112: isolate already-authorized endpoint summaries on a disposable ledger.

From the repository root, PYTHONPATH=src:.:tests .venv/bin/python -B
docs/design-notes/calendar-read-scalability-2026-12-23/container_cost.py
No calendar migration, discovery, authority, paging or release is measured here.
"""

import ctypes
import os
import sqlite3
from unittest.mock import patch

import native_cost as nc
import plans

from spine.ledger.facets import insert_snapshot
from spine.ledger.items import _insert_item_version
from tests.test_calendar_http import AT, CalendarHTTPTests, instant

COLUMNS, ORIGINAL = plans.SQL["summary"]
CASE = "CASE i.item_type WHEN 'event' THEN e.event_status WHEN 'task' THEN t.task_status END AS detail_status"
STRICT = ORIGINAL.replace(CASE, "e.event_status,t.task_status")


def seed(x):
    event = x.appointment("fixture-event", instant(AT))
    task = x.create("fixture-task", "task")
    # Container keys before and after the detail keys exercise both IdxGT
    # misses and SeekGE exhaustion. No public container authoring is assumed.
    containers = {}
    with x.db:
        for i in range(998):
            kind = "project" if i % 2 else "collection"
            prefix = "a" if i < 499 else "z"
            item = f"{prefix}-{i}"
            status = "archived" if i % 4 < 2 else "active"
            containers[item] = (kind, status)
            x.db.execute(
                "INSERT INTO coordination_items VALUES(?,?,1,?,?,?,?)",
                (item, kind, status, AT, AT, AT if status == "archived" else None),
            )
            _insert_item_version(
                x.db, producer="item_create", item_id=item, version=1, title=kind, summary=None,
                source_ref=None, created_at_utc=AT, created_by_subject_id="owner",
            )
            insert_snapshot(x.db, item, 1, [])
    ids = [event, task, *containers]
    for start in range(0, len(ids), 40):
        x.own(*ids[start : start + 40])
    assert max(ids[2:501]) < min(event, task) <= max(event, task) < min(ids[501:])
    return event, task, containers


def shape(db, n, limit):
    # plans.prove bounds the whole consumer body, counting both backwards
    # null-extension jumps once. Only their IfPos tests may repeat.
    plans.prove(db, "summary", n, limit)
    _, code = plans.explain(db, "summary", n, limit)
    ops = [r[1] for r in code]
    driver = ops.index("Yield", ops.index("EndCoroutine"))
    halt = ops.index("Halt")
    assert ops.count("IfPos") == 2 and ops.count("SeekGE") == 4 and not ops.count("Next")
    for pc, op, reg, target, *_ in code:
        if op == "IfPos":
            assert ops[pc + 1 : target] == ["NullRow", "NullRow", "Goto"]
            resume = code[target - 1][3]
            assert code[resume][1:4] == ("Integer", 1, reg)
    if n == 1 and limit == 1001:
        print("driver/halt", driver, halt, "null guards", [r[0] for r in code if r[1] == "IfPos"])
        print(" ".join(ops))


def check(db, path, ids, strict):
    cap = (18, 61, 0) if strict else (20, 67, 0)
    query = STRICT if strict else ORIGINAL
    event, task, containers = ids
    # No model or CLI input. Separate cold open from the statement's prepare.
    handle = nc.P()
    nc.check(nc.open_ro(os.fsencode(path), ctypes.byref(handle), 1, None))
    try:
        nc.meter(handle, "SELECT count(*) FROM sqlite_schema", (), negative=True)
        with patch.dict(plans.SQL, summary=(COLUMNS, query)), patch.dict(plans.VM, summary=cap):
            for item, (kind, status) in containers.items():
                row = db.execute(plans.statement("summary", 1), (item,)).fetchone()
                assert tuple(row) == (item, kind, status, "1", kind, None) + ((None,) if strict else ())
            for item, pair in ((event, ("scheduled", None)), (task, (None, "open"))):
                row = db.execute(plans.statement("summary", 1), (item,)).fetchone()
                assert tuple(row)[5:] == (pair if strict else (pair[0] or pair[1],))
            samples = peak = 0
            for n in range(1, plans.BATCH + 1):
                for limit in (1, 1001):
                    shape(db, n, limit)
                    for item in ("a-0", "a-3", "z-499", "z-502", event, task, "!", "~"):
                        prep, first, repeat = nc.meter(handle, plans.statement("summary", n, limit), [item] * n)
                        rows, ticks, vm, reprepare, _ = first
                        assert rows == (0 if item in ("!", "~") else min(n, limit))
                        assert first == repeat and ticks == vm and reprepare == 0
                        assert vm <= cap[0] + n * cap[1] and prep <= plans.prepare_allowance("summary")
                        samples += 1
                        peak = max(peak, prep)
                        if n in (1, 100) and limit == 1001 and item in ("a-0", "z-499"):
                            print("width", n, item, "prepare", prep, "VM", vm)
            print("strict", strict, "F,K,H", cap, "cells", samples, "max prepare", peak)
    finally:
        nc.check(nc.close(handle))


def malformed(db, event):
    # Discarded corruption control: the original CASE masks a stray detail.
    try:
        db.execute("UPDATE coordination_items SET item_type='project' WHERE item_id=?", (event,))
        sql = plans.statement("summary", 1)
        assert db.execute(sql, (event,)).fetchone()[5] is None
        with patch.dict(plans.SQL, summary=(COLUMNS, STRICT)):
            row = db.execute(plans.statement("summary", 1), (event,)).fetchone()
            assert row[1] == "project" and tuple(row)[5:] == ("scheduled", None)
    finally:
        db.rollback()
    print("malformed container: CASE masks stray event, strict pair exposes mismatch; rolled back")


if __name__ == "__main__":
    assert ORIGINAL != STRICT
    CalendarHTTPTests.setUpClass()
    x = CalendarHTTPTests()
    try:
        x.setUp()
        ids = seed(x)
        for stats in (False, True):
            if stats:
                with x.db:
                    x.db.execute("ANALYZE")
            print(sqlite3.sqlite_version, "ANALYZE", stats)
            for strict in (False, True):
                check(x.db, x.path, ids, strict)
            malformed(x.db, ids[0])
    finally:
        x.doCleanups()
