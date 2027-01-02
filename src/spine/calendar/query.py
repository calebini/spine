"""Single-snapshot plain-SQLite authority, discovery, and Calendar v2 range assembly (ADR 0009)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from itertools import batched
from typing import Any

from spine import timezones
from spine.calendar.context import ContextResolver
from spine.calendar.contracts import SNAPSHOT
from spine.calendar.placement import UNAVAILABLE_TIME, CalendarView, entry_key, place_item, project_anchor, view_for
from spine.calendar.postings import _seconds, certificate
from spine.calendar.request import CalendarQuery
from spine.calendar.series import HEADER, selected_support, series_entries
from spine.core.canonical_json import canonical_json_bytes
from spine.core.errors import SpineValidationError
from spine.ledger.recurrence import load_expansion_inputs
from spine.ledger.temporal_bindings import _target_equals_revision, _target_snapshot, binding_state, load_temporal_binding
from spine.web.permissions import SelectedIdentity
from spine.web.read_authorization import authorization_identity
from spine.web.read_contracts import read_error

ANCHORS = {
    "event": (("event_start", "start_anchor_id"), ("event_end", "end_anchor_id")),
    "task": (("task_due", "due_anchor_id"), ("task_defer_until", "defer_until_anchor_id")),
}
STATUS_BY_KIND = {"event": {"scheduled", "cancelled"}, "task": {"open", "done", "cancelled"}}
RUNAWAY_SQL_STEPS = 1_000_000
PROGRESS_QUANTUM = 1_000

type OwnerKey = tuple[str, str]
type Partition = tuple[str, str, str, str]


class Budget:
    """Defensive wall-clock, runaway-SQL, row, and byte limits (no VM-step side-channel proofs)."""

    def __init__(
        self,
        limits: dict[str, Any],
        *,
        clock: Callable[[], float] = time.monotonic,
        request_seconds: float | None = None,
        max_sql_steps: int = RUNAWAY_SQL_STEPS,
    ) -> None:
        self.clock = clock
        seconds = limits["operation_milliseconds"] / 1000
        if request_seconds is not None:
            seconds = min(seconds, request_seconds)
        self.deadline = clock() + seconds
        self.max_sql_steps = max_sql_steps
        self.sql_steps = 0
        self.interrupted = False

        self.authorized_candidate_rows = int(limits["authorized_candidate_rows"])
        self.logical_rows = int(limits["logical_rows"])
        self.recurrence_definition_rows = int(limits["recurrence_definition_rows"])
        self.recurrence_work_units = int(limits["recurrence_work_units"])
        self.core_reserved_bytes = int(limits["core_reserved_bytes"])
        self.optional_total_bytes = int(limits["optional_total_bytes"])
        self.section_bytes = int(limits["section_bytes"])
        self.response_bytes = int(limits["response_bytes"])
        self.optional_authorized_rows_per_section = int(limits["optional_authorized_rows_per_section"])
        self.total_role_rows_per_item_version = int(limits["total_role_rows_per_item_version"])
        self.relation_ids_per_root = int(limits["relation_ids_per_root"])

        self.definitions_spent = 0
        self.work_spent = 0
        self.core_bytes = 0

    def check(self) -> None:
        if self.interrupted or self.clock() >= self.deadline or self.sql_steps >= self.max_sql_steps:
            raise read_error("capacity_exceeded")

    def progress(self) -> int:
        self.sql_steps += PROGRESS_QUANTUM
        if self.clock() >= self.deadline or self.sql_steps >= self.max_sql_steps:
            self.interrupted = True
            return 1
        return 0

    def spend_definition(self) -> None:
        self.check()
        self.definitions_spent += 1
        if self.definitions_spent > self.recurrence_definition_rows:
            raise read_error("capacity_exceeded")

    def spend_work(self, units: int = 1) -> None:
        self.check()
        self.work_spent += units
        if self.work_spent > self.recurrence_work_units:
            raise read_error("capacity_exceeded")


class Authority:
    """Caller identity, admitted owner keys, and active item grants in one read-only snapshot."""

    def __init__(self, db: sqlite3.Connection, account_id: str, selection_id: str, now: str) -> None:
        self.db = db
        self.now = now
        selected = SelectedIdentity(db, account_id, now)
        self.identity = authorization_identity(_IdentityHolder(db, selected), selection_id)
        self.subject_id = str(self.identity["subject_id"])
        self.owner_keys: set[OwnerKey] = {("subject", self.subject_id)}
        self.adopted_groups: set[str] = set()
        self.shares: set[str] = set()
        self.valid_until: str | None = None
        self._owners_cache: dict[str, tuple[OwnerKey, int] | None] = {}
        self._expanded = False

    def _note_transition(self, when: str | None) -> None:
        if when and when > self.now and (self.valid_until is None or when < self.valid_until):
            self.valid_until = when

    def expand(self) -> None:
        if self._expanded:
            return
        self._expanded = True

        # Active and future adopted group memberships for the caller.
        rows = self.db.execute(
            """SELECT m.group_id, m.starts_at_utc, m.ends_at_utc
               FROM subject_memberships m
               JOIN adopted_access_groups a USING (group_id)
               JOIN subject_groups g USING (group_id)
               WHERE m.subject_id = ? AND m.status = 'active' AND g.status = 'active'""",
            (self.subject_id,),
        ).fetchall()
        for r in rows:
            starts, ends = str(r["starts_at_utc"]), r["ends_at_utc"]
            if starts > self.now:
                self._note_transition(starts)
                continue
            if ends is not None and str(ends) <= self.now:
                continue
            if ends is not None:
                self._note_transition(str(ends))
            group_id = str(r["group_id"])
            self.adopted_groups.add(group_id)
            self.owner_keys.add(("subject_group", group_id))

        # Active and future item read grants for subject or admitted groups.
        clauses = ["(g.grantee_kind = 'subject' AND g.grantee_subject_id = ?)"]
        params: list[Any] = [self.subject_id]
        if self.adopted_groups:
            marks = ",".join("?" for _ in self.adopted_groups)
            clauses.append(f"(g.grantee_kind = 'subject_group' AND g.grantee_group_id IN ({marks}))")
            params.extend(sorted(self.adopted_groups))

        grant_rows = self.db.execute(
            f"""SELECT g.resource_id, g.starts_at_utc, g.ends_at_utc,
                       o.owner_kind, o.owner_subject_id, o.owner_group_id, o.current_revision
                FROM access_grants g
                JOIN item_access_owners o
                  ON o.item_id = g.resource_id AND o.current_revision = g.resource_owner_revision
                WHERE g.status = 'active' AND g.resource_kind = 'item'
                  AND EXISTS (
                    SELECT 1 FROM access_grant_operations op
                    WHERE op.grant_id = g.grant_id AND op.revision = g.current_revision
                      AND op.operation IN ('item.read', 'item.edit')
                  )
                  AND ({' OR '.join(clauses)})""",
            tuple(params),
        ).fetchall()
        for r in grant_rows:
            starts, ends = str(r["starts_at_utc"]), r["ends_at_utc"]
            if starts > self.now:
                self._note_transition(starts)
                continue
            if ends is not None and str(ends) <= self.now:
                continue
            if ends is not None:
                self._note_transition(str(ends))
            owner_kind = str(r["owner_kind"])
            owner_id = str(r["owner_subject_id"] if owner_kind == "subject" else r["owner_group_id"])
            owner_key: OwnerKey = (owner_kind, owner_id)
            item_id = str(r["resource_id"])
            self._owners_cache[item_id] = (owner_key, int(r["current_revision"]))
            if owner_key not in self.owner_keys:
                self.shares.add(item_id)

    def _load_owners(self, ids: set[str]) -> None:
        missing = sorted(ids - self._owners_cache.keys())
        if not missing:
            return
        for chunk in batched(missing, 200):
            marks = ",".join("?" for _ in chunk)
            rows = self.db.execute(
                f"""SELECT item_id, owner_kind, owner_subject_id, owner_group_id, current_revision
                    FROM item_access_owners WHERE item_id IN ({marks})""",
                tuple(chunk),
            ).fetchall()
            found: dict[str, tuple[OwnerKey, int]] = {}
            for r in rows:
                kind = str(r["owner_kind"])
                oid = str(r["owner_subject_id"] if kind == "subject" else r["owner_group_id"])
                found[str(r["item_id"])] = ((kind, oid), int(r["current_revision"]))
            for item_id in chunk:
                self._owners_cache[item_id] = found.get(item_id)

    def filter_readable(self, ids: set[str]) -> set[str]:
        if not ids:
            return set()
        self._load_owners(ids)
        readable: set[str] = set()
        for item_id in ids:
            if item_id in self.shares:
                readable.add(item_id)
                continue
            owner = self._owners_cache.get(item_id)
            if owner is not None and owner[0] in self.owner_keys:
                readable.add(item_id)
        return readable

    def can_read(self, item_id: str) -> bool:
        return bool(self.filter_readable({item_id}))


@dataclass(frozen=True)
class _IdentityHolder:
    db: sqlite3.Connection
    permissions: SelectedIdentity


@dataclass
class CalendarAssembly:
    entries: list[dict[str, Any]]
    unplaced_items: list[dict[str, Any]]
    link_map: dict[str, Any]
    view: CalendarView
    evaluated_at_utc: str
    auth: Authority
    snapshot_hash: str

    @property
    def coverage(self) -> str:
        return "incomplete" if self.unplaced_items else "complete"


def _pin_trusted(pin_key: str, data: bytes, cache: dict[tuple[str, str], tuple[str, str] | None]) -> bool:
    if not isinstance(data, bytes) or not 1 <= len(data) <= 4096 or hashlib.sha256(data).hexdigest() != pin_key:
        return False
    try:
        pins = json.loads(data)
    except ValueError:
        return False
    if not isinstance(pins, list) or not 1 <= len(pins) <= 2:
        return False
    for pin in pins:
        if not isinstance(pin, list) or len(pin) != 4 or not all(isinstance(v, str) and v for v in pin):
            return False
        name, version, digest, size = pin
        if version == "system_current":
            return False
        if (name, version) not in cache:
            try:
                captured = timezones.resolve_timezone(name, version)
                cache[(name, version)] = (captured.sha256, str(len(captured.data)))
            except SpineValidationError:
                cache[(name, version)] = None
        if cache[(name, version)] != (digest, size):
            return False
    return True


def discover_candidates(
    db: sqlite3.Connection,
    auth: Authority,
    view: CalendarView,
    include_terminal: bool,
    budget: Budget,
) -> tuple[dict[str, Partition | None], set[Partition]]:
    """Use calendar_item, calendar_zone_set, and calendar_cover to find candidate item IDs."""
    hits: dict[str, Partition | None] = {}
    lanes = ("live", "terminal") if include_terminal else ("live",)
    scopes = [(kind, oid, lane) for kind, oid in sorted(auth.owner_keys) for lane in lanes]
    pin_cache: dict[tuple[str, str], tuple[str, str] | None] = {}
    partitions: dict[Partition, bool] = {}

    for kind, oid, lane in scopes:
        budget.check()
        partitions[(kind, oid, lane, "")] = True
        for pin_key, data in db.execute(
            "SELECT pin_key, pins FROM calendar_zone_set WHERE owner_kind = ? AND owner_id = ? AND lane = ?",
            (kind, oid, lane),
        ).fetchall():
            partitions[(kind, oid, lane, str(pin_key))] = _pin_trusted(str(pin_key), data, pin_cache)

    def collect(sql: str, params: tuple[Any, ...], part: Partition | None) -> None:
        budget.check()
        room = budget.authorized_candidate_rows - len(hits) - len(auth.shares)
        for (item_id,) in db.execute(sql + " LIMIT ?", (*params, max(0, room) + 1)).fetchall():
            key = str(item_id)
            if key in hits or key in auth.shares:
                continue
            if room <= 0:
                raise read_error("capacity_exceeded")
            hits[key] = part
            room -= 1

    for kind, oid, lane in scopes:
        collect(
            """SELECT item_id FROM calendar_item INDEXED BY calendar_evaluate
               WHERE class = 'evaluate' AND owner_kind = ? AND owner_id = ? AND lane = ?""",
            (kind, oid, lane),
            None,
        )

    for part, trusted in partitions.items():
        if not trusted:
            collect(
                """SELECT item_id FROM calendar_item INDEXED BY calendar_start
                   WHERE class = 'stable' AND owner_kind = ? AND owner_id = ? AND lane = ? AND pin_key = ?""",
                part,
                part,
            )
            continue
        bases = ("utc", "civil") if part[3] else ("utc",)
        for basis in bases:
            if basis == "utc":
                lo, hi, levels = _seconds(view.start_utc), _seconds(view.stop_utc), 39
            else:
                lo, hi, levels = view.first.toordinal() - 1, view.stop.toordinal() - 1, 22
            collect(
                """SELECT item_id FROM calendar_item INDEXED BY calendar_start
                   WHERE class = 'stable' AND owner_kind = ? AND owner_id = ? AND lane = ? AND pin_key = ?
                     AND basis = ? AND lo >= ? AND lo < ?""",
                (*part, basis, lo, hi),
                part,
            )
            cover_pairs = [(level, lo >> level) for level in range(levels)]
            values_sql = ",".join("(?,?)" for _ in cover_pairs)
            flat_pairs = [val for pair in cover_pairs for val in pair]
            collect(
                f"""WITH d(lev, blk) AS (VALUES {values_sql})
                    SELECT c.item_id FROM d
                    JOIN calendar_cover c
                      ON c.owner_kind = ? AND c.owner_id = ? AND c.lane = ? AND c.pin_key = ?
                     AND c.basis = ? AND c.level = d.lev AND c.block = d.blk""",
                (*flat_pairs, *part, basis),
                part,
            )

    for item_id in auth.shares:
        hits.setdefault(item_id, None)
    if len(hits) > budget.authorized_candidate_rows:
        raise read_error("capacity_exceeded")
    return hits, {part for part, ok in partitions.items() if not ok}


def _summary_from_row(row: dict[str, Any]) -> dict[str, Any]:
    kind = str(row["item_type"])
    status = str(row["status"])
    title = str(row["title"])
    version = int(row["current_version"])
    if kind not in ("event", "task", "project", "collection") or status not in ("active", "archived"):
        raise read_error("admission_unavailable")
    if not 1 <= len(title) <= 4096 or version < 1:
        raise read_error("admission_unavailable")
    for detail_kind, valid in STATUS_BY_KIND.items():
        val = row[f"{detail_kind}_status"]
        if (kind == detail_kind and val not in valid) or (kind != detail_kind and val is not None):
            raise read_error("admission_unavailable")
    return {
        "item_id": str(row["item_id"]),
        "item_type": kind,
        "current_version": str(version),
        "title": title,
        "status": status,
        "detail_status": row.get(f"{kind}_status"),
    }


def fetch_summaries(db: sqlite3.Connection, ids: set[str]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for chunk in batched(sorted(ids), 200):
        marks = ",".join("?" for _ in chunk)
        rows = db.execute(
            f"""SELECT i.item_id, i.item_type, i.status, i.current_version, v.title,
                       e.event_status, t.task_status
                FROM coordination_items i
                JOIN coordination_item_versions v ON v.item_id = i.item_id AND v.version = i.current_version
                LEFT JOIN event_details e ON e.item_id = i.item_id AND e.version = i.current_version
                LEFT JOIN task_details t ON t.item_id = i.item_id AND t.version = i.current_version
                WHERE i.item_id IN ({marks})""",
            tuple(chunk),
        ).fetchall()
        for r in rows:
            summary = _summary_from_row(dict(r))
            result[summary["item_id"]] = summary
    return result


def _fetch_roots(db: sqlite3.Connection, ids: set[str]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for chunk in batched(sorted(ids), 200):
        marks = ",".join("?" for _ in chunk)
        rows = db.execute(
            f"""SELECT i.item_id, i.item_type, i.status, i.current_version, i.updated_at_utc, v.title,
                       e.event_status, e.start_anchor_id, e.end_anchor_id,
                       t.task_status, t.due_anchor_id, t.defer_until_anchor_id, t.completed_at_utc,
                       b.temporal_binding_id, b.source_item_id,
                       p.class AS cal_class, p.pin_key AS cal_pin_key, p.basis AS cal_basis,
                       p.lo AS cal_lo, p.hi AS cal_hi
                FROM coordination_items i
                JOIN coordination_item_versions v ON v.item_id = i.item_id AND v.version = i.current_version
                LEFT JOIN event_details e ON e.item_id = i.item_id AND e.version = i.current_version
                LEFT JOIN task_details t ON t.item_id = i.item_id AND t.version = i.current_version
                LEFT JOIN relative_temporal_bindings b
                  ON b.target_item_id = t.item_id AND b.target_anchor_role = 'task_due'
                 AND b.binding_status = 'active' AND b.binding_mode = 'follow_source'
                LEFT JOIN calendar_item p ON p.item_id = i.item_id
                WHERE i.item_id IN ({marks})""",
            tuple(chunk),
        ).fetchall()
        for r in rows:
            d = dict(r)
            _summary_from_row(d)
            result[str(d["item_id"])] = d
    return result


def _load_revisions(db: sqlite3.Connection, roots: list[dict[str, Any]]) -> list[str]:
    if not roots:
        return []
    item_ids = [str(r["item_id"]) for r in roots]
    sources: dict[str, tuple[str, str]] = {}
    for chunk in batched(item_ids, 200):
        marks = ",".join("?" for _ in chunk)
        for r in db.execute(
            f"SELECT source_item_id, recurrence_set_id, seed_anchor_id FROM recurrence_sets WHERE source_item_id IN ({marks})",
            tuple(chunk),
        ).fetchall():
            sources[str(r["source_item_id"])] = (str(r["recurrence_set_id"]), str(r["seed_anchor_id"]))

    revisions: list[str] = []
    for row in roots:
        item_id = str(row["item_id"])
        row["revision"] = None
        if item_id not in sources:
            continue
        series_id, _seed = sources[item_id]
        latest = db.execute(
            """SELECT recurrence_revision_id FROM recurrence_revisions
               WHERE recurrence_set_id = ? AND source_item_version <= ?
               ORDER BY source_item_version DESC, revision_number DESC
               LIMIT 1""",
            (series_id, int(row["current_version"])),
        ).fetchone()
        if latest is not None:
            row["revision"] = str(latest[0])
            revisions.append(str(latest[0]))
    return revisions


def _binding_current(
    db: sqlite3.Connection,
    binding: dict[str, Any],
    sources: dict[str, dict[str, Any]],
    definitions: dict[str, Any],
    budget: Budget,
) -> bool:
    revision = binding["latest_revision"]
    if revision["source_scope"] == "item":
        return binding_state(db, binding)[0] == "current"
    source = sources.get(binding["source_item_id"])
    if (
        not source
        or source["item_type"] != "event"
        or source["event_status"] != "scheduled"
        or not source.get("revision")
        or source["revision"] != revision["source_recurrence_revision_id"]
        or str(source["current_version"]) != revision["source_target_version"]
    ):
        return False
    target = _target_snapshot(db, binding["target_item_id"])
    if not target or target["terminal"] or not _target_equals_revision(target, revision):
        return False
    edge = db.execute(
        """SELECT 1 FROM coordination_item_relations
           WHERE relation_id = ? AND source_item_id = ? AND target_item_id = ?
             AND relation_status = 'active' AND relation_type = 'part_of'""",
        (binding["relationship_id"], binding["target_item_id"], binding["source_item_id"]),
    ).fetchone()
    proof = db.execute(
        """SELECT 1 FROM occurrence_provenance
           WHERE occurrence_provenance_id = ? AND item_id = ?
             AND recurrence_revision_id = ? AND occurrence_key = ?
             AND consumer = 'temporal_binding' AND management_status = 'active' AND actionable = 1""",
        (
            revision["source_occurrence_provenance_id"],
            binding["source_item_id"],
            source["revision"],
            revision["source_occurrence_key"],
        ),
    ).fetchone()
    return bool(edge and proof and selected_support(definitions[source["revision"]], revision, budget))


def _project_facts(
    db: sqlite3.Connection,
    auth: Authority,
    row: dict[str, Any],
    anchors: dict[str, sqlite3.Row],
    certified: bool,
    sources: dict[str, dict[str, Any]],
    definitions: dict[str, Any],
    budget: Budget,
) -> dict[str, Any] | None:
    if row["temporal_binding_id"] is not None:
        source_id = str(row["source_item_id"])
        if not auth.can_read(source_id):
            raise ValueError("unavailable prerequisite")
        binding = load_temporal_binding(db, str(row["temporal_binding_id"]))
        if not _binding_current(db, binding, sources, definitions, budget):
            raise ValueError("stale prerequisite")

    event = row["item_type"] == "event"
    primary, secondary = ANCHORS[row["item_type"]]
    if row[primary[1]] is None:
        if event or row["revision"] or row["temporal_binding_id"]:
            raise ValueError("missing primary")
        return None
    if row["cal_class"] == "stable" and not certified:
        try:
            certificate(anchors[row[primary[1]]], anchors.get(row[secondary[1]]), event)
        except (ValueError, SpineValidationError, TypeError, OverflowError):
            raise ValueError("unavailable certificate") from None

    result: dict[str, Any] = {}
    for role, col in (primary, secondary):
        if row[col] is not None:
            anchor = dict(anchors[row[col]])
            if anchor.get("timezone_database_version") == "system_current":
                raise ValueError("unpinned timezone")
            result[role] = project_anchor(anchor, role)
    return result


def compute_snapshot_hash(
    *,
    query_hash: str,
    evaluated_at_utc: str,
    coverage: str,
    entries: list[dict[str, Any]],
    unplaced_items: list[dict[str, Any]],
    link_map: dict[str, Any],
) -> str:
    snapshot = {
        "contract_version": SNAPSHOT,
        "route": "calendar.range",
        "query_hash": query_hash,
        "evaluated_at_utc": evaluated_at_utc,
        "coverage": coverage,
        "entries": entries,
        "unplaced_items": unplaced_items,
        "link_map": link_map,
    }
    return hashlib.sha256(canonical_json_bytes(snapshot)).hexdigest()


def assemble_range(
    db: sqlite3.Connection,
    query: CalendarQuery,
    auth: Authority,
    evaluated_at_utc: str,
    budget: Budget,
) -> CalendarAssembly:
    """Assemble the complete authorized Calendar v2 range result in one read-only snapshot."""
    auth.expand()
    view = view_for(query)
    include_terminal = bool(query.normalized["include_terminal"])

    hits, invalid_parts = discover_candidates(db, auth, view, include_terminal, budget)
    readable_ids = auth.filter_readable(set(hits))
    fetched = _fetch_roots(db, readable_ids)

    roots: list[dict[str, Any]] = []
    anchor_ids: set[str] = set()
    for item_id, row in fetched.items():
        if row["item_type"] not in STATUS_BY_KIND or row["status"] == "archived":
            continue
        detail_status = row[f"{row['item_type']}_status"]
        if detail_status not in ("scheduled", "open") and not include_terminal:
            continue
        roots.append(row)
        for _, col in ANCHORS[row["item_type"]]:
            if row[col] is not None:
                anchor_ids.add(str(row[col]))

    anchors: dict[str, sqlite3.Row] = {}
    for chunk in batched(sorted(anchor_ids), 200):
        marks = ",".join("?" for _ in chunk)
        for r in db.execute(f"SELECT * FROM temporal_anchors WHERE anchor_id IN ({marks})", tuple(chunk)).fetchall():
            anchors[str(r["anchor_id"])] = r

    revisions = _load_revisions(db, roots)
    definitions = load_expansion_inputs(
        db,
        revisions,
        remaining_rows=budget.recurrence_definition_rows,
        spend_row=budget.spend_definition,
        spend_work=budget.check,
    )

    placed: list[dict[str, Any]] = []
    unplaced: list[dict[str, Any]] = []
    parents: dict[str, dict[str, Any]] = {}
    sources = {str(r["item_id"]): r for r in roots}

    def _add(target: list[dict[str, Any]], value: dict[str, Any]) -> None:
        budget.check()
        if len(placed) + len(unplaced) >= budget.logical_rows:
            raise read_error("capacity_exceeded")
        budget.core_bytes += len(canonical_json_bytes(value))
        if budget.core_bytes > budget.core_reserved_bytes:
            raise read_error("capacity_exceeded")
        target.append(value)

    for row in roots:
        item_id = str(row["item_id"])
        core = _summary_from_row(row)
        series = definitions.get(row["revision"]) if row["revision"] else None
        first_idx = len(placed)
        try:
            part = hits.get(item_id)
            certified = part is not None and part not in invalid_parts
            facts = _project_facts(db, auth, row, anchors, certified, sources, definitions, budget)
            if facts is None:
                continue
            if series is None:
                placement = place_item(view, facts, core["detail_status"], evaluated_at_utc)
                if placement is not None:
                    _add(placed, {**core, "placement": placement})
            else:
                terminal_cutoff_date: str | None = None
                if core["detail_status"] in ("done", "cancelled"):
                    terminal_at = (
                        row.get("completed_at_utc") or row.get("updated_at_utc")
                        if core["detail_status"] == "done"
                        else row.get("updated_at_utc")
                    )
                    if terminal_at:
                        terminal_cutoff_date = datetime.fromisoformat(str(terminal_at)).astimezone(view.zone).date().isoformat()
                        if view.query["start_date"] > terminal_cutoff_date:
                            continue
                for entry in series_entries(
                    view, series, facts, core, evaluated_at_utc, budget, terminal_cutoff_date=terminal_cutoff_date
                ):
                    _add(placed, entry)
            if len(placed) == first_idx:
                continue
        except (SpineValidationError, ValueError, OverflowError):
            del placed[first_idx:]
            header = {k: series[k] for k in HEADER} if series else None
            _add(unplaced, {**core, "time": dict(UNAVAILABLE_TIME), "recurrence": header})
        parents[item_id] = core

    placed.sort(key=entry_key)
    unplaced.sort(key=lambda r: r["item_id"])

    stream = [*placed, *unplaced]
    context = ContextResolver(db, auth, parents, budget)
    link_map = context.resolve_all(stream, query.include)

    coverage = "incomplete" if unplaced else "complete"
    snapshot_hash = compute_snapshot_hash(
        query_hash=query.query_hash,
        evaluated_at_utc=evaluated_at_utc,
        coverage=coverage,
        entries=placed,
        unplaced_items=unplaced,
        link_map=link_map,
    )
    return CalendarAssembly(
        entries=placed,
        unplaced_items=unplaced,
        link_map=link_map,
        view=view,
        evaluated_at_utc=evaluated_at_utc,
        auth=auth,
        snapshot_hash=snapshot_hash,
    )
