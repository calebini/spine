"""Lifecycle storage migrations. Restoration remains an offline review candidate."""

import sqlite3
from importlib import resources

from spine.core.errors import SpineValidationError
from spine.ledger.preflight import verify_runtime_schema
from spine.ledger.rendering_migration import _rebuild, statements
from spine.ledger.transactions import LedgerConnection


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise SpineValidationError("ledger_migration_task_completion", message)


def _lifecycle_role(ddl: str) -> str:
    return ddl.replace("('event_start', 'task_due')", "('event_start', 'task_due', 'task_lifecycle')")


def _policy(ddl: str) -> str:
    return _lifecycle_role(ddl).replace("  CHECK (", _ORIGIN + """  CHECK ((target_anchor_role='task_lifecycle'
      AND work_origin_policy_id IS NOT NULL AND application_scope='item' AND late_handling_kind='skip')
      OR (target_anchor_role!='task_lifecycle' AND work_origin_policy_id IS NULL)),
  CHECK (""", 1)


def _schedule(ddl: str) -> str:
    ddl = ddl.replace("('once', 'offsets', 'repeat_window')", "('once', 'offsets', 'repeat_window', 'repeat_while_open')")
    return ddl.replace("  CHECK (", """  start_at_utc TEXT,
  cutoff_at_utc TEXT,
  CHECK (schedule_kind='repeat_while_open' OR (start_at_utc IS NULL AND cutoff_at_utc IS NULL)),
  CHECK (""", 1).replace("    (schedule_kind = 'once'", """    (schedule_kind='repeat_while_open'
      AND start_at_utc IS NOT NULL AND strftime('%Y-%m-%dT%H:%M:%SZ',start_at_utc,'+0 seconds') IS start_at_utc
      AND (cutoff_at_utc IS NULL OR (strftime('%Y-%m-%dT%H:%M:%SZ',cutoff_at_utc,'+0 seconds') IS cutoff_at_utc
          AND cutoff_at_utc > start_at_utc))
      AND once_boundary_kind IS NULL AND once_at_utc IS NULL AND stop_inclusive IS NULL
      AND cadence_kind IS 'fixed_elapsed' AND typeof(interval_seconds)='integer'
      AND interval_seconds BETWEEN 60 AND 31557600 AND frequency IS NULL AND interval_value IS NULL
      AND seed_local_date IS NULL AND local_time IS NULL AND timezone IS NULL AND timezone_database_version IS NULL AND week_start IS NULL)
    OR (schedule_kind = 'once'""", 1)


_ORIGIN = "  work_origin_policy_id TEXT REFERENCES notification_policies(policy_id) DEFERRABLE INITIALLY DEFERRED,\n"


def _work(ddl: str) -> str:
    # The legacy unstructured branch permits NULL target roles. Keep it
    # exactly as it was for historical rows; it cannot encode lifecycle work.
    return _lifecycle_role(ddl).replace("  CHECK (", _ORIGIN + """  CHECK (
    (target_anchor_role IS 'task_lifecycle') = (work_origin_policy_id IS NOT NULL) ),
  CHECK (""", 1).replace(
        "(notification_opportunity_id IS NULL AND notification_intent_id IS NULL",
        "(work_origin_policy_id IS NULL AND notification_opportunity_id IS NULL AND notification_intent_id IS NULL",
    ).replace("AND target_scheduled_fact IS NOT NULL)", """AND (
      (work_origin_policy_id IS NULL AND target_scheduled_fact IS NOT NULL)
      OR (work_origin_policy_id IS NOT NULL AND application_scope='item' AND notification_policy_id IS NOT NULL
          AND strftime('%Y-%m-%dT%H:%M:%SZ',eligible_at_utc,'+0 seconds') IS eligible_at_utc
          AND target_at_utc IS NULL AND target_scheduled_fact IS NULL AND occurrence_key IS NULL AND occurrence_provenance_id IS NULL)))""")


def _restore_temp_triggers(db: sqlite3.Connection, triggers: list[sqlite3.Row]) -> None:
    # DROP TABLE also drops connection-local touch trackers. Preserve them on
    # the migrating connection, not just on connections opened after migration.
    for (sql,) in triggers:
        db.execute(sql.replace("CREATE TRIGGER ", "CREATE TEMP TRIGGER ", 1))


def install_task_completion_storage(db: LedgerConnection, *, applied_at_utc: str) -> None:
    """Rebuild only three schema-21 tables, retaining their keys and every old column."""
    _require(isinstance(db, LedgerConnection) and not db.in_transaction, "schema 22 requires an idle ledger")
    _require(db.execute("PRAGMA foreign_keys").fetchone()[0] == 1, "foreign keys must be enabled")
    db.execute("PRAGMA foreign_keys=OFF")
    try:
        db.execute("BEGIN EXCLUSIVE")
        verify_runtime_schema(db, expected_version=21)
        triggers = db.execute("""SELECT sql FROM sqlite_temp_schema WHERE type='trigger'
            AND tbl_name IN ('notification_policies','notification_schedules','work_instances') ORDER BY name""").fetchall()
        for table, transform in (("notification_policies", _policy), ("notification_schedules", _schedule), ("work_instances", _work)):
            _rebuild(db, table, transform)
        _restore_temp_triggers(db, triggers)
        sql = resources.files("spine.ledger.migrations").joinpath("0022_task_completion_reminders.sql").read_text(encoding="utf-8")
        for stmt in statements(sql):
            db.execute(stmt)
        db.execute("INSERT INTO ledger_schema VALUES (22,?)", (applied_at_utc,))
        # Deep verification belongs inside this transaction: any verification
        # failure leaves the prior schema (and the prior attempt history) intact.
        from spine.ledger.migrate import verify_schema

        verify_schema(db, expected_version=22)
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.execute("PRAGMA foreign_keys=ON")
        _require(db.execute("PRAGMA foreign_keys").fetchone()[0] == 1, "foreign keys were not restored")


# Provisional only. No registration with initialization or the migration CLI.
RESTORATION_CANDIDATE = 26


def install_restoration_candidate(db: LedgerConnection, *, applied_at_utc: str) -> None:
    """Offline rehearsal of the replacement indexes and provenance constraints."""
    from spine.ledger.migrate import verify_schema

    _require(isinstance(db, LedgerConnection) and not db.in_transaction, "restoration requires an idle ledger")
    _require(db.execute("PRAGMA foreign_keys").fetchone()[0] == 1, "foreign keys must be enabled")
    db.execute("BEGIN EXCLUSIVE")
    try:
        verify_runtime_schema(db, expected_version=25)
        unexpected = db.execute(
            """SELECT 1 FROM work_instances WHERE work_origin_policy_id IS NOT NULL
               AND (source_work_instance_id IS NOT NULL OR generation_source_kind='work_instance') LIMIT 1"""
        ).fetchone()
        _require(unexpected is None, "unexpected lifecycle work ancestry on schema 25")
        sql = resources.files("spine.ledger").joinpath("task_completion_restoration.candidate.sql").read_text("utf-8")
        for statement in statements(sql):
            db.execute(statement)
        db.execute("INSERT INTO ledger_schema VALUES (?,?)", (RESTORATION_CANDIDATE, applied_at_utc))
        verify_schema(db, expected_version=RESTORATION_CANDIDATE)
        db.commit()
    except BaseException:
        db.rollback()
        raise
