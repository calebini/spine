"""Trusted-local operator-only v4 plan/apply; no HTTP or chat admission."""

import hashlib
import json
import sqlite3
from functools import lru_cache
from importlib import resources
from typing import Any

from jsonschema import Draft202012Validator  # type: ignore[import-untyped]
from jsonschema.exceptions import SchemaError  # type: ignore[import-untyped]

from spine.commands.recurring_task_package import _read, _references
from spine.commands.subject_timezones import ManagementAccess
from spine.core import subject_timezone_contracts as contracts
from spine.core.errors import SpineValidationError
from spine.ledger.preflight import CURRENT_SCHEMA_VERSION, current_schema_version
from spine.ledger.transactions import LedgerConnection
from spine.web import provisioning
from spine.web.errors import WebError
from spine.web.ownership_package import packaged
from spine.web.ownership_provisioning import OwnershipProvisioningContracts

CONTRACT = "spine.trusted-web-provisioning.v4"
_BASE = "https://cortext.local/spine/contracts/schemas/subject-timezones/"
_PINS = {
    "provisioning-plan-request.v4": "54217cfb7c9f00f4029fd3256c2b25712a8318373a42ab973c9c56b86e2888e1",
    "provisioning-plan-response.v4": "12da4a34a2569e9d59872924f6eca15c3bda981d051455c4799333fe08c676ae",
    "provisioning-apply-request.v4": "1db1bed8af4552c2c763e0a029dde2bf5388cdca4b18c5b1734a8aff06af9231",
    "provisioning-apply-response.v4": "11e33237f6e1802b84c7c06778f11fc455754cb1318a9946eaba9b588e90bbb5",
}


@lru_cache(maxsize=1)
def _documents() -> dict[str, dict[str, Any]]:
    """Extend the pinned v3 closure with only the grant branch and v4 envelopes."""
    try:
        documents = packaged().documents
        command = contracts.command_schema()
        grant = {"$id": command["$id"], "$schema": command["$schema"], "$defs": {"grant": command["$defs"]["grant"]}}
        documents[grant["$id"]] = grant
        root = resources.files("spine.contracts")
        for name, digest in _PINS.items():
            raw = _read(root, "subject-timezone-" + name + ".schema.json")
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError("provisioning resource mismatch")
            schema = json.loads(raw)
            Draft202012Validator.check_schema(schema)
            documents[schema["$id"]] = schema
        if any(_references(doc, uri) - documents.keys() for uri, doc in documents.items()):
            raise ValueError("incomplete provisioning closure")
        return documents
    except (OSError, ValueError, KeyError, SchemaError, SpineValidationError) as exc:
        raise WebError("admission_unavailable") from exc


class _OperatorContracts(OwnershipProvisioningContracts):
    provisioning_version = "v4"

    def __init__(self, access: ManagementAccess, request: dict[str, Any]) -> None:
        if not isinstance(access, ManagementAccess) or access.trusted_operator is not True:
            raise WebError("identity_unavailable")
        if request.get("contract_version") != CONTRACT:
            raise WebError("invalid_request")
        self.actor = access.actor_subject_id
        super().__init__(_documents())

    def admit(self, db: sqlite3.Connection) -> None:
        super().admit(db)
        if current_schema_version(db) != CURRENT_SCHEMA_VERSION:
            raise WebError("admission_unavailable")
        if not db.execute("SELECT 1 FROM subjects WHERE subject_id=? AND status='active'", (self.actor,)).fetchone():
            raise WebError("identity_unavailable")

    def validate(self, name: str, value: Any) -> None:
        schema = self.documents[_BASE + name + ".schema.json"]
        validator = Draft202012Validator(schema, registry=self.registry, format_checker=contracts.formats)
        if not validator.is_valid(value) or not contracts.wire_strings(value):
            raise WebError("invalid_request")
        if name == "provisioning-apply-request.v4" and value["actor_subject_id"] != self.actor:
            raise WebError("identity_unavailable")


def plan(db: LedgerConnection, request: dict[str, Any], *, access: ManagementAccess) -> dict[str, Any]:
    return provisioning.plan(db, request, bootstrap=_OperatorContracts(access, request))


def apply(db: LedgerConnection, request: dict[str, Any], *, access: ManagementAccess) -> dict[str, Any]:
    return provisioning.apply(db, request, bootstrap=_OperatorContracts(access, request))
