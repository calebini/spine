"""Install Schema 26 derived Calendar v2 indexes on a Schema 25 ledger (ADR 0009)."""

from __future__ import annotations

from importlib import resources

from spine.calendar.postings import rebuild_calendar_index
from spine.core.errors import SpineValidationError
from spine.ledger.preflight import verify_runtime_schema
from spine.ledger.rendering_migration import statements
from spine.ledger.transactions import LedgerConnection


def install_calendar_v2_index(db: LedgerConnection, *, applied_at_utc: str) -> None:
    """Create the four derived Calendar v2 tables + seed indexes and backfill owned items."""
    from spine.ledger.migrate import verify_schema

    if not isinstance(db, LedgerConnection) or db.in_transaction or db.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        raise SpineValidationError("ledger_migration_invalid_state", "calendar v2 index requires an idle ledger with foreign keys")
    ddl = resources.files("spine.ledger.migrations").joinpath("0026_calendar_v2_index.sql").read_text(encoding="utf-8")
    db.execute("BEGIN EXCLUSIVE")
    try:
        verify_runtime_schema(db, expected_version=25)
        for stmt in statements(ddl):
            db.execute(stmt)
        rebuild_calendar_index(db)
        db.execute("INSERT INTO ledger_schema VALUES (26, ?)", (applied_at_utc,))
        verify_schema(db, expected_version=26)
        db.commit()
    except BaseException:
        db.rollback()
        raise
    db.enable_calendar_index()
