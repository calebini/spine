"""SPINE-112: fixed-authority location counterexample on linked SQLite.

The two independent disposable ledgers use equal writer counts and advance
epochs naturally; no resetting statistics, epoch, cursor key or gates.
"""

import sqlite3
from contextlib import redirect_stdout
from io import StringIO

from shape_gate import mixed, ob, request, w


def controls(n):
    with w.revised(), w.fixture(ob.SELF, 0, edge=False, role=False) as x:
        with redirect_stdout(StringIO()):
            mixed(x)
        with ob.ib.indexed():
            w.grow(x, n, ob.PRIVATE)
            before = ob.epoch(x)
            assert x.db.execute("SELECT COUNT(*) FROM item_access_owners WHERE owner_subject_id='other'").fetchone()[0] == n
            assert not x.db.execute("PRAGMA foreign_key_check").fetchone()
            raw, r, rc = request(x, f"{n}-raw", location=True, pinned=False)
            fixed, b, bc = request(x, f"{n}-driver", location=True)
            assert not bc["location_scan"] and fixed["entries"][-1]["sections"]["primary_location"]["value"]["label"] == "Lab"
            assert before == ob.epoch(x)
            assert b.proof_rows == r.proof_rows and b.steps["core"] == r.steps["core"]
            assert len(raw["entries"]) == len(fixed["entries"]) == 5
            answer = raw["entries"][-1]["sections"]["primary_location"]["availability"]
            print("PAIR", n, "epoch", before, "raw", answer, "rawLocationScans", rc["location_scan"], "driver", "available")
            return (before, b.proof_rows, tuple(b.steps.items()), [p["rights"] for p in b.passes], fixed), answer


def run():
    assert __debug__
    print("PAIR linked", sqlite3.sqlite_version, "fixed local boundary; raw outcome on other builds observational")
    print(
        "SHAPE tag HTTP proofs coreA coreR optA optR prep VM delta tail coverSeeks coverHits fallbackRows defRows "
        "work seriesSQL bindingReads fullscan locationScan pointA pointR"
    )
    first, a = controls(1536)
    second, b = controls(1537)
    assert first == second, [i for i in range(len(first)) if first[i] != second[i]]
    print("PAIR raw location cliff at this boundary", (a, b) == ("available", "unavailable"))
    print("MATCH epoch, proof count, driver budgets, rights + deadline, full driver result including hash")


if __name__ == "__main__":
    run()
