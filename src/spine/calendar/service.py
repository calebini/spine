"""Plain-SQLite Calendar v2 web service (ADR 0009): single snapshot, stateless HMAC cursors."""

from __future__ import annotations

import re
import sqlite3
import time
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from spine.calendar.contracts import API, CURSOR, RANGE, REGISTRY, CalendarV2Contracts
from spine.calendar.cursor import MAX_SECONDS, CalendarCursorCodec
from spine.calendar.details import assemble_details, parse_details_request
from spine.calendar.placement import position_key, utc_iso
from spine.calendar.query import Authority, Budget, CalendarAssembly, assemble_range
from spine.calendar.request import CalendarRequests
from spine.core.canonical_json import canonical_json_bytes
from spine.core.errors import SpineValidationError
from spine.ledger.preflight import verify_runtime_schema
from spine.web.errors import WebError
from spine.web.read_contracts import read_error
from spine.web.read_cursor import cursor_identity


def valid_selection_id(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:@/-]{0,255}", value) is not None


def _default_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class CalendarConfigProtocol(Protocol):
    database: str
    ledger_id: str
    realm_id: str
    busy_milliseconds: int
    request_seconds: float


@dataclass(frozen=True)
class CalendarConfig:
    database: str
    ledger_id: str
    realm_id: str = "local"
    busy_milliseconds: int = 2000
    request_seconds: float = 5.0

type SelectionSource = tuple[str | None, str | None] | Callable[[], tuple[str | None, str | None]]


def _extract_selection(selection: SelectionSource) -> tuple[str, str]:
    value = selection() if callable(selection) else selection
    if not isinstance(value, tuple) or len(value) != 2 or not all(map(valid_selection_id, value)):
        raise read_error("identity_unavailable")
    account_id, selection_id = value
    assert account_id is not None and selection_id is not None
    return account_id, selection_id

_PUBLIC_IDENTITY_FIELDS = (
    "account_id",
    "subject_id",
    "selection_id",
    "account_revision",
    "subject_revision",
    "account_subject_binding_revision",
    "access_epoch",
)
_CURSOR_IDENTITY_FIELDS = (
    "ledger_id",
    "realm_id",
    "recovery_epoch",
    *_PUBLIC_IDENTITY_FIELDS,
)


def _members(row: dict[str, Any]) -> list[str]:
    return list(row["sections"]["linked_items"].get("value", {}).get("relation_ids", ()))


def _project_page_links(full_map: dict[str, Any], relation_ids: set[str]) -> dict[str, Any]:
    if not relation_ids:
        return {"relations": [], "endpoints": []}
    by_rel = {r["relation_id"]: r for r in full_map["relations"]}
    by_end = {e["item_id"]: e for e in full_map["endpoints"]}
    relations = [by_rel[rid] for rid in sorted(relation_ids)]
    end_ids = {r[side] for r in relations for side in ("source_item_id", "target_item_id")}
    return {"relations": relations, "endpoints": [by_end[eid] for eid in sorted(end_ids)]}


def _pack_page(
    assembly: CalendarAssembly,
    *,
    previous: dict[str, Any] | None,
    make_token: Callable[[str, list[str]], str],
    budget: Budget,
    identity: dict[str, Any],
) -> dict[str, Any]:
    rows = [*assembly.entries, *assembly.unplaced_items]
    if previous is not None:
        target_pos = (previous["stream"], previous["last_key"])
        start = next((idx + 1 for idx, row in enumerate(rows) if position_key(row) == target_pos), None)
        if start is None or start == len(rows):
            raise read_error("access_changed")
        rows = rows[start:]

    limit = int(assembly.view.query["limit"])
    candidate_rows = rows[:limit]

    # Measure prefix section byte sizes cleanly.
    by_rel = {r["relation_id"]: r for r in assembly.link_map["relations"]}
    by_end = {e["item_id"]: e for e in assembly.link_map["endpoints"]}
    empty_map_bytes = len(canonical_json_bytes({"relations": [], "endpoints": []}))

    prefixes: list[int] = []
    if not candidate_rows:
        prefixes.append(0)
    else:
        sizes: Counter[str] = Counter(linked_items=empty_map_bytes)
        seen_rels: set[str] = set()
        seen_ends: set[str] = set()
        for idx, row in enumerate(candidate_rows):
            budget.check()
            for name, section in row["sections"].items():
                sizes[name] += len(canonical_json_bytes(section))
            for rid in _members(row):
                if rid in seen_rels:
                    continue
                edge = by_rel[rid]
                sizes["linked_items"] += len(canonical_json_bytes(edge)) + bool(seen_rels)
                seen_rels.add(rid)
                for side in ("source_item_id", "target_item_id"):
                    eid = edge[side]
                    if eid not in seen_ends:
                        sizes["linked_items"] += len(canonical_json_bytes(by_end[eid])) + bool(seen_ends)
                        seen_ends.add(eid)
            if max(sizes.values()) > budget.section_bytes or sizes.total() > budget.optional_total_bytes:
                break
            prefixes.append(idx + 1)

    for count in reversed(prefixes):
        budget.check()
        has_more = count < len(rows)
        try:
            next_cursor = make_token(*position_key(rows[count - 1])) if has_more else None
        except WebError as exc:
            if exc.code != "capacity_exceeded":
                raise
            continue
        page = rows[:count]
        page_rel_ids = {rid for row in page for rid in _members(row)}
        envelope = {
            "contract_version": API,
            "ok": True,
            "identity_basis": "self_selected",
            **{k: identity[k] for k in _PUBLIC_IDENTITY_FIELDS},
            "result_contract": RANGE,
            "result": {
                "query": assembly.view.query,
                "range_start_utc": utc_iso(assembly.view.start_utc),
                "range_end_utc": utc_iso(assembly.view.stop_utc),
                "evaluated_at_utc": assembly.evaluated_at_utc,
                "query_hash": assembly.view.query_hash,
                "source_snapshot_hash": assembly.snapshot_hash,
                "coverage": assembly.coverage,
                "entries": [row for row in page if "placement" in row],
                "unplaced_items": [row for row in page if "placement" not in row],
                "link_map": _project_page_links(assembly.link_map, page_rel_ids),
                "has_more": has_more,
                "next_cursor": next_cursor,
            },
        }
        if len(canonical_json_bytes(envelope)) <= budget.response_bytes:
            return envelope
    raise read_error("capacity_exceeded")


class CalendarV2Service:
    """Serve Calendar v2 capabilities and range reads over standard Python sqlite3."""

    def __init__(
        self,
        config: CalendarConfigProtocol,
        *,
        contracts: CalendarV2Contracts | None = None,
        cursor_key: bytes | None = None,
        now: Callable[[], str] = _default_now,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self.contracts = CalendarV2Contracts.packaged() if contracts is None else contracts
        self.requests = CalendarRequests(self.contracts)
        self.codec = CalendarCursorCodec(self.contracts, key=cursor_key)
        self.now = now
        self.clock = clock

    @contextmanager
    def _open_snapshot(self, budget: Budget) -> Iterator[sqlite3.Connection]:
        path = Path(self.config.database).resolve()
        if not path.is_file():
            raise read_error("admission_unavailable")
        try:
            db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        except sqlite3.Error as exc:
            raise read_error("admission_unavailable") from exc
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA query_only = ON")
            db.execute(f"PRAGMA busy_timeout = {int(self.config.busy_milliseconds)}")
            db.set_progress_handler(budget.progress, 1_000)
            db.execute("BEGIN DEFERRED")
            try:
                verify_runtime_schema(db)
                state = db.execute("SELECT * FROM ledger_access_state WHERE singleton_id = 1").fetchone()
                if (
                    state is None
                    or state["ledger_id"] != self.config.ledger_id
                    or state["realm_id"] != self.config.realm_id
                    or state["mode"] != "multi_user"
                    or state["identity_mode"] != "trusted_identity"
                ):
                    raise read_error("admission_unavailable")
                yield db
            finally:
                db.set_progress_handler(None, 0)
                if db.in_transaction:
                    db.rollback()
        except sqlite3.OperationalError as exc:
            if budget.interrupted or "locked" in str(exc).lower() or "interrupted" in str(exc).lower():
                raise read_error("capacity_exceeded") from exc
            raise read_error("admission_unavailable") from exc
        except SpineValidationError as exc:
            raise read_error("admission_unavailable") from exc
        except WebError as exc:
            if exc.code == "invalid_request" and exc.status in {403, 413}:
                raise
            raise read_error(exc.code) from exc
        finally:
            db.close()

    def capabilities(self, *, selection: SelectionSource) -> bytes:
        account_id, selection_id = _extract_selection(selection)
        budget = Budget(self.contracts.limits, clock=self.clock, request_seconds=self.config.request_seconds)
        evaluated_at = self.now()
        with self._open_snapshot(budget) as db:
            auth = Authority(db, account_id, selection_id, evaluated_at)
            public = cursor_identity(auth.identity)
        response = {
            "contract_version": API,
            "ok": True,
            "identity_basis": "self_selected",
            **{k: public[k] for k in _PUBLIC_IDENTITY_FIELDS},
            "result_contract": REGISTRY,
            "result": self.contracts.capability,
        }
        self.contracts.validate_capabilities(response)
        encoded = canonical_json_bytes(response)
        if len(encoded) > budget.response_bytes:
            raise read_error("capacity_exceeded")
        return encoded

    def range(self, raw_body: bytes, *, selection: SelectionSource) -> bytes:
        account_id, selection_id = _extract_selection(selection)
        budget = Budget(self.contracts.limits, clock=self.clock, request_seconds=self.config.request_seconds)
        now = self.now()

        with self._open_snapshot(budget) as db:
            auth = Authority(db, account_id, selection_id, now)
            public = cursor_identity(auth.identity)

            # 1. Syntax & continuation cursor binding
            query = self.requests.parse(raw_body)
            previous: dict[str, Any] | None = None
            if query.untrusted_cursor is not None:
                previous = self.codec.decode(query.untrusted_cursor)
                if previous["query_hash"] != query.query_hash:
                    raise read_error("invalid_request")

            # 2. Live fences (selection, identity, epoch, cursor validity)
            if previous is not None:
                for field in _CURSOR_IDENTITY_FIELDS:
                    if previous[field] != public[field]:
                        raise read_error("access_changed")
                self.codec.check_time(previous, now)
            if query.expected_access_epoch is not None and query.expected_access_epoch != public["access_epoch"]:
                raise read_error("access_changed")

            # 3. Single-snapshot indexed assembly
            evaluated_at = previous["evaluated_at_utc"] if previous is not None else now
            assembly = assemble_range(db, query, auth, evaluated_at, budget)

            # 4. Continuation snapshot consistency check
            if previous is not None and assembly.snapshot_hash != previous["source_snapshot_hash"]:
                raise read_error("access_changed")

            # 5. Pack longest fitting page and sign stateless cursor if needed
            issued_at = previous["issued_at_utc"] if previous is not None else now
            expires_at = (
                previous["expires_at_utc"]
                if previous is not None
                else utc_iso(datetime.fromisoformat(now) + timedelta(seconds=MAX_SECONDS))
            )
            auth_eval_at = previous["authorization_evaluated_at_utc"] if previous is not None else now
            valid_until = auth.valid_until
            if previous is not None and previous["authorization_valid_until_utc"] is not None:
                prev_until = previous["authorization_valid_until_utc"]
                valid_until = prev_until if valid_until is None else min(valid_until, prev_until)

            def make_token(stream: str, last_key: list[str]) -> str:
                payload = {
                    "contract_version": CURSOR,
                    "route": "calendar.range",
                    **{k: public[k] for k in _CURSOR_IDENTITY_FIELDS},
                    "query_hash": query.query_hash,
                    "source_snapshot_hash": assembly.snapshot_hash,
                    "evaluated_at_utc": assembly.evaluated_at_utc,
                    "issued_at_utc": issued_at,
                    "expires_at_utc": expires_at,
                    "authorization_evaluated_at_utc": auth_eval_at,
                    "authorization_valid_until_utc": valid_until,
                    "stream": stream,
                    "last_key": last_key,
                }
                return self.codec.encode(payload)

            envelope = _pack_page(
                assembly,
                previous=previous,
                make_token=make_token,
                budget=budget,
                identity=public,
            )

        self.contracts.validate_response(envelope)
        return canonical_json_bytes(envelope)

    def details(self, raw_body: bytes, *, selection: SelectionSource) -> bytes:
        account_id, selection_id = _extract_selection(selection)
        budget = Budget(self.contracts.limits, clock=self.clock, request_seconds=self.config.request_seconds)
        now = self.now()
        parsed = parse_details_request(raw_body, int(self.contracts.limits["request_bytes"]))

        with self._open_snapshot(budget) as db:
            auth = Authority(db, account_id, selection_id, now)
            public = cursor_identity(auth.identity)
            if parsed.expected_access_epoch is not None and parsed.expected_access_epoch != public["access_epoch"]:
                raise read_error("access_changed")
            result = assemble_details(db, parsed, auth, now, budget)

        envelope = {
            "contract_version": API,
            "ok": True,
            "identity_basis": "self_selected",
            **{k: public[k] for k in _PUBLIC_IDENTITY_FIELDS},
            "result": result,
        }
        encoded = canonical_json_bytes(envelope)
        if len(encoded) > budget.response_bytes:
            raise read_error("capacity_exceeded")
        return encoded
