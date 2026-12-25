"""Cross-phase and denial controls for the same disposable Option B lab."""

import argparse
import ctypes as c
import os
from collections import Counter
from unittest.mock import patch

import option_b_paging as paging
import setup_window as w
from setup_native import P, Reader, check, library


def page(controls=paging.run):
    # Keep one original file: the real provisioning and race controls
    # must change the file observed by the reader between transactions.
    api = library("stock")
    read = w.ob.read

    def controlled(x, *args, **kwargs):
        with w.candidate(x, api, x.path) as handles:
            result, b = read(x, *args, **kwargs)
        (db,) = handles
        assert sum(row[3] for row in db.log) == db.ticks
        return result, b

    with patch.object(w.ob, "read", controlled):
        controls()


def rights():
    # Exact current-grant checks outside the zero-hit reservation matrix.
    def controls():
        w.ob.WRITER.writerow(["case", "roots", "limit", "outcome", "proofs", "core_total", "optional_total", "deadline", *w.ob.FIELDS])
        w.ob.pair(46, 1)
        w.ob.pair(40, 7)
        w.ob.pair(8, 1, True)
        w.ob.pair(8, 7, True)
        w.ob.delta()

    page(controls)


def refresh(api, path):
    # External fixture writer, no path input. Same library as this reader.
    assert path.name == "input.sqlite" and path.is_file() and not api.stat4
    h = P()
    check(api.open_v2(os.fsencode(path), c.byref(h), 2, None))
    try:
        stmt = P()
        check(api.prepare_v2(h, b"ANALYZE", -1, c.byref(stmt), None))
        try:
            assert api.step(stmt) == 101
        finally:
            check(api.finalize(stmt))
    finally:
        check(api.close(h))


def reload():
    api = library("alt")
    with w.ob.fixture(30) as x:
        w.seed(x, 19)
        w.more(x)
        for tag in ("new", "repeat"):
            if tag == "repeat":
                w.w.old.analyze(x)
            with w.image(x, api) as path:

                def race(path=path):
                    refresh(api, path)

                with w.candidate(x, api, path) as handles, w.reserve.reservation(True):
                    result, b = w.ob.read(x, "key-" + tag, 1, race=race)
                db = handles[0]
                print(tag, db.ticks, b.ceil, [(r[:8]) for r in db.log if "sqlite_schema" in r[8] or r[5]])
                assert result
                w.reserve.validate(db, b, 30, 19, 1)


class Diagnostic:
    """Separate EXPLAIN handle, never used to serve or admit a request."""

    interrupted = False
    phase = "diagnostic"

    def __init__(self):
        self.steps = Counter()

    def progress(self):
        self.steps["diagnostic"] += 1
        return 0


def plans():
    api = library("alt")
    with w.ob.fixture(30) as x:
        w.seed(x, 13)
        w.more(x)
        w.w.old.analyze(x)
        with w.image(x, api) as path:
            page, b, db = w.request(x, api, path, enforce=True)
            assert page
            meter = Reader(api, path, Diagnostic())
            print("SQLite", api.version, "STAT4", api.stat4, "QPSG on. First occurrence per SQL shape.")
            print("phase/charge, prepare, callbacks, VM, replans, fullscan steps, rows, args, bytecode, backward loops; EQP")
            seen = set()
            try:
                for tx, lane, prep, total, vm, replan, scan, rows, sql, args in db.log:
                    q = " ".join(sql.split())
                    if q in seen or not q.startswith(("WITH", "SELECT")):
                        continue
                    seen.add(q)
                    plan = [r[3] for r in meter.execute("EXPLAIN QUERY PLAN " + sql, args)]
                    program = meter.execute("EXPLAIN " + sql, args)
                    loops = [(r[1], r[0], r[2], r[3]) for r in program if r[1] in ("Prev", "Next", "IdxNext", "VNext")]
                    print(tx, lane, prep, total, vm, replan, scan, rows, len(args), len(program), loops, q[:38], "; ".join(plan))
                    assert not any("AUTOMATIC" in line for line in plan)
                    if "ob_slot" in q:
                        assert any("USING PRIMARY KEY" in p and "slot" in p for p in plan)
            finally:
                meter.finish()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    args = argparse.ArgumentParser()
    args.add_argument("case", choices=("paging", "reload", "plans", "rights"))
    {"paging": page, "reload": reload, "plans": plans, "rights": rights}[args.parse_args().case]()
