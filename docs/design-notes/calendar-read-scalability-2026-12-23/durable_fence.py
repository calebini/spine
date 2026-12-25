"""Experimental persistent Calendar fence; disposable fixtures only. Not a migration.

A registered function checks the handle's incarnation on each execution.
Unregistered connections cannot write watched rows, even with FK off. A
deferred FK independently prevents forgotten work on participating handles.
Trusted SQLite embedding assumed; this is not protection from arbitrary DDL,
registering impostor functions, or file access. See the accompanying notes.
"""

import sqlite3
from collections import Counter
from contextlib import contextmanager

import group_key as group
import option_b_index as ib
import projection_gate as pg
import reader_maintenance as rm

OPS = ("INSERT", "UPDATE", "DELETE")
RECEIPT_TABLES = (
    "subject_membership_revisions",
    "access_grant_revisions",
    "item_access_owner_revisions",
    "account_subject_binding_revisions",
    "web_operator_revisions",
    "login_account_revisions",
    "route_member_use_approval_revisions",
)


def receipt_indexes(db):
    for table in RECEIPT_TABLES:
        db.execute(f"CREATE INDEX df_receipt_{table} ON {table}(command_receipt_id)")


WATCH = {
    "coordination_items": ("item", "item_id"),
    "coordination_item_versions": ("item", "item_id"),
    "event_details": ("item", "item_id"),
    "task_details": ("item", "item_id"),
    "relative_temporal_bindings": ("item", "target_item_id"),
    "recurrence_sets": ("item", "source_item_id"),
    "coordination_item_relations": ("edge", "relation_id"),
    "item_access_owners": ("item", "item_id"),
    "item_access_owner_revisions": ("item", "item_id"),
    "subject_memberships": ("member", "membership_id"),
    "subject_membership_revisions": ("member", "membership_id"),
    "access_grants": ("grant", "grant_id"),
    "access_grant_operations": ("grant", "grant_id"),
    "access_grant_revisions": ("grant", "grant_id"),
    "adopted_access_groups": ("group", "group_id"),
    "subject_groups": ("group", "group_id"),
    "ledger_access_state": ("epoch", "singleton_id"),
}
# The two support names match projection_gate's pre-image checks.
DDL = (
    "CREATE TABLE df_never(id INTEGER PRIMARY KEY CHECK(0))",
    """CREATE TABLE df_dirty(kind TEXT NOT NULL,id TEXT NOT NULL CHECK(length(id)>0),
        fault INTEGER NOT NULL DEFAULT 0 REFERENCES df_never(id) DEFERRABLE INITIALLY DEFERRED,
        PRIMARY KEY(kind,id)) WITHOUT ROWID""",
    "CREATE TABLE fresh(id TEXT PRIMARY KEY) WITHOUT ROWID",
    "CREATE TABLE old_pair(rid TEXT PRIMARY KEY,source TEXT,target TEXT) WITHOUT ROWID",
    "CREATE TABLE df_state(singleton INTEGER PRIMARY KEY CHECK(singleton=1),ready INTEGER NOT NULL)",
)
STAMP = "(SELECT incarnation FROM calendar_projection WHERE singleton=1 AND format=1)"


class Fault(Exception):
    pass


def ready(db):
    sql = f"""SELECT 1 FROM df_state WHERE singleton=1 AND ready={rm.EPOCH}
        AND {STAMP} IS NOT NULL AND NOT EXISTS(SELECT 1 FROM df_dirty)
        AND NOT EXISTS(SELECT 1 FROM fresh) AND NOT EXISTS(SELECT 1 FROM old_pair)"""
    return db.execute(sql).fetchone() is not None


def grant_ok(db, key):
    return rm.expected(db, True, key) == {tuple(r) for r in db.execute(rm.FIND.format(rm.LANES[1]), (key,))}


def deep(db):
    """No writer functions called. Reconstruct the practiced placement subset and all slot families."""
    if not ready(db) or not group.verify(db):
        raise Fault("unpublished or group drift")
    total = 0
    for part in rm.batches(db, True):
        for key in part:
            if not grant_ok(db, key):
                raise Fault("grant drift")
            total += len(rm.expected(db, True, key))
    if total != db.execute("SELECT count(*) FROM ob_slot WHERE kind!='candidate'").fetchone()[0]:
        raise Fault("extra grant rows")
    return pg.verify(db)


def require(role):
    return f"SELECT CASE WHEN df_writer_v1('{role}',{STAMP}) IS NOT 1 THEN RAISE(ABORT,'calendar writer refused') END;"


def mark(kind, value):
    return f"INSERT INTO df_dirty(kind,id) VALUES('{kind}',{value}) ON CONFLICT DO NOTHING;"


def barriers(db):
    def trigger(table, op, body, when="AFTER"):
        db.execute(f"CREATE TRIGGER df_{table}_{op} {when} {op} ON {table} BEGIN {body} END")

    for table in (*pg.TABLES, "ob_slot", "og_group", "df_state", "calendar_projection", "df_dirty", "fresh", "old_pair", "df_never"):
        for op in OPS:
            role = "seal"
            if table in ("calendar_projection", "df_never"):
                role = "offline"
            elif op == "INSERT" and table in ("df_dirty", "old_pair", "fresh"):
                role = "write"
            trigger(table, op, require(role), "BEFORE")
    for table, (kind, key) in WATCH.items():
        for op in OPS:
            if table in ("item_access_owners", "item_access_owner_revisions") and op != "INSERT":
                trigger(table, op, require("offline"), "BEFORE")
                continue
            body = require("write")
            if table == "coordination_items" and op == "INSERT":
                body += "INSERT INTO fresh VALUES(NEW.item_id);"
            if kind == "edge":
                if op != "INSERT":
                    body += """INSERT INTO old_pair VALUES(OLD.relation_id,
                        CASE WHEN OLD.relation_status='active' AND OLD.relation_type IN ('part_of','depends_on')
                        AND (OLD.metadata_json IS NULL OR OLD.metadata_json='{}') THEN OLD.source_item_id END,
                        OLD.target_item_id) ON CONFLICT DO NOTHING;"""
                if op != "DELETE":
                    body += "INSERT INTO old_pair VALUES(NEW.relation_id,NULL,NULL) ON CONFLICT DO NOTHING;"
            if op != "INSERT":
                body += mark(kind, "OLD." + key)
            if op != "DELETE":
                body += mark(kind, "NEW." + key)
            trigger(table, op, body)
    for op in OPS:
        # Assigning new anchors to details is covered above. No in-place updates.
        trigger("temporal_anchors", op, require("write" if op == "INSERT" else "offline"), "BEFORE")
        body = require("write")
        for r in ["OLD", "NEW"] if op == "UPDATE" else ["NEW" if op == "INSERT" else "OLD"]:
            body += mark("item", "(SELECT source_item_id FROM recurrence_sets WHERE recurrence_set_id=" + r + ".recurrence_set_id)")
        trigger("recurrence_revisions", op, body)


def install(db, *, existing=False, receipts=True, project=True):
    """Test-only exclusive cutover after projection_gate.backfill or fixture setup."""
    assert db.in_transaction and db.execute("PRAGMA foreign_keys").fetchone()[0]
    for ddl in DDL:
        db.execute(ddl)
    if not existing:
        for ddl in ib.DDL:
            db.execute(ddl)
        for part in rm.batches(db, True):
            ib.refresh(db, part, True)
    group.install(db)
    if receipts:
        receipt_indexes(db)
    db.execute(f"INSERT INTO df_state VALUES(1,{rm.EPOCH})")
    barriers(db)
    if project:
        return deep(db)
    # Cost-only fixture using the prior mixed-shape oracle, not the
    # restricted writer classifier (which cannot rebuild UTC windows).
    assert existing and ready(db)


class Hook:
    def __init__(self, db):
        self.db = db
        if db.in_transaction or not ready(db):
            raise Fault("not clean at attach")
        self.stamp = db.execute("SELECT " + STAMP).fetchone()[0]
        self.base = db._finalize_pending
        self.atomic = db.atomic_command
        self.writing = self.offline = False
        self.count = Counter()
        self.after = None
        db.execute("PRAGMA recursive_triggers=ON")
        db.create_function("df_writer_v1", 2, self.guard)
        # Preserve the ledger's own commit and savepoint authorizer when it
        # re-arms after every transaction. Do not rely on a one-off callback.
        self.prior_auth = db._authorize_commit
        db._authorize_commit = self.authorize
        db.set_authorizer(self.authorize)
        db._finalize_pending = self.flush
        db.atomic_command = self.admit

    @contextmanager
    def admit(self, *, write=True):
        # A long-lived writer cannot use its initial attach check as
        # admission to a later transaction. Never adopt another unit's dirt.
        with self.atomic(write=write):
            if not self.offline and (not ready(self.db) or self.db.execute("SELECT " + STAMP).fetchone()[0] != self.stamp):
                raise Fault("unpublished before command")
            yield

    def authorize(self, action, first, second, database, trigger):
        deny = sqlite3.SQLITE_DENY
        if action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_DELETE, sqlite3.SQLITE_UPDATE):
            if first.startswith("sqlite_") or not self.db.getconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER):
                return deny
            if first in ("df_dirty", "fresh", "old_pair") and action == sqlite3.SQLITE_INSERT and not trigger:
                return deny
        if action == sqlite3.SQLITE_PRAGMA and (first.lower() in ("optimize", "writable_schema") or second is not None):
            return deny
        if action in (sqlite3.SQLITE_ANALYZE, sqlite3.SQLITE_REINDEX, sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH):
            return deny
        return self.prior_auth(action, first, second, database, trigger)

    def guard(self, role, current):
        if self.offline:
            return 1
        if (
            current != self.stamp
            or not self.db.getconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_FKEY)
            or not self.db.getconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER)
        ):
            return 0
        if role == "write":
            return int(not self.writing)
        return int(role == "seal" and self.writing)

    @contextmanager
    def maintenance(self):
        # Fault injection and simulated exclusive cutover ONLY.
        assert not self.offline
        self.offline = True
        try:
            yield
        finally:
            self.offline = False

    def parts(self, kind):
        last = ""
        while rows := self.db.execute("SELECT id FROM df_dirty WHERE kind=? AND id>? ORDER BY id LIMIT 32", (kind, last)).fetchall():
            last = rows[-1][0]
            self.count[kind] += len(rows)
            yield [r[0] for r in rows]

    def publish_memberships(self):
        for part in self.parts("member"):
            group.refresh_members(self.db, part)
            for key in part:
                if group.expected_member(self.db, key) != {tuple(r) for r in self.db.execute(group.FIND, (key,))}:
                    raise Fault("membership drift")

    def flush(self):
        self.base()
        db = self.db
        if not db.in_transaction or self.offline:
            return
        if not self.guard("write", db.execute("SELECT " + STAMP).fetchone()[0]):
            raise Fault("stale handle")
        if ready(db):
            return
        if (db._command_transaction and not db._command_write) or not db.execute("SELECT 1 FROM df_dirty LIMIT 1").fetchone():
            raise Fault("not a writer's publication")
        prior, current = db.execute(f"SELECT ready,{rm.EPOCH} FROM df_state WHERE singleton=1").fetchone()
        if prior != current and not db.execute("SELECT 1 FROM df_dirty WHERE kind='epoch'").fetchone():
            raise Fault("publication epoch inconsistent")
        if current < prior or current == prior and db.execute("SELECT 1 FROM df_dirty WHERE kind IN ('member','grant') LIMIT 1").fetchone():
            raise Fault("missing access epoch")
        self.writing = True
        try:
            for part in self.parts("group"):
                for key in part:
                    previous = db.execute("SELECT active,adopted FROM og_group WHERE gid=?", (key,)).fetchone()
                    group.refresh_group(db, key)
                    now = db.execute("SELECT active,adopted FROM og_group WHERE gid=?", (key,)).fetchone()
                    if not group.group_ok(db, key) or (
                        prior == current and (previous and previous != now or now and now[1] and not previous)
                    ):
                        raise Fault("group drift or missing epoch")
            self.publish_memberships()
            for part in self.parts("grant"):
                ib.refresh(db, part, True)
                if not all(grant_ok(db, key) for key in part):
                    raise Fault("grant drift")
            for part in self.parts("item"):
                for key in part:
                    pg.item(db, key, check=True)
            for part in self.parts("edge"):
                for key in part:
                    pg.edge(db, key, check=True)
            if self.after:
                self.after()
            for table in ("df_dirty", "fresh", "old_pair"):
                db.execute("DELETE FROM " + table)
            db.execute(f"UPDATE df_state SET ready={rm.EPOCH}")
        finally:
            self.writing = False


def attach(db):
    return Hook(db)
