"""Private, bounded adapter schemas. No command registry or network fallback."""

import hashlib
import json
from functools import lru_cache
from importlib import resources
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from referencing import Resource

from spine.commands.recurring_task_package import _read, _references
from spine.commands.subject_timezone_keys import _invalid_constant, _unique
from spine.commands.subject_timezone_package import scheduling_registry
from spine.core.canonical_json import canonical_json_bytes
from spine.core.errors import SpineValidationError
from spine.core.subject_timezone_contracts import AGENT_PINS
from spine.web.read_contracts import FORMATS

MAX_BYTES = 65536
PRIVATE_WRITER = object()  # In-process only. Never read a selector from a request.
CONTRACT = "spine.trusted-agent-timezones.v1"
_PINS = {
    **AGENT_PINS,
    "dispatch": "2a9ab40ee543426786f2c8339db078c7f64b2e630a4402158d4a2b001f05d674",
    "safe-response": "a4182fe05f0a038dd00a65e5e9eafd09fb1ef221a181b4b246e884587a521a95",
}


@lru_cache(maxsize=1)
def _validators() -> dict[str, Draft202012Validator]:
    registry = scheduling_registry()
    documents = {}
    try:
        for name, digest in _PINS.items():
            raw = _read(resources.files("spine.contracts"), f"trusted-agent-timezone-{name}.v1.schema.json")
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError
            doc = documents[name] = json.loads(raw)
            Draft202012Validator.check_schema(doc)
            registry = registry.with_resource(doc["$id"], Resource.from_contents(doc))
        if any(_references(doc, doc["$id"]) - registry.keys() for doc in documents.values()):
            raise ValueError
        validators = {
            name: Draft202012Validator({"$ref": doc["$id"]}, registry=registry, format_checker=FORMATS) for name, doc in documents.items()
        }
        validators["confirmation"] = Draft202012Validator(
            {"$ref": documents["admission"]["$id"] + "#/$defs/confirmation"}, registry=registry, format_checker=FORMATS
        )
        return validators
    except (OSError, SchemaError, ValueError, KeyError, TypeError):
        raise SpineValidationError("environment_failure:runtime_contracts", "Private timezone schemas unavailable.") from None


def validate(name: str, value: object) -> None:
    try:
        if isinstance(value, dict) and len(canonical_json_bytes(value)) <= MAX_BYTES and _validators()[name].is_valid(value):
            return
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        pass
    raise SpineValidationError("invalid_request", "Invalid private timezone data.")


def decode(raw: bytes) -> dict[str, Any]:
    """Accept only a single bounded UTF-8 envelope assembled inside the trusted host."""
    try:
        if isinstance(raw, bytes) and len(raw) <= MAX_BYTES:
            body = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_invalid_constant)
            validate("dispatch", body)
            return body
    except (ValueError, TypeError, RecursionError, OverflowError):
        pass
    raise SpineValidationError("invalid_request", "Invalid private timezone dispatch.")
