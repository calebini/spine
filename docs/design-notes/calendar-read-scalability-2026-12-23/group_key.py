"""SPINE-112 disposable group-key invalidation. Not a shipping writer or reader.

Run from repo root: PYTHONPATH=src:.:tests .venv/bin/python -B
docs/design-notes/calendar-read-scalability-2026-12-23/group_key.py
"""

import sqlite3
from collections import Counter
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace
from unittest.mock import patch

import option_b as ob
import reader_maintenance as rm
from option_b import ib
from reader_workload import CHECK

from spine.web.read_contracts import read_error

DDL = (
    "CREATE TABLE og_group(gid TEXT PRIMARY KEY,active INTEGER NOT NULL,adopted INTEGER NOT NULL,generation INTEGER NOT NULL) WITHOUT ROWID"
)
FIND = "SELECT * FROM ob_slot INDEXED BY ob_delta WHERE ref=? AND kind='candidate' LIMIT 2"


def refresh_group(db, gid):
    """One generation per existing group. A delete is not an implicit reactivation."""
    assert db.in_transaction and gid
    change = db.execute(
        """INSERT INTO og_group
           SELECT g.group_id,g.status='active',a.group_id IS NOT NULL,1
           FROM subject_groups g LEFT JOIN adopted_access_groups a ON g.group_id=a.group_id
           WHERE g.group_id=?
           ON CONFLICT(gid) DO UPDATE SET active=excluded.active,adopted=excluded.adopted,
           generation=og_group.generation+1""",
        (gid,),
    )
    if not change.rowcount:
        db.execute("DELETE FROM og_group WHERE gid=?", (gid,))


def refresh_members(db, ids):
    """Rebuild only explicitly touched active heads, *even in disabled groups*."""
    assert db.in_transaction
    for pos in range(0, len(ids), 32):
        batch = ids[pos : pos + 32]
        db.executemany("DELETE FROM ob_slot INDEXED BY ob_delta WHERE ref=? AND kind='candidate'", [(i,) for i in batch])
        values = []
        for r in ib.checked(db, ib.M_CHECK, batch):
            if not r["membership_id"]:
                continue
            if not r["revision_ok"] or not r["group_status"]:
                raise ValueError("invalid membership evidence")
            if r["status"] == "active" and r["ends_at_utc"] is None and r["role"] in ("member", "admin", "owner"):
                values.append(("candidate", r["subject_id"], -1, ib.second(r["starts_at_utc"]), r["membership_id"]))
        db.executemany("INSERT INTO ob_slot VALUES (?,?,?,?,?)", values)


def expected_member(db, mid):
    """Independent keyed eligibility, including terminal and missing heads."""
    row = db.execute("SELECT * FROM subject_memberships WHERE membership_id=?", (mid,)).fetchone()
    if not row:
        return set()
    head = db.execute(
        "SELECT * FROM subject_membership_revisions WHERE membership_id=? AND revision=?", (mid, row["current_revision"])
    ).fetchone()
    if not head or any(row[k] != head[k] for k in set(row.keys()) & set(head.keys())):
        raise ValueError("invalid revision")
    if row["status"] != "active" or row["ends_at_utc"] is not None:
        return set()
    if row["role"] not in {"member", "admin", "owner"}:
        raise ValueError("invalid role")
    return {("candidate", row["subject_id"], -1, rm.seconds(row["starts_at_utc"]), mid)}


def group_ok(db, gid):
    row = db.execute("SELECT status FROM subject_groups WHERE group_id=?", (gid,)).fetchone()
    gate = db.execute("SELECT active,adopted,generation FROM og_group WHERE gid=?", (gid,)).fetchone()
    if not row:
        return gate is None
    adopted = db.execute("SELECT 1 FROM adopted_access_groups WHERE group_id=?", (gid,)).fetchone()
    return bool(gate and gate[:2] == (int(row[0] == "active"), int(bool(adopted))) and type(gate[2]) is int and gate[2] > 0)


def verify(db):
    """Deep offline check of groups and raw candidates only; grants are separate."""
    if db.execute("SELECT count(*) FROM subject_groups").fetchone()[0] != db.execute("SELECT count(*) FROM og_group").fetchone()[0]:
        return False
    if any(not group_ok(db, row[0]) for row in db.execute("SELECT group_id FROM subject_groups")):
        return False
    total = 0
    for batch in rm.batches(db, False):
        for mid in batch:
            expected = expected_member(db, mid)
            if set(map(tuple, db.execute(FIND, (mid,)))) != expected:
                return False
            total += len(expected)
    if db.execute("SELECT 1 FROM ob_slot WHERE kind NOT IN ('subject','subject_group','candidate') LIMIT 1").fetchone():
        return False
    return total == db.execute("SELECT count(*) FROM ob_slot WHERE kind='candidate'").fetchone()[0]


def install(db):
    assert db.in_transaction
    db.execute(DDL)
    db.execute("DELETE FROM ob_slot WHERE kind IN ('member','directory','candidate')")
    for (gid,) in db.execute("SELECT group_id FROM subject_groups"):
        refresh_group(db, gid)
    for batch in rm.batches(db, False):
        refresh_members(db, batch)
    assert verify(db)


# The prefix is subject/start, not subject/active-group/start. Look through
# rejected heads as well; the LIMIT is *not* a VM bound. Return mismatches
# as failures, not denials disguised as no row. Use the same canonical
# current checks as Option B, including adoption and history.
HEAD = (
    ib.M_CHECK[ib.M_CHECK.index("SELECT a.*") :]
    .replace("FROM chosen c", ", c.slot AS slot, o.active AS enabled, o.adopted AS lane, o.generation AS gen FROM ob_slot c")
    .replace("c.id", "c.ref")
)
HEAD += """
    LEFT JOIN og_group o ON o.gid=a.group_id
    WHERE c.kind='candidate' AND c.who=? AND c.level=-1 AND {}
      AND ((o.active=1 AND o.adopted=?) OR g.status IS NULL OR o.active IS NOT (g.status='active')
           OR o.adopted IS NOT (h.group_id IS NOT NULL) OR o.generation<1)
    ORDER BY c.slot LIMIT {}"""


def membership(db, key, now, b):
    lane, subject = key
    cutoff = ib.second(now)
    left = 101 - b.proof_rows

    def select(bounds, args, limit):
        rows = db.execute(HEAD.format(bounds, limit), (subject, *args, int(lane == "member"))).fetchall()
        for r in rows:
            if (
                ib.mkey(r) != key
                or r["enabled"] != 1
                or r["lane"] != int(lane == "member")
                or not r["gen"]
                or ib.second(r["starts_at_utc"]) != r["slot"]
            ):
                raise read_error("admission_unavailable")
        return rows

    rows = select("c.slot<=?", (cutoff,), left)
    b.count.update(member_seek=1, member_hit=len(rows))
    if len(rows) == left:
        raise read_error("capacity_exceeded")
    found = {}
    for row in rows:
        group = row["group_id"]
        if group in found:
            raise read_error("admission_unavailable")
        internal = {"revision_ok", "adopted", "group_status", "slot", "enabled", "lane", "gen"}
        found[group] = {k: v for k, v in dict(row).items() if k not in internal}
    # D-02 needs the earliest pending start in either lane. A directory
    # start tied with (or after) the known adopted start cannot lower it.
    before = b.caller.member_start if lane == "directory" else None
    hi = ib.second(before) if before else ib.FOREVER
    pending = select("c.slot>? AND c.slot<?", (cutoff, hi), 1)
    b.count.update(next_seek=1, next_hit=len(pending))
    return found, pending[0]["starts_at_utc"] if pending else None


@contextmanager
def indexed():
    with patch.object(ib, "membership", membership):
        yield


def snapshot(db, person, target, now):
    """Canonical rights and D-02 proof comparison outside any measured write."""
    import reader_workload as work

    p = SimpleNamespace(subject=person, now=now, matched_grants=set())
    b = SimpleNamespace(caller=p, count=Counter(), proof_rows=0, steps=Counter(), phase="optional")
    b.charge_proof = lambda value: setattr(b, "proof_rows", b.proof_rows + value)
    p.member_rows, p.member_start = membership(db, ("member", person), now, b)
    p.fence = p.member_start
    ib.grants(SimpleNamespace(permissions=p, budget=b, db=db), [("subject", person), *(("subject_group", g) for g in p.member_rows)])
    d = SimpleNamespace(subject=person, now=now, db=db, budget=b, transitions=set())
    with indexed():
        pairs = work.shared(d, [target])[target]
    truth = ob.oracle(db, now, subject=person, targets=(target,))
    assert truth["groups"] == {group: row["role"] for group, row in p.member_rows.items()}
    assert truth["members"] == sorted(row["membership_id"] for row in p.member_rows.values())
    assert truth["directory"] == p.labels
    assert truth["deadline"] == ib.earliest(p.fence, *d.transitions)
    assert truth["grants"] == sorted(
        (ref, r["current_revision"], r["resource_id"], r["resource_owner_revision"], tuple(r["ops"].split(",")))
        for ref, r in p.by_id.items()
    )
    a = work.PeopleDirectory(db, work.OracleBudget(), observed_at_utc=now, subject=person)
    a.label(target)
    assert a.transitions == d.transitions
    check = work.PeopleDirectory(db, work.OracleBudget(), observed_at_utc=now, subject=person)
    check.remember("label", target, pairs)
    assert a.proof() == check.proof()
    return truth


def fanout(n):
    # Local real writer with test-only finalization of known touched keys.
    # Each old/new group snapshot must match independent reconstruction.
    import writer_gate as writer

    with patch.object(ib, "indexed", nullcontext), ob.fixture(3, True) as x:
        db, gid = x.db, f"g-{n}"
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        rm.seed(x, n)
        with ob.tx(db):
            ob.batch(db, [("fan-grant", x.extra[0], ("subject_group", gid), ob.AT, ob.AFTER, "read")])
            install(db)
        orig = db._finalize_pending
        generation = 1
        target = "fan0001" if n > 1 else "other"

        def exact(active, adopted, ended=False):
            assert verify(db)
            assert tuple(db.execute("SELECT active,adopted,generation FROM og_group WHERE gid=?", (gid,)).fetchone()) == (
                active,
                adopted,
                generation,
            )
            early = snapshot(db, "fan0000", target, ob.BEFORE)
            sees = active and not ended and (adopted or n > 1)
            # A pending caller always contributes to D-02 before activation,
            # even if no target currently shares the group.
            assert early["deadline"] == (ob.T if active and not ended else None)
            at = snapshot(db, "fan0000", target, ob.T)
            assert (gid in at["groups"]) == bool(sees and adopted)
            assert bool(at["grants"]) == bool(sees and adopted)
            assert (gid in at["directory"]) == bool(active and not ended and n > 1)

        def flush():
            orig()
            refresh_group(db, gid)
            assert group_ok(db, gid)

        exact(True, False)
        slots = ob.slot_set(db)
        adopted = dict(operation="set", membership_id="fan0000", role="owner", expected_revision="1")
        # A real adoption for <=100 involves one explicit role revision.
        # For larger rosters existing provisioning refuses; measure only
        # the hypothetical isolated group-key write, NOT a new authority.
        if n <= 100:

            def explicit():
                flush()
                refresh_members(db, ["fan0000"])

            with patch.object(db, "_finalize_pending", explicit), rm.meter(db) as meter:
                assert x.provision(memberships=[adopted])["changed"]
            print("real adoption", n, "one explicit head, VM", meter[0])
        else:
            with writer.expect(writer.WebError):
                try:
                    x.provision(memberships=[adopted])
                except writer.WebError as exc:
                    assert exc.code == "capacity_exceeded"
                    raise
            with rm.meter(db) as meter, ob.tx(db, True):
                db.execute("INSERT INTO adopted_access_groups VALUES(?)", (gid,))
                refresh_group(db, gid)
            print("real adoption refused", n, "hypothetical gate+adoption only VM", meter[0])
        generation += 1
        exact(True, True)
        assert ob.slot_set(db) == slots
        for status in ("inactive", "active", "inactive"):
            total = db.total_changes
            epoch = ob.epoch(x)
            with patch.object(db, "_finalize_pending", flush), rm.meter(db) as meter:
                x.ok(writer.upsert(x, gid, status, status + str(generation)))
            print("real", status, n, "all changes", db.total_changes - total, "VM", meter[0])
            generation += 1
            assert ob.epoch(x) == epoch + 1 and ob.slot_set(db) == slots
            exact(status == "active", True)
        # A membership ends while the group is inactive. Reactivation must
        # never resurrect its old permission, D-02 proof or grant.
        with ob.tx(db, True), patch.object(ib, "refresh", lambda db, ids, g: refresh_members(db, ids)):
            ob.end_member(db, "fan0000")
        exact(False, True, True)
        with patch.object(db, "_finalize_pending", flush):
            x.ok(writer.upsert(x, gid, "active", "reactivate"))
        generation += 1
        exact(True, True, True)
        with writer.expect(rm.Abort), ob.tx(db):
            db.execute("UPDATE og_group SET adopted=0 WHERE gid=?", (gid,))
            assert not verify(db)
            raise rm.Abort
        assert verify(db) and not db.execute("PRAGMA foreign_key_check").fetchone()


def pressure():
    """Independent HTTP counterfactuals; fixed epoch, proof and deadlines."""
    import cost_gate as c

    with ob.fixture(19, True) as x:
        c.work.seed(x, 16)
        c.start(x)
        db = x.db
        with ob.tx(db):
            install(db)
        reference = c.work.truth(x)
        baseline = None

        def compare(tag):
            nonlocal baseline
            assert verify(db) and c.work.truth(x) == reference
            with indexed():
                page, budget, handle = c.execute(x, tag, expect=("ok", "capacity_exceeded"))
            if page:
                c.work.validate(x, budget, page, reference)
                if baseline is None:
                    baseline = page
                assert page == baseline
            else:
                assert handle.core_stop and budget.steps["core"] > 75000
            print("group", tag, "core", budget.steps["core"], "group meter", sum(r[3] for r in handle.log if "og_group" in r[8]))
            return bool(page)

        assert compare("base")

        def add(names, active, date):
            with ob.tx(db), patch.object(ib, "refresh", lambda db, ids, g: refresh_members(db, ids)):
                ob.add_groups(db, [(g, date, ob.AT, True, active) for g in names])
                for gid in names:
                    refresh_group(db, gid)

        add(["tie" + str(i) for i in range(1000)], True, ob.LATER)
        assert compare("tied")
        # Explicitly vary only caller memberships in disabled groups; this is
        # NOT a claim that arbitrary private groups affect the permission plan.
        n = 0
        for end in (93, 94, 1000):
            add([f"off{i:04}" for i in range(n, end)], False, ob.AT)
            compare(f"inactive{end}")
            n = end


@patch.object(ib, "G_CHECK", CHECK)
def main():
    assert __debug__
    print("linked SQLite", sqlite3.sqlite_version)
    for n in (1, 100, 1000):
        fanout(n)
    pressure()


if __name__ == "__main__":
    main()
