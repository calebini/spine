"""Calendar range inputs and singleton placement. Never an agenda fallback."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from spine.commands.core import _agenda_local_midnight
from spine.core.canonical_json import canonical_json_bytes
from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json
from spine.timezones import timezone_for_version
from spine.web.read_contracts import FORMATS, ReadContracts, read_error

DAY = timedelta(days=1)


@dataclass(frozen=True)
class CalendarRange:
    query: dict[str, Any]
    expected_epoch: str | None
    query_hash: str
    zone: ZoneInfo
    start: datetime
    stop: datetime

    def midnight(self, day: date) -> datetime:
        return _midnight(day.isoformat(), self.query)


def _midnight(day, query):
    return _agenda_local_midnight(day, timezone=query["timezone"], timezone_database_version=query["timezone_database_version"])


class CalendarSchemas:
    """Source fixture loading and the same validators over verified package bytes."""

    def __init__(self, directory: Path, reads: ReadContracts):
        files = [
            *sorted((directory / "application-calendar").glob("*.schema.json")),
            directory / "people/types.schema.json",
            directory / "trusted-web-types.schema.json",
        ]
        self._initialize([*(json.loads(path.read_bytes()) for path in files), reads.schemas["trusted-web-read-types.schema.json"]])

    @classmethod
    def from_documents(cls, documents):
        result = cls.__new__(cls)
        result._initialize(documents)
        return result

    def _initialize(self, documents):
        registry = Registry()
        docs = {}
        for doc in documents:
            Draft202012Validator.check_schema(doc)
            ReadContracts._check_formats(doc)
            registry = registry.with_resource(doc["$id"], Resource.from_contents(doc))
            docs[doc["$id"]] = doc
        prefix = "https://cortext.local/spine/contracts/schemas/application-calendar/"
        self.request, self.placement, self.sections, self.cursor, self.response, self.capabilities, self.error = (
            Draft202012Validator(docs[prefix + name + ".schema.json"], registry=registry, format_checker=FORMATS)
            for name in ("request", "placement", "sections", "cursor", "response", "capabilities", "error")
        )
        self.link_map = self.sections.evolve(schema={"$ref": self.sections.schema["$id"] + "#/$defs/link_map"})

    def normalize(self, body: dict[str, Any]) -> CalendarRange:
        view, _ = self.bind_query(body)
        return view

    def bind_query(self, body: dict[str, Any], *, codec=None):
        """Bind the normalized request before consulting live timezone or permission state."""
        try:
            if len(canonical_json_bytes(body)) > 1048576 or not self.request.is_valid(body):
                raise read_error("invalid_request")
            query = dict(body["request"])
            if "cursor" in query and codec is None:
                raise read_error("invalid_request")
            token = query.pop("cursor", None)
            query.setdefault("limit", "50")
            query["include"] = sorted(query.get("include", []))
            first, last = query["start_date"], query["end_date_exclusive"]
            if not 1 <= (date.fromisoformat(last) - date.fromisoformat(first)).days <= 31:
                raise read_error("invalid_request")
            guard = body.get("expected_access_epoch")
            digest = hash_canonical_json(
                {
                    "contract_version": body["contract_version"],
                    "route": "calendar.range",
                    "request": query,
                    "expected_access_epoch": guard,
                }
            )
            previous = codec.decode(token) if token is not None else None
            if previous is not None and previous["query_hash"] != digest:
                raise read_error("invalid_request")
            zone = timezone_for_version(query["timezone"], query["timezone_database_version"])
            start, stop = _midnight(first, query), _midnight(last, query)
            if start >= stop:
                raise read_error("invalid_request")
            return CalendarRange(query, guard, digest, zone, start, stop), previous
        except SpineValidationError as exc:
            if exc.code == "environment_failure:timezone_database_version":
                raise read_error("domain_failure") from exc
            raise read_error("invalid_request") from exc
        except (ValueError, OverflowError, TypeError, RecursionError) as exc:
            raise read_error("invalid_request") from exc


def _utc(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _defer(anchor, evaluated_at):
    if anchor is None:
        return {"state": "not_deferred", "until_utc": None}
    if anchor["anchor_kind"] == "local_date":
        until = _utc(_midnight(anchor["local_date"], anchor))
    else:
        until = anchor.get("utc_instant") or anchor["window_start_utc"]
    return {"state": "deferred" if until > evaluated_at else "defer_elapsed", "until_utc": until}


def _span(view: CalendarRange, primary, end):
    """Return unclipped UTC and occupied civil bounds, or None for a proven miss."""
    kind = primary["anchor_kind"]
    if end and (kind != end["anchor_kind"] or primary.get("timezone") != end.get("timezone")):
        raise ValueError("inconsistent event bounds")
    if kind == "local_date":
        first = date.fromisoformat(primary["local_date"])
        stop = date.fromisoformat(end["local_date"]) if end else first + DAY
        if stop <= first:
            raise ValueError("empty civil span")
        if first.isoformat() >= view.query["end_date_exclusive"] or stop.isoformat() <= view.query["start_date"]:
            return None
        return view.midnight(first), view.midnight(stop), first, stop

    if kind in {"local_window", "utc_window"}:
        start = datetime.fromisoformat(primary["window_start_utc"])
        finish = datetime.fromisoformat(primary["window_end_utc"])
    else:
        start = datetime.fromisoformat(primary["utc_instant"])
        finish = datetime.fromisoformat(end["utc_instant"]) if end else None
    if finish is not None and finish < start:
        raise ValueError("negative interval")
    if finish is None or finish == start:
        if not view.start <= start < view.stop:
            return None
        last = start
    else:
        if start >= view.stop or finish <= view.start:
            return None
        last = finish - timedelta(seconds=1)
    return start, finish, start.astimezone(view.zone).date(), last.astimezone(view.zone).date() + DAY


def calendar_placement(view: CalendarRange, anchors, detail_status, evaluated_at, *, occurrence=None):
    primary = anchors.get("event_start") or anchors["task_due"]
    end = anchors.get("event_end")
    defer = _defer(anchors.get("task_defer_until"), evaluated_at) if primary["anchor_role"] == "task_due" else None
    span = _span(view, primary, end)
    if span is None:
        return None
    start, finish, first, stop = span
    local = start.astimezone(view.zone)
    bounds = {"primary": primary, "end": end}
    return {
        "anchor_role": primary["anchor_role"],
        "occurrence": occurrence,
        "actionable": (
            detail_status in {"open", "scheduled"}
            and (occurrence is None or occurrence["actionable"])
            and (defer is None or defer["state"] != "deferred")
        ),
        "original": bounds,
        "expressed": bounds,
        "all_day": primary["anchor_kind"] == "local_date",
        "sort_at_utc": _utc(start),
        "end_at_utc": _utc(finish) if finish else None,
        "view_local_date": local.date().isoformat(),
        "view_local_time": local.time().isoformat(),
        "view_end_local": finish.astimezone(view.zone).replace(tzinfo=None).isoformat() if finish else None,
        "occupied_start_date": max(first.isoformat(), view.query["start_date"]),
        "occupied_end_date_exclusive": min(stop.isoformat(), view.query["end_date_exclusive"]),
        "defer": defer,
    }


def entry_key(row):
    p = row["placement"]
    return (
        p["view_local_date"],
        not p["all_day"],
        p["sort_at_utc"],
        p["anchor_role"],
        row["item_id"],
        (p["occurrence"] or {}).get("occurrence_key", ""),
    )
