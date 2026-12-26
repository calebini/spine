"""SPINE-114 private trusted-local operator lane. No CLI, HTTP or chat registration."""

import sqlite3
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from jsonschema import Draft202012Validator  # type: ignore[import-untyped]
from jsonschema.exceptions import SchemaError  # type: ignore[import-untyped]

from spine.commands.recurring_task_package import _references
from spine.commands.subject_timezone_access import now_utc
from spine.commands.subject_timezone_admission import Admission
from spine.commands.subject_timezones import ManagementAccess
from spine.core import subject_timezone_contracts as contracts
from spine.core.errors import SpineValidationError
from spine.core.request_values import require_utc_z
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.transactions import LedgerConnection
from spine.ledger.trusted_agent_travel_storage import TRAVEL, effective_member, verify_private_storage
from spine.web import provisioning, timezone_provisioning
from spine.web.errors import WebError
from spine.web.ownership_provisioning import OwnershipProvisioningContracts

type Facts = dict[str, Any]
CONTRACT = "spine.trusted-web-provisioning.v5"
_BASE = "https://cortext.local/spine/contracts/schemas/trusted-agent-travel-periods/"
_PINS = {
    "provisioning-apply-request.v5": "8a6e1453f9979cc2a5817e643a438c27606675a0696da0fa905e6b00eb2dddc0",
    "provisioning-apply-response.v5": "621eb4b950ada10d20998de847e43be2db132b803baaecd0b4c7df6a03eec671",
    "provisioning-plan-request.v5": "b97e9de80f5a5934f42670a7603b6195ca4d9e579424f701a67a5e0c6c8fbd7d",
    "provisioning-plan-response.v5": "38507973636b6c7498743ab8655adcca8c774e7fbdc39f75f32cd78e0821c2fd",
}


@lru_cache(maxsize=1)
def _documents() -> dict[str, Facts]:
    """Extend, never mutate, the v4 closure. No filesystem checkout or remote refs."""
    try:
        docs = timezone_provisioning._documents().copy()
        source = contracts._schema("trusted-agent-timezone-admission.v1.schema.json", digest=contracts.AGENT_PINS["admission"])
        docs[source["$id"]] = source
        for name, digest in _PINS.items():
            schema = contracts._schema(f"trusted-agent-travel-{name}.schema.json", digest=digest)
            Draft202012Validator.check_schema(schema)
            docs[schema["$id"]] = schema
        if any(_references(doc, uri) - docs.keys() for uri, doc in docs.items()):
            raise WebError("admission_unavailable")
        return docs
    except (SpineValidationError, SchemaError, KeyError) as exc:
        raise WebError("admission_unavailable") from exc


class TravelProvisioning(OwnershipProvisioningContracts):
    """Bound to one operator and private ledger, independently of request fields."""

    provisioning_version = "v5"

    def __init__(self, db: LedgerConnection, admission: Admission, *, now: Callable[[], str] = now_utc):
        if (
            not isinstance(admission, Admission)
            or not isinstance(admission.access, ManagementAccess)
            or admission.access.trusted_operator is not True
            or admission.account_id is not None
        ):
            raise WebError("identity_unavailable")
        if not isinstance(db, LedgerConnection) or db.in_transaction or not db.execute("PRAGMA foreign_keys").fetchone()[0]:
            raise WebError("admission_unavailable")
        super().__init__(_documents())
        self.db = db
        self.actor = admission.access.actor_subject_id
        self.ledger_id = admission.ledger_id
        self.now = now
        try:
            with db.atomic_command(write=False):
                self.schema = verify_private_storage(db)
                self.admit(db)
        except (SpineValidationError, sqlite3.Error) as exc:
            raise WebError("admission_unavailable") from exc

    def admit(self, db: sqlite3.Connection) -> None:
        if (
            db is not self.db
            or not getattr(db, "_recurring_tasks_enabled", False)
            or not db.execute("PRAGMA foreign_keys").fetchone()[0]
            or db.execute("PRAGMA main.schema_version").fetchone()[0] != self.schema
            or read_ledger_instance_id(db) != self.ledger_id
        ):
            raise WebError("admission_unavailable")
        if not db.execute("SELECT 1 FROM subjects WHERE subject_id=? AND status='active'", (self.actor,)).fetchone():
            raise WebError("identity_unavailable")

    def validate(self, name: str, value: Any) -> None:
        schema = self.documents[_BASE + name + ".schema.json"]
        validator = Draft202012Validator(schema, registry=self.registry, format_checker=contracts.formats)
        if not validator.is_valid(value) or not contracts.wire_strings(value):
            raise WebError("invalid_request")
        if name == "provisioning-apply-request.v5":
            if value["actor_subject_id"] != self.actor:
                raise WebError("identity_unavailable")
            value = value["plan"]["normalized_plan"]
        if name in ("provisioning-plan-request.v5", "provisioning-apply-request.v5") and value["ledger_id"] != self.ledger_id:
            raise WebError("admission_unavailable")

    def authority_time(self) -> str:
        try:
            return require_utc_z("operator clock", self.now())
        except (ValueError, TypeError, SpineValidationError) as exc:
            raise WebError("admission_unavailable") from exc

    def travel_scope(self, operation: Facts, state: Facts | None, at: str) -> tuple[list[Facts], str | None]:
        """Resolve only the agent and the exact adopted group, never group travelers."""
        group, agent = operation["resource_id"], operation["grantee"]["owner_subject_id"]
        pins = []
        for kind, identity in (("subject", agent), ("subject_group", group)):
            table, key = provisioning.TABLES[kind]
            row = self.db.execute(f"SELECT * FROM {table} WHERE {key}=?", (identity,)).fetchone()
            if row:
                pins.append(provisioning.row_reference(kind, identity, dict(row)))
        if len(pins) != 2:
            return pins, "missing_reference"
        if not state or state["mode"] != "multi_user" or state["identity_mode"] != "trusted_identity":
            return pins, "invalid_state"
        if not self.db.execute(
            """SELECT 1 FROM subject_groups JOIN adopted_access_groups USING(group_id)
               WHERE group_id=? AND status='active'""",
            (group,),
        ).fetchone():
            return pins, "invalid_state"
        member = effective_member(self.db, group, agent, "agent", at)
        if not member or member["role"] != "member":
            return pins, "invalid_state"
        mid = member["membership_id"]
        membership = self.db.execute("SELECT * FROM subject_memberships WHERE membership_id=?", (mid,)).fetchone()
        pins.append(provisioning.row_reference("membership", mid, dict(membership)))
        return pins, None

    def check_result(self, current: Facts, response: Facts) -> None:
        """After all writes, recheck only new travel grants. Never condition revocation on eligibility."""
        self.admit(self.db)
        normalized = current["normalized_plan"]
        created = [g for g in normalized["grants"] if g.get("resource_kind") == TRAVEL]
        if not created:
            return
        state = self.state(self.db)
        if (
            not state
            or state["ledger_id"] != self.ledger_id
            or state["realm_id"] != normalized["realm_id"]
            or (
                str(state["access_epoch"]) != response["access_epoch"]
                or str(state["recovery_epoch"]) != current["access_state_before"]["recovery_epoch"]
            )
        ):
            raise WebError("access_changed")
        at = self.authority_time()
        for grant in created:
            pins, error = self.travel_scope(grant, state, at)
            if error or any(pin not in current["references"] for pin in pins):
                raise WebError("domain_conflict")

    def _entry(self, request: Facts) -> None:
        if self.db.in_transaction:
            raise WebError("admission_unavailable")
        if not isinstance(request, dict) or request.get("contract_version") != CONTRACT:
            raise WebError("invalid_request")

    def plan(self, request: Facts) -> Facts:
        self._entry(request)
        return provisioning.plan(self.db, request, bootstrap=self)

    def apply(self, request: Facts) -> Facts:
        self._entry(request)
        return provisioning.apply(self.db, request, bootstrap=self)
