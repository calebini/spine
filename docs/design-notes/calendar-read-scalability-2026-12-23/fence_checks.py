"""SPINE-112: writer fence checks against a new disposable WAL ledger only.

Run from the checkout root, never imported by Spine. The whole-database
snapshot and canonical reconstruction below are offline test oracles.
"""

import sqlite3
import sys
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import replace
from unittest.mock import patch

import durable_fence as fence
import projection_gate as pg

from spine.commands import handle
from spine.core.errors import SpineValidationError
from spine.ledger.sqlite import connect
from spine.ledger.transactions import LedgerConnection
from spine.web.errors import WebError

WARM = "UPDATE coordination_item_relations SET metadata_json=? WHERE relation_id='bare'"
FAULTS = (sqlite3.Error, fence.Fault, pg.Drift, SpineValidationError)


def image(db):
    """Compare every stored row incl. audit, receipts, grants, projections and queues."""
    tables = [t for (t,) in db.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT GLOB 'sqlite_*'")]
    assert tables and all(t.isidentifier() for t in tables)
    return {t: Counter(map(tuple, db.execute(f'SELECT * FROM "{t}"'))) for t in tables}


def checked(db):
    fence.deep(db)
    return image(db)


@contextmanager
def unchanged(x, reader):
    before = checked(reader)
    yield
    assert not x.db.in_transaction and before == checked(x.db) == checked(reader)


def bootstrap(db, reader):
    assert pg.missing(reader)
    original = image(reader)
    for mode in ("partial", "post-install", "publish"):
        try:
            with db:
                db.execute("BEGIN EXCLUSIVE")
                pg.backfill(db, interrupt=mode == "partial")
                fence.install(db)
                assert pg.missing(reader)
                assert pg.verify(db) == (8, 37, 1, 6)
                if mode == "post-install":
                    raise pg.Drift("post-install")
        except pg.Drift as exc:
            assert str(exc) == {"partial": "backfill fault", "post-install": "post-install"}[mode]
            assert pg.missing(db) and pg.missing(reader) and image(reader) == original == image(db)
        else:
            assert mode == "publish"
    assert checked(reader) == checked(db)
    print("backfill: partial + post-install rollback; publication atomic; independently reconstructed", pg.verify(reader))


def title(x, *, cmd="edit", version="1", preview=False):
    req = dict(actor_subject_id="owner", command_id=cmd, item_id=x.e, target_version=version, updated_at_utc=pg.AT, patch={"title": cmd})
    return handle("event.update", req, replace(x.ctx, dry_run=preview))


def event(x, cmd):
    body = x.event(cmd)
    body["request"]["scheduled_time"]["timezone"] = "UTC"
    return body


def old_writers(x, r, raw):
    # Prepared on the old catalog, no UDF installed, foreign keys off.
    with unchanged(x, r):
        with pg.fails(sqlite3.OperationalError), raw:
            raw.execute(WARM, ("{ }",))
        with pg.fails(sqlite3.OperationalError):
            pg.relation(x.db, x.t, "hub", "standalone")
        assert not title(x)["ok"]
        with pg.fails(WebError):
            x.run_command("schedule.create", event(x, "web"))
    print("unattached: warmed pre-install SQL (FK off), standalone helper, title and separate WebService refused")


def local(x, r):
    db = x.db
    epoch = db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0]
    r.execute("BEGIN")
    prior = checked(r)
    pg.relation(db, x.t, "hub", "standalone")
    assert db.execute("SELECT count(*) FROM calendar_neighbor WHERE relation_id='standalone'").fetchone()[0] == 2
    x.ok(title(x))
    assert db.execute("SELECT item_version FROM calendar_item WHERE item_id=?", (x.e,)).fetchone()[0] == 2
    assert db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0] == epoch
    assert prior == checked(r) != checked(db)
    r.execute("COMMIT")
    assert checked(db) == checked(r)
    with unchanged(x, r):
        x.ok(title(x))
        assert not title(x, cmd="stale")["ok"]
    # A missing owner must roll back the whole task including its receipt.
    with unchanged(x, r):
        try:
            unowned = pg.command(x, "task.create", command_id="unowned", title="Task", created_at_utc=pg.AT)
        except FAULTS:
            pass
        else:
            assert not unowned["ok"]
    pg.staged_edges(db)
    assert checked(r) == checked(db)
    x.change(x.rec, "2026-12-03T10:00:00Z", remove=True)
    x.ok(pg.command(x, "task.complete", command_id="complete", item_id=x.t, target_version="1", completed_at_utc=pg.AT))
    assert checked(db) == checked(r)
    print("attached: standalone, title at fixed epoch, pinned reader, replay + stale CAS, no-owner rejection, recurrence, completion OK")


def web(x, reader):
    body = event(x, "web")
    original = x.service.connection
    calls = []

    def joined():
        db = original()
        assert db is not x.db
        fence.attach(db)
        calls.append(True)
        if len(calls) == 1:

            def rollback():
                finalize()
                assert (
                    db.execute("SELECT count(*) FROM calendar_item").fetchone()[0]
                    == 1 + reader.execute("SELECT count(*) FROM calendar_item").fetchone()[0]
                )
                raise pg.Drift("after projection")

            finalize = db._finalize_pending
            db._finalize_pending = rollback
        return db

    with patch.object(x.service, "connection", joined):
        with unchanged(x, reader), pg.fails():
            x.run_command("schedule.create", body)
        new = x.run_command("schedule.create", body)["result"]["item_id"]
        assert pg.owner(reader, new) == ("subject", "owner", 1)
        with unchanged(x, reader):
            assert x.run_command("schedule.create", body)["result"]["item_id"] == new
        assert len(calls) == 3
    print("fresh WebService connections: post-projection fault rolled back, create published owner + projection, replay stable")


def rollback(x, r):
    db = x.db
    with unchanged(x, r), pg.fails(), db.atomic_command():
        with pg.fails(), db.command_unit():
            db.execute(WARM, ("{ }",))
            assert not fence.ready(db)
            raise pg.Drift("unit")
        assert checked(db) == checked(r)
        db.execute(WARM, ("{ }",))
        assert not fence.ready(db)
        db._finalize_pending()
        trial = checked(db)
        assert trial != checked(r)
        db._finalize_pending()
        assert trial == checked(db)
        raise pg.Drift("outer")
    with unchanged(x, r):
        try:
            with db:
                db.execute(WARM, ("{ }",))
                db.set_progress_handler(lambda: 1, 8)
                try:
                    db.execute("UPDATE coordination_item_relations SET relation_status='inactive'")
                finally:
                    db.set_progress_handler(None, 0)
        except sqlite3.OperationalError as exc:
            assert exc.sqlite_errorcode == sqlite3.SQLITE_INTERRUPT
        else:
            raise AssertionError("missed interrupt")
    with db:
        db.execute(WARM, ("{ }",))
        db.execute("UPDATE coordination_item_relations SET target_item_id=? WHERE relation_id='self'", (x.t,))
    assert checked(db) == checked(r)
    print("savepoint, trial + double finalization, outer rollback, SQLITE_INTERRUPT and handle reuse OK")


def trial_copy(x, reader):
    # The existing command's preview makes a fresh in-memory connection via
    # sqlite3.backup; no previously registered functions travel with the copy.
    with unchanged(x, reader):
        args = dict(cmd="trial", version="2", preview=True)
        legacy = title(x, **args)
        assert legacy["dry_run"] and not legacy["ok"]
        original = LedgerConnection.enable_recurring_tasks
        visits = []

        def rejoin(db):
            original(db)
            assert db is not x.db and not db.execute("PRAGMA database_list").fetchone()[2]
            visits.append(True)
            fence.attach(db)

        with patch.object(LedgerConnection, "enable_recurring_tasks", rejoin):
            copied = title(x, **args)
        assert visits == [True] and x.ok(copied)["dry_run"] and copied["updated"]
    print("in-memory trial copy: original factory fails closed; explicit lab reattachment succeeds, original unchanged")


def grants(x, r, f, raw):
    db = x.db
    change = dict(
        operation="create",
        resource_kind="item",
        resource_id=x.e,
        resource_owner_revision="1",
        grantee=dict(owner_kind="subject", owner_subject_id="other"),
        operations=["item.read", "item.edit"],
        starts_at_utc=pg.AT,
        ends_at_utc=None,
    )
    ids = []

    def interrupt():
        ids.append(db.execute("SELECT grant_id FROM access_grants").fetchone()[0])
        assert not fence.ready(db) and not r.execute("SELECT 1 FROM access_grants").fetchone()
        raise pg.Drift("before seal")

    with unchanged(x, r), patch.object(f, "after", interrupt), pg.fails():
        x.provision(grants=[change])
    assert len(ids) == 1
    with unchanged(x, r), patch.object(fence.ib, "refresh", lambda *_: None), pg.fails(fence.Fault):
        x.provision(grants=[change])
    grant = x.provision(grants=[change])["results"][0]["row_ids"][0]
    assert checked(r) == checked(db)
    slots = "SELECT count(*) FROM ob_slot WHERE ref=?"
    count = r.execute(slots, (grant,)).fetchone()[0]
    assert 1 < count <= 79
    remove = "DELETE FROM access_grant_operations WHERE grant_id=? AND operation='item.edit'"
    with unchanged(x, r):
        with pg.fails(sqlite3.OperationalError), raw:
            raw.execute(remove, (grant,))
        with pg.fails(fence.Fault), db:
            assert db.execute(remove, (grant,)).rowcount == 1
    r.execute("BEGIN")
    old = checked(r)
    x.provision(grants=[dict(operation="revoke", grant_id=grant, expected_revision="1")])
    assert db.execute(slots, (grant,)).fetchone()[0] == 0
    assert checked(db) != old == checked(r)
    r.rollback()
    assert checked(db) == checked(r)
    print("grant: forced abort + omitted refresh + unchanged-epoch op deletion rejected; slots before/after revoke", count, 0)


def negative(x, r, f):
    db = x.db
    mutations = (
        "DELETE FROM calendar_neighbor WHERE relation_id='standalone' AND side='in'",
        "DELETE FROM calendar_cover WHERE basis='utc'",
        "UPDATE calendar_zone_set SET uses=uses+1",
        "UPDATE calendar_item SET lane='terminal' WHERE class='stable' AND lane='live'",
        "UPDATE calendar_projection SET incarnation='bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb'",
        "UPDATE df_state SET ready=NULL",
        "INSERT INTO df_never VALUES(1)",
        "DELETE FROM ob_slot",
        "DELETE FROM og_group",
        "INSERT INTO df_dirty(kind,id) VALUES('item','hub')",
        "INSERT INTO fresh VALUES('forged')",
        "INSERT INTO old_pair VALUES('fake',NULL,NULL)",
    )
    with unchanged(x, r):
        for sql in mutations:
            with pg.fails(FAULTS), db:
                db.execute(sql)
        # Simulate an integration that registered the functions but omitted
        # running the new finalizer. A pending deferred FK must stop COMMIT.
        with patch.object(db, "_finalize_pending", lambda: None), pg.fails(sqlite3.IntegrityError), db:
            db.execute(WARM, ("{}",))
            assert db.execute("SELECT 1 FROM df_dirty").fetchone()
            assert not fence.ready(db)
        # Faults from an offline maintenance writer, never published. A fast
        # readiness check is not sufficient after an offline installation.
        fast_pass = 0
        for sql in mutations[:4]:
            with f.maintenance():
                db.execute("BEGIN")
                try:
                    assert db.execute(sql).rowcount
                    fast_pass += int(fence.ready(db))
                    with pg.fails():
                        pg.verify(db)
                finally:
                    db.rollback()
    print("direct writes rejected", len(mutations), "omitted finalizer refused; offline defects seen by oracle 4, fast-ready", fast_pass)


def modes(x, reader):
    db = x.db
    with unchanged(x, reader):
        # Without the authorizer the REPLACE below bypassed the DELETE guard
        # after recursive_triggers=OFF. Test both the config and DML barriers.
        for stmt in (
            "PRAGMA recursive_triggers=OFF",
            "PRAGMA defer_foreign_keys=OFF",
            "PRAGMA foreign_keys=OFF",
            "PRAGMA writable_schema=ON",
            "CREATE INDEX experimental_extra ON coordination_items(item_id)",
            "ANALYZE",
        ):
            with pg.fails(sqlite3.DatabaseError), db:
                db.execute(stmt)
        assert db.execute("PRAGMA recursive_triggers").fetchone()[0]
        with pg.fails(sqlite3.IntegrityError), db:
            db.execute(
                """REPLACE INTO temporal_anchors(anchor_id,anchor_kind,utc_instant,created_at_utc)
                   SELECT start_anchor_id,'instant_utc','2026-12-01T10:00:02Z',? FROM event_details WHERE item_id=? AND version=1""",
                (pg.AT, x.e),
            )
        for cfg in (sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, sqlite3.SQLITE_DBCONFIG_ENABLE_FKEY):
            try:
                db.setconfig(cfg, False)
                with pg.fails(FAULTS), db:
                    db.execute(WARM, ("{}",))
            finally:
                db.setconfig(cfg, True)
    print("PRAGMA reset, unmanaged index, ANALYZE, anchor REPLACE and disabled trigger/FK handles refused")


def stale(x, reader, f):
    db = x.db
    with f.maintenance(), db:
        db.execute("UPDATE df_state SET ready=0")
    assert not fence.ready(reader)
    for write in (False, True):
        with pg.fails(fence.Fault), db.atomic_command(write=write):
            raise AssertionError("unpublished state admitted")
        assert not fence.ready(reader)
    with pg.fails(fence.Fault), db:
        db.execute(WARM, ("{}",))
    assert not fence.ready(reader)
    with f.maintenance(), db:
        db.execute("UPDATE df_state SET ready=(SELECT access_epoch FROM ledger_access_state)")
        fence.deep(db)
    print("existing handle: refused stale publication on read, write and standalone edge; no implicit recertification")
    with closing(connect(x.path)) as second:
        fence.attach(second)
        with second:
            second.execute(WARM, ("{}",))
        with f.maintenance(), db:
            db.execute("UPDATE calendar_projection SET incarnation=?", ("b" * 32,))
        with unchanged(x, reader):
            with pg.fails(FAULTS), second:
                second.execute(WARM, ("{ }",))
            assert not second.in_transaction
    with closing(connect(x.path)) as fresh:
        fence.attach(fresh)
        with fresh:
            fresh.execute(WARM, ("{ }",))
        assert checked(reader) == checked(fresh)
    print("incarnation switch: reused prepared DML rejected on stale participating handle, fresh handle succeeds")


def run():
    assert __debug__
    print("Python", sys.version.split()[0], "SQLite", sqlite3.sqlite_version)
    with pg.fixture() as (x, reader), closing(sqlite3.connect(x.path)) as raw:
        reader.row_factory = sqlite3.Row
        raw.execute("PRAGMA foreign_keys=OFF")
        assert raw.execute(WARM, ("{ }",)).rowcount == 1
        raw.rollback()
        bootstrap(x.db, reader)
        old_writers(x, reader, raw)
        f = fence.attach(x.db)
        local(x, reader)
        web(x, reader)
        rollback(x, reader)
        trial_copy(x, reader)
        grants(x, reader, f, raw)
        negative(x, reader, f)
        modes(x, reader)
        stale(x, reader, f)


if __name__ == "__main__":
    run()
