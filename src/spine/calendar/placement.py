"""Calendar v2 view resolution, exact overlap placement, and canonical ordering."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from spine import timezones
from spine.calendar.request import CalendarQuery
from spine.calendar.zones import transitions
from spine.core.errors import SpineValidationError
from spine.core.schedule import parse_scheduled_fact, resolve_local_instant, validate_timezone_context
from spine.web.read_contracts import read_error, utc_datetime

SECOND = timedelta(seconds=1)
DAY = timedelta(days=1)
UNAVAILABLE_TIME = {"availability": "unavailable", "reason_code": "temporal_facts_unavailable"}


def project_anchor(anchor: dict[str, Any], role: str) -> dict[str, Any]:
    """Resolve a temporal anchor into its closed public allowlist."""
    kind = anchor["anchor_kind"]
    value: dict[str, Any] = {"anchor_role": role, "anchor_kind": kind}
    zone = version = None
    if kind in {"local_date", "local_instant", "local_window"}:
        zone, version = anchor.get("timezone"), anchor.get("timezone_database_version")
        validate_timezone_context(time_basis="local_instant", timezone=zone, timezone_database_version=version)
        value.update(timezone=zone, timezone_database_version=version)
    if kind == "local_date":
        parse_scheduled_fact(anchor["local_date"], time_basis="local_date", field="local_date")
        value["local_date"] = anchor["local_date"]
    elif kind == "local_instant":
        assert isinstance(zone, str) and isinstance(version, str)
        resolution = resolve_local_instant(
            f"{anchor['local_date']}T{anchor['local_time']}", timezone=zone, timezone_database_version=version
        )
        if resolution is None:
            raise ValueError("unresolved local time")
        value.update(
            local_date=anchor["local_date"],
            local_time=anchor["local_time"],
            utc_instant=resolution.utc_instant,
            resolution_kind=resolution.resolution_kind,
        )
    elif kind == "instant_utc":
        parse_scheduled_fact(anchor["utc_instant"], time_basis="instant_utc", field="utc_instant")
        value["utc_instant"] = anchor["utc_instant"]
    elif kind in {"utc_window", "local_window"}:
        if kind == "utc_window":
            start, end = anchor["window_start_utc"], anchor["window_end_utc"]
        else:
            assert isinstance(zone, str) and isinstance(version, str)
            local = date.fromisoformat(anchor["local_date"])
            start = utc_iso(_anchor_midnight(local.isoformat(), zone, version))
            end = utc_iso(_anchor_midnight((local + DAY).isoformat(), zone, version))
        parse_scheduled_fact(start, time_basis="instant_utc", field="window_start_utc")
        parse_scheduled_fact(end, time_basis="instant_utc", field="window_end_utc")
        if start >= end:
            raise ValueError("non-positive window")
        value.update(window_start_utc=start, window_end_utc=end)
    else:
        raise ValueError("unsupported temporal anchor")
    return value


def utc_iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class ViewRules:
    zone: ZoneInfo
    transitions: tuple[datetime, ...]


@dataclass(frozen=True)
class CalendarView:
    query: dict[str, Any]
    expected_epoch: str | None
    query_hash: str
    first: date
    stop: date
    start_utc: datetime
    stop_utc: datetime
    rules: ViewRules

    @property
    def zone(self) -> ZoneInfo:
        return self.rules.zone

    def midnight(self, day: date) -> datetime:
        return local_midnight(day, self.rules.zone)


def local_midnight(day: date, zone: ZoneInfo) -> datetime:
    local = datetime.combine(day, time.min)
    candidates = set()
    for fold in (0, 1):
        instant = local.replace(tzinfo=zone, fold=fold).astimezone(UTC)
        if instant.astimezone(zone).replace(tzinfo=None) == local:
            candidates.add(instant)
    if len(candidates) != 1:
        raise read_error("invalid_request")
    return candidates.pop()


def _anchor_midnight(day_str: str, timezone_name: str, tzdb_version: str) -> datetime:
    zone = timezones.timezone_for_version(timezone_name, tzdb_version)
    return local_midnight(date.fromisoformat(day_str), zone)


def resolve_view(request: CalendarQuery, releases: Mapping[str, Mapping[str, ViewRules]]) -> CalendarView:
    query = request.normalized
    zones = releases.get(query["timezone_database_version"])
    if zones is None:
        raise read_error("domain_failure")
    rules = zones.get(query["timezone"])
    if rules is None:
        raise read_error("invalid_request")
    first = date.fromisoformat(query["start_date"])
    stop = date.fromisoformat(query["end_date_exclusive"])
    try:
        start_utc, stop_utc = local_midnight(first, rules.zone), local_midnight(stop, rules.zone)
    except OverflowError:
        raise read_error("invalid_request") from None
    if start_utc >= stop_utc:
        raise read_error("invalid_request")
    return CalendarView(query, request.expected_access_epoch, request.query_hash, first, stop, start_utc, stop_utc, rules)


def view_for(query: CalendarQuery) -> CalendarView:
    """Resolve the requested view zone, concrete tzdb release, midnights, and DST transitions."""
    q = query.normalized
    name, version = q["timezone"], q["timezone_database_version"]
    try:
        captured = timezones.resolve_timezone(name, version)
    except SpineValidationError as exc:
        if exc.code == "environment_failure:timezone_database_version":
            raise read_error("domain_failure") from None
        raise read_error("invalid_request") from None
    zone = captured.zone
    try:
        first = local_midnight(date.fromisoformat(q["start_date"]), zone)
        stop = local_midnight(date.fromisoformat(q["end_date_exclusive"]), zone)
        changes = transitions(captured.data, first, stop)
        actual = tuple(
            t for t in sorted(changes) if (t - SECOND).astimezone(zone).utcoffset() != t.astimezone(zone).utcoffset()
        )
    except OverflowError:
        raise read_error("invalid_request") from None
    return resolve_view(query, {version: {name: ViewRules(zone, actual)}})


class UnavailableEventTime(ValueError):
    """Indicates an item whose time cannot be placed and must be emitted in unplaced_items."""


def _instant(anchor: dict[str, Any], role: str) -> datetime:
    value = anchor.get("utc_instant")
    if anchor.get("anchor_role") != role or anchor.get("anchor_kind") not in ("instant_utc", "local_instant"):
        raise UnavailableEventTime
    try:
        if isinstance(value, str) and utc_datetime(value):
            return datetime.fromisoformat(value)
    except ValueError:
        pass
    raise UnavailableEventTime


def occupied_dates(view: CalendarView, start: datetime, end: datetime | None) -> tuple[date, date] | None:
    """Compute clipped occupied local date span [first, stop_exclusive), handling interior DST jumps."""
    zone = view.rules.zone
    if end is None or end == start:
        if not view.start_utc <= start < view.stop_utc:
            return None
        first = last = start.astimezone(zone).date()
    else:
        left, right = max(start, view.start_utc), min(end, view.stop_utc)
        if left >= right:
            return None
        first = left.astimezone(zone).date()
        last = (right - SECOND).astimezone(zone).date()
        changes = view.rules.transitions
        for index in range(bisect_right(changes, left), len(changes)):
            change = changes[index]
            if change >= right:
                break
            last = max(last, (change - SECOND).astimezone(zone).date())
            first = min(first, change.astimezone(zone).date())
    stop = min(view.stop.toordinal(), last.toordinal() + 1)
    return max(view.first, first), date.fromordinal(stop)


def place_timed_event(
    view: CalendarView,
    expressed: dict[str, Any],
    *,
    scheduled: bool,
    original: dict[str, Any] | None = None,
    occurrence: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    start = _instant(expressed["primary"], "event_start")
    end = _instant(expressed["end"], "event_end") if expressed["end"] is not None else None
    if end is not None and end < start:
        raise UnavailableEventTime
    try:
        occupied = occupied_dates(view, start, end)
        if occupied is None:
            return None
        local = start.astimezone(view.rules.zone)
        end_local = end.astimezone(view.rules.zone).replace(tzinfo=None).isoformat() if end is not None else None
    except OverflowError:
        raise UnavailableEventTime from None
    return {
        "anchor_role": "event_start",
        "original": expressed if original is None else original,
        "expressed": expressed,
        "occurrence": occurrence,
        "actionable": scheduled and (occurrence is None or occurrence["actionable"]),
        "all_day": False,
        "sort_at_utc": expressed["primary"]["utc_instant"],
        "end_at_utc": expressed["end"]["utc_instant"] if end is not None else None,
        "view_local_date": local.date().isoformat(),
        "view_local_time": local.time().isoformat(),
        "view_end_local": end_local,
        "occupied_start_date": occupied[0].isoformat(),
        "occupied_end_date_exclusive": occupied[1].isoformat(),
        "defer": None,
    }


def _defer(anchor: dict[str, Any] | None, evaluated_at: str) -> dict[str, Any]:
    if anchor is None:
        return {"state": "not_deferred", "until_utc": None}
    if anchor["anchor_kind"] == "local_date":
        try:
            until = utc_iso(_anchor_midnight(anchor["local_date"], anchor["timezone"], anchor["timezone_database_version"]))
        except (SpineValidationError, ValueError, KeyError) as exc:
            raise UnavailableEventTime from exc
    else:
        until = anchor.get("utc_instant") or anchor["window_start_utc"]
    return {"state": "deferred" if until > evaluated_at else "defer_elapsed", "until_utc": until}


def place_item(
    view: CalendarView,
    anchors: dict[str, Any],
    detail_status: str,
    evaluated_at: str,
    *,
    occurrence: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Place a timed event, all-day event, or due task against the requested CalendarView."""
    if "event_start" in anchors and anchors["event_start"]["anchor_kind"] != "local_date":
        start, end = anchors["event_start"], anchors.get("event_end")
        if end and (start["anchor_kind"], start.get("timezone")) != (end["anchor_kind"], end.get("timezone")):
            raise UnavailableEventTime("mixed event bounds")
        return place_timed_event(
            view,
            {"primary": start, "end": end},
            scheduled=detail_status == "scheduled",
            occurrence=occurrence,
        )

    primary = anchors.get("event_start") or anchors["task_due"]
    end = anchors.get("event_end")
    defer = _defer(anchors.get("task_defer_until"), evaluated_at) if primary["anchor_role"] == "task_due" else None
    kind = primary["anchor_kind"]
    if end and (kind != end["anchor_kind"] or primary.get("timezone") != end.get("timezone")):
        raise UnavailableEventTime("inconsistent event bounds")

    if kind == "local_date":
        first_day = date.fromisoformat(primary["local_date"])
        stop_day = date.fromisoformat(end["local_date"]) if end else first_day + DAY
        if stop_day <= first_day:
            raise UnavailableEventTime("empty civil span")
        if first_day >= view.stop or stop_day <= view.first:
            return None
        try:
            start_dt, finish_dt = view.midnight(first_day), view.midnight(stop_day)
        except Exception as exc:
            raise UnavailableEventTime("missing view midnight") from exc
        occ_start = max(first_day, view.first).isoformat()
        occ_stop = min(stop_day, view.stop).isoformat()
    elif kind in {"local_window", "utc_window"}:
        start_dt = datetime.fromisoformat(primary["window_start_utc"])
        finish_dt = datetime.fromisoformat(primary["window_end_utc"])
        if finish_dt <= start_dt:
            raise UnavailableEventTime("non-positive due window")
        occupied = occupied_dates(view, start_dt, finish_dt)
        if occupied is None:
            return None
        occ_start, occ_stop = occupied[0].isoformat(), occupied[1].isoformat()
    else:
        start_dt = datetime.fromisoformat(primary["utc_instant"])
        finish_dt = datetime.fromisoformat(end["utc_instant"]) if end else None
        if finish_dt is not None and finish_dt < start_dt:
            raise UnavailableEventTime("negative interval")
        occupied = occupied_dates(view, start_dt, finish_dt)
        if occupied is None:
            return None
        occ_start, occ_stop = occupied[0].isoformat(), occupied[1].isoformat()

    local = start_dt.astimezone(view.zone)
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
        "all_day": kind == "local_date",
        "sort_at_utc": utc_iso(start_dt),
        "end_at_utc": utc_iso(finish_dt) if finish_dt is not None else None,
        "view_local_date": local.date().isoformat(),
        "view_local_time": local.time().isoformat(),
        "view_end_local": finish_dt.astimezone(view.zone).replace(tzinfo=None).isoformat() if finish_dt is not None else None,
        "occupied_start_date": occ_start,
        "occupied_end_date_exclusive": occ_stop,
        "defer": defer,
    }


def entry_key(row: dict[str, Any]) -> tuple[str, bool, str, str, str, str]:
    p = row["placement"]
    return (
        p["view_local_date"],
        not p["all_day"],
        p["sort_at_utc"],
        p["anchor_role"],
        row["item_id"],
        (p["occurrence"] or {}).get("occurrence_key", ""),
    )


def position_key(row: dict[str, Any]) -> tuple[str, list[str]]:
    if "placement" not in row:
        return "unplaced", [row["item_id"]]
    day, timed, *rest = entry_key(row)
    return "resolved", [day, "1" if timed else "0", *rest]
