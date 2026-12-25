"""SPINE-112 offline catalog controls. No inputs; only synthetic schema-25 WALs.

No reader certification or runtime code. The exclusive maintenance lease below
is a *model*, not a lock or a defense against uncooperative filesystem access.
This script's separately scoped non-STAT4 fixture generator uses local system
Python only on a newly built disposable file. Never apply it to a real ledger.
"""

import hashlib
import re
import sqlite3
import subprocess
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

from spine.core import SpineValidationError
from spine.ledger import connect, initialize_schema, preflight

CAT = "SELECT type,name,tbl_name,sql FROM main.sqlite_schema"
STATS = ("table", "sqlite_stat1", "sqlite_stat1", "CREATE TABLE sqlite_stat1(tbl,idx,stat)")
MAX_INT = (1 << 63) - 1


class Refuse(Exception):
    pass


@contextmanager
def refused(code):
    try:
        yield
    except Refuse as exc:
        assert str(exc) == code, (str(exc), code)
    else:
        raise AssertionError(f"accepted {code}")


def catalog(db, temp=False):
    return {tuple(r) for r in db.execute(CAT.replace("main.", "temp.") if temp else CAT)}


def baseline():
    """Only independent clean bootstrap can supply parents, autos and stat keys."""
    with closing(connect()) as db:
        initialize_schema(db)
        preflight.verify_runtime_schema(db)
        main = catalog(db)
        autos = {(t, n, p, q) for t, n, p, q in main if q is None}
        assert all(t == "index" and n.startswith("sqlite_autoindex_") for t, n, p, q in autos)
        assert {(t, n, hashlib.sha256(q.encode()).hexdigest()) for t, n, p, q in main - autos} == {
            (i.object_type, i.name, i.definition_sha256) for i in preflight.expected_schema_objects()
        }
        # Actual schema 25 is all rowid tables. A WITHOUT ROWID PK would
        # consume the table's slot keyed by its name instead of null.
        assert not db.execute("SELECT 1 FROM pragma_table_list WHERE schema='main' AND wr").fetchone()
        sizes = {}
        for t, n, p, _ in main:
            if t == "table":
                sizes[n, None] = 1
            if t == "index":
                sizes[p, n] = 1 + db.execute("SELECT count(*) FROM pragma_index_info(?)", (n,)).fetchone()[0]
        temp = catalog(db, True)
        print(
            "schema25 required/auto/temp; maximum main rows/stat1 keys/value bytes",
            len(main - autos),
            len(autos),
            len(temp),
            len(main) + 1,
            len(sizes),
            20 * max(sizes.values()) - 1,
        )
        return main, temp, sizes


def check_stats(db, sizes):
    # Candidate profile for ordinary complete ANALYZE only; neither
    # authenticity of counts nor selection of an optimizer plan follows.
    seen = set()
    for table, index, value in db.execute("SELECT tbl,idx,stat FROM main.sqlite_stat1 LIMIT ?", (len(sizes) + 1,)):
        key = table, index
        if key not in sizes or key in seen:
            raise Refuse("stat-key")
        seen.add(key)
        count = sizes[key]
        if not isinstance(value, str) or len(value) > count * 20 - 1:
            raise Refuse("stat-size")
        words = value.split(" ")
        if len(words) != count or any(not re.fullmatch(r"0|[1-9][0-9]{0,18}", w) for w in words):
            raise Refuse("stat-syntax")
        values = list(map(int, words))
        if values[0] > MAX_INT or values != sorted(values, reverse=True):
            raise Refuse("stat-range")
    return len(seen)


def qualify(db, ref, *, writer=False):
    # Offline only, under exclusive control. Not a way to avoid cold setup:
    # even sqlite_schema preparation could load arbitrary stats on import.
    main, temp, sizes = ref
    if catalog(db, True) != (temp if writer else set()):
        raise Refuse("connection")
    found = catalog(db)
    if main != found - {STATS}:
        raise Refuse("inventory")
    if len(found) != db.execute("SELECT count(*) FROM main.sqlite_schema").fetchone()[0]:
        raise Refuse("duplicates")
    if db.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
        raise Refuse("journal")
    preflight.verify_runtime_schema(db)
    return check_stats(db, sizes) if STATS in found else 0


@contextmanager
def offline(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        yield db


def fingerprint(path):
    s = path.lstat()
    return path, s.st_dev, s.st_ino


class Lease:
    """One trusted directory, single process, no concurrent replacements."""

    def __init__(self):
        self.generation = self.opens = 0
        self.ticket = None

    def drain(self):
        self.generation += 1
        self.ticket = None

    def publish(self, path, ref):
        self.drain()
        key = fingerprint(path)
        with offline(path) as db:
            stats = qualify(db, ref)
        assert key == fingerprint(path)
        self.ticket = key, self.generation
        return self.ticket, stats

    def check(self, path, ticket):
        if self.ticket is None or self.ticket != ticket or ticket[0] != fingerprint(path):
            raise Refuse("not-ready")

    def request(self, path, ticket, ref):
        self.check(path, ticket)  # before sqlite3_open and first prepare
        self.opens += 1
        with offline(path) as db:
            self.check(path, ticket)
            qualify(db, ref)  # diagnostic only, AFTER the possibly expensive open


def authorizer(action, a, _b, schema, _source):
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_TRANSACTION):
        return sqlite3.SQLITE_OK
    if action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_DELETE, sqlite3.SQLITE_UPDATE) and schema == "main" and not a.startswith("sqlite_"):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def writers(path):
    denied = (
        "CREATE TABLE ext(x)",
        "CREATE INDEX ext ON ledger_schema(applied_at_utc)",
        "CREATE VIEW ext AS SELECT 1",
        "CREATE TRIGGER ext AFTER DELETE ON subjects BEGIN SELECT 1; END",
        "CREATE TEMP TABLE subjects(x)",
        "DELETE FROM sqlite_stat1",
        "ANALYZE",
        "PRAGMA optimize",
        "PRAGMA writable_schema=ON",
        "ATTACH ':memory:' AS other",
    )
    for _ in range(2):
        with closing(sqlite3.connect(path, cached_statements=0)) as db:
            db.set_authorizer(authorizer)
            db.execute("UPDATE subjects SET display_name=display_name WHERE 0")
            for sql in denied:
                try:
                    db.execute(sql)
                except sqlite3.DatabaseError as exc:
                    assert exc.sqlite_errorcode == sqlite3.SQLITE_AUTH, (sql, exc)
                else:
                    raise AssertionError(sql)
            db.rollback()
    print("sample connection policy: two handles denied", len(denied), "each; allowed zero-row canonical UPDATE")


def imports(path, ref):
    tests = {
        "stat-key": [
            "INSERT INTO sqlite_stat1 SELECT * FROM sqlite_stat1 LIMIT 1",
            "INSERT INTO sqlite_stat1 VALUES('unknown',NULL,'10')",
            "INSERT INTO sqlite_stat1 VALUES('ledger_schema','subjects_owner_scope_list_idx','1 1')",
        ],
        "stat-size": ["UPDATE sqlite_stat1 SET stat=printf('%02000d',1) WHERE tbl='ledger_schema'"],
        "stat-syntax": ["UPDATE sqlite_stat1 SET stat='1 1' WHERE tbl='ledger_schema'"],
        "stat-range": ["UPDATE sqlite_stat1 SET stat='9223372036854775808' WHERE tbl='ledger_schema'"],
    }
    with closing(connect(path)) as db:
        for code, statements in tests.items():
            for sql in statements:
                with refused(code), db:
                    assert db.execute(sql).rowcount
                    preflight.verify_runtime_schema(db)
                    qualify(db, ref, writer=True)
        for sql in (
            "CREATE TABLE extension(x UNIQUE)",
            "CREATE VIEW extension AS SELECT 1",
            "CREATE TRIGGER extension AFTER INSERT ON subjects BEGIN SELECT 1; END",
            "CREATE INDEX extension ON ledger_schema(applied_at_utc)",
        ):
            with refused("inventory"), db:
                db.execute("BEGIN")
                db.execute(sql)
                preflight.verify_runtime_schema(db)
                qualify(db, ref, writer=True)
        # A noncanonical SQLite-owned object can outlive an extension.
        with refused("inventory"), db:
            db.execute("BEGIN")
            db.execute("CREATE TABLE old_extension(n INTEGER PRIMARY KEY AUTOINCREMENT)")
            db.execute("DROP TABLE old_extension")
            assert db.execute("SELECT 1 FROM sqlite_schema WHERE name='sqlite_sequence'").fetchone()
            preflight.verify_runtime_schema(db)
            qualify(db, ref, writer=True)
        print("orphaned sqlite_sequence after extension removal: old accepts; candidate refuses")
        with refused("connection"), db:
            db.execute("BEGIN")
            db.execute("CREATE TEMP TABLE subjects(x)")
            assert catalog(db) == ref[0] | {STATS}
            qualify(db, ref, writer=True)
        for changed in (False, True):
            with refused("inventory"), db:
                db.execute("BEGIN")
                db.execute("DROP INDEX work_instances_eligible_due_idx")
                if changed:
                    db.execute("CREATE INDEX work_instances_eligible_due_idx ON work_instances(work_instance_id)")
                try:
                    preflight.verify_runtime_schema(db)
                except SpineValidationError:
                    pass
                else:
                    raise AssertionError("current required-object drift should fail")
                qualify(db, ref, writer=True)
        assert qualify(db, ref, writer=True)
        print("imports: current accepts four extra kinds and six stat faults; both reject missing and changed index; TEMP shadow refused")


def main():
    assert __debug__
    ref = baseline()
    with closing(sqlite3.connect(":memory:")) as inspector:
        stat4 = inspector.execute("SELECT sqlite_compileoption_used('ENABLE_STAT4')").fetchone()[0]
        print("local inspector SQLite/STAT4", sqlite3.sqlite_version, stat4)
    with tempfile.TemporaryDirectory() as root:
        path, spare = (Path(root) / name for name in ("active", "replacement"))
        for target in (path, spare):
            with closing(connect(target)) as db:
                initialize_schema(db)
                assert qualify(db, ref, writer=True) == 0
        gate = Lease()
        with refused("not-ready"):
            gate.request(path, None, ref)
        ticket, rows = gate.publish(path, ref)
        assert not rows
        gate.request(path, ticket, ref)
        gate.drain()
        with refused("not-ready"):
            gate.request(path, ticket, ref)
        assert gate.opens == 1
        # Ordinary non-STAT4 generator, not replacing the inspector's library.
        subprocess.run(
            [
                "/usr/bin/python3",
                "-I",
                "-B",
                "-c",
                """
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
assert not db.execute("SELECT sqlite_compileoption_used('ENABLE_STAT4')").fetchone()[0]
db.execute('ANALYZE')
db.close()
print('local ANALYZE proxy SQLite/STAT4', sqlite3.sqlite_version, 0)
""",
                str(path),
            ],
            check=True,
        )
        imports(path, ref)
        writers(path)
        fresh, rows = gate.publish(path, ref)
        assert rows > 0
        gate.request(path, fresh, ref)
        with refused("not-ready"):
            gate.request(path, ticket, ref)
        print("pre-open gate: clean +", rows, "stat1 rows admitted; missing/drained/stale ticket refused")
        # Deliberately break exclusive custody on a disposable DB. Identity
        # alone does NOT prove the schema is unchanged. Check offline only.
        with closing(sqlite3.connect(path)) as bypass:
            bypass.execute("CREATE VIEW extension AS SELECT 1")
        gate.check(path, fresh)
        with refused("inventory"):
            gate.publish(path, ref)
        with refused("not-ready"):
            gate.request(path, fresh, ref)
        with offline(path) as db:
            assert db.execute("SELECT 1 FROM sqlite_schema WHERE name='extension'").fetchone()
        assert gate.opens == 2
        print("outside writer: same-inode view escaped identity; offline review withheld readiness, preserved object")
        # Test pathname replacement only between drained synthetic files;
        # never swap files while WAL/SHM sidecars exist.
        spare_ticket, _ = gate.publish(spare, ref)
        for p in (path, spare):
            with closing(sqlite3.connect(p)) as db:
                # Last writable close cleans sidecars from the read-only open.
                assert db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone() == (0, 0, 0)
            assert all(not Path(str(p) + suffix).exists() for suffix in ("-wal", "-shm"))
        assert fingerprint(path)[1:] != fingerprint(spare)[1:]
        spare.rename(Path(root) / "retained")
        path.rename(spare)
        with refused("not-ready"):
            gate.request(spare, spare_ticket, ref)
        assert gate.opens == 2
        print("detached generation: replacement refused before SQLite open; not an ABA/concurrent-open proof")
        if stat4:
            path = Path(root) / "retained"
            with closing(connect(path)) as db:
                db.execute("ANALYZE")
                preflight.verify_runtime_schema(db)
                assert db.execute("SELECT 1 FROM sqlite_schema WHERE name='sqlite_stat4'").fetchone()
            with refused("inventory"):
                gate.publish(path, ref)
            print("local STAT4 catalog not admitted as stat1-only")


if __name__ == "__main__":
    main()
