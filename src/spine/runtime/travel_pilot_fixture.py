"""Private /travel pilot: synthetic people and one grant in a new memory-only ledger.

There is deliberately no database, identity, route or grant input. The trusted
plugin maps two approved senders to the opaque slots in this disposable binding.
"""

from typing import Any, cast

from spine.commands.subject_timezone_admission import Admission
from spine.commands.subject_timezones import ManagementAccess
from spine.commands.trusted_agent_travel import TravelBinding
from spine.ledger import SubjectGroupInput, connect, insert_subject_group
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.transactions import LedgerConnection
from spine.ledger.trusted_agent_travel_migration import qualify_travel_chain
from spine.ledger.trusted_agent_travel_storage import MANAGE, TRAVEL, verify_private_storage
from spine.web.travel_provisioning import CONTRACT, TravelProvisioning

_OPERATOR = "pilot_operator"
_AGENT = "subject_anchor"
_GROUP = "group_family"
_REALM = "travel-pilot"
_PEOPLE = (("subject_lynn", "Lynn", "ref_sender_a"), ("subject_caleb", "Caleb", "ref_sender_b"))


def _provision(db: LedgerConnection, ledger_id: str, now: str) -> None:
    with db:
        db.executemany(
            "INSERT INTO subjects VALUES (?,?,?,'active',?,?)",
            [
                (_OPERATOR, "person", "Pilot operator", now, now),
                (_AGENT, "agent", "Anchor", now, now),
                *((subject, "person", name, now, now) for subject, name, _ in _PEOPLE),
            ],
        )
        insert_subject_group(db, group=SubjectGroupInput(_GROUP, "Synthetic family"), default_created_at_utc=now)

    operator = Admission(ledger_id, ManagementAccess(_OPERATOR, trusted_operator=True))
    local = TravelProvisioning(db, operator, now=lambda: now)

    def apply(command_id: str, epoch: str, **operations: Any) -> str:
        common = {"contract_version": CONTRACT, "expected_access_epoch": epoch}
        plan = local.plan({**common, "ledger_id": ledger_id, "realm_id": _REALM, **operations})
        result = local.apply({**common, "command_id": command_id, "actor_subject_id": _OPERATOR, "action_timestamp_utc": now, "plan": plan})
        return str(result["access_epoch"])

    # The group must already be adopted and the agent an ordinary member
    # before the operator can grant the one travel operation.
    epoch = apply(
        "pilot-roster",
        "0",
        operators=[
            {
                "operation": "create",
                "subject_id": _OPERATOR,
                "display_name": "Pilot operator",
                "activation_basis": "trusted_local_approval",
            }
        ],
        memberships=[
            {"operation": "create", "group_id": _GROUP, "subject_id": subject, "role": role, "starts_at_utc": now}
            for subject, role in (("subject_caleb", "owner"), ("subject_lynn", "member"), (_AGENT, "member"))
        ],
    )
    apply(
        "pilot-grant",
        epoch,
        grants=[
            {
                "operation": "create",
                "resource_kind": TRAVEL,
                "resource_id": _GROUP,
                "resource_owner_revision": "1",
                "grantee": {"owner_kind": "subject", "owner_subject_id": _AGENT},
                "operations": [MANAGE],
                "starts_at_utc": now,
                "ends_at_utc": None,
            }
        ],
    )


def create_fixture(now: str) -> tuple[LedgerConnection, TravelBinding]:
    """The caller owns the connection. Closing it permanently discards this run."""
    db = cast(LedgerConnection, connect(":memory:"))
    try:
        qualify_travel_chain(db, applied_at_utc=now, initialize_if_empty=True)
        ledger_id = read_ledger_instance_id(db)
        _provision(db, ledger_id, now)
        with db.atomic_command(write=False):
            verify_private_storage(db)
        binding = {
            "ledger_instance_id": ledger_id,
            "realm_id": _REALM,
            "recovery_epoch": "1",
            "mode": "multi_user",
            "identity_mode": "trusted_identity",
            "binding_id": "pilot_travel",
            "generation": "1",
            "agent_subject_id": _AGENT,
            "owner_group_id": _GROUP,
            "mapping_mode": "subject_only",
            "channel": "whatsapp",
            "integration_ref": "ref_gateway",
            "conversation_ref": "ref_testroom",
            "reply_audience": "same_conversation",
        }
        mappings = tuple(
            {
                "assurance": "agent_observed",
                "verified": False,
                "subject_id": subject,
                "mapping_generation": "1",
                "sender_ref": sender,
                "account": None,
            }
            for subject, _, sender in _PEOPLE
        )
        return db, TravelBinding(binding, "ref_family", mappings)
    except BaseException:
        db.close()
        raise
