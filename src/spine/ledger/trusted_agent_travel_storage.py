"""Private admission for the rehearsed, unregistered SPINE-114 layout. Never install it here."""

import sqlite3

from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json
from spine.ledger.preflight import current_schema_version
from spine.ledger.subject_timezone_migration import verify_timezone_grants
from spine.ledger.subject_timezone_storage import verify_storage
from spine.ledger.trusted_agent_timezone_evidence import verify_deep
from spine.ledger.trusted_agent_timezone_migration import AGENT_TIMEZONE_CANDIDATE

TRAVEL = "subject_group_travel_periods"
MANAGE = "subject_timezone.travel.manage"

# Exact schema 27 plus the offline rehearsal delta. No exception to normal
# manifest admission: a release or a plain 27 must never use this writer.
_PRIVATE_CATALOG = "dc72d1dfea5a6cccff8eb78ba68faaf522850cfb7d1ffb423541519b2cbf0ca6"


def verify_private_storage(db: sqlite3.Connection) -> int:
    """One startup snapshot; return the schema cookie to recheck at each transaction."""
    catalog = db.execute("SELECT type,name,tbl_name,sql FROM main.sqlite_schema WHERE name NOT GLOB 'sqlite_*' ORDER BY type,name")
    if (
        not db.in_transaction
        or current_schema_version(db) != AGENT_TIMEZONE_CANDIDATE
        or hash_canonical_json([list(row) for row in catalog]) != _PRIVATE_CATALOG
        or db.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise SpineValidationError("environment_failure:subject_timezone", "Unavailable travel storage.")
    verify_timezone_grants(db)
    verify_grants(db)
    verify_storage(db)
    verify_deep(db)
    return int(db.execute("PRAGMA main.schema_version").fetchone()[0])


def _scope(alias: str) -> str:
    columns = (
        "grant_id",
        "resource_kind",
        "resource_id",
        "resource_owner_revision",
        "grantee_kind",
        "grantee_subject_id",
        "grantee_group_id",
        "starts_at_utc",
        "ends_at_utc",
        "created_by_command_id",
        "grantor_subject_id",
    )
    return "(" + ",".join(f"{alias}.{name}" for name in columns) + ")"


def verify_grants(db: sqlite3.Connection) -> None:
    """Check permanent keys and seals, never current membership, adoption, eligibility or the wall clock."""
    invalid = db.execute(f"""
        SELECT 1 FROM access_grants g WHERE g.resource_kind='{TRAVEL}' AND (
          g.resource_owner_revision!=1 OR g.grantee_kind!='subject' OR g.grantee_group_id IS NOT NULL
          OR typeof(g.grant_id)!='text' OR typeof(g.resource_id)!='text' OR typeof(g.grantee_subject_id)!='text'
          OR NOT EXISTS (SELECT 1 FROM subject_groups WHERE group_id=g.resource_id)
          OR (SELECT count(*) FROM access_grant_revisions WHERE grant_id=g.grant_id)!=g.current_revision
          OR (g.current_revision,g.status) NOT IN ((1,'active'),(2,'revoked')))
        UNION ALL
        SELECT 1 FROM access_grant_revisions r LEFT JOIN access_grants g USING(grant_id)
        WHERE (g.resource_kind='{TRAVEL}' OR r.resource_kind='{TRAVEL}') AND (
          {_scope("g")} IS NOT {_scope("r")}
          OR (r.revision,r.status) NOT IN ((1,'active'),(2,'revoked'))
          OR r.revision>g.current_revision
          OR (r.status='active') != EXISTS (SELECT 1 FROM access_grant_operations o
              WHERE o.grant_id=r.grant_id AND o.revision=r.revision AND o.operation='{MANAGE}'))
        UNION ALL
        SELECT 1 FROM access_grant_operations o LEFT JOIN access_grants g USING(grant_id)
        WHERE (g.resource_kind IS '{TRAVEL}') != (o.operation='{MANAGE}') OR (o.operation='{MANAGE}' AND o.revision!=1)
        LIMIT 1""").fetchone()
    if invalid is not None:
        raise SpineValidationError("travel_grant_invariant", "invalid travel grant history")
