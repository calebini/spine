"""Existing command value checks shared without changing family error precedence.

These are scalar checks, not a request codec or an admission boundary.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from spine.core.errors import SpineValidationError

UTC_Z_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_UTC_Z_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def require_non_empty(name: str, value: str) -> None:
    if not isinstance(value, str) or len(value) == 0:
        raise SpineValidationError("invalid_item_create_input", f"{name} must be a non-empty string")


def require_utc_z(name: str, value: str) -> str:
    """Require Spine's canonical lexicographically sortable UTC timestamp string."""

    require_non_empty(name, value)
    if _UTC_Z_PATTERN.fullmatch(value) is None:
        raise SpineValidationError(
            "invalid_utc_timestamp",
            f"{name} must be formatted as YYYY-MM-DDTHH:MM:SSZ",
        )
    try:
        datetime.strptime(value, UTC_Z_FORMAT)
    except ValueError as exc:
        raise SpineValidationError(
            "invalid_utc_timestamp",
            f"{name} must be a valid UTC timestamp formatted as YYYY-MM-DDTHH:MM:SSZ",
        ) from exc
    return value


def check_fields(command: str, request: Mapping[str, Any], allowed: set[str]) -> None:
    for key in request:
        if key not in allowed:
            raise SpineValidationError(f"unsupported_field:{key}", f"unsupported field for {command}: {key}")


def required_str(request: Mapping[str, Any], field: str) -> str:
    value = request.get(field)
    if not isinstance(value, str) or value == "":
        raise SpineValidationError(f"missing_{field}", f"{field} must be a non-empty string")
    return value


def timestamp(request: Mapping[str, Any], field: str) -> str:
    value = required_str(request, field)
    try:
        return require_utc_z(field, value)
    except SpineValidationError as exc:
        raise SpineValidationError(f"invalid_timestamp_{field}", exc.message) from exc


def object_value(value: object, field: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise SpineValidationError(f"invalid_request:{field}", f"{field} must be an object")
    return dict(value)


def exact_fields(value: Mapping[str, Any], allowed: set[str], field: str) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise SpineValidationError(
            f"unsupported_field:{field}.{unknown[0]}",
            f"unsupported field for {field}: {unknown[0]}",
        )


def required_string(value: Mapping[str, Any], key: str, field: str) -> str:
    result = value.get(key)
    if not isinstance(result, str) or result == "":
        raise SpineValidationError(f"invalid_request:{field}", f"{field} must be a non-empty string")
    return result


def optional_string(value: Mapping[str, Any], key: str, field: str) -> str | None:
    result = value.get(key)
    if result is None:
        return None
    if not isinstance(result, str):
        raise SpineValidationError(f"invalid_request:{field}", f"{field} must be a string")
    return result


def enum_value(value: Any, field: str, allowed: set[str]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise SpineValidationError(f"unsupported_{field}", f"{field} must be one of {sorted(allowed)}")
    return value
