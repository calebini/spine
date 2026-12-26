"""SQLite schema migration and verification for Spine's ledger."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path
from typing import cast

from spine.core import SpineValidationError
from spine.ledger.common import utc_z_from_datetime
from spine.ledger.identity import install_identity, read_ledger_instance_id
from spine.ledger.preflight import CURRENT_SCHEMA_VERSION, current_schema_version, verify_runtime_schema
from spine.ledger.sqlite import assert_ledger_invariants, connect, initialize_schema
from spine.ledger.transactions import LedgerConnection
from spine.ledger.trusted_agent_travel_migration import TRAVEL_CANDIDATE


@dataclass(frozen=True)
class MigrationResult:
    """Summary of a migration pass."""

    before_version: int
    after_version: int
    applied_versions: tuple[int, ...]
    initialized: bool
    verified: bool


@dataclass(frozen=True)
class SchemaVerificationResult:
    """Summary of a schema verification pass."""

    schema_version: int
    table_count: int
    index_count: int
    foreign_key_errors: int
    integrity_check: str
    ledger_invariants_ok: bool


def migrate_schema(
    connection: sqlite3.Connection,
    *,
    initialize_if_empty: bool = False,
    verify: bool = True,
) -> MigrationResult:
    """Apply pending SQLite schema migrations and optionally verify the ledger."""

    return _migrate_ordered(connection, initialize_if_empty=initialize_if_empty, verify=verify, candidates=())


def _migrate_ordered(
    connection: sqlite3.Connection,
    *,
    initialize_if_empty: bool,
    verify: bool,
    candidates: tuple[tuple[int, Callable[[LedgerConnection], None]], ...],
) -> MigrationResult:
    """Same ordered runner for release and offline qualification. Public callers always stop at current."""
    target = CURRENT_SCHEMA_VERSION + len(candidates)
    if tuple(step for step, _ in candidates) != tuple(range(CURRENT_SCHEMA_VERSION + 1, target + 1)):
        raise SpineValidationError("ledger_migration_missing_versions", "candidate chain is not a continuous release extension")
    connection.execute("PRAGMA foreign_keys = ON")
    before_version = current_schema_version(connection)
    initialized = False

    if before_version == 0:
        if not initialize_if_empty or not _database_is_empty(connection):
            raise SpineValidationError(
                "ledger_schema_uninitialized",
                "database has no ledger_schema version; pass initialize_if_empty for an empty ledger",
            )
        initialize_schema(connection)
        initialized = True
        before_version = current_schema_version(connection)

    if before_version > target:
        raise SpineValidationError(
            "ledger_schema_unsupported",
            f"database schema version {before_version} is newer than supported version {target}",
        )

    applied_versions: list[int] = []
    for version, migration_name in _available_migrations():
        if version <= before_version:
            continue
        if version > CURRENT_SCHEMA_VERSION:
            continue
        _apply_migration(connection, version=version, migration_name=migration_name)
        applied_versions.append(version)

    for version, install in candidates:
        if version > before_version:
            install(cast(LedgerConnection, connection))
            applied_versions.append(version)

    after_version = current_schema_version(connection)
    if after_version != target:
        raise SpineValidationError(
            "ledger_schema_not_current",
            f"database schema version {after_version} does not match expected version {target}",
        )

    if verify:
        verify_schema(connection, expected_version=target)

    read_ledger_instance_id(connection)

    return MigrationResult(
        before_version=0 if initialized else before_version,
        after_version=after_version,
        applied_versions=tuple(applied_versions),
        initialized=initialized,
        verified=verify,
    )


def verify_schema(connection: sqlite3.Connection, *, expected_version: int | None = None) -> SchemaVerificationResult:
    """Run deep verification; an ordered migration may pin its own schema step."""

    runtime_result = verify_runtime_schema(connection, expected_version=expected_version)

    foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
    if foreign_key_errors:
        raise SpineValidationError(
            "ledger_schema_foreign_key_check_failed",
            f"foreign_key_check returned {len(foreign_key_errors)} errors",
        )

    integrity_check = connection.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity_check != "ok":
        raise SpineValidationError("ledger_schema_integrity_check_failed", str(integrity_check))

    assert_ledger_invariants(connection)
    from spine.ledger.facets import verify_all

    verify_all(connection)
    from spine.ledger.rendering_definitions import verify_deep
    verify_deep(connection)
    if runtime_result.schema_version >= 20:
        from spine.ledger.recurring_tasks import verify_deep as verify_recurring_deep

        owns_snapshot = not connection.in_transaction
        if owns_snapshot:
            connection.execute("BEGIN")
        try:
            verify_recurring_deep(connection)
            if runtime_result.schema_version >= 24:
                from spine.ledger.subject_timezone_migration import verify_timezone_grants
                from spine.ledger.subject_timezone_storage import verify_storage

                verify_timezone_grants(connection)
                verify_storage(connection)
            if runtime_result.schema_version >= 27:
                from spine.ledger.trusted_agent_timezone_evidence import verify_deep as verify_agent_history

                verify_agent_history(connection)
            if runtime_result.schema_version == TRAVEL_CANDIDATE:
                from spine.ledger.trusted_agent_travel_storage import verify_grants

                verify_grants(connection)
        finally:
            if owns_snapshot:
                connection.rollback()
    return SchemaVerificationResult(
        schema_version=runtime_result.schema_version,
        table_count=runtime_result.table_count,
        index_count=runtime_result.index_count,
        foreign_key_errors=0,
        integrity_check=integrity_check,
        ledger_invariants_ok=True,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for applying or verifying Spine ledger migrations."""

    args = _parse_args(argv)
    connection = connect(Path(args.db))
    try:
        if args.verify_only:
            verification_result = verify_schema(connection)
            payload = {
                "schema_version": verification_result.schema_version,
                "table_count": verification_result.table_count,
                "index_count": verification_result.index_count,
                "foreign_key_errors": verification_result.foreign_key_errors,
                "integrity_check": verification_result.integrity_check,
                "ledger_invariants_ok": verification_result.ledger_invariants_ok,
                "verified": True,
            }
        else:
            migration_result = migrate_schema(
                connection,
                initialize_if_empty=args.initialize_if_empty,
                verify=not args.no_verify,
            )
            payload = {
                "before_version": migration_result.before_version,
                "after_version": migration_result.after_version,
                "applied_versions": list(migration_result.applied_versions),
                "initialized": migration_result.initialized,
                "verified": migration_result.verified,
            }
    finally:
        connection.close()
    json.dump(payload, sys.stdout, sort_keys=True)
    sys.stdout.write("\n")
    return 0


def _apply_migration(connection: sqlite3.Connection, *, version: int, migration_name: str) -> None:
    # Each modern installer itself checks the connection before any writes.
    ledger = cast(LedgerConnection, connection)
    if version == 25:
        from spine.ledger.calendar_index_migration import install_calendar_index

        install_calendar_index(ledger, applied_at_utc=_utc_now())
        return
    if version == 24:
        from spine.ledger.subject_timezone_migration import install_subject_timezone_storage

        install_subject_timezone_storage(ledger, applied_at_utc=_utc_now())
        return
    if version == 23:
        from spine.ledger.task_completion_rendering_migration import install_task_completion_renderings

        install_task_completion_renderings(ledger, applied_at_utc=_utc_now())
        return
    if version == 22:
        from spine.ledger.task_completion_migration import install_task_completion_storage

        install_task_completion_storage(ledger, applied_at_utc=_utc_now())
        return
    if version == 21:
        from spine.ledger.rendering_disclosure_migration import install_attached_field_disclosures

        install_attached_field_disclosures(ledger, applied_at_utc=_utc_now())
        return
    if version == 20:
        from spine.ledger.recurring_task_migration import install_recurring_task_storage

        install_recurring_task_storage(connection, applied_at_utc=_utc_now())
        return
    if version == 19:
        from spine.ledger.rendering_migration import install_rendering_storage
        install_rendering_storage(connection, applied_at_utc=_utc_now())
        return
    if version == 18:
        from spine.ledger.facet_location_migration import install_facet_location_freeze

        install_facet_location_freeze(connection, applied_at_utc=_utc_now())
        return
    if version == 17:
        from spine.ledger.facet_access_migration import install_facet_access

        install_facet_access(connection, applied_at_utc=_utc_now())
        return
    if version == 16:
        from spine.ledger.facet_migration import install_facet_storage

        install_facet_storage(connection, applied_at_utc=_utc_now())
        return
    if version == 14:
        install_identity(connection, fresh=False, applied_at_utc=_utc_now())
        return
    if version == 4 and _delivery_target_schema_present(connection):
        with connection:
            _ensure_delivery_target_schema_indexes(connection)
            connection.execute(
                """
                INSERT OR IGNORE INTO ledger_schema (schema_version, applied_at_utc)
                VALUES (?, ?)
                """,
                (version, _utc_now()),
            )
        return
    if version == 7 and _canonical_scheduling_schema_present(connection):
        with connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO ledger_schema (schema_version, applied_at_utc)
                VALUES (?, ?)
                """,
                (version, _utc_now()),
            )
        return
    if version == 7:
        _preflight_canonical_scheduling_migration(connection)
    sql = _migration_sql(migration_name)
    if version == 7:
        connection.commit()
        connection.execute("PRAGMA foreign_keys = OFF")
    try:
        try:
            connection.executescript(sql)
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise
        with connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO ledger_schema (schema_version, applied_at_utc)
                VALUES (?, ?)
                """,
                (version, _utc_now()),
            )
    finally:
        if version == 7:
            connection.execute("PRAGMA foreign_keys = ON")


def _preflight_canonical_scheduling_migration(connection: sqlite3.Connection) -> None:
    """Reject provisional scheduling truth that cannot be converted losslessly."""

    checks = (
        ("temporal_anchors", "recurrence_rule IS NOT NULL", "temporal_anchors.recurrence_rule"),
        ("notification_policies", "1 = 1", "notification_policies"),
        ("work_instances", "1 = 1", "work_instances"),
    )
    for table, predicate, field in checks:
        if not _table_exists(connection, table):
            continue
        row = connection.execute(f"SELECT 1 FROM {table} WHERE {predicate} LIMIT 1").fetchone()
        if row is not None:
            raise SpineValidationError(
                "ledger_migration_provisional_scheduling_data",
                f"cannot losslessly migrate populated {field}; inspect and clear or export it before retrying",
            )


def _available_migrations() -> tuple[tuple[int, str], ...]:
    migration_names = [
        child.name
        for child in resources.files("spine.ledger.migrations").iterdir()
        if child.name.endswith(".sql")
    ]
    migrations: list[tuple[int, str]] = []
    for name in migration_names:
        prefix = name.split("_", 1)[0]
        if not prefix.isdigit():
            raise SpineValidationError("ledger_migration_name_invalid", f"invalid migration filename: {name}")
        migrations.append((int(prefix), name))

    migrations = sorted(migrations)
    seen_versions: set[int] = set()
    for version, name in migrations:
        if version in seen_versions:
            raise SpineValidationError("ledger_migration_duplicate_version", f"duplicate migration version: {name}")
        seen_versions.add(version)

    expected_versions = set(range(2, CURRENT_SCHEMA_VERSION + 1))
    missing_versions = sorted(expected_versions - seen_versions)
    if missing_versions:
        raise SpineValidationError(
            "ledger_migration_missing_versions",
            f"missing migration versions: {missing_versions}",
        )
    return tuple(migrations)


def _migration_sql(migration_name: str) -> str:
    return (
        resources.files("spine.ledger.migrations")
        .joinpath(migration_name)
        .read_text(encoding="utf-8")
    )


def _database_is_empty(connection: sqlite3.Connection) -> bool:
    return not _object_names(connection, object_type="table")


def _table_exists(connection: sqlite3.Connection, table_name: str) -> bool:
    row = connection.execute(
        """
        SELECT 1
        FROM sqlite_master
        WHERE type = 'table' AND name = ?
        """,
        (table_name,),
    ).fetchone()
    return row is not None


def _column_exists(connection: sqlite3.Connection, table_name: str, column_name: str) -> bool:
    if not _table_exists(connection, table_name):
        return False
    return any(row["name"] == column_name for row in connection.execute(f"PRAGMA table_info({table_name})"))


def _delivery_target_schema_present(connection: sqlite3.Connection) -> bool:
    return (
        _table_exists(connection, "subject_groups")
        and _table_exists(connection, "delivery_targets")
        and _column_exists(connection, "notification_policies", "recipient_kind")
        and _column_exists(connection, "notification_policies", "delivery_target_id")
        and _column_exists(connection, "notification_policies", "trigger_anchor_id")
        and _column_exists(connection, "work_instances", "delivery_target_id")
    )


def _canonical_scheduling_schema_present(connection: sqlite3.Connection) -> bool:
    return (
        _table_exists(connection, "recurrence_sets")
        and _table_exists(connection, "notification_schedules")
        and _table_exists(connection, "occurrence_provenance")
        and _column_exists(connection, "notification_policies", "notification_intent_id")
        and _column_exists(connection, "work_instances", "notification_opportunity_id")
        and not _column_exists(connection, "temporal_anchors", "recurrence_rule")
    )


def _ensure_delivery_target_schema_indexes(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE INDEX IF NOT EXISTS subject_memberships_group_status_idx
        ON subject_memberships (group_id, status, subject_id);

        CREATE INDEX IF NOT EXISTS subject_memberships_subject_status_idx
        ON subject_memberships (subject_id, status, group_id);

        CREATE UNIQUE INDEX IF NOT EXISTS delivery_targets_active_no_account_unique
        ON delivery_targets (adapter_name, channel, target_ref)
        WHERE status = 'active' AND account_id IS NULL;

        CREATE UNIQUE INDEX IF NOT EXISTS delivery_targets_active_account_unique
        ON delivery_targets (adapter_name, account_id, channel, target_ref)
        WHERE status = 'active' AND account_id IS NOT NULL;

        CREATE INDEX IF NOT EXISTS delivery_targets_owner_status_idx
        ON delivery_targets (owner_kind, owner_subject_id, owner_group_id, status);

        CREATE UNIQUE INDEX IF NOT EXISTS notification_policies_subject_unique
        ON notification_policies (item_id, version, recipient_subject_id, trigger_anchor_id)
        WHERE recipient_kind = 'subject';

        CREATE UNIQUE INDEX IF NOT EXISTS notification_policies_group_unique
        ON notification_policies (item_id, version, recipient_group_id, trigger_anchor_id)
        WHERE recipient_kind = 'subject_group';

        CREATE INDEX IF NOT EXISTS notification_policies_item_version_status_idx
        ON notification_policies (item_id, version, status, policy_id);

        CREATE INDEX IF NOT EXISTS notification_policies_recipient_status_idx
        ON notification_policies (recipient_subject_id, status, item_id, version);

        CREATE INDEX IF NOT EXISTS notification_policies_group_status_idx
        ON notification_policies (recipient_group_id, status, item_id, version)
        WHERE recipient_kind = 'subject_group';

        CREATE INDEX IF NOT EXISTS notification_policies_delivery_target_idx
        ON notification_policies (delivery_target_id, status, item_id, version)
        WHERE delivery_target_id IS NOT NULL;

        CREATE INDEX IF NOT EXISTS work_instances_delivery_target_idx
        ON work_instances (delivery_target_id, status, work_instance_id)
        WHERE delivery_target_id IS NOT NULL;
        """
    )


def _object_names(connection: sqlite3.Connection, *, object_type: str) -> frozenset[str]:
    return frozenset(
        row["name"]
        for row in connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = ? AND name NOT LIKE 'sqlite_%'
            """,
            (object_type,),
        )
    )


def _utc_now() -> str:
    return utc_z_from_datetime(datetime.now(UTC))


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Migrate or verify a Spine SQLite ledger.")
    parser.add_argument("--db", required=True, help="Path to a Spine SQLite ledger database.")
    parser.add_argument(
        "--initialize-if-empty",
        action="store_true",
        help="Create the latest schema when the target database has no user tables.",
    )
    parser.add_argument("--verify-only", action="store_true", help="Verify without applying migrations.")
    parser.add_argument("--no-verify", action="store_true", help="Skip post-migration verification.")
    args = parser.parse_args(argv)
    if args.verify_only and args.no_verify:
        raise SystemExit("--verify-only cannot be combined with --no-verify")
    if args.verify_only and args.initialize_if_empty:
        raise SystemExit("--verify-only cannot initialize an empty database")
    return args


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
