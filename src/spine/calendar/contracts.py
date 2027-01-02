"""Packaged Calendar v2 wire contracts and Draft 2020-12 validators (ADR 0009)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from spine.web.read_contracts import FORMATS, read_error

API = "spine.application-calendar-api.v2"
REGISTRY = "spine.application-calendar-registry.v2"
RANGE = "spine.application-calendar-range.v2"
CURSOR = "spine.application-calendar-cursor.v2"
SNAPSHOT = "spine.application-calendar-snapshot.v2"

CAPABILITIES_PATH = "/api/application/calendar/v2/capabilities"
RANGE_PATH = "/api/application/calendar/v2/range"
DETAILS_PATH = "/api/application/calendar/v2/details"
METHODS = {CAPABILITIES_PATH: "GET", RANGE_PATH: "POST"}
HTTP_METHODS = {**METHODS, DETAILS_PATH: "POST"}

_SCHEMA_NAMES = (
    "types.schema.json",
    "request.schema.json",
    "placement.schema.json",
    "sections.schema.json",
    "cursor.schema.json",
    "response.schema.json",
    "capabilities.schema.json",
    "error.schema.json",
)


@dataclass(frozen=True)
class CalendarV2Contracts:
    registry: dict[str, Any]
    cursor_rules: dict[str, Any]
    schemas: dict[str, dict[str, Any]]
    validators: dict[str, Draft202012Validator]

    @property
    def capability(self) -> dict[str, Any]:
        return dict(self.registry["capability"])

    @property
    def limits(self) -> dict[str, Any]:
        return dict(self.registry["limits"])

    @classmethod
    def packaged(cls) -> CalendarV2Contracts:
        root = resources.files("spine.contracts")
        web = root.joinpath("web")
        registry = json.loads(web.joinpath("application-calendar.v2.json").read_text(encoding="utf-8"))
        cursor_rules = json.loads(web.joinpath("application-calendar-cursor.v2.json").read_text(encoding="utf-8"))
        docs: list[dict[str, Any]] = [
            json.loads(web.joinpath("schemas", "application-calendar-v2", name).read_text(encoding="utf-8"))
            for name in _SCHEMA_NAMES
        ]
        shared = [
            json.loads(web.joinpath("schemas", "trusted-web-types.schema.json").read_text(encoding="utf-8")),
            json.loads(web.joinpath("schemas", "trusted-web-read-types.schema.json").read_text(encoding="utf-8")),
            json.loads(root.joinpath("people", "schemas", "types.schema.json").read_text(encoding="utf-8")),
        ]
        return cls._build(registry, cursor_rules, docs, shared)

    @classmethod
    def from_source(cls, contracts_dir: Path) -> CalendarV2Contracts:
        registry = json.loads((contracts_dir / "application-calendar.v2.json").read_text(encoding="utf-8"))
        cursor_rules = json.loads((contracts_dir / "application-calendar-cursor.v2.json").read_text(encoding="utf-8"))
        docs = [
            json.loads((contracts_dir / "schemas" / "application-calendar-v2" / name).read_text(encoding="utf-8"))
            for name in _SCHEMA_NAMES
        ]
        shared = [
            json.loads((contracts_dir / "schemas" / "trusted-web-types.schema.json").read_text(encoding="utf-8")),
            json.loads((contracts_dir / "schemas" / "trusted-web-read-types.schema.json").read_text(encoding="utf-8")),
            json.loads((contracts_dir / "schemas" / "people" / "types.schema.json").read_text(encoding="utf-8")),
        ]
        return cls._build(registry, cursor_rules, docs, shared)

    @classmethod
    def _build(
        cls,
        registry: dict[str, Any],
        cursor_rules: dict[str, Any],
        docs: list[dict[str, Any]],
        shared: list[dict[str, Any]],
    ) -> CalendarV2Contracts:
        schemas: dict[str, dict[str, Any]] = {}
        ref_registry = Registry()
        for doc in (*docs, *shared):
            ref_registry = ref_registry.with_resource(doc["$id"], Resource.from_contents(doc))
        for name, doc in zip(_SCHEMA_NAMES, docs, strict=True):
            schemas[name] = doc
        validators = {
            name: Draft202012Validator(doc, registry=ref_registry, format_checker=FORMATS)
            for name, doc in schemas.items()
        }
        return cls(registry=registry, cursor_rules=cursor_rules, schemas=schemas, validators=validators)

    def validate(self, schema_name: str, payload: dict[str, Any]) -> None:
        if not self.validators[schema_name].is_valid(payload):
            raise read_error("admission_unavailable")

    def validate_error(self, payload: dict[str, Any]) -> None:
        self.validate("error.schema.json", payload)

    def validate_capabilities(self, payload: dict[str, Any]) -> None:
        self.validate("capabilities.schema.json", payload)

    def validate_response(self, payload: dict[str, Any]) -> None:
        self.validate("response.schema.json", payload)
