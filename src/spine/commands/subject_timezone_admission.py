"""Out-of-band bindings for the trusted-local timezone adapter, not an authentication protocol."""

from dataclasses import dataclass

from spine.commands.subject_timezone_keys import TimezoneKeys, load_config
from spine.commands.subject_timezones import ManagementAccess
from spine.core.errors import SpineValidationError

ACCESS = "spine.subject-timezone-access.v1"


def denied() -> SpineValidationError:
    return SpineValidationError("access_denied", "Subject timezone access denied.")


@dataclass(frozen=True)
class Admission:
    ledger_id: str
    access: ManagementAccess
    account_id: str | None = None
    create_owner: dict[str, str] | None = None
    key_path: str | None = None
    keys: TimezoneKeys | None = None

    def current_keys(self) -> TimezoneKeys:
        # A committed retry must not need a still-valid preview key or guard.
        keys = self.keys or load_config(self.key_path or "", self.ledger_id)
        if keys.ledger_instance_id != self.ledger_id:
            raise denied()
        return keys


def _identifier(value: object) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 256 and not any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value)


def _owner(scope: dict[str, str]) -> bool:
    key = "owner_subject_id" if scope.get("owner_kind") == "subject" else "owner_group_id"
    return scope.get("owner_kind") in ("subject", "subject_group") and scope.keys() == {"owner_kind", key} and _identifier(scope[key])


def load_admission(path: str, ledger_id: str, key_path: str | None) -> Admission:
    from spine.commands.subject_timezone_keys import read_private_object

    try:
        record = read_private_object(path)
    except SpineValidationError:
        raise denied() from None
    fields = {"contract_version", "ledger_instance_id", "actor_subject_id", "mode"}
    if (
        record.get("contract_version") != ACCESS
        or record.get("ledger_instance_id") != ledger_id
        or not _identifier(record.get("actor_subject_id"))
    ):
        raise denied()
    mode = record.get("mode")
    actor = record["actor_subject_id"]
    if mode in ("trusted_operator", "self") and record.keys() == fields:
        return Admission(ledger_id, ManagementAccess(actor, trusted_operator=mode == "trusted_operator"), key_path=key_path)
    if mode == "selected_account" and record.keys() == fields | {"account_id", "create_owner"}:
        owner = record["create_owner"]
        if _identifier(record["account_id"]) and isinstance(owner, dict) and _owner(owner):
            return Admission(ledger_id, ManagementAccess(actor), record["account_id"], owner, key_path)
    raise denied()
