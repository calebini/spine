"""SPINE-112 exact verification, repeated sides and real link overflow."""

from pathlib import Path
from unittest.mock import patch

import plans
from cost_gate import base, execute, ob, start, trial, w, wal, work
from reader_target import Meter


def run():
    with ob.fixture(40) as x:
        start(x)
        original = trial.old.linkcost

        def charge(name, n, emits=0):
            return 64 * ((n + 99) // 100) + 45 * n if name == "verify" else original(name, n, emits)

        # Sorted after the existing root pair; exercise both sides and
        # exact terminal partition. No assertion about public self-authoring.
        root = max(x.ids)
        w.bare(x, root, root, "self")
        with patch.object(trial.old, "linkcost", charge):
            page, b, _ = execute(x, "edge/self", mode="links", limit=100)
            assert b.passes[0]["matches"] == 4 and len(page["link_map"]["relations"]) == 2
            # 100 distinct group-owned edges; distinct from the last-key self case.
            refs = []
            for a in sorted(x.ids)[1:6]:
                for z in sorted(x.ids)[10:30]:
                    ref = f"many-{len(refs)}"
                    w.bare(x, a, z, ref)
                    refs.append(ref)
            for stats in (0, 1):
                if stats:
                    w.old.analyze(x)
                dense, b, db = execute(x, f"edge/dense/{stats}", mode="links", limit=100)
                print(
                    "DENSE",
                    stats,
                    "matches",
                    b.passes[0]["matches"],
                    "links",
                    len(dense["link_map"]["relations"]),
                    "prior",
                    b.passes[0]["prior"],
                    "verification",
                    b.passes[0]["verify_vm"],
                )
                # Standalone execution diagnostics (not an extra page).
                for tag, ids in (("hit", refs), ("miss", ["missing"] * 100)):
                    handle = wal.Native(x.api, Path(x.path), Meter())
                    try:
                        handle.execute("SELECT count(*) FROM sqlite_schema")
                        rows = handle.execute(plans.statement("verify", 100, 101), ids)
                        assert len(rows) == (100 if tag == "hit" else 0)
                        prep, total, vm = handle.log[-1][2:5]
                        print("VERIFY", stats, tag, prep, total, vm, "old", original("verify", 100), "trial", charge("verify", 100))
                        assert vm <= 17 + 45 * 100 and total <= charge("verify", 100)
                    finally:
                        handle.finish()
            for a in sorted(x.ids)[6:10]:
                for z in sorted(x.ids)[10:30]:
                    w.bare(x, a, z, f"more-{a}-{z}")
            p, b, _ = execute(x, "edge/overflow", mode="links", limit=100)
            assert p["link_map"] == {"relations": [], "endpoints": []}
            assert all(row["sections"]["linked_items"]["availability"] == "unavailable" for row in p["entries"])
    # Exercise exact transition and refusal controls on the batched reader.
    with ob.fixture(19, True) as x:
        work.seed(x, 18)
        start(x)
        w.old.analyze(x)
        initial, b, _ = execute(x, "deadline/issue")
        work.validate(x, b, initial, work.truth(x))
        x.clock = ob.T
        execute(x, "deadline/stale", cursor=initial["next_cursor"], expect="access_changed")
        fresh, b, _ = execute(x, "deadline/refresh", limit=100, expect=("ok", "capacity_exceeded"))
        if fresh:
            work.validate(x, b, fresh, work.truth(x))
            assert x.extra[1] in {row["item_id"] for row in fresh["entries"]}
        else:
            assert x.api.stat4 and b.steps["core"] > 75000
    for kind in ("python", "linked"):
        base.guardrails(wal.engine("linked"), kind)
    print("CONTROL", dict(base.TOTAL))
