"""Install a separate immutable lifecycle evidence branch; no work or sends."""

from importlib import resources

from spine.ledger.preflight import verify_runtime_schema
from spine.ledger.rendering_definitions import invariant
from spine.ledger.rendering_migration import statements
from spine.ledger.transactions import LedgerConnection


def install_task_completion_renderings(db: LedgerConnection, *, applied_at_utc: str) -> None:
    from spine.ledger.migrate import verify_schema

    invariant(isinstance(db, LedgerConnection) and not db.in_transaction, "schema 23 requires an idle ledger")
    invariant(db.execute("PRAGMA foreign_keys").fetchone()[0] == 1, "foreign keys must be enabled")
    db.execute("BEGIN EXCLUSIVE")
    try:
        verify_runtime_schema(db, expected_version=22)
        ddl = resources.files("spine.ledger.migrations").joinpath("0023_task_completion_renderings.sql").read_text("utf-8")
        for statement in statements(ddl):
            db.execute(statement)
        db.arm_task_completion_rendering_tracking()
        db.execute("INSERT INTO ledger_schema VALUES (23,?)", (applied_at_utc,))
        verify_schema(db, expected_version=23)
        db.commit()
        db._lifecycle_renderings_enabled = True
    except BaseException:
        db.rollback()
        raise
