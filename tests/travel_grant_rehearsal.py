"""Disposable SPINE-114 grant extension. No provisioning or command path."""

import json
from pathlib import Path

from spine.ledger.command_evidence import command_receipt, insert_command_receipt
from spine.ledger.trusted_agent_travel_storage import MANAGE as MANAGE
from spine.ledger.trusted_agent_travel_storage import TRAVEL as TRAVEL
from spine.ledger.trusted_agent_travel_storage import verify_grants as verify_grants
from spine.web.history import record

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


def seed_roster(db):
    """The operator, adopted group and ordinary agent member, without any grant."""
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


def seed_grant(db):
    """Insert synthetic storage rows only. The caller owns commit and any other members."""
    seed_roster(db)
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
