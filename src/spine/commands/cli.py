"""CLI adapter for the Spine agent command contract."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from spine.commands.compact import compact_schedule_response
from spine.commands.context import CommandContext
from spine.commands.core import handle
from spine.commands.registry import MVP_COMMANDS, WRITE_COMMANDS, missing_runtime_contract_versions
from spine.core.errors import SpineValidationError
from spine.ledger.preflight import verify_runtime_schema
from spine.ledger.sqlite import connect

EXIT_BY_ERROR = {
    "invalid_request": 2,
    "unsupported_command": 2,
    "unsupported_field": 2,
    "missing_required_field": 2,
    "invalid_timestamp": 2,
    "wrong_item_type": 2,
    "invalid_state_transition": 2,
    "referenced_row_not_found": 4,
    "stale_version": 5,
    "semantic_conflict": 6,
    "stale_cursor": 6,
    "environment_failure": 7,
    "facet_schema_invalid": 2,
    "facet_value_invalid": 2,
    "facet_binding_conflict": 6,
    "facet_archetype_conflict": 6,
    "facet_schema_retired": 2,
    "facet_reference_unavailable": 4,
    "unsupported_contract_version": 2,
    "rendering_definition_invalid": 2,
    "rendering_definition_retired": 2,
    "rendering_disclosure_unavailable": 4,
    "rendering_disclosure_scope_mismatch": 6,
}

_TIMEZONE_EXITS = {
    **EXIT_BY_ERROR,
    "access_denied": 4,
    "version_conflict": 5,
    "command_id_conflict": 6,
    "period_conflict": 6,
    "stale_preview": 6,
    "resource_limit": 7,
    "date_required": 2,
    "time_unresolved": 2,
}


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if not args.db:
        _dump({"ok": False, "error": {"code": "invalid_request", "message": "--db is required", "field": "db"}}, pretty=args.pretty)
        return 3
    if not args.command_words:
        _dump(
            {"ok": False, "error": {"code": "unsupported_command", "message": "command is required", "field": "command"}},
            pretty=args.pretty,
        )
        return 2
    command = ".".join(args.command_words)
    if command in {"subject_timezone.travel.propose", "subject_timezone.travel.decide"}:
        # Isolated schema-28 pilot only. Never dispatch through the generic
        # registry, subject_timezone.update or an operator fallback.
        if (
            not args.openclaw_whatsapp
            or args.input != "-"
            or args.compact
            or args.dry_run
            or args.if_absent
            or args.generate_command_id
            or args.item_id is not None
            or args.include is not None
            or args.delivery_target_default
        ):
            return _timezone_denied(command, args.pretty)
        try:
            from spine.commands.travel_cli import run
            from spine.core.trusted_agent_travel_contracts import MAX_BYTES

            private = run(command, args.db, os.environ["SPINE_TRAVEL_CLI_CONFIG"], sys.stdin.buffer.read(MAX_BYTES + 1))
        except Exception:
            return _timezone_denied(command, args.pretty)
        _dump(private, pretty=args.pretty)
        return 0
    if command not in MVP_COMMANDS:
        response = {"ok": False, "error": {"code": "unsupported_command", "message": f"unsupported command: {command}", "field": "command"}}
        if _is_dotted_command(command):
            response["command"] = command
        _dump(response, pretty=args.pretty)
        return 2
    missing_contracts = missing_runtime_contract_versions(command)
    if missing_contracts:
        _dump(
            {
                "ok": False,
                "command": command,
                "error": {
                    "code": "environment_failure",
                    "message": f"missing required runtime contracts: {', '.join(missing_contracts)}",
                    "field": "runtime_contracts",
                },
            },
            pretty=args.pretty,
        )
        return 7
    if args.if_absent and command != "reminder.create":
        _dump(
            {
                "ok": False,
                "command": command,
                "error": {
                    "code": "unsupported_field",
                    "message": "--if-absent is only supported for reminder.create",
                    "field": "if_absent",
                },
            },
            pretty=args.pretty,
        )
        return 2
    if (args.item_id is not None or args.include is not None) and command != "schedule.show":
        _dump(
            {
                "ok": False,
                "command": command,
                "error": {
                    "code": "unsupported_field",
                    "message": "--item-id and --include are only supported for schedule.show",
                    "field": "item_id" if args.item_id is not None else "include",
                },
            },
            pretty=args.pretty,
        )
        return 2
    if args.compact and command not in {"schedule.create", "schedule.show"}:
        _dump(
            {
                "ok": False,
                "command": command,
                "error": {
                    "code": "unsupported_field",
                    "message": "--compact is only supported for schedule.create and schedule.show",
                    "field": "compact",
                },
            },
            pretty=args.pretty,
        )
        return 2
    try:
        direct_schedule_show = command == "schedule.show" and (args.item_id is not None or args.include is not None)
        from spine.commands.facets import CONTRACTS as FACET_COMMANDS
        from spine.commands.registry import timezone_request
        from spine.commands.rendering_catalog import COMMANDS as RENDERING_COMMANDS

        request = (
            {}
            if args.input == "-" and (command == "system.info" or direct_schedule_show)
            else _load_request(
                args.input,
                facet=command in FACET_COMMANDS or command.startswith("schedule.related_task_rule."),
                rendering=command in RENDERING_COMMANDS,
                timezone=command.startswith("subject_timezone.") or command in {"web_access.plan", "web_access.apply"},
                people=command in {"people.list", "item.people.show", "item.people.update", "schedule.create", "schedule.update"},
            )
        )
        timezone = timezone_request(command, request)
        if timezone:
            if args.openclaw_whatsapp:
                return _timezone_denied(command, args.pretty)
            if args.compact or args.generate_command_id or (args.dry_run and command in {"subject_timezone.update", "web_access.apply"}):
                _dump(
                    {"ok": False, "command": command, "error": {"code": "invalid_request", "message": "Unsupported timezone option."}},
                    pretty=args.pretty,
                )
                return 2
            _check_timezone_json(request)
        if args.item_id is not None:
            if "item_id" in request:
                raise CliPreflightError("invalid_request", "--item-id conflicts with input item_id", "item_id")
            request["item_id"] = args.item_id
        if args.include is not None:
            if "include" in request:
                raise CliPreflightError("invalid_request", "--include conflicts with input include", "include")
            request["include"] = _schedule_show_include(args.include)
        if args.compact and command == "schedule.show":
            raw_include = request.get("include", ["policies", "work", "attempts"])
            if isinstance(raw_include, list):
                request["include"] = sorted((set(raw_include) | {"policies", "work"}) - {"attempts", "notification_profile"})
        if args.if_absent:
            request = {**request, "if_absent": True}
        if args.generate_command_id:
            if "command_id" in request:
                _dump(
                    {
                        "ok": False,
                        "command": command,
                        "error": {
                            "code": "invalid_request",
                            "message": "--generate-command-id requires command_id to be omitted",
                            "field": "command_id",
                        },
                    },
                    pretty=args.pretty,
                )
                return 2
            request = {**request, "command_id": _generated_command_id(command, request, args.db)}
        delivery_target_defaults = _delivery_target_defaults(args.delivery_target_default)
        from spine.commands.facet_runtime import load_cursor_config
        from spine.commands.facets import PAGES
        from spine.commands.facets import WRITES as FACET_WRITES

        cursor_config = None
        recurring = command.startswith("schedule.related_task_rule.")
        if (command in PAGES or recurring) and os.environ.get("SPINE_FACET_CURSOR_CONFIG"):
            cursor_config = load_cursor_config(os.environ["SPINE_FACET_CURSOR_CONFIG"])
        rendering_cursor_config = None
        if command in {"notification_rendering_definition.list", "notification_rendering_disclosure.list"}:
            from spine.commands.rendering_runtime import load_cursor_config as load_rendering_config

            rendering_cursor_config = load_rendering_config(os.environ.get("SPINE_RENDERING_CURSOR_CONFIG", ""))
        people_cursor_config = None
        if command == "people.list":
            from spine.commands.people_runtime import load_cursor_config as load_people_config

            people_cursor_config = load_people_config(os.environ.get("SPINE_PEOPLE_CURSOR_CONFIG", ""))
        from spine.commands.people_candidate import accepts as people_request
        from spine.commands.rendering_candidate import accepts as rendering_request
        from spine.commands.task_completion_runtime import accepts as task_completion_request

        connection = _open_ledger(
            args.db,
            writable=command in WRITE_COMMANDS
            and (
                not args.dry_run
                or timezone
                or recurring
                or command in FACET_WRITES
                or rendering_request(command, request)
                or people_request(command, request)
                or task_completion_request(command, request)
            ),
        )
    except SpineValidationError as exc:
        code, _, field = exc.code.partition(":")
        _dump(
            {
                "ok": False,
                "command": command,
                "error": {"code": code, "message": exc.message, "field": field or "request"},
                **({"dry_run": True} if args.dry_run and command in FACET_COMMANDS else {}),
            },
            pretty=args.pretty,
        )
        return EXIT_BY_ERROR.get(code, 2)
    except CliPreflightError as exc:
        _dump(
            {
                "ok": False,
                "command": command,
                "error": {"code": exc.code, "message": exc.message, "field": exc.field},
                **({"dry_run": True} if args.dry_run and command in FACET_COMMANDS else {}),
            },
            pretty=args.pretty,
        )
        return 3
    try:
        admission = None
        if timezone:
            from spine.commands.subject_timezone_admission import load_admission
            from spine.ledger.identity import read_ledger_instance_id

            try:
                admission = load_admission(
                    os.environ.get("SPINE_SUBJECT_TIMEZONE_ACCESS_CONFIG", ""),
                    read_ledger_instance_id(connection),
                    os.environ.get("SPINE_SUBJECT_TIMEZONE_KEY_CONFIG"),
                )
            except SpineValidationError:
                return _timezone_denied(command, args.pretty)
        context = CommandContext(
            ledger=connection,
            ledger_path=str(Path(args.db).expanduser()),
            dry_run=args.dry_run,
            transport_metadata={"adapter": "cli"},
            adapter_bindings=_adapter_bindings(args),
            delivery_target_defaults=delivery_target_defaults,
            facet_cursor_config=cursor_config,
            rendering_cursor_config=rendering_cursor_config,
            people_cursor_config=people_cursor_config,
            subject_timezone_admission=admission,
        )
        response = handle(command, request, context)
        if args.compact and response.get("ok") is True:
            response = compact_schedule_response(response)
    except Exception as exc:  # pragma: no cover - final transport fallback
        message = "Timezone command unavailable." if timezone else str(exc)
        response = {"ok": False, "command": command, "error": {"code": "runtime_failure", "message": message}}
    finally:
        connection.close()
    _dump(response, pretty=args.pretty)
    if response.get("ok") is True:
        return 0
    error = response.get("error")
    code = error.get("code") if isinstance(error, Mapping) else "runtime_failure"
    return (_TIMEZONE_EXITS if timezone else EXIT_BY_ERROR).get(str(code), 1)


def _timezone_denied(command: str, pretty: bool) -> int:
    _dump(
        {"ok": False, "command": command, "error": {"code": "access_denied", "message": "Subject timezone access denied."}},
        pretty=pretty,
    )
    return _TIMEZONE_EXITS["access_denied"]


class CliPreflightError(Exception):
    def __init__(self, code: str, message: str, field: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="spine-command",
        epilog=(
            "Facet-aware rendering: notification_rendering_definition create/publish/retire/show/list; "
            "notification_rendering_disclosure provision/revoke/show/list (v1 exact IDs or v2 attached fields). "
            "Select spine.schedule-show.v2, "
            "spine.schedule-create.v3, spine.schedule-update.v3 or spine.notification-profiles.v2 in request contract_version. "
            "Catalog list commands require protected SPINE_RENDERING_CURSOR_CONFIG."
            " People: people list, item people show/update; scheduling people use spine.schedule-create.v4 or "
            "spine.schedule-update.v4. People listing requires protected SPINE_PEOPLE_CURSOR_CONFIG. "
            "Existing local schedule/agenda/occurrence reads and compact projections are unchanged. "
            "Trusted-local subject_timezone update/show/resolve/display, spine.schedule-create.v6 and operator "
            "web_access plan/apply v4 require private SPINE_SUBJECT_TIMEZONE_ACCESS_CONFIG. "
            "Set SPINE_SUBJECT_TIMEZONE_KEY_CONFIG for timezone cursors and preview guards."
        ),
    )
    parser.add_argument("command_words", nargs="*")
    parser.add_argument("--db")
    parser.add_argument("--input", default="-")
    parser.add_argument("--pretty", action="store_true")
    parser.add_argument("--compact", action="store_true", help="project schedule.create or schedule.show as a compact operator receipt")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--if-absent", action="store_true")
    parser.add_argument("--generate-command-id", action="store_true")
    parser.add_argument("--item-id", help="schedule.show item identity; may be used without --input")
    parser.add_argument(
        "--include",
        help=(
            "schedule.show comma-separated detail sets: "
            "policies, work, attempts, relations, temporal_bindings, primary_location, notification_profile"
        ),
    )
    parser.add_argument("--openclaw-whatsapp", action="store_true")
    parser.add_argument(
        "--delivery-target-default",
        action="append",
        default=[],
        metavar="KEY=DELIVERY_TARGET_ID",
        help="bind one named schedule.create delivery-target default; may be repeated",
    )
    return parser


def _delivery_target_defaults(values: Sequence[str]) -> dict[str, str | list[str]]:
    result: dict[str, str | list[str]] = {}
    for value in values:
        key, separator, target_id = value.partition("=")
        if separator == "" or key == "" or target_id == "":
            raise CliPreflightError(
                "invalid_request",
                "--delivery-target-default must use KEY=DELIVERY_TARGET_ID",
                "delivery_target_default",
            )
        current = result.get(key)
        if current is None:
            result[key] = target_id
        elif isinstance(current, str):
            result[key] = [current, target_id]
        else:
            current.append(target_id)
    return result


def _schedule_show_include(value: str) -> list[str]:
    values = value.split(",")
    allowed = {
        "policies",
        "work",
        "attempts",
        "relations",
        "temporal_bindings",
        "primary_location",
        "notification_profile",
    }
    if not values or any(candidate not in allowed for candidate in values):
        raise CliPreflightError(
            "invalid_request",
            (
                "--include must be a comma-separated subset of "
                "policies,work,attempts,relations,temporal_bindings,primary_location,notification_profile"
            ),
            "include",
        )
    if len(values) != len(set(values)):
        raise CliPreflightError("invalid_request", "--include values must be unique", "include")
    return values


def _check_timezone_json(request: dict[str, Any]) -> None:
    # json.loads accepts non-JSON NaN/Infinity and escaped lone surrogates.
    # The timezone family has no floating-point fields.
    pending: list[Any] = [request]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            pending.extend(value.keys())
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, float) or (isinstance(value, str) and any(0xD800 <= ord(c) <= 0xDFFF for c in value)):
            raise CliPreflightError("invalid_request", "Invalid timezone JSON value.", "input")


def _load_request(
    input_ref: str, *, facet: bool = False, rendering: bool = False, people: bool = False, timezone: bool = False
) -> dict[str, Any]:
    try:
        if facet or rendering or people or timezone:
            maximum = 32768 if rendering else 1024 * 1024
            family = "rendering" if rendering else "people" if people else "timezone/provisioning" if timezone else "facet"
            if input_ref == "-":
                text = sys.stdin.read(maximum + 1)
            else:
                with Path(input_ref).open(encoding="utf-8") as stream:
                    text = stream.read(maximum + 1)
            from spine.core.facets import parse_object

            if len(text.encode("utf-8")) > maximum:
                raise SpineValidationError("environment_failure:capacity", f"{family} request capacity exceeded")
            try:
                return parse_object(text or "{}", maximum=maximum)
            except SpineValidationError as exc:
                if timezone:
                    raise CliPreflightError("invalid_request", "Invalid JSON input.", "input") from exc
                raise SpineValidationError("invalid_request:request", f"invalid {family} request JSON") from exc
        text = sys.stdin.read() if input_ref == "-" else Path(input_ref).read_text(encoding="utf-8")
    except UnicodeError as exc:
        raise CliPreflightError("invalid_request", "Invalid UTF-8 input.", "input") from exc
    except OSError as exc:
        raise CliPreflightError("invalid_request", str(exc), "input") from exc
    try:
        value = json.loads(text or "{}")
    except json.JSONDecodeError as exc:
        raise CliPreflightError("invalid_request", str(exc), "input") from exc
    if not isinstance(value, dict):
        raise CliPreflightError("invalid_request", "input JSON must be an object", "input")
    return value


def _open_ledger(db: str, *, writable: bool):
    path = Path(db).expanduser()
    if not path.exists():
        raise CliPreflightError("invalid_request", "ledger database does not exist", "db")
    if writable:
        if not os.access(path, os.W_OK) or not os.access(path.parent, os.W_OK):
            raise CliPreflightError("invalid_request", "ledger database is not writable", "db")
    else:
        if not os.access(path, os.R_OK):
            raise CliPreflightError("invalid_request", "ledger database is not readable", "db")
    connection = connect(path)
    try:
        verify_runtime_schema(connection)
    except Exception as exc:
        connection.close()
        raise CliPreflightError("invalid_request", str(exc), "db") from exc
    return connection


def _adapter_bindings(args: argparse.Namespace) -> dict[str, object]:
    if not args.openclaw_whatsapp:
        return {}
    return {"openclaw": {"binding_name": "openclaw", "channel": "whatsapp", "configured": True}}


def _is_dotted_command(command: str) -> bool:
    parts = command.split(".")
    return len(parts) == 2 and all(part.isalpha() for part in parts)


def _generated_command_id(command: str, request: Mapping[str, Any], db: str) -> str:
    from spine.core.hashing import hash_canonical_json

    payload = {
        "derivation_version": "spine.cli-command-id.v1",
        "command": command,
        "db_path": _lexical_db_path(db),
        "request": {key: value for key, value in request.items() if key != "command_id"},
    }
    return "cmd_" + hash_canonical_json(payload)


def _lexical_db_path(db: str) -> str:
    expanded = os.path.expanduser(db)
    if os.path.isabs(expanded):
        return os.path.normpath(expanded)
    return os.path.normpath(os.path.join(os.getcwd(), expanded))


def _dump(response: Mapping[str, Any], *, pretty: bool) -> None:
    json.dump(response, sys.stdout, indent=2 if pretty else None, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    raise SystemExit(main())
