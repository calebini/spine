"""Pinned request/response validators for the trusted-local task-completion family."""

import hashlib
import json
from collections.abc import Mapping
from datetime import datetime
from functools import lru_cache
from importlib import resources
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from spine.core.errors import SpineValidationError

PINS_SHA256 = "f768a90642136a74c72dd07487a5ae18dc5921a4dea3812a2fdaf44e797ad16d"
_FORMATS = FormatChecker()


@_FORMATS.checks("date-time", raises=ValueError)
def _valid_datetime(value: object) -> bool:
    # Schema patterns own the wire syntax. Validate the calendar even in an
    # offline installation without jsonschema's optional RFC 3339 dependency.
    return not isinstance(value, str) or datetime.fromisoformat(value).tzinfo is not None


@lru_cache(maxsize=1)
def _validators() -> dict[tuple[str, str], Draft202012Validator]:
    # Only the compiled digest determines which local bytes may be loaded.
    # Passing our own registry prevents jsonschema's default remote retrieval.
    root = resources.files("spine.contracts")
    try:
        raw = root.joinpath("task_completion", "pins.v1.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != PINS_SHA256:
            raise ValueError("package pins differ")
        pins = json.loads(raw)
        registry: Registry = Registry()
        for uri, entry in pins["documents"].items():
            raw = root.joinpath(*entry["resource"].split("/")).read_bytes()
            if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
                raise ValueError("pinned resource differs")
            schema = json.loads(raw)
            if schema["$id"] != uri:
                raise ValueError("document URI differs")
            registry = registry.with_resource(uri, Resource.from_contents(schema))
        validators = {}
        for cmd, refs in pins["commands"].items():
            for kind, ref in refs.items():
                registry.resolver().lookup(ref)  # fail closed before accepting this package
                validators[cmd, kind] = Draft202012Validator({"$ref": ref}, registry=registry, format_checker=_FORMATS)
        return validators
    except Exception as exc:
        raise SpineValidationError("environment_failure:runtime_contracts", "task-completion schemas unavailable or mismatched") from exc


def _validator(command: str, kind: str) -> Draft202012Validator:
    try:
        return _validators()[command, kind]
    except KeyError as exc:
        raise SpineValidationError("environment_failure:runtime_contracts", "no task-completion contract for command") from exc


def response_validator(command: str) -> Draft202012Validator:
    """Release/contract checks only; never reject a mutation after its commit."""
    return _validator(command, "response")


def validate_request(command: str, request: Mapping[str, Any]) -> None:
    error = next(_validator(command, "request").iter_errors(request), None)
    if error is None:
        return
    path = list(error.absolute_path)
    if isinstance(error.instance, dict):
        if error.validator == "additionalProperties":
            extra = sorted(set(error.instance) - set(error.schema.get("properties", {})))
            if extra:
                path.append(extra[0])
        elif error.validator == "required":
            missing = sorted(set(error.validator_value) - set(error.instance))
            if missing:
                path.append(missing[0])
    field = ".".join(str(p) for p in path) or "request"
    raise SpineValidationError("invalid_request:" + field, "Request does not match the selected task-completion contract.")
