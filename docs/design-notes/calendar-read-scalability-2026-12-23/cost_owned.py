"""Candidate main catalog with full lab guard DDL. Disposable cost probes only.

Old v1 HTTP harness + Option B substitutions, not a shipping v2 path.
The earlier shape cap remains a diagnostic. In particular it cannot bound
the group-key join. New shadow figures NEVER authorize a result.
"""

import hashlib
import sqlite3
from contextlib import closing, contextmanager, redirect_stdout
from io import StringIO
from unittest.mock import patch

import cost_terms
import durable_fence as df
import fence_checks
import group_fence
import group_key
import schema_envelope as env
import shape_gate as shape
from cost_gate import base, execute, ob, start, trial, w, work
from cost_seal import Early
from grant_window import EXPIRY_DDL

from spine.ledger import preflight
from spine.web.read_contracts import read_error


def build(x, *, mixed=False):
    with ob.tx(x.db):
        for stmt in EXPIRY_DDL.rstrip(";").split(";"):
            x.db.execute(stmt)
        df.install(x.db, existing=True, project=not mixed)


def reference():
    # Build independently of all cost subjects. A candidate, not an
    # official successor manifest. Verify the complete shipped subset.
    main, _, sizes = env.baseline()
    with ob.fixture(3) as x:
        build(x)
        db = x.db
        rows = env.catalog(db)
        assert main < rows and not any(n.startswith("sqlite_stat") for _, n, _, _ in rows)
        wr = {t[1] for t in db.execute("PRAGMA table_list") if t[0] == "main" and t[4]}
        for kind, name, table, _ in rows - main:
            if kind == "index" or kind == "table" and name in wr:
                sizes[table, name] = 1 + db.execute("SELECT COUNT(*) FROM pragma_index_info(?)", (name,)).fetchone()[0]
            elif kind == "table":
                sizes[name, None] = 1
        print(
            "COMBINED explicit/total/maxCatalog/maxStat1/SQLbytes/hash",
            sum(bool(row[3]) for row in rows),
            len(rows),
            len(rows) + 1,
            len(sizes),
            sum(len((row[3] or "").encode()) for row in rows),
            hashlib.sha256(repr(sorted(rows)).encode()).hexdigest(),
        )
        return rows, sizes


def check(db, catalog):
    # No extra count pass, no trusting names from the database, no
    # independent stat1 scan in a request. Stats require offline custody.
    rows = [tuple(row) for row in db.execute(env.CAT)]
    if len(rows) not in (len(catalog), len(catalog) + 1) or set(rows) not in (catalog, catalog | {env.STATS}):
        raise read_error("admission_unavailable")
    if len(set(rows)) != len(rows) or not df.ready(db):
        raise read_error("admission_unavailable")
    if db.execute("SELECT MAX(schema_version) FROM ledger_schema").fetchone()[0] != preflight.CURRENT_SCHEMA_VERSION:
        raise read_error("admission_unavailable")
    preflight.read_ledger_instance_id(db)


@contextmanager
def managed(x, ref, *, mixed=False):
    build(x, mixed=mixed)
    cat, sizes = ref
    db = x.db

    def inspect():
        rows = env.catalog(db)
        assert rows in (cat, cat | {env.STATS}) and df.ready(db)
        if env.STATS in rows:
            return env.check_stats(db, sizes)
        return 0

    def verify(db, _old):
        check(db, cat)

    print("OFFLINE stat1", inspect())
    with patch.object(trial.setup, "manifest", verify), group_key.indexed():
        yield inspect


def sample(x, tag, **kw):
    page, b, db = execute(x, tag, **kw)
    measured = [sum(max(r[3], r[2] + r[4]) for r in db.log if r[0] == tx and r[1] == "core") for tx in (1, 2)]
    group_steps = sum(r[3] for r in db.log if "og_group" in r[8])
    meta = sum(r[3] for r in db.log if "sqlite_schema" in r[8] or "df_state" in r[8])
    # Include any tail in the statement maxima, not a second time.
    print("AUDIT", tag, "core incl cleanup", *measured, sum(measured), "group", group_steps, "meta", meta)
    if page:
        assert sum(measured) <= 75000 and b.proof_rows <= 100
    return page, b, sum(measured)


def compare(x, label, cache, *, may_fail=False):
    truth = work.truth(x)
    assert cache.setdefault("truth", truth) == truth and cache.setdefault("epoch", ob.epoch(x)) == ob.epoch(x)
    result = []
    for pg in ("next", "first") if "first" in cache else ("first", "next"):
        token = cache["first"]["next_cursor"] if pg == "next" else None
        page, b, charge = sample(x, label + "/" + pg, cursor=token, expect=("ok", "capacity_exceeded") if may_fail else "ok")
        if page:
            work.validate(x, b, page, truth)
            assert cache.setdefault(pg, page) == page
        else:
            # The outer optional context resets its own interrupt flag.
            assert b.steps["core"] > 75000
        result.append((bool(page), charge))
    assert result[0][0] == result[1][0]
    return result[0]


def access(ref, k):
    with ob.fixture(19, True) as x:
        work.seed(x, k)
        if k == 16:
            hidden = ob.catalog.grow(x, 1000, ob.PRIVATE)
            with ob.tx(x.db):
                ob.add_groups(x.db, [(f"p{i}", ob.LATER, ob.AT, True, True) for i in range(200)])
                ob.batch(x.db, [(f"exp{i}", item, ob.GROUP, ob.AT, ob.BEFORE, "read") for i, item in enumerate(hidden)])
        start(x)
        cache = {}
        with managed(x, ref) as inspect:
            tag = f"owned/{k}"
            compare(x, tag, cache)
            # Stress reprepare only. No claim this is allowed online by the draft.
            if not x.api.stat4:
                p, b, _ = sample(x, tag + "/reload", cursor=cache["first"]["next_cursor"], race=lambda: w.old.analyze(x))
                work.validate(x, b, p, cache["truth"])
                assert p == cache["next"]
                print("REFRESH", inspect())
                compare(x, tag + "/stat", cache)
            # Hold the epoch fixed for equivalent counterfactuals only.
            f = df.attach(x.db)
            seq = base.bundle.links(x, hidden) if k == 16 else base.bundle.permissions(x)
            while True:
                with counterfactual(f):
                    pair = next(seq, None)
                    if pair is None:
                        break
                    name, _ = pair
                    if name == "pending":
                        with ob.tx(x.db):
                            x.db.execute("DELETE FROM ob_slot WHERE kind='member'")
                            for i in range(1000):
                                group_key.refresh_group(x.db, f"pending-{i}")
                            group_key.refresh_members(x.db, [f"pending-{i}-{s}" for i in range(1000) for s in ("owner", "other")])
                    if name == "opaque":
                        with ob.tx(x.db):
                            for table in ("calendar_neighbor", "coordination_item_relations"):
                                x.db.execute(f"DELETE FROM {table} WHERE relation_id LIKE 'out-%' OR relation_id LIKE 'in-%'")
                    with ob.tx(x.db):
                        x.db.execute("DELETE FROM df_dirty")
                        x.db.execute("DELETE FROM old_pair")
                        df.deep(x.db)
                compare(x, tag + "/" + name, cache)
                if not x.api.stat4:
                    # Fresh synthetic administrative handle: not an agent writer.
                    with closing(sqlite3.connect(x.path)) as admin:
                        admin.execute("ANALYZE")
                    print("REFRESH", inspect())
                    compare(x, tag + "/" + name + "-stat", cache)
            s = len(ref[0]) + 1
            prev = sum(cost_terms.reserve(20, k, 3, 1, 3))
            # New all-parent 6/row scan versus old 5/row; cold 7/row.
            print(
                "SHADOW previous/new-metadata-only",
                k,
                prev,
                prev + 2 * (13 * s - 12 * 633 + 5 * (len(ref[1]) - 455)),
                "excludes group delta and interrupt",
            )
            if k == 18:
                x.clock = ob.T
                sample(x, "deadline/stale", cursor=cache["first"]["next_cursor"], expect="access_changed")
                fresh, b, _ = sample(x, "deadline/new", limit=100)
                base.check(x, b, fresh, work.truth(x), continuation=False)
                assert {r[0] for r in b.passes[0]["rights"]["grants"]} == {"edit", "redundant", "future", "tied"}


@contextmanager
def counterfactual(f):
    # Old fixture helpers construct hypothetical worlds across several
    # transactions. No readers until reconstruction equality. They are
    # NOT participating online writers, and deliberately hold epoch fixed.
    def finalize():
        f.base()
        if f.db.in_transaction:
            for t in ("df_dirty", "old_pair"):
                f.db.execute("DELETE FROM " + t)

    with f.maintenance(), patch.object(f.db, "_finalize_pending", finalize):
        yield
    with f.db.atomic_command(write=False):
        df.deep(f.db)


def skew(ref):
    # Cost of filtering disabled groups at fixed authority and deadline.
    with ob.fixture(19, True) as x:
        work.seed(x, 16)
        start(x)
        cache = {}
        with managed(x, ref):
            f = df.attach(x.db)
            _, core = compare(x, "clean", cache)

            def add(lo, hi):
                with counterfactual(f), ob.tx(x.db), patch.object(ob.ib, "refresh", lambda db, ids, g: group_key.refresh_members(db, ids)):
                    ob.add_groups(x.db, [(f"off{i}", ob.AT, ob.AT, True, False) for i in range(lo, hi)])
                    for i in range(lo, hi):
                        group_key.refresh_group(x.db, f"off{i}")

            add(0, 1)
            _, one = compare(x, "inactive1", cache)
            slope = one - core
            assert slope > 0
            near = (75000 - core) // slope
            assert 1 < near < 1000
            print("PAIR slope, predicted last fit", slope, near)
            prev = 1
            for n in (near - 1, near, near + 1, 1000):
                add(prev, n)
                prev = n
                ok, cost = compare(x, f"inactive{n}", cache, may_fail=True)
                if ok:
                    assert cost == core + slope * n
                else:
                    _, b, charge = sample(x, f"earlier/{n}", reader=Early, expect="capacity_exceeded")
                    assert 74744 < b.steps["core"] <= charge <= 75000
            assert not ok
            if not x.api.stat4:
                with closing(sqlite3.connect(x.path)) as admin:
                    admin.execute("ANALYZE")
                env.check_stats(x.db, ref[1])
                assert not compare(x, "inactive1000/stat", cache, may_fail=True)[0]


def revoke(ref):
    with ob.fixture(19, True) as x:
        work.seed(x, 16)
        start(x)
        with managed(x, ref):
            f = df.attach(x.db)
            p, b, _ = sample(x, "issue")
            work.validate(x, b, p, work.truth(x))

            def write():
                # Real trigger participation. Old synthetic mutation helpers
                # otherwise also write postings directly. Only the hook may.
                canonical = ob.ib.refresh

                def refresh(db, ids, g):
                    if f.writing:
                        canonical(db, ids, g)

                with patch.object(ob.ib, "refresh", refresh), ob.tx(x.db, True):
                    for key in ("read", "edit"):
                        ob.revoke(x.db, key)
                with x.db.atomic_command(write=False):
                    df.deep(x.db)
                assert f.count["grant"] == 2

            sample(x, "revoked", race=write, expect="access_changed")
            sample(x, "revoked/old", cursor=p["next_cursor"], expect="access_changed")
            fresh, b, _ = sample(x, "refresh", limit=100)
            base.check(x, b, fresh, work.truth(x), continuation=False)
            assert x.extra[0] not in str(fresh)

            def dirty():
                with f.maintenance(), x.db:
                    x.db.execute("UPDATE df_state SET ready=0")

            sample(x, "not-ready", race=dirty, expect="admission_unavailable")


def location(ref):
    pair = []
    for n in (1536, 1537):
        with w.revised(), w.fixture(ob.SELF, 0, edge=False, role=False) as x:
            with redirect_stdout(StringIO()):
                shape.mixed(x)
            with ob.ib.indexed():
                w.grow(x, n, ob.PRIVATE)
                with managed(x, ref, mixed=True):
                    raw, _, rc = shape.request(x, f"raw{n}", location=True, pinned=False)
                    p, b, c = shape.request(x, f"driver{n}", location=True)
                    assert not c["location_scan"] and p["entries"][-1]["sections"]["primary_location"]["value"]["label"] == "Lab"
                    print("LOCATION", n, raw["entries"][-1]["sections"]["primary_location"]["availability"], rc["location_scan"])
                    pair.append((p, b.proof_rows, ob.epoch(x), b.steps))
    assert pair[0] == pair[1]


def run(mode):
    base.admission()
    ref = reference()
    if mode == "owned":
        for k in (18, 16):
            access(ref, k)
        revoke(ref)
    if mode == "skew":
        skew(ref)
    if mode == "location":
        location(ref)
    if mode == "writers":
        fence_checks.run()
        for indexed in (False, True):
            for size in (1, 100, 1000):
                group_fence.assess(size, indexed)
