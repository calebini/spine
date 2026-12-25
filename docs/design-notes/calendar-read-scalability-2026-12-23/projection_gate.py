"""SPINE-112 calendar projection writer lab. Synthetic SQLite only, no path input.

Temporary triggers and a test-only finalization hook simulate a touched set.
The independent verifier scans all synthetic canonical heads and every posting;
it is an offline oracle, never an invitation to scan on a command or read.
"""

import hashlib
import json
import re
import sqlite3
import sys
from collections import Counter
from contextlib import closing, contextmanager, nullcontext
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from spine.commands import handle
from spine.core.canonical_json import canonical_json_bytes
from spine.ledger.common import TemporalAnchorInput, insert_temporal_anchor
from spine.ledger.facets import insert_snapshot
from spine.ledger.items import _insert_item_version
from spine.ledger.relations import create_item_relation
from spine.timezones import capture_zone, resolve_timezone
from tests.test_application_calendar_read import AT, civil, instant
from tests.test_application_calendar_series import CalendarSeriesTests

TABLES = ("calendar_item", "calendar_cover", "calendar_zone_set", "calendar_neighbor")
BATCH = 32
STAMP = "c" * 32  # Fixed test marker only; no install, migration or cursor family.
DATE = "2026-03-01"
START = "2026-12-01T10:00:00Z"


class Drift(Exception):
    pass


def eq(actual, expected, what):
    if actual != expected:
        raise Drift(what)


def pages(db, table, column):
    last = None
    while True:
        where = "" if last is None else f"WHERE {column}>?"
        rows = db.execute(
            f"SELECT {column} FROM {table} {where} ORDER BY {column} LIMIT {BATCH}", () if last is None else (last,)
        ).fetchall()
        if not rows:
            return
        assert last is None or last < rows[0][0]
        last = rows[-1][0]
        yield [row[0] for row in rows]


@contextmanager
def meter(db):
    value = [0]

    def increment():
        value[0] += 1
        return 0

    db.set_progress_handler(increment, 1)
    try:
        yield value
    finally:
        db.set_progress_handler(None, 0)


def cover(lo, hi):
    if lo is None:
        return
    x = lo + 1
    while x < hi:
        width = min(x & -x, 1 << ((hi - x).bit_length() - 1))
        yield width.bit_length() - 1, x // width
        x += width


def oracle_cover(lo, hi, level=39, block=0):
    if lo is None or hi <= block << level or lo + 1 >= (block + 1) << level:
        return
    if lo < block << level and (block + 1) << level <= hi:
        yield level, block
        return
    assert level
    for bit in (0, 1):
        yield from oracle_cover(lo, hi, level - 1, 2 * block + bit)


def owner(db, i):
    row = db.execute(
        """SELECT o.owner_kind,coalesce(o.owner_subject_id,o.owner_group_id),o.current_revision
        FROM item_access_owners o JOIN item_access_owner_revisions r
          ON r.item_access_owner_id=o.item_access_owner_id AND r.revision=o.current_revision
          AND o.item_id=r.item_id AND o.owner_kind=r.owner_kind AND o.owner_subject_id IS r.owner_subject_id
          AND o.owner_group_id IS r.owner_group_id
          WHERE o.item_id=?""",
        (i,),
    ).fetchone()
    if not row:
        raise Drift("missing owner or mismatched history")
    return tuple(row)


def classify(db, i):
    """Only the exercised anchor kinds on valid fixtures. Not general placement."""
    kind, v, status = db.execute("SELECT item_type,current_version,status FROM coordination_items WHERE item_id=?", (i,)).fetchone()
    head = (i, v, *owner(db, i))
    if kind in ("project", "collection") or status == "archived":
        return (*head, "excluded", "excluded", "", None, None, None), None
    event = kind == "event"
    q = (
        "event_status,start_anchor_id,end_anchor_id FROM event_details"
        if event
        else "task_status,due_anchor_id,defer_until_anchor_id FROM task_details"
    )
    detail, a, b = db.execute(f"SELECT {q} WHERE item_id=? AND version=?", (i, v)).fetchone()
    lane = "live" if detail in ("scheduled", "open") else "terminal"
    historical = db.execute("SELECT 1 FROM recurrence_sets INDEXED BY calendar_seed_source WHERE source_item_id=? LIMIT 1", (i,)).fetchone()
    follower = db.execute(
        """SELECT binding_mode FROM relative_temporal_bindings
        WHERE target_item_id=? AND target_anchor_role='task_due' AND binding_status='active'""",
        (i,),
    ).fetchone()
    if historical or (follower and follower[0] == "follow_source"):
        return (*head, lane, "evaluate", "", None, None, None), None
    if not a:
        assert not event
        return (*head, lane, "undated", "", None, None, None), None
    anchors = [db.execute("SELECT * FROM temporal_anchors WHERE anchor_id=?", (ref,)).fetchone() for ref in (a, b) if ref]
    deps = set()
    bounds = []
    basis = None
    for r in anchors:
        if r["anchor_kind"] in ("local_date", "local_instant"):
            z = resolve_timezone(r["timezone"], r["timezone_database_version"])
            deps.add((r["timezone"], r["timezone_database_version"], z.sha256, str(len(z.data))))
            if r["anchor_kind"] == "local_instant":
                assert r["timezone"] == "UTC" and basis in (None, "utc")
                basis = "utc"
                delta = datetime.fromisoformat(r["local_date"] + "T" + r["local_time"]) - datetime.min
                bounds.append(delta.days * 86400 + delta.seconds)
            else:
                assert basis in (None, "civil")
                basis = "civil"
                bounds.append(date.fromisoformat(r["local_date"]).toordinal() - 1)
        else:
            assert r["anchor_kind"] == "instant_utc" and basis in (None, "utc")
            basis = "utc"
            delta = datetime.fromisoformat(r["utc_instant"][:-1]) - datetime.min
            bounds.append(delta.days * 86400 + delta.seconds)
    pins = canonical_json_bytes(sorted(deps, key=canonical_json_bytes)) if deps else None
    pin = hashlib.sha256(pins).hexdigest() if pins else ""
    lo = bounds[0]
    hi = bounds[1] if event and b else lo + int(basis == "civil")
    return (*head, lane, "stable", pin, basis, lo, hi), pins


def change_count(db, row, pins, delta):
    if not row[7]:
        return
    key = row[2], row[3], row[5], row[7]
    where = " WHERE owner_kind=? AND owner_id=? AND lane=? AND pin_key=?"
    current = db.execute("SELECT pins,uses FROM calendar_zone_set" + where, key).fetchone()
    if current is None:
        eq(delta, 1, "missing counter")
        db.execute("INSERT INTO calendar_zone_set VALUES(?,?,?,?,?,1)", (*key, pins))
        return
    eq(hashlib.sha256(current[0]).hexdigest(), row[7], "pin digest")
    if pins:
        eq(current[0], pins, "pin conflict")
    if current[1] + delta:
        db.execute("UPDATE calendar_zone_set SET uses=uses+?" + where, (delta, *key))
    else:
        db.execute("DELETE FROM calendar_zone_set" + where, key)


def tiles(row, fn=cover):
    i, v, k, o, rev, lane, cls, pin, basis, lo, hi = row
    result = [(k, o, lane, pin, basis, level, b, i) for level, b in fn(lo, hi)]
    assert len(result) <= (44 if basis == "civil" else 78)
    return result


def item(db, i, *, check=False):
    new, pins = classify(db, i)
    old = db.execute("SELECT * FROM calendar_item WHERE item_id=?", (i,)).fetchone()
    if check and (old is None) != bool(db.execute("SELECT 1 FROM fresh WHERE id=?", (i,)).fetchone()):
        raise Drift("prior item presence")
    if old:
        eq(old[2:5], new[2:5], "ownership transfer excluded")
        prior = db.execute("SELECT * FROM calendar_cover INDEXED BY calendar_cover_item WHERE item_id=? LIMIT 79", (i,))
        eq(set(map(tuple, prior)), set(tiles(old)), "prior cover")
        if tuple(old) == new:
            return
        if old[7] and old[5:8] == new[5:8]:
            key = old[2], old[3], old[5], old[7]
            row = db.execute(
                "SELECT pins FROM calendar_zone_set WHERE owner_kind=? AND owner_id=? AND lane=? AND pin_key=?", key
            ).fetchone()
            eq(tuple(row) if row else None, (pins,), "shared counter")
        else:
            change_count(db, old, None, -1)
        db.execute("DELETE FROM calendar_cover WHERE item_id=?", (i,))
        db.execute("DELETE FROM calendar_item WHERE item_id=?", (i,))
    if not old or old[5:8] != new[5:8]:
        change_count(db, new, pins, 1)
    db.execute("INSERT INTO calendar_item VALUES(?,?,?,?,?,?,?,?,?,?,?)", new)
    db.executemany("INSERT INTO calendar_cover VALUES(?,?,?,?,?,?,?,?)", tiles(new))


def directions(db, row, rid):
    if row:
        for i, j, side in [(row[0], row[1], "out"), (row[1], row[0], "in")]:
            k, o, r = owner(db, j)
            yield (i, k, o, side, j, r, rid)


def edge(db, rid, *, check=False):
    row = db.execute(
        """SELECT source_item_id,target_item_id FROM coordination_item_relations
      WHERE relation_id=? AND relation_status='active' AND relation_type IN ('part_of','depends_on')
        AND (metadata_json IS NULL OR metadata_json='{}')""",
        (rid,),
    ).fetchone()
    expected = set(directions(db, row, rid))
    if check:
        before = db.execute("SELECT source,target FROM old_pair WHERE rid=? AND source IS NOT NULL", (rid,)).fetchone()
        stored = set(map(tuple, db.execute("SELECT * FROM calendar_neighbor WHERE relation_id=? LIMIT 3", (rid,))))
        eq(stored, set(directions(db, before, rid)), "prior directions")
        if stored == expected:
            return
    db.execute("DELETE FROM calendar_neighbor WHERE relation_id=?", (rid,))
    db.executemany("INSERT INTO calendar_neighbor VALUES(?,?,?,?,?,?,?)", sorted(expected))


def backfill(db, interrupt=False):
    blocks = re.findall(r"```sql\n(.*?)\n```", Path("specs/application-calendar-storage.md").read_text(), re.S)
    assert len(blocks) == 3 and db.in_transaction
    for block in blocks:
        for ddl in block.strip().rstrip(";").split(";"):
            db.execute(ddl)
    work = [0, 0]
    for j, (table, key, update) in enumerate(
        [("coordination_items", "item_id", item), ("coordination_item_relations", "relation_id", edge)]
    ):
        for batch in pages(db, table, key):
            for ref in batch:
                update(db, ref)
            work[j] += 1
            if interrupt and j == 1:
                raise Drift("backfill fault")
    db.execute("INSERT INTO calendar_projection VALUES(1,1,?)", (STAMP,))
    return work


def verify(db):
    """Separate whole-fixture reconstruction. No call to classify, edge, owner or greedy cover."""
    actual = {t: Counter(map(tuple, db.execute("SELECT * FROM " + t))) for t in TABLES}
    items, blocks, zones, edges = (Counter() for _ in TABLES)
    indexed = {}
    query = """SELECT i.item_id,i.current_version,o.owner_kind,coalesce(o.owner_group_id,o.owner_subject_id),o.current_revision,
        i.status,i.item_type,coalesce(e.event_status,t.task_status),
        a.anchor_kind,a.timezone,a.local_date,b.local_date,
        unixepoch(coalesce(a.utc_instant,a.local_date||'T'||a.local_time))+62135596800,unixepoch(b.utc_instant)+62135596800,
        a.timezone_database_version,r.item_id
        FROM coordination_items i
        LEFT JOIN item_access_owners o USING(item_id)
        LEFT JOIN item_access_owner_revisions r ON r.item_access_owner_id=o.item_access_owner_id AND r.revision=o.current_revision
            AND r.owner_kind=o.owner_kind AND r.owner_subject_id IS o.owner_subject_id AND r.owner_group_id IS o.owner_group_id
        LEFT JOIN event_details e ON e.item_id=i.item_id AND e.version=i.current_version
        LEFT JOIN task_details t ON t.item_id=i.item_id AND t.version=i.current_version
        LEFT JOIN temporal_anchors a ON a.anchor_id=coalesce(e.start_anchor_id,t.due_anchor_id)
        LEFT JOIN temporal_anchors b ON b.anchor_id=e.end_anchor_id"""
    evaluate = {
        r[0]
        for r in db.execute("""SELECT source_item_id FROM recurrence_sets UNION SELECT target_item_id
        FROM relative_temporal_bindings WHERE binding_status='active' AND binding_mode='follow_source'""")
    }
    for row in db.execute(query):
        i, v, k, o, rev, status, kind, detail, anchor, zone, start, end, instant_lo, instant_hi, version, history = row
        eq(history, i, "owner history")
        indexed[i] = (k, o, rev)
        lane, cls, pin, basis, lo, hi = "excluded", "excluded", "", None, None, None
        if status == "active" and kind in ("event", "task"):
            assert detail
            lane = "terminal" if detail in ("cancelled", "done") else "live"
            if i in evaluate:
                cls = "evaluate"
            elif not anchor:
                cls = "undated"
            elif anchor in ("local_date", "local_instant"):
                z = capture_zone(zone)
                assert z.version == version
                pins = json.dumps([[zone, version, hashlib.sha256(z.data).hexdigest(), str(len(z.data))]], separators=(",", ":")).encode()
                pin = hashlib.sha256(pins).hexdigest()
                zones[(k, o, lane, pin, pins)] += 1
                if anchor == "local_instant":
                    assert zone == "UTC"
                    cls, basis, lo, hi = "stable", "utc", instant_lo, instant_lo
                else:
                    lo = (date.fromisoformat(start) - date.min).days
                    hi = (date.fromisoformat(end) - date.min).days if end else lo + 1
                    cls, basis = "stable", "civil"
            else:
                assert anchor == "instant_utc"
                cls, basis, lo, hi = "stable", "utc", instant_lo, instant_hi if instant_hi is not None else instant_lo
        items[i, v, k, o, rev, lane, cls, pin, basis, lo, hi] += 1
        for level, block in oracle_cover(lo, hi):
            blocks[k, o, lane, pin, basis, level, block, i] += 1
    for rid, s, t, k, st, metadata in db.execute(
        "SELECT relation_id,source_item_id,target_item_id,relation_type,relation_status,metadata_json FROM coordination_item_relations"
    ):
        if k not in {"part_of", "depends_on"} or st != "active" or metadata not in (None, "{}"):
            continue
        for side, source, target in (("in", t, s), ("out", s, t)):
            ok, oid, revision = indexed[target]
            edges[source, ok, oid, side, target, revision, rid] += 1
    for table, rows in zip(TABLES, (items, blocks, Counter((*key, n) for key, n in zones.items()), edges), strict=True):
        eq(actual[table], rows, table)
    assert db.execute("PRAGMA foreign_key_check").fetchone() is None
    return tuple(map(len, actual.values()))


def touch(db):
    db.execute("CREATE TEMP TABLE dirty(kind TEXT,id TEXT,PRIMARY KEY(kind,id)) WITHOUT ROWID")
    db.execute("CREATE TEMP TABLE fresh(id TEXT PRIMARY KEY) WITHOUT ROWID")
    db.execute("""CREATE TEMP TRIGGER fresh_insert AFTER INSERT ON main.coordination_items
        BEGIN INSERT INTO fresh VALUES(NEW.item_id); END""")
    db.execute("CREATE TEMP TABLE old_pair(rid TEXT PRIMARY KEY,source TEXT,target TEXT) WITHOUT ROWID")
    for table, col in [
        ("coordination_items", "item_id"),
        ("coordination_item_versions", "item_id"),
        ("item_access_owners", "item_id"),
        ("event_details", "item_id"),
        ("task_details", "item_id"),
        ("coordination_item_relations", "relation_id"),
        ("relative_temporal_bindings", "target_item_id"),
        ("recurrence_sets", "source_item_id"),
    ]:
        key = "edge" if col == "relation_id" else "item"
        for op, refs in (("INSERT", ["NEW"]), ("UPDATE", ["OLD", "NEW"]), ("DELETE", ["OLD"])):
            steps = "".join(f"INSERT INTO dirty VALUES('{key}',{record}.{col}) ON CONFLICT DO NOTHING;" for record in refs)
            if key == "edge":
                pair = ""
                if op != "INSERT":
                    eligible = (
                        "OLD.relation_status='active' AND OLD.relation_type IN ('part_of','depends_on') "
                        "AND (OLD.metadata_json IS NULL OR OLD.metadata_json='{}')"
                    )
                    pair += (
                        f"INSERT INTO old_pair VALUES(OLD.relation_id,CASE WHEN {eligible} THEN OLD.source_item_id END,"
                        "OLD.target_item_id) ON CONFLICT DO NOTHING;"
                    )
                if op != "DELETE":
                    pair += "INSERT INTO old_pair VALUES(NEW.relation_id,NULL,NULL) ON CONFLICT DO NOTHING;"
                steps += pair
            db.execute(f"CREATE TEMP TRIGGER tap_{op}_{table} AFTER {op} ON main.{table} BEGIN {steps} END")
    db.execute("""CREATE TEMP TRIGGER tap_rev AFTER INSERT ON main.recurrence_revisions BEGIN
        INSERT INTO dirty SELECT 'item',source_item_id FROM recurrence_sets WHERE recurrence_set_id=NEW.recurrence_set_id
        ON CONFLICT DO NOTHING; END""")
    # Transfer is not supported; it would require touching other roots' adjacency.
    for op in ("UPDATE", "DELETE"):
        db.execute(f"""CREATE TEMP TRIGGER forbid_{op} BEFORE {op} ON main.item_access_owners
            BEGIN SELECT raise(ABORT,'owner change requires offline cutover'); END""")


class Hook:
    def __init__(self, db, *, count_steps=True):
        self.db = db
        self.count_steps = count_steps
        self.original = db._finalize_pending
        self.last = ()
        self.fail = False

    def flush(self):
        db = self.db
        self.last = tuple(map(tuple, db.execute("SELECT kind,id FROM dirty ORDER BY kind DESC,id")))
        if self.last:
            assert db.in_transaction
            before = db.total_changes
            with meter(db) if self.count_steps else nullcontext([None]) as steps:
                for kind, i in self.last:
                    if kind == "item":
                        item(db, i, check=True)
                    else:
                        edge(db, i, check=True)
                self.changes = db.total_changes - before
                db.execute("DELETE FROM dirty")
                db.execute("DELETE FROM old_pair")
                db.execute("DELETE FROM fresh")
            self.cost = steps[0]
            if self.fail:
                raise Drift("forced outer failure")

    def __call__(self):
        self.original()
        self.flush()


def relation(db, i, j, key, *, kind="part_of", metadata=None, status="active"):
    return create_item_relation(
        db,
        source_item_id=i,
        target_item_id=j,
        relation_id=key,
        created_at_utc=AT,
        created_by_subject_id="owner",
        relation_type=kind,
        relation_status=status,
        metadata_json=metadata,
    )


def command(x, key, **kw):
    return handle(key, dict(actor_subject_id="owner", **kw), x.ctx)


def container(db, i, kind="collection"):
    db.execute("INSERT INTO coordination_items VALUES(?,?,1,'active',?,?,NULL)", (i, kind, AT, AT))
    _insert_item_version(
        db,
        producer="item_create",
        item_id=i,
        version=1,
        title=kind,
        summary=None,
        source_ref=None,
        created_at_utc=AT,
        created_by_subject_id="owner",
    )
    insert_snapshot(db, i, 1, [])


@contextmanager
def fixture():
    x = CalendarSeriesTests()
    try:
        x.setUp()
        d = x.db
        assert d.execute("PRAGMA journal_mode").fetchone()[0] == "wal" and d.execute("PRAGMA foreign_keys").fetchone()[0]
        x.ok(command(x, "subject_group.upsert", command_id="group", group_id="group", display_name="Team", updated_at_utc=AT))
        x.provision(memberships=[dict(operation="create", group_id="group", subject_id="owner", role="owner", starts_at_utc=AT)])
        with d:
            container(d, "hub", "project")
            container(d, "season")
        x.provision(
            item_adoptions=[
                dict(
                    operation="create",
                    item_id=i,
                    expected_item_version="1",
                    owner_scope=dict(owner_kind="subject_group", owner_group_id="group"),
                )
                for i in ("hub", "season")
            ]
        )
        x.e = x.appointment("long", instant(START), instant("2028-07-14T11:31:00Z"))
        x.date = x.appointment("days", civil(DATE), civil("2026-03-19"))
        x.t = x.create("task", "task", due_anchor=civil(DATE))
        x.u = x.create("undated", "task")
        x.own(x.e, x.date, x.t, x.u)
        x.rec = x.series(START)
        x.follow = x.related(x.e)
        x.adopt(x.follow)
        relation(d, x.e, "hub", "bare")
        relation(d, "hub", "season", "opaque", metadata="{ }")
        relation(d, "season", "season", "self", kind="depends_on", metadata="{}")
        relation(d, x.date, x.u, "inactive", status="inactive")
        with closing(sqlite3.connect(Path(x.path).resolve().as_uri() + "?mode=ro", uri=True)) as reader:
            reader.execute("PRAGMA query_only=ON")
            yield x, reader
    finally:
        x.doCleanups()


@contextmanager
def fails(cls=Drift):
    try:
        yield
    except cls:
        return
    raise AssertionError(f"Expected {cls.__name__}")


def missing(db):
    return (
        db.execute(
            "SELECT COUNT(*) FROM sqlite_schema WHERE name LIKE 'calendar_%' AND name !='calendar_bare_relation_endpoints_idx'"
        ).fetchone()[0]
        == 0
    )


def bootstrap(db, reader):
    assert missing(db) and missing(reader)
    with fails(), db:
        db.execute("BEGIN EXCLUSIVE")
        container(db, "unowned")
        backfill(db)
    assert missing(db) and missing(reader)
    with fails(), db:
        db.execute("BEGIN EXCLUSIVE")
        backfill(db, True)
    assert missing(db) and missing(reader)
    with db:
        db.execute("BEGIN EXCLUSIVE")
        with meter(db) as ticks:
            pages_built = backfill(db)
        counts = verify(db)
        assert missing(reader)
    assert counts == verify(reader)
    print("backfill", pages_built, counts, "callbacks", ticks[0], "failed step rolled back; published after commit")


def signature(db):
    tables = (
        *TABLES,
        "coordination_items",
        "coordination_item_versions",
        "coordination_item_relations",
        "command_receipts",
        "ledger_access_state",
    )
    return [Counter(map(tuple, db.execute("SELECT * FROM " + t))) for t in tables]


def exercise(x, r):
    db = x.db
    touch(db)
    hook = Hook(db)
    with patch.object(db, "_finalize_pending", hook):
        args = dict(command_id="title", item_id=x.e, target_version="1", updated_at_utc=AT, patch={"title": "New"})
        x.ok(command(x, "event.update", **args))
        assert hook.last == (("item", x.e),)
        state = signature(r)
        x.ok(command(x, "event.update", **args))
        assert not command(x, "event.update", **dict(args, command_id="stale"))["ok"]
        assert state == signature(r)
        verify(r)
        x.ok(
            command(
                x,
                "event.reschedule",
                command_id="time",
                item_id=x.e,
                target_version="2",
                rescheduled_at_utc=AT,
                all_day=False,
                start_anchor=instant("2027-01-01T10:00:00Z"),
            )
        )
        verify(r)
        rows = x.ok(
            handle(
                "schedule.binding.list",
                dict(contract_version="spine.schedule-binding-list.v1", target_item_id=x.follow, binding_status="active", limit="10"),
                x.ctx,
            )
        )
        x.ok(
            command(
                x,
                "schedule.binding.reconcile",
                contract_version="spine.schedule-binding-reconcile.v1",
                command_id="detach",
                reconciled_at_utc=AT,
                operator_resolution="detach_at_current_target",
                **rows["bindings"][0]["reconcile_inputs"],
                materialization={"mode": "none"},
            )
        )
        assert ("item", x.follow) in hook.last
        verify(r)
        x.change(x.rec, "2026-12-03T10:00:00Z", remove=True)
        assert ("item", x.rec) in hook.last
        verify(r)
        x.ok(command(x, "task.complete", command_id="closed", item_id=x.t, target_version="1", completed_at_utc=AT))
        assert sorted(
            tuple(v) for v in db.execute("SELECT lane,uses FROM calendar_zone_set WHERE instr(CAST(pins AS TEXT),'Toronto')")
        ) == [("live", 1), ("terminal", 1)]
        verify(r)
        x.ok(command(x, "event.cancel", command_id="cancel", item_id=x.date, target_version="1", cancelled_at_utc=AT))
        assert list(map(tuple, db.execute("SELECT lane,uses FROM calendar_zone_set WHERE instr(CAST(pins AS TEXT),'Toronto')"))) == [
            ("terminal", 2)
        ]
        verify(r)
        x.ok(command(x, "item.archive", command_id="archive", item_id=x.date, target_version="2", archived_at_utc=AT))
        assert list(map(tuple, db.execute("SELECT lane,uses FROM calendar_zone_set WHERE instr(CAST(pins AS TEXT),'Toronto')"))) == [
            ("terminal", 1)
        ]
        verify(r)
        x.ok(
            command(
                x,
                "relation.create",
                command_id="rel",
                source_item_id=x.u,
                source_target_version="1",
                target_item_id=x.e,
                target_target_version="3",
                relation_type="part_of",
                created_at_utc=AT,
            )
        )
        assert len(hook.last) == 1 and hook.last[0][0] == "edge"
        verify(r)
        relation(db, x.t, "hub", "helper")
        assert hook.last == (("edge", "helper"),)
        verify(r)
        with db:
            insert_temporal_anchor(
                db, anchor=TemporalAnchorInput(anchor_kind="instant_utc", utc_instant=START), anchor_id="orphan", default_created_at_utc=AT
            )
        assert not hook.last
        print(
            "actual writers: title, replay, stale CAS, reschedule, detach, recurrence remove, complete, cancel, archive, "
            "relation command, standalone relation, orphan OK"
        )

        state = signature(r)
        with fails(), db.atomic_command():
            with fails(), db.command_unit():
                db.execute("UPDATE coordination_item_relations SET metadata_json='{ }' WHERE relation_id='bare'")
                assert db.execute("SELECT count(*) FROM dirty").fetchone()[0] == 1
                raise Drift("savepoint")
            assert db.execute("SELECT count(*) FROM dirty").fetchone()[0] == 0
            db.execute("UPDATE coordination_item_relations SET relation_status='inactive' WHERE relation_id='helper'")
            db._finalize_pending()
            db._finalize_pending()
            verify(db)
            assert signature(r) == state
            raise Drift("preview")
        assert state == signature(db) == signature(r)
        hook.fail = True
        with fails():
            relation(db, x.u, "hub", "fault")
        hook.fail = False
        assert state == signature(db) == signature(r)
        assert not db.execute("SELECT 1 FROM dirty").fetchone()

        with db:
            db.execute(
                "INSERT OR IGNORE INTO coordination_item_relations SELECT * FROM coordination_item_relations WHERE relation_id='helper'"
            )
        assert not hook.last
        with db:
            db.execute("UPDATE coordination_item_relations SET metadata_json='{}' WHERE relation_id='bare'")
            db.execute("UPDATE coordination_item_relations SET metadata_json=NULL WHERE relation_id='bare'")
        assert hook.last == (("edge", "bare"),) and hook.changes == 0
        r.execute("BEGIN")
        before = verify(r)
        with db:
            db.execute("UPDATE coordination_item_relations SET metadata_json='{ }' WHERE relation_id='bare'")
            db.execute("UPDATE coordination_item_relations SET relation_status='inactive' WHERE relation_id='helper'")
            db.execute("UPDATE coordination_item_relations SET metadata_json='{}' WHERE relation_id='opaque'")
            db.execute("UPDATE coordination_item_relations SET target_item_id=? WHERE relation_id='self'", (x.t,))
        assert verify(r) == before
        r.execute("COMMIT")
        assert verify(r)[3] == before[3] - 2
        with db:
            db.execute("DELETE FROM coordination_item_relations WHERE relation_id='helper'")
        verify(r)
        with fails(sqlite3.IntegrityError), db:
            db.execute("UPDATE item_access_owners SET current_revision=2 WHERE item_id='hub'")
        verify(r)
        print(
            "synthetic: savepoint/outer rollback, repeated preview, finalizer fault, ignored insert, opaque/inactive/retarget/delete, "
            "WAL snapshot, transfer refusal OK"
        )


def drift_cases(x, r):
    db = x.db
    defects = [
        "DELETE FROM calendar_item WHERE item_id='season'",
        "UPDATE calendar_item SET lane='terminal' WHERE class='stable' AND basis='civil'",
        "UPDATE calendar_item SET hi=hi+1 WHERE basis='utc'",
        "UPDATE calendar_item SET owner_revision=owner_revision+1 WHERE item_id='hub'",
        "UPDATE calendar_zone_set SET uses=uses+1",
        "UPDATE calendar_zone_set SET pins=X'00'",
        "DELETE FROM calendar_cover WHERE level=(SELECT max(level) FROM calendar_cover)",
        "INSERT INTO calendar_cover SELECT owner_kind,owner_id,lane,pin_key,basis,0,lo,item_id FROM calendar_item WHERE hi>lo LIMIT 1",
        "DELETE FROM calendar_neighbor WHERE relation_id='bare' AND side='in'",
        "UPDATE calendar_neighbor SET owner_id='other' WHERE relation_id='self'",
        "INSERT INTO calendar_neighbor VALUES('hub','subject_group','group','out','season',1,'opaque')",
    ]
    for q in defects:
        db.execute("BEGIN")
        assert db.execute(q).rowcount
        with fails():
            verify(db)
        db.rollback()
        verify(r)
    print("drift offline detections", len(defects))

    # Actual supported calls using the unmodified transaction protocol.
    epoch = db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0]
    relation(db, x.t, "hub", "missed")
    assert db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0] == epoch
    assert not db.execute("SELECT 1 FROM calendar_neighbor WHERE relation_id='missed'").fetchone()
    with fails():
        verify(r)
    with db:
        edge(db, "missed")  # fixture reset only
    verify(r)
    x.ok(
        command(
            x, "event.update", command_id="unhooked", item_id=x.e, target_version="1", updated_at_utc=AT, patch={"title": "Not indexed"}
        )
    )
    assert db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0] == epoch
    with fails():
        verify(r)
    with db:
        item(db, x.e)
    verify(r)
    print("unhooked real calls: standalone relation missing both postings; title v2 indexed as v1; epoch unchanged")

    # A connection-local hook cannot protect another supported writer.
    touch(db)
    hook = Hook(db)
    with patch.object(db, "_finalize_pending", hook):
        body = x.event("other-connection")
        body["request"]["scheduled_time"]["timezone"] = "UTC"
        result = x.run_command("schedule.create", body)
        new = result["result"]["item_id"]
        assert db.execute("SELECT 1 FROM item_access_owners WHERE item_id=?", (new,)).fetchone()
        assert not db.execute("SELECT 1 FROM calendar_item WHERE item_id=?", (new,)).fetchone()
        with fails():
            verify(r)
        with db:
            item(db, new)
        verify(r)
        with fails():
            x.create("no-owner", "task")
        verify(r)
        print("unhooked WebService factory misses new owned item; hooked unowned local task rolls back")

        # Use the service's own progress handler; never overwrite its budget.
        original = x.service.connection

        def guarded():
            conn = original()
            touch(conn)
            final = Hook(conn, count_steps=False)
            final.fail = inject
            conn._finalize_pending = final
            return conn

        with patch.object(x.service, "connection", guarded):
            body = x.event("owned-creation")
            body["request"]["scheduled_time"]["timezone"] = "UTC"
            inject = True
            baseline = signature(r)
            with fails():
                x.run_command("schedule.create", body)
            assert baseline == signature(r)
            verify(r)
            inject = False
            item_id = x.run_command("schedule.create", body)["result"]["item_id"]
            assert owner(r, item_id) == ("subject", "owner", 1)
            verify(r)
            state = signature(r)
            assert x.run_command("schedule.create", body)["result"]["item_id"] == item_id
            assert state == signature(r)
            print("hooked WebService personal create, fault rollback, exact replay verified")

        # Scope of proof: a touched-set test does not validate arbitrary prior state.
        db.execute("BEGIN")
        db.execute("DELETE FROM calendar_item WHERE item_id='season'")
        db.execute("UPDATE coordination_items SET updated_at_utc=? WHERE item_id='season'", (AT,))
        with fails():
            hook.flush()
        db.rollback()
        db.execute("BEGIN")
        db.execute("DELETE FROM calendar_cover WHERE basis='utc'")
        db.execute("UPDATE coordination_items SET updated_at_utc=? WHERE item_id=?", (AT, x.e))
        with fails():
            hook.flush()
        db.rollback()
        db.execute("BEGIN")
        db.execute("DELETE FROM calendar_neighbor WHERE relation_id='bare' AND side='in'")
        db.execute("UPDATE coordination_item_relations SET relation_status='inactive' WHERE relation_id='bare'")
        with fails():
            hook.flush()
        db.rollback()
        db.execute("BEGIN")
        db.execute("UPDATE calendar_zone_set SET uses=uses+1")
        db.execute("UPDATE coordination_items SET updated_at_utc=? WHERE item_id=?", (AT, x.date))
        hook.flush()
        with fails():
            verify(db)
        db.rollback()
        print("prior missing item/block/direction aborts; plausible counter surplus evades local check, fails deep verification")

        with db:
            # One possible older-writer fence, evaluated on ONE table/op only.
            db.create_function("projection_guard", 0, lambda: 1)
            db.execute("""CREATE TRIGGER lab_guard BEFORE INSERT ON coordination_item_relations
                        BEGIN SELECT projection_guard(); END""")
        with closing(sqlite3.connect(x.path)) as second:
            second.execute("PRAGMA foreign_keys=ON")
            try:
                relation(second, x.u, "hub", "blocked")
            except sqlite3.OperationalError as exc:
                assert "projection_guard" in str(exc)
            else:
                raise AssertionError("unregistered writer")
        relation(db, x.u, "hub", "allowed")
        verify(r)
        print("prototype single guard: missing writer function rejected; instrumented connection succeeded")

        # SQLite may abort the entire operation, not just the current statement.
        before = signature(r)
        try:
            with db:
                db.execute("UPDATE coordination_item_relations SET metadata_json='{}' WHERE relation_id='opaque'")
                db.set_progress_handler(lambda: 1, 24)
                try:
                    db.execute("DELETE FROM calendar_neighbor")
                finally:
                    db.set_progress_handler(None, 0)
        except sqlite3.OperationalError as exc:
            assert exc.sqlite_errorcode == sqlite3.SQLITE_INTERRUPT
        else:
            raise AssertionError("missed interrupt")
        assert before == signature(r) == signature(db)
        verify(db)
        assert not db.in_transaction and not db.execute("SELECT 1 FROM dirty").fetchone()
        relation(db, x.t, x.u, "after-interrupt")
        verify(r)
        print("sqlite interruption rolled back; reused handle verified")


def seed_owner(db, i):
    # Test-only identity rows inside the disposable transaction. No authorization
    # claim, new command receipt or migration; history reuses prior fixture facts.
    db.execute(
        """INSERT INTO item_access_owners
        SELECT ?,?,1,owner_kind,owner_subject_id,owner_group_id,creator_entitlement_subject_id,created_by_command_id
        FROM item_access_owners WHERE item_id='hub'""",
        (i, "own-" + i),
    )
    db.execute(
        """INSERT INTO item_access_owner_revisions
        SELECT ?,?,1,owner_kind,owner_subject_id,owner_group_id,creator_entitlement_subject_id,created_by_command_id,
        changed_at_utc,changed_by_subject_id,command_receipt_id FROM item_access_owner_revisions WHERE item_id='hub'""",
        (i, "own-" + i),
    )


def staged_edges(db):
    for i, first in (("ordered-a", True), ("ordered-b", False)):
        with db:
            container(db, i)
            if first:
                seed_owner(db, i)
            db.execute("INSERT INTO coordination_item_relations VALUES(?,?,'hub','part_of','active',?,'owner',NULL)", (i, i, AT))
            if not first:
                seed_owner(db, i)
        assert db.execute("SELECT count(*) FROM calendar_neighbor WHERE relation_id=?", (i,)).fetchone()[0] == 2
    print("two final-owner orderings OK")


def degree(n):
    with fixture() as (x, r):
        db = x.db
        with db:
            for j in range(n):
                i = f"extra-{j}"
                container(db, i)
                seed_owner(db, i)
                db.execute("INSERT INTO coordination_item_relations VALUES(?,?,'hub','part_of','active',?,'owner',NULL)", (i, i, AT))
                db.execute(
                    "INSERT INTO coordination_item_relations VALUES(?,?,?,'depends_on','active',?,'owner',NULL)", ("long-" + i, i, x.e, AT)
                )
        bootstrap(db, r)
        before = verify(r)
        assert before[0] == 8 + n and before[3] == 6 + 4 * n
        with db:
            db.execute("ANALYZE")
        assert (
            db.execute(
                "SELECT count(*) FROM sqlite_schema WHERE name LIKE '%calendar_%' AND name !='calendar_bare_relation_endpoints_idx'"
            ).fetchone()[0]
            == 12
        )
        assert (
            db.execute(
                "SELECT count(*) FROM sqlite_stat1 WHERE (tbl LIKE 'calendar_%' OR idx LIKE 'calendar_%') "
                "AND coalesce(idx,'')!='calendar_bare_relation_endpoints_idx'"
            ).fetchone()[0]
            == 12
        )
        for stmt, key in [
            ("DELETE FROM calendar_neighbor WHERE relation_id=?", "sqlite_autoindex_calendar_neighbor_2"),
            ("DELETE FROM calendar_cover WHERE item_id=?", "calendar_cover_item"),
        ]:
            plan = [row[3] for row in db.execute("EXPLAIN QUERY PLAN " + stmt, ("extra-0",))]
            assert any("SEARCH" in op and key in op for op in plan), plan
        touch(db)
        hook = Hook(db)
        with patch.object(db, "_finalize_pending", hook):
            with db:
                db.execute("UPDATE coordination_item_relations SET metadata_json='{ }' WHERE relation_id='extra-0'")
            assert hook.last == (("edge", "extra-0"),)
            remove = hook.cost
            assert hook.changes == 2
            with db:
                db.execute("UPDATE coordination_item_relations SET metadata_json=NULL WHERE relation_id='extra-0'")
            assert hook.last == (("edge", "extra-0"),)
            restore = hook.cost
            assert hook.changes == 2
            with db:
                db.execute("UPDATE coordination_items SET status='archived',archived_at_utc=? WHERE item_id='hub'", (AT,))
            assert hook.last == (("item", "hub"),)
            archive = hook.cost
            assert hook.changes == 0  # an excluded container remains excluded
            blocks = db.execute("SELECT count(*) FROM calendar_cover WHERE item_id=?", (x.e,)).fetchone()[0]
            x.ok(command(x, "event.update", command_id="many", item_id=x.e, target_version="1", updated_at_utc=AT, patch={"title": "New"}))
            assert hook.last == (("item", x.e),) and hook.changes == 2 + blocks * 2
            edit = hook.cost
            verify(r)
            prior = signature(r)[:4]
            x.provision(memberships=[dict(operation="create", group_id="group", subject_id="other", role="member", starts_at_utc=AT)])
            assert not hook.last and prior == signature(r)[:4]
            # Unsupported ownership mutation: measure the irreducible number of
            # postings whose opposite revision would become stale, never transfer.
            affected = db.execute("SELECT count(*) FROM calendar_neighbor WHERE opposite_id='hub'").fetchone()[0]
            assert affected == n + 1
            print(
                "degree +",
                n,
                "callbacks drop/restore/archive/edit",
                remove,
                restore,
                archive,
                edit,
                "edit projection writes",
                2 + blocks * 2,
                "membership fan-out=0",
                "owner-change exposure",
                affected,
            )
            staged_edges(db)
            verify(r)
        return remove, restore, archive, edit


def run():
    assert __debug__
    print("python", sys.version.split()[0], "sqlite", sqlite3.sqlite_version)
    for maximum, levels in ((315537897600, 39), (3652059, 22)):
        spans = {(0, maximum - 1), (8, 17), (1, 1), (1, 2)}
        for level in range(levels):
            for dx in (-1, 0, 1):
                start = (1 << level) + dx
                spans.update({(0, start), (start, maximum - 1)})
        largest = 0
        for lo, hi in spans:
            found = list(cover(lo, hi))
            eq(found, list(oracle_cover(lo, hi)), "geometry")
            assert all(level < levels and b < (maximum >> level) for level, b in found)
            assert max(Counter(level for level, _ in found).values(), default=0) <= 2
            largest = max(largest, len(found))
        print("spans", len(spans), "levels", levels, "largest sampled", largest)
    with fixture() as (x, r):
        bootstrap(x.db, r)
        exercise(x, r)
    with fixture() as (x, r):
        bootstrap(x.db, r)
        drift_cases(x, r)
    print([degree(n) for n in (1, 100, 1000)])


if __name__ == "__main__":
    run()
