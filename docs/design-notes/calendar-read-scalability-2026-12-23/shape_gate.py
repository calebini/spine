"""SPINE-112 mixed-time control. Synthetic only, one simple seed per series.
Instrument candidate range seeks with the actual Flask pager, recurrence
loader and follow-source evaluator. Outside the UTC-point reservation domain:
compare against that hypothesis, never admit on it as a production bound.
"""

import hashlib
from collections import Counter
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import measurement
import plans
import reader_api
import reader_trial as trial
from reader_trial import ob, setup, w, wal, work

from spine.commands import handle
from spine.core.canonical_json import canonical_json_bytes
from spine.timezones import capture_zone
from spine.web import calendar_pages, calendar_read
from spine.web.read_contracts import read_error
from tests.test_application_calendar_read import civil, instant

A, B, DAY = w.A, w.B, w.DAY
SELECT = plans.SQL["directory"][1].replace("c.*", "c.owner_kind,c.owner_id,c.lane,c.pin_key,CAST(c.pins AS TEXT),c.uses")


def pin():
    zone = capture_zone("Etc/UTC")
    release = civil("2026-12-01", zone="Etc/UTC")["timezone_database_version"]
    raw = canonical_json_bytes([["Etc/UTC", release, zone.sha256, str(len(zone.data))]])
    return hashlib.sha256(raw).hexdigest(), raw


def seed(table, column):
    idx = "calendar_event_seed" if table == "event_details" else "calendar_task_seed"
    return f"""(SELECT (SELECT rr.recurrence_revision_id FROM recurrence_revisions rr
        INDEXED BY recurrence_revisions_current_idx
        WHERE rr.recurrence_set_id=rs.recurrence_set_id AND rr.source_item_version<=i.current_version
        ORDER BY rr.source_item_version DESC, rr.revision_number DESC LIMIT 1)
        FROM recurrence_sets rs INDEXED BY calendar_seed_source
        WHERE rs.source_item_id=i.item_id AND EXISTS
        (SELECT 1 FROM {table} d INDEXED BY {idx} WHERE d.item_id=i.item_id AND d.{column}=rs.seed_anchor_id)
        LIMIT 1)"""


def discover(s, b, editable):
    w.authority(s)
    lanes = [(*key, "live") for key in b.keys]
    ids = set(b.shared)
    parts = [(*lane, "", "utc", A, B, 39) for lane in lanes]
    stale = []
    for k, o, lane, key, raw, uses in b.query(s.db, "directory", lanes, 101):
        assert uses and (key, raw.encode()) == pin()
        if b.fallback:
            stale.append((k, o, lane, key))
        else:
            parts.extend([(k, o, lane, key, "civil", A // DAY, B // DAY, 22), (k, o, lane, key, "utc", A, B, 39)])
    for name, keys in (
        ("evaluate", lanes),
        ("fallback", stale),
        ("start", [row[:-1] for row in parts]),
        ("cover", [(*row[:5], j, row[5] >> j) for row in parts for j in range(row[-1])]),
    ):
        left = 100 - b.proof_rows - len(ids)
        rows = b.query(s.db, name, keys, left + 1)
        if len(rows) > left:
            raise read_error("capacity_exceeded")
        ids.update(r[0] for r in rows)
    b.candidates = len(ids)
    b.charge_proof(len(ids))
    b.owners = {}
    for row in b.query(s.db, "check", [(i,) for i in sorted(ids)]):
        i, k, o, v = row[:4]
        assert (k, o) in b.keys or b.shared.get(i) == (k, o, v)
        assert tuple(row[5:8]) == (k, o, v) and row[8] == "live" and row[4] == row[14]
        b.owners[i] = (k, o, v)
        s.permissions.touch("item", i, "read")
        s.permissions.checked.add(("item", i, "read"))
    assert set(b.owners) == ids
    s.permissions.discovered = tuple(sorted(ids))
    return s.permissions.discovered


def location_pin(sql, args):
    if "SELECT il.item_id,il.item_location_id" not in sql:
        return work.pin(sql, args)
    assert 1 <= len(args) <= 100 and len(set(args)) == len(args)
    prefix = "WITH chosen(key) AS (VALUES " + ",".join(["(?)"] * len(args)) + ") "
    query = sql.partition("WHERE i.item_id IN")[0].replace(
        "FROM coordination_items i", "FROM chosen d CROSS JOIN coordination_items i INDEXED BY sqlite_autoindex_coordination_items_1"
    )
    query = query.replace("JOIN item_locations il ON", "JOIN item_locations il INDEXED BY sqlite_autoindex_item_locations_2 ON")
    query = query.replace("JOIN locations l ON", "JOIN locations l INDEXED BY sqlite_autoindex_locations_1 ON")
    return prefix + query + " WHERE i.item_id=d.key"


def request(x, tag, *, account="owner", cursor=None, limit=100, expected="ok", race=None, fallback=False, location=False, pinned=True):
    """Cold optional prototype; one statement meter for all SQL including rollback."""
    body = x.body(
        start_date="2026-12-01", end_date_exclusive="2027-01-01", include=["primary_location"] if location else [], limit=str(limit)
    )
    if cursor:
        body["request"]["cursor"] = cursor
    meters = []
    buffered = []
    bound = []

    def factory(*args, **kwargs):
        b = measurement.Meter(*args, **kwargs)
        b.passes, b.room, b.fallback = [], None, fallback
        meters.append(b)
        witness = b.witness

        def scoped(kind, *facts):
            if kind == "binding":
                binding, state, resolved = facts
                if state == "current":
                    bound.append((binding, state, resolved))
            if kind in {"identity", "layout", "authorization", "membership", "grant", "primary_location"}:
                witness(kind, *facts)

        b.witness = scoped
        return b

    def phase(s, *args):
        if not buffered:
            result = calendar_read.assemble_cores(s, *args)
            w.disclosed_owners(s, sorted({r["item_id"] for r in result.entries + result.unplaced_items}))
            buffered.append(result)
        else:
            result = buffered[0]
            w.release(s, SimpleNamespace(entries=result.entries + result.unplaced_items, link_map=result.link_map))
            for binding, state, resolved in bound:
                # The only authorized fixture source is a canonical, revalidated
                # grant already charged in the release transaction.
                if binding["source_item_id"] not in s.budget.shared:
                    raise read_error("access_changed")
                fresh = calendar_read.load_temporal_binding(s.db, binding["temporal_binding_id"])
                if fresh != binding or calendar_read.binding_state(s.db, fresh) != (state, resolved):
                    raise read_error("access_changed")
        s.permissions.discovered = ()
        return buffered[0]

    before = deepcopy(x.calendar.pager.pager._proofs)
    with (
        patch.object(setup, "Reader", wal.Native),
        setup.candidate(x, x.api, Path(x.path)) as handles,
        w.old.trial(x, 16, False, 1),
        work.adapters(),
        patch.object(work.setup_native, "pin", location_pin if pinned else work.pin),
        patch.dict(plans.SQL, directory=("k,o,l", SELECT)),
        patch.object(calendar_pages, "CalendarBudget", factory),
        patch.object(calendar_pages, "assemble_cores", phase),
        patch.object(calendar_read, "_discover", discover),
        patch.object(calendar_read, "_recurring", seed),
        patch.object(x.calendar, "before_release", race),
    ):
        response = x.post(body, headers=x.headers(account))
    (db,) = handles
    (b,) = meters
    if expected == "ok":
        result = x.success(response)["result"]
        assert len(b.passes) == 2 and b.proof_rows <= 100 and b.steps["core"] <= 75000
        assert all(p["optional"] <= 12500 for p in b.passes)
    else:
        x.failure(response, expected)
        assert before == x.calendar.pager.pager._proofs
        result = None
    assert sum(row[3] for row in db.log) == sum(b.steps.values()) + db.tail
    a = b.passes[0]
    counters = Counter()
    for tx, _lane, prep, total, vm, _replan, scan, _rows, sql, _ in db.log:
        q = " ".join(sql.split())
        if "sqlite_schema" not in q and scan:
            counters["scan"] += scan
            if "item_locations" in q:
                counters["location_scan"] += scan
        counters["prep"] += prep
        counters["vm"] += vm
        counters["delta"] += total - prep - vm
        if "FROM recurrence_" in q and "WITH drive" not in q:
            assert tx == 1
            counters["series"] += total
        if "relative_temporal_bindings WHERE temporal_binding_id" in q:
            counters["bind"] += 1
    r = b.passes[1] if len(b.passes) > 1 else Counter()
    point = trial.bounds(b.candidates, len(b.keys), a["visits"])
    print(
        "SHAPE",
        tag,
        response.status_code,
        b.proof_rows,
        a["core"],
        r["core"],
        a["optional"],
        r["optional"],
        counters["prep"],
        counters["vm"],
        counters["delta"],
        db.tail,
        a["cover_n"],
        a["cover_rows"],
        a["fallback_rows"],
        b.definition_rows,
        b.recurrence_work,
        counters["series"],
        counters["bind"],
        counters["scan"],
        counters["location_scan"],
        *point,
        flush=True,
    )
    return result, b, counters


def post(x, item, kind="evaluate", key=ob.SELF, basis=None, start=None, end=None):
    db = x.db
    with db:
        k, raw = pin() if basis == "civil" else ("", None)
        db.execute("INSERT INTO calendar_item VALUES (?,1,?,?,1,'live',?,?,?,?,?)", (item, *key, kind, k, basis, start, end))
        if raw:
            db.execute("INSERT INTO calendar_zone_set VALUES(?,?,'live',?,?,1) ON CONFLICT DO UPDATE SET uses=uses+1", (*key, k, raw))
        if start is not None and end > start + 1:
            db.executemany(
                "INSERT INTO calendar_cover VALUES(?,?,'live',?,?,?,?,?)",
                [(*key, k, basis, i, j, item) for i, j in ob.ib.cover(start + 1, end)],
            )


def start(x):
    x.api = wal.engine("linked")
    x.calendar.now = lambda: ob.BEFORE
    ob.ib.install(x)
    reader_api.baseline(x)


def mixed(x):
    day = A // DAY
    items = []
    for basis, lo, hi, first, last in [
        ("utc", A - 90000, A + 7, "2026-11-29T23:00:00Z", "2026-12-01T00:00:07Z"),
        ("civil", day - 1, day + 2, "2026-11-30", "2026-12-03"),
        ("civil", day - 1, day, "2026-11-30", "2026-12-01"),
        ("utc", B, B, "2027-01-01T00:00:00Z", "2027-01-01T00:00:00Z"),
    ]:
        anchor = instant if basis == "utc" else lambda d: civil(d, zone="Etc/UTC")
        i = x.appointment("span-" + str(len(items)), anchor(first), anchor(last))
        x.own(i)
        post(x, i, "stable", basis=basis, start=lo, end=hi)
        items.append(i)
    t = "2026-11-01T12:00:00Z"
    unplaced = x.create("zero-window", "task", due_anchor=dict(anchor_kind="utc_window", window_start_utc=t, window_end_utc=t))
    defer = x.create("defer-only", "task", defer_until_anchor=instant(t))
    x.own(unplaced, defer)
    post(x, unplaced)
    post(x, defer, "undated")
    body = x.event()
    seed_time = "2026-12-25T10:00:00"
    body["request"]["scheduled_time"].update(
        timezone="Etc/UTC",
        local_date=seed_time[:10],
        local_time=seed_time[11:],
        recurrence={
            "rules": [
                dict(frequency="DAILY", interval="1", seed=seed_time, start_bound=seed_time, end_condition=dict(kind="count", count="3"))
            ]
        },
    )
    body["request"]["materialization"] = {"mode": "none"}
    body["request"]["item"]["primary_location"] = dict(mode="create", label="Lab", kind="place", provider_ref="PRIVATE_PROVIDER")
    parent = x.run_command("schedule.create", body)["result"]["item_id"]
    post(x, parent)
    start(x)
    with ob.ib.indexed():
        whole, b, _ = request(x, "mixed", location=True)
        assert b.passes[0]["cover_rows"] == 2
        assert [r["item_id"] for r in whole["entries"]] == items[:2] + [parent] * 3
        assert [r["item_id"] for r in whole["unplaced_items"]] == [unplaced]
        assert len({r["placement"]["occurrence"]["occurrence_id"] for r in whole["entries"][2:]}) == 3
        assert whole["entries"][-1]["sections"]["primary_location"]["value"]["label"] == "Lab"
        assert "PRIVATE_PROVIDER" not in str(whole)
        first = request(x, "first", limit=3, location=True)[0]
        w.old.analyze(x)
        assert request(x, "raw", location=True, pinned=False)[0] == whole
        nxt = request(x, "next", limit=3, location=True, cursor=first["next_cursor"])[0]
        assert first["entries"] + nxt["entries"] == whole["entries"] and nxt["unplaced_items"] == whole["unplaced_items"]
        alt, b, _ = request(x, "fallback", location=True, fallback=True)
        assert b.passes[0]["fallback_rows"] == 2 and alt == whole
        # Stale statistics after 100 private items. Real adoption advances
        # epoch, so compare public entries and proof costs, not cursor bytes.
        w.grow(x, 100, ob.PRIVATE)
        for label, pinned in [("raw-private", False), ("seek-private", True)]:
            page, b, c = request(x, label, location=True, pinned=pinned)
            assert page["entries"] == whole["entries"] and page["unplaced_items"] == whole["unplaced_items"]
            if pinned:
                assert not c["location_scan"]


def protected(x):
    body = x.event()
    body["request"]["scheduled_time"].update(timezone="Etc/UTC", local_date="2027-01-01", local_time="00:30:00")
    body["request"]["materialization"] = {"mode": "none"}
    source = x.run_command("schedule.create", body)["result"]["item_id"]
    task = x.related(source)
    x.adopt(task, "other")
    post(x, task, key=ob.PRIVATE)
    post(x, source)
    start(x)
    with ob.ib.indexed():
        denied, _, c = request(x, "hidden", account="other")
        assert not c["bind"] and source not in str(denied)
        assert [r["item_id"] for r in denied["unplaced_items"]] == [task]
        with ob.tx(x.db, True):
            ob.batch(x.db, [("permit", source, ob.PRIVATE, ob.AT, None, "read")])
        allowed, _, c = request(x, "supported", account="other")
        assert c["bind"] == 2 and [r["item_id"] for r in allowed["entries"]] == [task] and not allowed["unplaced_items"]

        def change():
            x.ok(
                handle(
                    "event.update",
                    dict(
                        command_id="moved",
                        actor_subject_id="owner",
                        item_id=source,
                        target_version="1",
                        updated_at_utc=ob.AT,
                        patch={"title": "Changed source"},
                    ),
                    x.ctx,
                )
            )
            with x.db:
                x.db.execute("UPDATE calendar_item SET item_version=2 WHERE item_id=?", (source,))

        request(x, "binding-change", account="other", race=change, expected="access_changed")
        stale, _, c = request(x, "stale", account="other")
        assert c["bind"] == 1 and stale["unplaced_items"] == denied["unplaced_items"]


def run():
    assert __debug__
    print(
        "SHAPE tag HTTP proofs coreA coreR optA optR prep VM delta tail coverSeeks coverHits fallbackRows defRows "
        "work seriesSQL bindingReads fullscan locationScan pointA pointR"
    )
    for test in (mixed, protected):
        with w.revised(), w.fixture(ob.SELF, 0, edge=False, role=False) as x:
            test(x)


if __name__ == "__main__":
    run()
