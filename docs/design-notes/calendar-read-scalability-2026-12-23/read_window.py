"""SPINE-112 offline cost/visibility experiment, NOT a Calendar implementation.

Use the fixed UTC test pager and fixture projections only. No path, network,
service or runtime options. The only database is CalendarHTTPTests' temp file.
"""

import argparse
import hashlib
import platform
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import measurement
from catalog import AT, GROUP, PRIVATE, SELF, fixture, grow, scope
from grant_window import EXPIRY_DDL, START_DDL, lookup, split_query
from owned_neighbors import bare, revised
from probe import inspect

from spine.commands import handle
from spine.ledger import preflight
from spine.ledger.calendar_index_migration import _INDEX
from spine.ledger.transactions import LedgerConnection
from spine.web import calendar_proof, calendar_read, read_context
from spine.web.read_authorization import authorization_deadline
from spine.web.read_contracts import read_error

START = "2026-09-10T00:00:00Z"
BASE = preflight.expected_schema_objects()


def install(x, *, split=False):
    # Cost the 405 baseline objects PLUS all 14 proposal objects. Fingerprints
    # sampled on this fixture model the SQL load, not a certified manifest.
    with x.db:
        for ddl in (EXPIRY_DDL + START_DDL if split else EXPIRY_DDL).rstrip(";").split(";"):
            x.db.execute(ddl)
    names = {obj.name for obj in BASE}
    extra = [
        preflight.SchemaObjectExpectation(kind, name, hashlib.sha256(sql.encode()).hexdigest())
        for kind, name, sql in x.db.execute("SELECT type,name,sql FROM sqlite_schema WHERE sql IS NOT NULL")
        if name not in names and name.startswith(("calendar_", "pilot_grants_", "pilot_start_"))
    ]
    assert len(extra) == (16 if split else 14) and _INDEX in BASE
    x.expected = tuple(sorted((*BASE, *extra), key=lambda o: (o.object_type, o.name)))


def measure_grants(snapshot, keys):
    p, b = snapshot.permissions, snapshot.budget
    b.examined = {}
    before = b.steps["core"]
    hits, deadline, visits = b.lookup(snapshot.db, p.subject, p.groups, p.now, b.raw_cap, owners=b.examined)
    b.count.update(visits=visits, grant_sql=b.steps["core"] - before)
    if hits is None:
        b.reason = "headers"
        raise read_error("capacity_exceeded")
    b.transition = deadline
    b.charge_proof(len(hits))
    shared = {}
    for grant, item, _ in hits:
        p.matched_grants.add(grant)
        if b.examined[item][:2] not in keys:
            shared[item] = b.examined[item]
    return shared


def deadlines(snapshot):
    # Reuse the grant deadline ONLY for these fixture requests with no
    # non-item grant probes. Preserve membership and directory work.
    p = snapshot.permissions
    assert p.discovery and not p.probes
    with patch.object(p, "discovery", False):
        other = authorization_deadline(snapshot)
    snapshot.budget.transition = min((d for d in (other, snapshot.budget.transition) if d), default=None)
    return snapshot.budget.transition


_candidates = measurement.candidates


def candidates(snapshot, budget, editable):
    ids = _candidates(snapshot, budget, editable)
    # §7 counts distinct owner rows even for headers that confer no rights.
    # None of these fixtures has an off-root linked summary.
    extra = budget.examined.keys() - budget.owners.keys()
    budget.count["extra_owners"] = len(extra)
    budget.charge_proof(len(extra))
    return ids


@contextmanager
def trial(x, cap, duplicate, connectors):
    # Include setup PRAGMAs (even the legacy repeated ones) in the meter.
    # The first connect occurs inside sample's request budget, not before.
    observed, handles = [], []
    uri = Path(x.path).resolve().as_uri() + "?mode=ro"

    class Meter(measurement.Meter):
        def __init__(self, *args, **kw):
            super().__init__(*args, **kw)
            self.raw_cap = cap
            self.lookup = future_split if x.split else lookup
            self.reason = ""
            self.transition = None
            observed.append(self)

        @contextmanager
        def active(self, db):
            before = self.steps["core"] - db.setup
            with super().active(db):
                self.count["setup"] = db.setup
                try:
                    yield
                finally:
                    assert not db.in_transaction
            self.count["core"] = self.steps["core"] - before

    class Connection(LedgerConnection):
        def close(self):
            assert not self.in_transaction
            self.released = True

    def connect(path, **kw):
        assert path == uri and kw == {"uri": True, "factory": LedgerConnection}
        if not handles or connectors == 2:
            handles.append(sqlite3.connect(uri, uri=True, factory=Connection, cached_statements=0))
        db = handles[-1]
        assert not db.in_transaction and getattr(db, "released", True)
        db.released, db.setup = False, 0

        def setup():
            db.setup += 1
            return observed[0].progress()

        db.set_progress_handler(setup, 1)
        return db

    def verify(db):
        (b,) = observed
        before = b.steps["core"]
        result = preflight.verify_runtime_schema(db)
        b.count["manifest"] = b.steps["core"] - before
        assert db.in_transaction
        db.checked = b.count
        return result

    def already_checked(db):
        # Exact same type, name and definition checked in THIS transaction.
        assert db.in_transaction and db.checked is observed[0].count

    driver = SimpleNamespace(connect=connect, Error=sqlite3.Error, OperationalError=sqlite3.OperationalError, Row=sqlite3.Row)
    try:
        with (
            patch.object(read_context, "sqlite3", driver),
            patch.object(read_context, "verify_runtime_schema", verify),
            patch.object(preflight, "expected_schema_objects", return_value=x.expected),
            patch.object(calendar_read, "verify_calendar_index", calendar_read.verify_calendar_index if duplicate else already_checked),
            patch.object(measurement, "Meter", Meter),
            patch.object(measurement, "grants", measure_grants),
            patch.object(calendar_proof, "authorization_deadline", deadlines),
        ):
            yield
        assert len(observed) == 1 and len(handles) == min(connectors, len(observed[0].passes))
        assert all(db.released for db in handles)
    finally:
        for db in handles:
            sqlite3.Connection.close(db)


def request(x, tag, mode="both", *, cap=16, duplicate=True, connectors=1, **paging):
    # B=16 is a stress parameter, not a selected product or cost ceiling.
    x.split = tag.startswith("split-")
    with trial(x, cap, duplicate, connectors), patch.object(measurement, "candidates", candidates):
        result, b = measurement.sample(x, mode, **paging)
    core = b.steps["core"]
    reason = b.reason or ("proof" if b.proof_rows > 100 else "vm" if core > 75000 else "other")
    cost = sum(p["core_padding"] for p in b.passes)
    print(
        tag,
        x.key[0],
        len(x.ids),
        x.size,
        mode,
        connectors,
        int(duplicate),
        "-" if x.split else cap,
        "ok" if result is not None else reason,
        b.proof_rows,
        "/".join(str(p["visits"]) for p in b.passes),
        sum(p["grant_sql"] for p in b.passes),
        "/".join(str(p["manifest"]) for p in b.passes),
        core,
        core + cost if result else "-",
        b.steps["optional"],
        b.transition or "-",
        sep=",",
        flush=True,
    )
    if result is not None:
        assert len(b.passes) == 2 and b.passes[0]["visits"] == b.passes[1]["visits"]
        assert not any(p["missing"] for p in b.passes)
    return result, b


def analyze(x):
    with x.db:
        x.db.execute("ANALYZE")


def month(key, n):
    with fixture(key, n) as x:
        install(x)
        expected = {}
        for size in (n, 300, 500, 1000):
            grow(x, size)
            for stats in (False, True) if size == 1000 else (False,):
                if stats:
                    analyze(x)
                for mode in ("links", "both"):
                    r, b = request(x, "stats" if stats else "plain", mode)
                    inspect(x, r, mode, x.ids, ["edge"])
                    facts = r["entries"], r["coverage"], r["link_map"]
                    assert expected.setdefault(mode, facts) == facts
                    assert b.candidates == 2 * n and not b.transition
                    k = 1 + (key == GROUP)
                    assert b.proof_rows == 2 * (n + 2 * k + (mode == "both"))
                    for p in b.passes:
                        assert (p["visits"], p["probes"], p["matches"]) == (0, 2 * k * n, 2)
                        assert p["prior"] + p["reserved"] < 12500
                        assert p["link_vm"] <= p["reserved"]
            if size == 1000:
                # Controls for duplicate admission of the identical bare index
                # and the former cold open per transaction.
                for duplicate, handles in ((False, 1), (True, 2)):
                    other, _ = request(x, "control", duplicate=duplicate, connectors=handles)
                    assert (handles == 2 and other is None) or r == other


def grant(item, who, start=AT, end=None, edit=False):
    return dict(
        operation="create",
        resource_kind="item",
        resource_id=item,
        resource_owner_revision="1",
        grantee=scope(who),
        operations=["item.read", "item.edit"] if edit else ["item.read"],
        starts_at_utc=start,
        ends_at_utc=end,
    )


def private_history(n, extra_groups=0):
    with fixture(GROUP, n, edge=False) as x:
        install(x)
        # More legitimate owner scopes consume core work even without roots.
        # Keep these fixed across the private-only relation changes.
        for i in range(extra_groups):
            name = f"club-{i}"
            x.ok(
                handle(
                    "subject_group.upsert",
                    dict(command_id=name, actor_subject_id="owner", group_id=name, display_name=name, updated_at_utc=AT),
                    x.ctx,
                )
            )
            x.provision(memberships=[dict(operation="create", group_id=name, subject_id="owner", role="owner", starts_at_utc=AT)])
        others = grow(x, 1000, PRIVATE)
        # Same epoch throughout the link and statistics perturbations.
        # Synthetically populate both active grant indexes without
        # contributing rights: group grants expired exactly at evaluation.
        for offset in range(0, len(others), 40):
            x.provision(
                grants=[
                    grant(item, PRIVATE if i % 2 else GROUP, "2026-08-01T00:00:00Z", AT)
                    for i, item in enumerate(others[offset : offset + 40])
                ]
            )
        expected = {}
        token = None
        for tag in ("plain", "stats", "private", "opaque"):
            if tag == "private":
                for i, item in enumerate(others):
                    bare(x, x.ids[0], item, f"out-{i}")
                    bare(x, item, x.ids[0], f"in-{i}", "depends_on")
            if tag == "opaque":
                with x.db:
                    x.db.executemany(
                        "INSERT INTO coordination_item_relations VALUES(?,?,?,'part_of','active',?,'owner','{ }')",
                        [(f"opaque-{i}-{j}", s, t, AT) for i, s in enumerate(x.ids) for j, t in enumerate(x.ids) if s != t],
                    )
            if tag != "plain":
                analyze(x)
            for duplicate in (True, False):
                r, b = request(x, tag, duplicate=duplicate)
                if r is None:
                    assert b.steps["core"] == 75001
                    continue
                assert b.proof_rows == 2 * (n + 5 + 2 * extra_groups)
                assert all(not p["visits"] and not p["matches"] for p in b.passes)
                inspect(x, r, "both", x.ids, [])
                assert expected.setdefault("full", r) == r
            if not token:
                first, _ = request(x, tag + "-first", duplicate=False, limit=1)
                token = first["next_cursor"]
            page, _ = request(x, tag + "-continue", duplicate=False, limit=1, cursor=token)
            assert page and page["entries"][0]["item_id"] == x.ids[1]
            assert expected.setdefault("page", page["entries"]) == page["entries"]


def memberships():
    # Pressure control for the existing membership SQL, not a proposed cap.
    with fixture(GROUP, 40) as x:
        install(x)
        total = 0
        expected = {}
        for n in (1, 25, 100, 200):
            batch = []
            for i in range(total, n):
                group = f"future-{i}"
                x.ok(
                    handle(
                        "subject_group.upsert",
                        dict(command_id=group, actor_subject_id="owner", group_id=group, display_name=group, updated_at_utc=AT),
                        x.ctx,
                    )
                )
                batch.extend(
                    [
                        dict(operation="create", group_id=group, subject_id="other", role="owner", starts_at_utc=AT),
                        dict(operation="create", group_id=group, subject_id="owner", role="member", starts_at_utc=START),
                    ]
                )
                if len(batch) == 40 or i + 1 == n:
                    x.provision(memberships=batch)
                    batch = []
            total = n
            analyze(x)
            for mode in ("links", "both"):
                r, b = request(x, f"members-{n}", mode, duplicate=False)
                if r:
                    assert b.transition == START and b.keys == [SELF, GROUP]
                    inspect(x, r, mode, x.ids, ["edge"])
                    assert expected.setdefault(mode, r["entries"]) == r["entries"]
                else:
                    assert b.steps["core"] > 75000


def check_split(db):
    for kind, key in [("subject", "owner"), ("group", "group")]:
        code = list(db.execute("EXPLAIN " + split_query(kind, True), (key, AT, AT)))
        # Current arm rejects future rows before any exact owner lookup.
        ops = [r[1] for r in code]
        assert ops.index("Gt") < ops.index("SeekGE") and ops[code[ops.index("Gt")][3]] == "Next"


def future_split(db, subject, groups, now, allowance, *, owners):
    """Cost comparison ONLY on valid future/expired controls. No stale-owner rejects.

    All nonexpired rows are future. Count the owner checks for the winner
    per prefix; the visits column here counts winners, NOT rows examined.
    """
    starts = []
    for kind, key in [("subject", subject), *(("group", g) for g in groups)]:
        current = split_query(kind, True)
        assert not db.execute(current, (key, now, now)).fetchall()
        for _, item, _, start, _ in db.execute(split_query(kind, False), (key, now)):
            starts.append(start)
            owners[item] = None
    return (), min(starts, default=None), len(starts)


def future(split=False):
    # Each paired world has the same 9 owned old items, one identical
    # provisioning batch size, same memberships, access epoch and first
    # transition. Only the private dates of currently ineffective grants vary.
    matrix = ((30, 8, (1, 7, 8, 9)), (40, 16, (1, 5, 6, 9)))
    if split:
        matrix = ((30, 8, (1, 9)), (40, 16, (1, 6, 9)), (44, 16, (1, 2)))
    for roots, cap, counts in matrix:
        baseline = {}
        for n in counts:
            with fixture(GROUP, roots) as x:
                install(x, split=split)
                items = grow(x, roots + 9, PRIVATE)
                x.provision(
                    grants=[
                        grant(item, GROUP if i % 2 else SELF, START if i < n else "2026-08-01T00:00:00Z", None if i < n else AT)
                        for i, item in enumerate(items)
                    ]
                )
                # All dates are canonical, start inclusive and end exclusive.
                epoch = x.db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0]
                assert baseline.setdefault("epoch", epoch) == epoch
                assert x.db.execute("SELECT min(starts_at_utc) FROM access_grants WHERE starts_at_utc>?", (AT,)).fetchone()[0] == START
                for stats in (False, True):
                    if stats:
                        analyze(x)
                    if split:
                        check_split(x.db)
                    for limit in (1, 100):
                        tag = f"future{n}-limit{limit}" + ("-stats" if stats else "")
                        r, b = request(x, ("split-" if split else "") + tag, cap=cap, limit=limit)
                        owners = min(n, 2) if split else n
                        assert b.passes[0]["visits"] == (owners if split else min(n, cap + 1))
                        if n > cap and not split:
                            assert r is None and b.reason == "headers"
                        elif roots + 5 + owners > 50:
                            assert r is None and b.proof_rows > 100 and b.transition == START
                        else:
                            assert b.transition == START and b.proof_rows == 2 * (roots + 5 + owners)
                            assert r and len(r["entries"]) == min(limit, roots)
                            facts = r["entries"], r["coverage"], r["link_map"], r["source_snapshot_hash"]
                            assert baseline.setdefault(limit, facts) == facts


def overlap():
    with fixture(GROUP, 40) as x:
        install(x)
        outside, extra = grow(x, 42, PRIVATE)
        x.provision(
            grants=[
                grant(outside, SELF, end=START),
                grant(outside, GROUP, edit=True),
                grant(x.ids[0], SELF),
                grant(extra, GROUP, start="2026-09-11T00:00:00Z"),
            ]
        )
        for stats in (False, True):
            if stats:
                analyze(x)
            r, b = request(x, "overlap-stats" if stats else "overlap")
            inspect(x, r, "both", x.ids, ["edge"])
            assert b.transition == START and b.proof_rows == 100
            assert all(p["visits"] == 4 and p["probes"] == 240 and p["extra_owners"] == 1 for p in b.passes)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    parser = argparse.ArgumentParser()
    parser.add_argument("case")
    args = parser.parse_args()
    print(platform.python_version(), sqlite3.sqlite_version)
    print("case,scope,roots,items,mode,handles,duplicate_check,B,outcome,proofs,visits,grant_ticks,manifest,core,padded,optional,next")
    with revised():
        if args.case in ("group", "personal"):
            for roots in (30, 40):
                month(GROUP if args.case == "group" else SELF, roots)
        elif args.case == "future":
            future()
        elif args.case == "split":
            future(split=True)
        elif args.case == "overlap":
            overlap()
        elif args.case == "members":
            memberships()
        elif args.case in ("private40", "private45"):
            private_history(int(args.case[-2:]))
        elif args.case in ("keys6", "keys7", "keys8", "keys9"):
            private_history(30, int(args.case[-1]) - 2)
        else:
            parser.error("unknown trial")
