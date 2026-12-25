"""Pressure and privacy controls for the four-key owner seek. Disposable fixtures only."""

import plans
from catalog import AT, GROUP, PRIVATE, fixture, grow
from owned_neighbors import bare, revised
from probe import inspect, record
from statistics_probe import two_transactions


def privacy(stats):
    with fixture(GROUP, 40, edge=False) as x:
        others = grow(x, 1000, PRIVATE)
        root = x.ids[0]
        fence = plans.reserve("owner", 160, 1)
        expected = {}
        token = None
        for variant in ("empty", "private", "opaque"):
            if variant == "private":
                # All 1,920 active links touch one visible root; the other
                # endpoints are private. Two different stored directions.
                for i, other in enumerate(others):
                    bare(x, root, other, f"out-{i}")
                    bare(x, other, root, f"in-{i}", "depends_on")
            if variant == "opaque":
                with x.db:
                    x.db.executemany(
                        "INSERT INTO coordination_item_relations VALUES(?,?,?,'part_of','active',?,'owner','{ }')",
                        [(f"opaque-{i}-{j}", s, t, AT) for i, s in enumerate(x.ids) for j, t in enumerate(x.ids) if s != t],
                    )
            if stats:
                with x.db:
                    x.db.execute("ANALYZE")
            for delta in (-1, 0, 1):
                result, budget = two_transactions(x, room=fence + delta)
                inspect(x, result, "both", x.ids, [], available=delta > 0)
                assert expected.setdefault(delta, result) == result
                for p in budget.passes:
                    assert p["reserved"] == fence and not p["matches"]
                    assert p["owner_n"] == (160 if delta > 0 else 0)
                print("boundary", stats, variant, delta, budget.steps["core"], budget.steps["optional"], fence)
            if token is None:
                page, _ = two_transactions(x, limit=1)
                token = page["next_cursor"]
            page, _ = two_transactions(x, limit=1, cursor=token)
            assert page["entries"][0]["item_id"] == x.ids[1]
        bare(x, root, x.ids[1], "visible", "depends_on")
        if stats:
            with x.db:
                x.db.execute("ANALYZE")
        result, budget = two_transactions(x)
        inspect(x, result, "both", x.ids, ["visible"])
        record("skew-stats" if stats else "skew", x, budget)


def witness():
    with fixture(GROUP, 40, edge=False) as x:
        # Structural control: same canonical ID appears on both sides.
        root = x.ids[0]
        bare(x, root, root, "self")
        for stats in (False, True):
            if stats:
                with x.db:
                    x.db.execute("ANALYZE")
            for room in (2526, 2731, 2732):
                r, b = two_transactions(x, room=room)
                inspect(x, r, "both", x.ids, ["self"] if room > 2731 else [], available=room > 2731)
                for p in b.passes:
                    assert p["owner_rows"] == (1 if room == 2526 else 2)
                    assert p["verify_n"] == int(room > 2731)
                    assert p["missing"] == 0
                print("witness", stats, room, b.passes[0]["owner_rows"], b.passes[0]["verify_n"])


if __name__ == "__main__":
    with revised():
        witness()
        for analyzed in (False, True):
            privacy(analyzed)
