"""Pinned v6 scheduling and subject-local preview schemas. No network resolution."""

import hashlib
import json
from functools import lru_cache
from importlib import resources

from jsonschema import Draft202012Validator  # type: ignore[import-untyped]
from jsonschema.exceptions import SchemaError  # type: ignore[import-untyped]
from referencing import Resource

from spine.commands.people_runtime import PeopleContracts
from spine.commands.recurring_task_package import _read, _references
from spine.core.errors import SpineValidationError
from spine.core.subject_timezone_contracts import command_schema, wire_strings
from spine.web.read_contracts import FORMATS

_BASE = "https://cortext.local/spine/contracts/schemas/subject-timezones/"
_PINS = {
    "schedule-create-request.v6.schema.json": "c4fbcb871545eb0c559d1ea0ae2f9007eba8da7c04bb5c37d16f77ab0afe7112",
    "schedule-create-response.v6.schema.json": "05a75fbdf45d03484521926ee15660cd97398e57b9d46c54f9da0678f0842db6",
}
_REFS = {
    "createRequest": "schedule-create-request.v6.schema.json",
    "createResponse": "schedule-create-response.v6.schema.json",
    "resolveRequest": "commands.v1.schema.json#/$defs/resolveRequest",
    "resolveResponse": "commands.v1.schema.json#/$defs/resolveResponse",
    "failure": "commands.v1.schema.json#/$defs/failure",
}


def scheduling_registry():
    """Extend (never mutate) the exact packaged v4 people/recurrence registry."""
    try:
        registry = PeopleContracts.packaged().registry
        root = resources.files("spine.contracts")
        documents = [command_schema()]
        for name, digest in _PINS.items():
            raw = _read(root, "subject-timezone-" + name)
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError("timezone scheduling schema mismatch")
            documents.append(json.loads(raw))
        for doc in documents:
            Draft202012Validator.check_schema(doc)
            registry = registry.with_resource(doc["$id"], Resource.from_contents(doc))
        if any(_references(doc, doc["$id"]) - registry.keys() for doc in documents):
            raise ValueError("timezone scheduling schema dependency missing")
        return registry
    except (OSError, ValueError, KeyError, TypeError, SchemaError) as exc:
        raise SpineValidationError("environment_failure:runtime_contracts", "Timezone scheduling schemas unavailable.") from exc


@lru_cache(maxsize=1)
def _validators() -> dict[str, Draft202012Validator]:
    registry = scheduling_registry()
    return {
        name: Draft202012Validator({"$ref": _BASE + path}, registry=registry, format_checker=FORMATS) for name, path in _REFS.items()
    }


# Defense in depth for the inherited open catalog subobjects. Check field
# names and structural discriminators, not user text, IDs or timezone labels.
_PRIVATE_FIELDS = frozenset(
    {
        "resolution_evidence",
        "evidence_json",
        "semantic_facts",
        "semantic_facts_json",
        "requested_basis",
        "selected_source",
        "reference_conversion",
        "preference_revision",
        "period_id",
        "target_period_id",
        "target_period_revision",
        "reference_period_id",
        "reference_period_revision",
    }
)


def _unavailable() -> SpineValidationError:
    return SpineValidationError("environment_failure:response", "Timezone scheduling result unavailable.")


def check_public(value: object) -> None:
    """Check a public scheduling projection or its allowlisted receipt facts before publication."""
    pending = [value]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            if (
                node.get("evidence_contract") == "spine.subject-timezone-resolution-evidence.v1"
                or node.get("time_basis") == "subject_local"
                or not _PRIVATE_FIELDS.isdisjoint(node)
                or ("preview_guard" in node and (node is not value or node.get("command") != "subject_timezone.resolve"))
            ):
                raise _unavailable()
            pending.extend(node.values())
        elif isinstance(node, (list, tuple)):
            pending.extend(node)


def validate(name: str, value: object, *, command: str | None = None) -> None:
    """For the shared failure shape the caller supplies the dispatch command, never the body command."""
    request = name in ("createRequest", "resolveRequest")
    if not request:
        check_public(value)
    try:
        valid = isinstance(value, dict) and _validators()[name].is_valid(value)
        if valid and isinstance(value, dict):
            # Restrict identifier/endpoint rules to the timezone fields. Inherited
            # v4 free text (a multiline summary, for example) may end in a newline.
            if request:
                proposed = value["proposed_create"] if name == "resolveRequest" else value
                valid = wire_strings(proposed["scheduled_time"])
            elif name == "resolveResponse":
                valid = wire_strings(value)
    except RecursionError:
        valid = False
    if not valid or (command is not None and (not isinstance(value, dict) or value.get("command") != command)):
        if request:
            raise SpineValidationError("invalid_request", "Invalid subject timezone request.")
        raise _unavailable()
