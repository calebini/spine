"""SPINE-112: isolate the item-grant deadline lookup, NOT a calendar request.

Run from the repository root with PYTHONPATH=src:.:tests and the test venv.
No database arguments: only the existing test fixture and in-memory copies.
The experimental indexes are deliberately confined to a disposable copy.
The split is not a general time-interval index: its current lookup can
still inspect every future row; its next-start probe can skip stale grants
before finding the first eligible one. No bound solely in terms of G.
"""

import platform
import sqlite3
from contextlib import closing

from spine.web.read_authorization import transition_query
from tests.test_application_calendar_read import AT, CalendarReadCase

START = "2026-09-10T00:00:00Z"
END = "2026-10-01T00:00:00Z"
CURRENT = "access_grants_subject"
EXPERIMENT = "probe_expiry"
NEXT = "probe_start"
EXPIRY = "coalesce(ends_at_utc,'~')"  # binary order, above every canonical UTC timestamp


def grants(case, first, stop, *, end=END):
    for offset in range(first, stop, 40):
        items = [case.create(f"other-item-{i}", "task") for i in range(offset, min(offset + 40, stop))]
        case.own(*items)
        case.provision(
            grants=[
                dict(
                    operation="create",
                    resource_kind="item",
                    resource_id=item,
                    resource_owner_revision="1",
                    grantee=dict(owner_kind="subject", owner_subject_id="other"),
                    operations=["item.read"],
                    starts_at_utc=START,
                    ends_at_utc=end,
                )
                for item in items
            ]
        )


def aggregate(index, at):
    sql, args = transition_query("grantee_subject_id", index, "item", None, "other", at)
    if index == EXPERIMENT:
        # Keep all canonical owner, revision, status, operation and deadline predicates.
        original = "(g.ends_at_utc IS NULL OR g.ends_at_utc>?)"
        assert sql.count(original) == 1
        sql = sql.replace(original, f"{EXPIRY}>?")
    return sql, args


def split(at):
    # Next visible deadline = min(current effective expiries, earliest valid future start).
    # A future grant cannot expire before its own start. Keep both validity predicates.
    checks = """AND EXISTS (SELECT 1 FROM item_access_owners a
                 WHERE a.item_id=g.resource_id AND a.current_revision=g.resource_owner_revision)
                AND EXISTS (SELECT 1 FROM access_grant_operations o WHERE o.grant_id=g.grant_id
                 AND o.revision=g.current_revision AND o.operation IN ('item.read','item.edit'))"""
    match = "g.grantee_subject_id=? AND g.resource_kind=? AND g.status='active'"
    current = f"""SELECT g.grant_id,g.ends_at_utc FROM access_grants g INDEXED BY {EXPERIMENT}
                  WHERE {match} AND {EXPIRY}>? AND g.starts_at_utc<=? {checks} LIMIT 101"""
    future = f"""SELECT g.starts_at_utc FROM access_grants g INDEXED BY {NEXT}
                 WHERE {match} AND g.starts_at_utc>? {checks} ORDER BY g.starts_at_utc LIMIT 1"""
    return [(current, ("other", "item", at, at)), (future, ("other", "item", at))]


def measure(db, method, at, expected, effective, show):
    statements = split(at) if method == "split" else [aggregate(method, at)]
    for sql, args in statements:
        plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + sql, args)]
        assert any("SEARCH g USING " in line for line in plan), plan
        assert not any("TEMP B-TREE" in line for line in plan)
        if EXPERIMENT in sql:
            assert any("<expr>>?" in line for line in plan), plan
        if NEXT in sql:
            assert any("starts_at_utc>?" in line for line in plan), plan
        if show:
            print(method, " | ".join(plan))

    calls = 0

    def progress():
        nonlocal calls
        calls += 1
        return 0

    # Two executions of the statement family; no transaction overhead or other phases.
    for _ in range(2):
        db.execute("BEGIN")
        db.set_progress_handler(progress, 1)
        try:
            data = [db.execute(sql, args).fetchall() for sql, args in statements]
            if method == "split":
                current, future = data
                assert len(current) == effective and len(current) < 101
                deadlines = [e for _, e in current if e] + [s for (s,) in future]
                assert min(deadlines, default=None) == min((d for d in expected if d), default=None)
            else:
                assert data == [[expected]]
        finally:
            db.set_progress_handler(None, 0)
            db.rollback()
    return calls


def compare(case, size, *, open_ended=False):
    with closing(sqlite3.connect(":memory:", cached_statements=0)) as db:
        assert not case.db.in_transaction
        case.db.backup(db)
        db.execute(
            f"CREATE INDEX {EXPERIMENT} ON access_grants(grantee_subject_id,resource_kind,{EXPIRY},starts_at_utc) WHERE status='active'"
        )
        db.execute(f"CREATE INDEX {NEXT} ON access_grants(grantee_subject_id,resource_kind,starts_at_utc) WHERE status='active'")
        db.execute("PRAGMA query_only=ON")
        controls = [
            ("expired", END, (None, None), 0),
            ("future", AT, (START if size else None, END if size else None), 0),
        ]
        if open_ended:
            controls = [("one-open", END, (None, None), 1)]
        elif size == 1:
            controls.append(("start-inclusive", START, (None, END), 1))
        for label, at, expected, current in controls:
            count, effective = db.execute(
                """SELECT count(*), count(*) FILTER (WHERE starts_at_utc<=? AND (ends_at_utc IS NULL OR ends_at_utc>?))
                   FROM access_grants WHERE grantee_subject_id='other' AND status='active' AND resource_kind='item'""",
                (at, at),
            ).fetchone()
            assert (count, effective) == (size, current)
            values = [
                measure(db, index, at, expected, effective, label == "expired" and size == 1000) for index in (CURRENT, EXPERIMENT, "split")
            ]
            print(size, label, effective, *values)
            if label == "expired" and size == 1000:
                assert values[1] < values[0]
            if label == "future" and size == 1000:
                assert values[2] < values[0] and values[2] < values[1]


def main():
    print(platform.python_version(), sqlite3.sqlite_version)
    print("active_headers scenario effective_grants current_vm_two expiry_vm_two split_vm_two")
    case = CalendarReadCase()
    try:
        case.setUp()
        previous = 0
        for size in (0, 1, 100, 300, 500, 1000):
            grants(case, previous, size)
            compare(case, size)
            previous = size
        grants(case, previous, previous + 1, end=None)
        compare(case, previous + 1, open_ended=True)
    finally:
        case.doCleanups()


if __name__ == "__main__":
    main()
