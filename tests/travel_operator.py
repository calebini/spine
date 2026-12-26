"""Private v5 operator fixture; only the real plan/apply path writes grants."""

from unittest.mock import patch

from spine.commands.subject_timezone_admission import Admission
from spine.ledger import connect, initialize_schema
from spine.ledger.task_completion_migration import install_restoration_candidate
from spine.ledger.trusted_agent_timezone_migration import install_agent_timezone_candidate
from spine.web import timezone_provisioning as v4
from tests.test_subject_timezone_provisioning import ADMIN as OPERATOR_ACCESS
from tests.test_subject_timezone_provisioning import OPERATOR, WIRE
from tests.travel_grant_rehearsal import _FIXTURE as VECTORS
from tests.travel_grant_rehearsal import seed_roster
from tests.travel_history_rehearsal import START, _home, seed_people
from tests.travel_storage_rehearsal import AT, upgrade

ADMIN = Admission(VECTORS["plan"]["ledger_id"], OPERATOR_ACCESS)
NOW = VECTORS["apply"]["action_timestamp_utc"]


def operator_db():
    db = connect()
    with patch("spine.ledger.identity.secrets.token_hex", return_value="a" * 64):
        initialize_schema(db)
    with db:
        seed_roster(db)
        seed_people(db)
        db.execute("INSERT INTO subject_memberships VALUES ('owner','group_family','subject_caleb','owner','active',?,NULL,1)", (START,))
        db.execute("INSERT INTO subject_membership_revisions VALUES ('owner',1,'owner','active',?,NULL,NULL,NULL,NULL,NULL)", (START,))
    # Configure the predecessor realm and eligible operator, not Anchor.
    initial = {**VECTORS["plan"], "contract_version": v4.CONTRACT, "operators": [OPERATOR], "expected_access_epoch": "0", "grants": []}
    plan = v4.plan(db, initial, access=OPERATOR_ACCESS)
    request = {
        **WIRE["apply"]["body"],
        "command_id": "setup-operator",
        "expected_access_epoch": "0",
        "plan": plan,
        "action_timestamp_utc": NOW,
    }
    v4.apply(db, request, access=OPERATOR_ACCESS)
    with db:
        # Match the ratified synthetic preimage without manufacturing grant history.
        db.execute("UPDATE ledger_access_state SET access_epoch=9")
    install_restoration_candidate(db, applied_at_utc=AT)
    install_agent_timezone_candidate(db, applied_at_utc=AT)
    upgrade(db)
    with db:
        _home(db, 0, "Europe/Paris", "2026-12-31T12:00:00Z")
    return db


def operator(db, *, now=lambda: NOW, admission=ADMIN):
    from spine.web.travel_provisioning import TravelProvisioning

    return TravelProvisioning(db, admission, now=now)


def grant(db):
    local = operator(db)
    plan = local.plan(VECTORS["plan"])
    assert plan == VECTORS["planned"]
    return local.apply({**VECTORS["apply"], "plan": plan})


def revoke(db, *, at="2027-01-01T16:01:00Z"):
    local = operator(db, now=lambda: at)
    request = {**VECTORS["apply"], "command_id": "revoke-travel", "expected_access_epoch": "10", "action_timestamp_utc": at}
    return local.apply({**request, "plan": local.plan(VECTORS["revoke"])})
