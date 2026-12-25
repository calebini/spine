"""Reproduce the query comparison on disposable fixtures. See the parent note."""

import platform
import sqlite3
from collections import Counter

from catalog import GROUP, PRIVATE, SELF, fixture, grow
from measurement import sample
from plans import reserve

SIZES = (30, 40, 45, 46, 47, 48, 49, 50, 51, 100, 101, 300, 500, 1000)


def inspect(x, r, shape, ids, edges, *, available=True):
    assert not r["unplaced_items"]
    assert {e["item_id"] for e in r["entries"]} == set(ids)
    assert len(r["entries"]) == len(ids)
    assert {rel["relation_id"] for rel in r["link_map"]["relations"]} == set(edges)
    for entry in r["entries"]:
        links = entry["sections"]["linked_items"]
        assert links["availability"] == ("not_requested" if shape == "basic" else "available" if available else "unavailable")
        if available and shape != "basic":
            expected = {
                rel["relation_id"]
                for rel in r["link_map"]["relations"]
                if entry["item_id"] in (rel["source_item_id"], rel["target_item_id"])
            }
            assert set(links["value"]["relation_ids"]) == expected
        if entry["item_id"] == x.ids[0] and shape == "both":
            people = entry["sections"]["people"]["value"]
            assert people["responsibility_state"] == "assigned"
            assert people["projection"]["associations"] == [
                dict(item_subject_role_id="role", subject_id="other", role="assignee", status="active")
            ]
            label = people["projection"]["subjects"][0]["label"]["availability"]
            assert label == ("available" if x.key == GROUP else "not_disclosed")


def record(label, x, b):
    c = sum(b.passes, Counter())
    assert len(b.passes) == 2
    for p in b.passes:
        if p["probes"]:
            assert p["reserved"] == sum(
                reserve(name, p[name + "_n"], p[name + "_rows"] + int(bool(p[name + "_n"])))
                for name in ("owner", "pair", "verify", "summary")
            )
            assert p["prior"] + p["reserved"] < 12500
    print(
        label,
        x.key[0],
        x.size,
        len(x.ids),
        b.candidates,
        b.proof_rows,
        len(b.resources),
        c["core"],
        c["optional"],
        c["start_n"] + c["cover_n"] + c["evaluate_n"],
        c["probes"],
        c["matches"],
        c["link_vm"],
        c["reserved"],
        c["prior"],
        c["core"] + c["core_padding"],
        sep=",",
    )


def matrix(key, n, *, private=False):
    with fixture(key, n) as x:
        baseline = {}
        for size in SIZES if n == 30 and not private else (n, 300, 1000):
            grow(x, size, PRIVATE if private else None)
            assert x.db.execute("SELECT COUNT(*) FROM calendar_item").fetchone()[0] == size
            for shape in ("basic", "links", "both", "day"):
                day = shape == "day"
                mode = "both" if day else shape
                r, b = sample(x, mode, day=day)
                visible = x.ids[:1] if day else x.ids
                inspect(x, r, mode, visible, [] if mode == "basic" else ["edge"])
                assert not r["has_more"]
                k = 1 + (key == GROUP)
                assert b.proof_rows == 2 * (2 * k + (2 if day else n) + (mode == "both"))
                assert b.candidates == 2 * len(visible)
                assert all(p["start_rows"] == len(visible) and not p["cover_rows"] for p in b.passes)
                assert b.steps["core"] + sum(p["core_padding"] for p in b.passes) <= 75000
                if mode != "basic":
                    assert all(p["probes"] == 2 * k * len(visible) for p in b.passes)
                    (edge,) = r["link_map"]["relations"]
                    assert [edge["source_item_id"], edge["target_item_id"]] == x.ids[:2]
                    assert {e["item_id"] for e in r["link_map"]["endpoints"]} == set(x.ids[:2])
                # Compare the logical answer, not the changing access epoch.
                value = (r["entries"], r["link_map"], r["coverage"], len(b.resources), [dict(p) for p in b.passes])
                assert baseline.setdefault(shape, value) == value
                record(("private-" if private else "") + shape, x, b)


def main():
    print(platform.python_version(), sqlite3.sqlite_version)
    print(
        "case,owner,total,roots,candidates,proofs,resources,core,optional,time_ranges,probes,matches,link_ticks,reserve,prior,charged_core"
    )
    for key in [GROUP, SELF]:
        for roots in [30, 40]:
            matrix(key, roots)
    matrix(SELF, 30, private=True)


if __name__ == "__main__":
    main()
