"""Exact offline admission for both application-calendar routes, never a partial family."""

from __future__ import annotations

import hashlib
import json
from importlib import resources

from spine import IMPLEMENTED_CONTRACT_VERSIONS
from spine.web.calendar_placement import CalendarSchemas
from spine.web.read_contracts import NORMALIZATION, READ_RUNTIME_CONTRACTS, ReadContracts, read_error

API = "spine.application-calendar-api.v1"
REGISTRY = "spine.application-calendar-registry.v1"
CALENDAR_RUNTIME_CONTRACTS = frozenset(
    {
        API,
        REGISTRY,
        "spine.application-calendar-range.v1",
        "spine.application-calendar-cursor.v1",
        "spine.application-calendar-snapshot.v1",
    }
)
CALENDAR_PIN_MANIFEST_SHA256 = "0477b088a2ba689b46726f1d9b735d29ca75f6c275c735eaf804bdaf5b016aa3"


class CalendarContracts:
    def __init__(self, reads: ReadContracts, assets: dict):
        self.registry = assets["web/application-calendar.v1.json"]
        self.capability = self.registry["capability"]
        people = assets["people/people-and-responsibility.v1.json"]
        required = CALENDAR_RUNTIME_CONTRACTS | READ_RUNTIME_CONTRACTS | {people["contract_version"], "spine.canonical-json.v1"}
        if not required <= IMPLEMENTED_CONTRACT_VERSIONS:
            raise ValueError("incomplete calendar runtime declarations")
        if (
            self.registry["status"] != "implemented"
            or self.registry["runtime_implemented"] is not True
            or self.registry["prerequisites"] != [NORMALIZATION, people["contract_version"]]
            or assets["web/application-calendar-cursor.v1.json"]["status"] != "implemented"
            or people["runtime_implemented"] is not True
        ):
            raise ValueError("calendar dependencies not activated")
        # Use the same admitted v2 assets as the shared read budget and projections.
        if reads.schemas["trusted-web-read-types.schema.json"] != assets["web/schemas/trusted-web-read-types.schema.json"]:
            raise ValueError("independent read types differ")
        for name in ("trusted-web-read-normalization.v1.json", "trusted-web-read-projection.v1.json", "trusted-web-read-cursor.v2.json"):
            if reads.artifacts[name] != assets["web/" + name]:
                raise ValueError("independent read dependency differs")
        self.schemas = CalendarSchemas.from_documents(doc for name, doc in assets.items() if name.endswith(".schema.json"))
        if self.schemas.capabilities.schema["properties"]["result"]["const"] != self.capability:
            raise ValueError("calendar capability mismatch")

    @classmethod
    def packaged(cls, reads: ReadContracts) -> CalendarContracts:
        """Authenticate the manifest before using any path. Parse only the bytes checked."""
        try:
            root = resources.files("spine.contracts")
            raw = root.joinpath("web", "application-calendar-pins.v1.json").read_bytes()
            if hashlib.sha256(raw).hexdigest() != CALENDAR_PIN_MANIFEST_SHA256:
                raise ValueError("calendar pin manifest mismatch")
            assets = {}
            for resource, digest in json.loads(raw)["files"].items():
                data = root.joinpath(*resource.split("/")).read_bytes()
                if hashlib.sha256(data).hexdigest() != digest:
                    raise ValueError("calendar asset mismatch")
                assets[resource] = json.loads(data)
            return cls(reads, assets)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise read_error("admission_unavailable") from exc

    def validate_capabilities(self, envelope):
        if not self.schemas.capabilities.is_valid(envelope):
            raise read_error("admission_unavailable")

    def validate_error(self, envelope):
        if not self.schemas.error.is_valid(envelope):
            raise read_error("admission_unavailable")
