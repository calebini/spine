"""Cross-check privacy, budget and pagination on the fixture-only path."""

import sqlite3

from catalog import GROUP, PRIVATE, SELF, adopt, bare, event, fixture, grow, scope
from measurement import sample
from plans import reserve
from probe import inspect, record

from spine.ledger import create_next_item_version
from tests.test_calendar_http import AT


def private_edges():
    with fixture(GROUP, 40, edge=False) as x:
        hidden = grow(x, 41, PRIVATE)[0]
        pending = event(x, "unowned", True)
        fence = reserve("owner", 160, 1)
        baseline = {}
        r, _ = sample(x, limit=1)
        token = r["next_cursor"]
        for variant in ["empty", "private", "opaque", "pending"]:
            with x.db:
                if variant == "private":
                    for i, item in enumerate(x.ids):
                        bare(x, item, hidden, f"private-{i}")
                        bare(x, hidden, item, f"in-{i}", "depends_on")
                if variant == "opaque":
                    x.db.executemany(
                        """INSERT INTO coordination_item_relations VALUES(?,?,?,'part_of','active',?,'owner','{ }')""",
                        [(f"opaque-{i}-{j}", s, t, AT) for i, s in enumerate(x.ids) for j, t in enumerate(x.ids) if s != t],
                    )
                if variant == "pending":
                    # One valid direction, opposite is not yet adopted.
                    x.db.execute("INSERT INTO calendar_build VALUES(1,?,1,'building')", ("b" * 32,))
                    for side in ["in", "out"]:
                        x.db.execute(
                            "INSERT INTO calendar_build_seek VALUES(?,?,'subject_group','group',NULL,NULL,NULL,NULL,1)", (pending, side)
                        )
                    for i, item in enumerate(x.ids):
                        bare(x, item, pending, f"pending-{i}")
                        x.db.execute(
                            "INSERT INTO calendar_neighbor VALUES(?,'subject_group','group','out',1,?,1,?)", (item, pending, f"pending-{i}")
                        )
            for extra in (-1, 0, 1):
                r, b = sample(x, room=fence + extra)
                inspect(x, r, "both", x.ids, [], available=extra > 0)
                assert baseline.setdefault(extra, r) == r
                assert all(p["reserved"] == fence and p["matches"] == 0 for p in b.passes)
                print(variant, extra, b.passes[0]["prior"], b.passes[0]["link_vm"], fence)
            page, _ = sample(x, limit=1, cursor=token)
            assert page["entries"][0]["item_id"] == x.ids[1]
        # An authorized relation remains available in spite of all the above.
        bare(x, *x.ids[:2], "public", "depends_on")
        r, b = sample(x)
        inspect(x, r, "both", x.ids, ["public"])
        record("authorized", x, b)


def overflow():
    with fixture(GROUP, 0, edge=False, role=False) as x:
        for size in (0, 1000):
            grow(x, size)
            r, b = sample(x)
            inspect(x, r, "both", [], [])
            assert b.proof_rows == 8 and b.candidates == 0 and not any(p["probes"] for p in b.passes)
            record("empty-range", x, b)
    with fixture(GROUP, 46) as x:
        r, b = sample(x, "basic")
        assert b.proof_rows == 100
        inspect(x, r, "basic", x.ids, [])
        for limit in [1, 100]:
            r, b = sample(x, "both", limit=limit)
            # Release stops at the 46th candidate, before attempting 46
            # owner checks in the 45 remaining slots.
            assert r is None and b.proof_rows == 55 and b.passes[1]["start_rows"] == 46
            print("proof overflow", limit, b.proof_rows, "+46")
    with fixture(GROUP, 40, edge=False) as x:
        for i, s in enumerate(x.ids):
            for j, t in enumerate(x.ids[:5]):
                if s != t:
                    bare(x, s, t, f"dense-{i}-{j}")
        r, b = sample(x)
        inspect(x, r, "both", x.ids, [], available=False)
        assert b.passes[0]["reserved"] > 12500
        print("dense", b.passes[0]["matches"], b.passes[0]["relations"], b.passes[0]["reserved"])


def granted():
    with fixture(SELF, 30, edge=False) as x:
        other = [event(x, "shared"), event(x, "outside", True)]
        adopt(x, other, PRIVATE)
        x.provision(
            grants=[
                dict(
                    operation="create",
                    resource_kind="item",
                    resource_id=item,
                    resource_owner_revision="1",
                    grantee=scope(SELF),
                    operations=["item.read"],
                    starts_at_utc=AT,
                    ends_at_utc=None,
                )
                for item in other + [x.ids[0]]
            ]
        )
        bare(x, other[0], x.ids[0], "incoming")
        bare(x, x.ids[1], other[1], "outgoing", "depends_on")
        bare(x, other[0], other[1], "between")
        r, b = sample(x)
        inspect(x, r, "both", x.ids + other[:1], ["incoming", "outgoing", "between"])
        assert b.proof_rows == 2 * (2 + 3 + 32 + 1)
        assert all(p["probes"] == 186 and p["matches"] == 4 and p["missing"] == 1 for p in b.passes)
        record("grants", x, b)


def pages():
    with fixture(GROUP) as x:
        grow(x, 1000)
        expected, _ = sample(x)
        for size in (1, 10, 50, 100):
            token = None
            entries = []
            chain = set()
            links = {}
            pages = 0
            while True:
                assert pages < 30
                r, b = sample(x, limit=size, cursor=token)
                assert b.proof_rows == 70
                entries += r["entries"]
                chain.add(r["source_snapshot_hash"])
                for rel in r["link_map"]["relations"]:
                    assert links.setdefault(rel["relation_id"], rel) == rel
                pages += 1
                if not r["has_more"]:
                    break
                token = r["next_cursor"]
            assert len(chain) == 1 and entries == expected["entries"] and list(links.values()) == expected["link_map"]["relations"]
            print("pages", size, pages, "complete")


def detail_history():
    with fixture(GROUP) as x:
        db = x.db
        item = x.ids[1]
        # Keep SQLite's IfEmpty branch from masking the details-first walk.
        seed = "2025-01-01T10:00:00Z"
        x.appointment(
            "unowned-series",
            dict(
                anchor_kind="instant_utc",
                utc_instant=seed,
                recurrence_set=dict(
                    time_basis="instant_utc",
                    rules=[dict(frequency="DAILY", seed=seed, start_bound=seed, end_condition=dict(kind="count", count="2"))],
                ),
            ),
        )
        start = 1
        for size in (1, 100, 1000, 5000):
            for v in range(start + 1, size + 1):
                create_next_item_version(
                    db,
                    item_id=item,
                    target_version=v - 1,
                    created_at_utc=AT,
                    created_by_subject_id="owner",
                    supporting_command_id=f"copy-{v}",
                )
            with db:
                db.execute("UPDATE calendar_item SET item_version=? WHERE item_id=?", (size, item))
                db.execute("UPDATE calendar_owner_stamp SET generation=generation+1")
            old, legacy = sample(x, "basic", legacy_seed=True)
            new, b = sample(x, "basic")
            inspect(x, new, "basic", x.ids, [])
            if old:
                assert old == new
            if sqlite3.sqlite_version == "3.53.2":
                assert (old is None) == (size == 5000) and b.steps["core"] == 43120
            print("versions", size, "legacy", legacy.steps["core"] if old else "capacity_exceeded", "source-first", b.steps["core"])
            start = size


if __name__ == "__main__":
    detail_history()
    granted()
    overflow()
    private_edges()
    pages()
