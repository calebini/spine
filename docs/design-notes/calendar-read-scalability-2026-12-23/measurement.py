"""Disposable SQL experiment, not a calendar implementation.

Substitute only fixture-specific reads in the existing v1 test pager. Arrays
in the test fixture are the oracle. No route, writer or v2 cursor is built.
"""

from collections import Counter
from contextlib import contextmanager
from itertools import product
from unittest.mock import patch

from catalog import DAY, A, B
from plans import BATCH, VM, reserve, statement

from spine.web import calendar_pages, calendar_read, calendar_sections
from spine.web.calendar_links import CalendarLinks
from spine.web.read_context import OptionalReadUnavailable
from spine.web.read_contracts import read_error


class Meter(calendar_read.CalendarBudget):
    @contextmanager
    def active(self, db):
        start = (self.steps.copy(), self.proof_rows, self.candidates)
        self.pass_start = self.steps["optional"]
        self.count = Counter()
        self.passes.append(self.count)
        with super().active(db):
            try:
                yield
            finally:
                for key in self.steps:
                    self.count[key] = self.steps[key] - start[0][key]
                self.count.update(proof=self.proof_rows - start[1], candidates=self.candidates - start[2])

    def query(self, db, name, tuples, limit=1001):
        # Cumulative across chunks, including a possible overflow witness.
        result = []
        for first in range(0, len(tuples), BATCH):
            keys = tuples[first : first + BATCH]
            args = [v for record in keys for v in record]
            if name == "owner" and self.watermark is not None:
                args.append(self.watermark)
            before = self.steps[self.phase]
            rows = db.execute(statement(name, len(keys), limit - len(result)), args).fetchall()
            elapsed = self.steps[self.phase] - before
            bound = reserve(name, len(keys), len(rows))
            assert elapsed <= bound, (name, elapsed, bound)
            if self.phase == "core":
                self.count["core_padding"] += bound - elapsed
            self.count[name + "_vm"] += elapsed
            self.count[name + "_n"] += len(keys)
            self.count[name + "_rows"] += len(rows)
            result.extend(rows)
            if len(result) == limit:
                break
        return result


def grants(snapshot, keys):
    p, b = snapshot.permissions, snapshot.budget
    ids = {}
    for kind, identity in keys:
        col = "grantee_subject_id" if kind == "subject" else "grantee_group_id"
        idx = "access_grants_subject" if kind == "subject" else "access_grants_group"
        rows = snapshot.db.execute(
            f"""SELECT g.resource_id,g.grant_id,a.owner_kind,
            coalesce(a.owner_subject_id,a.owner_group_id),a.current_revision
            FROM access_grants g INDEXED BY {idx} CROSS JOIN item_access_owners a
            WHERE g.{col}=? AND g.status='active' AND g.resource_kind='item'
            AND g.starts_at_utc<=? AND (g.ends_at_utc IS NULL OR g.ends_at_utc>?)
            AND g.resource_id=a.item_id AND g.resource_owner_revision=a.current_revision
            AND EXISTS (SELECT 1 FROM access_grant_operations o WHERE o.grant_id=g.grant_id
             AND o.revision=g.current_revision AND o.operation IN ('item.read','item.edit')) LIMIT ?""",
            (identity, p.now, p.now, 101 - b.proof_rows),
        )
        for item, grant, k, o, rev in rows:
            b.charge_proof(1)
            p.matched_grants.add(grant)
            if (k, o) not in keys:
                ids[item] = (k, o, rev)
    return ids


def projection(db):
    """Historical layout. The owned-item recheck substitutes its own two-column header."""
    return db.execute("SELECT format,incarnation,published FROM calendar_projection WHERE singleton=1").fetchone()


def candidates(snapshot, b, editable):
    # Test admission for the single UTC December window of catalog.py.
    db, p = snapshot.db, snapshot.permissions
    b.keys = keys = [("subject", p.subject)] + [("subject_group", g) for g in sorted(p.groups)]
    b.charge_proof(len(keys))
    fmt, inc, b.watermark = projection(db)
    assert fmt == 1
    stamps = b.query(db, "stamp", keys)
    for k, o, generation in stamps:
        b.charge_proof(1)
        if generation is None:
            column = "owner_subject_id" if k == "subject" else "owner_group_id"
            assert not db.execute(f"SELECT 1 FROM item_access_owners WHERE {column}=? LIMIT 1", (o,)).fetchone()
    b.witness("stamp", inc, [tuple(r) for r in stamps])
    b.shared = grants(snapshot, keys)
    lanes = [(*key, "live") for key in keys]
    # UTC singleton fixtures only; nonempty directories are probed separately.
    assert not b.query(db, "directory", lanes)
    partitions = [(*lane, "", "utc") for lane in lanes]
    ids = set(b.shared)
    b.candidates += len(ids)
    for name, q in [
        ("evaluate", lanes),
        ("start", [(*part, A, b.stop) for part in partitions]),
        ("cover", [(*part, level, A >> level) for part in partitions for level in range(39)]),
    ]:
        left = min(1000 - b.candidates, 100 - b.proof_rows)
        found = b.query(db, name, q, left + 1)
        b.candidates += len(found)
        ids.update(row[0] for row in found)
        if len(found) > left:
            raise read_error("capacity_exceeded")
    b.charge_proof(len(ids))
    checked = b.query(db, "check", [(i,) for i in sorted(ids)])
    assert len(checked) == len(ids)
    b.witness("projection", [tuple(r) for r in checked])
    b.owners = {}
    for r in checked:
        item, k, o, rev = r[:4]
        assert (k, o) in keys or b.shared[item] == (k, o, rev)
        assert tuple(r[5:8]) == (k, o, rev) and r[4] == r[14]
        assert tuple(r[8:12]) == ("live", "stable", "", "utc")
        assert item in b.shared or A <= r[12] < b.stop
        b.owners[item] = k, o, rev
        p.touch("item", item, "read")
        p.checked.add(("item", item, "read"))
    p.discovery = p.core_discovery = True
    p.discovered = tuple(sorted(ids))
    return p.discovered


def owner_drivers(ordered, keys):
    return [(i, k, o, s) for i, (k, o), s in product(ordered, keys, ("out", "in"))]


def neighbors(snapshot, roots):
    db, p, b = snapshot.db, snapshot.permissions, snapshot.budget
    c = b.count
    before = b.steps["optional"]
    c["prior"] = before - b.pass_start
    room = b.optional_stop - before
    # Pressure controls can reduce, never increase, the remaining room.
    if b.room is not None:
        room = min(room, b.room)
    links = CalendarLinks(incident={item: [] for item in roots})
    shared = sorted(b.shared)
    ordered = sorted(roots)
    owner = owner_drivers(ordered, b.keys)
    pair = [(i, j) for i, j in product(ordered, shared)] + [(j, i) for i, j in product(ordered, shared)]
    keys = {"owner": owner, "pair": pair}
    c["probes"] = len(owner) + len(pair)
    # Reserve both streams, including one sentinel each, before either SQL call.
    cost = sum(reserve(name, len(q), int(bool(q))) for name, q in keys.items())
    c["reserved"] = cost
    if cost >= room:
        raise OptionalReadUnavailable
    matched = []
    for name, q in keys.items():
        if not q:
            continue
        per = VM[name][-1]
        cap = min(1001, (room - cost - 1) // per + 1)
        rows = b.query(db, name, q, cap)
        if len(rows) == cap:
            raise OptionalReadUnavailable
        matched += rows
        cost += len(rows) * per
    ids = sorted({r[0] for r in matched})
    missing = sorted({item for r in matched for item in r[1:3]} - roots.keys())
    cost += reserve("verify", len(ids)) + reserve("summary", len(missing))
    c["reserved"] = cost
    c.update(matches=len(matched), relations=len(ids), missing=len(missing))
    if cost >= room:
        raise OptionalReadUnavailable
    authorized = {}
    checked = b.query(db, "verify", [(rid,) for rid in ids])
    assert len(checked) == len(ids)
    for row in checked:
        rid, s, t, kind, status = row[:5]
        for i, authority in ((s, row[5:8]), (t, row[8:11])):
            assert authority[:2] in b.keys or b.shared[i] == authority
            if i not in b.owners:
                b.charge_proof(1)
                b.owners[i] = authority
                p.touch("item", i, "read")
                p.checked.add(("item", i, "read"))
            assert b.owners[i] == authority
        assert kind in ("part_of", "depends_on") and status == "active"
        authorized[rid] = (s, t)
        links.relations[rid] = dict(relation_id=rid, source_item_id=s, target_item_id=t, relation_type=kind, relation_status=status)
        for i in {s, t}:
            if i in roots:
                links.incident[i].append(rid)
                links.endpoints[i] = roots[i]
    for rid, i, j, side, revision in matched:
        assert authorized[rid] == ((i, j) if side == "out" else (j, i))
        if revision is not None:
            assert b.owners[j][2] == revision
    for row in b.query(db, "summary", [(item,) for item in missing]):
        links.endpoints[row["item_id"]] = dict(row)
    assert links.endpoints.keys() == {i for ends in authorized.values() for i in ends}
    p.discovered = tuple(sorted(b.owners))
    b.witness("links", links.relations, links.endpoints)
    c["link_vm"] = b.steps["optional"] - before
    assert c["link_vm"] <= cost
    return links


def singleton_seed(table, column):
    # Only for the singletons in this experiment; guard for presence of *any*
    # historical seed for this item. Never use as a general series loader.
    return f"""(SELECT rs.recurrence_set_id FROM recurrence_sets rs INDEXED BY calendar_seed_source
        WHERE rs.source_item_id=i.item_id AND EXISTS
        (SELECT 1 FROM {table} d WHERE d.item_id=i.item_id AND d.{column}=rs.seed_anchor_id)
        LIMIT 1)"""


def sample(x, shape="both", *, day=False, limit=50, cursor=None, room=None, legacy_seed=False, epoch_race=False):
    include = {"basic": [], "links": ["linked_items"], "both": ["people", "linked_items"]}[shape]
    body = x.body(start_date="2026-12-01", end_date_exclusive="2026-12-02" if day else "2027-01-01", include=include, limit=str(limit))
    if cursor:
        body["request"]["cursor"] = cursor
    observed = []

    def factory(*args, **kwargs):
        b = Meter(*args, **kwargs)
        b.stop = A + DAY if day else B
        b.room = room
        b.passes = []
        observed.append(b)
        return b

    before = (x.db.total_changes, x.db.execute("PRAGMA data_version").fetchone()[0])
    with (
        patch.object(calendar_pages, "CalendarBudget", factory),
        patch.object(calendar_read, "_discover", candidates),
        patch.object(calendar_read, "_recurring", calendar_read._recurring if legacy_seed else singleton_seed),
        patch.object(calendar_sections, "load_links", neighbors),
    ):
        response = x.post(body)
    assert before == (x.db.total_changes - int(epoch_race), x.db.execute("PRAGMA data_version").fetchone()[0])
    (b,) = observed
    if epoch_race:
        x.failure(response, "access_changed")
        return None, b
    if response.status_code != 200:
        x.failure(response, "capacity_exceeded")
        return None, b
    result = x.success(response)["result"]
    first, second = b.passes
    for key in ["proof", "candidates", "probes", "reserved", "matches", "missing", "relations"]:
        assert first[key] == second[key], b.passes
    assert sum(c["core"] for c in b.passes) == b.steps["core"] <= 75000
    assert sum(c["optional"] for c in b.passes) == b.steps["optional"] <= 25000
    assert all(c["optional"] <= 12500 for c in b.passes)
    return result, b
