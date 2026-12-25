"""SPINE-112 disposable item-grant experiment, not an admission implementation.

Run .venv/bin/python -B docs/design-notes/calendar-read-scalability-2026-12-23/grant_window.py.
The only database created here is :memory:. Existing pilot pager probes can
also reuse the two SQL shapes on their own synthetic fixture connections.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

KINDS = {"subject": "subject", "group": "subject_group"}
EXPIRY = "coalesce(ends_at_utc,'~')"


def partial(prefix):
    return f"status='active' AND resource_kind='item' AND grantee_kind='{KINDS[prefix]}'"


def index_ddl(name, field):
    return "\n".join(f"CREATE INDEX {name}_{p} ON access_grants(grantee_{p}_id,{field}) WHERE {partial(p)};" for p in KINDS)


EXPIRY_DDL = index_ddl("pilot_grants", EXPIRY)
START_DDL = index_ddl("pilot_start", "starts_at_utc")


def headers(prefix, limit):
    assert 1 <= limit <= 1001
    return f"""SELECT grant_id,resource_id,current_revision,resource_owner_revision,starts_at_utc,ends_at_utc
      FROM access_grants INDEXED BY pilot_grants_{prefix}
      WHERE {partial(prefix)} AND grantee_{prefix}_id=? AND {EXPIRY}>? LIMIT {limit}"""


def validation(n):
    assert 1 <= n <= 100
    drive = ",".join(["(?,?,?)"] * n)
    return f"""WITH q(g,i,r) AS (VALUES {drive})
      SELECT q.g,a.current_revision,rd.operation,ed.operation,q.i,a.owner_kind,coalesce(a.owner_subject_id,a.owner_group_id)
      FROM q LEFT JOIN item_access_owners a INDEXED BY sqlite_autoindex_item_access_owners_1 ON a.item_id=q.i
      LEFT JOIN access_grant_operations rd INDEXED BY sqlite_autoindex_access_grant_operations_1
        ON rd.grant_id=q.g AND rd.revision=q.r AND rd.operation='item.read'
      LEFT JOIN access_grant_operations ed INDEXED BY sqlite_autoindex_access_grant_operations_1
        ON ed.grant_id=q.g AND ed.revision=q.r AND ed.operation='item.edit'"""


def lookup(db, subject, groups, now, allowance, *, owners=None):
    """Return all contributors, first transition, raw count. None contributors signals overflow."""
    raw = []
    for prefix, identity in [("subject", subject), *(("group", g) for g in sorted(set(groups)))]:
        raw.extend(db.execute(headers(prefix, allowance + 1 - len(raw)), (identity, now)))
        if len(raw) > allowance:
            return None, None, len(raw)
    eligible = {}
    for start in range(0, len(raw), 100):
        batch = raw[start : start + 100]
        args = tuple(value for row in batch for value in row[:3])
        for gid, rev, read, edit, item, kind, owner in db.execute(validation(len(batch)), args):
            eligible[gid] = (rev, read, edit)
            if owners is not None and rev is not None:
                owners[item] = (kind, owner, rev)
    assert len(eligible) == len(raw)
    hits, deadlines = [], []
    for gid, item, _, owner_revision, start, end in raw:
        rev, read, edit = eligible[gid]
        assert end is None or end > now
        if owner_revision != rev or read is None:
            continue
        if start > now:
            deadlines.append(start)
        else:
            hits.append((gid, item, edit is not None))
            if end is not None:
                deadlines.append(end)
    return tuple(sorted(hits)), min(deadlines, default=None), len(raw)


OLD, NOW, SOON, LATE = (f"2026-10-0{i}T00:00:00Z" for i in range(1, 5))
WHO = "person"
GROUPS = ["person", "team"]
B = 8  # stress dial, not a proposed cap


def install(db):
    # Exact table and index shapes. No parent/revision tables or FK checks in this isolated SQL lab.
    path = Path(__file__).resolve().parents[3] / "src/spine/ledger/migrations"
    access = (path / "0013_trusted_web_access.sql").read_text()
    grants = (path / "0024_subject_timezone_storage.sql").read_text()
    db.execute("PRAGMA foreign_keys=OFF")
    db.executescript(access[access.index("CREATE TABLE item_access_owners") : access.index("CREATE TABLE access_grants")])
    db.executescript(grants[grants.index("CREATE TABLE access_grants") : grants.index("-- A grant can predate")])
    db.executescript(access[access.index("CREATE INDEX access_grants_subject") : access.index("CREATE TABLE access_grant_operations")])
    db.executescript(EXPIRY_DDL)


def seed(db, rows):
    """Supply eligibility independently in Python, including duplicate authorities and prior operations."""
    for i, (start, end, kind, key, mode, item) in enumerate(rows):
        gid = f"g{i}"
        db.execute(
            """INSERT OR IGNORE INTO item_access_owners
            VALUES(?,?,2,'subject','owner',NULL,NULL,'test')""",
            (item, "own" + item),
        )
        db.execute(
            """INSERT INTO access_grants VALUES(?,2,?,?,?,?,?,?,?,?,?,'test','owner')""",
            (
                gid,
                "item_archetype" if mode == "catalog" else "item",
                item,
                1 if mode == "stale" else 2,
                KINDS[kind],
                key if kind == "subject" else None,
                key if kind == "group" else None,
                "revoked" if mode == "revoked" else "active",
                start,
                end,
            ),
        )
        db.execute("INSERT INTO access_grant_operations VALUES(?,1,'item.read')", (gid,))
        if mode != "revoked":
            op = "catalog.read" if mode in {"unsupported", "catalog"} else "item.read"
            db.execute("INSERT INTO access_grant_operations VALUES(?,2,?)", (gid, op))
        if mode == "edit":
            db.execute("INSERT INTO access_grant_operations VALUES(?,2,'item.edit')", (gid,))


def exhaustive(rows, now):
    hits, deadlines, raw = [], [], 0
    for i, (start, end, kind, key, mode, item) in enumerate(rows):
        if key not in ([WHO] if kind == "subject" else GROUPS) or mode in {"revoked", "catalog"}:
            continue
        if end and now >= end:
            continue
        raw += 1
        if mode in {"stale", "unsupported"}:
            continue
        if start <= now:
            hits.append((f"g{i}", item, mode == "edit"))
        else:
            deadlines.append(start)
        if end:
            deadlines.append(end)
    return tuple(sorted(hits)), min(deadlines, default=None), raw


def split_query(prefix, current):
    # Output LIMIT is deliberately AFTER residual checks: measure why this isn't a visit bound.
    index = "pilot_grants" if current else "pilot_start"
    gate = f"{EXPIRY}>? AND starts_at_utc<=?" if current else "starts_at_utc>?"
    tail = "" if current else "ORDER BY starts_at_utc LIMIT 1"
    test = """EXISTS (SELECT 1 FROM access_grant_operations o INDEXED BY sqlite_autoindex_access_grant_operations_1
              WHERE o.grant_id=g.grant_id AND o.revision=g.current_revision AND o.operation='item.read')"""
    edit = test.replace("item.read", "item.edit") if current else "NULL"
    return f"""SELECT grant_id,resource_id,ends_at_utc,starts_at_utc,{edit}
      FROM access_grants g INDEXED BY {index}_{prefix}
      WHERE {partial(prefix)} AND grantee_{prefix}_id=? AND {gate}
      AND EXISTS (SELECT 1 FROM item_access_owners a INDEXED BY sqlite_autoindex_item_access_owners_1
                  WHERE a.item_id=g.resource_id AND a.current_revision=g.resource_owner_revision)
      AND {test} {tail}"""


def split(db, now):
    hits, deadlines = [], []
    for prefix, identity in [("subject", WHO), *(("group", group) for group in GROUPS)]:
        for gid, item, end, _, edit in db.execute(split_query(prefix, True), (identity, now, now)):
            hits.append((gid, item, bool(edit)))
            if end:
                deadlines.append(end)
        for _, _, _, start, _ in db.execute(split_query(prefix, False), (identity, now)):
            deadlines.append(start)
    return tuple(sorted(hits)), min(deadlines, default=None)


def check_shapes(db):
    """3.53.2 execution terms only, excluding compilation and implicit schema work."""
    for p in KINDS:
        for limit in (1, B + 1, 1001):
            eqp = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + headers(p, limit), (WHO, NOW))]
            assert eqp == [f"SEARCH access_grants USING INDEX pilot_grants_{p} (grantee_{p}_id=? AND <expr>>?)"], eqp
            ops = list(db.execute("EXPLAIN " + headers(p, limit), (WHO, NOW)))
            assert [r[1] for r in ops] == [
                "Init",
                "Integer",
                "OpenRead",
                "OpenRead",
                "Variable",
                "IsNull",
                "Variable",
                "IsNull",
                "Affinity",
                "SeekGT",
                "IdxGT",
                "DeferredSeek",
                *(["Column"] * 6),
                "ResultRow",
                "DecrJumpZero",
                "Next",
                "Halt",
                "Transaction",
                "Goto",
            ]
            assert ops[20][3] == 10 and ops[19][3] == 21 and ops[23][3] == 1
            # 13 non-loop instructions plus final fence, 11 per emitted row.
            assert ops[9][5] == "2" and ops[10][5] == "1"
    for n in range(1, 101):
        args = ("g0", "item", 2) * n
        eqp = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + validation(n), args)]
        assert all(x.startswith("SEARCH ") and "autoindex_" in x for x in eqp[-3:]), eqp
        ops = list(db.execute("EXPLAIN " + validation(n), args))
        names = [r[1] for r in ops]
        assert names[2 : 2 + 4 * n] == ["Variable", "Variable", "Variable", "Yield"] * n
        assert names[2 + 4 * n : 9 + 4 * n] == ["EndCoroutine"] + ["OpenRead"] * 4 + ["InitCoroutine", "Yield"]
        assert names[-3:] == ["Halt", "Transaction", "Goto"]
        # 12 fixed incl final Yield. Per tuple: 4 producer + 50 consumer at
        # most, plus each of three IfPos may execute twice on a null join.
        loop = ops[8 + 4 * n : -3]
        assert len(loop) == 50 and loop[-1][1] == "Goto" and loop[-1][3] == loop[0][0]
        assert [x[1] for x in loop[-11:]] == [
            "IfPos",
            "NullRow",
            "Goto",
            "IfPos",
            "NullRow",
            "Goto",
            "IfPos",
            "NullRow",
            "NullRow",
            "Goto",
            "Goto",
        ]
        assert all(ops[r[3]][1] == "Integer" and ops[r[3]][2] == 1 for r in loop[-11:-1] if r[1] == "Goto")
        assert not {"Rewind", "Next", "Prev", "SorterOpen"}.intersection(names)


def twice(db, run):
    # Include prepare and every execution callback, excluding transaction delimiters.
    steps = 0

    def count():
        nonlocal steps
        steps += 1
        return 0

    results = []
    for _ in range(2):
        db.execute("BEGIN")
        db.set_progress_handler(count, 1)
        try:
            results.append(run())
        finally:
            db.set_progress_handler(None, 0)
            db.rollback()
    assert results[0] == results[1]
    return results[0], steps


def scenarios():
    yield "empty", []
    yield (
        "boundaries",
        [
            (OLD, NOW, "subject", WHO, "read", "a"),
            (NOW, SOON, "subject", WHO, "read", "a"),
            (NOW, None, "group", WHO, "edit", "a"),
            (SOON, LATE, "group", "team", "read", "b"),
            (NOW, LATE, "subject", WHO, "stale", "a"),
            (NOW, LATE, "subject", WHO, "unsupported", "a"),
            (NOW, LATE, "group", "team", "revoked", "a"),
            (NOW, LATE, "subject", "team", "read", "a"),  # not the group
            (NOW, LATE, "subject", WHO, "catalog", "a"),
        ],
    )
    for n in (1, B - 1, B, B + 1, 1000):
        yield f"future-{n}", [(SOON, LATE, "subject" if i % 2 == 0 else "group", WHO, "read", f"i{i}") for i in range(n)]
    for n in (1, B, B + 1, 1000):
        # Same grantee, item, operation, eligibility and earliest start; only independent
        # grant multiplicity changes. Even the distinct owner proof count is unchanged.
        yield f"redundant-{n}", [(SOON, None, "subject", WHO, "read", "shared")] * n
    for label, start, end, mode in [
        ("expired", OLD, NOW, "read"),
        ("future-stale", SOON, LATE, "stale"),
        ("future-unsupported", SOON, LATE, "unsupported"),
        ("stale", NOW, LATE, "stale"),
    ]:
        yield (
            label + "-1000-last",
            [(start, end, "group", "team", mode, f"i{i}") for i in range(1000)] + [(LATE, None, "group", "team", "read", "last")],
        )
    yield "expired-1000", [(OLD, NOW, "subject", WHO, "read", f"i{i}") for i in range(1000)]
    yield "other-grantees-1000", [(NOW, None, "group", "other", "read", f"i{i}") for i in range(1000)]
    for n in (B, B + 1):
        yield f"current-{n}", [(NOW, None, "group", "team", "edit", f"i{i}") for i in range(n)]


def measure(label, rows):
    with closing(sqlite3.connect(":memory:", cached_statements=0)) as db:
        install(db)
        seed(db, rows)
        db.commit()
        clocks = [OLD, NOW, SOON, LATE] if label == "boundaries" else [NOW]
        for stats in (False, True):
            if stats:
                db.execute("ANALYZE")
            if label in {"boundaries", "future-1000"}:
                check_shapes(db)
            for now in clocks:
                expected = exhaustive(rows, now)
                bounded, ticks = twice(db, lambda now=now: lookup(db, WHO, GROUPS, now, B))
                assert bounded == (expected if expected[2] <= B else (None, None, B + 1))
                # Exploratory uncapped control only: never a proposed service allowance.
                if expected[2] <= 1000:
                    full, full_ticks = twice(db, lambda now=now: lookup(db, WHO, GROUPS, now, 1000))
                    assert full == expected
                else:
                    full_ticks = "-"
                print(
                    label,
                    now[9],
                    int(stats),
                    expected[2],
                    len(expected[0]),
                    expected[1][9] if expected[1] else "-",
                    bounded[2],
                    "stop" if bounded[0] is None else "ok",
                    ticks,
                    full_ticks,
                    end=" ",
                )
                db.executescript(START_DDL)
                if stats:
                    db.execute("ANALYZE")
                for p in KINDS:
                    for current in (False, True):
                        args = (WHO, now, now) if current else (WHO, now)
                        plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + split_query(p, current), args)]
                        assert ("<expr>>?" if current else "starts_at_utc>?") in plan[0] and "TEMP B-TREE" not in str(plan)
                ordered, ordered_ticks = twice(db, lambda now=now: split(db, now))
                assert ordered == expected[:2]
                print(ordered_ticks)
                db.executescript("DROP INDEX pilot_start_subject; DROP INDEX pilot_start_group;")


if __name__ == "__main__":
    print("SQLite", sqlite3.sqlite_version, "trial B", B, "two isolated passes; ticks include SQL preparation")
    print("scenario day analyzed raw current next_day visits/pass result trial_ticks wide_ticks split_ticks")
    for case, values in scenarios():
        measure(case, values)
