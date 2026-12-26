"""Offline SPINE-114 migration registry. Never selected by public migration or startup."""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Callable
from functools import partial
from importlib import resources
from typing import TYPE_CHECKING

from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json
from spine.core.request_values import require_utc_z
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.preflight import current_schema_version, expected_schema_objects, verify_runtime_schema
from spine.ledger.rendering_migration import statements
from spine.ledger.transactions import LedgerConnection

if TYPE_CHECKING:
    from spine.ledger.migrate import MigrationResult

# A private qualification number, not a reservation on main.
TRAVEL_CANDIDATE = 28
_PARENT = "476f0d40e4ec5afd4501e4fa89bd7c2779727a08ff7e7bc2bf9e746252053c2e"
_DDL = "7943679581cfc274526227d90923f4c97db7fc0c16e112a609eac4241911bea2"
_MESSAGES = "trusted_agent_timezone_messages"
_REBUILD = ("access_grants", "access_grant_operations", "subject_timezone_audit", _MESSAGES)
type Checkpoint = Callable[[str], None]


def _require(ok: bool, reason: str) -> None:
    if not ok:
        raise SpineValidationError("ledger_migration_travel", reason)


def catalog_digest(db: sqlite3.Connection) -> str:
    rows = db.execute("SELECT type,name,tbl_name,sql FROM main.sqlite_schema WHERE name NOT GLOB 'sqlite_*' ORDER BY type,name")
    return hash_canonical_json([list(row) for row in rows])


def verify_chain(db: sqlite3.Connection, version: int) -> None:
    history = db.execute("SELECT schema_version FROM main.ledger_schema WHERE schema_version>=24 ORDER BY schema_version")
    _require([r[0] for r in history] == list(range(24, version + 1)), "incomplete migration chain")
    names = {row[0] for row in db.execute("SELECT name FROM main.sqlite_schema WHERE name NOT GLOB 'sqlite_*'")}
    _require(names == {obj.name for obj in expected_schema_objects(version=version)}, "unexpected migration dependencies")


def _resources() -> list[str]:
    script = resources.files("spine.ledger").joinpath("trusted_agent_travel.candidate.sql").read_bytes()
    _require(hashlib.sha256(script).hexdigest() == _DDL, "unexpected packaged travel DDL")
    return statements(script.decode("utf-8"))


def _rebuild(db: LedgerConnection, ddl: list[str], checkpoint: Checkpoint) -> int:
    # Preserve the old rowids, original object names and order of attached
    # objects. Do not fire new authorization triggers on historical inserts.
    attached = db.execute(
        """SELECT name,sql FROM main.sqlite_schema WHERE tbl_name IN (?,?,?,?)
           AND type IN ('trigger','index') AND sql IS NOT NULL ORDER BY rowid""",
        _REBUILD,
    ).fetchall()

    def write(sql: str) -> int:
        cursor = db.execute(sql)
        checkpoint("write:" + " ".join(sql.split()[:3]))
        return cursor.rowcount

    write("DROP TRIGGER main.trusted_agent_timezone_claims")
    columns = {}
    for table in _REBUILD:
        names = [row[1] for row in db.execute(f"PRAGMA main.table_info({table})")]
        columns[table] = ",".join(([] if table == _MESSAGES else ["rowid"]) + names)
        write(f"CREATE TEMP TABLE old_{table} AS SELECT {columns[table]} FROM main.{table}")
    for table in reversed(_REBUILD):
        write(f"DROP TABLE main.{table}")
    for sql in ddl:
        if sql.startswith("CREATE TABLE "):
            write(sql)

    copied = 0
    for table, projection in columns.items():
        # Include every key in the comparison. The only backfill is the
        # scheduling claim; both new travel markers default to NULL.
        target = projection + (",schedule_receipt_id" if table == _MESSAGES else "")
        source = projection + (",command_receipt_id" if table == _MESSAGES else "")
        old = f"SELECT {source} FROM temp.old_{table}"
        new = f"SELECT {target} FROM main.{table}"
        copied += write(f"INSERT INTO main.{table}({target}) {old}")
        for first, second in ((old, new), (new, old)):
            _require(db.execute(f"{first} EXCEPT {second} LIMIT 1").fetchone() is None, "travel migration row drift")
        write(f"DROP TABLE temp.old_{table}")
    checkpoint("parity")
    for name, sql in attached:
        if name != "trusted_agent_timezone_messages_insert":
            write(sql)
    for sql in ddl:
        if sql.startswith("CREATE TRIGGER "):
            write(sql)
    return copied


def _idle(db: LedgerConnection) -> None:
    _require(isinstance(db, LedgerConnection) and not db.in_transaction, "require an idle ledger")
    _require(db.execute("PRAGMA foreign_keys").fetchone()[0] == 1, "foreign keys disabled")
    _require(
        db.execute(
            """SELECT 1 FROM sqlite_temp_schema WHERE type IN ('table','view')
               OR tbl_name IN (?,?,?,?) LIMIT 1""",
            _REBUILD,
        ).fetchone()
        is None,
        "unexpected temporary dependency",
    )


def install_travel_candidate(db: LedgerConnection, *, applied_at_utc: str, checkpoint: Checkpoint = lambda _: None) -> None:
    """Install exactly 27 → private 28, including the version marker in the rollback unit."""
    from spine.ledger.migrate import verify_schema
    from spine.ledger.trusted_agent_travel_storage import verify_catalog

    _idle(db)
    require_utc_z("applied_at_utc", applied_at_utc)
    verify_runtime_schema(db, expected_version=27)
    ledger_id = read_ledger_instance_id(db)
    ddl = _resources()
    try:
        db.execute("PRAGMA foreign_keys=OFF")
        _require(db.execute("PRAGMA foreign_keys").fetchone()[0] == 0, "could not prepare table rebuild")
        db.execute("BEGIN EXCLUSIVE")
        verify_schema(db, expected_version=27)
        verify_chain(db, 27)
        _require(catalog_digest(db) == _PARENT, "unexpected predecessor dependencies")
        _require(read_ledger_instance_id(db) == ledger_id, "predecessor changed")
        checkpoint("predecessor")
        before = db.total_changes
        copied = _rebuild(db, ddl, checkpoint)
        db.execute("INSERT INTO main.ledger_schema VALUES (?,?)", (TRAVEL_CANDIDATE, applied_at_utc))
        checkpoint("write:INSERT INTO main.ledger_schema")
        verify_catalog(db)
        checkpoint("catalog")
        verify_schema(db, expected_version=TRAVEL_CANDIDATE)
        checkpoint("deep verification")
        _require(db.total_changes - before == copied + 1, "unexpected writes")
        _require(read_ledger_instance_id(db) == ledger_id, "ledger identity changed")
        checkpoint("before commit")
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.execute("PRAGMA foreign_keys=ON")
        _require(db.execute("PRAGMA foreign_keys").fetchone()[0] == 1, "foreign keys not restored")


def qualify_travel_chain(db: LedgerConnection, *, applied_at_utc: str, initialize_if_empty: bool = False) -> MigrationResult:
    """Register the exact candidate suffix for this call only. No global setting, switch or CLI."""
    from spine.ledger.migrate import _migrate_ordered, verify_schema
    from spine.ledger.task_completion_migration import RESTORATION_CANDIDATE, install_restoration_candidate
    from spine.ledger.trusted_agent_timezone_migration import AGENT_TIMEZONE_CANDIDATE, install_agent_timezone_candidate
    from spine.ledger.trusted_agent_travel_storage import verify_catalog

    _idle(db)
    require_utc_z("applied_at_utc", applied_at_utc)
    version = current_schema_version(db)
    _require(version in (0, 24, 25, RESTORATION_CANDIDATE, AGENT_TIMEZONE_CANDIDATE, TRAVEL_CANDIDATE), "unsupported base")
    if version:
        verify_schema(db, expected_version=version)
        verify_chain(db, version)
    if version != TRAVEL_CANDIDATE:
        # Refuse a damaged tail before committing even the first predecessor.
        _resources()
        for step in range(max(version + 1, 25), TRAVEL_CANDIDATE + 1):
            expected_schema_objects(version=step)
    result = _migrate_ordered(
        db,
        initialize_if_empty=initialize_if_empty,
        verify=True,
        candidates=(
            (RESTORATION_CANDIDATE, partial(install_restoration_candidate, applied_at_utc=applied_at_utc)),
            (AGENT_TIMEZONE_CANDIDATE, partial(install_agent_timezone_candidate, applied_at_utc=applied_at_utc)),
            (TRAVEL_CANDIDATE, partial(install_travel_candidate, applied_at_utc=applied_at_utc)),
        ),
    )
    verify_catalog(db)
    # Generic connect() intentionally does not arm unreleased versions on reopen.
    db.enable_recurring_tasks()
    return result
