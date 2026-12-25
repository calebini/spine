"""Dec 24 SPINE-112 cost experiment. Only synthetic UTC singletons in temp ledgers.

Substitute the draft reads inside the old test pager, not a v2 endpoint or codec.
No ledger path, server, live data, migrations, generic writers or persistent cache.
"""

import argparse
import hashlib
import re
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import catalog
import measurement
import read_window as old
from catalog import AT, DAY, GROUP, PRIVATE, SELF, A, B, fixture, grow, scope
from grant_window import EXPIRY_DDL, START_DDL
from owned_neighbors import bare, projection
from probe import inspect

from spine.ledger import preflight
from spine.web import calendar_pages, calendar_read, calendar_sections
from spine.web.calendar_evidence import load_evidence
from spine.web.calendar_people import load_people
from spine.web.read_context import OptionalReadUnavailable
from spine.web.read_contracts import read_error


def schema(db):
    spec = Path(__file__).resolve().parents[3] / "specs/application-calendar-storage.md"
    blocks = re.findall(r"```sql\n(.*?)\n```", spec.read_text(), re.S)
    assert len(blocks) == 3 and "calendar_owner_stamp" not in "".join(blocks)
    with db:
        for block in blocks:
            for ddl in block.strip().rstrip(";").split(";"):
                db.execute(ddl)
        db.execute("INSERT INTO calendar_projection VALUES(1,1,?)", ("a" * 32,))


def adopt(x, ids, key):
    for i in range(0, len(ids), 40):
        x.provision(
            item_adoptions=[
                dict(operation="create", item_id=item, expected_item_version="1", owner_scope=scope(key)) for item in ids[i : i + 40]
            ]
        )
    with x.db:
        x.db.executemany(
            "INSERT INTO calendar_item VALUES(?,1,?,?,1,'live','stable','','utc',?,?)",
            [(item, *key, x.lo[item], x.lo[item]) for item in ids],
        )


def install(x, *, split=False):
    # The second pair of indexes is experimental, only in the ordered-start control.
    with x.db:
        for ddl in (EXPIRY_DDL + (START_DDL if split else "")).rstrip(";").split(";"):
            x.db.execute(ddl)
    names = {obj.name for obj in old.BASE}
    extra = [
        preflight.SchemaObjectExpectation(kind, name, hashlib.sha256(sql.encode()).hexdigest())
        for kind, name, sql in x.db.execute("SELECT type,name,sql FROM sqlite_schema WHERE sql IS NOT NULL")
        if name not in names and name.startswith(("calendar_", "pilot_grants_", "pilot_start_"))
    ]
    assert len(extra) == 13 + 2 * split
    x.expected = tuple(sorted((*old.BASE, *extra), key=lambda o: (o.object_type, o.name)))
    x.split = split


def authority(s):
    p, b = s.permissions, s.budget
    b.keys = [("subject", p.subject)] + [("subject_group", g) for g in sorted(p.groups)]
    b.charge_proof(len(b.keys))
    fmt, incarnation, b.watermark = projection(s.db)
    assert fmt == 1
    b.witness("layout", incarnation)
    b.shared = old.measure_grants(s, b.keys)
    p.discovery = p.core_discovery = True


def discover(s, b, editable):
    # No owner generation table or owner inventory validation.
    assert len(b.passes) == 1
    authority(s)
    lanes = [(*key, "live") for key in b.keys]
    assert not b.query(s.db, "directory", lanes)
    parts = [(*lane, "", "utc") for lane in lanes]
    ids = set(b.shared)
    for name, keys in [
        ("evaluate", lanes),
        ("start", [(*part, A, b.stop) for part in parts]),
        ("cover", [(*part, level, A >> level) for part in parts for level in range(39)]),
    ]:
        left = min(1000, 100 - b.proof_rows) - len(ids)
        if left < 0:
            raise read_error("capacity_exceeded")
        rows = b.query(s.db, name, keys, left + 1)
        if len(rows) > left:
            raise read_error("capacity_exceeded")
        ids.update(r[0] for r in rows)
    b.candidates = len(ids)
    b.charge_proof(len(ids))
    checked = b.query(s.db, "check", [(i,) for i in sorted(ids)])
    assert len(checked) == len(ids)
    b.owners = {}
    for r in checked:
        item, kind, owner, rev = r[:4]
        assert (kind, owner) in b.keys or b.shared[item] == (kind, owner, rev)
        assert tuple(r[5:8]) == (kind, owner, rev) and r[4] == r[14]
        assert tuple(r[8:12]) == ("live", "stable", "", "utc")
        assert item in b.shared or A <= r[12] < b.stop
        b.owners[item] = kind, owner, rev
        s.permissions.touch("item", item, "read")
        s.permissions.checked.add(("item", item, "read"))
    s.permissions.discovered = tuple(sorted(ids))
    return s.permissions.discovered


def disclosed_owners(s, ids):
    b = s.budget
    # Charge all distinct extra canonical owner probes, even if they were
    # consulted only to compute a future transition. Never infer free work.
    extra = b.examined.keys() - b.owners.keys()
    b.charge_proof(len(extra))
    b.count["extra_owners"] = len(extra)
    b.witness("authorization", {i: b.owners[i] for i in ids})


def release(s, result):
    """Exact-ID checks for these owned UTC points only, not a general verifier."""
    b, db = s.budget, s.db
    authority(s)
    entries = {row["item_id"]: row for row in result.entries}
    endpoints = {row["item_id"]: row for row in result.link_map["endpoints"]}
    ids = sorted(entries.keys() | endpoints.keys())
    b.owners = {}
    b.charge_proof(len(ids))
    roots = {}
    if ids:
        marks = ",".join("?" for _ in ids)
        rows = db.execute(
            f"""SELECT a.item_id,a.owner_kind,coalesce(a.owner_subject_id,a.owner_group_id),a.current_revision,
                       i.item_type,i.current_version,i.status
                FROM item_access_owners a INDEXED BY sqlite_autoindex_item_access_owners_1
                CROSS JOIN coordination_items i INDEXED BY sqlite_autoindex_coordination_items_1
                WHERE a.item_id IN ({marks}) AND i.item_id=a.item_id""",
            ids,
        )
        for item, k, o, rev, kind, version, status in rows:
            if (k, o) not in b.keys and b.shared.get(item) != (k, o, rev):
                raise read_error("access_changed")
            if status != "active" or kind != (entries.get(item) or endpoints[item])["item_type"]:
                raise read_error("access_changed")
            b.owners[item] = (k, o, rev)
            s.permissions.touch("item", item, "read")
            roots[item] = dict(item_id=item, item_type=kind, current_version=str(version))
        if sorted(roots) != ids:
            raise read_error("access_changed")
    b.optional_stop = min(25000, b.steps["optional"] + 12500)
    try:
        with b.optional():
            for section in ("primary_location", "people"):
                selected = {i: roots[i] for i, row in entries.items() if row["sections"][section]["availability"] == "available"}
                if not selected:
                    continue
                # Reuse the exact D-02 association/label checks, not a calendar read.
                checked = load_people(s, selected) if section == "people" else load_evidence(s, selected, {section})[section]
                for i, value in checked.items():
                    if value is None:
                        raise read_error("access_changed")
                    check = value[0]
                    before = entries[i]["sections"][section]["value"]
                    if section == "people":
                        # Only the version wrapper may change. Check the managed
                        # rows, independent labels and responsibility evidence.
                        check["projection"]["item_version"] = before["projection"]["item_version"]
                    if check != before:
                        raise read_error("access_changed")
            links = result.link_map["relations"]
            rows = b.query(db, "verify", [(r["relation_id"],) for r in links])
            actual = sorted(r[:5] for r in rows)
            expected = sorted(
                (r["relation_id"], r["source_item_id"], r["target_item_id"], r["relation_type"], r["relation_status"]) for r in links
            )
            if actual != expected:
                raise read_error("access_changed")
    except OptionalReadUnavailable:
        raise read_error("capacity_exceeded") from None
    disclosed_owners(s, ids)


@contextmanager
def revised():
    with old.revised(), patch.object(catalog, "install", schema), patch.object(catalog, "adopt", adopt):
        yield


MODES = {"basic": [], "links": ["linked_items"], "both": ["people", "linked_items"], "all": ["primary_location", "people", "linked_items"]}


def request(x, tag, mode="both", *, cap=16, race=None, expected="ok", limit=50, cursor=None, day=False, room=None):
    """Run the archived pager once; use its second snapshot only for the release probes."""
    body = x.body(start_date="2026-12-01", end_date_exclusive="2026-12-02" if day else "2027-01-01", include=MODES[mode], limit=str(limit))
    if cursor:
        body["request"]["cursor"] = cursor
    meters, buffered = [], []

    def factory(*args, **kwargs):
        b = measurement.Meter(*args, **kwargs)
        b.stop, b.passes, b.room = A + DAY if day else B, [], room
        meters.append(b)
        witness = b.witness

        def scoped(kind, *facts):
            # The pager already binds the full authorized logical digest separately.
            # Do not keep unrelated versions or content in the private authority proof.
            if kind in {"identity", "layout", "authorization", "membership", "grant", "managed_role", "directory", "primary_location"}:
                witness(kind, *facts)

        b.witness = scoped
        return b

    def phase(s, *args):
        b = s.budget
        assert s.db.in_transaction and not s.db.total_changes
        if not buffered:
            result = calendar_read.assemble_cores(s, *args)
            assert not result.unplaced_items  # UTC point fixtures only
            ids = {e["item_id"] for e in result.entries + result.link_map["endpoints"]}
            disclosed_owners(s, sorted(ids))
            buffered.append(result)
        else:
            assert len(b.passes) == 2
            release(s, buffered[0])
        # Return the original buffer to the v1 hash check, NOT a new assembly.
        # Canonical owners were already read and charged by the two exact plans.
        s.permissions.discovered = ()
        return buffered[0]

    before = x.db.total_changes, x.db.execute("PRAGMA data_version").fetchone()[0]
    with (
        old.trial(x, cap, False, 1),
        patch.object(calendar_pages, "CalendarBudget", factory),
        patch.object(calendar_pages, "assemble_cores", phase),
        patch.object(calendar_read, "_discover", discover),
        patch.object(calendar_read, "_recurring", measurement.singleton_seed),
        patch.object(calendar_sections, "load_links", measurement.neighbors),
        patch.object(x.calendar, "before_release", race),
    ):
        response = x.post(body)
    if not race:
        assert before == (x.db.total_changes, x.db.execute("PRAGMA data_version").fetchone()[0])
    (b,) = meters
    result = None
    outcome = "ok"
    if response.status_code == 200:
        result = x.success(response)["result"]
        assert len(b.passes) == 2 and len(buffered) == 1
        assert not any(b.passes[1][k] for k in ("candidates", "probes", "start_n", "cover_n", "evaluate_n"))
        assert b.proof_rows <= 100 and b.steps["core"] <= 75000
        assert all(p["optional"] <= 12500 for p in b.passes)
    else:
        outcome = response.get_json()["error"]["code"]
        x.failure(response, outcome)
    detail = b.reason or ("proof" if b.proof_rows > 100 else "vm" if b.steps["core"] > 75000 else outcome)
    print(
        tag,
        x.key[0],
        len(x.ids),
        x.size,
        mode,
        limit,
        detail,
        b.proof_rows,
        b.candidates,
        *("/".join(str(p[k]) for p in b.passes) for k in ("visits", "grant_sql", "manifest", "core", "optional", "probes", "matches")),
        b.steps["core"],
        b.steps["optional"],
        b.transition or "-",
        result["entries"][0]["sections"]["linked_items"]["availability"] if result and result["entries"] else "-",
        sep=",",
        flush=True,
    )
    assert outcome in (expected if isinstance(expected, tuple) else (expected,)), (tag, outcome, expected)
    return result, b


def month(key, n):
    with fixture(key, n) as x:
        install(x)
        expected = {}
        sizes = (n, 300, 500, 1000)
        if n == 30:
            sizes = (30, 40, 45, 46, 47, 48, 49, 50, 51, 100, 101, 300, 500, 1000)
        for size in sizes:
            grow(x, size)
            for stats in (False, True) if size == 1000 else (False,):
                if stats:
                    old.analyze(x)
                for mode in ("basic", "links", "both", "all"):
                    r, b = request(x, "stats" if stats else "plain", mode)
                    inspect(x, r, "both" if mode == "all" else mode, x.ids, ["edge"] if mode != "basic" else [])
                    assert expected.setdefault(mode, r) == r
                    k = 1 + (key == GROUP)
                    assert b.candidates == n and b.proof_rows == 2 * (n + k + (mode in ("both", "all")))
                    first, last = b.passes
                    if mode != "basic":
                        assert (first["probes"], first["matches"], last["verify_rows"]) == (2 * k * n, 2, 1)
                        assert first["link_vm"] <= first["reserved"] and first["prior"] + first["reserved"] < 12500
            if size == 1000:
                day, _ = request(x, "day", day=True)
                inspect(x, day, "both", x.ids[:1], ["edge"])
                assert len(day["link_map"]["endpoints"]) == 2
                for limit in (1, 10, 50, 100):
                    token, chain, hashes, edges = None, [], set(), set()
                    for _ in range(n):
                        p, _ = request(x, "page", limit=limit, cursor=token)
                        chain.extend(p["entries"])
                        hashes.add(p["source_snapshot_hash"])
                        edges.update(r["relation_id"] for r in p["link_map"]["relations"])
                        token = p["next_cursor"]
                        if token is None:
                            break
                    assert not token and len(hashes) == 1 and edges == {"edge"}
                    assert chain == expected["both"]["entries"]


def future(split):
    # All pairs keep the same access epoch, memberships, owners and earliest start.
    # B=8/16 are the prior stress controls, NOT a proposed ceiling.
    for roots, cap, counts in ((30, 8, (1, 8, 9)), (40, 16, (1, 5, 6, 7, 8, 9)), (44, 16, (1, 2)), (46, 16, (1, 2))):
        baseline = {}
        for n in counts:
            with fixture(GROUP, roots) as x:
                install(x, split=split)
                items = grow(x, roots + 9, PRIVATE)
                x.provision(
                    grants=[
                        old.grant(item, GROUP if i % 2 else SELF, old.START if i < n else "2026-08-01T00:00:00Z", None if i < n else AT)
                        for i, item in enumerate(items)
                    ]
                )
                epoch = x.db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0]
                assert baseline.setdefault("epoch", epoch) == epoch
                assert x.db.execute("SELECT min(starts_at_utc) FROM access_grants WHERE starts_at_utc>?", (AT,)).fetchone()[0] == old.START
                for stats in (False, True):
                    if stats:
                        old.analyze(x)
                    if split:
                        old.check_split(x.db)
                    for limit in (1, 100):
                        probes = min(n, 2) if split else n
                        cost = 2 * (roots + 3 + probes)
                        overflow = (not split and n > cap) or cost > 100
                        tag = f"{'split' if split else 'expiry'}-{n}-{'stats' if stats else 'plain'}"
                        r, b = request(x, tag, cap=cap, limit=limit, expected="capacity_exceeded" if overflow else "ok")
                        if not split and n > cap:
                            assert b.reason == "headers"
                        elif overflow:
                            assert b.proof_rows > 100 and b.transition == old.START
                        else:
                            assert b.proof_rows == cost and b.transition == old.START
                            assert all(p["visits"] == probes for p in b.passes)
                            facts = r["entries"], r["source_snapshot_hash"], r["link_map"], r["coverage"]
                            assert baseline.setdefault(limit, facts) == facts


def private_history(n, counts, pending=0):
    # Compare identical authority at each pressure level in the same file.
    # Clear fixture-only edge mutations between groups; never reuse an old cursor across epochs.
    with fixture(GROUP, n, edge=False) as x:
        install(x)
        others = grow(x, 1000, PRIVATE)
        for start in range(0, len(others), 40):
            x.provision(
                grants=[
                    old.grant(item, PRIVATE if i % 2 else GROUP, "2026-08-01T00:00:00Z", AT)
                    for i, item in enumerate(others[start : start + 40])
                ]
            )
        if pending:
            # At *fixed* authority and deadlines vary only the hidden links
            # and refresh planner stats. Do not equate separate epoch cases.
            for start in range(0, pending, 20):
                batch = []
                for i in range(start, min(pending, start + 20)):
                    group = f"deferred-{i}"
                    x.ok(
                        old.handle(
                            "subject_group.upsert",
                            dict(command_id=group, actor_subject_id="owner", group_id=group, display_name=group, updated_at_utc=AT),
                            x.ctx,
                        )
                    )
                    for subject, role, when in [("owner", "member", old.START), ("other", "owner", AT)]:
                        batch.append(dict(operation="create", group_id=group, subject_id=subject, role=role, starts_at_utc=when))
                x.provision(memberships=batch)
        keys = 2
        for count in counts:
            for i in range(keys, count):
                name = f"club-{i}"
                x.ok(
                    old.handle(
                        "subject_group.upsert",
                        dict(command_id=name, actor_subject_id="owner", group_id=name, display_name=name, updated_at_utc=AT),
                        x.ctx,
                    )
                )
                x.provision(memberships=[dict(operation="create", group_id=name, subject_id="owner", role="owner", starts_at_utc=AT)])
            keys = count
            epoch = x.db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0]
            prev, token = {}, None
            for variant in ["empty", "private", "mixed", "opaque"]:
                if variant == "private":
                    for i, item in enumerate(others):
                        bare(x, x.ids[0], item, f"out-{i}")
                        bare(x, item, x.ids[0], f"in-{i}", "depends_on")
                if variant == "opaque":
                    with x.db:
                        x.db.execute("DELETE FROM calendar_neighbor")
                        x.db.execute("DELETE FROM coordination_item_relations WHERE metadata_json IS NULL OR metadata_json='{}'")
                if variant == "mixed":
                    with x.db:
                        x.db.executemany(
                            "INSERT INTO coordination_item_relations VALUES(?,?,?,'part_of','active',?,'owner','{ }')",
                            [(f"opaque-{i}-{j}", s, t, AT) for i, s in enumerate(x.ids) for j, t in enumerate(x.ids) if s != t],
                        )
                old.analyze(x)
                assert epoch == x.db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0]
                tag = (f"pending{pending}-" if pending else "") + f"keys{count}-{variant}"
                outcomes = ("ok", "capacity_exceeded") if (count > 9 or pending) else "ok"
                r, b = request(x, tag, expected=outcomes)
                if r:
                    available = r["entries"][0]["sections"]["linked_items"]["availability"] == "available"
                    assert count > 9 or pending or available
                    inspect(x, r, "both", x.ids, [], available=available)
                    assert prev.setdefault("full", r) == r
                    assert all(p["visits"] == p["matches"] == 0 for p in b.passes)
                    assert b.proof_rows == 2 * (n + count + 1)
                else:
                    assert b.steps["core"] > 75000 or b.proof_rows > 100
                if variant == "empty" and r:
                    first, _ = request(x, tag + "-first", limit=1)
                    token = first["next_cursor"]
                if token:
                    page, _ = request(x, tag + "-next", limit=1, cursor=token, expected=outcomes)
                    if page:
                        assert page["entries"][0]["item_id"] == x.ids[1]
                        assert prev.setdefault("next", page["entries"]) == page["entries"]
                    assert bool(page) == bool(r)
            with x.db:
                x.db.execute("DELETE FROM calendar_neighbor")
                x.db.execute("DELETE FROM coordination_item_relations")


def pressure():
    with fixture(GROUP, 0, edge=False, role=False) as x:
        install(x)
        grow(x, 1000)
        r, b = request(x, "no-overlap")
        assert not r["entries"] and b.candidates == 0 and b.proof_rows == 4
    for n in (47, 48):
        with fixture(GROUP, n) as x:
            install(x)
            r, b = request(x, "core-limit", "basic")
            assert len(r["entries"]) == n and b.proof_rows == 2 * (2 + n)
            r, b = request(x, "context-limit", expected="ok" if n == 47 else "capacity_exceeded")
            assert b.proof_rows == (100 if n == 47 else 101) and bool(r) == (n == 47)
    with fixture(GROUP, 40) as x:
        install(x)
        outside, extra = grow(x, 42, PRIVATE)
        x.provision(
            grants=[
                old.grant(outside, SELF, end=old.START),
                old.grant(outside, GROUP, edit=True),
                old.grant(x.ids[0], SELF),
                old.grant(extra, GROUP, start="2026-09-11T00:00:00Z"),
            ]
        )
        for stats in (False, True):
            if stats:
                old.analyze(x)
            r, b = request(x, "overlap-stats" if stats else "overlap")
            inspect(x, r, "both", x.ids, ["edge"])
            assert b.transition == old.START and b.proof_rows == 96
            assert [p["extra_owners"] for p in b.passes] == [1, 2]
            assert [p["probes"] for p in b.passes] == [240, 0]

    def measured(x, tag, mode, duplicate):
        return request(x, tag, mode, expected=("ok", "capacity_exceeded"))

    with patch.object(old, "request", measured), patch.object(old, "install", install):
        old.memberships()


def races():
    import snapshot_location

    from spine.ledger import create_next_item_version

    def rename(item):
        create_next_item_version(
            x.db,
            item_id=item,
            target_version=1,
            created_at_utc=AT,
            created_by_subject_id="owner",
            supporting_command_id="rename-" + item,
            title="after",
        )
        with x.db:
            x.db.execute("UPDATE calendar_item SET item_version=2 WHERE item_id=?", (item,))

    def change(*statements):
        with x.db:
            for sql in statements:
                assert x.db.execute(sql).rowcount > 0

    with fixture(GROUP, 4) as x:
        install(x)
        (outside,) = grow(x, 5)
        first, _ = request(x, "rename-outside", limit=1, race=lambda: rename(outside))
        second, _ = request(x, "outside-next", limit=1, cursor=first["next_cursor"])
        assert second["entries"][0]["item_id"] == x.ids[1]
        # Page one is the same, but the last item in the logical result changes.
        page, _ = request(x, "rename-last", limit=1, race=lambda: rename(x.ids[-1]))
        assert page == first
        request(x, "last-next", limit=1, cursor=page["next_cursor"], expected="access_changed")
        page, _ = request(x, "visible-title", race=lambda: rename(x.ids[1]))
        assert [e["title"] for e in page["entries"]] == ["prep", "event-1", "event-2", "after"]
        fresh, _ = request(x, "title-after")
        assert fresh["entries"][1]["title"] == "after"
    with fixture(GROUP, 4) as x:
        install(x)
        request(
            x,
            "edge-hidden",
            day=True,
            expected="access_changed",
            race=lambda: change(
                "UPDATE coordination_item_relations SET metadata_json='{ }' WHERE relation_id='edge'", "DELETE FROM calendar_neighbor"
            ),
        )
        after, _ = request(x, "edge-after", day=True)
        assert not any(after["link_map"].values())
    for key in (SELF, GROUP):
        with fixture(key, 4) as x:
            install(x)
            r, _ = request(
                x,
                "label-edit",
                race=lambda: change("UPDATE subjects SET display_name='REPLACED' WHERE subject_id='other'"),
                expected="ok" if key == SELF else "access_changed",
            )
            if key == SELF:
                inspect(x, r, "both", x.ids, ["edge"])
                assert "REPLACED" not in str(r)
            request(
                x,
                "role-removed",
                expected="access_changed",
                race=lambda: change("DELETE FROM item_subject_roles WHERE item_subject_role_id='role'"),
            )
    with fixture(GROUP, 4) as x:
        install(x)
        page, _ = request(x, "before-epoch", limit=1)
        request(x, "epoch", expected="access_changed", race=lambda: change("UPDATE ledger_access_state SET access_epoch=access_epoch+1"))
        request(x, "epoch-next", expected="access_changed", limit=1, cursor=page["next_cursor"])
    with fixture(GROUP, 4) as x:
        install(x)
        clock = [AT]
        x.calendar.now = lambda: clock[0]
        later = "2026-09-01T09:01:00Z"
        x.provision(grants=[old.grant(x.ids[0], SELF, end=later)])
        page, b = request(x, "timed", limit=1)
        assert b.transition == later
        request(x, "time-expiry", expected="access_changed", race=lambda: clock.__setitem__(0, later))
        request(x, "time-next", expected="access_changed", limit=1, cursor=page["next_cursor"])
    with fixture(GROUP, 4) as x:
        install(x)
        (old_event,) = grow(x, 5)
        first, _ = request(x, "before-move", limit=1)
        # Reuse an existing in-range instant. No change to authority or page one.
        anchor = x.db.execute("SELECT start_anchor_id FROM event_details WHERE item_id=?", (x.ids[-1],)).fetchone()[0]
        create_next_item_version(
            x.db,
            item_id=old_event,
            target_version=1,
            created_at_utc=AT,
            created_by_subject_id="owner",
            supporting_command_id="move-in",
            event_detail={"start_anchor_id": anchor},
        )
        with x.db:
            instant = x.lo[x.ids[-1]]
            x.db.execute("UPDATE calendar_item SET item_version=2, lo=?, hi=? WHERE item_id=?", (instant, instant, old_event))
        request(x, "move-in-next", limit=1, cursor=first["next_cursor"], expected="access_changed")
        moved, _ = request(x, "move-in-new")
        assert moved["entries"][:1] == first["entries"] and len(moved["entries"]) == 5
    with fixture(GROUP, 4, edge=False) as x:
        install(x)
        (outside,) = grow(x, 5, PRIVATE)
        x.provision(grants=[old.grant(outside, SELF)])
        bare(x, x.ids[0], outside, "extra")
        first, _ = request(x, "granted-endpoint")
        inspect(x, first, "both", x.ids, ["extra"])
        # Fault injection at fixed epoch isolates the release check on the off-range endpoint.
        request(x, "grant-lost", expected="access_changed", race=lambda: change("UPDATE access_grants SET status='revoked'"))
        fresh, _ = request(x, "grant-lost-new")
        inspect(x, fresh, "both", x.ids, [])
    snapshot_location.run(fixture, install, request)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    cases = ("personal", "group", "future", "private", "cold", "pressure", "races")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=(*cases, "all"))
    choice = parser.parse_args().case
    print(
        "case,scope,roots,items,mode,limit,outcome,proofs,candidates,visits,grant_ticks,manifest,"
        "core_phases,optional_phases,probes,matches,core,optional,next,first_links"
    )
    with revised():
        for case in cases if choice == "all" else (choice,):
            if case in ("personal", "group"):
                for roots in (30, 40):
                    month(SELF if case == "personal" else GROUP, roots)
            elif case == "future":
                future(False)
                future(True)
            elif case == "private":
                for roots in (40, 45):
                    private_history(roots, [2])
                private_history(30, [7, 8, 9, 12, 14, 16, 17, 18, 19])
            elif case == "cold":
                private_history(30, [9], 200)
            elif case == "pressure":
                pressure()
            else:
                races()
