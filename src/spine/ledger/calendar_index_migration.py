"""Private CAL3 storage rehearsal; no initialization or public migration hook."""

from __future__ import annotations

import hashlib
import sqlite3
from importlib import resources

from spine.core.errors import SpineValidationError
from spine.ledger.migrate import verify_schema
from spine.ledger.preflight import SchemaObjectExpectation, verify_runtime_schema
from spine.ledger.transactions import LedgerConnection

# A named, additive candidate on the released predecessor. Promote this exact
# object to the next ordered manifest before enabling the calendar routes.
_PREDECESSOR = 23
INDEX_NAME = "calendar_bare_relation_endpoints_idx"
_INDEX = SchemaObjectExpectation("index", INDEX_NAME, "3fba9e550fd9c123e32c979b1038251ec14e7eef6cfa37c8a32e214234aed032")


def _check_definition(sql: str | None) -> None:
    if sql is None or hashlib.sha256(sql.encode("utf-8")).hexdigest() != _INDEX.definition_sha256:
        raise SpineValidationError("ledger_schema_object_definition_mismatch", f"definition mismatch for {INDEX_NAME}")


def verify_calendar_index(db: sqlite3.Connection) -> None:
    """Bounded, read-only admission. A same-name full index is not equivalent."""
    row = db.execute("SELECT type,sql FROM main.sqlite_schema WHERE name=?", (INDEX_NAME,)).fetchone()
    if row is None:
        raise SpineValidationError("ledger_schema_missing_indexes", f"missing required index {INDEX_NAME}")
    if row[0] != _INDEX.object_type:
        raise SpineValidationError("ledger_schema_object_type_mismatch", f"object type mismatch for {INDEX_NAME}")
    _check_definition(row[1])


def install_calendar_index_candidate(db: LedgerConnection) -> None:
    """Rehearse the index on an idle disposable ledger, without claiming a global version."""
    if not isinstance(db, LedgerConnection) or db.in_transaction or db.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        raise SpineValidationError("ledger_migration_invalid_state", "calendar index requires an idle ledger with foreign keys")
    ddl = resources.files("spine.ledger").joinpath("calendar_bare_links.candidate.sql").read_text(encoding="utf-8")
    _check_definition(ddl.strip().removesuffix(";"))
    db.execute("BEGIN EXCLUSIVE")
    try:
        verify_runtime_schema(db, expected_version=_PREDECESSOR)
        if db.execute("SELECT 1 FROM main.sqlite_schema WHERE name=? COLLATE NOCASE", (INDEX_NAME,)).fetchone() is None:
            db.execute(ddl)
        verify_calendar_index(db)
        verify_schema(db, expected_version=_PREDECESSOR)
        db.commit()
    except BaseException:
        db.rollback()
        raise
