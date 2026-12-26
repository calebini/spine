"""Disposable SPINE-114 grant extension. No provisioning or command path."""

import json
import sqlite3
from pathlib import Path

from spine.core.errors import SpineValidationError
from spine.ledger.command_evidence import command_receipt, insert_command_receipt
from spine.ledger.rendering_migration import statements
from spine.web.history import record

TRAVEL = "subject_group_travel_periods"
MANAGE = "subject_timezone.travel.manage"


def grant_tables(previous: dict[str, str]) -> dict[str, str]:
    """Keep both schema-27 layouts and apply the existing owner and root checks to both timezone kinds."""
    roots = previous["access_grants"]
    operations = previous["access_grant_operations"]
    old_kind, old_op = "'subject_timezone_preferences'", "'subject_timezone.use'"
    if roots.count(old_kind) != 3 or f"resource_kind!={old_kind}" not in roots or operations.count(old_op) != 1:
        raise ValueError("unexpected grant constraints")
    kinds = f"{old_kind},'{TRAVEL}'"
    roots = roots.replace(old_kind, kinds, 2)  # Resource allowlist and intrinsic owner revision.
    roots = roots.replace(f"resource_kind!={old_kind}", f"resource_kind NOT IN ({kinds})")
    return {
        "access_grants": roots,
        "access_grant_operations": operations.replace(old_op, f"{old_op},'{MANAGE}'"),
    }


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


def grant_triggers() -> list[str]:
    # REPLACE can silently delete a conflicting row by logical key *or* explicit rowid.
    # The predecessor already rejects any UPDATE or DELETE on access_grant_revisions.
    travel = f"resource_kind='{TRAVEL}'"
    target = f"EXISTS (SELECT 1 FROM access_grants WHERE grant_id=NEW.grant_id AND {travel})"
    root_collision = f"EXISTS (SELECT 1 FROM access_grants WHERE rowid=NEW.rowid AND {travel})"
    op_collision = f"EXISTS (SELECT 1 FROM access_grant_operations WHERE rowid=NEW.rowid AND operation='{MANAGE}')"
    retained = f"SELECT 1 FROM access_grants WHERE {travel} AND resource_id"
    group_at_rowid = "(SELECT group_id FROM subject_groups WHERE rowid=NEW.rowid)"
    return statements(f"""
CREATE TRIGGER travel_group_delete BEFORE DELETE ON subject_groups
WHEN EXISTS ({retained}=OLD.group_id)
BEGIN SELECT RAISE(ABORT,'travel grant retains group'); END;
CREATE TRIGGER travel_group_insert BEFORE INSERT ON subject_groups
WHEN EXISTS ({retained} IN (NEW.group_id,{group_at_rowid}))
BEGIN SELECT RAISE(ABORT,'travel grant retains group'); END;
CREATE TRIGGER travel_group_update BEFORE UPDATE ON subject_groups
WHEN (NEW.group_id IS NOT OLD.group_id AND EXISTS ({retained} IN (OLD.group_id,NEW.group_id)))
  OR (NEW.rowid!=OLD.rowid AND EXISTS ({retained}={group_at_rowid}))
BEGIN SELECT RAISE(ABORT,'travel grant retains group'); END;

CREATE TRIGGER travel_grant_insert BEFORE INSERT ON access_grants
WHEN NEW.{travel} OR {target} OR {root_collision}
BEGIN
  SELECT RAISE(ABORT,'invalid travel grant') WHERE NEW.status!='active' OR {root_collision}
    OR typeof(NEW.grant_id)!='text' OR typeof(NEW.resource_id)!='text' OR typeof(NEW.grantee_subject_id)!='text'
    OR EXISTS (SELECT 1 FROM access_grants WHERE grant_id=NEW.grant_id)
    OR EXISTS (SELECT 1 FROM access_grant_revisions WHERE grant_id=NEW.grant_id)
    OR EXISTS (SELECT 1 FROM access_grant_operations WHERE grant_id=NEW.grant_id)
    OR NOT EXISTS (SELECT 1 FROM subject_groups JOIN adopted_access_groups USING(group_id)
                   WHERE group_id=NEW.resource_id AND status='active')
    OR NOT EXISTS (SELECT 1 FROM subjects WHERE subject_id=NEW.grantee_subject_id AND subject_kind='agent' AND status='active');
END;
CREATE TRIGGER travel_grant_update BEFORE UPDATE ON access_grants
WHEN OLD.{travel} OR NEW.{travel} OR {target} OR {root_collision}
BEGIN
  SELECT RAISE(ABORT,'travel grant can only be revoked')
    WHERE OLD.resource_kind!='{TRAVEL}' OR OLD.status!='active' OR NEW.status!='revoked'
       OR OLD.rowid!=NEW.rowid OR {_scope("OLD")} IS NOT {_scope("NEW")}
       OR NOT EXISTS (SELECT 1 FROM access_grant_revisions WHERE grant_id=OLD.grant_id AND revision=1);
END;
CREATE TRIGGER travel_grant_delete BEFORE DELETE ON access_grants
WHEN OLD.{travel}
BEGIN SELECT RAISE(ABORT,'travel grant is retained'); END;

CREATE TRIGGER travel_operation_insert BEFORE INSERT ON access_grant_operations
WHEN NEW.operation='{MANAGE}' OR {target} OR {op_collision}
BEGIN
  SELECT RAISE(ABORT,'invalid travel operation') WHERE NEW.operation!='{MANAGE}' OR {op_collision}
    OR NOT EXISTS (SELECT 1 FROM access_grants WHERE grant_id=NEW.grant_id AND {travel}
                   AND current_revision=NEW.revision AND status='active')
    OR EXISTS (SELECT 1 FROM access_grant_revisions WHERE grant_id=NEW.grant_id AND revision=NEW.revision)
    OR EXISTS (SELECT 1 FROM access_grant_operations WHERE grant_id=NEW.grant_id AND revision=NEW.revision);
END;
CREATE TRIGGER travel_operation_update BEFORE UPDATE ON access_grant_operations
WHEN OLD.operation='{MANAGE}' OR NEW.operation='{MANAGE}' OR {target} OR {op_collision}
BEGIN SELECT RAISE(ABORT,'travel operation is immutable'); END;
CREATE TRIGGER travel_operation_delete BEFORE DELETE ON access_grant_operations
WHEN OLD.operation='{MANAGE}'
BEGIN SELECT RAISE(ABORT,'travel operation is immutable'); END;

CREATE TRIGGER travel_revision_insert BEFORE INSERT ON access_grant_revisions
BEGIN
  SELECT RAISE(ABORT,'immutable travel revision')
    WHERE EXISTS (SELECT 1 FROM access_grant_revisions WHERE rowid=NEW.rowid AND {travel});
  SELECT RAISE(ABORT,'invalid travel revision') WHERE (NEW.{travel} OR {target}) AND (
    EXISTS (SELECT 1 FROM access_grant_revisions WHERE grant_id=NEW.grant_id AND revision=NEW.revision)
    OR NOT EXISTS (SELECT 1 FROM access_grants g WHERE g.grant_id=NEW.grant_id
                   AND (g.current_revision,g.status)=(NEW.revision,NEW.status) AND {_scope("g")} IS {_scope("NEW")})
    OR (SELECT count(*) FROM access_grant_operations WHERE grant_id=NEW.grant_id AND revision=NEW.revision)
       != (NEW.status='active')
    OR EXISTS (SELECT 1 FROM access_grant_operations WHERE grant_id=NEW.grant_id AND revision=NEW.revision
               AND operation!='{MANAGE}'));
END;
""")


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


_FIXTURE = json.loads((Path(__file__).parent / "fixtures/trusted_agent_travel_periods/provisioning.json").read_text("utf-8"))
GRANT = _FIXTURE["revoke"]["grants"][0]["grant_id"]
ACTOR = _FIXTURE["apply"]["actor_subject_id"]
AT = _FIXTURE["apply"]["action_timestamp_utc"]


def _seal(db, command_id, at):
    receipt = command_receipt(
        command="fixture.travel.grant",
        command_id=command_id,
        actor_subject_id=ACTOR,
        action_timestamp_utc=at,
        effect="fixture",
        semantic_facts={},
        result_identity_facts={},
    )
    insert_command_receipt(db, receipt)
    record(db, "grant", GRANT, ACTOR, at, receipt["command_receipt_id"])


def seed_grant(db):
    """Insert synthetic storage rows only. The caller owns commit and any other members."""
    rows = _FIXTURE["reference_rows"]
    db.execute("INSERT INTO subjects VALUES (?,'person','Operator','active',?,?)", (ACTOR, AT, AT))
    for relation, key in (("subjects", "subject"), ("subject_groups", "subject_group"), ("subject_memberships", "membership")):
        row = rows[key]
        db.execute(f"INSERT INTO {relation} ({','.join(row)}) VALUES ({','.join(':' + k for k in row)})", row)
    db.execute("INSERT INTO adopted_access_groups VALUES (:group_id)", rows["subject_group"])
    db.execute(
        """INSERT INTO subject_membership_revisions
                  SELECT membership_id,current_revision,role,status,starts_at_utc,ends_at_utc,NULL,NULL,NULL,NULL
                  FROM subject_memberships WHERE membership_id=:membership_id""",
        rows["membership"],
    )
    grant = _FIXTURE["plan"]["grants"][0]
    command = _FIXTURE["apply"]["command_id"]
    db.execute(
        "INSERT INTO access_grants VALUES (?,1,?,?,?,'subject',?,NULL,'active',?,?,?,?)",
        (
            GRANT,
            grant["resource_kind"],
            grant["resource_id"],
            grant["resource_owner_revision"],
            grant["grantee"]["owner_subject_id"],
            grant["starts_at_utc"],
            grant["ends_at_utc"],
            command,
            ACTOR,
        ),
    )
    db.execute("INSERT INTO access_grant_operations VALUES (?,1,?)", (GRANT, grant["operations"][0]))
    _seal(db, command, AT)


def revoke_grant(db):
    db.execute("UPDATE access_grants SET status='revoked',current_revision=2 WHERE grant_id=?", (GRANT,))
    _seal(db, "revoke-travel", "2027-02-01T00:00:00Z")
