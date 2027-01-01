"""Calendar v2 wire request validation and canonical query hashing."""

from __future__ import annotations

import json
from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Any, Never

from spine.calendar.contracts import CalendarV2Contracts
from spine.core.hashing import hash_canonical_json
from spine.web.errors import WebError
from spine.web.read_contracts import read_error


@dataclass(frozen=True)
class CalendarQuery:
    _filters: Mapping[str, str | bool]
    include: tuple[str, ...]
    expected_access_epoch: str | None
    query_hash: str
    untrusted_cursor: str | None

    @property
    def normalized(self) -> dict[str, Any]:
        return {**self._filters, "include": list(self.include)}


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def _reject_number(_: str) -> Never:
    raise ValueError("numbers are not Calendar wire scalars")


def _check_cursor_encoding(token: str) -> None:
    for part in token.split(".")[1:]:
        data = urlsafe_b64decode(part + "=" * (-len(part) % 4))
        if urlsafe_b64encode(data).rstrip(b"=") != part.encode("ascii"):
            raise ValueError("noncanonical base64url")


class CalendarRequests:
    """Validate Calendar v2 range request bytes against the packaged Draft 2020-12 schema."""

    def __init__(self, contracts: CalendarV2Contracts) -> None:
        self.validator = contracts.validators[contracts.registry["read"]["request_schema"]]
        self.body_limit = int(contracts.registry["limits"]["request_bytes"])
        self.max_days = int(contracts.registry["capability"]["max_civil_days"])
        self.sections = tuple(contracts.registry["capability"]["sections"])
        self.route = str(contracts.registry["capability"]["route"])
        self.defaults = dict(contracts.registry["query"]["defaults"])

    def parse(self, raw: bytes) -> CalendarQuery:
        if len(raw) > self.body_limit:
            raise WebError("invalid_request", status=413)
        try:
            body = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_object,
                parse_int=_reject_number,
                parse_float=_reject_number,
                parse_constant=_reject_number,
            )
            if isinstance(body, dict) and isinstance(body.get("request"), dict):
                include = body["request"].get("include")
                if isinstance(include, list) and len(include) > len(self.sections):
                    raise ValueError("too many sections")
            if not self.validator.is_valid(body):
                raise ValueError("invalid request")
            query = {**self.defaults, **body["request"]}
            start = date.fromisoformat(query["start_date"])
            stop = date.fromisoformat(query["end_date_exclusive"])
            if not 1 <= (stop - start).days <= self.max_days:
                raise ValueError("invalid civil span")
            token = query.pop("cursor", None)
            if token is not None:
                _check_cursor_encoding(token)
        except (ValueError, RecursionError, OverflowError):
            raise read_error("invalid_request") from None

        include = tuple(sorted(query.pop("include")))
        guard = body.get("expected_access_epoch")
        digest = hash_canonical_json(
            {
                "contract_version": body["contract_version"],
                "route": self.route,
                "request": {**query, "include": include},
                "expected_access_epoch": guard,
            }
        )
        return CalendarQuery(MappingProxyType(query), include, guard, digest, token)
