"""SPINE-112: disposable WAL writer/backfill lab for Option B, no input path.

Fresh synthetic schema + postings only. Assumes quiescent canonical writers
during offline backfill. The publication marker models a cooperating reader;
it is not wired into Calendar. VM counts are SQLite progress callbacks at
interval one on the warm writer, not read-budget reservations or wall times.
"""

import sqlite3
from contextlib import closing, contextmanager, suppress
from datetime import datetime, timedelta
from itertools import batched
from pathlib import Path
from unittest.mock import patch

import option_b as ob
from option_b import AFTER, AT, GROUP, LATER, SELF, T, ib
from reader_workload import CHECK

SIZE = 32
HEADS = ("subject_memberships", "access_grants")
KEYS = ("membership_id", "grant_id")
LANES = ("('member','directory')", "('subject','subject_group')")
DEP = (
    "SELECT membership_id FROM subject_memberships INDEXED BY subject_memberships_group_status_idx WHERE group_id=? AND status='active'",
    "SELECT grant_id FROM access_grants INDEXED BY access_grants_resource WHERE resource_kind='item' AND resource_id=? AND status='active'",
)
FIND = "SELECT * FROM ob_slot INDEXED BY ob_delta WHERE ref=? AND kind IN {} LIMIT 80"
PAGE = "SELECT {} FROM {} WHERE {}>? ORDER BY {} LIMIT " + str(SIZE)
SLOTS = "SELECT * FROM ob_slot WHERE (kind,who,level,slot,ref)>(?,?,?,?,?) ORDER BY kind,who,level,slot,ref LIMIT 256"
EPOCH = "(SELECT access_epoch FROM ledger_access_state)"


@contextmanager
def meter(db):
    n = [0]

    def count():
        n[0] += 1
        return 0

    db.set_progress_handler(count, 1)
    try:
        yield n
    finally:
        db.set_progress_handler(None, 0)


def explain(db):
    for sql, params in [
        *((PAGE.format(k, t, k, k), ("x",)) for k, t in zip(KEYS, HEADS, strict=True)),
        (SLOTS, ("a", "b", 1, 2, "c")),
        *((q, ("id",)) for q in DEP),
        *((FIND.format(lane), ("id",)) for lane in LANES),
        *((f"DELETE FROM ob_slot WHERE ref=? AND kind IN {lane}", ("id",)) for lane in LANES),
    ]:
        plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + sql, params)]
        assert all("SEARCH" in p for p in plan), plan
        print("seek:", *plan)


def seconds(t):
    dt = datetime.strptime(t, "%Y-%m-%dT%H:%M:%SZ")
    return (dt.toordinal() - 1) * 86400 + dt.hour * 3600 + dt.minute * 60 + dt.second


def tiles(lo, hi, level=39, i=0):
    # Independent recursive overlap test, not the writer's greedy cover().
    start, stop = i << level, (i + 1) << level
    if hi <= start or lo >= stop:
        return
    if lo <= start and stop <= hi:
        yield level, i
    else:
        assert level > 0
        yield from tiles(lo, hi, level - 1, 2 * i)
        yield from tiles(lo, hi, level - 1, 2 * i + 1)


def expected(db, g, ref):
    """Independent canonical truth for *all* times and recipients per reference."""
    key = KEYS[g]
    hist = ("subject_membership_revisions", "access_grant_revisions")[g]
    a = db.execute(f"SELECT * FROM {HEADS[g]} WHERE {key}=?", (ref,)).fetchone()
    rev = a["current_revision"]
    h = db.execute(f"SELECT * FROM {hist} WHERE {key}=? AND revision=?", (ref, rev)).fetchone()
    if not h or a["status"] != "active" or any(a[f] != h[f] for f in set(a.keys()) & set(h.keys())):
        return set()
    begin = seconds(a["starts_at_utc"])
    if not g:
        group = (a["group_id"],)
        if (
            a["ends_at_utc"] is not None
            or not db.execute("SELECT 1 FROM subject_groups WHERE group_id=? AND status='active'", group).fetchone()
        ):
            return set()
        adopted = db.execute("SELECT 1 FROM adopted_access_groups WHERE group_id=?", group).fetchone()
        return {("member" if adopted else "directory", a["subject_id"], -1, begin, ref)}
    owner = db.execute("SELECT current_revision FROM item_access_owners WHERE item_id=?", (a["resource_id"],)).fetchone()
    ops = {r[0] for r in db.execute("SELECT operation FROM access_grant_operations WHERE grant_id=? AND revision=?", (ref, rev))}
    if (
        a["resource_kind"] != "item"
        or not owner
        or owner[0] != a["resource_owner_revision"]
        or not {"item.read"} <= ops <= {"item.read", "item.edit"}
    ):
        return set()
    end = seconds(a["ends_at_utc"]) if a["ends_at_utc"] else datetime.max.toordinal() * 86400
    assert begin < end
    whom = a["grantee_subject_id"] if a["grantee_kind"] == "subject" else a["grantee_group_id"]
    return {(a["grantee_kind"], whom, level, slot, ref) for level, slot in [(-1, begin), *tiles(begin, end)]}


def batches(db, g):
    table, k = HEADS[g], KEYS[g]
    # SQLite's non-integer primary keys may permit NULL. Never skip
    # malformed roots by choosing a sentinel that sorts after them.
    for bad in ("IS NULL", "=''"):
        assert not db.execute(f"SELECT 1 FROM {table} WHERE {k} {bad} LIMIT 1").fetchone()
    mark = ""
    while rows := db.execute(PAGE.format(k, table, k, k), (mark,)).fetchall():
        yield [r[0] for r in rows]
        mark = rows[-1][0]


def check(db):
    # Check every expected reference exactly (including rejected heads),
    # then count the physical rows by keyset to catch unknown references.
    assert db.in_transaction
    total = 0
    for g in (False, True):
        for batch in batches(db, g):
            for ref in batch:
                truth = expected(db, g, ref)
                actual = {tuple(r) for r in db.execute(FIND.format(LANES[g]), (ref,))}
                if actual != truth:
                    return False
                total += len(truth)
    page = db.execute("SELECT * FROM ob_slot ORDER BY kind,who,level,slot,ref LIMIT 256").fetchall()
    while page:
        total -= len(page)
        page = db.execute(SLOTS, tuple(page[-1])).fetchall()
    return total == 0


def admitted(db):
    return db.execute(f"SELECT 1 FROM lab_gate WHERE ready={EPOCH}").fetchone() is not None


def certify(db, anchor):
    # Caller holds the write lock. Also check epoch at publication;
    # neither that fence nor an incremental hit proves absence of drift.
    assert db.in_transaction and not admitted(db)
    if not check(db):
        return False
    return db.execute(f"UPDATE lab_gate SET ready={EPOCH} WHERE {EPOCH}=?", (anchor,)).rowcount == 1


class Abort(Exception):
    pass


def backfill(x, reader):
    db = x.db
    anchor = ob.epoch(x)
    assert not admitted(reader)
    # Abort across both families and restart from empty. Each build is
    # one offline write transaction (§8); batches are NOT commit points.
    with suppress(Abort), db:
        db.execute("BEGIN EXCLUSIVE")
        for g in (False, True):
            ib.refresh(db, next(batches(db, g)), g)
        assert db.execute("SELECT 1 FROM ob_slot").fetchone()
        raise Abort
    assert not db.execute("SELECT 1 FROM ob_slot").fetchone() and not admitted(reader)
    with meter(db) as n, db:
        db.execute("BEGIN EXCLUSIVE")
        for g in (False, True):
            size = largest = chunks = count = peak = slots = 0
            start = mark = n[0]
            for ids in batches(db, g):
                before = db.total_changes
                ib.refresh(db, ids, g)
                delta = db.total_changes - before
                assert delta <= len(ids) * (79 if g else 1)
                chunks += 1
                size += len(ids)
                count = max(count, len(ids))
                largest = max(largest, delta)
                slots += delta
                peak = max(peak, n[0] - mark)
                mark = n[0]
                assert not admitted(reader)
            print(
                HEADS[g],
                "heads batches max_heads slots max_slots total_vm max_batch_vm",
                size,
                chunks,
                count,
                slots,
                largest,
                n[0] - start,
                peak,
            )
        verify = n[0]
        assert certify(db, anchor) and not admitted(reader)
        verify = n[0] - verify
    assert admitted(reader) and ob.epoch(x) == anchor
    print("verify_vm full_tx_vm", verify, n[0])


def drift(x, reader):
    db = x.db
    anchor = ob.epoch(x)
    with ob.tx(db):
        db.execute("UPDATE lab_gate SET ready=NULL")
    for test, sql in {
        "start": "UPDATE ob_slot SET slot=slot+1 WHERE ref='z-timed' AND level=-1",
        "interval": "DELETE FROM ob_slot WHERE ref='z-timed' AND level>=0",
        "membership": "UPDATE ob_slot SET kind='directory' WHERE ref='z-owner'",
        "missing": "DELETE FROM ob_slot WHERE ref='z-overlap'",
        "extra": "INSERT INTO ob_slot VALUES('subject','owner',-1,999,'z-revoked')",
        "orphan": "INSERT INTO ob_slot VALUES('subject','owner',-1,999,'nobody')",
        "stale-head": "UPDATE access_grants SET status='revoked' WHERE grant_id='z-overlap'",
    }.items():
        with suppress(Abort), ob.tx(db):
            assert db.execute(sql).rowcount
            assert not certify(db, anchor) and not admitted(reader), test
            raise Abort
        print("rejected", test)
    with ob.tx(db):
        assert not certify(db, anchor - 1)
        assert certify(db, anchor)
    assert admitted(reader)


def wide_intervals(x):
    # One deliberately extreme interval, in a separate rolled-back test.
    # A measured 30 rows/head at T isn't a safe reservation.
    db = x.db
    end = (datetime.min + timedelta(seconds=(1 << 38) - 1)).isoformat() + "Z"
    ids = [f"long-{i}" for i in range(SIZE)]
    with suppress(Abort), ob.tx(db):
        with patch.object(ib, "refresh", lambda *_: None):
            ob.batch(db, [(k, x.extra[1], SELF, "0001-01-01T00:00:01Z", end, "read") for k in ids])
        before = db.total_changes
        with meter(db) as v:
            ib.refresh(db, ids, True)
        delta = db.total_changes - before
        assert delta == 75 * SIZE and check(db)
        print("extreme_rolled_back heads slots refresh_only_vm", SIZE, delta, v[0])
        raise Abort


@contextmanager
def publish(db):
    # Simulate a cooperating writer only. Every edited grant/member head and
    # every dependency must refresh its entire affected set before resealing.
    with ob.tx(db):
        assert admitted(db)
        db.execute("UPDATE lab_gate SET ready=NULL")
        prior = db.execute(f"SELECT {EPOCH}").fetchone()[0]
        yield
        db.execute("UPDATE ledger_access_state SET access_epoch=access_epoch+1 WHERE access_epoch=?", (prior,))
        db.execute(f"UPDATE lab_gate SET ready={EPOCH}")


def snapshot(db):
    assert admitted(db)
    return (db.execute(f"SELECT {EPOCH}").fetchone()[0], ob.slot_set(db), ob.oracle(db, T))


def mutations(x, reader):
    db = x.db

    def edit():
        ob.revoke(db, "z-overlap")
        ob.end_member(db, "z-owner")
        ob.activate(db, "z-edit")
        db.execute("INSERT INTO access_grant_operations VALUES('z-missing',1,'item.read')")
        ib.refresh(db, ["z-missing"], True)

    before = snapshot(reader)
    with suppress(Abort), publish(db):
        edit()
        assert check(db) and snapshot(reader) == before
        raise Abort
    assert snapshot(reader) == before
    reader.execute("BEGIN")
    try:
        assert snapshot(reader) == before
        with meter(db) as n, publish(db):
            edit()
        assert snapshot(reader) == before
    finally:
        reader.rollback()
    after = snapshot(reader)
    assert after[0] == before[0] + 1 and after[1] != before[1] and after[2] != before[2]
    assert {g[0] for g in after[2]["grants"]} == {"z-edit", "z-timed", "z-missing"}
    assert "z" not in after[2]["groups"]
    with ob.tx(db):
        assert check(db)
    print("rollback old_snapshot new_snapshot revocation end revision operation verified; edit_vm", n[0])

    # Negative control: canonical eligibility changes but a writer missed
    # its delta. A moved epoch fails the tested gate. No fix is claimed
    # for edits that bypass *both* epoch and refresh.
    with suppress(Abort), ob.tx(db):
        db.execute("UPDATE subject_groups SET status='inactive' WHERE group_id='z'")
        assert not admitted(db) and not check(db)
        raise Abort
    with suppress(Abort), ob.tx(db):
        # Contrived non-cooperating writer: neither the index nor epoch
        # moves. The equality gate alone cannot notice a missed future start.
        db.execute("DELETE FROM ob_slot WHERE ref='z-timed' AND level=-1")
        assert admitted(db) and not check(db)
        raise Abort
    assert snapshot(reader) == after
    print("double bypass: epoch gate alone admits, deep check rejects; rolled back")


def resize(db, subject, action):
    grant = action == "owner-fence"
    if grant:
        # Synthetic counterfactual only; not a proposal for ownership transfer.
        db.execute("UPDATE item_access_owners SET current_revision=2 WHERE item_id=?", (subject,))
        db.execute(
            """INSERT INTO item_access_owner_revisions
                     SELECT item_id,item_access_owner_id,2,owner_kind,owner_subject_id,owner_group_id,
                            creator_entitlement_subject_id,created_by_command_id,?, 'owner',
                            (SELECT command_receipt_id FROM command_receipts LIMIT 1)
                     FROM item_access_owners WHERE item_id=?""",
            (AT, subject),
        )
    elif action == "adopt":
        db.execute("INSERT INTO adopted_access_groups VALUES(?)", (subject,))
    else:
        db.execute("UPDATE subject_groups SET status=? WHERE group_id=?", (action, subject))
    # Canonical heads are stable during this cursor. Batch memory, NOT
    # total work or length of the atomic writer transaction, is capped.
    start = db.total_changes
    count = 0
    for part in batched(db.execute(DEP[grant], (subject,)), SIZE):
        ib.refresh(db, [r[0] for r in part], grant)
        count += len(part)
    return count, db.total_changes - start


def fanout(x, n):
    db = x.db
    item = x.extra[0]
    group = f"g-{n}"
    for op, changes in [("adopt", 2 * n), ("inactive", n), ("active", n), ("owner-fence", 30 * n)]:
        with meter(db) as v, publish(db):
            heads, slots = resize(db, item if op == "owner-fence" else group, op)
        assert heads == n and slots == changes
        print(op, "heads slot_changes writer_vm", n, slots, v[0])
        with ob.tx(db):
            assert check(db)
    assert not db.execute("PRAGMA foreign_key_check").fetchone()


def seed(x, n):
    db = x.db
    item, busy, a, b = x.extra[:4]
    group = f"g-{n}"
    with ob.tx(db, True), patch.object(ib, "refresh", lambda *_: None):
        db.execute("CREATE TABLE lab_gate(ready INTEGER)")
        db.execute("INSERT INTO lab_gate VALUES(NULL)")
        # Remove the two initial synthetic memberships for a full rebuild.
        assert db.execute("DELETE FROM ob_slot").rowcount == 2
        ob.add_groups(db, [("z", T, AT, True, True), ("cold", T, AT, False, False)])
        db.execute("INSERT INTO subject_groups VALUES(?,?,'active',?,?)", (group, group, AT, AT))
        names = [f"fan{i:04}" for i in range(n)]
        db.executemany("INSERT INTO subjects VALUES(?,'person',?,'active',?,?)", [(s, s, AT, AT) for s in names])
        db.executemany(
            "INSERT INTO subject_memberships VALUES(?,?,?,?,'active',?,NULL,1)",
            [(s, group, s, "owner" if i == 0 else "member", T) for i, s in enumerate(names)],
        )
        ob.member_heads(db, names)
        # Reuse identifiers across the two namespaces to exercise lane isolation.
        ob.batch(
            db,
            [
                *((s, item, SELF, T, None, "read") for s in names),
                *((f"noise{i:04}", busy, GROUP, LATER, None, ("stale", "missing", "wrong", "revoked")[i % 4]) for i in range(1000)),
                ("z-overlap", a, SELF, AT, None, "edit"),
                ("z-edit", a, SELF, AT, T, "read"),
                ("z-timed", a, GROUP, T, AFTER, "read"),
                ("z-missing", b, SELF, T, None, "missing"),
                ("z-revoked", b, SELF, AT, T, "revoked"),
                ("z-shadow", b, ("subject_group", "z"), AT, None, "read"),
            ],
        )
    assert not db.execute("PRAGMA foreign_key_check").fetchone()


@patch.object(ib, "G_CHECK", CHECK)
def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    print("SQLite", sqlite3.sqlite_version, "WAL head batch", SIZE)
    for n in (1, 100, 1000):
        with ob.fixture(3, True) as x:
            db = x.db
            assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
            seed(x, n)
            path = Path(db.execute("PRAGMA database_list").fetchone()[2])
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as reader:
                reader.row_factory = sqlite3.Row
                backfill(x, reader)
                db.execute("ANALYZE")
                if n == 1000:
                    explain(db)
                    drift(x, reader)
                    wide_intervals(x)
                fanout(x, n)
                mutations(x, reader)
                assert not db.execute("PRAGMA foreign_key_check").fetchone()


if __name__ == "__main__":
    main()
