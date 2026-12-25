"""SPINE-112 disposable Option B. Not installed or imported by Spine.

Synthetic writer: explicit posting refresh inside the same transaction. Read
side: adapt the snapshot_window fixture only. All times are UTC seconds.
"""

import hashlib
from contextlib import contextmanager
from datetime import datetime, timedelta
from unittest.mock import patch

import snapshot_window as snap

from spine.ledger import preflight
from spine.web import calendar_pages, calendar_people
from spine.web.permissions import Permissions, SelectedIdentity
from spine.web.read_contracts import read_error

# Grant intervals [start,end) decompose over 39 bits. An ID appears in
# exactly one matching tile at any active second. Starts are independent
# keys; active memberships have no finite end in schema 25.
DEPTH = 39
FOREVER = 315537897600  # exclusive end of year 9999
ORIGIN = datetime(1, 1, 1)
DDL = (
    """CREATE TABLE ob_slot(
        kind TEXT NOT NULL, who TEXT NOT NULL, level INTEGER NOT NULL,
        slot INTEGER NOT NULL, ref TEXT NOT NULL,
        PRIMARY KEY(kind,who,level,slot,ref)) WITHOUT ROWID""",
    "CREATE INDEX ob_delta ON ob_slot(ref,kind)",
)
# No start filter after an expiry seek or vice versa. A constant driving
# set and exact primary-key prefixes even with skewed planner statistics.
POINT = (
    "WITH driver(level,slot) AS (VALUES "
    + ",".join(f"({i},?)" for i in range(DEPTH))
    + """)
    SELECT p.ref FROM driver d CROSS JOIN ob_slot p
    WHERE p.kind=? AND p.who=? AND p.level=d.level AND p.slot=d.slot LIMIT {}"""
)
NEXT = """SELECT slot FROM ob_slot WHERE kind=? AND who=? AND level=-1
          AND slot>? ORDER BY slot LIMIT 1"""
MEMBERS = """SELECT ref FROM ob_slot WHERE kind=? AND who=? AND level=-1
             AND slot<=? LIMIT {}"""
# Left joins to a bounded list of current IDs: return even a drifted hit.
# The same keyed validation runs on writes, never on a future winner.
G_FIELDS = """resource_kind,resource_id,resource_owner_revision,grantee_kind,grantee_subject_id,
              grantee_group_id,status,starts_at_utc,ends_at_utc,created_by_command_id,grantor_subject_id"""
M_FIELDS = "role,status,starts_at_utc,ends_at_utc"


def same(fields):
    return " AND ".join(f"r.{f.strip()} IS a.{f.strip()}" for f in fields.split(","))


G_CHECK = f"""WITH chosen(id) AS (VALUES {{}})
SELECT a.*, o.owner_kind, coalesce(o.owner_subject_id,o.owner_group_id) AS owner_id,
       o.current_revision AS owner_rev, (r.revision IS NOT NULL AND {same(G_FIELDS)}) AS revision_ok,
       (SELECT group_concat(op.operation, ',' ORDER BY op.operation)
        FROM access_grant_operations op
        WHERE op.grant_id=a.grant_id AND op.revision=a.current_revision) AS ops
FROM chosen c
LEFT JOIN access_grants a INDEXED BY sqlite_autoindex_access_grants_1 ON a.grant_id=c.id
LEFT JOIN access_grant_revisions r INDEXED BY sqlite_autoindex_access_grant_revisions_1
    ON r.grant_id=c.id AND r.revision=a.current_revision
LEFT JOIN item_access_owners o INDEXED BY sqlite_autoindex_item_access_owners_1 ON o.item_id=a.resource_id"""
M_CHECK = f"""WITH chosen(id) AS (VALUES {{}})
SELECT a.*, (r.revision IS NOT NULL AND {same(M_FIELDS)}) AS revision_ok,
       g.status AS group_status, h.group_id IS NOT NULL AS adopted
FROM chosen c
LEFT JOIN subject_memberships a INDEXED BY sqlite_autoindex_subject_memberships_1 ON a.membership_id=c.id
LEFT JOIN subject_membership_revisions r INDEXED BY sqlite_autoindex_subject_membership_revisions_1
    ON r.membership_id=c.id AND r.revision=a.current_revision
LEFT JOIN subject_groups g INDEXED BY sqlite_autoindex_subject_groups_1 ON g.group_id=a.group_id
LEFT JOIN adopted_access_groups h INDEXED BY sqlite_autoindex_adopted_access_groups_1 ON h.group_id=a.group_id"""


def second(s):
    return int((datetime.fromisoformat(s[:-1]) - ORIGIN).total_seconds())


def cover(lo, hi):
    assert 0 <= lo < hi <= FOREVER < (1 << DEPTH)
    while lo < hi:
        level = min((lo & -lo).bit_length() - 1 if lo else DEPTH, (hi - lo).bit_length() - 1)
        yield level, lo >> level
        lo += 1 << level


def mkey(r):
    if (
        r["revision_ok"]
        and r["status"] == "active"
        and r["group_status"] == "active"
        and r["ends_at_utc"] is None
        and r["role"] in ("member", "admin", "owner")
    ):
        return ("member" if r["adopted"] else "directory", r["subject_id"])


def gkey(r):
    if (
        r["revision_ok"]
        and r["status"] == "active"
        and r["resource_kind"] == "item"
        and r["owner_rev"] == r["resource_owner_revision"]
        and r["ops"] in ("item.read", "item.edit,item.read")
    ):
        return (r["grantee_kind"], r["grantee_subject_id"] or r["grantee_group_id"])


def checked(db, sql, ids):
    if ids:
        return db.execute(sql.format(",".join("(?)" for _ in ids)), ids).fetchall()
    return []


def refresh(db, refs, grant):
    """Only invoked by the synthetic writer. Other writers are NOT covered."""
    assert db.in_transaction
    lanes = "('subject','subject_group')" if grant else "('member','directory')"
    rows = []
    for pos in range(0, len(refs), 100):
        batch = refs[pos : pos + 100]
        db.executemany(f"DELETE FROM ob_slot WHERE ref=? AND kind IN {lanes}", [(i,) for i in batch])
        for r in checked(db, G_CHECK if grant else M_CHECK, batch):
            key = gkey(r) if grant else mkey(r)
            if not key:
                continue
            start = second(r["starts_at_utc"])
            ref = r["grant_id" if grant else "membership_id"]
            rows.append((*key, -1, start, ref))
            if grant:
                end = second(r["ends_at_utc"]) if r["ends_at_utc"] else FOREVER
                rows.extend((*key, level, slot, ref) for level, slot in cover(start, end))
        db.executemany("INSERT INTO ob_slot VALUES (?,?,?,?,?)", rows)
        rows.clear()


def install(x):
    db = x.db
    with db:
        db.execute("BEGIN IMMEDIATE")
        for ddl in DDL:
            db.execute(ddl)
        refresh(db, [r[0] for r in db.execute("SELECT membership_id FROM subject_memberships")], False)
        refresh(db, [r[0] for r in db.execute("SELECT grant_id FROM access_grants")], True)
    base = snap.old.BASE
    extra = [
        preflight.SchemaObjectExpectation(kind, name, hashlib.sha256(sql.encode()).hexdigest())
        for kind, name, sql in db.execute("SELECT type,name,sql FROM sqlite_schema WHERE sql IS NOT NULL")
        if name.startswith(("calendar_", "ob_")) and name not in {o.name for o in base}
    ]
    assert len(extra) == 11 + len(DDL)
    x.expected = tuple(sorted((*base, *extra), key=lambda o: (o.object_type, o.name)))
    x.split = False


def start(db, key, now, c):
    row = db.execute(NEXT, (*key, second(now))).fetchone()
    c["next_seek"] += 1
    c["next_hit"] += int(bool(row))
    if row:
        return (ORIGIN + timedelta(seconds=row[0])).isoformat() + "Z"


def earliest(*dates):
    return min((d for d in dates if d), default=None)


def membership(db, key, now, b):
    # Both membership lanes are open-ended while active. Any end puts
    # the head in terminal state; there is no future scheduled end here.
    limit = 101 - b.proof_rows
    ids = [r[0] for r in db.execute(MEMBERS.format(limit), (*key, second(now)))]
    b.count.update(member_seek=1, member_hit=len(ids))
    if len(ids) == limit:
        raise read_error("capacity_exceeded")
    found = {}
    for r in checked(db, M_CHECK, ids):
        if mkey(r) != key or r["starts_at_utc"] > now or r["group_id"] in found:
            raise read_error("admission_unavailable")
        found[r["group_id"]] = {k: v for k, v in dict(r).items() if k not in ("revision_ok", "adopted", "group_status")}
    return found, start(db, key, now, b.count)


def identity(self, db, account, now):
    # Replace the unbounded caller membership lookup only.
    SelectedIdentity.__init__(self, db, account, now)
    b = self.people_budget
    t = b.steps["core"]
    self.member_rows, self.fence = membership(db, ("member", self.subject), now, b)
    self.member_start = self.fence
    b.count["member_vm"] = b.steps["core"] - t
    self.groups = {k: r["role"] for k, r in sorted(self.member_rows.items())}
    self.checked, self.visited, self.release_scopes, self.matched_grants = set(), set(), {}, set()
    b.caller = self


def grants(snapshot, keys):
    p, b, db = snapshot.permissions, snapshot.budget, snapshot.db
    c = b.count
    tick = b.steps["core"]
    b.examined, p.by_id = {}, {}
    idx = {}
    now = second(p.now)
    points = tuple(now >> i for i in range(DEPTH))
    for key in keys:
        left = 101 - b.proof_rows - len(idx)
        hits = db.execute(POINT.format(left), (*points, *key)).fetchall()
        c.update(point_seek=DEPTH, visits=len(hits))
        if len(hits) == left:
            raise read_error("capacity_exceeded")
        for (ref,) in hits:
            if ref in idx:
                raise read_error("admission_unavailable")
            idx[ref] = key
        p.fence = earliest(p.fence, start(db, key, p.now, c))
    b.charge_proof(len(idx))
    rows = checked(db, G_CHECK, sorted(idx))
    c["owner_reads"] = len(rows)
    shared = {}
    for r in rows:
        ref, item, end = r["grant_id"], r["resource_id"], r["ends_at_utc"]
        if ref not in idx or gkey(r) != idx[ref] or r["starts_at_utc"] > p.now or end and end <= p.now:
            raise read_error("admission_unavailable")
        fields = r["owner_kind"], r["owner_id"], r["owner_rev"]
        b.examined[item] = fields
        if fields[:2] not in keys:
            shared[item] = fields
        p.fence = earliest(p.fence, end)
        p.matched_grants.add(ref)
        p.by_id[ref] = dict(r)
    c.update(grant_sql=b.steps["core"] - tick, grant_owners=len(b.examined))
    b.transition = p.fence
    return shared


def shared(directory, targets):
    """Same D-02 evidence: adopted plus other active caller groups. Single role fixture."""
    b, db, now = directory.budget, directory.db, directory.now
    assert list(targets) == ["other"]
    t = b.steps["optional"]
    extra, when = membership(db, ("directory", directory.subject), now, b)
    b.charge_proof(len(extra))
    members = b.caller.member_rows | extra
    # D-02 records the minimum caller start across *all* active groups.
    future = earliest(when, b.caller.member_start)
    if future:
        directory.transitions.add(future)
    found = []
    if members:
        # Exact prefix including target, not a scan of all its pending groups.
        marks = ",".join("(?)" for _ in members)
        rows = db.execute(
            f"""WITH chosen(gid) AS (VALUES {marks}) SELECT m.* FROM chosen c
                CROSS JOIN subject_memberships m INDEXED BY subject_memberships_group_status_idx
                WHERE m.group_id=c.gid AND m.status='active' AND m.subject_id=?
                LIMIT 101""",
            (*sorted(members), targets[0]),
        ).fetchall()
        b.count.update(directory_pairs=len(members), directory_hits=len(rows))
        if len(rows) > 100 or len({r["group_id"] for r in rows}) != len(rows):
            raise read_error("admission_unavailable")
        for r in sorted(rows, key=lambda i: i["group_id"]):
            group = r["group_id"]
            if r["starts_at_utc"] > now:
                directory.transitions.add(r["starts_at_utc"])
            else:
                found.append({"group": {"group_id": group, "status": "active"}, "caller": [members[group]], "target": [dict(r)]})
    b.caller.labels = [proof["group"]["group_id"] for proof in found]
    b.count["directory_vm"] = b.steps["optional"] - t
    return {targets[0]: found}


def finish(snapshot):
    # Reuse the canonical rows already checked and charged in THIS transaction
    # rather than replay the predecessor's separate inventory queries.
    p, b = snapshot.permissions, snapshot.budget
    assert not p.probes and not p.discovered and set(p.by_id) == p.matched_grants
    b.witness("membership", [p.member_rows[g] for g in sorted(p.groups)])
    for grant in sorted(p.by_id):
        b.witness("grant", p.by_id[grant])
    b.witness("checks", sorted(p.checked))
    directory = getattr(p, "directory", None)
    b.transition = earliest(p.fence, directory.valid_until if directory else None)
    b.count["resolved"] = len(b.resources)
    b.count["distinct_owners"] = len(b.owners.keys() | b.examined.keys())
    b.count["rights"] = {
        "groups": p.groups,
        "members": sorted(r["membership_id"] for r in p.member_rows.values()),
        "grants": sorted(
            (ref, r["current_revision"], r["resource_id"], r["resource_owner_revision"], tuple(r["ops"].split(",")))
            for ref, r in p.by_id.items()
        ),
        "directory": getattr(p, "labels", []),
        "deadline": b.transition,
    }
    return b.transition


@contextmanager
def indexed():
    with (
        patch.object(Permissions, "__init__", identity),
        patch.object(snap.old, "measure_grants", grants),
        patch.object(calendar_pages, "finish_authority", finish),
        patch.object(calendar_people._CalendarDirectory, "_shared", shared),
    ):
        yield
