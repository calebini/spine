"""SPINE-112 disposable SQLite mechanics, NOT a Calendar service or an identity guard.

Run from the root: .venv/bin/python -B docs/design-notes/calendar-read-scalability-2026-12-23/connection_controls.py
Only synthetic temporary files; the clock and credential changes are controlled.
"""

import platform
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


def rows(db, sql, *args):
    with closing(db.execute(sql, args)) as cursor:
        return cursor.fetchall()


@contextmanager
def reader(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, isolation_level=None, cached_statements=0, timeout=0)
    try:
        rows(db, "PRAGMA foreign_keys=ON")
        rows(db, "PRAGMA query_only=ON")
        assert rows(db, "PRAGMA foreign_keys") == rows(db, "PRAGMA query_only") == [(1,)]
        yield db
    finally:
        db.set_progress_handler(None, 0)
        db.rollback()
        assert not db.in_transaction and db.total_changes == 0
        db.close()
        try:
            db.cursor()
        except sqlite3.ProgrammingError:
            pass
        else:
            raise AssertionError("Reader still open")


def snapshot(db, now=9):
    assert not db.in_transaction
    rows(db, "BEGIN")
    (facts,) = rows(db, "SELECT ledger,incarnation,epoch,version,allowed AND ? < expiry FROM state", now)
    rows(db, "COMMIT")
    assert not db.in_transaction
    return facts


def changes(path, writer):
    with reader(path) as db:
        initial = snapshot(db)
        assert initial == snapshot(db) == ("test", "same", 1, 1, 1)
    with reader(path) as db:
        assert snapshot(db) == initial
        assert snapshot(db, 10) == (*initial[:4], 0)  # expiry without a write
    with reader(path) as db:
        assert snapshot(db) == initial
        rows(writer, "UPDATE state SET version=2")
        assert snapshot(db) == ("test", "same", 1, 2, 1)
    with reader(path) as db:
        assert snapshot(db)[4] == 1
        rows(writer, "UPDATE state SET allowed=0, epoch=epoch+1")
        assert snapshot(db) == ("test", "same", 2, 2, 0)
    rows(writer, "UPDATE state SET allowed=1, epoch=epoch+1")


def dangling_cursor(path, writer, journal):
    """Negative control: COMMIT and in_transaction == False do not imply an idle reader."""
    with reader(path) as db:
        rows(db, "BEGIN")
        with closing(db.execute("SELECT allowed FROM state CROSS JOIN (VALUES (1),(2),(3))")) as cursor:
            assert cursor.fetchone() == (1,)
            rows(db, "COMMIT")
            assert not db.in_transaction
            try:
                rows(writer, "UPDATE state SET allowed=0, epoch=epoch+1")
            except sqlite3.OperationalError as exc:
                assert journal == "delete" and exc.sqlite_errorcode == sqlite3.SQLITE_BUSY
                print("delete unfinished cursor: writer blocked despite idle flag")
            else:
                assert journal == "wal" and rows(writer, "SELECT allowed FROM state") == [(0,)]
                assert snapshot(db)[4] == 1
                print("wal unfinished cursor: fresh BEGIN still saw revoked permission despite idle flag")
        if journal == "delete":
            rows(writer, "UPDATE state SET allowed=0, epoch=epoch+1")
        assert snapshot(db)[4] == 0
    rows(writer, "UPDATE state SET allowed=1, epoch=epoch+1")


def interrupted(path, writer, journal):
    with reader(path) as db:
        assert snapshot(db)[4] == 1
        rows(db, "BEGIN")
        rows(db, "SELECT * FROM state")
        db.set_progress_handler(lambda: 1, 1)
        try:
            rows(db, "SELECT epoch FROM state")
        except sqlite3.OperationalError as exc:
            assert exc.sqlite_errorcode == sqlite3.SQLITE_INTERRUPT
        else:
            raise AssertionError("Expected SQLite interrupt")
    if journal == "wal":
        assert rows(writer, "PRAGMA wal_checkpoint(TRUNCATE)") == [(0, 0, 0)]
    with reader(path) as db:
        before = snapshot(db)
        rows(writer, "BEGIN EXCLUSIVE")
        try:
            rows(writer, "UPDATE state SET allowed=0, epoch=epoch+1")
            try:
                observed = snapshot(db)
            except sqlite3.OperationalError as exc:
                assert journal == "delete" and exc.sqlite_errorcode == sqlite3.SQLITE_BUSY
            else:
                assert journal == "wal" and observed == before  # uncommitted writer is invisible
        finally:
            rows(writer, "ROLLBACK")
    assert rows(writer, "SELECT allowed FROM state") == [(1,)]


def replacement(path, writer):
    """Retarget an isolated symlink, never replace an open SQLite file underneath its sidecars."""
    clone = path.with_name("clone.db")
    with closing(sqlite3.connect(clone, isolation_level=None)) as copy:
        writer.backup(copy)
        rows(copy, "UPDATE state SET allowed=0, epoch=epoch+1")
    link = path.with_name("configured.db")
    link.symlink_to(path)
    original = link.stat()
    with reader(link) as db:
        before = snapshot(db)
        link.unlink()
        link.symlink_to(clone)
        assert (link.stat().st_dev, link.stat().st_ino) != (original.st_dev, original.st_ino)
        assert snapshot(db) == before  # old connection still permits release by IDs alone
        with reader(link) as check:
            actual = snapshot(check)
            assert before[:2] == actual[:2] and before[4] == 1 and actual[4] == 0
    # ABA around open: even two equal path stats alone are not proof of handle identity.
    expected = link.stat()
    link.unlink()
    link.symlink_to(path)
    with reader(link) as detached:
        link.unlink()
        link.symlink_to(clone)
        assert (link.stat().st_dev, link.stat().st_ino) == (expected.st_dev, expected.st_ino)
        assert snapshot(detached) == snapshot(detached) == before != actual


def exercise(journal):
    with TemporaryDirectory() as directory:
        path = Path(directory).resolve() / "synthetic.db"
        with closing(sqlite3.connect(path, isolation_level=None, timeout=0)) as writer:
            assert rows(writer, f"PRAGMA journal_mode={journal}") == [(journal,)]
            rows(writer, "CREATE TABLE state(ledger,incarnation,epoch,version,allowed,expiry)")
            rows(writer, "INSERT INTO state VALUES ('test','same',1,1,1,10)")
            changes(path, writer)
            dangling_cursor(path, writer, journal)
            interrupted(path, writer, journal)
            replacement(path, writer)
            print(journal, "unchanged/edit/revocation/expiry: OK; interrupt/lock/cleanup: OK; same-ID retarget and ABA: stale reader")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    print(platform.python_version(), sqlite3.sqlite_version)
    for mode in ("wal", "delete"):
        exercise(mode)
