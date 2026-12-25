"""SPINE-112: one authorized owner prefix for both directions. Synthetic lab only."""

import io
import sqlite3
import time
from contextlib import closing, contextmanager, redirect_stdout
from copy import deepcopy
from unittest.mock import patch

import cost_density as density
import cost_family as f

OWNER = (
    "id,k,o",
    """SELECT n.relation_id,n.root_id,n.opposite_id,n.side,n.owner_revision
    FROM q CROSS JOIN calendar_neighbor n
    WHERE n.root_id IS q.id AND n.owner_kind IS q.k AND n.owner_id IS q.o""",
)


def drivers(ordered, keys):
    assert len(ordered) + len(keys) <= 100
    return [(item, kind, owner) for item in ordered for kind, owner in keys]


@contextmanager
def prefix():
    with patch.dict(f.plans.SQL, owner=OWNER), patch.object(f.measurement, "owner_drivers", drivers):
        yield


def program(root, ticket):
    # EXPLAIN outside the request using the same linked library and published synthetic file.
    with f.gen.lock(root, f.gen.SH):
        path = f.gen.admit(root, ticket)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, cached_statements=0)) as db:
            db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_QPSG, True)
            assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
            for n in (1, 20, 100):
                for cap in (1, 1001):
                    eqp = f.plans.prove(db, "owner", n, cap)
                    assert any("SEARCH n USING PRIMARY KEY (root_id=? AND owner_kind=? AND owner_id=?)" in p for p in eqp), eqp
                    _, code = f.plans.explain(db, "owner", n, cap)
                    assert [str(row[5]) for row in code if row[1] in ("SeekGE", "IdxGT")] == ["3", "3"]
            print("PLAN", eqp[-1], "drivers=1,20,100 limits=1,1001", flush=True)


def audit(b, log):
    # Count prepare and observed execution for each charged link statement, not just row visits.
    for phase, counts in enumerate(b.passes, 1):
        for name in ("owner", "pair", "verify", "summary"):
            width = len(f.plans.SQL[name][0].split(","))
            marker = f.plans.SQL[name][1]
            rows = [v for v in log if v[0] == phase and marker in v[8]]
            assert sum(len(v[9]) for v in rows) == width * counts[name + "_n"], (phase, name, counts, len(rows))
            for v in rows:
                assert v[1] == "optional" and v[5] == v[6] == 0
                n, hits = len(v[9]) // width, v[7]
                assert 1 <= n <= 100
                bound = f.measurement.reserve(name, n, hits)
                assert f.r.upper(v) <= bound, (phase, name, n, hits, v[2:8], bound)
                counts["link_upper"] += f.r.upper(v)
                if name == "owner":
                    assert v[2] <= 32 and v[4] <= 16 + 14 * n + 9 * hits
                    counts["owner_prep"] = max(v[2], counts["owner_prep"])
    assert len(b.resources) <= 100


def values(b):
    a = b.passes[0]
    return (
        a["proof"],
        b.passes[1]["proof"] if len(b.passes) > 1 else "-",
        len(b.resources),
        *b.result[5:8],
        a["probes"],
        a["matches"],
        a["prior"],
        a["reserved"],
        a["link_upper"],
        a["owner_prep"],
    )


def read(ctx, token=None, *, expect="ok", between=None):
    x, root, ticket, ask, account = ctx
    saved = deepcopy(x.calendar.pager.pager._proofs)
    with density.mode(True), redirect_stdout(io.StringIO()):
        page, b = f.request(*ctx, density.LIMIT, token, expect=expect, between=between, examine=audit)
    if expect != "ok":
        assert page is None and saved == x.calendar.pager.pager._proofs
        print("DENY", expect, *values(b), flush=True)
    else:
        assert page and not b.interrupted and not page["unplaced_items"] and 0 < len(page["entries"]) <= density.LIMIT
        assert not any(i in str(page) for i in x.hidden)
        assert len(b.passes) == 2 and max(p["proof"] for p in b.passes) <= 100
    return page, b


def check_page(x, page, extra):
    # Independent directed membership and exact page-local union, including repeated dates.
    edges = {"pickup": (x.tasks[0], x.ids[0]), "project-link": (x.games[3], "project"), "collection-link": (x.games[3], "collection")}
    for i, rid in enumerate(extra):
        edges[rid] = (x.ids[30 + i], x.games[9] if not i else x.games[0])
    required = set()
    for entry in page["entries"]:
        rids = sorted(key for key, ends in edges.items() if entry["item_id"] in ends)
        assert entry["sections"]["linked_items"]["value"]["relation_ids"] == rids
        required.update(rids)
    graph = page["link_map"]
    assert [r["relation_id"] for r in graph["relations"]] == sorted(required)
    for row in graph["relations"]:
        assert edges[row["relation_id"]] == (row["source_item_id"], row["target_item_id"])
    assert [r["item_id"] for r in graph["endpoints"]] == sorted({end for rid in required for end in edges[rid]})


def complete(ctx, cache, *, links=True, extra=(), hits=5, control=False):
    x = ctx[0]
    truth = f.oracle(x, ctx[-1])
    rights, d02, _, ids = truth
    n = len(ids)
    assert n == len(x.ids)
    name = n, hits, len(extra), links
    assert cache.setdefault(("authority", name), (f.ob.epoch(x), truth)) == (f.ob.epoch(x), truth)
    token = None
    entries, edges, summaries = [], set(), set()
    observed = []
    for _ in range(5):
        page, b = read(ctx, token)
        a = b.passes[0]
        assert b.candidates == n and a["probes"] == (10 if control else 6) * n
        assert all(
            p["rights"] == rights and p["d02"] == d02 and p["directory_hits"] == hits and p["directory_pairs"] == 9 for p in b.passes
        )
        assert all(p["proof"] == n + (18 if links else 16) + hits - 5 for p in b.passes)
        assert a["link_upper"] <= a["reserved"]
        if links:
            check_page(x, page, extra)
            assert a["prior"] + a["reserved"] < 12500
            assert a["matches"] == 4 + 2 * len(extra)
            assert a["owner_n"] == (8 if control else 4) * n and a["pair_n"] == 2 * n
            assert a["pair_rows"] == (1 if extra else 0)
        else:
            assert not any(page["link_map"].values()) and a["prior"] + a["reserved"] >= 12500
        facts = page["entries"], page["link_map"], page["coverage"], page["has_more"]
        assert cache.setdefault((name, len(entries)), facts) == facts
        observed.append(values(b))
        entries.extend(page["entries"])
        edges.update(v["relation_id"] for v in page["link_map"]["relations"])
        summaries.update(v["item_type"] for v in page["link_map"]["endpoints"] if v["detail_status"] is None)
        token = page["next_cursor"]
        if not token:
            break
        assert x.calendar.pager.codec.decode(token)["authorization_valid_until_utc"] == rights["deadline"]
    assert token is None and len(set(observed)) == 1, observed
    f.verify(x, ctx[-1], truth, entries, edges, summaries, links=links, extra_edges=extra)
    print(
        "READ",
        "four" if control else "three",
        n,
        len(entries),
        len(observed),
        "full" if links else "no-links",
        len(edges),
        *observed[0],
        flush=True,
    )
    return len(observed)


def revoke(root, ticket):
    # Same cooperative writer and independently checked postings as the generation trial.
    with f.gen.lock(root, f.gen.SH), closing(f.gen.ledger_sqlite.connect(f.gen.admit(root, ticket), busy_timeout_ms=0)) as db:
        hook = f.el.Writer(db)
        orig = f.ob.ib.refresh

        def refresh(db, ids, g):
            if hook.writing:
                orig(db, ids, g)

        with patch.object(f.ob.ib, "refresh", refresh), f.ob.tx(db, True):
            for key in ("direct", "via-home"):
                f.ob.revoke(db, key)
        with db.atomic_command(write=False):
            f.el.audit(db)
        assert hook.count["grant"] == 2


def proof(ctx, fan):
    x = ctx[0]
    prior, _ = read(ctx)
    token = prior["next_cursor"]
    assert x.calendar.pager.codec.decode(token)["authorization_valid_until_utc"] == f.ob.T
    with patch.object(x, "clock", f.ob.T):
        read(ctx, token, expect="access_changed")
        if fan == 3:
            _, b = read(ctx, expect="capacity_exceeded")
            assert len(b.passes) == 1 and b.proof_rows == 101
            return 3
        truth = f.oracle(x, ctx[-1])
        rights, d02 = truth[:2]
        assert rights["deadline"] is None and rights["grants"] and len(rights["directory"]) == 3
        token = None
        for _ in range(2):
            page, b = read(ctx, token)
            token = page["next_cursor"]
            assert token and all(
                p["proof"] == 98 + fan and p["directory_hits"] == 5 + fan and p["d02"] == d02 and p["rights"] == rights for p in b.passes
            )
            assert all(e["sections"]["linked_items"]["availability"] == "available" for e in page["entries"])
            check_page(x, page, ())
            print("BOUNDARY", fan, *values(b), flush=True)
        if fan == 1:
            # Release-only overflow fault: 99+101 must not be accepted as a pooled 200.
            release = f.w.release

            def extra(s, result):
                release(s, result)
                assert s.budget.proof_rows == 99
                s.budget.charge_proof(2)

            with patch.object(f.w, "release", extra):
                _, b = read(ctx, expect="capacity_exceeded")
                assert [p["proof"] for p in b.passes] == [99, 101]
            return 5
    return 4


def visit(matrix, fan, extra, ctx, cache):
    x, root, ticket, _, _ = ctx
    if matrix == "prefix-compare":
        old_count = complete(ctx, cache, links=len(x.ids) == 67, control=True)
        with prefix():
            return old_count + complete(ctx, cache)
    with prefix():
        program(root, ticket)
        if matrix == "prefix-proof":
            return proof(ctx, fan)
        if matrix == "prefix-revoke":
            page, _ = read(ctx)
            _, b = read(ctx, expect="access_changed", between=lambda: revoke(root, ticket))
            assert len(b.passes) == 2 and b.passes[0]["proof"] == 98
            read(ctx, page["next_cursor"], expect="access_changed")
            return 3
        return complete(ctx, cache, links=len(extra) < 42, extra=extra)


def run(matrix):
    cache = {}
    total = 0
    print(
        "READ plan roots entries pages links edges proofsA proofsR resources core optA optR "
        "probes matches prior reserved measured maxOwnerPrepare"
    )
    with f.el.layout():
        ref = f.co.reference()
        f.env.lab.inventory(ref)
        with f.w.revised(), f.w.fixture(f.ob.SELF, 0, edge=False, role=False) as x:
            f.seed(x)
            f.co.start(x)
            f.history(x, 0, 2400)
            x.size = 2400
            with f.peak_copy(x):
                cases = {
                    "prefix": [(1, False, 0), (1, True, 0), (4, False, 0), (4, True, 0)],
                    "prefix-proof": [(i, True, 0) for i in (1, 2, 3)],
                    "prefix-revoke": [(4, True, 0)],
                    "prefix-compare": [(1, False, 0), (4, True, 0)],
                    "prefix-edge": [(1, False, 41), (4, True, 41), (1, False, 42), (4, True, 42)],
                }[matrix]
                extra = []
                for fan, hidden, degree in cases:
                    density.grow(x, (68 if hidden else 67) if matrix == "prefix-compare" else 80)
                    while len(extra) < degree:
                        i = len(extra)
                        rid = f"edge-{i}"
                        # One owner-to-grant-only edge plus internal pairs; no out-of-scope neighbors.
                        f.w.bare(x, x.ids[30 + i], x.games[9] if not i else x.games[0], rid)
                        extra.append(rid)
                    print("CASE", matrix, fan, hidden, len(extra), "CPU", round(time.process_time(), 2), flush=True)

                    def check(*args, fan=fan):
                        return visit(matrix, fan, extra, args[:-1], args[-1])

                    # Each counterfactual is a different file, not a mutation under the
                    # same epoch. Never share private cursor storage across ledgers.
                    # Retain it across every request and mutation inside this world.
                    pager = x.calendar.pager.pager
                    with patch.object(pager, "_proofs", {}), patch.object(pager, "_proof_bytes", 0):
                        total += f.world(x, ref, fan, hidden, not x.api.stat4, cache, visit=check)
    print("PREFIX DONE", total, "requests including refusals")
