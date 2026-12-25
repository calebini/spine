"""SPINE-112: isolate the shared proof stop. Disposable v1 HTTP + v2 family lab only."""

import io
import time
from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
from unittest.mock import patch

import cost_family as f

LIMIT = 24


def grow(x, n):
    # Dense days, fixed grant/role/location/series counts. Alternate tasks and events.
    for i in range(len(x.ids), n):
        j = i - 30
        day, hour = 1 + j // 2, 14 + j % 2
        when = f.instant(f"2027-02-{day:02}T{hour:02}:00:00Z")
        lo = f.A + (day - 1) * f.w.DAY + hour * 3600
        name = f"additional-{j}"
        item = x.appointment(name, when) if j % 2 else x.create(name, "task", due_anchor=when)
        f.adopt(x, [item], f.HOME)
        f.shape.post(x, item, "stable", f.HOME, "utc", lo, lo)
        x.ids.append(item)


@contextmanager
def mode(split):
    # Keep both lookup sentinels and the inherited 100-row stop. Only the
    # diagnostic arm gives release its own proof allowance. Sum both for reporting.
    # No reset of resources, clock, steps, response, proof digest or authority.
    meter = f.measurement.Meter
    original = meter.begin_proof

    def begin(b):
        if split and b.passes:
            assert len(b.passes) == 1 and b.proof_rows == b.passes[0]["proof"] <= 100
            b.proof_rows = 0
        original(b)

    with patch.object(meter, "begin_proof", begin):
        yield


def series(x, root, ticket, ask, account, cache, split):
    truth = f.oracle(x, account)
    rights, d02, _, ids = truth
    n = len(ids)
    assert n == len(x.ids)
    epoch = f.ob.epoch(x)
    assert cache.setdefault(("authority", n), (epoch, truth)) == (epoch, truth)
    token = None
    entries, edges, summaries = [], set(), set()
    observed = []
    statuses = set()
    for _ in range(1 + (n + 18) // LIMIT):
        saved = deepcopy(x.calendar.pager.pager._proofs)
        with mode(split), redirect_stdout(io.StringIO()):
            page, b = f.request(x, root, ticket, ask, account, LIMIT, token)
        a = b.passes[0]
        proofs = tuple(p["proof"] for p in b.passes)
        assert b.proof_rows == (proofs[-1] if split else sum(proofs))
        assert b.candidates == n and a["probes"] == 10 * n
        assert len(b.resources) <= 100
        assert a["rights"] == rights and a["d02"] == d02
        metrics = (sum(proofs), *proofs, len(b.resources), *b.result[3:8], a["prior"], a["reserved"], a["matches"])
        if not page:
            # w.request already checked the HTTP error code, shape and absence of result.
            assert saved == x.calendar.pager.pager._proofs and token is None
            assert len(proofs) == 2 and not b.interrupted
            z = b.passes[-1]
            assert b.proof_rows > 100 or (b.proof_rows == 100 and z["visits"] == 1 and not z["owner_reads"])
            status = "503-proof"
        else:
            assert not page["unplaced_items"] and 0 < len(page["entries"]) <= LIMIT
            assert all(i not in str(page) for i in x.hidden)
            assert all(p["rights"] == rights and p["d02"] == d02 for p in b.passes)
            assert all(p["directory_pairs"] == 9 and p["directory_hits"] == 5 for p in b.passes)
            statuses.update(row["sections"]["linked_items"]["availability"] for row in page["entries"])
            assert len(statuses) == 1
            links = statuses == {"available"}
            if not links:
                assert not any(page["link_map"].values()) and a["prior"] + a["reserved"] >= 12500
            assert proofs == (n + (18 if links else 16),) * 2
            status = "complete" if links else "no-links"
        # Same selected subject and query; exclude opaque per-generation token bytes.
        facts = status, proofs, None if not page else (page["entries"], page["link_map"], page["coverage"], page["has_more"])
        key = (n, split, len(entries))
        assert cache.setdefault(key, facts) == facts
        if n <= 32 and split:
            assert cache[n, False, len(entries)] == facts
        observed.append((status, metrics))
        if not page:
            break
        entries.extend(page["entries"])
        edges.update(v["relation_id"] for v in page["link_map"]["relations"])
        summaries.update(v["item_type"] for v in page["link_map"]["endpoints"] if v["detail_status"] is None)
        token = page["next_cursor"]
        if not token:
            break
        assert x.calendar.pager.codec.decode(token)["authorization_valid_until_utc"] == rights["deadline"]
    assert token is None and all(row == observed[0] for row in observed)
    if page:
        f.verify(x, account, truth, entries, edges, summaries, links=links)
    print("DENSITY", n, "split" if split else "shared", status, len(entries), len(observed), *metrics, flush=True)
    assert bool(page) == (split or n <= 32)
    return len(observed)


def visit(*args):
    return sum(series(*args, split) for split in (False, True))


def run(matrix):
    cache = {}
    total = 0
    sizes = {"density": (30, 32, 33, 60), "density-edge": (66, 67, 68), "density-stretch": (80,)}[matrix]
    with f.el.layout():
        ref = f.co.reference()
        f.env.lab.inventory(ref)
        with f.w.revised(), f.w.fixture(f.ob.SELF, 0, edge=False, role=False) as x:
            f.seed(x)
            f.co.start(x)
            f.history(x, 0, 2400)
            x.size = 2400
            print("WORLD roots past futurePairs private+opaque refreshed epoch")
            print(
                "DENSITY roots mode outcome entries requests observedProofs assembly release resources "
                "coreA coreR core optA optR prior linkReserve matches"
            )
            with f.peak_copy(x):
                # Split the target matrix into bounded processes, never reset a request budget.
                if x.api.stat4 and matrix == "density":
                    sizes = (*sizes, 80)
                for n in sizes:
                    grow(x, n)
                    worlds = ((1, False), (1, True), (4, False), (4, True))
                    if matrix == "density-edge":
                        worlds = worlds[::3]
                    elif not x.api.stat4 and n < 60:
                        worlds = worlds[:1]
                    for fan, hidden in worlds:
                        print("RUNNER CPU", round(time.process_time(), 2), flush=True)
                        total += f.world(x, ref, fan, hidden, not x.api.stat4, cache, visit=visit)
    print("DENSITY DONE", total, "requests including refusals")
