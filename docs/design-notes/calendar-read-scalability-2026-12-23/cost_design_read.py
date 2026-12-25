"""SPINE-112: profile discriminator only. Synthetic worlds; no shipping budget."""

import io
import sqlite3
import tempfile
from contextlib import closing, contextmanager, redirect_stdout
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import cost_prefix as p
from cost_family import co, el, env, gen, ob, r, work
from cost_prefix import f

from spine.web.read_contracts import read_error

# Diagnostic slices of 75k, not additional credits. Neither slack nor
# the cheap side of a pair finances a later lookup.
PREP, ASSEMBLY, RELEASE, POINTS, TAIL = 11000, 34000, 19000, 5000, 1000
assert PREP + ASSEMBLY + RELEASE + 2 * POINTS + TAIL == 75000


@contextmanager
def profile(limit=POINTS):
    # At first pair all caller and non-adopted membership keys have
    # already been charged. No query for future rows to choose admission.
    original = env.ordered
    guarded = gen.factory

    def factory(*args, **kw):
        class ProfileReader(guarded(*args, **kw)):
            def __init__(self, api, path, budget):
                super().__init__(api, path, budget)
                budget.bounds = dict(budget.bounds, core_sql_vm_steps=75000 - TAIL)

        return ProfileReader

    shared = r.shared
    membership = ob.ib.membership
    witness = []

    def visit(directory, targets, **kw):
        b = directory.budget
        b.pending = len(targets)

        def record(db, key, *args, **kwargs):
            result = membership(db, key, *args, **kwargs)
            if key[0] == "directory":
                b.pending *= len(b.caller.member_rows) + len(result[0])
            return result

        with patch.object(ob.ib, "membership", record):
            return shared(directory, targets, **kw)

    def quote(db, args):
        b = db.budget
        if b.pending is not None:
            quote = 20 * b.pending + 25 * (102 - b.proof_rows)
            witness.append((b.pending, b.proof_rows, quote))
            b.pending = None
            if quote > limit:
                raise read_error("capacity_exceeded")
        return original(db, args)

    with patch.object(env, "ordered", quote), patch.object(r, "shared", visit), patch.object(gen, "factory", factory):
        yield witness


def parts(log, witness):
    core = [v for v in log if v[1] == "core"]
    assert not any(v[5] for v in log)
    prep = sum(r.upper(v) - v[4] for v in core)
    nonpair = [sum(v[4] for v in core if v[0] == i and v[8] not in (env.POINT, env.BY_ROW)) for i in (1, 2)]
    pairs = [sum(v[4] for v in core if v[0] == i and v[8] in (env.POINT, env.BY_ROW)) for i in (1, 2)]
    for i, count in enumerate(pairs):
        if count:
            assert count <= witness[i][2]
    total = sum(map(r.upper, core))
    # Check separate allowances, not just a successful request. Only
    # the point quote and cumulative meter actually gate this prototype.
    assert prep <= PREP and nonpair[0] <= ASSEMBLY and nonpair[1] <= RELEASE, (prep, nonpair)
    assert prep + sum(nonpair) + sum(pairs) == total <= 75000 - TAIL
    return (prep, *nonpair, *pairs, total)


def spread(ref, j):
    k = 18
    names = tuple(f"visitor{i}" for i in range(j))
    with tempfile.TemporaryDirectory() as td, gen.contender(Path(td).resolve()) as ask, ob.fixture(5, True) as x:
        root = Path(td).resolve()
        env.setup(x, k, names)
        co.start(x)
        with co.managed(x, ref), gen.fence.cookie(), patch.object(work, "PEOPLE", (*work.PEOPLE, *names)):
            h = el.Writer(x.db)
            original = work.truth(x), ob.epoch(x)
            population = ["group", "directory", *(f"extra{i}" for i in range(2, k))]
            answers = {}
            for slot in ("a", "b"):
                if slot == "b":
                    r.extra(x, h, [(f"later-{g}-{s}", g, s, ob.T) for g in population for s in names])
                    assert (work.truth(x), ob.epoch(x)) == original
                cache = {}
                store = x.calendar.pager.pager
                with patch.object(store, "_proofs", {}), patch.object(store, "_proof_bytes", 0):
                    with redirect_stdout(io.StringIO()):
                        ticket = gen.publish(root, x, ref, slot, refresh=not x.api.stat4)
                    with gen.lock(root, gen.SH), closing(sqlite3.connect(gen.admit(root, ticket).as_uri() + "?mode=ro", uri=True)) as db:
                        env.program_price(db, env.POINT)
                    # Comparator supplies a real same-generation token even
                    # if the stricter experiment refuses the first page.
                    for cursor in (False, True):
                        for cut in (None, POINTS):
                            with profile(20000 if cut is None else cut) as costs, env.algorithm("point"), p.density.mode(True):
                                with redirect_stdout(io.StringIO()):
                                    db = gen.post(x, root, ask, ticket, "design", cache, cursor=cursor, stop="sweep", proofs=50)
                                metrics = parts(db.log, costs)
                                print("SPREAD", j, slot, int(cursor), cut, db.served, costs, metrics, flush=True)
                                assert costs and db.served == (cut is None or costs[0][2] <= cut)
                                if db.served:
                                    page = cache["next" if cursor else "first"]
                                    content = {**page, "next_cursor": bool(page["next_cursor"])}
                                    assert answers.setdefault(cursor, content) == content
                                    assert all(v["proof"] == 50 for v in db.budget.passes)
                                else:
                                    assert not any(v[8] == env.POINT for v in db.log)


def household(x, root, ticket, ask, account, cache):
    # Compare complete request chains to an independent monthly oracle,
    # then compare short windows to its first day or week.
    month = f.oracle(x, account)
    dates = x.body
    stats = []
    n = 0

    def audit(b, log):
        p.audit(b, log)
        stats.append(parts(log, charges))

    cases = ((28, 10), (28, 50), (28, 100), (7, 10), (1, 1)) if account == "owner" else ((28, 10),)
    for days, limit in ((28, 24),) if len(x.ids) == 80 else cases:

        def body(days=days, **kw):
            out = dates(**kw)
            out["request"]["end_date_exclusive"] = (f.START + timedelta(days=days)).isoformat()
            return out

        entries = []
        token = None
        edges = set()
        summaries = set()
        with patch.object(x, "body", body), patch.object(f.shape, "B", f.A + days * f.w.DAY):
            while True:
                with p.prefix(), p.density.mode(True), profile() as charges, env.algorithm("point"), redirect_stdout(io.StringIO()):
                    page, b = f.request(x, root, ticket, ask, account, limit, token, expect="ok", examine=audit)
                assert page and not page["unplaced_items"] and len(page["entries"]) <= limit
                assert len(b.passes) == 2 and all(v["proof"] <= 100 for v in b.passes)
                assert not any(i in str(page) for i in x.hidden)
                if account == "owner":
                    p.check_page(x, page, ())
                if days == 28:
                    assert all(v["rights"] == month[0] and v["d02"] == month[1] for v in b.passes)
                entries.extend(page["entries"])
                edges.update(v["relation_id"] for v in page["link_map"]["relations"])
                summaries.update(v["item_type"] for v in page["link_map"]["endpoints"] if v["detail_status"] is None)
                token = page["next_cursor"]
                n += 1
                assert len(entries) <= len(x.ids) + 18
                if not token:
                    break
        if days == 28:
            f.verify(x, account, month, entries, edges, summaries)
        else:
            assert len(entries) == (3 if days == 1 else 14), (days, len(entries))
            expected = [
                row for row in cache[account, 28] if row["placement"]["view_local_date"] < (f.START + timedelta(days=days)).isoformat()
            ]
            assert [v["item_id"] for v in entries] == [v["item_id"] for v in expected]
            assert [v["sections"] for v in entries] == [v["sections"] for v in expected]
        key = account, days
        assert cache.setdefault(key, entries) == entries
    print("FAMILY", account, n, "pages, peak per counter", *map(max, zip(*stats, strict=True)), flush=True)
    return n


def run():
    with el.layout():
        ref = co.reference()
        with f.w.revised(), f.w.fixture(ob.SELF, 0, edge=False, role=False) as x:
            f.seed(x)
            co.start(x)
            f.history(x, 0, 2400)
            x.size = 2400
            with f.peak_copy(x):
                cache = {}
                for fan, hidden in ((1, False), (4, True)):
                    pager = x.calendar.pager.pager
                    with patch.object(pager, "_proofs", {}), patch.object(pager, "_proof_bytes", 0):
                        f.world(x, ref, fan, hidden, not x.api.stat4, cache, ("owner", "other", "player"), visit=household)
                p.density.grow(x, 80)
                with patch.object(pager, "_proofs", {}), patch.object(pager, "_proof_bytes", 0):
                    f.world(x, ref, 4, True, not x.api.stat4, {}, ("owner",), visit=household)
        for j in (5, 6, 7, 8, 16):
            spread(ref, j)
