"""Only offline Option B witness checks. Canonical controls never drive measured SQL."""

from contextlib import contextmanager
from itertools import batched, product
from unittest.mock import patch

import option_b as ob
import setup_native
from option_b import ib

from spine.services.people_directory import PeopleDirectory
from spine.web import calendar_people
from spine.web.read_contracts import read_error

PEOPLE = ("owner", "other", "guest", "hidden")
PIN = setup_native.pin
# PK rules out duplicate operations. 1 = read; 3 = read+edit. Other
# operations invalidate the set; no ordered-aggregate dependency.
CHECK = ib.G_CHECK.replace(
    "group_concat(op.operation, ',' ORDER BY op.operation)",
    """CASE sum(CASE op.operation WHEN 'item.read' THEN 1 WHEN 'item.edit' THEN 2 ELSE 4 END)
        WHEN 1 THEN 'item.read' WHEN 3 THEN 'item.edit,item.read' END""",
).replace("access_grant_operations op", "access_grant_operations op INDEXED BY sqlite_autoindex_access_grant_operations_1")


def pin(sql, args):
    if "FROM subjects WHERE subject_id IN (" in sql:
        head = sql.partition(" FROM subjects")[0]
        return (
            "WITH persons(id) AS (VALUES "
            + ",".join(["(?)"] * len(args))
            + ") "
            + head
            + " FROM persons CROSS JOIN subjects INDEXED BY sqlite_autoindex_subjects_1 WHERE subject_id=id"
        )
    return PIN(sql, args)


def shared(directory, targets):
    """Exact D-02 pairs; batch the driver, never truncate returned evidence."""
    b, db, now = directory.budget, directory.db, directory.now
    assert b.phase == "optional"
    b.phase = "core"
    t = b.steps["core"]
    try:
        extra, when = ib.membership(db, ("directory", directory.subject), now, b)
        b.charge_proof(len(extra))
        members = b.caller.member_rows | extra
        assert len(members) == len(b.caller.member_rows) + len(extra)
        future = ib.earliest(when, b.caller.member_start)
        if future:
            directory.transitions.add(future)
        rows = []
        for pairs in batched(product(sorted(members), targets), 100):
            marks = ",".join("(?,?)" for _ in pairs)
            rows.extend(
                db.execute(
                    f"""WITH chosen(gid,person) AS (VALUES {marks}) SELECT m.* FROM chosen c
                    CROSS JOIN subject_memberships m INDEXED BY subject_memberships_group_status_idx
                    WHERE m.group_id=c.gid AND m.status='active' AND m.subject_id=c.person
                    LIMIT {101 - len(rows)}""",
                    [v for pair in pairs for v in pair],
                ).fetchall()
            )
            b.count.update(directory_pairs=len(pairs))
            if len(rows) == 101:
                break
        b.count.update(directory_hits=len(rows))
        if len(rows) > 100 or len({(r["group_id"], r["subject_id"]) for r in rows}) != len(rows):
            raise read_error("admission_unavailable")
        found = {person: [] for person in targets}
        shared_groups = set()
        for row in sorted(rows, key=lambda r: r["group_id"]):
            g, person = row["group_id"], row["subject_id"]
            if row["starts_at_utc"] > now:
                directory.transitions.add(row["starts_at_utc"])
            else:
                found[person].append({"group": {"group_id": g, "status": "active"}, "caller": [members[g]], "target": [dict(row)]})
                shared_groups.add(g)
        b.caller.labels = sorted(shared_groups)
        return found
    finally:
        b.count["directory_vm"] = b.steps["core"] - t
        b.phase = "optional"


@contextmanager
def adapters():
    with (
        patch.object(ib, "G_CHECK", CHECK),
        patch.object(setup_native, "pin", pin),
        patch.object(calendar_people._CalendarDirectory, "_shared", shared),
    ):
        yield


def seed(x, k):
    assert k >= 2
    db = x.db
    with ob.tx(db, True):
        ob.add_groups(
            db,
            [
                ("directory", ob.AT, ob.AT, False, True),
                ("pending", ob.LATER, ob.AT, True, True),
                *((f"extra{i}", ob.AT, ob.AT, True, True) for i in range(2, k)),
            ],
        )
        db.executemany("INSERT INTO subjects VALUES(?,'person',?,'active',?,?)", [(s, "name-" + s, ob.AT, ob.AT) for s in PEOPLE[2:]])
        db.executemany(
            "INSERT INTO subject_memberships VALUES(?,?,?,'member','active',?,NULL,1)",
            [("m-guest", "directory", "guest", ob.AT), ("m-hidden", "group", "hidden", ob.T)],
        )
        ob.member_heads(db, ["m-guest", "m-hidden"])
        db.executemany(
            "INSERT INTO item_subject_roles VALUES(?,?,1,?,'participant','active',?)",
            [(f"person-{i}", x.ids[i], s, ob.AT) for i, s in enumerate(("guest", "hidden", "owner", "other"), 1)],
        )
        ob.batch(
            db,
            [
                ("read", x.extra[0], ob.SELF, ob.AT, ob.T, "read"),
                ("edit", x.extra[0], ob.GROUP, ob.AT, None, "edit"),
                ("redundant", x.ids[0], ob.SELF, ob.AT, None, "read"),
                ("future", x.extra[1], ob.SELF, ob.T, None, "edit"),
                ("tied", x.extra[1], ob.GROUP, ob.T, None, "read"),
            ],
        )
    ob.w.bare(x, x.ids[1], x.extra[0], "grant-edge", "depends_on")


class OracleBudget:
    def check(self):
        pass

    def resolve(self, *args):
        pass


def truth(x):
    rights = ob.oracle(x.db, x.clock, targets=PEOPLE[1:])
    directory = PeopleDirectory(x.db, OracleBudget(), observed_at_utc=x.clock, subject="owner")
    labels = {s: directory.label(s) for s in PEOPLE}
    assert labels["hidden"]["availability"] == ("not_disclosed" if x.clock < ob.T else "available")
    assert labels["guest"]["display_name"] == "name-guest"
    assert all(r["id"] != "owner" for r in directory.proof())
    ids = set(x.ids) | {g[2] for g in rights["grants"]}
    return rights, (directory.proof(), directory.metadata, sorted(directory.transitions)), labels, ids


def validate(x, b, page, ref):
    rights, directory, labels, ids = ref
    k = len(rights["groups"]) + 1
    h = len(rights["grants"])
    expected = k + h + len(ids) + len(PEOPLE[1:]) + 1
    assert len(b.passes) == 2 and b.proof_rows == 2 * expected
    for p in b.passes:
        assert p["rights"] == rights and p["proof"] == expected
        assert p["owner_reads"] == p["visits"] == h and p["distinct_owners"] == len(ids)
        assert p["point_seek"] == 39 * k and p["next_seek"] == k + 2
        assert p["directory_pairs"] == k * 3 and p["directory_hits"] == k + 2
    assert b.dir_checks == [directory, directory]
    assert b.passes[0]["probes"] == 2 * len(ids) * (k + len(ids) - len(x.ids))
    for row in page["entries"]:
        assert row["item_id"] in ids
        for s in row["sections"]["people"]["value"]["projection"]["subjects"]:
            assert s["label"] == labels[s["subject_id"]]
    if not page["next_cursor"] and len(page["entries"]) > 1:
        assert {r["item_id"] for r in page["entries"]} == ids
        links = page["link_map"]["relations"]
        if page["entries"][0]["sections"]["linked_items"]["availability"] == "available":
            assert {r["relation_id"] for r in links} == {"edge", "grant-edge"}
            assert b.passes[0]["matches"] == 4
        else:
            assert not links
