"""Trusted-local timezone routing. No caller selection from request JSON or chat."""

import sqlite3
from collections.abc import Mapping
from typing import Any

from spine import IMPLEMENTED_LEDGER_SCHEMA_VERSION
from spine.commands import subject_timezones
from spine.commands.context import CommandContext
from spine.commands.registry import missing_runtime_contract_versions
from spine.commands.subject_timezone_admission import Admission, denied
from spine.commands.subject_timezone_display import display
from spine.commands.subject_timezone_package import validate
from spine.core.errors import SpineValidationError
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.preflight import current_schema_version
from spine.ledger.transactions import LedgerConnection
from spine.web import timezone_provisioning
from spine.web.errors import WebError

_MESSAGES = {
    "access_denied": "Subject timezone access denied.",
    "invalid_request": "Invalid subject timezone request.",
    "date_required": "Please specify a calendar date.",
    "time_unresolved": "Specify a different time, an explicit zone or an exact instant.",
    "stale_preview": "Resolve the request again before scheduling.",
    "stale_cursor": "Restart the timezone listing.",
    "period_conflict": "Conflicting timezone period.",
    "command_id_conflict": "Command identity conflict.",
    "version_conflict": "Stale subject timezone revision.",
    "resource_limit": "Timezone request limit exceeded.",
}


def _dispatch(command: str, request: dict[str, Any], context: CommandContext) -> dict[str, Any]:
    db, caller = context.ledger, context.subject_timezone_admission
    if not isinstance(db, LedgerConnection) or db.in_transaction or current_schema_version(db) != IMPLEMENTED_LEDGER_SCHEMA_VERSION:
        raise SpineValidationError("environment_failure", "Timezone storage unavailable.")
    if missing_runtime_contract_versions(command):
        raise SpineValidationError("environment_failure", "Timezone contracts unavailable.")
    if (
        context.transport_metadata not in ({}, {"adapter": "cli"})
        or context.adapter_bindings
        or context.people_authoring
        or context.rendering_authoring
        or not isinstance(caller, Admission)
        or caller.ledger_id != read_ledger_instance_id(db)
        or caller.access.trusted_operator
        and caller.account_id is not None
    ):
        raise denied()
    if context.dry_run and command in {"subject_timezone.update", "web_access.apply"}:
        raise SpineValidationError("invalid_request", "Unsupported dry run.")
    access = caller.access
    if command in {"web_access.plan", "web_access.apply"}:
        if not access.trusted_operator:
            raise denied()
        operation = timezone_provisioning.plan if command == "web_access.plan" else timezone_provisioning.apply
        return operation(db, request, access=access)
    if command in {"subject_timezone.show", "subject_timezone.update"}:
        # Management has its own self/operator authority. A use-only account
        # binding must never double as a management credential.
        if caller.account_id is not None:
            raise denied()
        if command == "subject_timezone.show":
            return subject_timezones.show(db, request, access=access, cursor_key=caller.current_keys().cursor_key)
        return subject_timezones.update(db, request, access=access)
    if command == "subject_timezone.display":
        return display(db, request, access=access, account_id=caller.account_id)
    from spine.commands import subject_timezone_schedule

    return subject_timezone_schedule.execute(db, command, request, context, caller)


def execute(command: str, request: Mapping[str, Any], context: CommandContext) -> dict[str, Any]:
    """Never interpolate private source facts or provider diagnostics into a failure."""
    try:
        return _dispatch(command, dict(request), context)
    except WebError as exc:
        if command in {"web_access.plan", "web_access.apply"}:
            return {"ok": False, "command": command, "error": {"code": exc.code, "message": exc.code.replace("_", " ")}}
        code = "access_denied"
    except SpineValidationError as exc:
        code = exc.code.partition(":")[0]
        if code in {"environment_failure", "runtime_failure"}:
            code = "environment_failure"
        elif code not in _MESSAGES:
            code = "invalid_request"
    except (sqlite3.Error, ImportError, KeyError, ValueError, TypeError, RecursionError, OverflowError):
        code = "environment_failure"
    result = {"ok": False, "command": command, "error": {"code": code, "message": _MESSAGES.get(code, "Timezone operation unavailable.")}}
    if code in _MESSAGES and not command.startswith("web_access."):
        validate("failure", result, command=command)
    return result
