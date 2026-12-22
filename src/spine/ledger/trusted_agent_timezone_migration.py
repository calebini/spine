"""Private schema-27 rehearsal. Not a step in the released migration chain."""

from importlib import resources

from spine.core.errors import SpineValidationError
from spine.ledger.preflight import verify_runtime_schema
from spine.ledger.rendering_migration import statements
from spine.ledger.transactions import LedgerConnection

AGENT_TIMEZONE_CANDIDATE = 27


def install_agent_timezone_candidate(db: LedgerConnection, *, applied_at_utc: str) -> None:
    """Upgrade only the frozen schema 26, with both evidence relations initially empty."""
    from spine.ledger.migrate import verify_schema

    if not isinstance(db, LedgerConnection) or db.in_transaction or not db.execute("PRAGMA foreign_keys").fetchone()[0]:
        raise SpineValidationError("ledger_migration_agent_timezone", "require idle ledger with foreign keys enabled")
    db.execute("BEGIN EXCLUSIVE")
    try:
        verify_runtime_schema(db, expected_version=26)
        sql = resources.files("spine.ledger").joinpath("trusted_agent_timezone.candidate.sql").read_text("utf-8")
        for statement in statements(sql):
            db.execute(statement)
        db.execute("INSERT INTO ledger_schema VALUES (?,?)", (AGENT_TIMEZONE_CANDIDATE, applied_at_utc))
        verify_schema(db, expected_version=AGENT_TIMEZONE_CANDIDATE)
        db.commit()
    except BaseException:
        db.rollback()
        raise
