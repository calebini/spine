"""SPINE-112 disposable synthetic WAL comparison; no outside file arguments."""

import csv
import sys
from copy import deepcopy
from unittest.mock import patch

import reader_bounds
import reader_trial as trial
from reader_trial import ob, setup, w, wal, work

LINKED = "--linked" in sys.argv

OUT = csv.writer(sys.stdout, lineterminator="\n")


def headers():
    OUT.writerow(
        [
            "case",
            "n",
            "k",
            "grants",
            "label_pairs",
            "engine",
            "stat1",
            "stat4",
            "page",
            "outcome",
            "proofs",
            "core",
            "optional",
            "assembly",
            "release",
            "setup",
            "schema_load",
            "prepare",
            "vm",
            "replans",
            "tail",
            "reserve_A",
            "reserve_R",
            "prior",
            "links_reserve",
            "links",
        ]
    )


def single(x, api, path, kind, tag, ref, base, which, limit=1, token=None, expect=("ok", "capacity_exceeded"), witness=False, race=None):
    enforce = kind == "alt" and not witness
    page, b, db = trial.request(x, api, path, kind, ref, limit, token, expect, enforce, race)
    h = len(ref[0]["grants"])
    k = 1 + len(ref[0]["groups"])
    n = len(ref[-1])
    first = b.passes[0]
    cost = trial.bounds(n, k, h)
    native = kind != "python"
    if native:
        # Interrupts can lag VM_STEP. Include cleanup separately too.
        load = sum(r[2] for r in db.log if "sqlite_schema" in r[8])
        prep = sum(r[2] for r in db.log) - load
        vm = sum(r[4] for r in db.log)
        replan = sum(r[5] for r in db.log)
        if page:
            assert all(not r[6] or "sqlite_schema" in r[8] for r in db.log)
            assert all((r[3] == r[2] + r[4] or r[5]) for r in db.log)
        meters = [load, prep, vm, replan]
    else:
        meters = ["-"] * 4
    outcome = "ok"
    if page:
        assert page == base.setdefault(which, page)
        if which == "first":
            assert x.calendar.pager.codec.decode(page["next_cursor"])["authorization_valid_until_utc"] == ref[0]["deadline"]
        if kind == "alt":
            reader_bounds.verify(db, b)
        assert not enforce or sum(cost) <= 75000
    elif expect == "access_changed":
        outcome = "stale"
    elif getattr(b, "refused", False):
        assert sum(cost) > 75000
        outcome = "reserve"
    elif b.proof_rows > 100:
        outcome = "proof"
    elif b.proof_rows == 100 and b.steps["core"] <= 75000:
        # Membership lookup finds the 101st proof before admitting it.
        assert 2 * (k + h + n + 4) > 100 and db.log[-2][7] == 1 and "ob_slot" in db.log[-2][8], (b.proof_rows, db.log[-2])
        outcome = "sentinel"
    else:
        assert b.steps["core"] > 75000
        outcome = "vm"
    # Same program on Python's native library through both public interfaces.
    if kind != "alt":
        result = (outcome, b.proof_rows, b.steps, db.tail)
        assert result == base.setdefault((tag, which, "parity"), result), result
    OUT.writerow(
        [
            tag,
            n,
            k,
            h,
            first["directory_pairs"],
            kind,
            *setup.stats(x),
            ("witness-" if witness else "") + which,
            outcome,
            b.proof_rows,
            b.steps["core"],
            b.steps["optional"],
            first["core"],
            b.passes[1]["core"] if len(b.passes) > 1 else "-",
            sum(p["setup"] for p in b.passes),
            *meters,
            db.tail,
            *(cost if enforce else ["-", "-"]),
            trial.prior(n),
            first["reserved"],
            page["entries"][0]["sections"]["linked_items"]["availability"] if page else "-",
        ]
    )
    sys.stdout.flush()
    return page


def readers(x):
    for kind in ("linked", "python") if LINKED else ("alt", "stock", "python"):
        api = wal.engine("linked" if LINKED else "stock" if kind == "python" else kind)
        with wal.image(x, api) as (path, keeper):
            yield api, path, kind, keeper


def pair(x, tag, base, full=False):
    ref = work.truth(x)
    assert base.setdefault("ref", ref) == ref and base.setdefault("epoch", ob.epoch(x)) == ob.epoch(x)
    for api, path, kind, _ in readers(x):
        args = (x, api, path, kind, tag, ref, base)
        first = single(*args, "first")
        if not first and kind == "alt" and "first" not in base:
            single(*args, "first", witness=True)
        if "first" in base:
            nxt = single(*args, "next", token=base["first"]["next_cursor"])
            assert bool(first) == bool(nxt)
        if full:
            all_rows = single(*args, "full", limit=100)
            assert bool(first) == bool(all_rows)
            if first:
                assert first["entries"] + nxt["entries"] == all_rows["entries"][:2]


def transition(x, base, race=False):
    before = work.truth(x)
    assert "first" in base
    token = base["first"]["next_cursor"]
    x.clock = ob.T
    after = work.truth(x)
    new = {}
    for api, path, kind, _ in readers(x):
        args = (x, api, path, kind, "deadline", after, new)
        saved = deepcopy(x.calendar.pager.pager._proofs)
        single(*args, "old", token=token, expect="access_changed")
        assert saved == x.calendar.pager.pager._proofs
        if race:
            x.clock = ob.BEFORE
            single(
                x, api, path, kind, "clock", before, base, "race", limit=2, expect="access_changed", race=lambda: setattr(x, "clock", ob.T)
            )
            assert saved == x.calendar.pager.pager._proofs
        single(*args, "refresh", limit=100)
    x.clock = ob.BEFORE


def permissions(n, k):
    with ob.fixture(n, True) as x:
        work.seed(x, k)
        base = {}
        pair(x, "plain", base, True)
        w.old.analyze(x)
        pair(x, "seed", base)
        for tag in ("rejected", "later", "pending"):
            with ob.tx(x.db):
                if tag == "pending":
                    ob.add_groups(x.db, [(f"pending-{i}", ob.LATER, ob.AT, True, True) for i in range(1000)])
                elif tag == "later":
                    ob.batch(x.db, [(f"late-{i}", x.extra[1], ob.SELF, ob.LATER, None, "read") for i in range(1000)])
                else:
                    ob.batch(
                        x.db,
                        [
                            (f"reject-{i}", x.extra[2], ob.SELF, ob.AT, None, ["revoked", "missing", "stale", "wrong"][i % 4])
                            for i in range(1000)
                        ],
                    )
            pair(x, tag + "-prior", base)
            w.old.analyze(x)
            pair(x, tag, base, tag == "pending")
        if "first" in base:
            transition(x, base, race=k == 2)


def links(n, counts):
    with ob.fixture(n, True) as x:
        work.seed(x, 2)
        hidden = ob.catalog.grow(x, 1000, ob.PRIVATE)
        with ob.tx(x.db):
            ob.add_groups(x.db, [(f"pending-{i}", ob.LATER, ob.AT, True, True) for i in range(200)])
            ob.batch(x.db, [(f"expired-{i}", s, ob.GROUP, ob.AT, ob.BEFORE, "read") for i, s in enumerate(hidden)])
        old_k = 2
        for k in counts:
            assert k >= old_k
            if k > old_k:
                with ob.tx(x.db, True):
                    ob.add_groups(x.db, [(f"extra{i}", ob.AT, ob.AT, True, True) for i in range(old_k, k)])
            old_k = k
            base = {}
            for tag in ("baseline", "private", "mixed", "opaque"):
                if tag == "private":
                    for i, item in enumerate(hidden):
                        w.bare(x, x.ids[0], item, f"out-{i}")
                        w.bare(x, item, x.ids[0], f"in-{i}", "depends_on")
                elif tag == "mixed":
                    with ob.tx(x.db):
                        x.db.executemany(
                            "INSERT INTO coordination_item_relations VALUES(?,?,?,'part_of','active',?,'owner','{ }')",
                            [
                                (f"opaque-{i}-{j}", s, t, ob.AT)
                                for i, s in enumerate(x.ids)
                                for j, t in enumerate(x.ids)
                                if s != t and (i, j) != (0, 1)
                            ],
                        )
                elif tag == "opaque":
                    with ob.tx(x.db):
                        for table in ("calendar_neighbor", "coordination_item_relations"):
                            x.db.execute(f"DELETE FROM {table} WHERE relation_id LIKE 'out-%' OR relation_id LIKE 'in-%'")
                pair(x, tag + "-prior", base)
                w.old.analyze(x)
                pair(x, tag, base, tag == "mixed")
            with ob.tx(x.db):
                x.db.execute("DELETE FROM coordination_item_relations WHERE relation_id LIKE 'opaque-%'")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    headers()
    cases = [arg for arg in sys.argv[1:] if arg != "--linked"]
    # Apply the same operation-set check to the fixture writer on older
    # builds, too. No installed module is changed. Linked mode never
    # selects or falls back to the local alternative.
    with patch.object(ob.ib, "G_CHECK", work.CHECK):
        if cases[0] == "links":
            links(int(cases[1]), list(map(int, cases[2:])))
        else:
            for case in cases:
                permissions(*map(int, case.split("-")))
