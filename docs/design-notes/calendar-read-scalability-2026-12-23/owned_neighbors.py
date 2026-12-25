"""Recheck the mandatory-ownership draft, using only disposable CalendarHTTPTests fixtures."""

import argparse
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import catalog
import measurement
import plans
from catalog import GROUP, SELF, fixture, grow
from probe import inspect, record
from statistics_probe import two_transactions

OWNER = (
    "id,k,o,s",
    """SELECT n.relation_id,n.root_id,n.opposite_id,n.side,n.owner_revision
    FROM q CROSS JOIN calendar_neighbor n
    WHERE n.root_id IS q.id AND n.owner_kind IS q.k AND n.owner_id IS q.o AND n.side IS q.s""",
)
TERMS = (10, 14, 9)


def install(db):
    source = (Path(__file__).resolve().parent / "specs/owned-2026-12-23.md").read_text()
    blocks = re.findall(r"`{3}sql\n(.*?)\n`{3}", source, re.S)
    assert len(blocks) == 3 and "publication" not in "".join(blocks)
    with db:
        for block in blocks:
            for ddl in block.strip().rstrip(";").split(";"):
                db.execute(ddl)
        db.execute("INSERT INTO calendar_projection VALUES(1,1,?)", ("a" * 32,))


def projection(db):
    fmt, incarnation = db.execute("SELECT format,incarnation FROM calendar_projection WHERE singleton=1").fetchone()
    return fmt, incarnation, None


def bare(x, source, target, rid, kind="part_of"):
    x.connect(source, target, kind, relation_id=rid)
    with x.db:
        for root, other, side in [(source, target, "out"), (target, source, "in")]:
            cursor = x.db.execute(
                """INSERT INTO calendar_neighbor
                SELECT ?,owner_kind,coalesce(owner_subject_id,owner_group_id),?,item_id,current_revision,?
                FROM item_access_owners WHERE item_id=?""",
                (root, side, rid, other),
            )
            assert cursor.rowcount == 1


@contextmanager
def revised():
    # Keep the older four-block SQL fixture and its measured programs reproducible.
    with (
        patch.object(catalog, "install", install),
        patch.object(catalog, "bare", bare),
        patch.object(measurement, "projection", projection),
        patch.dict(plans.SQL, owner=OWNER),
        patch.dict(plans.VM, owner=TERMS),
    ):
        yield


def matrix(key, n):
    expected = {(GROUP, 30): 2171, (GROUP, 40): 2731, (SELF, 30): 1193, (SELF, 40): 1473}
    probes = 2 * n * (1 + (key == GROUP))
    with fixture(key, n) as x:
        prior = {}
        for size in (n, 300, 500, 1000):
            grow(x, size)
            assert x.db.execute("SELECT count(*) FROM calendar_item").fetchone()[0] == size
            for stats in ((False, True) if size == 1000 else (False,)):
                if stats:
                    with x.db:
                        x.db.execute("ANALYZE")
                for mode in ("links", "both"):
                    r, b = two_transactions(x, mode)
                    inspect(x, r, mode, x.ids, ["edge"])
                    facts = (r["entries"], r["link_map"], r["coverage"])
                    assert prior.setdefault(mode, facts) == facts
                    people_resources = (1 + (key == GROUP)) if mode == "both" else 0
                    assert b.candidates == 2 * n and len(b.resources) == n + people_resources
                    assert b.proof_rows == 2 * (n + 2 * (1 + (key == GROUP)) + (mode == "both"))
                    for p in b.passes:
                        assert (p["owner_n"], p["owner_rows"], p["verify_n"]) == (probes, 2, 1)
                        assert p["reserved"] == expected[key, n]
                        assert p["link_vm"] <= p["reserved"] < 12500 - p["prior"]
                    record(("stats-" if stats else "plain-") + mode, x, b)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("key", choices=["group", "personal"])
    parser.add_argument("roots", type=int, choices=[30, 40])
    args = parser.parse_args()
    print("SQLite", sqlite3.sqlite_version)
    with revised():
        matrix(GROUP if args.key == "group" else SELF, args.roots)
