"""Bounded recurring overlap expansion and temporal-binding support checks for Calendar v2."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any, Protocol

from spine import timezones
from spine.calendar.placement import DAY, CalendarView, place_item, project_anchor
from spine.calendar.zones import offset_bounds
from spine.core.occurrence_details import (
    decorate_occurrence,
    format_scheduled_fact,
    next_scheduled_fact,
    scheduled_fact_from_anchor,
    shift_value_anchor,
    value_anchor_from_scheduled_fact,
)
from spine.core.occurrences import expand_recurrence_set
from spine.core.schedule import parse_scheduled_fact
from spine.web.read_contracts import read_error

HEADER = ("recurrence_set_id", "recurrence_revision_id", "source_item_version")
MAX_REGULAR_WINDOW_DAYS = 3660


class SeriesBudget(Protocol):
    def check(self) -> None: ...
    def spend_work(self, units: int = 1) -> None: ...


def _duration(anchors: dict[str, Any], basis: str) -> timedelta:
    if "event_end" not in anchors:
        return timedelta()

    def parse(role: str) -> Any:
        fact = scheduled_fact_from_anchor(anchors[role], time_basis=basis)
        return parse_scheduled_fact(fact, time_basis=basis, field=role)

    delta = parse("event_end") - parse("event_start")
    if delta < timedelta():
        raise ValueError("invalid series duration")
    return delta


def regular_window(view: CalendarView, series: dict[str, Any], anchors: dict[str, Any]) -> tuple[str, str]:
    """Compute conservative original-start window in the series' authored time basis."""
    basis = series["time_basis"]
    duration = _duration(anchors, basis)
    try:
        if basis == "local_date":
            start: Any = date.fromisoformat(view.query["start_date"]) - max(duration - DAY, timedelta())
            stop: Any = date.fromisoformat(view.query["end_date_exclusive"])
        elif basis == "local_instant":
            captured = timezones.resolve_timezone(series["timezone"], series["timezone_database_version"])
            low, high = offset_bounds(captured.data)
            if view.stop_utc - view.start_utc + duration + timedelta(seconds=high - low) > MAX_REGULAR_WINDOW_DAYS * DAY:
                raise read_error("capacity_exceeded")
            start = view.start_utc.replace(tzinfo=None) + timedelta(seconds=low) - duration
            stop = view.stop_utc.replace(tzinfo=None) + timedelta(seconds=high)
        else:
            start, stop = view.start_utc - duration, view.stop_utc
    except OverflowError as exc:
        raise read_error("capacity_exceeded") from exc
    if stop - start > MAX_REGULAR_WINDOW_DAYS * DAY:
        raise read_error("capacity_exceeded")
    return format_scheduled_fact(start, time_basis=basis), format_scheduled_fact(stop, time_basis=basis)


def _candidates(view: CalendarView, series: dict[str, Any], anchors: dict[str, Any], budget: SeriesBudget) -> Iterator[dict[str, Any]]:
    start, stop = regular_window(view, series, anchors)
    basis = series["time_basis"]
    extra: set[tuple[str, str]] = set()
    for override in series["overrides"]:
        budget.spend_work()
        original = override["original_fact"]
        if start <= original < stop:
            continue
        if "expressed_scheduled_fact" in override or "end_scheduled_fact" in override.get("event_detail_patch", {}):
            try:
                end = next_scheduled_fact(original, time_basis=basis)
            except OverflowError as exc:
                raise read_error("capacity_exceeded") from exc
            extra.add((original, end))

    for lower, upper in [(start, stop), *sorted(extra)]:
        budget.spend_work(1 + len(series["segments"]) + len(series["overrides"]) + len(series["exdates"]))
        yield from expand_recurrence_set(
            series,
            range_start=lower,
            range_end=upper,
            spend_work=budget.spend_work,
            spend_proof=budget.check,
        ).occurrences


def series_entries(
    view: CalendarView,
    series: dict[str, Any],
    anchors: dict[str, Any],
    core: dict[str, Any],
    evaluated_at: str,
    budget: SeriesBudget,
    *,
    terminal_cutoff_date: str | None = None,
) -> Iterator[dict[str, Any]]:
    """Expand and place all overlapping occurrences of a recurring event or task."""
    kind = core["item_type"]
    event = kind == "event"
    role = "event_start" if event else "task_due"
    basis = series["time_basis"]
    primary = anchors[role]
    detail = (
        dict(event_status=core["detail_status"], all_day=basis == "local_date", start_anchor=primary, end_anchor=anchors.get("event_end"))
        if event
        else dict(task_status=core["detail_status"], due_anchor=primary, defer_until_anchor=anchors.get("task_defer_until"))
    )
    header = {k: series[k] for k in HEADER}

    def project(anchor: dict[str, Any], field: str) -> dict[str, Any]:
        return project_anchor({**anchor, "timezone_database_version": series.get("timezone_database_version")}, field)

    for raw in _candidates(view, series, anchors, budget):
        budget.spend_work()
        active = raw["lifecycle"] == "active"
        if not active and not view.query["include_terminal"]:
            continue
        decorated = decorate_occurrence({**core, "detail": detail}, series, dict(raw))
        effective = decorated[f"occurrence_{kind}_detail"]
        expressed = {role: project(effective["start_anchor" if event else "due_anchor"], role)}
        for key, field in (("end_anchor", "event_end"), ("defer_until_anchor", "task_defer_until")):
            if key in effective:
                expressed[field] = project(effective[key], field)
        occurrence = {**header, "actionable": active, **{k: raw[k] for k in ("occurrence_key", "occurrence_id", "lifecycle")}}
        placement = place_item(view, expressed, core["detail_status"], evaluated_at, occurrence=occurrence)
        if placement is None:
            continue
        if terminal_cutoff_date is not None and placement["view_local_date"] > terminal_cutoff_date:
            continue
        original = raw["original_scheduled_fact"]
        seed = value_anchor_from_scheduled_fact(original, time_basis=basis, timezone=series.get("timezone"))
        end = None
        if event and "event_end" in anchors:
            shifted = shift_value_anchor(anchors["event_end"], seed_anchor=primary, new_seed_fact=original, time_basis=basis)
            end = project(shifted, "event_end")
        placement["original"] = {"primary": project(seed, role), "end": end}
        title = raw.get("common_detail_patch", {}).get("title", core["title"])
        yield {**core, "title": title, "placement": placement}


def selected_support(series: dict[str, Any], revision: dict[str, Any], budget: SeriesBudget) -> bool:
    """Verify a recurring occurrence selector backing an active follow_source temporal binding."""
    selector = revision["target_occurrence_selector"]
    start, basis = selector["scheduled_fact"], series["time_basis"]
    try:
        stop = next_scheduled_fact(start, time_basis=basis)
    except OverflowError:
        return False
    budget.spend_work()
    matches = expand_recurrence_set(
        series,
        range_start=start,
        range_end=stop,
        spend_work=budget.spend_work,
        spend_proof=budget.check,
    ).occurrences
    for occ in matches:
        if occ["target_occurrence_selector"] != selector or occ["lifecycle"] != "active":
            continue
        if basis == "instant_utc":
            instant = occ["expressed_scheduled_fact"]
        else:
            resolution = occ.get("timezone_resolution")
            if not isinstance(resolution, dict):
                return False
            instant = resolution["utc_instant"]
        return bool(
            occ["occurrence_key"] == revision["source_occurrence_key"]
            and start == revision["source_scheduled_fact"]
            and instant == revision["resolved_source_utc"]
        )
    return False
