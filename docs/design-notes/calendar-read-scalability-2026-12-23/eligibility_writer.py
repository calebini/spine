"""SPINE-112: one-group membership edits and controlled refusal in the WAL lab.
No live entry point, signal store or real operation. Assertions required.
"""

import sqlite3
from contextlib import closing, contextmanager, nullcontext
from unittest.mock import patch

import cost_owned as co
import eligibility_lane as el
import writer_gate as writer
from cost_owned import df, ob
from durable_fence import ib, rm

from spine.web import provisioning


def seed(x, n, ended):
    gid = "fan"
    with ob.tx(x.db, True):
        db = x.db
        db.execute("INSERT INTO subject_groups VALUES(?,?,'active',?,?)", (gid, gid, ob.AT, ob.AT))
        names = [f"fan{i:04}" for i in range(n + ended)]
        db.executemany("INSERT INTO subjects VALUES(?,'person',?,'active',?,?)", [(s, s, ob.AT, ob.AT) for s in names])
        db.executemany(
            "INSERT INTO subject_memberships VALUES(?,?,?,?,'active',?,NULL,1)",
            [(s, gid, s, "owner" if i == 0 else "member", ob.T if i % 2 == 0 else ob.AT) for i, s in enumerate(names[:n])],
        )
        db.executemany(
            "INSERT INTO subject_memberships VALUES(?,?,?,'member','ended',?,?,1)", [(s, gid, s, ob.AT, ob.T) for s in names[n:]]
        )
        ob.member_heads(db, names)
        # Reused ref in a distinct grant namespace must not be deleted.
        ob.batch(db, [("fan0000", x.extra[0], ("subject_group", gid), ob.AT, ob.AFTER, "read")])


@contextmanager
def fixture(ref, n, ended=0):
    # Use the real local provisioning and CLI writers, not patched HTTP permissions.
    with patch.object(ib, "indexed", nullcontext), ob.fixture(3, True) as x:
        seed(x, n, ended)
        co.start(x)
        with co.managed(x, ref), closing(sqlite3.connect(x.path)) as second:
            second.row_factory = sqlite3.Row
            second.execute("PRAGMA query_only=ON")
            h = el.Writer(x.db)
            assert x.db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
            yield x, h, second
            verify(second)


def state(db):
    assert df.ready(db)
    return tuple(
        tuple(sorted(map(tuple, db.execute("SELECT * FROM " + table))))
        for table in (
            "subject_groups",
            "subject_memberships",
            "subject_membership_revisions",
            "adopted_access_groups",
            "ledger_access_state",
            "og_group",
            "ob_slot",
            "df_state",
            "access_audit_log",
            "command_receipts",
            "df_dirty",
            "fresh",
            "old_pair",
        )
    )


def verify(db):
    assert not db.in_transaction
    db.execute("BEGIN")
    try:
        el.audit(db)
    finally:
        db.rollback()


def exact(db, n, active, adopted, ended=False, who="fan0000"):
    verify(db)
    target = "fan0001" if n > 1 else "other"
    with patch.object(el.g, "membership", ib.membership):
        for at in (ob.BEFORE, ob.T, ob.AFTER):
            # Real PeopleDirectory proof, grant and authority snapshots vs exhaustive truth.
            a = el.g.snapshot(db, who, target, at)
            rights = active and not ended and at >= ob.T
            assert bool(a["groups"]) == (rights and adopted)
            assert bool(a["grants"]) == (rights and adopted and at < ob.AFTER)
            assert bool(a["directory"]) == (rights and n > 1)
            assert a["deadline"] == (
                ob.T if active and not ended and at < ob.T else ob.AFTER if rights and adopted and at < ob.AFTER else None
            )


def action(x, h, tag, n, change, credits, call, *, blocked=False):
    total = x.db.total_changes
    with rm.meter(x.db) as count:
        try:
            with h.request(change, credits):
                result = call()
        except el.Blocked:
            assert blocked and not x.db.in_transaction and x.db.total_changes == total
            print("REFUSE", n, tag, credits, count[0], "0 changes")
            return
    assert not blocked and not x.db.in_transaction and h.last
    t = h.last
    assert t.used <= t.reserved <= credits
    print("WRITE", n, tag, t.visits, len(t.keys), t.mutations, t.used, t.reserved, count[0], x.db.total_changes - total)
    return result


def status(x, h, n, active, name, credits, **kw):
    return action(
        x,
        h,
        name,
        n,
        el.Change("fan", status=active),
        credits,
        lambda: x.ok(writer.upsert(x, "fan", "active" if active else "inactive", name)),
        **kw,
    )


def member(x, h, n, op, tag, credits=8, **kw):
    mid = op.get("membership_id") or provisioning.derived("provision-" + str(ob.epoch(x)), "subject_membership", "/memberships/0")
    return action(x, h, tag, n, el.Change("fan", adopt=True, direct=mid), credits, lambda: x.provision(memberships=[op]), **kw)


ADOPT = dict(operation="set", membership_id="fan0000", role="owner", expected_revision="1")
CREATE = dict(operation="create", subject_id="other", group_id="fan", role="member", starts_at_utc=ob.AT)


def reject_planner(x, reader, op):
    old = state(reader)
    with writer.expect(writer.WebError):
        try:
            x.provision(memberships=[op])
        except writer.WebError as exc:
            assert exc.code == "capacity_exceeded"
            raise
    assert state(reader) == old


def sizes(ref, n, ended=0):
    with fixture(ref, n, ended) as (x, h, r):
        if ended:
            print("ENDED history", ended)
        exact(r, n, True, False)
        credits = 4 + 6 * n
        prev = state(r)
        status(x, h, n, False, "off", credits - 1, blocked=True)
        assert prev == state(r)
        status(x, h, n, False, "off", credits)
        assert h.last.mutations == h.last.visits == n
        exact(r, n, False, False)
        status(x, h, n, True, "on", credits)
        assert h.last.mutations == n
        if n > 100:
            reject_planner(x, r, ADOPT)
            print("EXISTING capacity_exceeded before adoption", n)
            exact(r, n, True, False)
            return
        prev = state(r)
        member(x, h, n, ADOPT, "adoption", 10 + 7 * n - 1, blocked=True)
        assert prev == state(r)
        member(x, h, n, ADOPT, "adoption", 10 + 7 * n)
        assert h.last.mutations == 2 * n and h.last.visits == n
        exact(r, n, True, True)
        status(x, h, n, False, "adopted-off", credits)
        exact(r, n, False, True)
        status(x, h, n, True, "adopted-on", credits)
        exact(r, n, True, True)
        if n > 1:
            member(x, h, n, dict(operation="set", membership_id="fan0001", role="admin", expected_revision="1"), "role")
            assert h.last.visits == h.last.mutations == 0 and len(h.last.keys) == 1
            verify(r)
        member(x, h, n, CREATE, "create")
        mid = x.last_apply["command_id"]
        assert h.last.visits == 0 and h.last.mutations == 1
        verify(r)
        revoke = dict(
            operation="revoke",
            membership_id=provisioning.derived(mid, "subject_membership", "/memberships/0"),
            ends_at_utc=ob.T,
            expected_revision="1",
        )
        if n == 100:
            reject_planner(x, r, revoke)
            print("EXISTING 100 -> 101 successful create, new revoke refused capacity_exceeded")
        else:
            member(x, h, n, revoke, "revoke")
            assert h.last.visits == 0 and h.last.mutations == 1
            verify(r)


def failures(ref):
    n = 10
    with fixture(ref, n) as (x, h, r):
        db = x.db
        before = state(r)
        # Old group-only code or a new caller that failed to reserve cannot publish.
        with closing(sqlite3.connect(x.path)) as old:
            old.create_function("df_writer_v1", 2, lambda *_: 1)
            with writer.expect(sqlite3.OperationalError), old:
                old.execute("UPDATE subject_groups SET status='inactive' WHERE group_id='fan'")
        with writer.expect(df.Fault):
            writer.upsert(x, "fan", "inactive", "unplanned")
        assert state(r) == before

        def abort():
            assert state(r) == before and not df.ready(db)
            raise df.Fault("after final slot before publication")

        h.after = abort
        with writer.expect(df.Fault):
            member(x, h, n, ADOPT, "fault", 80)
        assert h.last.mutations == 20 and state(r) == before
        h.after = None
        member(x, h, n, ADOPT, "adoption", 80)
        before = state(r)
        # Preflight reads refuse to heal an inconsistent prior posting.
        with h.maintenance(), el.tx(db):
            assert db.execute("DELETE FROM ob_slot WHERE ref='fan0001' AND kind='member'").rowcount == 1
        with writer.expect(df.Fault):
            verify(r)
        with writer.expect(df.Fault):
            status(x, h, n, False, "drift", 64)
        with h.maintenance(), el.tx(db):
            ib.refresh(db, ["fan0001"], False)
        assert state(r) == before
        # Simulate interruption *during* a group transition, not just before mutation.
        interrupted = []

        def stop():
            if h.writing and h.ticket and h.ticket.mutations == 3 and not interrupted:
                assert state(r) == before
                interrupted.append(True)
                return 1
            return 0

        with h.request(el.Change("fan", False), 64):
            db.set_progress_handler(stop, 1)
            try:
                # The CLI translates sqlite3.OperationalError at this boundary.
                refused = writer.upsert(x, "fan", "inactive", "interrupted")
                assert not refused["ok"] and "environment_failure" in str(refused), refused
            finally:
                db.set_progress_handler(None, 0)
        assert interrupted and not db.in_transaction and state(r) == before
        # Force an old WAL snapshot to straddle the commit.
        r.execute("BEGIN")
        try:
            assert state(r) == before
            status(x, h, n, False, "off", 64)
            assert state(r) == before
        finally:
            r.rollback()
        assert state(r) != before
        exact(r, n, False, True)
        print("GUARDS legacy function, missing reservation, adoption fault, forced drift, interrupt after 3 slots, WAL old/new OK")

        # Current public provisioning requires an active group. The lower
        # level test does not grant a new route or authorize such an edit.
        req = dict(
            contract_version="spine.trusted-web-provisioning.v1",
            ledger_id="test-ledger",
            expected_access_epoch=str(ob.epoch(x)),
            memberships=[dict(operation="revoke", membership_id="fan0002", expected_revision="1", ends_at_utc=ob.T)],
        )
        assert not provisioning.plan(db, req)["can_apply"]
        with h.request(el.Change("fan", direct="fan0002"), 8), db.atomic_command(), patch.object(ib, "refresh", lambda *_: None):
            ob.end_member(db, "fan0002")
            db.execute("UPDATE ledger_access_state SET access_epoch=access_epoch+1")
        assert h.last.mutations == 0 and len(h.last.keys) == 1
        exact(r, n, False, True, True, "fan0002")
        status(x, h, n, True, "on", 58)
        assert h.last.mutations == 9
        exact(r, n, True, True, True, "fan0002")
        print("INACTIVE public plan refused; synthetic end not resurrected, no permissions, grant or future start")


def notice(ref):
    with fixture(ref, 10) as (x, h, r):
        member(x, h, 10, ADOPT, "adoption", 80)
        db = x.db
        change = el.Change("fan", False)
        # Synthetic, not a contract or persisted signal. Plan doesn't grant permission.
        with db.atomic_command(write=False):
            assert el.Reservation(db, change, 64).reserved == 64
        member(x, h, 10, CREATE, "create")
        saved = state(r)
        for _ in range(2):
            status(x, h, 11, False, "grew-before-apply", 64, blocked=True)
            assert state(r) == saved
        with writer.expect(el.Blocked), db.atomic_command(write=False):
            el.Reservation(db, change, 64)
        print(
            "NOTICE simulation only: maintenance_required; operation=deactivate; "
            "target=fan; applied=false; next=request operator maintenance review"
        )
        # No lane change: even a large group need not be inspected.
        with h.request(el.Change("fan", True), 2):
            x.ok(
                writer.handle(
                    "subject_group.upsert",
                    dict(
                        command_id="rename",
                        actor_subject_id="owner",
                        group_id="fan",
                        display_name="New",
                        status="active",
                        updated_at_utc=ob.AT,
                    ),
                    x.ctx,
                )
            )
        assert not h.last.visits and not h.last.keys
        # Refuse a wrong action hint rather than allow bypass of the preflight.
        saved = state(r)
        with writer.expect(df.Fault), h.request(el.Change("fan", True), 2):
            writer.upsert(x, "fan", "inactive", "wrong")
        assert state(r) == saved
        print("PLAN roster grew before apply, refused twice, rename no prefix, mismatched intent rolled back")


def plans(ref):
    with fixture(ref, 1000, 1000) as (x, h, r):
        db = x.db
        for sql, args in (
            (el.GROUP, ("fan",)),
            (el.ROSTER, ("fan", 11)),
            (el.HEAD, ("fan0001",)),
            (el.GET, ("fan0001",)),
            (el.DELETE, ("directory", "fan0001", -1, ib.second(ob.AT), "fan0001")),
            (el.INSERT, ("member", "fan0001", -1, ib.second(ob.AT), "fan0001")),
        ):
            plan = [row[3] for row in db.execute("EXPLAIN QUERY PLAN " + sql, args)]
            assert not any("SCAN " in s and not ("CONSTANT" in s or s == "SCAN c") or "TEMP B-TREE" in s for s in plan), plan
            print("PATH", sql.split()[0], *plan)
        old = state(r)
        status(x, h, 1000, False, "small-envelope", 64, blocked=True)
        assert old == state(r)
        # Provisioning refuses this size. Isolated canonical delta under
        # the same guards tests posting cost, not a new provisioning route.
        with (
            rm.meter(db) as steps,
            h.request(el.Change("fan", direct="fan0001"), 8),
            db.atomic_command(),
            patch.object(ib, "refresh", lambda *_: None),
        ):
            ob.end_member(db, "fan0001")
            db.execute("UPDATE ledger_access_state SET access_epoch=access_epoch+1")
        assert h.last.visits == 0 and len(h.last.keys) == h.last.mutations == 1
        print("SYNTHETIC end only at 1000+1000, visits/keys/changes/writer callbacks", 0, 1, 1, steps[0])


def adoption_edits(ref):
    # First adoption can ride along with an ordinary membership edit.
    # Cover both a new ID absent at planning and a removed head absent
    # from the final active roster.
    for tag, op, expected in (
        ("adopt-create", CREATE, 21),
        ("adopt-revoke", dict(operation="revoke", membership_id="fan0001", expected_revision="1", ends_at_utc=ob.T), 19),
    ):
        with fixture(ref, 10) as (x, h, r):
            before = state(r)
            member(x, h, 10, op, tag, 79, blocked=True)
            assert state(r) == before
            member(x, h, 10, op, tag, 80)
            assert h.last.mutations == expected
            verify(r)
            image = state(r)
            assert provisioning.apply(x.db, x.last_apply)["replayed"] and state(r) == image
            assert r.execute("SELECT COUNT(*) FROM ob_slot WHERE kind='directory' AND ref LIKE 'fan%'").fetchone()[0] == 0
    print("ADOPTION combined with create or revoke, refusals, exact deltas and replay OK")


def run(ref):
    adoption_edits(ref)
    failures(ref)
    notice(ref)
    plans(ref)
    for n in (1, 10, 77, 78, 100, 1000):
        sizes(ref, n)
    sizes(ref, 10, 1000)
