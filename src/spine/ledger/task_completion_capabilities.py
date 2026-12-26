"""Only the explicit private candidates carry the frozen lifecycle restoration layout."""

import sqlite3

from spine.ledger.preflight import current_schema_version
from spine.ledger.task_completion_migration import RESTORATION_CANDIDATE
from spine.ledger.trusted_agent_timezone_migration import AGENT_TIMEZONE_CANDIDATE
from spine.ledger.trusted_agent_travel_migration import TRAVEL_CANDIDATE


def supports_restoration(db: sqlite3.Connection) -> bool:
    # Not a minimum version: an unrelated schema must not opt in accidentally.
    return current_schema_version(db) in (RESTORATION_CANDIDATE, AGENT_TIMEZONE_CANDIDATE, TRAVEL_CANDIDATE)
