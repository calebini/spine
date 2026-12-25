"""SPINE-112 synthetic contention, replacement and cancellation. No service."""

import sqlite3
import tempfile
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from time import monotonic
from unittest.mock import patch

import cost_vdbe
from cost_gate import execute, ob, start, trial, work

from spine.web.read_contracts import read_error


def identity():
    with ob.fixture(5) as x, tempfile.TemporaryDirectory() as td:
        start(x)
        original = Path(x.path)
        clone = Path(td) / "other.sqlite"
        with closing(sqlite3.connect(clone)) as alt:
            x.db.backup(alt)
            with ob.tx(alt, True):
                alt.execute("UPDATE subjects SET display_name='Changed' WHERE subject_id='other'")
        link = Path(td) / "active"
        link.symlink_to(original)
        x.path = link
        x.calendar.pager.config = replace(x.calendar.pager.config, database=link)
        first, _, _ = execute(x, "identity/first")

        def move():
            link.unlink()
            link.symlink_to(clone)

        old, _, _ = execute(x, "identity/unguarded", race=move)
        assert old == first
        link.unlink()
        link.symlink_to(original)
        manifest = trial.setup.manifest

        def verify(db, expected):
            manifest(db, expected)
            if not link.samefile(original):
                raise read_error("admission_unavailable")

        with patch.object(trial.setup, "manifest", verify):
            execute(x, "identity/guard", race=move, expect="admission_unavailable")
        # No request-side copying. A fresh request to the changed target
        # must independently reject the old proof.
        execute(x, "identity/fresh", cursor=first["next_cursor"], expect="access_changed")
        x.path = original
        print("IDENTITY reused detached snapshot; second path check detects this swap, not ABA")


def contention():
    with ob.fixture(5, True) as x, tempfile.TemporaryDirectory() as td:
        work.seed(x, 2)
        start(x)
        page, _, _ = execute(x, "writer/clean")

        def uncommitted():
            x.db.execute("BEGIN IMMEDIATE")
            x.db.execute("UPDATE ledger_access_state SET access_epoch=access_epoch+1")

        other, _, _ = execute(x, "writer/pending", race=uncommitted)
        assert other == page and x.db.in_transaction
        x.db.rollback()
        # Separate lock test. Busy waits are not work counted by VM_STEP.
        assert x.db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
        path = Path(td) / "lock.sqlite"
        with closing(sqlite3.connect(path)) as writer:
            x.db.backup(writer)
            assert writer.execute("PRAGMA locking_mode=EXCLUSIVE").fetchone()[0] == "exclusive"
            writer.execute("BEGIN EXCLUSIVE")
            ticks = 0

            def count():
                nonlocal ticks
                ticks += 1
                return 0

            limit = min(30, x.calendar.pager.config.busy_milliseconds)
            t = monotonic()
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=limit / 1000)) as blocked:
                blocked.set_progress_handler(count, 1)
                try:
                    blocked.execute("BEGIN")
                    blocked.execute("SELECT count(*) FROM sqlite_schema").fetchone()
                except sqlite3.OperationalError as error:
                    assert error.sqlite_errorcode == sqlite3.SQLITE_BUSY
                else:
                    raise AssertionError("lock not held")
                blocked.rollback()
                assert not blocked.in_transaction
            print("LOCK standalone busy", limit, "ms; elapsed", round((monotonic() - t) * 1000, 1), "callbacks", ticks)
            writer.rollback()

        def drop():
            with x.db:
                x.db.execute("DROP INDEX calendar_bare_relation_endpoints_idx")

        execute(x, "manifest/missing", race=drop, expect="admission_unavailable")


def run():
    identity()
    contention()
    cost_vdbe.run()
