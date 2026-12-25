"""SPINE-112 disposable setup budget controls; see calendar-read-scalability.md."""

import contextlib
import csv
import hashlib
import sqlite3
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import measurement
import option_b as ob
import setup_reserve as reserve
from option_b import w
from setup_native import Reader, library

from spine.ledger import preflight
from spine.web import calendar_read, read_context
from spine.web.read_contracts import read_error


def manifest(db, expected):
    # Fetch all rows ONCE per transaction, including autoindexes and
    # non-required sqlite_stat* objects. No trust transfer between snapshots.
    actual = {}
    for kind, name, sql in db.execute("SELECT type,name,sql FROM sqlite_schema"):
        if name in actual:
            raise read_error("admission_unavailable")
        actual[name] = (kind, sql)
    for obj in expected:
        kind, sql = actual.get(obj.name, (None, None))
        if obj.object_type != kind or not sql or hashlib.sha256(sql.encode()).hexdigest() != obj.definition_sha256:
            raise read_error("admission_unavailable")
    version = db.execute("SELECT MAX(schema_version) FROM ledger_schema").fetchone()[0]
    if version != preflight.CURRENT_SCHEMA_VERSION:
        raise read_error("admission_unavailable")
    preflight.read_ledger_instance_id(db)


@contextlib.contextmanager
def candidate(x, api, path):
    observed = []
    handles = []

    class Meter(measurement.Meter):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.reason = ""
            self.transition = None
            observed.append(self)

        @contextlib.contextmanager
        def active(self, db):
            db.current_setup = False
            try:
                with super().active(db):
                    self.count["setup"] = db.setup
                    yield
            finally:
                self.count["core"] += db.setup

    def connect(target, **kw):
        assert target == Path(x.path).resolve().as_uri() + "?mode=ro" and kw["uri"]
        if not handles:
            handles.append(Reader(api, path, observed[0]))
        db = handles[0]
        assert db.released and not db.in_transaction
        db.phase += 1
        db.released = False
        db.current_setup = True
        db.setup = 0
        return db

    def verify(db):
        b = observed[0]
        start = db.ticks
        assert db.in_transaction
        manifest(db, x.expected)
        b.count["manifest"] = db.ticks - start
        db.checked = b.count

    def checked(db):
        assert db.in_transaction and db.checked is observed[0].count

    @contextlib.contextmanager
    def trial(case, cap, duplicate, connectors):
        assert case is x and not duplicate and connectors == 1
        driver = SimpleNamespace(connect=connect, Error=sqlite3.Error, OperationalError=sqlite3.OperationalError, Row=sqlite3.Row)
        try:
            with (
                patch.object(read_context, "sqlite3", driver),
                patch.object(read_context, "verify_runtime_schema", verify),
                patch.object(calendar_read, "verify_calendar_index", checked),
                patch.object(measurement, "Meter", Meter),
            ):
                yield
        finally:
            for db in handles:
                db.finish()
                assert db.released, (db.log[-1][:8], db.log[-1][8][:70], db.ticks, db.tail, db.budget.interrupted)

    with patch.object(w.old, "trial", trial):
        yield handles


@contextlib.contextmanager
def image(x, api):
    # Independent input generation, never a request-side ledger copy.
    # This fixture does not change between assembly and release.
    if api.stat4:
        yield x.path
    else:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "input.sqlite"
            with contextlib.closing(sqlite3.connect(path)) as copy:
                x.db.backup(copy)
                assert copy.execute("PRAGMA journal_mode=DELETE").fetchone()[0] == "delete"
            yield path


def request(x, api, path, limit=1, token=None, mode="both", expected=("ok", "capacity_exceeded"), enforce=False, edge=1):
    sink = SimpleNamespace(writerow=lambda _: None)
    with candidate(x, api, path) as handles, patch.object(ob, "WRITER", sink), reserve.reservation(enforce):
        r, b = ob.read(x, "key", limit, expected=expected, token=token, mode=mode)
    (db,) = handles
    assert sum(row[3] for row in db.log) == db.ticks
    assert sum(p["core"] for p in b.passes) == b.steps["core"]
    if r:
        assert db.phase == 2 and all(row[5] == 0 and row[3] >= row[4] for row in db.log)
        if not api.stat4:
            reserve.validate(db, b, len(x.ids), len(b.keys), edge)
    return r, b, db


def seed(x, k):
    with ob.tx(x.db):
        ob.add_groups(x.db, [("pending", ob.LATER, ob.AT, True, True)])
        ob.batch(x.db, [("first", x.extra[0], ob.SELF, ob.T, None, "read")])
    with ob.tx(x.db, True):
        ob.add_groups(x.db, [(f"extra{i}", ob.AT, ob.AT, True, True) for i in range(2, k)])


def more(x):
    with ob.tx(x.db):
        ob.add_groups(x.db, [(f"more{i}", ob.LATER, ob.AT, True, True) for i in range(1000)])
        ob.batch(x.db, [("more" + str(i), x.extra[1], ob.SELF, ob.LATER, None, "read") for i in range(1000)])


def detail(engine, k):
    api = library(engine)
    with ob.fixture(30) as x:
        seed(x, k)
        more(x)
        w.old.analyze(x)
        with image(x, api) as path:
            page, b, db = request(x, api, path)
            print(engine, k, b.steps, bool(page))
            for phase, lane, prep, total, vm, replan, scan, rows, sql, args in db.log:
                print(phase, lane[0], prep, total, vm, replan, scan, rows, len(args), " ".join(sql.split())[:72])


WRITER = csv.writer(sys.stdout, lineterminator="\n")


def headers():
    WRITER.writerow(
        [
            "family",
            "roots",
            "keys",
            "engine",
            "case",
            "stats1",
            "stats4",
            "request",
            "outcome",
            "proofs",
            "core",
            "optional",
            "assembly",
            "release",
            "load",
            "prepare",
            "vm",
            "replans",
            "tail",
            "reserved_core",
            "links",
        ]
    )


def stats(x):
    tables = {r[0] for r in x.db.execute("SELECT name FROM sqlite_schema WHERE name IN ('sqlite_stat1','sqlite_stat4')")}
    return tuple(
        x.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] if table in tables else 0 for table in ("sqlite_stat1", "sqlite_stat4")
    )


def measure(x, k, edge, tag, base, api):
    n = len(x.ids)
    epoch = ob.epoch(x)
    assert base.setdefault("epoch", epoch) == epoch
    engine = "stock" if api.stat4 else "alt"
    family = "links" if not edge else "permissions"
    sizes = stats(x)
    reserve_core = sum(reserve.ceilings(n, k))
    with image(x, api) as path:
        # Without a denial the admitted page itself supplies the cursor.
        # For a refused shape, seed the same-codec family under actual-only
        # accounting on the raw path to test continuation as well.
        def one(which, token=None, limit=1, guard=True):
            enforce = not api.stat4 and guard
            r, b, db = request(x, api, path, limit=limit, token=token, enforce=enforce, edge=edge)
            assert all(not row[6] or "sqlite_schema" in row[8] for row in db.log)
            outcome = "ok" if r else "reserve" if getattr(b, "refused", False) else "vm" if b.steps["core"] > 75000 else "proof"
            load = sum(row[2] for row in db.log if "sqlite_schema" in row[8])
            links = r["entries"][0]["sections"]["linked_items"]["availability"] if r else "-"
            WRITER.writerow(
                [
                    family,
                    n,
                    k,
                    engine,
                    tag,
                    *sizes,
                    which,
                    outcome,
                    b.proof_rows,
                    b.steps["core"],
                    b.steps["optional"],
                    b.passes[0]["core"],
                    b.passes[1]["core"] if len(b.passes) == 2 else "-",
                    load,
                    sum(row[2] for row in db.log) - load,
                    sum(row[4] for row in db.log),
                    sum(row[5] for row in db.log),
                    db.tail,
                    reserve_core if enforce else "-",
                    links,
                ]
            )
            if r:
                assert b.proof_rows == 2 * (n + k + 1) and b.transition == (ob.T if edge else ob.LATER)
                assert r == base.setdefault((limit, bool(token)), r)
                if which == "full":
                    assert len(r["entries"]) == n
                if k <= 12:
                    assert links == "available"
                if links == "available" and not edge:
                    assert r["link_map"] == {"relations": [], "endpoints": []}
                assert db.ticks == sum(row[2] + row[4] for row in db.log)
            else:
                assert not r
                if enforce:
                    assert outcome == "reserve" and reserve_core > 75000
                else:
                    assert outcome == "vm"
            return r

        first = one("first")
        if first is None and (1, False) not in base:
            assert not api.stat4
            first = one("witness", guard=False)
        token = base[1, False]["next_cursor"]
        nxt = one("next", token)
        assert bool(nxt) == (first is not None and (api.stat4 or reserve_core <= 75000))
        if k in (2, 9, 11) and not api.stat4:
            one("full", limit=100)
        sys.stdout.flush()


def matrix(x, k, edge, tag, base):
    # Same pager, ledger contents, clock, admission state and codec.
    # Both builds must agree on every successful response, even token bytes.
    for name in ("alt", "stock"):
        measure(x, k, edge, tag, base, library(name))


def permissions(n, k):
    with ob.fixture(n) as x:
        seed(x, k)
        base = {}
        matrix(x, k, 1, "plain", base)
        w.old.analyze(x)
        matrix(x, k, 1, "one", base)
        more(x)
        matrix(x, k, 1, "unrefreshed", base)
        w.old.analyze(x)
        matrix(x, k, 1, "many", base)


def links(counts):
    # Independently vary ONLY the incident unauthorized / opaque edges.
    # 970 inaccessible endpoints, 200 pending memberships on both sides.
    with w.revised(), w.fixture(ob.GROUP, 30, edge=False) as x:
        x.clock = ob.BEFORE
        x.calendar.now = lambda: x.clock
        x.extra = ob.catalog.grow(x, 1000, ob.PRIVATE)
        ob.ib.install(x)
        with ob.tx(x.db):
            ob.add_groups(x.db, [(f"pending{i}", ob.LATER, ob.AT, True, True) for i in range(200)])
            ob.batch(x.db, [(f"expired{i}", item, ob.GROUP, ob.AT, ob.BEFORE, "read") for i, item in enumerate(x.extra)])
        old = 2
        with ob.ib.indexed():
            for k in counts:
                assert old < k
                with ob.tx(x.db, True):
                    ob.add_groups(x.db, [(f"extra{i}", ob.AT, ob.AT, True, True) for i in range(old, k)])
                old = k
                base = {}
                for variant in ["empty", "private", "mixed", "opaque"]:
                    if variant == "private":
                        for i, item in enumerate(x.extra):
                            w.bare(x, x.ids[0], item, f"out-{i}")
                            w.bare(x, item, x.ids[0], f"in-{i}", "depends_on")
                    elif variant == "mixed":
                        with ob.tx(x.db):
                            x.db.executemany(
                                "INSERT INTO coordination_item_relations VALUES(?,?,?,'part_of','active',?,'owner','{ }')",
                                [(f"opaque-{i}-{j}", s, t, ob.AT) for i, s in enumerate(x.ids) for j, t in enumerate(x.ids) if s != t],
                            )
                    elif variant == "opaque":
                        with ob.tx(x.db):
                            x.db.execute("DELETE FROM calendar_neighbor")
                            x.db.execute("DELETE FROM coordination_item_relations WHERE metadata_json IS NULL OR metadata_json='{}'")
                    matrix(x, k, 0, variant + "-prior", base)
                    w.old.analyze(x)
                    matrix(x, k, 0, variant, base)
                with ob.tx(x.db):
                    x.db.execute("DELETE FROM coordination_item_relations")
                if k == 13:
                    # Isolate a rejected planner choice: the old correlated
                    # role query could SCAN r under one-row statistics.
                    w.old.analyze(x)
                    with ob.tx(x.db):
                        x.db.executemany(
                            "INSERT INTO item_subject_roles VALUES(?,?,1,'other','assignee','active',?)",
                            [(f"hidden-{i}", item, ob.AT) for i, item in enumerate(x.extra)],
                        )
                    matrix(x, k, 0, "roles-prior", base)
                    w.old.analyze(x)
                    matrix(x, k, 0, "roles", base)
                    with ob.tx(x.db):
                        x.db.execute("DELETE FROM item_subject_roles WHERE item_subject_role_id LIKE 'hidden-%'")
                    w.old.analyze(x)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    if sys.argv[1] == "links":
        headers()
        links(list(map(int, sys.argv[2:])))
    elif sys.argv[1] == "permissions":
        headers()
        for case in sys.argv[2:]:
            permissions(*map(int, case.split("-")))
    else:
        detail(sys.argv[1], int(sys.argv[2]))
