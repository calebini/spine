"""Trusted-local admission to the exact lifecycle reminder successor selectors."""

from collections.abc import Mapping

from spine import IMPLEMENTED_LEDGER_SCHEMA_VERSION
from spine.core.command_errors import error, validation_error
from spine.core.errors import SpineValidationError
from spine.core.task_completion_contracts import SELECTORS
from spine.ledger.preflight import current_schema_version


def accepts(command, request) -> bool:
    return command in SELECTORS and isinstance(request, Mapping) and request.get("contract_version") == SELECTORS[command]


def execute(command, request, context):
    from spine.commands import task_completion_authoring, task_completion_composites, task_completion_reads
    from spine.commands.registry import missing_runtime_contract_versions
    from spine.commands.task_completion_contracts import validate_request
    from spine.services.task_completion_materialization import materialize, trusted_clock
    from spine.services.task_completion_opportunities import read_opportunities

    if context.transport_metadata not in ({}, {"adapter": "cli"}) or context.rendering_authoring or context.people_authoring:
        return error(command, "unsupported_contract_version", "Task-completion selectors are trusted-local only.", "contract_version")
    if current_schema_version(context.ledger) != IMPLEMENTED_LEDGER_SCHEMA_VERSION or missing_runtime_contract_versions(command):
        return error(command, "environment_failure", "Task-completion runtime contracts or storage unavailable.", "runtime_contracts")
    try:
        validate_request(command, request)
    except SpineValidationError as exc:
        return validation_error(command, exc)
    if command.startswith("reminder."):
        return task_completion_authoring.execute(command, request, context)
    if command == "notification.opportunities":
        return read_opportunities(context, request)
    if command == "notification_work.materialize":
        return materialize(context, request)
    if command == "schedule.create":
        return task_completion_composites.create(request, context, now=trusted_clock)
    if command == "schedule.update":
        return task_completion_composites.update(request, context, now=trusted_clock)
    return task_completion_reads.show(context, request)
