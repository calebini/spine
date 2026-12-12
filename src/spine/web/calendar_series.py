"""Private calendar overlap selection over canonical virtual occurrences."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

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
from spine.timezones import timezone_offset_bounds
from spine.web.calendar_placement import DAY, CalendarRange, calendar_placement
from spine.web.read_contracts import read_error
from spine.web.read_projection import project_anchor

HEADER = ("recurrence_set_id", "recurrence_revision_id", "source_item_version")


def _duration(anchors, basis):
    if "event_end" not in anchors:
        return timedelta()

    def parse(role):
        fact = scheduled_fact_from_anchor(anchors[role], time_basis=basis)
        return parse_scheduled_fact(fact, time_basis=basis, field=role)

    delta = parse("event_end") - parse("event_start")
    if delta < timedelta():
        raise ValueError("invalid series duration")
    return delta


def regular_window(view: CalendarRange, recurrence, anchors) -> tuple[str, str]:
    """Seek in the authored basis; never infer offset bounds from the view endpoints."""
    basis = recurrence["time_basis"]
    duration = _duration(anchors, basis)
    try:
        if basis == "local_date":
            start = date.fromisoformat(view.query["start_date"]) - max(duration - DAY, timedelta())
            stop = date.fromisoformat(view.query["end_date_exclusive"])
        elif basis == "local_instant":
            low, high = timezone_offset_bounds(recurrence["timezone"], recurrence["timezone_database_version"])
            start = view.start.replace(tzinfo=None) + timedelta(seconds=low) - duration
            stop = view.stop.replace(tzinfo=None) + timedelta(seconds=high)
        else:
            start, stop = view.start - duration, view.stop
    except OverflowError as exc:
        raise read_error("capacity_exceeded") from exc
    if stop - start > 3660 * DAY:
        raise read_error("capacity_exceeded")
    return format_scheduled_fact(start, time_basis=basis), format_scheduled_fact(stop, time_basis=basis)


def _candidates(view, recurrence, anchors, budget) -> Iterator[dict[str, Any]]:
    start, stop = regular_window(view, recurrence, anchors)
    # Disjoint original windows ensure that an original never survives its
    # move and that rule/rdate collisions merge before selector derivation.
    extra = set()
    for override in recurrence["overrides"]:
        budget.spend_work()
        fact = override["original_fact"]
        if start <= fact < stop:
            continue
        if "expressed_scheduled_fact" in override or "end_scheduled_fact" in override.get("event_detail_patch", {}):
            extra.add(fact)

    def expand(lower, upper):
        # Each probe re-examines the active definition. Account for segment
        # and exception preparation in addition to the engine's own meter.
        budget.spend_work(len(recurrence["segments"]) + len(recurrence["overrides"]) + len(recurrence["exdates"]))
        return expand_recurrence_set(
            recurrence,
            range_start=lower,
            range_end=upper,
            spend_work=budget.spend_work,
            spend_proof=budget.spend_work,
        ).occurrences

    yield from expand(start, stop)
    for fact in sorted(extra):
        try:
            end = next_scheduled_fact(fact, time_basis=recurrence["time_basis"])
        except OverflowError as exc:
            raise read_error("capacity_exceeded") from exc
        yield from expand(fact, end)


def series_entries(view, recurrence, anchors, core, evaluated_at, budget) -> Iterator[dict[str, Any]]:
    kind = core["item_type"]
    event = kind == "event"
    role = "event_start" if event else "task_due"
    basis = recurrence["time_basis"]
    primary = anchors[role]
    detail = (
        dict(event_status=core["detail_status"], all_day=basis == "local_date", start_anchor=primary, end_anchor=anchors.get("event_end"))
        if event
        else dict(task_status=core["detail_status"], due_anchor=primary, defer_until_anchor=anchors.get("task_defer_until"))
    )
    item = {**core, "detail": detail}
    header = {k: recurrence[k] for k in HEADER}

    def project(anchor, field):
        if basis == "local_instant":
            budget.spend_work()
        return project_anchor({**anchor, "timezone_database_version": recurrence.get("timezone_database_version")}, field)

    for raw in _candidates(view, recurrence, anchors, budget):
        budget.spend_work()
        active = raw["lifecycle"] == "active"
        if not active and not view.query["include_terminal"]:
            continue
        decorated = decorate_occurrence(item, recurrence, dict(raw))
        effective = decorated[f"occurrence_{kind}_detail"]
        expressed = {role: project(effective["start_anchor" if event else "due_anchor"], role)}
        if "end_anchor" in effective:
            expressed["event_end"] = project(effective["end_anchor"], "event_end")
        if "defer_until_anchor" in effective:
            expressed["task_defer_until"] = project(effective["defer_until_anchor"], "task_defer_until")

        # Occurrence lifecycle is independent of terminal parent and future
        # defer; only the outer placement combines all three predicates.
        identity = {**header, "actionable": active, **{k: raw[k] for k in ("occurrence_key", "occurrence_id", "lifecycle")}}
        placement = calendar_placement(view, expressed, core["detail_status"], evaluated_at, occurrence=identity)
        if placement is None:
            continue
        original = raw["original_scheduled_fact"]
        start = value_anchor_from_scheduled_fact(original, time_basis=basis, timezone=recurrence.get("timezone"))
        end = None
        if event and "event_end" in anchors:
            seed_end = shift_value_anchor(anchors["event_end"], seed_anchor=primary, new_seed_fact=original, time_basis=basis)
            end = project(seed_end, "event_end")
        placement["original"] = {"primary": project(start, role), "end": end}
        title = raw.get("common_detail_patch", {}).get("title", core["title"])
        yield {**core, "title": title, "placement": placement}
