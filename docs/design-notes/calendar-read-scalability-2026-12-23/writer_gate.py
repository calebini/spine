"""SPINE-112: synthetic Option B write barriers, never installed on an existing ledger.

Local only. No path argument. Real commands + test-only intercepted LedgerConnection
finalization. Persistent barriers change the manifest; these are not the read image.
"""

import sqlite3
from collections import Counter
from contextlib import closing, contextmanager, nullcontext
from itertools import batched
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import reader_maintenance as rm
from reader_maintenance import SIZE, ib, ob
from reader_workload import CHECK

from spine.commands import handle
from spine.commands.people_runtime import API, PeopleContracts
from spine.web import provisioning
from spine.web import service as web
from spine.web.errors import WebError
from spine.web.people_schedule_service import execute_schedule
from spine.web.people_service import PeopleService
from tests.test_recurring_task_reconcile import RecurringTaskReconcileTests

# ALL impacts on ob_slot, not all inputs of a calendar. Other inputs (e.g.
# subject status, labels) still need fresh canonical proofs; no entry for them.
WATCH = {
    "subject_memberships": ("member", "membership_id"),
    "subject_membership_revisions": ("member", "membership_id"),
    "access_grants": ("grant", "grant_id"),
    "access_grant_operations": ("grant", "grant_id"),
    "access_grant_revisions": ("grant", "grant_id"),
    "adopted_access_groups": ("group", "group_id"),
    "subject_groups": ("group", "group_id"),
    "item_access_owners": ("owner", "item_id"),
}


def ready(db):
    return rm.admitted(db) and db.execute("SELECT 1 FROM wg_dirty LIMIT 1").fetchone() is None


def install(db, *, status_only=False):
    # Dirty rows cannot commit with foreign keys on; a bypass with FKs off
    # still leaves the readiness witness. Not a defense against DDL or a
    # privileged writer tampering with gate state.
    with db:
        db.execute("BEGIN EXCLUSIVE")
        db.execute("CREATE TABLE wg_empty(id INTEGER PRIMARY KEY CHECK(0))")
        db.execute("""CREATE TABLE wg_dirty(k TEXT NOT NULL, ref TEXT NOT NULL,
            fault INTEGER NOT NULL DEFAULT 0 REFERENCES wg_empty(id) DEFERRABLE INITIALLY DEFERRED,
            PRIMARY KEY(k,ref)) WITHOUT ROWID""")
        for table, (family, key) in WATCH.items():
            for op, values in (("INSERT", ["NEW"]), ("UPDATE", ["OLD", "NEW"]), ("DELETE", ["OLD"])):
                cond = ""
                if table == "subject_groups":
                    if op == "UPDATE":
                        cond = "WHEN NEW.status IS NOT OLD.status OR NEW.group_id IS NOT OLD.group_id"
                    elif status_only:
                        continue
                    else:
                        # A normal new group has no prior members. REPLACE
                        # may not fire a DELETE trigger, even with FKs on.
                        cond = f"""WHEN EXISTS (SELECT 1 FROM subject_memberships
                            INDEXED BY subject_memberships_group_status_idx
                            WHERE group_id={values[0]}.group_id AND status='active')"""
                body = " ".join(f"INSERT INTO wg_dirty(k,ref) VALUES('{family}',{v}.{key}) ON CONFLICT DO NOTHING;" for v in values)
                db.execute(f"CREATE TRIGGER wg_{table}_{op} AFTER {op} ON {table} {cond} BEGIN {body} END")
        for op in ("INSERT", "UPDATE", "DELETE"):
            db.execute(f"""CREATE TRIGGER wg_posting_{op} BEFORE {op} ON ob_slot
                WHEN NOT wg_posting_writer() BEGIN SELECT RAISE(ABORT,'posting write outside finalizer'); END""")
    assert ready(db)
    return db.execute("SELECT count(*) FROM sqlite_schema WHERE name LIKE 'wg_%'").fetchone()[0]


class Fault(Exception):
    pass


class Finalizer:
    def __init__(self, x):
        self.x = x
        self.db = x.db
        self.writing = False
        self.after = None
        self.atomic = x.db.atomic_command
        self.finish = x.db._finalize_pending
        self.count = Counter()
        self.db.create_function("wg_posting_writer", 0, lambda: int(self.writing))

    @contextmanager
    def transaction(self, *, write=True):
        # A writer must never opportunistically consume a bypass committed
        # with foreign keys disabled on a different connection.
        with self.atomic(write=write):
            if write and not ready(self.db):
                raise Fault("unsealed before command")
            yield

    def refs(self, kind):
        mark = ""
        while rows := self.db.execute("SELECT ref FROM wg_dirty WHERE k=? AND ref>? ORDER BY ref LIMIT 32", (kind, mark)).fetchall():
            yield [r[0] for r in rows]
            mark = rows[-1][0]

    def expand(self, g):
        # Direct and dependency touches coalesce in SQL. Parent IDs stream,
        # but the number of uncommitted SQL touches is NOT constant.
        kind = ("member", "grant")[g]
        for refs in self.refs(("group", "owner")[g]):
            for ref in refs:
                for part in batched(self.db.execute(rm.DEP[g], (ref,)), SIZE):
                    self.db.executemany("INSERT INTO wg_dirty(k,ref) VALUES(?,?) ON CONFLICT DO NOTHING", [(kind, row[0]) for row in part])

    def flush(self):
        db = self.db
        self.finish()
        if not db.in_transaction or ready(db):
            return
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] and db._command_write
        prior = db.execute("SELECT ready FROM lab_gate").fetchone()[0]
        if prior is None or prior >= ob.epoch(self.x):
            raise Fault("missing epoch")
        if db.execute("SELECT 1 FROM wg_dirty WHERE ref='' LIMIT 1").fetchone():
            raise Fault("empty identity")
        for g in (False, True):
            self.expand(g)
            for batch in self.refs(("member", "grant")[g]):
                self.count["peak"] = max(self.count["peak"], len(batch))
                self.count["grants" if g else "members"] += len(batch)
                n = db.total_changes
                self.writing = True
                try:
                    ib.refresh(db, batch, g)
                finally:
                    self.writing = False
                changes = db.total_changes - n
                self.count["slots"] += changes
                assert changes <= len(batch) * (158 if g else 2)
                for key in batch:
                    expected = rm.expected(db, g, key)
                    actual = {tuple(r) for r in db.execute(rm.FIND.format(rm.LANES[g]), (key,))}
                    if expected != actual:
                        raise Fault("verification")
        if self.after:
            self.after()
        db.execute("DELETE FROM wg_dirty")
        db.execute(f"UPDATE lab_gate SET ready={rm.EPOCH}")


def assert_exact(x):
    with x.db.atomic_command(write=False):
        assert ready(x.db) and rm.check(x.db)
        assert not x.db.execute("PRAGMA foreign_key_check").fetchone()


def state(db):
    assert ready(db)
    return (
        rm.snapshot(db),
        tuple(
            db.execute("SELECT count(*) FROM " + t).fetchone()[0]
            for t in ("access_audit_log", "command_receipts", "access_grant_revisions", "subject_membership_revisions")
        ),
    )


def upsert(x, name, status, cmd):
    return handle(
        "subject_group.upsert",
        dict(command_id=cmd, actor_subject_id="owner", group_id=name, display_name=name, status=status, updated_at_utc=ob.AT),
        x.ctx,
    )


def grant(item, grantee, start=ob.AT):
    return dict(
        operation="create",
        resource_kind="item",
        resource_id=item,
        resource_owner_revision="1",
        grantee=ob.catalog.scope(grantee),
        operations=["item.read"],
        starts_at_utc=start,
        ends_at_utc=None,
    )


@contextmanager
def expect(error):
    try:
        yield
    except error:
        return
    raise AssertionError(f"expected {error}")


@contextmanager
def populated(n):
    # Keep the canonical permission checks for real service writes. The
    # earlier patched read-only Permissions.__init__ assumes a read budget.
    with patch.object(ib, "indexed", nullcontext), ob.fixture(3, True) as x:
        db = x.db
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal" and db.execute("PRAGMA foreign_keys").fetchone()[0]
        rm.seed(x, n)
        with closing(sqlite3.connect(Path(x.path).as_uri() + "?mode=ro", uri=True)) as reader:
            reader.row_factory = sqlite3.Row
            rm.backfill(x, reader)
            yield x, reader


REPLACE_GROUP = """INSERT OR REPLACE INTO subject_groups
    SELECT group_id, display_name, 'inactive', created_at_utc, updated_at_utc
    FROM subject_groups WHERE group_id='g-1'"""


def bare_negative():
    """Uninstrumented current command on a fixture with candidate rows."""
    with populated(1) as (x, reader):
        before = ob.epoch(x)
        old = ob.slot_set(reader)
        x.ok(upsert(x, "g-1", "inactive", "ungated"))
        assert ob.epoch(x) == before + 1 and old == ob.slot_set(reader)
        with x.db.atomic_command(write=False):
            assert not rm.check(x.db)
        print("ungated: real group status change commits stale slots; moved epoch made prior seal unusable")
        x.ok(upsert(x, "g-1", "active", "ungated-again"))
        with ob.tx(x.db):
            assert rm.check(x.db)
            x.db.execute(f"UPDATE lab_gate SET ready={rm.EPOCH}")
        install(x.db, status_only=True)
        with ob.tx(x.db):
            x.db.execute(REPLACE_GROUP)
        with x.db.atomic_command(write=False):
            assert ready(x.db) and not rm.check(x.db)
        print("status-only barrier counterexample: unsupported raw group replacement bypassed epoch and dirty flag")


def bypass(x, reader, f):
    db = x.db
    before = state(reader)
    # Applied on a writer with no test finalizer. A genuine command must
    # either report failure or raise; any successful commit fails the test.
    rejected = upsert(x, "g-1", "inactive", "guarded")
    assert not rejected["ok"] and not db.in_transaction and state(reader) == before
    assert db.execute("SELECT status FROM subject_groups WHERE group_id='g-1'").fetchone()[0] == "active"
    # Raw SQL: omit BOTH epoch and refresh. Existing history is immutable;
    # remove a grant operation instead. All writes are on fresh fixtures.
    with expect(sqlite3.IntegrityError), ob.tx(db):
        assert db.execute("DELETE FROM access_grant_operations WHERE grant_id='z-timed'").rowcount == 1
    assert state(reader) == before and not db.in_transaction
    with expect(sqlite3.IntegrityError), ob.tx(db):
        db.execute("DELETE FROM ob_slot WHERE ref='z-timed'")
    with expect(sqlite3.IntegrityError), ob.tx(db):
        db.execute(REPLACE_GROUP)
    assert state(reader) == before
    print("FK on: no-finalizer command, no-epoch operation deletion, direct posting deletion and group replacement rejected")
    # FK off models only a nonconforming writer; isolate from the checked connection.
    with closing(sqlite3.connect(x.path)) as rogue:
        rogue.execute("PRAGMA foreign_keys=OFF")
        with rogue:
            assert rogue.execute("DELETE FROM access_grant_operations WHERE grant_id='z-timed'").rowcount == 1
    assert rm.admitted(reader) and not ready(reader)
    with patch.object(db, "_finalize_pending", f.flush), patch.object(db, "atomic_command", f.transaction):
        with expect(Fault):
            upsert(x, "g-1", "inactive", "blocked")
        assert rm.admitted(reader) and not ready(reader)
    with db.atomic_command(write=False):
        assert not rm.check(db)
    print("FK off: epoch-only admitted missing update; dirty latch and independent reconstruction refused (discard this fixture)")


def actual(x, reader, f):
    db = x.db
    future = grant(x.extra[4], ob.SELF, ob.LATER)
    before = state(reader)
    failed = []

    def inject():
        assert not ready(db) and state(reader) == before
        failed.append(True)
        raise Fault("injected post-verify failure")

    f.after = inject
    with expect(Fault):
        x.provision(grants=[future])
    assert failed and state(reader) == before and not db.in_transaction
    assert_exact(x)
    f.after = None
    with patch.object(ib, "refresh", lambda *_: None), expect(Fault):
        x.provision(grants=[future])
    assert state(reader) == before and not db.in_transaction
    assert_exact(x)
    interrupted = []

    def stop():
        if f.writing and not interrupted:
            interrupted.append(True)
            return 1
        return 0

    db.set_progress_handler(stop, 1)
    try:
        with expect(sqlite3.OperationalError):
            x.provision(grants=[future])
    finally:
        db.set_progress_handler(None, 0)
    assert interrupted and not db.in_transaction and state(reader) == before
    assert_exact(x)
    print("omitted posting rejected by independent verify; interrupted flush rolled back without a lingering queue")
    reader.execute("BEGIN")
    try:
        assert state(reader) == before
        created = x.provision(grants=[future, grant(x.extra[5], ob.GROUP)])
        assert state(reader) == before
    finally:
        reader.rollback()
    assert_exact(x)
    current = state(reader)
    assert current != before and current[0][0] == before[0][0] + 1
    identities = [r["row_ids"][0] for r in created["results"]]
    assert all(reader.execute("SELECT count(*) FROM ob_slot WHERE ref=?", (ref,)).fetchone()[0] > 1 for ref in identities)
    assert provisioning.apply(db, x.last_apply)["replayed"] and state(reader) == current
    x.provision(grants=[dict(operation="revoke", grant_id=i, expected_revision="1") for i in identities])
    assert all(not reader.execute("SELECT 1 FROM ob_slot WHERE ref=?", (i,)).fetchone() for i in identities)
    assert_exact(x)
    print(
        "provision: post-verify fault rolled back canonical facts, epoch, receipts and slots; "
        "old WAL reader stable; fresh reader saw new rows; replay unchanged; both revocations exact"
    )

    # Real v1 provision creates and adopts the group atomically, then
    # updates role (same eligibility, new authority) and ends membership.
    x.ok(upsert(x, "new", "active", "new-group"))
    members = x.provision(
        memberships=[
            dict(operation="create", group_id="new", subject_id=s, role=r, starts_at_utc=ob.AT)
            for s, r in (("owner", "owner"), ("other", "member"))
        ]
    )
    assert_exact(x)
    assert len(members["results"]) == 2
    mid = db.execute("SELECT membership_id FROM subject_memberships WHERE group_id='new' AND subject_id='other'").fetchone()[0]
    slots = ob.slot_set(db)
    x.provision(memberships=[dict(operation="set", membership_id=mid, expected_revision="1", role="admin")])
    assert slots == ob.slot_set(db)
    assert_exact(x)
    x.provision(memberships=[dict(operation="revoke", membership_id=mid, expected_revision="2", ends_at_utc=ob.T)])
    assert not db.execute("SELECT 1 FROM ob_slot WHERE ref=?", (mid,)).fetchone()
    assert_exact(x)
    # Single unowned synthetic item, no grants before adoption.
    item = x.appointment("owned-now", ob.catalog.instant("2026-12-03T10:00:00Z"))
    n = ob.epoch(x)
    x.provision(item_adoptions=[dict(operation="create", item_id=item, expected_item_version="1", owner_scope=ob.catalog.scope(ob.SELF))])
    assert ob.epoch(x) == n + 1
    assert_exact(x)
    print("provision: membership create+adoption, admin role update, end and original item-owner insertion exact")

    old = state(reader)
    with db.atomic_command():
        with expect(Fault), db.command_unit():
            x.ok(upsert(x, "g-1", "inactive", "trial"))
            assert not ready(db)
            db._finalize_pending()
            assert ready(db)
            raise Fault("rollback trial")
        assert ready(db)
        assert not db.execute("INSERT OR IGNORE INTO adopted_access_groups VALUES('group')").rowcount
    assert state(reader) == old
    assert_exact(x)
    with expect(Fault), db.atomic_command():
        assert db.execute("DELETE FROM access_grant_operations WHERE grant_id='z-timed'").rowcount == 1
    assert state(reader) == old
    print("savepoint trial rollback incl. finalizer, ignored insert, epoch-less mutation refusal, reusable connection verified")


def fanout(x, reader, f, n):
    db = x.db
    name = "g-" + str(n)
    op = dict(operation="set", membership_id="fan0000", role="owner", expected_revision="1")
    if n <= 100:
        f.count.clear()
        with rm.meter(db) as budget:
            result = x.provision(memberships=[op])
        assert result["changed"] and f.count["members"] == n and f.count["slots"] == 2 * n
        print("real adoption", n, "members slots VM peak batch", f.count["members"], f.count["slots"], budget[0], f.count["peak"])
        assert_exact(x)
    else:
        try:
            x.provision(memberships=[op])
        except WebError as exc:
            assert exc.code == "capacity_exceeded"
        else:
            raise AssertionError("existing high degree unexpectedly admitted")
        assert ready(reader)
        print("real membership plan rejected", n)
    for status in ("inactive", "active"):
        f.count.clear()
        old = ob.epoch(x)
        with rm.meter(db) as budget:
            x.ok(upsert(x, name, status, status))
        assert f.count["members"] == n and f.count["slots"] == n
        assert ob.epoch(x) == old + 1
        print("real", status, n, "members slots VM peak batch", f.count["members"], f.count["slots"], budget[0], f.count["peak"])
        assert_exact(x)
    # Counterfactual header revision, NOT an available transfer command.
    item = x.extra[0]
    f.count.clear()
    with rm.meter(db) as budget, db.atomic_command():
        db.execute("UPDATE item_access_owners SET current_revision=2 WHERE item_id=?", (item,))
        db.execute(
            """INSERT INTO item_access_owner_revisions
          SELECT item_id,item_access_owner_id,2,owner_kind,owner_subject_id,owner_group_id,
          creator_entitlement_subject_id,created_by_command_id,?, 'owner',
          (SELECT command_receipt_id FROM command_receipts LIMIT 1)
          FROM item_access_owners WHERE item_id=?""",
            (ob.AT, item),
        )
        db.execute("UPDATE ledger_access_state SET access_epoch=access_epoch+1")
    assert f.count["grants"] == n and f.count["slots"] == 30 * n
    print("hypothetical owner revision", n, "grants slots VM peak batch", f.count["grants"], f.count["slots"], budget[0], f.count["peak"])
    assert_exact(x)

    if n == 100:
        x.provision(memberships=[dict(operation="create", subject_id="owner", group_id=name, role="member", starts_at_utc=ob.AT)])
        assert_exact(x)
        assert db.execute("SELECT count(*) FROM subject_memberships WHERE group_id=? AND status='active'", (name,)).fetchone()[0] == 101
        try:
            x.provision(memberships=[{**op, "expected_revision": "2"}])
        except WebError as exc:
            assert exc.code == "capacity_exceeded"
        else:
            raise AssertionError("expected refusal after crossing existing roster limit")
        print("existing 100-member group admitted member 101; next real membership plan refused capacity_exceeded")


def stat_counts(db):
    with db:
        db.execute("ANALYZE")
    clean = db.execute("SELECT count(*) FROM sqlite_stat1 WHERE tbl GLOB 'wg_*'").fetchone()[0]
    gate = db.execute("SELECT count(*) FROM sqlite_stat1 WHERE tbl='lab_gate'").fetchone()[0]
    with expect(Fault), ob.tx(db):
        db.execute("INSERT INTO wg_dirty(k,ref) VALUES('group','temporary')")
        db.execute("ANALYZE")
        dirty = db.execute("SELECT count(*) FROM sqlite_stat1 WHERE tbl GLOB 'wg_*'").fetchone()[0]
        assert (clean, dirty, gate) == (0, 1, 1)
        print("guard stat1 clean, dirty (rolled back), prior lab_gate", clean, dirty, gate)
        raise Fault


def protected_owners(x):
    # In-process writers only, no server or HTTP. Simulate owner acquisition
    # on separate service connections, then verify canonical records directly.
    people = PeopleService(x.service.config, contracts=PeopleContracts.packaged(), now=lambda: ob.BEFORE)
    for modern in (False, True):
        body = x.event("wg-modern" if modern else "wg-original")
        svc = people.base if modern else x.service
        if modern:
            body["contract_version"] = API
            body["request"].update(
                contract_version="spine.schedule-create.v4", materialization={"mode": "none"}, people={"participants": ["owner"]}
            )
        old = state(x.db)
        first = None
        for replay in (False, True):
            db = svc.connection()
            f = Finalizer(SimpleNamespace(db=db))
            with (
                patch.object(svc, "connection", return_value=db),
                patch.object(db, "_finalize_pending", f.flush),
                patch.object(db, "atomic_command", f.transaction),
                patch.object(web, "_now", return_value=ob.BEFORE),
            ):
                result = (
                    execute_schedule(people, "schedule.create", body, x.accounts["owner"], "selection")
                    if modern
                    else x.run_command("schedule.create", body)
                )
            assert_exact(x)
            now = state(x.db)
            assert now[0][0] == old[0][0] + 1 and now[0][1] == old[0][1]
            row = x.db.execute("SELECT owner_subject_id FROM item_access_owners WHERE item_id=?", (result["result"]["item_id"],)).fetchone()
            assert row[0] == "owner"
            if replay:
                assert now == first
            else:
                first = now
    print("both real web writers: schedule.create owner insertion advanced epoch once; replay exact")


def child_owners():
    # Separate existing in-memory test fixture. No worker or sends.
    h = RecurringTaskReconcileTests()
    h.setUpClass()
    h.setUp()
    try:
        rule = h.created()["result"]["rule"]
        db = h.db
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "memory"
        with db:
            db.execute("BEGIN EXCLUSIVE")
            for ddl in ib.DDL:
                db.execute(ddl)
            db.execute("CREATE TABLE lab_gate(ready INTEGER)")
            db.execute(f"INSERT INTO lab_gate VALUES({rm.EPOCH})")
        install(db)
        assert_exact(h)
        f = Finalizer(h)
        old = ob.epoch(h)
        with patch.object(db, "_finalize_pending", f.flush), patch.object(db, "atomic_command", f.transaction):
            result = h.reconcile(rule)
        assert len(result["result"]["results"]) == 6 and ob.epoch(h) == old + 1
        assert db.execute("SELECT COUNT(*) FROM item_access_owners").fetchone()[0] == 6
        assert_exact(h)
        print("memory only: real manual recurring page created six child owners and advanced epoch once")
    finally:
        h.tearDown()


@patch.object(ib, "G_CHECK", CHECK)
def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    print("SQLite", sqlite3.sqlite_version, "local WAL, warm writer progress callbacks at interval 1")
    child_owners()
    bare_negative()
    for n in (1, 100, 1000):
        with populated(n) as (x, reader):
            extra = install(x.db)
            f = Finalizer(x)
            with patch.object(x.db, "_finalize_pending", f.flush), patch.object(x.db, "atomic_command", f.transaction):
                if n == 1:
                    print("persistent extra objects", extra)
                    actual(x, reader, f)
                fanout(x, reader, f, n)
            if n == 1:
                protected_owners(x)
                bypass(x, reader, f)
            elif n == 100:
                stat_counts(x.db)


if __name__ == "__main__":
    main()
