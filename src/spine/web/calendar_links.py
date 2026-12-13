"""Authorized one-hop membership and canonical endpoint summaries for calendar reads."""

from __future__ import annotations

from dataclasses import dataclass, field

from spine.ledger.calendar_index_migration import INDEX_NAME
from spine.web.read_context import OptionalReadUnavailable


@dataclass
class CalendarLinks:
    relations: dict = field(default_factory=dict)
    endpoints: dict = field(default_factory=dict)
    incident: dict = field(default_factory=dict)

    def project(self, relation_ids):
        """Freeze only the union of complete memberships; never infer the inverse."""
        edges = [self.relations[k] for k in sorted(relation_ids)]
        items = {edge[field] for edge in edges for field in ("source_item_id", "target_item_id")}
        return {"relations": edges, "endpoints": [self.endpoints[k] for k in sorted(items)]}


def _incident_rows(db, roots, support):
    # Both sides of each indexed probe are independently readable. The
    # second branch contributes incoming context only, never a second hop.
    # Enumerate authorized pairs explicitly. Nested IN probes let SQLite
    # skip whole runs based on whether a source has *any* outgoing edge.
    def branch(left, right):
        return f"""SELECT relation_id,relation_type,source_item_id,target_item_id,relation_status
            FROM {left} a CROSS JOIN {right} b
            CROSS JOIN coordination_item_relations INDEXED BY {INDEX_NAME}
            WHERE source_item_id IS a.id AND target_item_id IS b.id
              AND relation_status='active' AND (metadata_json IS NULL OR metadata_json='{{}}')"""

    def values(ids):
        # Set the CTE's affinity once, rather than converting every pair.
        # Both endpoints are non-null. IS avoids per-pair null guards.
        return "(VALUES (CAST(? AS TEXT))" + ",(?)" * (len(ids) - 1) + ")"

    sql = f"WITH roots(id) AS {values(roots)}"
    if support:
        sql += f""", support(id) AS {values(support)}
             {branch("roots", "roots")} UNION ALL {branch("roots", "support")} UNION ALL {branch("support", "roots")}"""
    else:
        sql += " " + branch("roots", "roots")
    return db.execute(sql, (*roots, *support))


def _pair_reserve(roots: int, support: int) -> int:
    """Conservative VM allowance for the three bounded, indexed pair loops.

    An empty index can short-circuit almost all probes. Base the decision on
    authorized IDs, not this optimization. Allow for statement setup, loading
    the two ID sets and seeking each pair; actual instructions remain metered.
    """
    pairs = roots * roots + 2 * roots * support
    return 128 + 12 * (roots + support) + 6 * pairs


def load_links(snapshot, roots):
    links = CalendarLinks(incident={k: [] for k in roots})
    support = sorted(set(snapshot.permissions.discovered) - roots.keys())
    budget = snapshot.budget
    room = budget.optional_stop - budget.steps["optional"]
    planned = _pair_reserve(len(roots), len(support))
    if planned >= room:
        raise OptionalReadUnavailable
    participating = set()
    for row in _incident_rows(snapshot.db, roots, support):
        if row["relation_type"] not in ("part_of", "depends_on"):
            continue
        planned += 12  # Fetch and emit one authorized relation.
        if planned >= room:
            raise OptionalReadUnavailable
        identity = row["relation_id"]
        links.relations[identity] = dict(row)
        for endpoint in {row["source_item_id"], row["target_item_id"]}:
            participating.add(endpoint)
            if endpoint in roots:
                links.incident[endpoint].append(identity)
    # Links are last. Keep the actual meter intact and do not spend a
    # data-dependent early exit on additional endpoint summaries.
    endpoint_start = budget.steps["optional"]
    links.endpoints.update((k, roots[k]) for k in participating & roots.keys())
    missing = sorted(participating - roots.keys())
    if missing:
        marks = ",".join("?" for _ in missing)
        rows = snapshot.db.execute(
            f"""SELECT i.item_id, i.item_type, i.status, CAST(i.current_version AS TEXT) AS current_version, v.title,
                    CASE i.item_type WHEN 'event' THEN e.event_status WHEN 'task' THEN t.task_status END AS detail_status
                FROM coordination_items i
                JOIN coordination_item_versions v ON v.item_id=i.item_id AND v.version=i.current_version
                LEFT JOIN event_details e ON e.item_id=i.item_id AND e.version=i.current_version
                LEFT JOIN task_details t ON t.item_id=i.item_id AND t.version=i.current_version
                WHERE i.item_id IN ({marks})""",
            missing,
        )
        links.endpoints.update((r["item_id"], dict(r)) for r in rows)
    if participating != links.endpoints.keys() or planned + (budget.steps["optional"] - endpoint_start) >= room:
        raise OptionalReadUnavailable
    budget.witness("links", links.relations, links.endpoints)
    return links
