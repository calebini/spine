"""Atomic schema-23 → 24 upgrade for preferences and their grant vocabulary."""

import sqlite3
from importlib import resources

from spine.core.errors import SpineValidationError
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.preflight import verify_runtime_schema
from spine.ledger.rendering_migration import statements
from spine.ledger.subject_timezone_storage import install_tables
from spine.ledger.transactions import LedgerConnection

_COLUMNS = {
    "access_grants": (
        "grant_id,current_revision,resource_kind,resource_id,resource_owner_revision,grantee_kind,"
        "grantee_subject_id,grantee_group_id,status,starts_at_utc,ends_at_utc,created_by_command_id,grantor_subject_id"
    ),
    "access_grant_operations": "grant_id,revision,operation",
}


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise SpineValidationError("ledger_migration_subject_timezone", message)


def _dependencies(db: sqlite3.Connection) -> list[tuple[str, str, str, str]]:
    # Keep the entire view/trigger inventory, including indirect dependencies
    # and references through aliases. Preserve creation order on each table.
    return [
        (kind, name, table, sql)
        for kind, name, table, sql in db.execute(
            "SELECT type,name,tbl_name,sql FROM main.sqlite_schema "
            "WHERE type IN ('trigger','view','index') AND sql IS NOT NULL ORDER BY rowid"
        )
    ]


def _verify_parity(db: sqlite3.Connection) -> None:
    for table, columns in _COLUMNS.items():
        old = f"SELECT original_rowid,{columns} FROM temp.tz_old_{table}"
        new = f"SELECT rowid,{columns} FROM main.{table}"
        for a, b in ((old, new), (new, old)):
            _require(db.execute(f"{a} EXCEPT {b} LIMIT 1").fetchone() is None, "grant migration changed rows")
        db.execute(f"DROP TABLE temp.tz_old_{table}")


def _rebuild_grants(db: sqlite3.Connection) -> int:
    dependencies = _dependencies(db)
    _require(
        db.execute(
            "SELECT 1 FROM sqlite_temp_schema WHERE lower(tbl_name) IN ('access_grants','access_grant_operations') LIMIT 1"
        ).fetchone() is None,
        "cannot preserve connection-local grant objects",
    )
    # Never rename either root: SQLite would rewrite references in foreign
    # keys, views and triggers on other tables. Keep copies only for this step.
    for table, columns in _COLUMNS.items():
        db.execute(f"CREATE TEMP TABLE tz_old_{table} AS SELECT rowid AS original_rowid,{columns} FROM main.{table}")
    db.execute("DROP TABLE main.access_grant_operations")
    db.execute("DROP TABLE main.access_grants")
    ddl = resources.files("spine.ledger.migrations").joinpath("0024_subject_timezone_storage.sql").read_text(encoding="utf-8")
    for statement in statements(ddl):
        db.execute(statement)
    copied = 0
    for table, columns in _COLUMNS.items():
        copied += db.execute(
            f"INSERT INTO main.{table}(rowid,{columns}) SELECT original_rowid,{columns} FROM temp.tz_old_{table}"
        ).rowcount
    for kind, _, table, sql in dependencies:
        if kind in {"trigger", "index"} and table in _COLUMNS:
            db.execute(sql)
    _require(set(dependencies).issubset(_dependencies(db)), "lost grant dependencies")
    _verify_parity(db)
    return copied


def install_subject_timezone_storage(db: sqlite3.Connection, *, applied_at_utc: str) -> None:
    """Run the same mandatory checks on fresh and populated installations."""
    from spine.ledger.migrate import verify_schema

    _require(isinstance(db, LedgerConnection) and not db.in_transaction, "schema 24 requires an idle ledger")
    _require(db.execute("PRAGMA foreign_keys").fetchone()[0] == 1, "foreign keys must be enabled")
    verify_runtime_schema(db, expected_version=23)
    ledger_id = read_ledger_instance_id(db)
    try:
        db.execute("PRAGMA foreign_keys=OFF")
        _require(db.execute("PRAGMA foreign_keys").fetchone()[0] == 0, "could not prepare grant rebuild")
        db.execute("BEGIN EXCLUSIVE")
        verify_schema(db, expected_version=23)
        _require(read_ledger_instance_id(db) == ledger_id, "predecessor identity changed")
        before = db.total_changes
        copied = _rebuild_grants(db)
        install_tables(db)
        db.execute("INSERT INTO ledger_schema VALUES (24,?)", (applied_at_utc,))
        verify_schema(db, expected_version=24)
        _require(read_ledger_instance_id(db) == ledger_id, "migration changed ledger identity")
        _require(db.total_changes - before == copied + 1, "unexpected migration writes")
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        try:
            db.execute("PRAGMA foreign_keys=ON")
            _require(db.execute("PRAGMA foreign_keys").fetchone()[0] == 1, "foreign keys were not restored")
        except BaseException:
            db.close()
            raise


def verify_timezone_grants(db: sqlite3.Connection) -> None:
    """Deep verification of sealed grant history, independent of present eligibility."""
    # The normal FK check guarantees the root → current and history → root
    # links. Timezone histories consist of creation and at most one revocation.
    invalid = db.execute("""
        SELECT 1 FROM access_grants g
        LEFT JOIN subjects s ON s.subject_id=g.resource_id
        WHERE g.resource_kind='subject_timezone_preferences' AND (
          s.subject_id IS NULL OR NOT EXISTS (
            SELECT 1 FROM access_grant_revisions WHERE grant_id=g.grant_id AND revision=1))
        UNION ALL
        SELECT 1 FROM access_grant_revisions r JOIN access_grants g USING(grant_id)
        WHERE (g.resource_kind='subject_timezone_preferences' OR r.resource_kind='subject_timezone_preferences')
          AND (r.revision NOT BETWEEN 1 AND g.current_revision
            OR (r.revision,r.status) NOT IN ((1,'active'),(2,'revoked'))
            OR (r.resource_kind,r.resource_id,r.resource_owner_revision,r.grantee_kind,
                r.grantee_subject_id,r.grantee_group_id,r.starts_at_utc,r.ends_at_utc,r.created_by_command_id,r.grantor_subject_id)
            IS NOT (g.resource_kind,g.resource_id,g.resource_owner_revision,g.grantee_kind,
                g.grantee_subject_id,g.grantee_group_id,g.starts_at_utc,g.ends_at_utc,g.created_by_command_id,g.grantor_subject_id)
            OR (r.status='active') != EXISTS (
                SELECT 1 FROM access_grant_operations o
                WHERE o.grant_id=r.grant_id AND o.revision=r.revision AND o.operation='subject_timezone.use'))
        UNION ALL
        SELECT 1 FROM access_grant_operations o JOIN access_grants g USING(grant_id)
        WHERE (g.resource_kind='subject_timezone_preferences') != (o.operation='subject_timezone.use')
        LIMIT 1""").fetchone()
    if invalid is not None:
        raise SpineValidationError("ledger_subject_timezone_grant_invariant", "invalid subject timezone grant history")
