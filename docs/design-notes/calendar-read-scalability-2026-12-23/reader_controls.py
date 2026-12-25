"""SPINE-112 isolated diagnostics for the same synthetic WAL programs."""

import sys
from collections import Counter
from unittest.mock import patch

import reader_matrix as m
from reader_matrix import ob, trial, w, wal, work
from setup_controls import Diagnostic


def plans():
    with ob.fixture(19, True) as x:
        work.seed(x, 11)
        w.old.analyze(x)
        for api, path, kind, _ in m.readers(x):
            if kind == "python":
                continue
            page, b, db = trial.request(x, api, path, kind, work.truth(x), 100, enforce=kind == "alt")
            assert page
            print(kind, api.version, "WAL QPSG", b.steps, "reserve", b.ceil if kind == "alt" else "-")
            aux = wal.Native(api, path, Diagnostic())
            seen = set()
            try:
                for tx, lane, prep, total, vm, _, _, rows, sql, args in db.log:
                    q = " ".join(sql.split())
                    # New reader shapes. Prior point and owner programs are
                    # recorded separately in setup-plans.txt.
                    if q in seen or not q.startswith(
                        ("WITH chosen", "WITH persons", "WITH q(s,t)", "WITH driver", "SELECT slot", "SELECT ref")
                    ):
                        continue
                    seen.add(q)
                    plan = [r[3] for r in aux.execute("EXPLAIN QUERY PLAN " + sql, args)]
                    code = aux.execute("EXPLAIN " + sql, args)
                    loops = Counter(r[1] for r in code if r[1] in ("Next", "Prev", "IdxNext", "VNext"))
                    assert all("AUTOMATIC" not in p and "TEMP B-TREE" not in p for p in plan)
                    assert not any(p.startswith(("SCAN a", "SCAN r", "SCAN m", "SCAN o", "SCAN subjects", "SCAN ob_slot")) for p in plan), (
                        plan
                    )
                    if "ob_slot" in q:
                        assert any("USING PRIMARY KEY" in p and "slot" in p for p in plan)
                    if "access_grant_operations" in q:
                        assert any("SEARCH op USING COVERING INDEX" in p for p in plan)
                    print(
                        tx, lane, "prepare/total/VM", prep, total, vm, "rows/params", rows, len(args), q[:35], dict(loops), "; ".join(plan)
                    )
            finally:
                aux.finish()


def run():
    # Keep paired controls separate from a real epoch change. All canonical
    # changes and statistics refreshes use only the matching WAL writer.
    m.headers()
    with ob.fixture(19, True) as x:
        work.seed(x, 18)
        ref = work.truth(x)
        base = {}
        for api, path, kind, keeper in m.readers(x):

            def race(api=api, keeper=keeper):
                wal.raw(api, keeper, "ANALYZE")

            args = (x, api, path, kind, "baseline", ref, base)
            first = m.single(*args, "first")
            assert first
            m.single(x, api, path, kind, "analyze", ref, base, "first", race=race)
            m.single(x, api, path, kind, "analyzed", ref, base, "first")
            m.single(x, api, path, kind, "reanalyze", ref, base, "first", race=race)

    with ob.fixture(30, True) as x:
        work.seed(x, 2)
        ref = work.truth(x)
        base = {}
        for api, path, kind, keeper in m.readers(x):

            def revoke(api=api, keeper=keeper):
                def issue(sql):
                    return wal.raw(api, keeper, sql)

                issue("PRAGMA foreign_keys=ON")
                issue("BEGIN IMMEDIATE")
                issue("UPDATE access_grants SET status='revoked',current_revision=2 WHERE grant_id='edit'")
                issue("""INSERT INTO access_grant_revisions
                     SELECT grantor_subject_id,grant_id,current_revision,resource_kind,resource_id,resource_owner_revision,
                     grantee_kind,grantee_subject_id,grantee_group_id,status,starts_at_utc,ends_at_utc,created_by_command_id,
                     '2026-09-09T23:59:00Z','owner',(SELECT command_receipt_id FROM command_receipts LIMIT 1)
                     FROM access_grants WHERE grant_id='edit'""")
                issue("DELETE FROM ob_slot WHERE ref='edit' AND kind='subject_group'")
                issue("UPDATE ledger_access_state SET access_epoch=access_epoch+1")
                issue("COMMIT")
                assert issue("SELECT count(*) FROM ob_slot WHERE ref='edit'") == ["0"]

            first = m.single(x, api, path, kind, "start", ref, base, "first")
            m.single(x, api, path, kind, "revoke", ref, base, "race", limit=2, race=revoke, expect="access_changed")
            m.single(x, api, path, kind, "revoked", ref, base, "next", token=first["next_cursor"], expect="access_changed")
        with ob.tx(x.db, True):
            ob.revoke(x.db, "edit")
        fresh = work.truth(x)
        assert fresh[3] == ref[3] and len(fresh[0]["grants"]) == 2 and fresh[0]["deadline"] == ref[0]["deadline"]
        m.pair(x, "fresh", {}, True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with patch.object(ob.ib, "G_CHECK", work.CHECK):
        (plans if sys.argv[1] == "plans" else run)()
