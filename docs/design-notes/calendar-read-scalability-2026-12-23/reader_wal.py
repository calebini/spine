"""SPINE-112 disposable WAL fixtures + linked Python reader parity check.

No path input. Never open one file through different libraries concurrently.
Preparation of synthetic images and oracle work are outside each request.
"""

import contextlib
import ctypes as c
import os
import platform
import sqlite3
import sys
import tempfile
from pathlib import Path

import setup_native as native
from setup_native import INT, P, S, check


def raw(api, db, sql):
    """Fixture writer or inventory only. All measured reads go through Reader."""
    stmt = P()
    check(api.prepare_v2(db, sql.encode(), -1, c.byref(stmt), None))
    result = []
    try:
        while (rc := api.step(stmt)) == 100:
            result.append(api.column_text(stmt, 0).decode())
        assert rc == 101, rc
        return result
    finally:
        check(api.finalize(stmt))


@contextlib.contextmanager
def image(x, api):
    assert x.db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "reader.sqlite"
        with contextlib.closing(sqlite3.connect(path)) as copy:
            x.db.backup(copy)
        # Keep a normal idle writer open. Commit a synthetic marker to the WAL
        # so a read-only immutable/no-WAL shortcut would observe the wrong file.
        writer = P()
        check(api.open_v2(os.fsencode(path), c.byref(writer), 2, None))
        try:
            assert raw(api, writer, "PRAGMA journal_mode") == ["wal"]
            assert raw(api, writer, "PRAGMA user_version") == ["0"]
            raw(api, writer, "PRAGMA user_version=112")
            assert Path(str(path) + "-wal").stat().st_size > 32 and Path(str(path) + "-shm").is_file()
            assert api.get_autocommit(writer)
            yield path, writer
        finally:
            check(api.close(writer))


class Native(native.Reader):
    def __init__(self, api, path, budget):
        super().__init__(api, path, budget)
        value = INT()
        check(api.db_config(self.db, 1007, INT(-1), c.byref(value)))
        assert value.value == 1

    def execute(self, sql, args=()):
        if sql == "PRAGMA foreign_keys=ON":
            assert super().execute("PRAGMA user_version")[0][0] == 112
        return super().execute(sql, args)


class Python(native.Reader):
    """Same SQL via supported stdlib, no opaque connection internals.

    Progress callbacks only; no stmt_status access. Never infer VM_STEP from
    callbacks. Disable statement cache to compare the cold native program.
    """

    def __init__(self, api, path, budget, *, factory=None):
        if factory is None:
            from spine.ledger.transactions import LedgerConnection

            factory = LedgerConnection
        assert api.version == sqlite3.sqlite_version
        self.api, self.budget = api, budget
        self.db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, cached_statements=0, factory=factory)
        self.db.row_factory = sqlite3.Row
        self.ticks = self.tail = self.phase = self.setup = 0
        self.log = []
        self.core_stop = False
        self.current_setup = self.released = True
        self.set_progress_handler(budget.progress, 1)
        self.db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_QPSG, True)
        assert self.db.getconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_QPSG)

    def set_progress_handler(self, fn, n):
        assert (n == 1) if fn else (not n)
        self.handler = fn or self.budget.progress
        self.db.set_progress_handler(lambda: self._count(None), 1)

    @property
    def in_transaction(self):
        return self.db.in_transaction

    @property
    def total_changes(self):
        return self.db.total_changes

    def execute(self, sql, args=()):
        assert not self.core_stop or sql == "ROLLBACK"
        if sql == "PRAGMA foreign_keys=ON":
            assert self.execute("PRAGMA user_version")[0][0] == 112
        sql = native.pin(sql, args)
        start = self.ticks
        rows = native.Rows()
        try:
            rows.extend(self.db.execute(sql, args))
            return rows
        finally:
            self.log.append((self.phase, self.budget.phase, None, self.ticks - start, None, None, None, len(rows), sql, tuple(args)))

    def finish(self):
        self.db.close()
        assert self.ticks == sum(self.budget.steps.values()) + self.tail


def engine(name):
    if name == "linked":
        return native.Library(native.lib._name)
    return native.library(name)


def fingerprint(names=("stock", "alt")):
    import option_b as ob

    print(platform.system(), platform.machine(), sys.version.splitlines()[0])
    print("Python sqlite3", sqlite3.sqlite_version, "QPSG", getattr(sqlite3, "SQLITE_DBCONFIG_ENABLE_QPSG", None))
    with ob.fixture(3) as x:
        for name in names:
            api = engine(name)
            with image(x, api) as (path, keeper):
                print(name, raw(api, keeper, "SELECT sqlite_source_id()")[0])
                print(" ".join(sorted(raw(api, keeper, "PRAGMA compile_options"))))
                probe = P()
                check(api.open_v2(os.fsencode(path), c.byref(probe), 1, None))
                try:
                    flag = INT()
                    check(api.db_config(probe, 1007, INT(1), c.byref(flag)))
                    assert api.db_readonly(probe, b"main") == flag.value == 1
                    print("ro QPSG", flag.value, *raw(api, probe, "PRAGMA journal_mode"), "marker", *raw(api, probe, "PRAGMA user_version"))
                    api.lib.sqlite3_sourceid.restype = S
                    assert api.lib.sqlite3_sourceid().decode() == raw(api, probe, "SELECT sqlite_source_id()")[0]
                finally:
                    check(api.close(probe))


if __name__ == "__main__":
    fingerprint(("linked",) if sys.argv[1:] == ["linked"] else ("stock", "alt"))
