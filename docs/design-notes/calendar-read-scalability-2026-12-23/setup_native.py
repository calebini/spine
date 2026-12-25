"""Fixture-only cold SQLite VM meters, public C API. No handle or path from a client.

Compare local builds on *different* files (never open the same inode from
two SQLite libraries). STAT4 is not turned off, pruned or hidden in a file.
Native adapter restricted to the test pager's read-only statements and types.
"""

import _sqlite3
import ctypes as c
import os
import sqlite3
from contextlib import contextmanager

# Keep the native meter usable with just the linked standard library:
# native_cost imports the separate Flask/Calendar integration harness.
lib = c.CDLL(_sqlite3.__file__)
P, INT, S = c.c_void_p, c.c_int, c.c_char_p
Callback = c.CFUNCTYPE(INT, P)


def check(rc):
    if rc:
        raise RuntimeError(f"SQLite result {rc}")


class Library:
    def __init__(self, path):
        # Separate CDLL object so argtypes never change native_cost's bindings.
        self.lib = c.CDLL(path)

        def use(name, *args, result=INT):
            fn = getattr(self.lib, "sqlite3_" + name)
            fn.argtypes = args
            fn.restype = result
            setattr(self, name, fn)

        use("libversion", result=S)
        use("compileoption_used", S)
        use("open_v2", S, c.POINTER(P), INT, S)
        use("close", P)
        use("errmsg", P, result=S)
        use("db_readonly", P, S)
        use("get_autocommit", P)
        use("total_changes", P)
        use("db_config", P, INT)  # fixed part of variadic function
        use("progress_handler", P, INT, Callback, P, result=None)
        use("prepare_v2", P, S, INT, c.POINTER(P), c.POINTER(S))
        use("bind_parameter_count", P)
        use("bind_text", P, INT, S, INT, P)
        use("bind_int64", P, INT, c.c_int64)
        use("column_count", P)
        use("column_type", P, INT)
        use("column_name", P, INT, result=S)
        use("column_text", P, INT, result=S)
        use("column_int64", P, INT, result=c.c_int64)
        use("step", P)
        use("stmt_status", P, INT, INT)
        use("finalize", P)
        self.version = self.libversion().decode()
        self.stat4 = bool(self.compileoption_used(b"ENABLE_STAT4"))


def library(engine):
    api = Library(lib._name if engine == "stock" else "/usr/lib/libsqlite3.dylib")
    assert (api.version, api.stat4) == {"stock": ("3.53.2", True), "alt": ("3.51.0", False)}[engine]
    return api


class Row(tuple):
    def __new__(cls, data, names):
        r = super().__new__(cls, data)
        r.names = names
        return r

    def keys(self):
        return self.names

    def __getitem__(self, key):
        return super().__getitem__(self.names.index(key) if isinstance(key, str) else key)


class Rows(list):
    def fetchone(self):
        assert len(self) <= 1
        return self[0] if self else None

    def fetchall(self):
        return self


def pin(sql, args):
    """Shape changes only for the fixture's distinct, admitted IDs."""
    q = " ".join(sql.split())
    if q.startswith("SELECT a.account_id,"):
        head = q.partition(" FROM web_operators")[0]
        return (
            head
            + """ FROM ledger_access_state s
          CROSS JOIN login_accounts a INDEXED BY sqlite_autoindex_login_accounts_1
          CROSS JOIN web_operators w INDEXED BY sqlite_autoindex_web_operators_1
          CROSS JOIN account_subject_bindings b INDEXED BY account_subject_bindings_active_account
          CROSS JOIN subjects p INDEXED BY sqlite_autoindex_subjects_1
          WHERE s.singleton_id=1 AND a.account_id=? AND w.account_id=a.account_id
          AND b.account_id=a.account_id AND b.ledger_id=s.ledger_id AND p.subject_id=b.subject_id
          AND s.realm_id=a.realm_id AND w.eligible=1 AND a.status='active' AND b.status='active' AND p.status='active'"""
        )
    if q.startswith(
        (
            "SELECT i.item_id,i.item_type,i.status,i.current_version,v.title,",
            "SELECT * FROM temporal_anchors WHERE anchor_id IN",
            "SELECT a.item_id,a.owner_kind,coalesce",
        )
    ):
        assert 1 <= len(args) <= 100 and len(set(args)) == len(args)
        lead = "WITH drive(id) AS (VALUES " + ",".join(["(?)"] * len(args)) + ") "
        if "temporal_anchors" in q:
            return (
                lead + "SELECT t.* FROM drive d CROSS JOIN temporal_anchors t "
                "INDEXED BY sqlite_autoindex_temporal_anchors_1 WHERE t.anchor_id=d.id"
            )
        if "item_access_owners" in q:
            return (
                lead
                + q.partition(" WHERE ")[0].replace("FROM item_access_owners", "FROM drive d CROSS JOIN item_access_owners")
                + " WHERE a.item_id=d.id AND i.item_id=d.id"
            )
        # Same fixture-only recurrence guard as snapshot_window. Sort
        # input IDs before executing rather than materializing an SQL sort.
        assert sorted(args) == list(args)
        head = q.partition(" WHERE i.item_id IN")[0].replace(
            "FROM coordination_items i JOIN coordination_item_versions v",
            "FROM drive keys CROSS JOIN coordination_items i INDEXED BY sqlite_autoindex_coordination_items_1 "
            "CROSS JOIN coordination_item_versions v INDEXED BY sqlite_autoindex_coordination_item_versions_1",
        )
        for table, alias, idx in [
            ("event_details", "e", "sqlite_autoindex_event_details_1"),
            ("task_details", "t", "sqlite_autoindex_task_details_1"),
            ("relative_temporal_bindings", "b", "relative_temporal_bindings_active_target_unique"),
        ]:
            head = head.replace(f"LEFT JOIN {table} {alias} ON", f"LEFT JOIN {table} {alias} INDEXED BY {idx} ON")
        return lead + head + " WHERE i.item_id=keys.id AND i.item_type IN ('event','task') AND i.status='active'"
    if q.startswith("WITH requested(item_id, version)"):
        # A correlated rowid IN can scan the outer role table under
        # tiny-table stats. Give each admitted version its own sentinel.
        assert len(args) % 2 == 1 and args[-1] == 101 and len(args) <= 201
        return " UNION ALL ".join(
            "SELECT * FROM (SELECT item_id,version,item_subject_role_id,subject_id,role,status,created_at_utc "
            "FROM item_subject_roles INDEXED BY sqlite_autoindex_item_subject_roles_2 "
            f"WHERE item_id=?{i} AND version=?{i + 1} LIMIT ?{len(args)})"
            for i in range(1, len(args), 2)
        )
    return sql


class Reader:
    def __init__(self, api, path, budget):
        self.api, self.db, self.budget = api, P(), budget
        self.ticks = self.tail = self.phase = 0
        self.log = []
        self.setup = 0
        self.core_stop = False
        self.released = True
        self.fn = Callback(self._count)
        check(api.open_v2(os.fsencode(path), c.byref(self.db), 1, None))  # SQLITE_OPEN_READONLY
        assert api.db_readonly(self.db, b"main") == 1
        self.set_progress_handler(budget.progress, 1)
        flag = INT()
        check(api.db_config(self.db, 1007, INT(1), c.byref(flag)))  # ENABLE_QPSG
        assert flag.value == 1
        self.current_setup = True

    def _count(self, _):
        self.ticks += 1
        if self.core_stop or self.budget.interrupted:
            self.tail += 1  # never interrupt rollback
            return 0
        if self.current_setup:
            self.setup += 1
        rc = self.handler()
        if rc and self.budget.phase == "core":
            # The surrounding optional context resets its own interrupt
            # flag. A nested mandatory lookup must still stop the request.
            self.core_stop = True
        return rc

    def set_progress_handler(self, fn, n):
        assert (n == 1) if fn else (not n)
        self.handler = fn or self.budget.progress
        self.api.progress_handler(self.db, 1, self.fn, None)

    @property
    def in_transaction(self):
        return not self.api.get_autocommit(self.db)

    @property
    def total_changes(self):
        return self.api.total_changes(self.db)

    def close(self):
        if self.in_transaction:
            assert self.core_stop or self.budget.interrupted
            self.execute("ROLLBACK")
        assert not self.in_transaction
        self.released = True

    def finish(self):
        check(self.api.close(self.db))
        self.fn = None
        assert self.ticks == sum(self.budget.steps.values()) + self.tail

    @contextmanager
    def atomic_command(self, *, write):
        assert not write and not self.in_transaction
        self.execute("BEGIN")
        try:
            yield
            self.execute("COMMIT")
        finally:
            if self.in_transaction:
                self.execute("ROLLBACK")

    def execute(self, sql, args=()):
        assert not self.core_stop or sql == "ROLLBACK"
        sql = pin(sql, args)
        a, stmt = self.api, P()
        start = self.ticks

        def ok(rc):
            if rc == 9:
                raise sqlite3.OperationalError("interrupted")
            if rc:
                raise AssertionError((rc, a.errmsg(self.db), sql))

        tail = S()
        # sqlite3_prepare_v2 returns a tail pointing INTO the input buffer.
        # Keep the bytes alive while checking that it was fully consumed.
        encoded = sql.encode()
        # Opt-in lab only: a pair of fixed programs scoped to one directory
        # pass. Always step anew, count each execution and rebind all args.
        programs = getattr(self, "pair_programs", {})
        reuse = sql in programs
        if reuse and programs[sql]:
            stmt, rc = programs[sql], 0
        else:
            rc = a.prepare_v2(self.db, encoded, -1, c.byref(stmt), c.byref(tail))
            if reuse and not rc:
                programs[sql] = stmt
        prepared = self.ticks - start
        if rc:
            assert not stmt
            self.log.append((self.phase, self.budget.phase, prepared, prepared, 0, 0, 0, 0, sql, tuple(args)))
            ok(rc)
        rows = Rows()
        try:
            # Opt-in negative-control companion: prepare can return success
            # even after a nested schema load signals interruption.
            if getattr(self, "stop_before_step", False) and (self.core_stop or self.budget.interrupted) and sql != "ROLLBACK":
                raise sqlite3.OperationalError("interrupted during prepare")
            assert not tail.value, "unexpected trailing SQL"
            assert len(args) == a.bind_parameter_count(stmt), (len(args), a.bind_parameter_count(stmt))
            for i, v in enumerate(args, 1):
                if isinstance(v, int):
                    ok(a.bind_int64(stmt, i, v))
                else:
                    assert isinstance(v, str), (sql, v)
                    ok(a.bind_text(stmt, i, v.encode(), -1, P(-1)))
            names = tuple(a.column_name(stmt, i).decode() for i in range(a.column_count(stmt)))
            while (rc := a.step(stmt)) == 100:
                values = []
                for i in range(len(names)):
                    kind = a.column_type(stmt, i)
                    assert kind in (1, 3, 5), (sql, i, kind)
                    values.append(None if kind == 5 else a.column_text(stmt, i).decode() if kind == 3 else a.column_int64(stmt, i))
                rows.append(Row(values, names))
                if getattr(self, "stop_on_future", None) == sql and values[0] > args[2]:
                    # Ordered pair pilot: consume just the first future date.
                    # The existing finally still resets/clears or finalizes.
                    return rows
            ok(0 if rc == 101 else rc)
            return rows
        finally:
            scan, vm, replan = (a.stmt_status(stmt, i, int(reuse)) for i in (1, 4, 5))
            if reuse:
                rc = self.reset_pair(stmt)
                check(self.clear_pair(stmt))
            else:
                rc = a.finalize(stmt)
            assert rc in (0, 9), rc
            total = self.ticks - start
            self.log.append((self.phase, self.budget.phase, prepared, total, vm, replan, scan, len(rows), sql, tuple(args)))
