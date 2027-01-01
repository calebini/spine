"""Stateless HMAC-SHA256 continuation token codec for Calendar v2 (ADR 0009)."""

from __future__ import annotations

import hmac
import json
import secrets
from datetime import datetime, timedelta
from typing import Any

from spine.calendar.contracts import CURSOR, CalendarV2Contracts
from spine.core.canonical_json import canonical_json_bytes
from spine.core.errors import SpineValidationError
from spine.web.read_contracts import read_error
from spine.web.read_cursor import MAX_TOKEN_BYTES, _b64, _object, _unb64, service_time

PREFIX = "cal2"
DOMAIN = CURSOR.encode("ascii") + b"\0"
MAX_SECONDS = 900
_PUBLIC_KEYS = (bytes(range(32)), b"public-fixture-key-never-use-in-production-32")


class CalendarCursorCodec:
    """Sign and verify cal2.<payload>.<mac> continuation tokens without server-side proof storage."""

    def __init__(self, contracts: CalendarV2Contracts, *, key: bytes | None = None) -> None:
        key = secrets.token_bytes(32) if key is None else key
        if not isinstance(key, bytes) or len(key) < 32 or any(hmac.compare_digest(key, public) for public in _PUBLIC_KEYS):
            raise read_error("admission_unavailable")
        self._key = key
        self._schema = contracts.validators["cursor.schema.json"]

    def _validate(self, payload: dict[str, Any]) -> None:
        if not self._schema.is_valid(payload):
            raise read_error("invalid_request")
        issued, expires = payload["issued_at_utc"], payload["expires_at_utc"]
        authorized, transition = payload["authorization_evaluated_at_utc"], payload["authorization_valid_until_utc"]
        if (
            not max(payload["evaluated_at_utc"], authorized) <= issued < expires
            or datetime.fromisoformat(expires) - datetime.fromisoformat(issued) > timedelta(seconds=MAX_SECONDS)
            or (transition is not None and transition <= authorized)
        ):
            raise read_error("invalid_request")

    def encode(self, payload: dict[str, Any]) -> str:
        self._validate(payload)
        self.check_time(payload, payload["issued_at_utc"])
        try:
            raw = canonical_json_bytes(payload)
        except SpineValidationError as exc:
            raise read_error("admission_unavailable") from exc
        token = f"{PREFIX}.{_b64(raw)}.{_b64(hmac.digest(self._key, DOMAIN + raw, 'sha256'))}"
        if len(token) > MAX_TOKEN_BYTES:
            raise read_error("capacity_exceeded")
        return token

    def decode(self, token: str) -> dict[str, Any]:
        try:
            if not isinstance(token, str) or len(token) > MAX_TOKEN_BYTES or not token.isascii():
                raise ValueError
            prefix, encoded, signature = token.split(".")
            if prefix != PREFIX:
                raise ValueError
            raw, mac = _unb64(encoded), _unb64(signature)
            if len(mac) != 32 or not hmac.compare_digest(mac, hmac.digest(self._key, DOMAIN + raw, "sha256")):
                raise ValueError
            payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_object)
            if not isinstance(payload, dict) or canonical_json_bytes(payload) != raw:
                raise ValueError
        except (ValueError, TypeError, RecursionError, SpineValidationError) as exc:
            raise read_error("invalid_request") from exc
        self._validate(payload)
        return payload

    @staticmethod
    def check_time(payload: dict[str, Any], at: str) -> None:
        now = service_time(at)
        expires = payload["expires_at_utc"]
        deadline = min(payload["authorization_valid_until_utc"] or expires, expires)
        if not datetime.fromisoformat(payload["issued_at_utc"]) <= now < datetime.fromisoformat(deadline):
            raise read_error("access_changed")
