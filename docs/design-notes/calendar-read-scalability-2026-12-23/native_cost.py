"""SPINE-112: separate compilation callbacks from executed instructions.

Requires Python's SQLite extension to export the public SQLite C API. No
Python object addresses: open the fixture separately, read-only. Repeated
keys deliberately stress the same branch, not calendar cardinality.
"""

import _sqlite3
import ctypes as c
import hashlib
import os
import re
import sqlite3
from datetime import date

import plans

from spine.core.canonical_json import canonical_json_bytes
from spine.timezones import capture_zone
from tests.test_application_calendar_read import civil
from tests.test_calendar_http import CalendarHTTPTests

lib = c.CDLL(_sqlite3.__file__)
P, INT, S = c.c_void_p, c.c_int, c.c_char_p
Callback = c.CFUNCTYPE(INT, P)


def api(name, *args, result=INT):
    func = getattr(lib, "sqlite3_" + name)
    func.restype, func.argtypes = result, args
    return func


open_ro = api("open_v2", S, c.POINTER(P), INT, S)
close = api("close", P)
progress = api("progress_handler", P, INT, Callback, P, result=None)
prepare = api("prepare_v2", P, S, INT, c.POINTER(P), c.POINTER(S))
bind_text = api("bind_text", P, INT, S, INT, P)
bind_int = api("bind_int64", P, INT, c.c_int64)
status = api("stmt_status", P, INT, INT)
step, reset, finalize = (api(name, P) for name in ("step", "reset", "finalize"))


def check(rc):
    if rc:
        raise RuntimeError(f"SQLite result {rc}")


def meter(db, sql, args, *, negative=False):
    ticks = 0

    @Callback
    def count(_):
        nonlocal ticks
        ticks += 1
        return 0

    stmt = P()
    progress(db, 1, count, None)
    try:
        check(prepare(db, sql.encode(), -1, c.byref(stmt), None))
        compile_ticks = ticks
        for i, value in enumerate(args, 1):
            check(bind_int(stmt, i, value) if isinstance(value, int) else bind_text(stmt, i, value.encode(), -1, P(-1)))
        runs = []
        for _ in range(2):
            ticks = rows = 0
            while (rc := step(stmt)) == 100:  # SQLITE_ROW
                rows += 1
            if rc != 101:  # SQLITE_DONE
                raise RuntimeError(f"step: {rc}")
            # FULLSCAN_STEP, SORT, AUTOINDEX, VM_STEP, REPREPARE; reset for second execution.
            scan, sort, auto, vm, recompile = (status(stmt, op, 1) for op in range(1, 6))
            assert (negative or not scan) and not sort and not auto, (sql, scan, sort, auto)
            runs.append((rows, ticks, vm, recompile, scan))
            check(reset(stmt))
        return compile_ticks, *runs
    finally:
        progress(db, 0, Callback(), None)
        check(finalize(stmt))


def seed(x):
    lo = (date(2026, 12, 1).toordinal() - 1) * 86400
    local = civil("2026-12-01", "local_instant", "Etc/UTC")
    event = x.appointment("event", dict(local, local_time="00:00:00"), dict(local, local_time="00:00:02"))
    t = "2026-12-01T00:00:00Z"
    task = x.create("task", "task", due_anchor=dict(anchor_kind="utc_window", window_start_utc=t, window_end_utc=t))
    x.own(event, task)
    edge = x.connect(task, event)
    plans.install(x.db)
    lane = ("subject", "owner", "live")
    zone = capture_zone("Etc/UTC")
    pins = canonical_json_bytes([["Etc/UTC", local["timezone_database_version"], zone.sha256, str(len(zone.data))]])
    pin = hashlib.sha256(pins).hexdigest()
    with x.db:
        x.db.execute("INSERT INTO calendar_owner_stamp VALUES('subject','owner',1)")
        x.db.execute("INSERT INTO calendar_zone_set VALUES(?,?,?,?,?,1)", (*lane, pin, pins))
        x.db.execute("INSERT INTO calendar_item VALUES(?,1,'subject','owner',1,'live','stable',?,'utc',?,?)", (event, pin, lo, lo + 2))
        x.db.execute("INSERT INTO calendar_item VALUES(?,1,'subject','owner',1,'live','evaluate','',NULL,NULL,NULL)", (task,))
        x.db.execute("INSERT INTO calendar_cover VALUES(?,?,?,?,'utc',0,?,?)", (*lane, pin, lo + 1, event))
        x.db.executemany(
            "INSERT INTO calendar_neighbor VALUES(?,'subject','owner',?,0,?,1,?)", [(task, "out", event, edge), (event, "in", task, edge)]
        )
    return {
        "stamp": lane[:2],
        "directory": lane,
        "evaluate": lane,
        "fallback": (*lane, pin),
        "start": (*lane, pin, "utc", lo, lo + 1),
        "cover": (*lane, pin, "utc", 0, lo + 1),
        "check": (event,),
        "owner": (task, "subject", "owner", "out"),
        "pair": (task, event),
        "verify": (edge,),
        "summary": (event,),
        "summary-task": (task,),
    }


def controls(db, fixture, cases):
    """Unpinned rowid plans, uncast watermark, and parameterized LIMIT before/after ANALYZE."""
    for name in ("check", "verify", "summary", "owner"):
        sql = plans.statement(name, 1)
        args = cases[name] + ((0,) if name == "owner" else ())
        original = re.sub(r" INDEXED BY sqlite_autoindex_\w+", "", sql).replace("CAST(? AS INTEGER)", "?")
        for variant, query in (("original", original), ("candidate", sql)):
            eqp = [r[3] for r in fixture.db.execute("EXPLAIN QUERY PLAN " + query, args) if r[3].startswith(("SEARCH ", "SCAN "))]
            print(variant, name, eqp, meter(db, query, args, negative=variant == "original"))
        if name == "verify":
            print("original bound LIMIT", meter(db, original.replace("LIMIT 1001", "LIMIT ?"), (*args, 1001), negative=True))


def probe(fixture, cases):
    db = P()
    check(open_ro(os.fsencode(fixture.path), c.byref(db), 1, None))  # SQLITE_OPEN_READONLY
    try:
        print(
            "first schema read: prepare, (rows, step ticks, VM, reprepare, scan) x 2",
            meter(db, "SELECT format FROM calendar_projection WHERE singleton=1", ()),
        )
        controls(db, fixture, cases)
        print("shape n prepare_max VM(before hit after) VM(hit LIMIT 1); first and last widths")
        observed = cells = 0
        for case, key in cases.items():
            name = case.split("-")[0]
            for n in range(1, plans.BATCH + 1):
                for limit in (1, 1001):
                    plans.prove(fixture.db, name, n, limit)
                samples = []
                for first, limit in (("!", 1001), (key[0], 1001), ("~", 1001), (key[0], 1)):
                    args = (first, *key[1:]) * n + ((0,) if name == "owner" else ())
                    cold, run, repeat = meter(db, plans.statement(name, n, limit), args)
                    rows, ticks, vm, recompile, _ = run
                    assert rows == (min(n, limit) if first == key[0] or name == "stamp" else 0)
                    assert run == repeat and ticks == vm and recompile == 0, (case, n, cold, run, repeat)
                    allowance = plans.prepare_allowance(name)
                    assert cold <= allowance and vm <= plans.reserve(name, n, rows) - allowance
                    observed = max(observed, cold)
                    cells += 1
                    samples.append((cold, vm))
                if n in (1, plans.BATCH):
                    print(case, n, max(p for p, _ in samples), *(v for _, v in samples))
        print("candidate cells", cells, "max prepare", observed, "fullscan/sort/autoindex/reprepare all zero")
    finally:
        check(close(db))


if __name__ == "__main__":
    CalendarHTTPTests.setUpClass()
    fixture = CalendarHTTPTests()
    try:
        fixture.setUp()
        cases = seed(fixture)
        print(sqlite3.sqlite_version, "without statistics")
        probe(fixture, cases)
        with fixture.db:
            fixture.db.execute("ANALYZE")
        print(sqlite3.sqlite_version, "after ANALYZE")
        probe(fixture, cases)
    finally:
        fixture.doCleanups()
