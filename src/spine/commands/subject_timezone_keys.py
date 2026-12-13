"""Ledger-local, domain-separated keys for timezone cursors and preview guards."""

import hmac
import json
import os
import re
import stat
from dataclasses import dataclass, field
from typing import Any, Never

from spine.core.canonical_json import canonical_json_bytes
from spine.core.errors import SpineValidationError
from spine.services.subject_timezone_resolution import PeriodKey, Resolution

CONTRACT = "spine.subject-timezone-keys.v1"
_FIELDS = {"contract_version", "key_id", "key_generation", "ledger_instance_id", "secret_hex"}
_MAX_BYTES = 8192


def _unavailable() -> SpineValidationError:
    return SpineValidationError("environment_failure:subject_timezone_keys", "Subject timezone key configuration unavailable.")


@dataclass(frozen=True, slots=True)
class TimezoneKeys:
    key_id: str
    key_generation: str
    ledger_instance_id: str
    secret: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if (
            not isinstance(self.secret, bytes)
            or not 32 <= len(self.secret) <= 64
            or not isinstance(self.ledger_instance_id, str)
            or not re.fullmatch(r"ledger_instance_[a-f0-9]{64}", self.ledger_instance_id)
            or any(not isinstance(s, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", s) for s in (self.key_id, self.key_generation))
        ):
            raise _unavailable()

    def _derive(self, purpose: str) -> bytes:
        # HMAC pads short keys with zeros. Bind length so appending a zero byte
        # is still a rotation when the provider supplies variable-length keys.
        scope = [CONTRACT, purpose, self.ledger_instance_id, self.key_id, self.key_generation, str(len(self.secret))]
        return hmac.digest(self.secret, canonical_json_bytes(scope), "sha256")

    @property
    def cursor_key(self) -> bytes:
        return self._derive("subject_timezone.show")


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def _invalid_constant(_: str) -> Never:
    raise ValueError("non-JSON constant")


def read_private_object(path: str) -> dict[str, Any]:
    """Bounded, duplicate-free UTF-8 object. The caller must enforce its own exact schema."""
    try:
        if not os.path.isabs(path):
            raise ValueError
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid not in (0, os.getuid()) or stat.S_IMODE(info.st_mode) not in (0o400, 0o600):
                raise ValueError
            raw = stream.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raise ValueError
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_invalid_constant)
        if not isinstance(data, dict):
            raise ValueError
        return data
    except (OSError, ValueError, TypeError, RecursionError):
        raise SpineValidationError("environment_failure:subject_timezone_config", "Private timezone configuration unavailable.") from None


def load_config(path: str, ledger_id: str) -> TimezoneKeys:
    """Read only the current private key file. Atomic replacement invalidates old tokens."""
    try:
        data = read_private_object(path)
    except SpineValidationError:
        raise _unavailable() from None
    if (
        data.keys() != _FIELDS
        or data["contract_version"] != CONTRACT
        or data["ledger_instance_id"] != ledger_id
        or not isinstance(data["secret_hex"], str)
        or not re.fullmatch(r"(?:[a-f0-9]{2}){32,64}", data["secret_hex"])
    ):
        raise _unavailable()
    return TimezoneKeys(data["key_id"], data["key_generation"], ledger_id, bytes.fromhex(data["secret_hex"]))


def _period(key: PeriodKey | None) -> tuple[str, str] | None:
    return None if key is None else (key[0], str(key[1]))


def preview_guard(
    keys: TimezoneKeys,
    *,
    ledger_id: str,
    initiator: dict[str, Any],
    intent: dict[str, Any],
    resolution: Resolution,
) -> str:
    """Bind the normalized create (not the transport guard) to its exact private resolution."""
    if keys.ledger_instance_id != ledger_id:
        raise _unavailable()
    facts = {
        "initiator": initiator,
        "intent": {k: v for k, v in intent.items() if k != "preview_guard"},
        "preference_revision": str(resolution.revision),
        "reference_period": _period(resolution.reference_period),
        "reference_conversion": resolution.reference_conversion,
        "target_period": _period(resolution.target_period),
        "resolved": resolution.resolved,
    }
    tag = hmac.digest(keys._derive("subject_timezone.resolve"), canonical_json_bytes(facts), "sha256")
    return "tzp1." + tag.hex()
