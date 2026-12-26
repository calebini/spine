"""Shared synthetic ledgers for the private SPINE-114 migration and adapter tests."""

from unittest.mock import patch

from spine.ledger import connect, initialize_schema
from spine.ledger.task_completion_migration import install_restoration_candidate
from spine.ledger.trusted_agent_timezone_migration import install_agent_timezone_candidate
from spine.ledger.trusted_agent_travel_migration import install_travel_candidate
from tests.test_task_completion_reminder_migration import objects

AT = "2026-12-23T00:00:00Z"
AUDIT = "subject_timezone_audit"
MESSAGES = "trusted_agent_timezone_messages"
SCHEDULE = "trusted_agent_timezone_links"
TRAVEL = "trusted_agent_travel_links"


def fresh_db():
    db = connect()
    with patch("spine.ledger.identity.secrets.token_hex", return_value="a" * 64):
        initialize_schema(db)
    install_restoration_candidate(db, applied_at_utc=AT)
    install_agent_timezone_candidate(db, applied_at_utc=AT)
    db.execute("PRAGMA recursive_triggers=OFF")
    return db


def rows(db):
    """Compare even unrelated ledger rows, implicit keys and serialized evidence exactly."""
    return {
        name: sorted(map(tuple, db.execute(f'SELECT {"" if "WITHOUT ROWID" in ddl else "rowid,"}* FROM "{name}"')), key=repr)
        for kind, name, _, ddl in objects(db)
        if kind == "table" and not name.startswith("sqlite_")
    }


def upgrade(db, checkpoint=lambda _: None):
    install_travel_candidate(db, applied_at_utc=AT, checkpoint=checkpoint)
