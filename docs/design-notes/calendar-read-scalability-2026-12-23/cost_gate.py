"""SPINE-112 extended controls: synthetic WAL only. Not a v2 service."""

import contextlib
import io
from collections import Counter
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import reader_api as base
from reader_api import ob, trial, w, wal, work

RESULTS = Counter()


def start(x):
    x.api = wal.engine("linked")
    return base.baseline(x)


def execute(x, tag, *, mode="both", limit=1, cursor=None, expect="ok", race=None, reader=wal.Native, guard=True):
    """Same HTTP admission, time/proof checks, strict errors and no new proof on denial."""
    saved = deepcopy(x.calendar.pager.pager._proofs)
    original = x.post
    statuses = []

    def capture(body):
        res = original(body)
        statuses.append((res.status_code, "ok" if res.status_code == 200 else res.get_json()["error"]["code"]))
        return res

    with (
        patch.object(x, "post", capture),
        patch.object(trial.setup, "Reader", reader),
        trial.setup.candidate(x, x.api, Path(x.path).resolve()) as handles,
        trial.guard(guard),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        page, b = w.request(x, tag, mode, limit=limit, cursor=cursor, expected=expect, race=race)
    (db,) = handles
    ((status, code),) = statuses
    assert (page is not None) == (status == 200)
    if not page:
        assert saved == x.calendar.pager.pager._proofs
    else:
        assert b.proof_rows <= 100 and not b.interrupted and not db.tail
        assert b.steps["core"] <= 75000 and b.steps["optional"] <= 25000
        assert all(p["optional"] <= 12500 for p in b.passes)
        assert not guard or sum(b.ceil) <= 75000
    assert db.released and db.ticks == sum(r[3] for r in db.log) == sum(b.steps.values()) + db.tail
    cap = getattr(b, "ceil", ())
    lanes = Counter()
    for tx, lane, prep, ticks, vm, replan, _scan, _rows, sql, _args in db.log:
        lanes[(tx, lane)] += ticks
        if sql.startswith("PRAGMA"):
            lanes["setup"] += ticks
        if prep is not None:
            lanes["prep"] += prep
            lanes["vm"] += vm
            lanes["replan"] += replan
            lanes["delta"] += ticks - prep - vm
        if "sqlite_schema" in sql:
            lanes[tx] += ticks - (vm or 0)
    print(
        "REQ",
        tag,
        status,
        code,
        b.proof_rows,
        *(lanes[i, k] for k in ("core", "optional") for i in (1, 2)),
        *(lanes[k] for k in ("setup", 1, 2, "prep", "vm", "replan", "delta")),
        db.tail,
        *(cap or ("-", "-")),
        b.passes[0]["reserved"],
        page["entries"][0]["sections"]["linked_items"]["availability"] if page else "-",
        flush=True,
    )
    RESULTS[code] += 1
    return page, b, db


def validate(x, page, b, ref, people=True):
    assert page and [p["rights"] for p in b.passes] == [ref, ref]
    if page["next_cursor"]:
        assert x.calendar.pager.codec.decode(page["next_cursor"])["authorization_valid_until_utc"] == ref["deadline"]
    assert {e["item_id"] for e in page["entries"]} <= set(x.ids)
    if people:
        directory = work.PeopleDirectory(x.db, work.OracleBudget(), observed_at_utc=x.clock, subject="owner")
        directory.label("other")
        assert b.dir_checks == [(directory.proof(), directory.metadata, sorted(directory.transitions))] * 2


def family(x, tag, cache, mode="both"):
    ref = ob.oracle(x.db, x.clock, targets=() if mode == "links" else ("other",))
    assert cache.setdefault("truth", (ref, ob.epoch(x))) == (ref, ob.epoch(x))
    for name in ("next", "first") if "first" in cache else ("first", "next"):
        token = cache["first"]["next_cursor"] if name == "next" else None
        page, b, _ = execute(x, tag + "/" + name, mode=mode, cursor=token)
        validate(x, page, b, ref, mode == "both")
        assert cache.setdefault(name, page) == page
    assert cache["first"]["entries"] != cache["next"]["entries"]


def fixed():
    # Earlier tied-start proof cliffs at unchanged deadline. Hold the epoch
    # fixed across equivalent hypothetical states, not actual grant writes.
    for n, counts in ((40, [5, 6, 7, 8, 1001]), (46, [1, 2, 1001]), (47, [1, 2]), (48, [1, 2])):
        with ob.fixture(n) as x:
            start(x)
            caches = {"both": {}, "links": {}}
            prev = 0
            for count in counts:
                with ob.tx(x.db):
                    ob.batch(
                        x.db,
                        [(f"tie{i}", x.extra[i % 9], ob.SELF if i % 2 == 0 else ob.GROUP, ob.T, None, "read") for i in range(prev, count)],
                    )
                prev = count
                w.old.analyze(x)
                for mode in ("both", "links"):
                    tag = f"ties/{n}/{count}/{mode}"
                    if 2 * (n + 2 + (mode == "both")) > 100:
                        execute(x, tag, mode=mode, expect="capacity_exceeded")
                    else:
                        family(x, tag, caches[mode], mode)
    with ob.fixture(30) as x:
        start(x)
        hidden = ob.catalog.grow(x, 1000, ob.PRIVATE)
        with ob.tx(x.db):
            ob.add_groups(
                x.db, [(f"g{i}", ob.AT, ob.AT, True, True) for i in range(7)] + [(f"p{i}", ob.LATER, ob.AT, True, True) for i in range(200)]
            )
        base9 = {}
        w.old.analyze(x)
        family(x, "nine/base", base9)
        for tag, _ in base.bundle.links(x, hidden):
            if tag == "opaque":
                with ob.tx(x.db):
                    for table in ("calendar_neighbor", "coordination_item_relations"):
                        x.db.execute(f"DELETE FROM {table} WHERE relation_id LIKE 'out-%' OR relation_id LIKE 'in-%'")
            w.old.analyze(x)
            family(x, "nine/" + tag, base9)


def run(matrix):
    print("REQ case http outcome proofs A R OA OR setup loadA loadR prep VM reprepare delta cleanup capA capR linkDebit links")
    if matrix == "shape":
        import shape_gate
        import shape_gate_pressure

        shape_gate.run()
        shape_gate_pressure.run()
        return
    with patch.object(ob.ib, "G_CHECK", work.CHECK):
        if matrix == "fixed":
            fixed()
        elif matrix == "cost":
            import cost_budget

            cost_budget.run()
        elif matrix == "edges":
            import cost_edges

            cost_edges.run()
        elif matrix == "seal":
            import cost_seal

            cost_seal.run()
        elif matrix == "race":
            import cost_races

            cost_races.run()
        elif matrix == "endpoint":
            import cost_endpoint

            cost_endpoint.run()
        elif matrix in (
            "read-ready",
            "write-ready",
            "recovery-ready",
            "read-fence",
            "read-reuse",
            "generation",
            "reservation",
            "writer-proof",
            "priced",
            "slot",
            "read-envelope",
            "cold-envelope",
            "seam-envelope",
            "family",
            "safety",
            "design",
            "design-read",
            "point-envelope",
            "write-envelope",
        ):
            import importlib

            import cost_read_ready

            with cost_read_ready.extended():
                importlib.import_module("cost_" + matrix.replace("-", "_")).run()
                if matrix == "write-envelope":
                    importlib.import_module("cost_recovery_envelope").run()
        elif matrix in ("prefix", "prefix-proof", "prefix-edge", "prefix-revoke", "prefix-compare"):
            import cost_prefix
            import cost_read_ready

            with cost_read_ready.extended():
                cost_prefix.run(matrix)
        elif matrix in ("density", "density-edge", "density-stretch"):
            import cost_density
            import cost_read_ready

            with cost_read_ready.extended():
                cost_density.run(matrix)
        elif matrix in ("boundary", "threshold"):
            import cost_boundary

            cost_boundary.run(matrix)
        elif matrix in ("eligibility", "incremental"):
            import cost_eligibility

            cost_eligibility.run(matrix)
        elif matrix in ("owned", "skew", "location", "writers"):
            import cost_owned

            cost_owned.run(matrix)
        else:
            raise ValueError(matrix)
    print("COMPLETE", matrix, dict(RESULTS))
