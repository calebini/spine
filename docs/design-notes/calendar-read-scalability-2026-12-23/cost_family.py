"""SPINE-112 household acceptance discriminator. Offline synthetic WAL files only.

Run via cost_gate.run("family"). Real v1 test HTTP and pager, experimental
v2 queries and fixture projections. Not an implementation or cost certificate.
"""

import io
import tempfile
import time
from collections import Counter
from contextlib import closing, contextmanager, redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import patch

import cost_endpoint as endpoint
import cost_read_envelope as env
import measurement
import plans
from cost_generation import co, el, fence, ob, r, reuse, work
from cost_read_envelope import gen

from tests.test_application_calendar_read import civil, instant

w, shape = co.w, co.shape
HOME, FAMILY, TEAM = (("subject_group", name) for name in ("group", "family", "team"))
OUTSIDE = ("subject", "visitor")
START = date(2027, 2, 1)
A = (START.toordinal() - 1) * w.DAY
B = A + 28 * w.DAY
TARGETS = ("other", "child1", "child2")


def roster(x):
    # owner = Alex, other = Sam. Exactly one owner per group.
    teams = {
        "group": ("owner", "other", "child1", "child2"),
        "family": ("grand", "owner", "other", *(f"cousin{i}" for i in range(5))),
        "team": ("coach", "owner", "child1", "player", *(f"player{i}" for i in range(14))),
    }
    with x.db:
        x.db.executemany(
            "INSERT INTO subjects VALUES(?,'person',?,'active',?,?)",
            [(s, s, ob.AT, ob.AT) for s in sorted(set().union(*teams.values(), {"visitor"}) - {"owner", "other"})],
        )
        x.db.executemany("INSERT INTO subject_groups VALUES(?,?,'active',?,?)", [(g, g, ob.AT, ob.AT) for g in teams])
    x.provision(operators=[dict(operation="create", subject_id="player", display_name="player", activation_basis="trusted_local_approval")])
    x.accounts.update(dict(x.db.execute("SELECT subject_id,account_id FROM account_subject_bindings")))
    x.provision(
        memberships=[
            dict(
                operation="create",
                group_id=g,
                subject_id=s,
                role="owner" if i == 0 else "admin" if i == 1 and g != "team" else "member",
                starts_at_utc=ob.AT,
            )
            for g, people in teams.items()
            for i, s in enumerate(people)
        ]
    )
    assert dict(x.db.execute("SELECT group_id,count(*) FROM subject_memberships GROUP BY group_id")) == {
        "group": 4,
        "family": 8,
        "team": 18,
    }


def adopt(x, ids, key):
    for i in range(0, len(ids), 40):
        x.provision(
            item_adoptions=[
                dict(operation="create", item_id=item, expected_item_version="1", owner_scope=w.scope(key)) for item in ids[i : i + 40]
            ]
        )


def weekly(x, n, key):
    req = x.event(f"weekly-{n}")
    body = req["request"]
    body["item"]["title"] = f"session-{n}"
    if n == 0:
        body["item"]["primary_location"] = dict(mode="create", label="Rink", kind="place", provider_ref="PRIVATE_PROVIDER")
    day = f"2027-02-{n + 1:02}"
    seed = day + "T10:00:00"
    body["scheduled_time"].update(
        timezone="Etc/UTC",
        local_date=day,
        local_time=seed[11:],
        recurrence={
            "rules": [
                dict(
                    frequency="WEEKLY",
                    interval="1",
                    seed=seed,
                    start_bound=seed,
                    by_weekday=[("MO", "TU", "WE", "TH", "FR", "SA")[n]],
                    end_condition=dict(kind="count", count="4"),
                )
            ]
        },
    )
    body["materialization"] = {"mode": "none"}
    # Keep the existing valid synthetic schedule template; no materialization or worker.
    result = shape.handle("schedule.create", body, x.ctx)
    item = x.ok(result)["item_id"]
    adopt(x, [item], key)
    shape.post(x, item, key=key)
    return item


def singleton(x, n, task, peak=False):
    key = (HOME, FAMILY, w.SELF, TEAM)[n % 4] if not peak else HOME if task else TEAM
    label = f"{'extra' if peak else 'base'}-{'task' if task else 'game'}-{n}"
    day = 20 + n if peak else 2 * n + 1
    stamp = f"2027-02-{day:02}T12:00:00Z"
    lo = A + (day - 1) * w.DAY + 43200
    if task:
        more = {"defer_until_anchor": instant("2027-01-31T12:00:00Z")} if not peak and n == 0 else {}
        item = x.create(label, "task", due_anchor=instant(stamp), **more)
    elif n == 0 and not peak:
        item = x.appointment(label, instant("2027-01-31T22:00:00Z"), instant(stamp))
    elif not peak and n in (1, 4):
        item = x.appointment(label, civil(stamp[:10], zone="Etc/UTC"))
    else:
        if not peak and n == 9:
            key = OUTSIDE
        item = x.appointment(label, instant(stamp))
    adopt(x, [item], key)
    if not task and not peak and n in (1, 4):
        shape.post(x, item, "stable", key, "civil", lo // w.DAY, lo // w.DAY + 1)
    else:
        shape.post(x, item, "stable", key, "utc", A - 7200 if not task and n == 0 and not peak else lo, lo)
    return item


def seed(x):
    roster(x)
    series = [weekly(x, i, key) for i, key in enumerate((TEAM, HOME, HOME, HOME, HOME, HOME))]
    games = [singleton(x, i, False) for i in range(10)]
    tasks = [singleton(x, i, True) for i in range(10)]
    x.ids = series + games + tasks
    x.clock = ob.BEFORE
    x.calendar.now = lambda: x.clock
    with x.db:
        x.db.executemany(
            "INSERT INTO item_subject_roles VALUES(?,?,1,?,?,'active',?)",
            [
                (f"person-{i}", item, s, role, ob.AT)
                for i, (item, s, role) in enumerate(
                    zip([tasks[0], series[0], series[1]], TARGETS, ["assignee", "participant", "participant"], strict=True)
                )
            ],
        )
    w.bare(x, tasks[0], series[0], "pickup")
    # Both summaries are team-owned. No second G entry for these.
    cc = endpoint.cc
    for kind in ("project", "collection"):
        with x.db:
            x.db.execute("INSERT INTO coordination_items VALUES(?,?,1,'active',?,?,NULL)", (kind, kind, ob.AT, ob.AT))
            cc._insert_item_version(
                x.db,
                producer="item_create",
                item_id=kind,
                version=1,
                title=kind,
                summary=None,
                source_ref=None,
                created_at_utc=ob.AT,
                created_by_subject_id="owner",
            )
            cc.insert_snapshot(x.db, kind, 1, [])
        adopt(x, [kind], TEAM)
        with x.db:
            x.db.execute("INSERT INTO calendar_item VALUES(?,1,?,?,1,'excluded','excluded','',NULL,NULL,NULL)", (kind, *TEAM))
        w.bare(x, games[3], kind, kind + "-link")
    ob.ib.install(x)
    with ob.tx(x.db):
        ob.batch(x.db, [("direct", games[9], ob.SELF, ob.AT, None, "read"), ("via-home", games[9], HOME, ob.AT, None, "read")])
    x.games, x.tasks = games, tasks
    x.hidden = [x.appointment(f"private-{i}", instant("2027-02-13T21:00:00Z")) for i in range(48)]
    adopt(x, x.hidden, OUTSIDE)
    for item in x.hidden:
        shape.post(x, item, "stable", OUTSIDE, "utc", A + 12 * w.DAY + 75600, A + 12 * w.DAY + 75600)
    return games, tasks


def history(x, first, last):
    # Real facts for each old event; batch only fixture ownership/projection creation.
    parts = {}
    for i in range(first, last):
        m = 2027 * 12 + 1 - 1 - i // 20
        day = date(m // 12, m % 12 + 1, i % 20 + 1)
        key = (HOME, FAMILY, w.SELF, TEAM)[i % 4]
        pin = key in (HOME, FAMILY)
        all_day = pin and i % 8 < 4
        clock = "12:00:00"
        fact = (
            civil(str(day), zone="Etc/UTC")
            if all_day
            else dict(civil(str(day), "local_instant", "Etc/UTC"), local_time=clock)
            if pin
            else instant(f"{day}T{clock}Z")
        )
        item = x.appointment(f"past-{i}", fact)
        lo = day.toordinal() - 1
        if not all_day:
            lo = lo * w.DAY + 43200
        parts.setdefault(key, []).append((item, all_day, lo))
    k, raw = shape.pin()
    for key, rows in parts.items():
        adopt(x, [i for i, *_ in rows], key)
        pin = key in (HOME, FAMILY)
        with x.db:
            x.db.executemany(
                "INSERT INTO calendar_item VALUES(?,1,?,?,1,'live','stable',?,?,?,?)",
                [(i, *key, k if pin else "", "civil" if civil_day else "utc", lo, lo + int(civil_day)) for i, civil_day, lo in rows],
            )
            if pin:
                assert (
                    x.db.execute(
                        "UPDATE calendar_zone_set SET uses=uses+? WHERE owner_kind=? AND owner_id=? AND pin_key=?", (len(rows), *key, k)
                    ).rowcount
                    == 1
                )


def mixed_layout(x, *, mixed):
    # As in cost_seam_envelope, retain fixture projections, not the point-only writer.
    assert mixed
    require = el.df.require
    with (
        ob.tx(x.db),
        patch.object(el.g, "install", el.rebuild),
        patch.object(el.df, "require", lambda role: require(role).replace("df_writer_v1", el.FN)),
    ):
        x.db.execute(r.DDL)
        for sql in co.EXPIRY_DDL.rstrip(";").split(";"):
            x.db.execute(sql)
        el.df.install(x.db, existing=True, project=False)


def mixed_check(db):
    # Check keys/edges/pin counts here, independently check placement against
    # expected entries outside the meter. Not general mixed projection recovery.
    assert not db.execute("""SELECT 1 FROM coordination_items i
        LEFT JOIN calendar_item c USING(item_id) LEFT JOIN item_access_owners a USING(item_id)
        WHERE c.item_version IS NOT i.current_version OR c.owner_kind IS NOT a.owner_kind
        OR c.owner_id IS NOT coalesce(a.owner_subject_id,a.owner_group_id)
        OR c.owner_revision IS NOT a.current_revision LIMIT 1""").fetchone()
    assert dict(db.execute("SELECT owner_id,uses FROM calendar_zone_set")) == dict(
        db.execute("SELECT owner_id,count(*) FROM calendar_item WHERE pin_key!='' GROUP BY owner_id")
    )
    assert (
        db.execute("SELECT count(*) FROM calendar_neighbor").fetchone()[0]
        == 2
        * db.execute(
            """SELECT count(*) FROM coordination_item_relations WHERE relation_status='active'
           AND (metadata_json IS NULL OR metadata_json='{}')"""
        ).fetchone()[0]
    )
    return not db.execute("PRAGMA foreign_key_check").fetchone()


def perturb(x, fan, links):
    # One future witness at T vs all four missing person/group pairs at T.
    # No duplicate pair or excess roster. No live edits; isolated counterfactuals.
    pairs = [("team", "other"), ("family", "child1"), ("team", "child2"), ("family", "child2")]
    with ob.tx(x.db):
        rows = [(f"pending-{i}", g, s, ob.T) for i, (g, s) in enumerate(pairs[:fan])]
        x.db.executemany("INSERT INTO subject_memberships VALUES(?,?,?,'member','active',?,NULL,1)", rows)
        ob.member_heads(x.db, [v[0] for v in rows])
    if links:
        for i, item in enumerate(x.hidden):
            w.bare(x, x.ids[i % 6], item, "private-" + str(i))
            x.connect(x.ids[6 + i % 6], x.tasks[i // 6], "depends_on", relation_id="opaque-" + str(i))
        with x.db:
            x.db.execute("""UPDATE coordination_item_relations SET metadata_json='{"opaque":true}' WHERE relation_id LIKE 'opaque-%'""")


@contextmanager
def adapters(x):
    schemas = endpoint.context_schemas(x)
    query = measurement.Meter.query
    release = w.release
    body = x.body

    def queries(b, db, name, tuples, limit=1001):
        rows = query(b, db, name, tuples, limit)
        if name == "directory":
            b.charge_proof(len(rows))
            b.zone_rows = [tuple(row[:5]) for row in rows]
        if name == "summary":
            summaries = []
            for row in rows:
                info = dict(row)
                assert info.pop("event_status") is None and info.pop("task_status") is None
                assert info["item_type"] in ("project", "collection")
                summaries.append(dict(info, detail_status=None))
            return summaries
        return rows

    def check(s, result):
        release(s, result)
        b = s.budget
        for kind, who, lane, k, raw in b.zone_rows:
            rows = s.db.execute(
                """SELECT CAST(pins AS TEXT) FROM calendar_zone_set
                WHERE owner_kind=? AND owner_id=? AND lane=? AND pin_key=?""",
                (kind, who, lane, k),
            ).fetchall()
            b.charge_proof(1)
            assert [v[0] for v in rows] == [raw] and (k, raw.encode()) == shape.pin()

    def dates(**kw):
        kw.update(start_date="2027-02-01", end_date_exclusive="2027-03-01")
        return body(**kw)

    def discover(s, b, editable):
        b.fallback = False
        return shape.discover(s, b, editable)

    with (
        patch.object(x, "body", dates),
        patch.object(x, "schemas", schemas),
        patch.object(x.calendar.pager, "schemas", schemas),
        patch.object(x.calendar.contracts, "schemas", schemas),
        patch.object(w, "discover", discover),
        patch.object(w, "release", check),
        patch.object(shape, "A", A),
        patch.object(shape, "B", B),
        patch.object(measurement, "singleton_seed", shape.seed),
        patch.object(measurement.Meter, "query", queries),
        patch.dict(plans.SQL, directory=("k,o,l", shape.SELECT), summary=(endpoint.cc.COLUMNS, endpoint.cc.STRICT)),
        ob.ib.indexed(),
        env.algorithm("point"),
        patch.object(work, "shared", reuse.once),
        work.adapters(),
        patch.object(work.setup_native, "pin", shape.location_pin),
        fence.cookie(),
        patch.object(measurement, "reserve", co.trial.old.linkcost),
    ):
        yield


def request(x, root, ticket, ask, account, limit, token=None, *, expect=("ok", "capacity_exceeded"), between=None, examine=None):
    events = []
    before = time.monotonic()

    def gap():
        ask(b"r", b"n")
        if between:
            between()

    with gen.lock(root, gen.SH):
        path = gen.admit(root, ticket)
        pager = x.calendar.pager
        save = pager.pager._remember

        def remember(_self, *args, **kw):
            assert events[-1] == "closed"
            return save(*args, **kw)

        factory = gen.factory(root, ticket, ask, events, before, "sweep")
        post = x.post
        witness = measurement.Meter.witness

        def capture(b, kind, *facts):
            if kind == "directory":
                b.count["d02"] = facts
            return witness(b, kind, *facts)

        def send(body):
            return post(body, headers=x.headers(account))

        with (
            patch.object(x, "path", path),
            patch.object(pager, "config", gen.replace(pager.config, database=path)),
            patch.object(type(pager.pager), "_remember", remember),
            patch.object(x, "post", send),
            patch.object(measurement.Meter, "witness", capture),
            patch.object(co.trial.setup, "Reader", factory),
            co.trial.setup.candidate(x, x.api, path) as handles,
        ):
            page, b = w.request(x, "family", "all", limit=limit, cursor=token, race=gap, expected=expect)
        (db,) = handles
        assert db.done and events[-1] == "closed" and sum(v[3] for v in db.log) == sum(b.steps.values()) + db.tail
        core = gen.costs(db)
        opt = [sum(r.upper(v) for v in db.log if v[0] == phase and v[1] == "optional") for phase in (1, 2)]
        assert max(opt) <= 12500
        if examine:
            examine(b, db.log)
        a = b.passes[0]
        pairs = [v for v in db.log if v[8] in (r.LIVE, r.NEXT)]
        assert not any(v[6] for v in pairs)
        b.result = (
            b.proof_rows,
            b.candidates,
            a["probes"],
            *(v[0] for v in core),
            sum(v[0] for v in core),
            *opt,
            a["reserved"],
            a["directory_hits"],
            a["directory_pairs"],
            sum(v[4] for v in pairs),
            sum(v[2] for v in db.log),
            db.tail,
        )
        return page, b


def oracle(x, account):
    # Independent calendar for this exact fixture, not a second recurrence engine.
    db = x.db
    scopes = {HOME, FAMILY, TEAM, w.SELF} if account == "owner" else {HOME, FAMILY} if account == "other" else {TEAM}
    targets = {"owner": TARGETS, "other": ("other", "child2"), "player": ("child1",)}[account]
    rights = ob.oracle(db, x.clock, subject=account, targets=tuple(s for s in targets if s != account))
    assert set(rights["groups"]) == {g for k, g in scopes if k == "subject_group"}
    expected = {
        i
        for i, k, o in db.execute("SELECT item_id,owner_kind,coalesce(owner_subject_id,owner_group_id) FROM item_access_owners")
        if (k, o) in scopes and i in x.ids
    }
    if HOME in scopes:
        expected.add(x.games[9])
    directory = work.PeopleDirectory(db, work.OracleBudget(), observed_at_utc=x.clock, subject=account)
    labels = {who: directory.label(who) for who in targets}
    return rights, (directory.proof(), directory.metadata, sorted(directory.transitions)), labels, expected


def verify(x, account, truth, rows, edges, summaries, *, links=True, extra_edges=()):
    rights, d02, labels, ids = truth
    series = x.ids[:6]
    assert Counter(entry["item_id"] for entry in rows) == Counter({i: 4 if i in series else 1 for i in ids})
    for n, item in enumerate(series):
        if item in ids:
            placements = [row["placement"] for row in rows if row["item_id"] == item]
            assert [v["view_local_date"] for v in placements] == [f"2027-02-{n + 1 + w * 7:02}" for w in range(4)]
            assert len({v["occurrence"]["occurrence_id"] for v in placements}) == 4
    if account == "owner":
        assert len(rows) == len(x.ids) + 18 and len(rights["grants"]) == 2
        assert rights["deadline"] == (ob.T if x.clock < ob.T else None)
    if links:
        assert edges == set(extra_edges) | ({"project-link", "collection-link"} if TEAM[1] in rights["groups"] else set()) | (
            {"pickup"} if x.tasks[0] in ids and series[0] in ids else set()
        )
        assert summaries == ({"project", "collection"} if TEAM[1] in rights["groups"] else set())
    else:
        assert not edges and not summaries
    roles = {x.tasks[0]: "other", series[0]: "child1", series[1]: "child2"}
    for row in rows:
        i = row["item_id"]
        sections = row["sections"]
        for name in ("linked_items", "primary_location", "people"):
            if name == "linked_items" and not links:
                assert sections[name] == dict(
                    availability="unavailable", coverage="incomplete", scope="authorized_only", reason_code="context_unavailable"
                )
                continue
            assert sections[name]["availability"] == "available" and sections[name]["coverage"] == "complete", (account, name)
        value = sections["people"]["value"]
        if row["item_type"] == "task":
            assert value["responsibility_state"] == ("assigned" if i == x.tasks[0] else "unassigned")
        if i == x.tasks[0]:
            assert not row["placement"]["actionable"]
        if i in roles:
            assert value["projection"]["subjects"] == [dict(label=labels[roles[i]], subject_id=roles[i])]
        if i == series[0]:
            assert sections["primary_location"]["value"]["label"] == "Rink"
        assert "PRIVATE_PROVIDER" not in str(row)


def pages(x, root, ticket, ask, account, cache):
    truth = oracle(x, account)
    rights, d02, _, ids = truth
    rows = []
    edges = set()
    summaries = set()
    token = None
    observations = []
    while True:
        capture = io.StringIO()
        try:
            with redirect_stdout(capture):
                page, b = request(x, root, ticket, ask, account, 24, token)
        except Exception:
            print(capture.getvalue())
            raise
        if not page:
            print("REFUSAL", account, b.result)
            raise AssertionError("unexpected household refusal")
        a, z = b.passes
        assert b.candidates == len(ids)
        assert not page["unplaced_items"]
        assert [p["rights"] for p in (a, z)] == [rights, rights]
        assert [p["d02"] for p in (a, z)] == [d02, d02], (
            account,
            [idx for idx in range(3) if a["d02"][idx] != d02[idx]],
            a["d02"][1:],
            d02[1:],
        )
        if account == "owner":
            assert b.proof_rows == 2 * (len(ids) + 18) and a["probes"] == len(ids) * 10
            assert all(p["directory_pairs"] == 9 and p["directory_hits"] == 5 for p in (a, z))
        assert not any(i in str(page) for i in x.hidden)
        token = page["next_cursor"]
        if token:
            info = x.calendar.pager.codec.decode(token)
            assert info["authorization_valid_until_utc"] == rights["deadline"]
        assert len(page["entries"]) <= 24 and len(rows) < 50
        # Page content and exact scope, excluding per-ledger hashes and cursor bytes.
        public = (page["entries"], page["link_map"], page["coverage"], page["has_more"])
        count = tuple(
            a[k] for k in ("evaluate_rows", "start_rows", "cover_rows", "cover_n", "start_n", "directory_rows", "matches", "probes")
        )
        facts = (public, rights, d02, count, b.proof_rows)
        key = (account, len(ids), len(rows))
        assert cache.setdefault(key, facts) == facts, key
        rows.extend(page["entries"])
        edges.update(v["relation_id"] for v in page["link_map"]["relations"])
        summaries.update(v["item_type"] for v in page["link_map"]["endpoints"] if v["detail_status"] is None)
        observations.append(b.result)
        if not token:
            break
    verify(x, account, truth, rows, edges, summaries)
    print("READ", account, len(rows), len(observations), *observations[0], "nextCore", *[v[5] for v in observations[1:]], flush=True)
    assert all(v == observations[0] for v in observations)
    return len(observations)


def world(x, ref, fan, links, refresh, cache, accounts=("owner",), *, visit=pages):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d).resolve()
        source = root / "source"
        original = x.db
        with closing(gen.ledger_sqlite.connect(source)) as db, patch.object(x, "db", db):
            original.backup(db)
            perturb(x, fan, links)
            with (
                patch.object(co, "build", mixed_layout),
                patch.object(el.df.pg, "verify", mixed_check),
                co.managed(x, ref, mixed=True),
                adapters(x),
                gen.contender(root) as ask,
            ):
                ticket = gen.publish(root, x, ref, "a", refresh=refresh)
                print("WORLD", len(x.ids), x.size, fan, links, refresh, ob.epoch(x))
                return sum(visit(x, root, ticket, ask, account, cache) for account in accounts)


@contextmanager
def peak_copy(x):
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "peak"
        with closing(gen.ledger_sqlite.connect(path)) as empty:
            x.db.backup(empty)
        # Open the populated fixture normally so all writer hooks are installed.
        with closing(gen.ledger_sqlite.connect(path)) as db:
            ctx = gen.replace(x.ctx, ledger=db, ledger_path=str(path))
            with patch.object(x, "ctx", ctx), patch.object(x, "db", db), patch.object(x, "ids", list(x.ids)):
                x.ids.extend(singleton(x, i, t, True) for i in range(2) for t in (True, False))
                yield


def run():
    import family_writer

    family_writer.run()
    cache = {}
    total = 0
    with el.layout():
        ref = co.reference()
        env.lab.inventory(ref)
        with w.revised(), w.fixture(ob.SELF, 0, edge=False, role=False) as x:
            seed(x)
            co.start(x)
            print("WORLD roots past futurePairs private+opaque refreshed epoch")
            print(
                "READ actor entries pages proofs candidates probes coreA coreR total optA optR "
                "linkReserve hits pairs pairVM prep tail nextCore..."
            )
            for n in (0, 1200, 2400):
                history(x, x.size, n)
                x.size = n
                accounts = ("owner", "other", "player") if n == 2400 else ("owner",)
                fresh = not x.api.stat4
                total += world(x, ref, 1, False, fresh, cache, accounts)
                # Add peak items to a fork of the *fixture* only.
                with peak_copy(x):
                    total += world(x, ref, 1, False, fresh, cache, accounts)
                    if n == 2400:
                        for fan, links in ((4, False), (1, True), (4, True)):
                            total += world(x, ref, fan, links, fresh, cache)
                        if fresh:
                            total += world(x, ref, 4, True, False, cache)
    print("HOUSEHOLD PASS", total, "pages; refreshed controls:", fresh)
