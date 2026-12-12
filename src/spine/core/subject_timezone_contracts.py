"""Pinned offline schemas for subject timezone operations and historical evidence."""

import hashlib
import json
from datetime import datetime
from functools import lru_cache
from importlib import resources
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker  # type: ignore[import-untyped]
from referencing import Registry, Resource

from spine.core.errors import SpineValidationError

_PINS = {
    "subject-timezone-commands.v1.schema.json": "18d41728c6049d919bc8f47360231f1a772d19069b3811c299b0c1183e97fba9",
    "subject-timezone-resolution-evidence.v1.schema.json": "116ccd0d6c948838731f8b79fd73f154c7f09450ae73d48fdfcd258e33e22ed2",
    "people/schemas/trusted-web-types.schema.json": "2500d14cc1ed9b01b25bbc71d9c68ac84d2def49ab62fd41ce894d97e2b505f8",
    "people/schemas/schedule-create-request-v3.schema.json": "4e743a7f4b90db90af212dbd1742c666ffc514c13a91a47b864f9fa0e6e94530",
    "people/schemas/recurrence-types.schema.json": "a52316c562ca1cda2144db79676cc5799fcd631f8116d70b0c76a2dd6fd9cf86",
}
_BASE = "https://cortext.local/spine/contracts/schemas/subject-timezones/"
formats = FormatChecker()


def _valid_datetime(value: object) -> bool:
    return not isinstance(value, str) or datetime.fromisoformat(value).tzinfo is not None


formats.checks("date-time", raises=ValueError)(_valid_datetime)


def _schema(path: str) -> dict[str, Any]:
    try:
        raw = resources.files("spine.contracts").joinpath(*path.split("/")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != _PINS[path]:
            raise ValueError("schema digest mismatch")
        document: dict[str, Any] = json.loads(raw)
        return document
    except (OSError, ValueError, KeyError) as exc:
        raise SpineValidationError("environment_failure:runtime_contracts", "Timezone schemas unavailable.") from exc


def command_schema() -> dict[str, Any]:
    """Provide the pinned grant definition to the separate provisioning registry."""
    return _schema("subject-timezone-commands.v1.schema.json")


@lru_cache(maxsize=1)
def _validators() -> dict[str, Draft202012Validator]:
    try:
        registry: Registry = Registry()
        for path in _PINS:
            schema = _schema(path)
            registry = registry.with_resource(schema["$id"], Resource.from_contents(schema))
        refs = {
            name: _BASE + "commands.v1.schema.json#/$defs/" + name
            for name in (
                "change",
                "periodInput",
                "instant",
                "basis",
                "displayRequest",
                "displayResponse",
                "updateRequest",
                "updateResponse",
                "showRequest",
                "showResponse",
            )
        }
        refs["evidence"] = _BASE + "resolution-evidence.v1.schema.json"
        return {name: Draft202012Validator({"$ref": ref}, registry=registry, format_checker=formats) for name, ref in refs.items()}
    except (OSError, ValueError, KeyError) as exc:
        raise SpineValidationError("environment_failure:runtime_contracts", "Timezone schemas unavailable.") from exc


def wire_strings(value: object) -> bool:
    # Python's regex $ also matches before a final newline. No timezone
    # identifier, endpoint or decimal admits that suffix or a lone surrogate.
    if isinstance(value, str):
        return not value.endswith("\n") and not any("\ud800" <= c <= "\udfff" for c in value)
    if isinstance(value, dict):
        return all(wire_strings(v) for v in value.values())
    if isinstance(value, list):
        return all(wire_strings(v) for v in value)
    return True


def validate(name: str, value: object) -> None:
    if not _validators()[name].is_valid(value) or not wire_strings(value):
        raise SpineValidationError("invalid_request", "Invalid subject timezone data.")
