"""Public error envelopes shared across Spine command families and internal evaluations."""

from typing import Any

from spine.core.errors import SpineValidationError


def error(command: str, code: str, message: str, field: str | None = None) -> dict[str, Any]:
    error = {"code": code, "message": message}
    if field is not None:
        error["field"] = field
    return {"ok": False, "command": command, "error": error}


def validation_error(command: str, exc: SpineValidationError) -> dict[str, Any]:
    code = exc.code
    public, _, field = code.partition(":")
    if command == "facet_schema.revision.show" and public == "missing_required_field":
        return error(command, public, exc.message, field)
    if code == "access_denied:owner_scope":
        return error(command, public, exc.message, field)
    if public in {
        "facet_schema_invalid",
        "facet_value_invalid",
        "facet_binding_conflict",
        "facet_archetype_conflict",
        "facet_schema_retired",
        "facet_reference_unavailable",
        "wrong_item_type",
        "unsupported_contract_version",
    }:
        return error(command, public, exc.message, field or "request")
    if code.startswith("runtime_failure:"):
        return error(command, "runtime_failure", exc.message)
    if code.startswith("environment_failure:"):
        return error(command, "environment_failure", exc.message, code.split(":", 1)[1])
    if code.startswith("referenced_row_not_found:"):
        return error(command, "referenced_row_not_found", exc.message, code.split(":", 1)[1])
    if code.startswith("semantic_conflict:"):
        return error(command, "semantic_conflict", exc.message, code.split(":", 1)[1])
    if code.startswith("invalid_request:"):
        return error(command, "invalid_request", exc.message, code.split(":", 1)[1])
    if code == "recurrence_not_configured":
        return error(command, "invalid_request", exc.message, "item_id")
    if code == "unsupported_recurrence_item":
        return error(command, "invalid_request", exc.message, "item_id")
    if code.startswith("unsupported_field:"):
        return error(command, "unsupported_field", exc.message, code.split(":", 1)[1])
    if code.startswith("unsupported_patch."):
        return error(command, "unsupported_field", exc.message, "patch." + code.split(".", 1)[1])
    if code.startswith("invalid_patch."):
        return error(command, "invalid_request", exc.message, "patch." + code.split(".", 1)[1])
    if code.startswith("stale_version:"):
        return error(command, "stale_version", exc.message, code.split(":", 1)[1])
    if code.startswith("stale_cursor:"):
        return error(command, "stale_cursor", exc.message, code.split(":", 1)[1])
    if code.startswith("invalid_state_transition:"):
        return error(command, "invalid_state_transition", exc.message, code.split(":", 1)[1])
    if code.startswith("wrong_type:"):
        _, expected, actual = code.split(":")
        return wrong_type(command, "", expected, actual)
    if code.startswith("anchor_not_found:"):
        return error(command, "referenced_row_not_found", exc.message, code.split(":", 1)[1])
    if code.startswith("subject_role_subject_not_found:"):
        return error(command, "referenced_row_not_found", exc.message, code.split(":", 1)[1])
    if code == "actor_not_found":
        return error(command, "referenced_row_not_found", exc.message, "actor_subject_id")
    if code == "subject_not_found":
        return error(command, "referenced_row_not_found", exc.message, "subject_id")
    if code in {"item_not_found", "anchor_not_found"}:
        return error(command, "referenced_row_not_found", exc.message, "item_id")
    if code in {"command_id_reuse", "incompatible_replay"}:
        return error(command, "semantic_conflict", exc.message, "command_id")
    if code in {"item_relation_rejected"}:
        return error(command, "semantic_conflict", exc.message, "relation")
    if code == "archived_item":
        return error(command, "invalid_state_transition", exc.message, "status")
    if code.startswith("invalid_timestamp"):
        field = code.removeprefix("invalid_timestamp").removeprefix("_")
        return error(command, "invalid_timestamp", exc.message, field or None)
    if code.startswith("missing_"):
        field = code.removeprefix("missing_")
        return error(command, "missing_required_field", exc.message, field)
    if code.startswith("invalid_"):
        field = code.removeprefix("invalid_")
        return error(command, "invalid_request", exc.message, field)
    if code.startswith("unsupported_"):
        field = code.removeprefix("unsupported_")
        public_code = "unsupported_field" if field in {"relation_type", "channel", "item_type", "status"} else "invalid_request"
        return error(command, public_code, exc.message, field)
    if code in {"item_type_mismatch"}:
        return error(command, "wrong_item_type", exc.message, "item_id")
    if code.startswith("invalid_") or "transition" in code:
        return error(command, "invalid_state_transition", exc.message, "status")
    return error(command, "invalid_request", exc.message, "request")


def wrong_type(command: str, item_id: str, expected: str, actual: str) -> dict[str, Any]:
    return error(command, "wrong_item_type", f"expected {expected} item but found {actual}", "item_id")
