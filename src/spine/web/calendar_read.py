"""Private, unpaged calendar cores. No section disclosure or public release fence."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any

from spine.core.errors import SpineValidationError
from spine.ledger.temporal_bindings import binding_state, load_temporal_binding
from spine.web.calendar_placement import CalendarRange, CalendarSchemas, entry_key, singleton_placement
from spine.web.people_read_service import PeopleReadBudget, PeopleReadPermissions
from spine.web.read_context import OptionalReadUnavailable, ReadSnapshot, read_snapshot
from spine.web.read_contracts import read_error
from spine.web.read_projection import UNAVAILABLE_TIME, project_anchor
from spine.web.read_release import _selected


class CalendarBudget(PeopleReadBudget):
    """One allowance across snapshots. Exact ceilings are inclusive for calendar."""

    def __init__(self, contracts, *, config, clock=time.monotonic):
        super().__init__(contracts, clock=clock, config=config)
        self.quantum = 1
        self.proof_rows = 0
        self.candidates = 0

    def progress(self):
        # A mandatory interrupt unwinds the read transaction. SQLite can call
        # us again for ROLLBACK; preserve the first failure and allow cleanup.
        if self.interrupted and self.phase == "core":
            return 0
        return super().progress()

    def check(self):
        if (
            self.clock() > self.deadline
            or sum(self.steps.values()) > self.maximum_steps
            or self.steps["core"] > self.bounds["core_sql_vm_steps"]
        ):
            raise read_error("capacity_exceeded")
        if self.phase == "optional" and self.steps["optional"] > self.bounds["optional_sql_vm_steps"]:
            raise OptionalReadUnavailable

    def charge_proof(self, count):
        self.proof_rows += count
        if self.proof_rows > 100:
            raise read_error("capacity_exceeded")


@dataclass
class CalendarCores:
    selection_id: str
    view: CalendarRange
    evaluated_at_utc: str
    entries: list[dict[str, Any]]
    unplaced_items: list[dict[str, Any]]

    @property
    def coverage(self):
        return "incomplete" if self.unplaced_items else "complete"


def _discover(snapshot: ReadSnapshot, budget: CalendarBudget) -> tuple[str, ...]:
    """Resolve the whole authorized set once, including out-of-range support.

    Keep grant rows distinct for accounting, but count a candidate only once.
    The indexed grantee and owner branches mirror independent-read discovery.
    """
    p = snapshot.permissions
    budget.charge_proof(1 + len(p.groups))  # admitted identity and active memberships
    groups = sorted(p.groups)
    marks = ",".join("?" for _ in groups) or "NULL"
    grant = """
        JOIN item_access_owners a ON a.item_id=g.resource_id AND a.current_revision=g.resource_owner_revision
        WHERE g.resource_kind='item' AND g.status='active' AND g.starts_at_utc<=?
          AND (g.ends_at_utc IS NULL OR g.ends_at_utc>?)
          AND EXISTS (SELECT 1 FROM access_grant_operations o
              WHERE o.grant_id=g.grant_id AND o.revision=g.current_revision AND o.operation IN ('item.read','item.edit'))
    """
    rows = snapshot.db.execute(
        f"""SELECT item_id,NULL FROM item_access_owners WHERE owner_subject_id=?
        UNION ALL SELECT item_id,NULL FROM item_access_owners WHERE owner_group_id IN ({marks})
        UNION ALL SELECT g.resource_id,g.grant_id FROM access_grants g INDEXED BY access_grants_subject
          {grant} AND g.grantee_subject_id=?
        UNION ALL SELECT g.resource_id,g.grant_id FROM access_grants g INDEXED BY access_grants_group
          {grant} AND g.grantee_group_id IN ({marks})
        LIMIT ?""",
        (p.subject, *groups, p.now, p.now, p.subject, p.now, p.now, *groups, 101 - budget.proof_rows),
    )
    ids = set()
    for item_id, grant_id in rows:
        budget.charge_proof(1)
        if grant_id is not None:
            p.matched_grants.add(grant_id)
        if item_id not in ids:
            budget.candidates += 1
            if budget.candidates > 1000:
                raise read_error("capacity_exceeded")
            p.touch("item", item_id, "read")
            p.checked.add(("item", item_id, "read"))
            ids.add(item_id)
    p.discovery = p.core_discovery = True
    p.discovered = tuple(sorted(ids))
    return p.discovered


def _recurring(table, column):
    # Same historical seed lookup as current_recurrence_header_sql. A seed
    # can survive a version change that replaced the current anchor.
    return f"""EXISTS (SELECT 1 FROM {table} d
        CROSS JOIN recurrence_sets rs ON rs.seed_anchor_id=d.{column}
        CROSS JOIN recurrence_revisions rr ON rr.recurrence_set_id=rs.recurrence_set_id
        WHERE d.item_id=i.item_id AND rs.source_item_id=d.item_id AND rr.source_item_version<=i.current_version)"""


def _roots(snapshot, ids, view):
    if not ids:
        return []
    marks = ",".join("?" for _ in ids)
    rows = snapshot.db.execute(
        f"""SELECT i.item_id,i.item_type,i.status,i.current_version,v.title,
            e.event_status,t.task_status,e.start_anchor_id,e.end_anchor_id,t.due_anchor_id,t.defer_until_anchor_id,
            b.temporal_binding_id,b.source_item_id,
            CASE i.item_type WHEN 'event' THEN {_recurring("event_details", "start_anchor_id")}
                 ELSE {_recurring("task_details", "due_anchor_id")} END AS recurring
        FROM coordination_items i
        JOIN coordination_item_versions v ON v.item_id=i.item_id AND v.version=i.current_version
        LEFT JOIN event_details e ON e.item_id=i.item_id AND e.version=i.current_version
        LEFT JOIN task_details t ON t.item_id=i.item_id AND t.version=i.current_version
        LEFT JOIN relative_temporal_bindings b ON b.target_item_id=t.item_id AND b.target_anchor_role='task_due'
            AND b.binding_status='active' AND b.binding_mode='follow_source'
        WHERE i.item_id IN ({marks}) AND i.item_type IN ('event','task') AND i.status='active'
        ORDER BY i.item_id""",
        ids,
    )
    result = []
    for row in rows:
        status = row[row["item_type"] + "_status"]
        valid = {"scheduled", "cancelled"} if row["item_type"] == "event" else {"open", "done", "cancelled"}
        if status not in valid or not 1 <= len(row["title"]) <= 4096 or not re.fullmatch(r"[^\x00-\x1f\x7f]{1,256}", row["item_id"]):
            raise read_error("admission_unavailable")
        if not view.query["include_terminal"] and status in {"done", "cancelled"}:
            continue
        if row["recurring"]:
            # CAL2 must prove the whole series; never substitute its seed.
            raise read_error("admission_unavailable")
        result.append(row)
    return result


_ANCHORS = {
    "event": (("event_start", "start_anchor_id"), ("event_end", "end_anchor_id")),
    "task": (("task_due", "due_anchor_id"), ("task_defer_until", "defer_until_anchor_id")),
}


def _anchors(snapshot, roots):
    ids = sorted({row[key] for row in roots for _, key in _ANCHORS[row["item_type"]] if row[key] is not None})
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    return {
        r["anchor_id"]: dict(r)
        for r in snapshot.db.execute(
            f"SELECT * FROM temporal_anchors WHERE anchor_id IN ({marks})",
            ids,
        )
    }


def _place(snapshot, row, anchors, view, evaluated_at):
    # A required source must be in the admitted set before consulting its
    # binding state. No reverse traversal; snapshot bindings are independent.
    if row["temporal_binding_id"] is not None:
        source = row["source_item_id"]
        snapshot.permissions.touch("item", source, "read")
        if source not in snapshot.permissions.discovered:
            raise ValueError("unavailable binding")
        binding = load_temporal_binding(snapshot.db, row["temporal_binding_id"])
        if binding_state(snapshot.db, binding)[0] != "current":
            raise ValueError("stale binding")
    if row["item_type"] == "task" and row["due_anchor_id"] is None:
        return None
    facts = {}
    for role, field in _ANCHORS[row["item_type"]]:
        if row[field] is not None:
            value = project_anchor(anchors[row[field]], role)
            if value.get("timezone_database_version") == "system_current":
                raise ValueError("unpinned anchor")
            facts[role] = value
    return singleton_placement(view, facts, row[row["item_type"] + "_status"], evaluated_at)


def assemble_cores(snapshot, schemas, view, selection_id, evaluated_at) -> CalendarCores:
    budget = snapshot.budget
    p = snapshot.permissions
    if view.expected_epoch is not None and view.expected_epoch != str(p.identity["access_epoch"]):
        raise read_error("access_changed")
    roots = _roots(snapshot, _discover(snapshot, budget), view)
    anchors = _anchors(snapshot, roots)
    result = CalendarCores(selection_id, view, evaluated_at, [], [])
    for row in roots:
        budget.check()
        core = {k: row[k] for k in ("item_id", "item_type", "status", "title")}
        core.update(current_version=str(row["current_version"]), detail_status=row[row["item_type"] + "_status"])
        try:
            placement = _place(snapshot, row, anchors, view, evaluated_at)
        except (SpineValidationError, ValueError, KeyError, TypeError, OverflowError):
            core.update(time=dict(UNAVAILABLE_TIME), recurrence=None)
            result.unplaced_items.append(core)
        else:
            if placement is None:
                continue
            if not schemas.placement.is_valid(placement):
                raise read_error("admission_unavailable")
            core["placement"] = placement
            result.entries.append(core)
        budget.charge(core)
    result.entries.sort(key=entry_key)
    return result


def read_calendar_cores(config, reads, schemas: CalendarSchemas, body, *, selection, now, budget=None):
    """Single internal snapshot only. Never return this object from a route."""
    if budget is None:
        budget = CalendarBudget(reads, config=config)
    view = schemas.normalize(body)
    account, selection_id = _selected(selection)
    evaluated_at = now()
    with read_snapshot(
        config,
        reads,
        account,
        evaluated_at_utc=evaluated_at,
        budget=budget,
        permissions_factory=lambda db, account, at: PeopleReadPermissions(db, account, at, budget),
    ) as snapshot:
        return assemble_cores(snapshot, schemas, view, selection_id, evaluated_at)
