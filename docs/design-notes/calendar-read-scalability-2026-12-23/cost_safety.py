"""SPINE-112: family writer safety on private synthetic WALs. No file arguments.

Real provisioning handlers and ledger transactions, injected candidate gates.
Amounts are fault cuts, not live budgets. Run with reader_api_bundle --gate safety.
"""

import hashlib
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from types import SimpleNamespace
from unittest.mock import patch

import cost_recovery_ready as recovery
import cost_write_envelope as meter
import family_writer as fw
import projection_gate as pg
from cost_recovery_envelope import current_item_operations
from durable_fence import Fault, ready
from family_writer import b, rg

# Fixed schema, not names from an incoming database. Keep the planner's full
# reference hashes. The roster, in contrast, needs only two columns.
REF = {
    "subjects": "subject_id subject_kind display_name status created_at_utc updated_at_utc",
    "subject_groups": "group_id display_name status created_at_utc updated_at_utc",
    "subject_memberships": "membership_id group_id subject_id role status starts_at_utc ends_at_utc current_revision",
    "command_receipts": (
        "command_receipt_id command_id command actor_subject_id action_timestamp_utc effect item_id "
        "target_version result_identity_facts_json semantic_facts_hash semantic_facts_json created_at_utc"
    ),
}


@contextmanager
def narrow(db, budget):
    """Single debit across this invocation, including repeated references.
    Charge variable text as encoded and integers as 8; SQLite page and
    application allocations are NOT measured by this payload witness.
    """
    base = db.execute
    prepaid = {}

    def charge(n):
        budget.used += n
        if budget.used > budget.limit:
            rg.refuse()

    def checked(sql, *args, **kw):
        q = " ".join(sql.split())
        if q == rg.ROSTER:
            assert db.in_transaction
            with closing(base(fw.WIDTH, *args, **kw)) as sizes:
                for i, (st, n, rt, m) in enumerate(sizes, 1):
                    if st != "text" or rt != "text" or not n or not m:
                        raise Fault("invalid projection")
                    if i > 100:
                        rg.refuse()
                    charge(n + m)
            budget.rosters += 1
            return base(fw.SLIM, *args, **kw)
        if q.startswith("SELECT * FROM ") and (table := q.split()[3]) in REF:
            assert db.in_transaction
            key = "command_id" if table == "command_receipts" else REF[table].split()[0]
            assert q.replace(" ", "") == f"SELECT*FROM{table}WHERE{key}=?"
            terms = [f"CASE typeof({c}) WHEN 'integer' THEN 8 WHEN 'null' THEN 0 ELSE octet_length({c}) END" for c in REF[table].split()]
            row = base("SELECT " + "+".join(terms) + f" FROM {table} WHERE {key}=?", *args, **kw).fetchone()
            if row:
                if table == "subject_memberships" and db._command_write:
                    mid = args[0][0]
                    # Locked normalization pays for the later DML helper's
                    # second read before mutation. No cross-command cache.
                    if mid in prepaid:
                        assert row[0] == prepaid.pop(mid)
                    else:
                        charge(2 * row[0])
                        prepaid[mid] = row[0]
                else:
                    charge(row[0])
            budget.reads += 1
        return base(sql, *args, **kw)

    with patch.object(db, "execute", checked):
        yield


@contextmanager
def routing(h):
    """Keep actual replay/authorization first. The single-status helper
    invokes reserve directly. Membership-only plans use the earlier
    classifier, except a batch consisting entirely of already adopted
    retained roles: no eligibility edits (still audit/receipt work).
    """
    db, reserve = h.db, h.reserve

    def changes(rows, credits):
        for gid, (status, _) in rows.items():
            if status is not None and db.execute(b.el.GROUP, (gid,)).fetchone()[0] != status:
                raise b.el.Blocked
        reserve(rows, credits)

    with fw.classify(SimpleNamespace(db=db)), patch.object(h, "reserve", changes):
        classify = rg.intents

        def direct(db, result, cid):
            plan = result["normalized_plan"]
            assert not any(plan[k] for k in b.p.ARRAYS if k != "memberships")
            if all(
                op["operation"] == "set"
                and db.execute(
                    """SELECT 1 FROM subject_memberships m JOIN adopted_access_groups a USING(group_id)
                   WHERE m.membership_id=? AND m.role=?""",
                    (op["membership_id"], op["role"]),
                ).fetchone()
                for op in plan["memberships"]
            ):
                return {}
            return classify(db, result, cid)

        with patch.object(rg, "intents", direct):
            yield


def whole(ref, stage, ended):
    with fw.trial(ref, ended, stage) as t, closing(sqlite3.connect(t.x.path, timeout=0)) as other:
        for table, names in REF.items():
            assert [r[1] for r in other.execute(f"PRAGMA table_info({table})")] == names.split()
        invoke = meter.invoke
        print("CONTEXT", stage, ended, "ended; 100 active including pending")

        def call(label, body, credits=9, limit=65536, **kw):
            budget = SimpleNamespace(used=0, reads=0, rosters=0, limit=limit)

            def injected(subject, db, h, body, credits):
                with narrow(db, budget), routing(h):
                    return invoke(subject, db, h, body, credits)

            with patch.object(meter, "invoke", injected):
                result, _, total, _, _ = meter.measure(t, other, ref[0], label, body, credits, **kw)
            print("LOGICAL", label, "refsFetched/rosters/charged", budget.reads, budget.rosters, budget.used)
            return result, budget, total

        swap = [b.create("new0"), b.revoke()]
        plan = b.request(t, swap)
        oracle = b.plan(t, *swap)
        result, debit, ticks = call("plan", plan, 15)
        assert result == oracle and debit.rosters == 1
        req = b.body(oracle, "swap")
        if ended:
            call("short-plan", plan, 15, debit.used - 1, expect=b.CAP)
            ref_size = sum(
                len(v.encode()) if isinstance(v, str) else 8 if v is not None else 0
                for v in t.r.execute("SELECT * FROM subject_memberships WHERE membership_id='fan0001'").fetchone()
            )
            call("short-locked", req, 15, debit.used + ref_size - 1, expect=b.CAP)
            call("status", None, expect="Blocked")
            call("over", b.request(t, [b.create("new0")]), expect=b.CAP)
            call("busy", req, 15, busy=4, expect="environment_failure")
            for phase in ("write", "publish", "seal"):
                call("stop-" + phase, req, 15, stop=phase, expect="environment_failure", spill=True)
            for label, ops in (
                ("adopt", [dict(operation="set", membership_id="legacy-owner", expected_revision="1", role="member")]),
                ("bulk", [fw.change("team"), fw.change("team", 1)]),
                ("mixed", [fw.change("house"), b.revoke()]),
            ):
                old = b.body(b.plan(t, *ops), label)
                _, charge, _ = call(label, b.request(t, ops), expect="Blocked")
                call(label + "-apply", old, expect="Blocked")
                if label == "mixed":
                    assert charge.rosters == 2
                    call("pooled", old, limit=charge.used - 1, expect=b.CAP)
        stale = b.body(b.plan(t, b.role(2, "admin")), "stale")
        # Lose the transport reply after the commit. Resolve by the same
        # semantic command, not by resubmitting a new plan or receipt ID.
        before = b.ob.epoch(t.x)
        _, debit2, ticks2 = call("swap", req, 15)
        assert b.ob.epoch(t.x) == before + 1 and len(b.roster(t.r)) == 100
        assert "new0" in b.roster(t.r) and "fan0001" not in b.roster(t.r)
        if ended:
            call("stale", stale, expect="access_changed")
            call("different", dict(stale, command_id="swap"), expect="command_id_unavailable")
            replay, charged, _ = call("lost-reply", req, 0)
            assert replay["replayed"] and not charged.rosters and charged.reads == 1
            assert charged.used > debit2.used
            call("apply-sized-replay", req, 0, debit2.used, expect=b.CAP)
            call("short-replay", req, 0, charged.used - 1, expect=b.CAP)
            assert b.ob.epoch(t.x) == before + 1 and call("resolve", req, 0, charged.used)[0]["replayed"]
            call("handoff", b.body(b.plan(t, b.role(0, "admin"), b.role(2, "owner")), "owner"), 15)
            assert b.roster(t.r)["fan0002"] == "owner"
            call("revoke", b.body(b.plan(t, b.revoke(3)), "remove"))
            assert "fan0003" not in b.roster(t.r)
            noops = [dict(fw.change(g), role="member") for g in ("house", "team")]
            epoch = b.ob.epoch(t.x)
            noop = b.body(b.plan(t, *noops), "retained")
            assert not call("retained", noop, 0)[0]["changed"]
            assert b.ob.epoch(t.x) == epoch and call("retained-replay", noop, 0)[0]["replayed"]
        return (debit.used, debit2.used), (ticks, ticks2)


def witness(db):
    extra = (
        "subjects",
        "access_grants",
        "access_grant_revisions",
        "access_grant_operations",
        "item_access_owners",
        "item_access_owner_revisions",
        "event_details",
        "temporal_anchors",
        "df_dirty",
        "fresh",
        "old_pair",
    )
    return recovery.snapshot(db), pg.signature(db), tuple(Counter(map(tuple, db.execute("SELECT * FROM " + name))) for name in extra)


def publication(t):
    db, peer = t.db, t.r
    item, other = t.x.extra[:2]
    req = dict(
        actor_subject_id="owner", command_id="edit", item_id=item, target_version="1", updated_at_utc=pg.AT, patch={"title": "household"}
    )

    def edit():
        return b.handle("event.update", req, t.ctx)

    before = witness(peer)

    def cut():
        assert not ready(db) and witness(peer) == before
        assert db.execute("SELECT item_version FROM calendar_item WHERE item_id=?", (item,)).fetchone()[0] == 2
        raise Fault("before seal")

    with patch.object(t.h, "after", cut), b.ew.writer.expect(Fault):
        edit()
    assert witness(peer) == before == witness(db)
    peer.execute("BEGIN")
    try:
        assert witness(peer) == before
        result = edit()
        assert result["ok"], result.get("error")
        assert witness(peer) == before and witness(db) != before
    finally:
        peer.rollback()
    assert witness(peer) == witness(db)
    before = witness(peer)
    assert edit()["ok"] and witness(peer) == before
    result = pg.command(
        t.x,
        "event.reschedule",
        command_id="span",
        item_id=item,
        target_version="2",
        rescheduled_at_utc=pg.AT,
        all_day=False,
        start_anchor=pg.instant("2027-01-05T12:00:00Z"),
        end_anchor=pg.instant("2027-01-05T13:00:00Z"),
    )
    assert result["ok"], result.get("error")
    before = witness(peer)

    def edge_cut():
        assert witness(peer) == before
        assert db.execute("SELECT count(*) FROM calendar_neighbor WHERE relation_id='test-edge'").fetchone()[0] == 2
        raise Fault("edge seal")

    # Exported standalone helper owns its transaction, not a composed
    # command (which would need a separate propagation consumer).
    with patch.object(t.h, "after", edge_cut), b.ew.writer.expect(Fault):
        pg.relation(db, item, other, "test-edge")
    assert witness(peer) == before == witness(db)
    pg.relation(db, item, other, "test-edge")
    assert peer.execute("SELECT count(*) FROM calendar_neighbor WHERE relation_id='test-edge'").fetchone()[0] == 2
    before = witness(peer)
    with closing(sqlite3.connect(t.x.path, timeout=0)) as raw:
        for stmt in (
            "DELETE FROM calendar_neighbor",
            "UPDATE coordination_items SET status=status",
            "UPDATE subject_memberships SET role=role",
            "DELETE FROM ob_slot",
        ):
            try:
                with raw:
                    raw.execute(stmt)
            except sqlite3.OperationalError as exc:
                assert "no such function: df_eligible_v2" in str(exc)
            else:
                raise AssertionError("unregistered writer accepted")
    assert witness(peer) == before
    print("PUBLISH event version+receipt and both edge directions: rollback, WAL peer visibility, replay; four raw writes denied")


def full(t):
    """Connection-local capacity fault at seal, NOT an OS disk simulation."""
    path = t.x.path
    proposal = b.body(b.plan(t, b.revoke()), "no-space")
    old = witness(t.r)
    with closing(b.ledger_sqlite.connect(path, busy_timeout_ms=0)) as db:
        page = db.execute("PRAGMA page_size").fetchone()[0]
        n = db.execute("PRAGMA page_count").fetchone()[0] + 64
        assert db.execute(f"PRAGMA max_page_count={n}").fetchone()[0] == n
        db.execute("PRAGMA cache_size=8")
        h = rg.Combined(db)
        fired = []

        def no_space():
            assert not ready(db) and witness(t.r) == old
            assert db.execute("SELECT 1 FROM command_receipts WHERE command_id='no-space'").fetchone()
            assert not db.execute("SELECT 1 FROM ob_slot WHERE kind='member' AND ref='fan0001'").fetchone()
            # Fault injection after receipt and postings, still inside
            # this transaction. Force more overflow pages than available.
            try:
                db.execute("UPDATE subjects SET display_name=hex(zeroblob(?)) WHERE subject_id='owner'", (n * page,))
            except sqlite3.DatabaseError as exc:
                fired.append(exc.sqlite_errorcode)
                raise
            raise AssertionError("page ceiling not exercised")

        h.after = no_space
        with routing(h):
            reply = meter.invoke(t, db, h, proposal, 9)
        assert not reply["ok"] and fired == [sqlite3.SQLITE_FULL], (reply.get("error"), fired)
        assert not db.in_transaction and not h.tickets
    assert witness(t.r) == old
    assert not t.r.execute("SELECT 1 FROM command_receipts WHERE command_id='no-space'").fetchone()
    with routing(t.h):
        assert b.apply(t, proposal)["changed"] and b.apply(t, proposal)["replayed"]
    print("SPACE SQLITE_FULL at seal, rollback confirmed on peer; same ID retry once then replay", reply["error"]["code"])


def truth(db):
    """Offline preconditions for these fixtures. Check canonical history,
    not just posting consistency. Not proof of authorized provenance.
    """
    recovery.canonical(db)
    current_item_operations(db)
    for heads, revisions, key in (
        ("subject_memberships", "subject_membership_revisions", "membership_id"),
        ("access_grants", "access_grant_revisions", "grant_id"),
        ("item_access_owners", "item_access_owner_revisions", "item_access_owner_id"),
    ):
        if db.execute(f"""SELECT 1 FROM {heads} h LEFT JOIN {revisions} r USING({key})
            GROUP BY h.{key} HAVING MIN(r.revision)!=1 OR MAX(r.revision)!=h.current_revision
            OR COUNT(r.revision)!=h.current_revision LIMIT 1""").fetchone():
            raise Fault("revision gap")
    columns = (
        "resource_kind resource_id resource_owner_revision grantee_kind grantee_subject_id "
        "grantee_group_id status starts_at_utc ends_at_utc created_by_command_id grantor_subject_id"
    )
    mismatch = " OR ".join(f"g.{c} IS NOT r.{c}" for c in columns.split())
    if db.execute(f"""SELECT 1 FROM access_grants g JOIN access_grant_revisions r
        ON (r.grant_id,r.revision)=(g.grant_id,g.current_revision) WHERE {mismatch} LIMIT 1""").fetchone():
        raise Fault("grant history mismatch")
    for item, version in db.execute("SELECT item_id,current_version FROM coordination_items"):
        pg.owner(db, item)
        got = db.execute("SELECT min(version),max(version),count(*) FROM coordination_item_versions WHERE item_id=?", (item,)).fetchone()
        if tuple(got) != (1, version, version):
            raise Fault("version gap")


def recover(t, ref):
    """Simulated exclusive withdrawal. No migration or external latch here."""
    db, peer = t.db, t.r
    with db.atomic_command(write=False):
        truth(db)
        b.el.audit(db)
    clean = witness(peer)
    # A bad current grant plus its matching omission must not become truth.
    with b.ew.writer.expect(Fault), t.h.maintenance(), db.atomic_command():
        assert db.execute("DELETE FROM access_grant_operations WHERE grant_id='fan0000'").rowcount == 1
        assert db.execute("DELETE FROM ob_slot WHERE ref='fan0000' AND kind='subject_group'").rowcount
        assert b.rm.check(db)
        current_item_operations(db)
    assert witness(peer) == clean
    with b.ew.writer.expect(Fault), t.h.maintenance(), db.atomic_command():
        assert db.execute("UPDATE subject_memberships SET role='admin' WHERE membership_id='fan0002'").rowcount == 1
        assert db.execute("DELETE FROM ob_slot WHERE ref='fan0002' AND kind='member'").rowcount == 1
        assert b.rm.check(db)
        truth(db)
    assert witness(peer) == clean
    with t.h.maintenance(), db.atomic_command():
        assert db.execute("DELETE FROM calendar_neighbor WHERE relation_id='test-edge' AND side='in'").rowcount == 1
        assert db.execute("DELETE FROM calendar_cover WHERE item_id=?", (t.x.extra[0],)).rowcount
        assert db.execute("DELETE FROM calendar_item WHERE item_id=?", (t.x.extra[0],)).rowcount == 1
        assert db.execute("UPDATE og_group SET adopted=0 WHERE gid='fan'").rowcount == 1
        assert db.execute("DELETE FROM ob_slot WHERE ref='fan0002' AND kind='member'").rowcount == 1
        db.execute("INSERT INTO ob_slot VALUES('directory','other',-1,1,'orphan')")
        assert ready(db) and not b.rm.check(db)
        with b.ew.writer.expect(pg.Drift):
            pg.verify(db)
        db.execute("UPDATE df_state SET ready=-1")
    damaged = witness(peer)
    assert not ready(peer)
    with b.ew.writer.expect(Fault), db.atomic_command():
        raise AssertionError("withdrawn writer admitted")

    def rebuild(stop):
        with t.h.maintenance(), db.atomic_command():
            assert not ready(db) and not db.execute("SELECT 1 FROM df_dirty").fetchone()
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert not db.execute("PRAGMA foreign_key_check").fetchone()
            truth(db)
            for table in reversed(pg.TABLES):
                db.execute("DELETE FROM " + table)
            for table, key, update in (("coordination_items", "item_id", pg.item), ("coordination_item_relations", "relation_id", pg.edge)):
                for batch in pg.pages(db, table, key):
                    for rid in batch:
                        update(db, rid)
                if stop == table:
                    raise Fault("incomplete projection")
            db.execute("DELETE FROM ob_slot")
            for grant in (False, True):
                for batch in b.rm.batches(db, grant):
                    b.ib.refresh(db, batch, grant)
            db.execute("DELETE FROM og_group")
            for (gid,) in db.execute("SELECT group_id FROM subject_groups"):
                b.el.g.refresh_group(db, gid)
            db.execute("UPDATE calendar_projection SET incarnation=?", ("e" * 32,))
            db.execute(f"UPDATE df_state SET ready={b.rm.EPOCH}")
            b.el.audit(db)
            b.co.check(db, ref[0])
            assert witness(peer) == damaged and not ready(peer)
            if stop == "verified":
                raise Fault("after checks")

    for phase in ("coordination_items", "verified"):
        with b.ew.writer.expect(Fault):
            rebuild(phase)
        assert not db.in_transaction and witness(peer) == damaged == witness(db)
    rebuild(None)
    assert ready(peer)
    now = witness(peer)
    assert clean[1:] == now[1:] and clean[0][0] == now[0][0] and clean[0][2:] == now[0][2:]
    assert clean[0][1] != now[0][1]
    with b.ew.writer.expect(Fault), db.atomic_command():
        raise AssertionError("stale writer admitted")
    with closing(b.ledger_sqlite.connect(t.x.path)) as fresh:
        b.co.check(fresh, ref[0])
        rg.Combined(fresh)
        with fresh.atomic_command(write=False):
            truth(fresh)
            b.el.audit(fresh)
            print("REBUILD items/cover/pins/edges", pg.verify(fresh), "slots", fresh.execute("SELECT count(*) FROM ob_slot").fetchone()[0])
    print("RECOVERY invalid grant and head refused; interrupted twice while withdrawn; same facts, new incarnation, stale denied, fresh OK")


def run():
    assert __debug__
    with b.el.layout():
        ref = b.co.reference()
        assert hashlib.sha256(repr(sorted(ref[0])).encode()).hexdigest() == meter.CAT
        with closing(sqlite3.connect(":memory:")) as control:
            stat4 = control.execute("SELECT sqlite_compileoption_used('ENABLE_STAT4')").fetchone()[0]
        print("COMMAND phases (callbacks):", *meter.PHASES)
        for stage in ["plain"] if stat4 else ["stale", "fresh"]:
            base, extra = (whole(ref, stage, n) for n in (0, 1000))
            assert base == extra  # exact control on these fixed builds, not a latency promise
            print("PRESSURE", stage, "logical/steps", base, extra)
        with fw.trial(ref, 0, "plain") as t:
            publication(t)
            full(t)
            recover(t, ref)
        with meter.fixture.data(ref, 100, width=8192) as t:
            t.version = 4
            op = b.revoke()
            proposal = b.plan(t, op)
            for write in (False, True):
                cut = SimpleNamespace(used=0, reads=0, rosters=0, limit=4096)
                with narrow(t.db, cut), routing(t.h):
                    if write:
                        b.apply(t, b.body(proposal, "wide"), b.CAP)
                    else:
                        b.plan(t, op, error=b.CAP)
                assert cut.used > cut.limit and cut.rosters == 0
                print("WIDE locked/charged", write, cut.used, "refused before roster materialization")
