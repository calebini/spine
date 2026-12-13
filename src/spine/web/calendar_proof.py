"""Private calendar authority proofs. No resource inventory goes into a cursor."""

from __future__ import annotations

from dataclasses import dataclass

from spine.web.read_authorization import authorization_deadline
from spine.web.read_context import OptionalReadUnavailable
from spine.web.read_contracts import read_error


@dataclass(frozen=True)
class CalendarProof:
    evidence: str
    source_snapshot_hash: str
    valid_until: str | None


def finish_authority(snapshot):
    """Complete evidence for the rows charged at admission, discovery and context.

    Resolve the already counted owner and grant keys in batches, never via
    authorization_facts' individual resource probes. Discovery includes
    terminal, archived and out-of-range candidates, not just emitted roots.
    """
    p, db, budget = snapshot.permissions, snapshot.db, snapshot.budget
    if p.groups:
        memberships = db.execute(
            """SELECT m.* FROM subject_memberships m JOIN adopted_access_groups a USING(group_id)
            JOIN subject_groups g USING(group_id)
            WHERE m.subject_id=? AND m.status='active' AND m.starts_at_utc<=? AND g.status='active'
            ORDER BY m.group_id LIMIT 101""",
            (p.subject, p.now),
        )
        budget.witness("membership", [dict(r) for r in memberships])
    if p.discovered:
        marks = ",".join("?" for _ in p.discovered)
        rows = db.execute(
            f"""SELECT a.*,i.current_version,i.item_type,i.status AS item_status
            FROM item_access_owners a JOIN coordination_items i USING(item_id)
            WHERE a.item_id IN ({marks}) ORDER BY a.item_id""",
            p.discovered,
        )
        owners = [dict(row) for row in rows]
        if len(owners) != len(p.discovered):
            raise read_error("admission_unavailable")
        budget.witness("candidates", owners)
    if p.matched_grants:
        marks = ",".join("?" for _ in p.matched_grants)
        grants = db.execute(
            f"""SELECT g.*,o.operation FROM access_grants g JOIN access_grant_operations o
            ON g.grant_id=o.grant_id AND g.current_revision=o.revision
            WHERE g.grant_id IN ({marks}) ORDER BY g.grant_id,o.operation""",
            sorted(p.matched_grants),
        )
        for row in grants:
            budget.witness("grant", dict(row))
    budget.witness("checks", sorted(p.checked))
    try:
        # Includes not-yet-active memberships and future item visibility,
        # even if no presently visible activity depends on those grants.
        deadline = authorization_deadline(snapshot)
    except OptionalReadUnavailable as exc:
        # A requested catalog's permission proof is mandatory at release.
        raise read_error("capacity_exceeded") from exc
    directory = getattr(p, "directory", None)
    if directory is not None and directory.valid_until is not None:
        deadline = min(deadline or directory.valid_until, directory.valid_until)
    return deadline
