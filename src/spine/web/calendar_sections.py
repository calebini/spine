"""Page-independent, authorized calendar context. No release authorization here."""

from __future__ import annotations

from dataclasses import dataclass

from spine.core.canonical_json import canonical_json_bytes
from spine.web.calendar_evidence import SUMMARIES, load_evidence
from spine.web.calendar_links import CalendarLinks, load_links
from spine.web.calendar_people import load_people
from spine.web.read_context import OptionalReadUnavailable
from spine.web.read_contracts import read_error
from spine.web.read_sections import _state

ORDER = ("primary_location", "people", *SUMMARIES, "actions", "linked_items")


@dataclass(frozen=True)
class ActionTarget:
    editable: bool
    series: bool
    anchor_kind: str | None


def _actions(root, target: ActionTarget):
    eligible = "eligible" if target.editable and root["detail_status"] in ("scheduled", "open") else "unmet"
    update = eligible
    if eligible == "eligible" and target.anchor_kind != "local_instant":
        update = "not_established" if target.anchor_kind is None else "unmet"
    return {
        "item_id": root["item_id"],
        "target_version": root["current_version"],
        "target_scope": "series" if target.series else "item",
        "eligibility": {
            "schedule.cancel": eligible,
            "schedule.update": update,
            "task.complete": eligible if root["item_type"] == "task" else "unsupported",
        },
    }


def _batch(snapshot, function, *args):
    """Only optional work exhaustion can downgrade a section, not a lost snapshot."""
    before = len(snapshot.permissions.matched_grants)
    try:
        with snapshot.budget.optional():
            return function(snapshot, *args)
    except OptionalReadUnavailable:
        if not snapshot.db.in_transaction:
            raise read_error("admission_unavailable") from None
        return None
    finally:
        snapshot.budget.charge_proof(len(snapshot.permissions.matched_grants) - before)


def _prefetch(snapshot, roots, include):
    # Batch by source in order of first use. Availability and accounting
    # below are per distinct scope, never by occurrence or requested page.
    values = {}
    if "primary_location" in include:
        values.update(_batch(snapshot, load_evidence, roots, {"primary_location"}) or {})
    if "people" in include:
        values["people"] = _batch(snapshot, load_people, roots) or {}
    if summaries := include.intersection(SUMMARIES):
        values.update(_batch(snapshot, load_evidence, roots, summaries) or {})
    links = _batch(snapshot, load_links, roots) if "linked_items" in include else None
    return values, links


def _complete(candidate, standalone, budget, byte_stop):
    if candidate is None:
        return _state("unavailable")
    value, rows = candidate
    section = {**_state("available"), "value": value}
    size = len(canonical_json_bytes(section))
    if standalone is not None:
        size += len(canonical_json_bytes(standalone))
    if (
        rows > budget.bounds["optional_authorized_rows_per_section"]
        or size > budget.bounds["section_bytes"]
        or budget.bytes["optional"] + size > byte_stop
    ):
        return _state("unavailable")
    budget.bytes["optional"] += size
    return section


def assemble_context(snapshot, schemas, result, parents, targets):
    stream = [*result.entries, *result.unplaced_items]
    if not stream:
        return
    budget = snapshot.budget
    include = set(result.view.query["include"])
    roots = {row["item_id"]: parents[row["item_id"]] for row in stream}
    # Both reads must be able to reproduce the same optional decisions.
    # Smaller host allowances reserve the core's second pass as well.
    ceiling = budget.bounds["optional_sql_vm_steps"]
    allowance = min(ceiling // 2, max(0, budget.maximum_steps - budget.bounds["core_sql_vm_steps"]) // 2)
    budget.optional_stop = min(ceiling, budget.steps["optional"] + allowance)
    total_bytes = budget.bounds["optional_total_bytes"]
    byte_stop = min(total_bytes, budget.bytes["optional"] + total_bytes // 2)
    values, links = _prefetch(snapshot, roots, include)
    memberships = set()
    by_root = {}
    for item, root in roots.items():
        budget.check()
        sections = {}
        for name in ORDER:
            if name not in include:
                sections[name] = _state("not_requested")
                continue
            standalone = None
            if name == "actions":
                candidate = _actions(root, targets[item]), 1
            elif name == "linked_items" and links is not None:
                ids = sorted(links.incident[item])
                standalone = links.project(ids)
                candidate = {"relation_ids": ids}, len(ids) + len(standalone["endpoints"])
            else:
                candidate = values.get(name, {}).get(item)
            sections[name] = _complete(candidate, standalone, budget, byte_stop)
            if standalone is not None and sections[name]["availability"] == "available":
                memberships.update(ids)
        if not schemas.sections.is_valid(sections):
            raise read_error("admission_unavailable")
        by_root[item] = sections
    result.link_map = (links or CalendarLinks()).project(memberships)
    if not schemas.link_map.is_valid(result.link_map):
        raise read_error("admission_unavailable")
    for row in stream:
        row["sections"] = by_root[row["item_id"]]
