"""SPINE-112: in-process POSTs on synthetic fixtures, never a service or v2 wire.

Use reader_api_isolated for the target. --linked pairs the supported Python
sqlite3 driver with C counters on the SAME library, never an alternate build.
"""

import argparse
import io
import sqlite3
import time
import unittest
from collections import Counter
from copy import deepcopy
from functools import partial
from pathlib import Path
from unittest.mock import patch

import reader_bounds
import reader_target
import reader_target_bundle as bundle
import reader_trial as trial
from reader_trial import ob, w, wal, work

from tests.test_calendar_http import RANGE, CalendarHTTPTests

TOTAL = Counter()
ACTUAL_CHECK = work.validate


def admission():
    # Unmodified checkout tests FIRST. No patched pager or readers here.
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(CalendarHTTPTests)
    result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
    if not result.wasSuccessful():
        raise AssertionError((result.failures + result.errors)[0][1])
    assert result.testsRun == 6 and not result.skipped
    print("V1", RANGE, result.testsRun, "HTTP cases passed")


def baseline(x):
    assert x.db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert x.calendar.clock is time.monotonic
    assert x.db.execute("PRAGMA user_version").fetchone()[0] == 0
    x.db.execute("PRAGMA user_version=112")
    assert Path(str(x.path) + "-wal").stat().st_size > 32
    assert Path(str(x.path) + "-shm").is_file()
    return {}


def truth(x):
    if x.key == ob.GROUP:
        return work.truth(x)
    rights = ob.oracle(x.db, x.clock, targets=("other",))
    directory = work.PeopleDirectory(x.db, work.OracleBudget(), observed_at_utc=x.clock, subject="owner")
    labels = {"other": directory.label("other")}
    return rights, (directory.proof(), directory.metadata, sorted(directory.transitions)), labels, set(x.ids)


def check(x, b, page, ref, *, continuation):
    rights, directory, labels, ids = ref
    # The earlier two-page oracle assumes a terminal multi-entry page
    # was requested in one shot. Check actual suffixes in chain() instead.
    if x.key == ob.GROUP and x.extra[0] in ids and (not continuation or page["has_more"]):
        ACTUAL_CHECK(x, b, page, ref)
    assert b.dir_checks == [directory, directory] and b.transition == rights["deadline"]
    for p in b.passes:
        assert p["rights"] == rights and p["visits"] == p["owner_reads"] == len(rights["grants"])
        assert p["distinct_owners"] == len(ids)
    assert page["entries"] and not page["unplaced_items"]
    if page["next_cursor"]:
        token = x.calendar.pager.codec.decode(page["next_cursor"])
        assert token["authorization_valid_until_utc"] == rights["deadline"]
    edges = {"edge"}
    if x.key == ob.GROUP and x.extra[0] in ids:
        edges.add("grant-edge")
    links = page["link_map"]
    assert {v["item_id"] for v in links["endpoints"]} <= ids
    for edge in links["relations"]:
        assert edge["relation_id"] in edges
        assert {edge["source_item_id"], edge["target_item_id"]} <= ids
    seen = set()
    for entry in page["entries"]:
        assert entry["item_id"] in ids
        people = entry["sections"]["people"]
        assert people["availability"] == "available"
        for person in people["value"]["projection"]["subjects"]:
            s = person["subject_id"]
            assert labels[s] == person["label"]
            seen.add(s)
    if not continuation and not page["has_more"] and len(page["entries"]) > 1:
        assert seen == labels.keys()
        assert {e["item_id"] for e in page["entries"]} == ids
        ok = page["entries"][0]["sections"]["linked_items"]["availability"] == "available"
        assert {r["relation_id"] for r in links["relations"]} == (edges if ok else set())


def summary(db, b, ref):
    rights, _, _, ids = ref
    n, k, h = len(ids), 1 + len(rights["groups"]), len(rights["grants"])
    caps = trial.ceilings(n, k, h)
    caps.update(
        people=trial.prior(n),
        owner=trial.old.linkcost("owner", 2 * n * k, 4),
        pair=trial.old.linkcost("pair", 2 * n * len(b.shared), 2) if hasattr(b, "shared") else 0,
        verify=trial.old.linkcost("verify", 2),
    )
    reserve = trial.bounds(n, k, h)
    program = dict(caps=caps, reserve=reserve, prior=b.passes[0]["reserved"])
    stats, gaps = reader_target.assess(db, program)
    return stats, gaps, reserve


def run(x, tag, ref, limit=1, token=None, expect="ok", account="owner", race=None, only=None):
    """Same Flask app and cursor family across paired POSTs. Single writer for races."""
    assert not x.db.in_transaction and (not race or only)
    original = x.post
    statuses = []

    def capture(body):
        headers = x.headers(account) if account != "missing" else {**x.headers(), "X-Spine-Account-ID": "missing"}
        r = original(body, headers=headers)
        statuses.append(r.status_code)
        if r.status_code == 200:
            assert r.get_json()["subject_id"] == account
        return r

    rows = []
    for kind in [only] if only else ("python", "linked"):
        saved = deepcopy(x.calendar.pager.pager._proofs)
        with patch.object(x, "post", capture), patch.object(work, "validate", partial(check, continuation=token is not None)):
            page, b, db = trial.request(x, x.api, Path(x.path), kind, ref, limit, token, expect, True, race)
        assert page or saved == x.calendar.pager.pager._proofs
        assert db.tail == 0 and not b.interrupted
        assert b.steps["core"] <= 75000 and b.steps["optional"] <= 25000
        assert all(p["optional"] <= 12500 for p in b.passes)
        assert b.bounds["core_sql_vm_steps"] == 75000 and b.bounds["request_milliseconds"] == 5000
        assert bool(page) == (expect == "ok")
        if expect == "capacity_exceeded":
            assert b.proof_rows == 101 or (b.refused and sum(b.ceil) > 75000)
        if race:
            assert len(b.passes) == 2 and b.passes[0]["rights"] == ref[0]
        rows.append((statuses[-1], page, b.proof_rows, b.steps, [(r[0], r[1], r[3], r[7], r[8], r[9]) for r in db.log]))
        TOTAL[kind] += 1
    assert len(rows) == len(statuses) and rows[0] == rows[-1], tag
    # Native statistics for every paired request. Single Python race
    # replays are independently checked in fresh fixtures using C.
    stats, gaps, reserve = summary(db, b, ref)
    if not hasattr(b, "ceil"):
        # Pre-assembly denials have no applicable success-shape reservation.
        gaps = "early"
    if kind == "python":
        gaps = "callbacks"
    if page:
        assert b.ceil == reserve and sum(reserve) <= 75000
        if not x.api.stat4:
            assert all(p["core"] <= cap for p, cap in zip(b.passes, reserve, strict=True))
            if kind == "linked":
                assert gaps == "-", (tag, gaps)
                reader_bounds.verify(db, b)
    if expect != "ok":
        TOTAL[expect] += 1
    link = page["entries"][0]["sections"]["linked_items"]["availability"] if page else "-"
    print(
        "ROW",
        tag,
        statuses[-1],
        expect,
        link,
        b.proof_rows,
        stats["core1"],
        stats["core2"],
        stats["optional1"],
        stats["optional2"],
        stats["setup"],
        stats["load"],
        stats["prepare"],
        stats["vm"],
        stats["replan"],
        stats["delta"],
        sum(b.ceil) if hasattr(b, "ceil") else "-",
        b.passes[0]["reserved"],
        gaps,
        flush=True,
    )
    return page


def pair(x, cache, tag, full=False):
    ref = truth(x)
    assert cache.setdefault("truth", ref) == ref and cache.setdefault("epoch", ob.epoch(x)) == ob.epoch(x)
    # Consult the ORIGINAL proof on a changed fixture before minting any replacement.
    if "first" in cache:
        nxt = run(x, tag + "/next", ref, token=cache["first"]["next_cursor"])
        assert nxt == cache["next"]
    first = run(x, tag + "/first", ref)
    assert cache.setdefault("first", first) == first
    if "next" not in cache:
        nxt = run(x, tag + "/next", ref, token=first["next_cursor"])
        cache["next"] = nxt
    assert first["entries"][0]["item_id"] != nxt["entries"][0]["item_id"]
    if full:
        all_rows = run(x, tag + "/full", ref, 100)
        assert cache.setdefault("full", all_rows) == all_rows
        assert first["entries"] + nxt["entries"] == all_rows["entries"][:2]


def personal(api):
    with w.revised(), w.fixture(ob.SELF, 30) as x:
        x.api = api
        x.clock = ob.BEFORE
        x.calendar.now = lambda: x.clock
        ob.ib.install(x)
        with ob.tx(x.db, True):
            ob.add_groups(x.db, [("directory", ob.AT, ob.AT, False, True)])
        ob.catalog.grow(x, 40, ob.PRIVATE)
        with ob.ib.indexed():
            cache = baseline(x)
            pair(x, cache, "personal", True)
            w.old.analyze(x)
            pair(x, cache, "personal/stats", True)


def chain(x, cache, tag):
    """Exhaust an actual page family and compare to the unpaged oracle."""
    token = None
    entries = []
    family = None
    facts = {name: {} for name in ("relations", "endpoints")}
    while True:
        page = run(x, tag + "/p" + str(len(entries)), cache["truth"], 7, token)
        # Limit is part of the v1 query digest. Compare hashes only
        # inside a family, but entries and link facts across page sizes.
        identity = page["query_hash"], page["source_snapshot_hash"]
        if family is None:
            family = identity
        assert identity == family and page["query_hash"] != cache["full"]["query_hash"]
        entries.extend(page["entries"])
        for name, key in (("relations", "relation_id"), ("endpoints", "item_id")):
            for row in page["link_map"][name]:
                assert facts[name].setdefault(row[key], row) == row
        assert len(entries) <= len(cache["truth"][-1])
        token = page["next_cursor"]
        if not token:
            break
    assert entries == cache["full"]["entries"]
    for name, key in (("relations", "relation_id"), ("endpoints", "item_id")):
        assert facts[name] == {r[key]: r for r in cache["full"]["link_map"][name]}


def group(api, k):
    with ob.fixture(19 if k >= 16 else 30, True) as x:
        x.api = api
        work.seed(x, k)
        if k == 16:
            hidden = ob.catalog.grow(x, 1000, ob.PRIVATE)
            assert len(hidden) == 972
            with ob.tx(x.db):
                ob.add_groups(x.db, [(f"pending-{i}", ob.LATER, ob.AT, True, True) for i in range(200)])
                ob.batch(x.db, [(f"expired-{i}", s, ob.GROUP, ob.AT, ob.BEFORE, "read") for i, s in enumerate(hidden)])
        cache = baseline(x)
        tag = f"group{k}"
        if k in (13, 19):
            for suffix in ("plain", "stats"):
                if suffix == "stats":
                    w.old.analyze(x)
                run(x, tag + "/" + suffix, truth(x), expect="capacity_exceeded")
            return
        pair(x, cache, tag, True)
        w.old.analyze(x)
        pair(x, cache, tag + "/stats")
        if k in (16, 18):
            for state, _ in bundle.permissions(x) if k == 18 else bundle.links(x, hidden):
                if state == "opaque":
                    with ob.tx(x.db):
                        for table in ("calendar_neighbor", "coordination_item_relations"):
                            x.db.execute(f"DELETE FROM {table} WHERE relation_id LIKE 'out-%' OR relation_id LIKE 'in-%'")
                pair(x, cache, state + "/prior")
                w.old.analyze(x)
                pair(x, cache, state + "/stats", True)
        assert not x.db.execute("PRAGMA foreign_key_check").fetchone()
        if k in (16, 18):
            chain(x, cache, tag)
        if k == 18:
            cursor = cache["first"]["next_cursor"]
            x.clock = ob.T
            after = truth(x)
            assert after[-1] == cache["truth"][-1] | {x.extra[1]}
            assert {g[0] for g in after[0]["grants"]} == {"edit", "redundant", "future", "tied"}
            run(x, "deadline/stale", after, token=cursor, expect="access_changed")
            run(x, "deadline/fresh", after, 100)


def guardrails(api, kind):
    with ob.fixture(30, True) as x:
        x.api = api
        work.seed(x, 2)
        baseline(x)
        w.old.analyze(x)
        tag = kind + "/"
        ref = truth(x)
        first = run(x, tag + "issue", ref, only=kind)
        token = first["next_cursor"]
        if kind == "python":
            prefix, mac = token.rsplit(".", 1)
            bad = prefix + "." + ("A" if mac[0] != "A" else "B") + mac[1:]
            run(x, "tamper", ref, token=bad, expect="invalid_request")
            run(x, "cross_account", ref, token=token, account="other", expect="access_changed")
            run(x, "unknown", ref, account="missing", expect="identity_unavailable")

        def mutate():
            assert not x.db.in_transaction
            with ob.tx(x.db, True):
                ob.revoke(x.db, "read")
                ob.revoke(x.db, "edit")

        run(x, tag + "revoke", ref, limit=100, expect="access_changed", race=mutate, only=kind)
        after = truth(x)
        assert after[-1] == ref[-1] - {x.extra[0]}
        run(x, tag + "old", after, token=token, expect="access_changed", only=kind)
        fresh = run(x, tag + "fresh", after, 100, only=kind)
        assert x.extra[0] not in str(fresh)
        assert {r["relation_id"] for r in fresh["link_map"]["relations"]} == {"edge"}

        # A visible D-02 label changes without an epoch bump. Abort even
        # on a small page where the second pass must protect the full buffer.
        epoch = ob.epoch(x)

        def rename():
            with ob.tx(x.db):
                assert x.db.execute("UPDATE subjects SET display_name='Changed' WHERE subject_id='other'").rowcount == 1

        run(x, tag + "rename", after, expect="access_changed", race=rename, only=kind)
        renamed = truth(x)
        assert renamed[2]["other"]["display_name"] == "Changed" and renamed[0] == after[0] and ob.epoch(x) == epoch
        run(x, tag + "renamed", renamed, 100, only=kind)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--linked", required=True, action="store_true")
    parser.add_argument("--matrix", choices=("smoke", "access", "links"), required=True)
    args = parser.parse_args()
    if not __debug__ or not args.linked:
        raise RuntimeError("Run linked with assertions")
    api = wal.engine("linked")
    assert api.version == sqlite3.sqlite_version
    admission()
    print("ROW tag HTTP result links proofs coreA coreR optA optR setup load prep vm replan delta coreCap linkCap issues")
    with patch.object(ob.ib, "G_CHECK", work.CHECK):
        if args.matrix != "links":
            personal(api)
        if args.matrix == "access":
            for k in (11, 12, 13, 19, 18):
                group(api, k)
        if args.matrix == "links":
            group(api, 16)
        if args.matrix != "access":
            for kind in ("python", "linked"):
                guardrails(api, kind)
    print("DONE", dict(TOTAL))


if __name__ == "__main__":
    main()
