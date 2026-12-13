"""Private, authorized calendar role sets. An item read never grants label access."""

from __future__ import annotations

from spine.core.errors import SpineValidationError
from spine.core.people import MAX_ROLE_ROWS, RoleAssociation, managed_role, people_id
from spine.ledger.people import PeopleSnapshot
from spine.services.people_directory import PeopleDirectory, label_visible, unavailable, validated_subject
from spine.web.read_context import OptionalReadUnavailable


def _role_rows(db, roots):
    # The input is the already-authorized current item/version set. Bound
    # every indexed probe separately, including *all* unmanaged roles in the
    # sentinel, so one overfull set cannot truncate the next item's evidence.
    params = [v for identity, root in roots.items() for v in (identity, int(root["current_version"]))]
    marks = ",".join("(?,?)" for _ in roots)
    rows = db.execute(
        f"""WITH requested(item_id, version) AS (VALUES {marks})
        SELECT r.item_id,r.version,r.item_subject_role_id,r.subject_id,r.role,r.status,r.created_at_utc
        FROM requested AS q CROSS JOIN item_subject_roles AS r
        WHERE r.rowid IN (
            SELECT s.rowid FROM item_subject_roles AS s
            WHERE s.item_id=q.item_id AND s.version=q.version LIMIT ?
        )""",
        (*params, MAX_ROLE_ROWS + 1),
    )
    by_item = {identity: [] for identity in roots}
    for row in rows:
        by_item[row["item_id"]].append(row)
    return by_item


class _CalendarDirectory(PeopleDirectory):
    """Batch D-02 for the exact current managed IDs, in this snapshot only."""

    def __init__(self, snapshot):
        super().__init__(
            snapshot.db, snapshot.budget, observed_at_utc=snapshot.permissions.now, subject=people_id(snapshot.permissions.subject)
        )
        self.labels = {}

    def _shared(self, targets):
        # D-02 uses active groups, not just groups adopted for item ownership.
        rows = self.db.execute(
            """SELECT m.* FROM subject_memberships m JOIN subject_groups g USING(group_id)
            WHERE m.subject_id=? AND m.status='active' AND g.status='active' AND m.starts_at_utc<=?
            ORDER BY m.group_id LIMIT 101""",
            (self.subject, self.now),
        ).fetchall()
        if len(rows) > 100 or len({r["group_id"] for r in rows}) != len(rows):
            return {}
        future = self.db.execute(
            """SELECT MIN(m.starts_at_utc) FROM subject_memberships m JOIN subject_groups g USING(group_id)
            WHERE m.subject_id=? AND m.status='active' AND g.status='active' AND m.starts_at_utc>?""",
            (self.subject, self.now),
        ).fetchone()[0]
        if future:
            self.transitions.add(future)
        evidence = {identity: [] for identity in targets}
        if not rows:
            return evidence
        callers = {r["group_id"]: dict(r) for r in rows}
        # Restrict both sides of the lookup before examining any membership.
        # Each pair contributes at most one current proof and its next start.
        groups = ",".join("?" for _ in callers)
        people = ",".join("?" for _ in targets)
        rows = self.db.execute(
            f"""SELECT * FROM subject_memberships
            WHERE group_id IN ({groups}) AND status='active' AND subject_id IN ({people})
            ORDER BY group_id,subject_id LIMIT 101""",
            (*callers, *targets),
        ).fetchall()
        if len(rows) > 100:
            return {}
        transitions = {}
        seen = set()
        for row in rows:
            group, identity, start = row["group_id"], row["subject_id"], row["starts_at_utc"]
            pair = group, identity
            if start > self.now:
                transitions[pair] = min(start, transitions.get(pair, start))
            elif pair in seen:
                evidence.pop(identity, None)  # corrupt membership, not a denial
            elif identity in evidence:
                seen.add(pair)
                evidence[identity].append(
                    {
                        "group": {"group_id": group, "status": "active"},
                        "caller": [callers[group]],
                        "target": [dict(row)],
                    }
                )
        self.transitions.update(transitions.values())
        return evidence

    def prepare(self, identities):
        if not identities:
            return
        marks = ",".join("?" for _ in identities)
        existing = {r[0] for r in self.db.execute(f"SELECT subject_id FROM subjects WHERE subject_id IN ({marks})", tuple(identities))}
        targets = sorted(existing - {self.subject})
        shared = self._shared(targets) if targets else {}
        visible = []
        for identity in identities:
            if identity not in existing or (identity != self.subject and identity not in shared):
                continue
            evidence = shared.get(identity, [])
            try:
                self.budget.resolve("subject", identity)
                for proof in evidence:
                    self.budget.resolve("subject_group", proof["group"]["group_id"])
            except OptionalReadUnavailable:
                self.budget.check()
                continue
            if identity != self.subject:
                self.remember("label", identity, evidence)
                self.budget.charge_proof(1)
            if label_visible(self.subject, identity, evidence):
                visible.append(identity)
            else:
                self.labels[identity] = {"availability": "not_disclosed"}
        # Never select metadata until the distinct directory proof succeeds.
        if visible:
            marks = ",".join("?" for _ in visible)
            for row in self.db.execute(
                f"SELECT subject_id,subject_kind,display_name,status,updated_at_utc FROM subjects WHERE subject_id IN ({marks})",
                visible,
            ):
                try:
                    value = validated_subject(row)
                except SpineValidationError:
                    continue
                self.metadata[value["subject_id"]] = value
                self.labels[value["subject_id"]] = {
                    "availability": "available",
                    **{k: value[k] for k in ("display_name", "subject_kind", "status")},
                }

    def label(self, identity):
        if identity not in self.labels:
            unavailable("environment_failure", "people")
        return self.labels[identity]


def _projection(directory, root, rows):
    if len(rows) > MAX_ROLE_ROWS:
        return None
    kind = root["item_type"]
    role = managed_role(kind)
    associations = tuple(
        RoleAssociation(people_id(r["item_subject_role_id"]), people_id(r["subject_id"]), role, r["status"])
        for r in rows
        if r["role"] == role
    )
    version = int(root["current_version"])
    facts = PeopleSnapshot(root["item_id"], kind, version, version, tuple(sorted(associations, key=lambda a: a.subject_id)))
    projection = directory.projection(facts)
    state = None
    if kind == "task":
        state = "assigned" if any(a.status == "active" for a in associations) else "unassigned"
    return {"projection": projection, "responsibility_state": state}, len(associations)


def load_people(snapshot, roots):
    """Return one complete value and authorized row count per root, or no claim."""
    if not roots:
        return {}
    rows = _role_rows(snapshot.db, roots)
    directory = _CalendarDirectory(snapshot)
    snapshot.permissions.directory = directory
    identities = {}
    for identity, root in roots.items():
        if len(rows[identity]) <= MAX_ROLE_ROWS:
            role = managed_role(root["item_type"])
            for row in sorted(rows[identity], key=lambda r: r["subject_id"]):
                if row["role"] == role:
                    snapshot.budget.witness("managed_role", dict(row))
                    if len(identities) < 100:
                        identities[row["subject_id"]] = None
    directory.prepare(identities)
    # A label can look identical after a membership or its next transition
    # changes. Retain the D-02 proof, never metadata for a denied label.
    snapshot.budget.witness("directory", directory.proof(), directory.metadata, sorted(directory.transitions))
    results = {}
    for identity, root in roots.items():
        try:
            results[identity] = _projection(directory, root, rows[identity])
        except (SpineValidationError, OptionalReadUnavailable):
            # Missing, corrupt or unresolvable evidence isn't an empty set
            # or a hidden label. Shared SQL/time exhaustion still propagates.
            snapshot.budget.check()
            results[identity] = None
    return results
