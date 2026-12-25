"""SPINE-112 active grants and multi-label trial. Never imported by Spine."""

import contextlib
import io
import sys
from unittest.mock import patch

import measurement
import option_b as ob
import reader_wal as wal
import reader_workload as work
import setup_reserve as old
import setup_window as setup
from option_b import w

from spine.web import calendar_read
from spine.web.read_contracts import read_error


def prior(n):
    return 256 + 26 * n


def ceilings(n, k, h):
    # Derive from the old no-hit UTC point terms. Account for the directory
    # caller slot (non-adopted) and all target x caller pairs, even misses.
    c = old.costs(n, k)
    c["common"] += 32
    c["grant"] += 96 + 174 * h
    c["shared"] = 300 + 30 * 3 * k
    return c


def bounds(n, k, h):
    c = ceilings(n, k, h)
    fixed = sum(c[a] for a in ("common", "grant", "member", "shared"))
    return fixed + c["ranges"] + c["roots"], fixed + c["release"]


@contextlib.contextmanager
def guard(enforce):
    assemble = calendar_read.assemble_context
    witness = measurement.Meter.witness

    def observe(b, kind, *facts):
        if kind == "directory":
            if not hasattr(b, "dir_checks"):
                b.dir_checks = []
            b.dir_checks.append(facts)
        return witness(b, kind, *facts)

    def wrap(s, schemas, result, parents, targets):
        b = s.budget
        n = len(result.entries)
        assert n == b.candidates and not result.unplaced_items
        b.ceil = bounds(n, len(b.keys), b.count["visits"])
        if enforce and sum(b.ceil) > 75000:
            b.refused = True
            raise read_error("capacity_exceeded")
        b.room = 12500 - prior(n)
        assemble(s, schemas, result, parents, targets)

    with (
        work.adapters(),
        patch.object(measurement.Meter, "witness", observe),
        patch.object(calendar_read, "assemble_context", wrap),
        patch.object(measurement, "reserve", old.linkcost),
    ):
        yield


def request(x, api, path, kind, ref, limit=1, token=None, expect=("ok", "capacity_exceeded"), enforce=False, race=None):
    reader = wal.Python if kind == "python" else wal.Native
    with (
        patch.object(setup, "Reader", reader),
        setup.candidate(x, api, path) as handles,
        guard(enforce),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        page, b = w.request(x, "active", limit=limit, cursor=token, expected=expect, race=race)
    (db,) = handles
    assert sum(row[3] for row in db.log) == db.ticks
    assert sum(p["core"] for p in b.passes) == b.steps["core"]
    if page:
        work.validate(x, b, page, ref)
    return page, b, db


def detail(kind, n, k):
    api = setup.library("stock" if kind == "python" else kind)
    with ob.fixture(n, True) as x:
        work.seed(x, k)
        w.old.analyze(x)
        ref = work.truth(x)
        with wal.image(x, api) as (path, _):
            page, b, db = request(x, api, path, kind, ref, 100)
            print(kind, k, b.steps, b.ceil, bool(page))
            for phase, lane, prep, total, vm, replan, scan, rows, sql, args in db.log:
                print(phase, lane[0], prep, total, vm, replan, scan, rows, len(args), " ".join(sql.split())[:73])


if __name__ == "__main__":
    detail(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))
