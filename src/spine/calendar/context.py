"""Authorized one-hop Calendar v2 context sections on plain SQLite (ADR 0009)."""

from __future__ import annotations

import json
import sqlite3
from typing import TYPE_CHECKING, Any

from spine.commands.receipts import command_derived_id
from spine.core.canonical_json import canonical_json_bytes
from spine.core.people import RoleAssociation, managed_role, people_id
from spine.ledger.calendar_index_migration import INDEX_NAME as BARE_RELATION_INDEX
from spine.ledger.people import PeopleSnapshot
from spine.services.people_directory import validated_subject

if TYPE_CHECKING:
    from spine.calendar.query import Authority, Budget

SECTION_ORDER = ("primary_location", "people", "linked_items")


def _proves_inline_location(receipt: sqlite3.Row, item_id: str, location_id: str) -> bool:
    command = str(receipt["command"])
    path = {
        "schedule.create": "/item/primary_location/location",
        "schedule.update": "/patch/primary_location/location",
    }[command]
    identity = command_derived_id(
        prefix="location", command=command, command_id=str(receipt["command_id"]), row_role="location", request_path=path
    )
    if identity != location_id:
        return False
    semantic = json.loads(receipt["semantic_facts_json"])
    facts = json.loads(receipt["result_identity_facts_json"])
    if command == "schedule.create":
        authored = semantic.get("item", {}).get("primary_location", {})
        location = facts.get("primary_location", {})
    else:
        authored = semantic.get("normalized_primary_location") or {}
        location = facts.get("primary_location_change", {}).get("current") or {}
    return bool(facts.get("item_id") == item_id and authored.get("mode") == "create" and location.get("location_id") == location_id)


def _unavailable() -> dict[str, Any]:
    return {
        "scope": "authorized_only",
        "availability": "unavailable",
        "coverage": "incomplete",
        "reason_code": "context_unavailable",
    }


def _not_requested() -> dict[str, Any]:
    return {"scope": "authorized_only", "availability": "not_requested"}


def _available(value: Any) -> dict[str, Any]:
    return {
        "scope": "authorized_only",
        "availability": "available",
        "coverage": "complete",
        "value": value,
    }


class ContextResolver:
    """Resolve authorized primary_location, people, and linked_items per parent item."""

    def __init__(
        self,
        db: sqlite3.Connection,
        auth: Authority,
        roots: dict[str, dict[str, Any]],
        budget: Budget,
    ) -> None:
        self.db = db
        self.auth = auth
        self.roots = roots
        self.budget = budget
        self.endpoints: dict[str, dict[str, Any]] = dict(roots)
        self.relations: dict[str, dict[str, Any]] = {}
        self._labels: dict[str, dict[str, Any]] = {}
        self._caller_directory_groups: set[str] | None = None
        self._optional_bytes = 0

    def project_link_map(self, relation_ids: list[str]) -> dict[str, Any]:
        edges = [self.relations[rid] for rid in relation_ids]
        item_ids = {edge[side] for edge in edges for side in ("source_item_id", "target_item_id")}
        return {
            "relations": edges,
            "endpoints": [self.endpoints[iid] for iid in sorted(item_ids)],
        }

    def resolve_all(
        self,
        stream: list[dict[str, Any]],
        requested: tuple[str, ...],
    ) -> dict[str, Any]:
        """Attach sections to every row in stream and return the full-result link_map."""
        requested_set = set(requested)
        per_parent: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
        seen_parents: list[tuple[str, str]] = []
        for row in stream:
            key = (row["item_id"], row["current_version"])
            if key not in per_parent:
                per_parent[key] = {}
                seen_parents.append(key)

        for item_id, version in seen_parents:
            sections: dict[str, dict[str, Any]] = {}
            for name in SECTION_ORDER:
                self.budget.check()
                if name not in requested_set:
                    sections[name] = _not_requested()
                    continue
                sections[name] = self._resolve_section(item_id, version, name)
            per_parent[(item_id, version)] = sections

        all_relation_ids: set[str] = set()
        for row in stream:
            sections = per_parent[(row["item_id"], row["current_version"])]
            row["sections"] = sections
            linked = sections["linked_items"]
            if linked["availability"] == "available":
                all_relation_ids.update(linked["value"]["relation_ids"])
        return self.project_link_map(sorted(all_relation_ids))

    def _resolve_section(self, item_id: str, version: str, name: str) -> dict[str, Any]:
        link_map_for_size: dict[str, Any] | None = None
        if name == "primary_location":
            value = self._primary_location(item_id, int(version))
            if value is _OVERFLOW:
                return _unavailable()
        elif name == "people":
            value = self._people(self.roots[item_id])
            if value is _OVERFLOW:
                return _unavailable()
        else:
            rel_ids = self._links(item_id)
            if rel_ids is _OVERFLOW:
                return _unavailable()
            value = {"relation_ids": rel_ids}
            link_map_for_size = self.project_link_map(rel_ids)

        wrapper = _available(value)
        standalone_bytes = len(canonical_json_bytes(wrapper))
        if link_map_for_size is not None:
            standalone_bytes += len(canonical_json_bytes(link_map_for_size))
        if (
            standalone_bytes > self.budget.section_bytes
            or self._optional_bytes + standalone_bytes > self.budget.optional_total_bytes
        ):
            return _unavailable()
        self._optional_bytes += standalone_bytes
        return wrapper

    def _primary_location(self, item_id: str, version: int) -> Any:
        rows = self.db.execute(
            """SELECT item_location_id, location_id, role
               FROM item_locations
               WHERE item_id = ? AND version = ? AND role = 'primary'
               LIMIT 2""",
            (item_id, version),
        ).fetchall()
        if not rows:
            return None
        if len(rows) > 1:
            return _OVERFLOW
        edge = dict(rows[0])
        location_id = str(edge["location_id"])
        receipts = self.db.execute(
            """SELECT command, command_id, semantic_facts_json, result_identity_facts_json
               FROM command_receipts
               WHERE item_id = ? AND command IN ('schedule.create', 'schedule.update')
               LIMIT 101""",
            (item_id,),
        ).fetchall()
        if len(receipts) > 100:
            return _OVERFLOW
        for receipt in receipts:
            if _proves_inline_location(receipt, item_id, location_id):
                loc = self.db.execute(
                    "SELECT label, kind, address_text FROM locations WHERE location_id = ?",
                    (location_id,),
                ).fetchone()
                if loc is None:
                    return None
                return {**edge, **{k: v for k, v in dict(loc).items() if v is not None}}
        return None

    def _directory_groups(self) -> set[str]:
        if self._caller_directory_groups is None:
            rows = self.db.execute(
                """SELECT DISTINCT m.group_id
                   FROM subject_memberships m
                   JOIN subject_groups g USING (group_id)
                   WHERE m.subject_id = ? AND m.status = 'active' AND g.status = 'active'
                     AND m.starts_at_utc <= ? AND (m.ends_at_utc IS NULL OR m.ends_at_utc > ?)""",
                (self.auth.subject_id, self.auth.now, self.auth.now),
            ).fetchall()
            self._caller_directory_groups = {str(r[0]) for r in rows}
        return self._caller_directory_groups

    def _label_for(self, subject_id: str) -> dict[str, Any]:
        if subject_id in self._labels:
            return self._labels[subject_id]
        disclosed = subject_id == self.auth.subject_id
        if not disclosed:
            groups = self._directory_groups()
            if groups:
                placeholders = ",".join("?" for _ in groups)
                hit = self.db.execute(
                    f"""SELECT 1 FROM subject_memberships
                        WHERE subject_id = ? AND status = 'active'
                          AND starts_at_utc <= ? AND (ends_at_utc IS NULL OR ends_at_utc > ?)
                          AND group_id IN ({placeholders})
                        LIMIT 1""",
                    (subject_id, self.auth.now, self.auth.now, *sorted(groups)),
                ).fetchone()
                disclosed = hit is not None
        if not disclosed:
            label = {"availability": "not_disclosed"}
        else:
            row = self.db.execute(
                """SELECT subject_id, subject_kind, display_name, status, updated_at_utc
                   FROM subjects WHERE subject_id = ?""",
                (subject_id,),
            ).fetchone()
            parsed = validated_subject(row)
            label = {
                "availability": "available",
                "display_name": parsed["display_name"],
                "subject_kind": parsed["subject_kind"],
                "status": parsed["status"],
            }
        self._labels[subject_id] = label
        return label

    def _people(self, root: dict[str, Any]) -> Any:
        limit = self.budget.total_role_rows_per_item_version
        item_id = root["item_id"]
        version = int(root["current_version"])
        rows = self.db.execute(
            """SELECT item_subject_role_id, subject_id, role, status
               FROM item_subject_roles
               WHERE item_id = ? AND version = ?
               LIMIT ?""",
            (item_id, version, limit + 1),
        ).fetchall()
        if len(rows) > limit:
            return _OVERFLOW
        role = managed_role(root["item_type"])
        associations = tuple(
            RoleAssociation(people_id(r["item_subject_role_id"]), people_id(r["subject_id"]), role, r["status"])
            for r in sorted(rows, key=lambda x: str(x["subject_id"]))
            if r["role"] == role
        )
        snapshot = PeopleSnapshot(item_id, root["item_type"], version, version, associations)
        subject_ids = sorted({a.subject_id for a in snapshot.associations})
        projection = {
            "item_id": snapshot.item_id,
            "item_type": snapshot.item_type,
            "item_version": str(snapshot.item_version),
            "associations": [
                {
                    "item_subject_role_id": a.item_subject_role_id,
                    "subject_id": a.subject_id,
                    "role": a.role,
                    "status": a.status,
                }
                for a in snapshot.associations
            ],
            "subjects": [
                {"subject_id": sid, "label": self._label_for(sid)}
                for sid in subject_ids
            ],
        }
        state = None
        if root["item_type"] == "task":
            state = "assigned" if any(a.status == "active" for a in associations) else "unassigned"
        return {"projection": projection, "responsibility_state": state}

    def _links(self, root_id: str) -> Any:
        from spine.calendar.query import fetch_summaries

        max_rows = self.budget.optional_authorized_rows_per_section
        rel_ids: set[str] = set()

        for owner_kind, owner_id in sorted(self.auth.owner_keys):
            hits = self.db.execute(
                """SELECT relation_id FROM calendar_neighbor
                   WHERE root_id = ? AND owner_kind = ? AND owner_id = ?
                   LIMIT ?""",
                (root_id, owner_kind, owner_id, max_rows + 1 - len(rel_ids)),
            ).fetchall()
            for r in hits:
                rel_ids.add(str(r[0]))
            if len(rel_ids) > max_rows:
                return _OVERFLOW

        if self.auth.shares:
            for shared_id in sorted(self.auth.shares):
                for a, b in ((root_id, shared_id), (shared_id, root_id)):
                    hits = self.db.execute(
                        f"""SELECT relation_id FROM coordination_item_relations INDEXED BY {BARE_RELATION_INDEX}
                            WHERE source_item_id = ? AND target_item_id = ?
                              AND relation_status = 'active'
                              AND (metadata_json IS NULL OR metadata_json = '{{}}')
                            LIMIT ?""",
                        (a, b, max_rows + 1 - len(rel_ids)),
                    ).fetchall()
                    for r in hits:
                        rel_ids.add(str(r[0]))
                    if len(rel_ids) > max_rows:
                        return _OVERFLOW

        if not rel_ids:
            return []

        ordered_ids = sorted(rel_ids)
        missing_rels = [rid for rid in ordered_ids if rid not in self.relations]
        if missing_rels:
            placeholders = ",".join("?" for _ in missing_rels)
            rows = self.db.execute(
                f"""SELECT relation_id, source_item_id, target_item_id, relation_type, relation_status, metadata_json
                    FROM coordination_item_relations
                    WHERE relation_id IN ({placeholders})""",
                tuple(missing_rels),
            ).fetchall()
            for r in rows:
                if (
                    r["relation_status"] != "active"
                    or r["metadata_json"] not in (None, "{}")
                    or r["relation_type"] not in ("part_of", "depends_on")
                ):
                    continue
                self.relations[str(r["relation_id"])] = {
                    "relation_id": str(r["relation_id"]),
                    "source_item_id": str(r["source_item_id"]),
                    "target_item_id": str(r["target_item_id"]),
                    "relation_type": str(r["relation_type"]),
                    "relation_status": str(r["relation_status"]),
                }

        authorized_ids: list[str] = []
        candidate_endpoints: set[str] = set()
        for rid in ordered_ids:
            edge = self.relations.get(rid)
            if edge is None:
                continue
            candidate_endpoints.add(edge["source_item_id"])
            candidate_endpoints.add(edge["target_item_id"])

        readable_endpoints = self.auth.filter_readable(candidate_endpoints)
        needed_endpoints = readable_endpoints - self.endpoints.keys()
        if needed_endpoints:
            self.endpoints.update(fetch_summaries(self.db, needed_endpoints))

        final_endpoints: set[str] = set()
        for rid in ordered_ids:
            edge = self.relations.get(rid)
            if edge is None:
                continue
            if edge["source_item_id"] in readable_endpoints and edge["target_item_id"] in readable_endpoints:
                authorized_ids.append(rid)
                final_endpoints.add(edge["source_item_id"])
                final_endpoints.add(edge["target_item_id"])

        if len(authorized_ids) > self.budget.relation_ids_per_root or len(authorized_ids) + len(final_endpoints) > max_rows:
            return _OVERFLOW
        return authorized_ids


_OVERFLOW = object()
