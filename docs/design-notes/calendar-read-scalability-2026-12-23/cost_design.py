"""SPINE-112: disposable writer design checks. No supplied file or live limit."""

import sqlite3
import time
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import patch

import cost_safety as s
from cost_safety import b, fw, rg

from spine.core.canonical_json import canonical_json_bytes as encode
from spine.ledger.command_evidence import command_receipt, insert_command_receipt
from spine.services.mutation_propagation import propagate


def payload(receipt):
    args = []
    proxy = SimpleNamespace(execute=lambda _, values: args.extend(values))
    insert_command_receipt(proxy, receipt)
    assert len(args) == 12
    return sum(len(a.encode()) for a in args if a is not None)


def reserve(body):
    """Membership-only, after v4 validation. Charge actual canonical
    escaping and repeated IDs. Longest alternatives may not co-occur.
    """
    plan = body["plan"]
    normalized = plan["normalized_plan"]
    assert not any(normalized[k] for k in b.p.ARRAYS if k != "memberships")
    cid = body["command_id"]
    rid = b.p.derived(cid, "command_receipt", "/")
    semantic = {k: body[k] for k in ("contract_version", "actor_subject_id", "action_timestamp_utc", "expected_access_epoch")}
    semantic.update(normalized_plan=normalized, plan_hash=plan["plan_hash"], realm_id=normalized["realm_id"])
    results = []
    for i, op in enumerate(normalized["memberships"]):
        path = f"/memberships/{i}"
        mid = op.get("membership_id") or b.p.derived(cid, "subject_membership", path)
        results.append(dict(operation_path=path, effect="retained", row_ids=[mid], current_revision="9" * 19))
    response = dict(
        contract_version=body["contract_version"],
        ok=True,
        command="web_access.apply",
        command_id=cid,
        command_receipt_id=rid,
        audit_id=b.p.derived(cid, "access_audit", "/audit"),
        effect="web_access_applied",
        changed=False,
        replayed=False,
        access_epoch="9" * 19,
        plan_hash=plan["plan_hash"],
        results=results,
    )
    receipt = command_receipt(
        command=response["command"],
        command_id=cid,
        actor_subject_id=body["actor_subject_id"],
        action_timestamp_utc=body["action_timestamp_utc"],
        effect=response["effect"],
        semantic_facts=semantic,
        result_identity_facts={"response": response},
        command_receipt_id=rid,
    )
    return payload(receipt), len(encode(response))


def check_receipt(t, name, ops):
    req = b.body(b.plan(t, *ops), name)
    limit, reply = reserve(req)
    originals = t.h.reserve, b.p.insert_command_receipt
    seen = []

    def write(db, receipt):
        seen.append(payload(receipt))
        assert seen[-1] <= limit
        originals[1](db, receipt)

    def preflight(changes, credits):
        assert t.db._command_write and not seen
        if reserve(req)[0] > room:
            rg.refuse()
        originals[0](changes, credits)

    with patch.object(t.h, "reserve", preflight), s.routing(t.h), patch.object(b.p, "insert_command_receipt", write):
        room = limit - 1
        counts = dict(t.h.count)
        b.apply(t, req, b.CAP)
        assert not seen and counts == t.h.count
        room = limit
        answer = b.apply(t, req)
        assert len(encode(answer)) <= reply
        budget = SimpleNamespace(limit=room, used=0, rosters=0, reads=0)
        with s.narrow(t.db, budget):
            replay = b.apply(t, req)
        assert replay == dict(answer, replayed=True) and len(encode(replay)) <= reply
        assert seen == [budget.used] and not budget.rosters
    print("RESOLVE", name, "receipt/reserved reply/reserved", seen[0], limit, len(encode(answer)), reply)
    return req


def receipts(t):
    for name, ops in (
        ("swap", [b.revoke(), b.create("new0")]),
        ("handoff", [b.role(0, "admin"), b.role(2, "owner")]),
        ("same", [b.role(3, "member")]),
        ("remove", [b.revoke(3)]),
        ("add", [b.create("new1")]),
    ):
        req = check_receipt(t, name, ops)
    # Sizing, not an authorized request: escaped IDs, maximal digits,
    # and 32 entries. Do not rely on a ratio of input to output.
    n = req["plan"]["normalized_plan"]
    n["memberships"] = [dict(b.role(5, "admin"), membership_id='å"\\' * 100 + str(i)) for i in range(32)]
    size, response = reserve(req)
    assert size > response > 32 * 500
    print("SIZING ONLY canonical escaping", size, response)


def rules(ref):
    """Statement-only: actual rule DDL, no ledger, FKs or application."""
    with closing(sqlite3.connect(":memory:", cached_statements=0)) as db:
        ddl = {name: sql for _, name, _, sql in ref[0]}
        for key in ("related_task_rules", "related_task_rules_source_idx"):
            db.execute(ddl[key])
        insert = """INSERT INTO related_task_rules VALUES(?,'system',NULL,NULL,'{}',?,?,'r',1,'v','t','{}','v',1,1,
          'active',NULL,'s','c','t')"""
        sql = """SELECT octet_length(related_task_rule_id) FROM related_task_rules INDEXED BY related_task_rules_source_idx
                  WHERE source_item_id=? ORDER BY related_task_rule_id LIMIT ?"""

        def walk(remaining, sources, space=500):
            visits = used = 0
            with b.rm.meter(db) as steps:
                for source in sources:
                    with closing(db.execute(sql, (source, remaining + 1))) as rows:
                        for (width,) in rows:
                            visits += 1
                            if not remaining or used + width > space:
                                return False, visits, steps[0]
                            remaining -= 1
                            used += width
            return True, visits, steps[0]

        db.executemany(insert, [(f"k{i}", f"k{i}", "a" if i < 4 else "b") for i in range(8)])
        db.execute("ANALYZE")
        for stage in ("tiny", "stale", "fresh"):
            if stage == "stale":
                db.executemany(insert, [(f"d{i}", f"d{i}", "d") for i in range(1000)])
            if stage == "fresh":
                db.execute("ANALYZE")
            plan = db.execute("EXPLAIN QUERY PLAN " + sql, ("a", 9)).fetchall()
            assert len(plan) == 1 and "SEARCH" in plan[0][3] and "(source_item_id=?)" in plan[0][3], plan
            ok = walk(8, ("absent", "a", "b"))
            assert ok[:2] == (True, 8) and walk(7, ("a", "b"))[:2] == (False, 8)
            assert not walk(8, ("a", "b"), 15)[0]
            print("RULES", stage, "miss + 8", ok, "over", walk(8, ("d",)))
            if stage != "tiny":
                assert walk(8, ("d",))[:2] == (False, 9)


def fanout(t):
    """Actual propagation call over real item IDs. Coalesced touches and
    rollback. High degree is pre-existing, not a bulk online request.
    """
    db = t.db
    item = t.x.extra[0]
    with db.atomic_command():
        for i in range(1, 9):
            rid = s.pg.relation(db, item, t.x.extra[i], "prop" + str(i))
            propagate(db, relation_id=rid)
    before = s.witness(t.r)
    with b.ew.writer.expect(s.Fault), db.atomic_command():
        rid = s.pg.relation(db, item, t.x.ids[0], "last")
        propagate(db, relation_id=rid)
        raise s.Fault("abort after consumer")
    assert s.witness(t.r) == before
    t.h.count.clear()
    result = b.handle(
        "event.update",
        dict(
            actor_subject_id="owner",
            item_id=item,
            target_version="1",
            command_id="title",
            updated_at_utc=s.pg.AT,
            patch={"title": "practice"},
        ),
        t.ctx,
    )
    assert result["ok"] and t.h.count["item"] == 1 and not t.h.count["edge"]
    assert s.pg.verify(t.r)[3] == s.pg.verify(db)[3] and s.witness(t.r)[1][3] == before[1][3]
    print("PROPAGATE 8 links + aborted ninth, title touches", dict(t.h.count))


def operators(ref):
    # Raw eligible prefix before joins. Canonical coverage and the 32
    # already enforced after apply are separate from membership fan-out.
    with closing(sqlite3.connect(":memory:", cached_statements=0)) as db:
        ddl = {name: sql for _, name, _, sql in ref[0]}
        for k in ("web_operators", "web_operators_eligible"):
            db.execute(ddl[k])
        q = "SELECT octet_length(account_id) FROM web_operators INDEXED BY web_operators_eligible WHERE eligible=1 LIMIT 33"
        insert = "INSERT INTO web_operators VALUES(?,?,1,'test')"
        db.executemany(insert, [(f"a{i}", 1) for i in range(32)])
        db.execute("ANALYZE")
        for stage in ("tiny", "stale", "fresh", "over"):
            if stage == "stale":
                db.executemany(insert, [(f"i{i}", 0) for i in range(1000)])
            if stage == "fresh":
                db.execute("ANALYZE")
            if stage == "over":
                db.execute(insert, ("overflow", 1))
            plan = db.execute("EXPLAIN QUERY PLAN " + q).fetchall()
            assert len(plan) == 1 and "SEARCH" in plan[0][3] and "(eligible=?)" in plan[0][3], plan
            with b.rm.meter(db) as steps:
                found = db.execute(q).fetchall()
            assert len(found) == 32 + (stage == "over")
            print("OPERATOR", stage, len(found), steps[0])


def waits(t):
    # Real SQLite BUSY; deterministic injected scheduler time, not a
    # guarantee about kernel blocking. No SQLite wait inside the loop.
    with (
        closing(sqlite3.connect(t.x.path, timeout=0, isolation_level=None)) as a,
        closing(sqlite3.connect(t.x.path, timeout=0, isolation_level=None)) as peer,
    ):
        for fail in ("busy", "elapsed", "success"):
            before = s.witness(t.r)
            peer.execute("BEGIN IMMEDIATE")
            now = busy = attempts = 0
            deadline, cleanup, pool = 12, 3, 5
            now += 6 if fail == "elapsed" else 1
            start = time.monotonic_ns()
            while now < deadline - cleanup and busy < pool:
                attempts += 1
                try:
                    a.execute("BEGIN IMMEDIATE")
                except sqlite3.OperationalError as exc:
                    assert exc.sqlite_errorcode == sqlite3.SQLITE_BUSY
                    wait = min(2, pool - busy, deadline - cleanup - now)
                    now += wait
                    busy += wait
                    if fail == "success" and busy == 4:
                        peer.rollback()
                else:
                    break
            assert a.in_transaction == (fail == "success")
            assert busy == {"busy": 5, "elapsed": 3, "success": 4}[fail]
            assert now + cleanup <= deadline
            a.rollback()
            peer.rollback()
            peer.execute("BEGIN IMMEDIATE")
            peer.rollback()
            assert before == s.witness(t.r)
            print(
                "BUSY",
                fail,
                "attempts/virtual wait/remaining/unwind",
                attempts,
                busy,
                deadline - now,
                cleanup,
                "observed us incl peer check",
                (time.monotonic_ns() - start) // 1000,
            )


def pressure(t):
    # Pinned peer prevents checkpoint completion. File length is NOT
    # spendable capacity: use injected private headroom for refusal,
    # including a change between initial check and lock.
    from pathlib import Path

    db, peer = t.db, t.r
    wal = Path(str(t.x.path) + "-wal")
    req = b.body(b.plan(t, b.role(4, "admin")), "pressure")
    original = t.h.reserve
    with closing(sqlite3.connect(t.x.path, timeout=0, isolation_level=None)) as other:
        assert other.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone() == (0, 0, 0)
        peer.execute("BEGIN")
        before = s.witness(peer)

        def guard(changes, credits):
            assert db._command_write
            if locked < need:
                rg.refuse()
            original(changes, credits)

        need = 256 * 1024  # synthetic reserve, not a filesystem size or product limit
        try:
            for locked in (need - 1, need):
                with patch.object(t.h, "reserve", guard), s.routing(t.h):
                    reply = s.meter.invoke(t, db, t.h, req, 9)
                assert reply["ok"] == (locked == need)
                if not reply["ok"]:
                    assert reply["error"]["code"] == b.CAP and s.witness(other) == before and not wal.stat().st_size
            assert s.witness(peer) == before and s.witness(other) != before
            stalled = other.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            assert stalled[0] == 1 and stalled[1] > stalled[2]
            size = wal.stat().st_size
            # No credit for the pinned WAL, no repeated checkpoint
            # inside a command. No attempt to clear the reader.
            assert 0 < size < need
        finally:
            peer.rollback()
        assert other.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone() == (0, 0, 0)
        assert not wal.stat().st_size
        print("PRESSURE short locked refusal, stalled checkpoint", stalled, "bytes", size, "drained after release")


def cutoff(t):
    # Inject a work stop while the transaction holds receipt/postings.
    # The cleanup path must not inherit an exhausted stop callback.
    before = s.witness(t.r)
    req = b.body(b.plan(t, b.revoke(5)), "stop")
    flags = []

    def interrupt():
        flags.append("stop")
        return 1

    def at_seal():
        db = t.db
        db.set_progress_handler(interrupt, 1)
        try:
            db.execute("SELECT count(*) FROM df_dirty").fetchone()
        finally:
            db.set_progress_handler(None, 0)
            flags.append("drain")

    with patch.object(t.h, "after", at_seal), s.routing(t.h):
        res = s.meter.invoke(t, t.db, t.h, req, 9)
    assert not res["ok"] and flags == ["stop", "drain"] and not t.db.in_transaction and not t.h.tickets
    assert before == s.witness(t.r) == s.witness(t.db)
    with closing(b.ledger_sqlite.connect(t.x.path, busy_timeout_ms=0)) as fresh:
        rg.Combined(fresh)
        with fresh.atomic_command():
            b.el.audit(fresh)
    print("CUTOFF stop detached for drain; peer unchanged, fresh exclusive writer acquired")


def run():
    assert __debug__
    with b.el.layout():
        ref = b.co.reference()
        rules(ref)
        operators(ref)
        with fw.trial(ref, 0, "plain") as t:
            receipts(t)
            fanout(t)
            waits(t)
            pressure(t)
            cutoff(t)
