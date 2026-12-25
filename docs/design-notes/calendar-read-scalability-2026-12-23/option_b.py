"""Disposable SPINE-112 eligibility experiment. Run with -B and assertions on.

No path input. Same temp ledger, selected identity, test clock, one open
and two read-only snapshots as snapshot_window. Mutations ONLY to fixture
tables via the separate setup connection; no installable writer.
"""

import argparse
import contextlib
import csv
import io
import sqlite3
import sys
from contextlib import contextmanager

import catalog
import option_b_index as ib
import snapshot_window as w
from catalog import AT, GROUP, PRIVATE, SELF
from option_b_oracle import oracle

T = w.old.START
BEFORE = "2026-09-09T23:59:00Z"
AFTER = "2026-09-10T00:01:00Z"
LATER = "2026-09-11T00:00:00Z"
WRITER = csv.writer(sys.stdout, lineterminator="\n")
FIELDS = (
    "core",
    "optional",
    "manifest",
    "member_vm",
    "grant_sql",
    "directory_vm",
    "proof",
    "distinct_owners",
    "owner_reads",
    "member_seek",
    "member_hit",
    "directory_pairs",
    "directory_hits",
    "point_seek",
    "visits",
    "next_seek",
    "next_hit",
    "resolved",
)


@contextmanager
def tx(db, advance=False):
    assert not db.in_transaction
    with db:
        db.execute("BEGIN IMMEDIATE")
        yield
        if advance:
            db.execute("UPDATE ledger_access_state SET access_epoch=access_epoch+1")


def revisions(db, ids):
    # Synthetic command evidence: reuse one disposable receipt solely for
    # referential integrity; not a production authoring or audit exercise.
    db.executemany(
        """INSERT INTO access_grant_revisions
        SELECT grantor_subject_id,grant_id,current_revision,resource_kind,resource_id,resource_owner_revision,
               grantee_kind,grantee_subject_id,grantee_group_id,status,starts_at_utc,ends_at_utc,created_by_command_id,
               ?, 'owner', (SELECT command_receipt_id FROM command_receipts LIMIT 1)
        FROM access_grants WHERE grant_id=?""",
        [(AT, i) for i in ids],
    )
    ib.refresh(db, ids, True)


def batch(db, specs):
    # Each tuple is id, item, typed grantee, start, end, diagnostic variant.
    db.executemany(
        """INSERT INTO access_grants VALUES(?,1,'item',?,?,?,?,?,?,?,?, 'fixture','owner')""",
        [
            (
                i,
                item,
                2 if v == "stale" else 1,
                k,
                who if k == "subject" else None,
                who if k == "subject_group" else None,
                "revoked" if v == "revoked" else "active",
                start,
                end,
            )
            for i, item, (k, who), start, end, v in specs
        ],
    )
    ops = {"wrong": ["catalog.read"], "missing": [], "edit": ["item.edit", "item.read"]}
    db.executemany("INSERT INTO access_grant_operations VALUES(?,1,?)", [(i, op) for i, *_, v in specs for op in ops.get(v, ["item.read"])])
    revisions(db, [s[0] for s in specs])


def activate(db, gid):
    # Paired counterfactual only: change one expired grant to future at a
    # fixed epoch, keeping the nine IDs. This is NOT a supported grant edit.
    assert (
        db.execute(
            """UPDATE access_grants SET current_revision=2, starts_at_utc=?, ends_at_utc=NULL
                         WHERE grant_id=? AND current_revision=1""",
            (T, gid),
        ).rowcount
        == 1
    )
    db.execute("INSERT INTO access_grant_operations VALUES(?,2,'item.read')", (gid,))
    revisions(db, [gid])


def epoch(x):
    return x.db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0]


@contextmanager
def fixture(n, visible=False):
    with w.revised(), w.fixture(GROUP, n) as x:
        x.clock = BEFORE
        x.calendar.now = lambda: x.clock
        if visible:
            x.extra = [catalog.event(x, f"new-{i}") for i in range(9)]
            catalog.adopt(x, x.extra, PRIVATE)
            x.size += len(x.extra)
        else:
            x.extra = catalog.grow(x, n + 9, PRIVATE)
        ib.install(x)
        with ib.indexed():
            yield x


def read(x, tag, limit=100, *, expected="ok", token=None, day=False, race=None, mode="both"):
    # This exhaustive reference is run OUTSIDE the measured request.
    truth = oracle(x.db, x.clock, targets=() if mode == "basic" else ("other",))
    with contextlib.redirect_stdout(io.StringIO()):
        r, b = w.request(x, tag, mode, limit=limit, expected=expected, cursor=token, day=day, race=race)
    result = "ok" if r else ("proof" if b.proof_rows > 100 else "vm" if b.steps["core"] > 75000 else expected)

    def phases(k):
        return "/".join(str(p[k]) for p in b.passes)

    WRITER.writerow(
        [
            tag,
            len(x.ids),
            limit,
            result,
            b.proof_rows,
            b.steps["core"],
            b.steps["optional"],
            b.transition or "-",
            *[phases(k) for k in FIELDS],
        ]
    )
    if r:
        for p in b.passes:
            assert p["rights"] == truth, (tag, p["rights"], truth)
            assert p["point_seek"] == ib.DEPTH * (1 + len(truth["groups"]))
            assert p["owner_reads"] == p["visits"] == len(truth["grants"])
        assert b.transition == truth["deadline"]
        if not tag.startswith("k"):
            assert all(row["sections"][name]["availability"] == "available" for row in r["entries"] for name in w.MODES[mode])
    return r, b


def token_for(x, r, deadline=T):
    token = r["next_cursor"]
    payload = x.calendar.pager.codec.decode(token)
    assert payload["issued_at_utc"] == BEFORE and payload["expires_at_utc"] > T
    assert payload["authorization_valid_until_utc"] == deadline
    return token


def pages(x, tag, baseline):
    # Compare complete response content, not just row counts. Reuse an
    # actual live-in-test cursor and the same proof store across variants.
    result = {}
    for limit in (100, 1):
        r, b = read(x, tag, limit)
        assert b.transition == T
        assert b.proof_rows == 2 * (len(x.ids) + 3)
        assert all(not c["owner_reads"] and not c["visits"] for c in b.passes)
        assert r == baseline.setdefault(limit, r)
        result[limit] = r
    token = token_for(x, baseline[1])
    continuation, _ = read(x, tag + "-next", 1, token=token)
    assert continuation == baseline.setdefault("next", continuation)
    assert result[1]["entries"] + continuation["entries"] == result[100]["entries"][:2]
    assert set(row["item_id"] for row in result[100]["entries"]) == set(x.ids)
    return token


def timed(x, tag, token, n):
    x.clock = T
    read(x, tag + "-stale", 1, expected="access_changed", token=token)
    rights = oracle(x.db, T)
    assert len(rights["grants"]) == n and set(g[2] for g in rights["grants"]) == set(x.extra[:n])
    fits = len(x.ids) + 3 + 2 * n <= 50
    r, b = read(x, tag + "-refresh", expected="ok" if fits else "capacity_exceeded")
    if fits:
        assert set(row["item_id"] for row in r["entries"]) == set(x.ids + x.extra[:n])
        assert b.proof_rows == 2 * (len(x.ids) + 3 + 2 * n)
    else:
        assert b.proof_rows > 100
        # The old items are off-month but still in G. The small day has
        # enough room for every active authority proof, including G.
        r, b = read(x, tag + "-day", day=True)
        assert len(r["entries"]) == 1 and b.candidates == n + 1
        assert all(c["owner_reads"] == n for c in b.passes)
    x.clock = BEFORE


def pair(roots, low, visible=False):
    with fixture(roots, visible) as x:
        db = x.db
        with tx(db):
            batch(
                db,
                [
                    (str(i), item, SELF if i % 2 == 0 else GROUP, T if i < low else AT, None if i < low else BEFORE, "read")
                    for i, item in enumerate(x.extra)
                ],
            )
        fixed = epoch(x)
        base = {}
        for n in (low, low + 1):
            if n > low:
                with tx(db):
                    activate(db, str(low))
            assert epoch(x) == fixed and db.execute("SELECT COUNT(*) FROM access_grants").fetchone()[0] == 9
            tag = f"r{roots}-{n}"
            if n == low:
                pages(x, tag + "-plain", base)
            w.old.analyze(x)
            token = pages(x, tag, base)
            timed(x, tag, token, n)


def member_heads(db, ids):
    db.executemany(
        """INSERT INTO subject_membership_revisions
                   SELECT membership_id,current_revision,role,status,starts_at_utc,ends_at_utc,
                          NULL,NULL,NULL,NULL FROM subject_memberships WHERE membership_id=?""",
        [(i,) for i in ids],
    )
    ib.refresh(db, ids, False)


def add_groups(db, groups):
    # (name, caller start, other start, adopted, active). Active heads always
    # have a null end; ending the membership is an explicit terminal mutation.
    db.executemany(
        "INSERT INTO subject_groups VALUES(?,?,?,?,?)",
        [(g, g, "active" if active else "inactive", AT, AT) for g, _, _, _, active in groups],
    )
    db.executemany("INSERT INTO adopted_access_groups VALUES(?)", [(g,) for g, _, _, a, _ in groups if a])
    rows = [
        (g + "-" + s, g, s, role, start)
        for g, caller, other, _, _ in groups
        for s, role, start in (("owner", "member", caller), ("other", "owner", other))
    ]
    db.executemany("INSERT INTO subject_memberships VALUES(?,?,?,?,'active',?,NULL,1)", rows)
    member_heads(db, [r[0] for r in rows])


def stress():
    # Deliberately hold the epoch fixed for equivalent synthetic worlds,
    # then try the original cursor against each BEFORE minting a new one.
    with fixture(40) as x:
        db = x.db
        with tx(db):
            batch(db, [("first", x.extra[0], SELF, T, None, "read")])
        fixed, base = epoch(x), {}
        w.old.analyze(x)
        token = pages(x, "s-base", base)
        for tag in ("rejected", "expired", "later", "pending", "ties"):
            if tag == "pending":
                # Before adding more members, document the D-02 private-proof
                # change at fixed global deadline. A different family avoids
                # overwriting (or evicting) the original proof after refusal.
                basic, _ = read(x, "basic-before", 1, mode="basic")
                basic_token = token_for(x, basic)
                basic_next, _ = read(x, "basic-next", 1, token=basic_token, mode="basic")
                with tx(db):
                    add_groups(db, [("pending", LATER, AT, True, True)])
                w.old.analyze(x)
                assert oracle(db, BEFORE)["deadline"] == T
                read(x, "directory-fence-carry", 1, expected="access_changed", token=token)
                read(x, "directory-fence-collision", 1, expected="access_changed")
                assert read(x, "basic-carry", 1, token=basic_token, mode="basic")[0] == basic_next
                assert read(x, "basic-first", 1, mode="basic")[0] == basic
                full, _ = read(x, "directory-fence-full")
                assert full == base[100]
                first, _ = read(x, "pending-one", 2)
                pending_token = token_for(x, first)
                pending_next, _ = read(x, "pending-one-next", 2, token=pending_token)
            with tx(db):
                if tag == "pending":
                    add_groups(db, [(f"g{i}", LATER, AT, True, True) for i in range(1000)])
                else:
                    rows = []
                    for i in range(1000):
                        variant = "read"
                        start, end = T, None
                        if tag == "rejected":
                            # Half past, half strictly before T but still in the future.
                            start = AT if i % 2 else "2026-09-09T23:59:30Z"
                            variant = ("revoked", "stale", "wrong", "missing")[(i // 2) % 4]
                        elif tag == "later":
                            start = LATER
                        elif tag == "expired":
                            start, end = AT, BEFORE
                        rows.append((tag + str(i), x.extra[1 + i % 8], SELF if i % 3 else GROUP, start, end, variant))
                    batch(db, rows)
            assert epoch(x) == fixed
            w.old.analyze(x)
            if tag in ("pending", "ties"):
                token = pending_token
                nxt, b = read(x, tag + "-carry", 2, token=token)
                assert nxt == pending_next
                assert read(x, tag + "-first", 2)[0] == first
                assert read(x, tag)[0] == base[100]
            else:
                nxt, b = read(x, tag + "-carry", 1, token=token)
                assert nxt == base["next"]
                pages(x, tag, base)
            assert all(p["member_hit"] == 1 and p["visits"] == 0 for p in b.passes)
            x.clock = T
            read(x, tag + "-stale", 2 if tag in ("pending", "ties") else 1, token=token, expected="access_changed")
            if tag != "ties":
                _, b = read(x, tag + "-now")
                assert all(p["owner_reads"] == 1 for p in b.passes)
                assert b.transition == (LATER if tag in ("later", "pending") else None)
            else:
                assert len(oracle(db, T)["grants"]) == 1001
                read(x, "ties-overflow", expected="capacity_exceeded")
            x.clock = BEFORE
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def end_member(db, mid):
    assert (
        db.execute(
            """UPDATE subject_memberships SET status='ended',ends_at_utc=?,
                      current_revision=current_revision+1 WHERE membership_id=? AND status='active'""",
            (T, mid),
        ).rowcount
        == 1
    )
    member_heads(db, [mid])


def revoke(db, ref):
    assert (
        db.execute(
            """UPDATE access_grants SET status='revoked',current_revision=current_revision+1
                      WHERE grant_id=? AND status='active'""",
            (ref,),
        ).rowcount
        == 1
    )
    revisions(db, [ref])


def slot_set(db):
    return {tuple(r) for r in db.execute("SELECT * FROM ob_slot")}


def rights(x, tag, count, ids, deadline, limit=100):
    r, b = read(x, tag, limit)
    assert b.transition == deadline and all(p["visits"] == count for p in b.passes)
    if limit == 100:
        assert {e["item_id"] for e in r["entries"]} == set(x.ids + list(ids))
    return r


def delta():
    with fixture(8, True) as x:
        db = x.db
        a, b, c, d = x.extra[:4]
        with tx(db, True):
            add_groups(db, [("guest", T, AT, True, True), ("inactive", AT, AT, True, False)])
            batch(
                db,
                [
                    ("finite", a, SELF, AT, T, "read"),
                    ("second", a, GROUP, AT, None, "edit"),
                    ("redundant", x.ids[0], SELF, AT, None, "read"),
                    ("temp", b, SELF, T, AFTER, "read"),
                    ("member", c, ("subject_group", "guest"), AT, None, "edit"),
                    ("ignored", d, ("subject_group", "inactive"), AT, None, "read"),
                    ("later", d, SELF, LATER, None, "read"),
                ],
            )
        w.old.analyze(x)
        rights(x, "overlap", 3, [a], T)
        t = token_for(x, rights(x, "overlap-first", 3, [a], T, 1))
        read(x, "overlap-race", 1, race=lambda: setattr(x, "clock", T), expected="access_changed")
        read(x, "overlap-stale", 1, token=t, expected="access_changed")
        rights(x, "overlap-at", 4, [a, b, c], AFTER)
        x.clock = AFTER
        rights(x, "after-expiry", 3, [a, c], LATER)

        # Real epoch advance on committed mutations. A rollback must
        # restore canonical eligibility, postings, epoch and old proof.
        before = (slot_set(db), epoch(x), oracle(db, AFTER))
        page = rights(x, "rollback-first", 3, [a, c], LATER, 1)

        class Abort(Exception):
            pass

        try:
            with tx(db):
                end_member(db, "guest-owner")
                revoke(db, "second")
                db.execute("UPDATE ledger_access_state SET access_epoch=access_epoch+1")
                assert not db.execute("SELECT 1 FROM ob_slot WHERE ref IN ('guest-owner','second')").fetchone()
                assert len(oracle(db, AFTER)["grants"]) == 1
                raise Abort
        except Abort:
            pass
        assert before == (slot_set(db), epoch(x), oracle(db, AFTER))
        read(x, "rollback-next", 1, token=page["next_cursor"])

        def commit():
            with tx(db, True):
                end_member(db, "guest-owner")
                revoke(db, "second")

        read(x, "revoke-race", 1, race=commit, expected="access_changed")
        read(x, "revoke-stale", 1, token=page["next_cursor"], expected="access_changed")
        rights(x, "revoked", 1, [], LATER)
        assert not db.execute("PRAGMA foreign_key_check").fetchall()

    # Separate cases: pending membership alone (no qualifying grants);
    # directory-only group timing must not leak into item scope.
    for adopted in (True, False):
        with fixture(5, True) as x:
            db = x.db
            with tx(db, True):
                add_groups(db, [("new", T, AT, adopted, True)])
                batch(db, [("guest-item", x.extra[0], ("subject_group", "new"), AT, None, "edit")])
            tag = "adopted" if adopted else "directory"
            first = rights(x, tag, 0, [], T, 1)
            token = token_for(x, first)
            _, meter = read(x, tag + "-basic", mode="basic")
            assert meter.transition == (T if adopted else None)
            x.clock = T
            read(x, tag + "-old", 1, token=token, expected="access_changed")
            rights(x, tag + "-at", int(adopted), x.extra[: int(adopted)], None)


def pressure():
    # Fix current authority, transition times and epoch within each key
    # count. No hidden relationships. Add permission volume before then
    # after refreshing stats. Compare even the issued token on success.
    for k in range(6, 13):
        with fixture(30) as x:
            db = x.db
            with tx(db):
                add_groups(db, [("pending", LATER, AT, True, True)])
                batch(db, [("first", x.extra[0], SELF, T, None, "read")])
            with tx(db, True):
                add_groups(db, [(f"extra{i}", AT, AT, True, True) for i in range(2, k)])
            fixed = epoch(x)
            first = None
            for scale in ("one", "frozen", "many"):
                if scale == "frozen":
                    with tx(db):
                        add_groups(db, [(f"more{i}", LATER, AT, True, True) for i in range(1000)])
                        batch(db, [("more" + str(i), x.extra[1], SELF, LATER, None, "read") for i in range(1000)])
                if scale != "frozen":
                    w.old.analyze(x)
                assert epoch(x) == fixed and oracle(db, BEFORE)["deadline"] == T
                tag = f"k{k}-{scale}"
                if scale != "one" and first:
                    page, _ = read(x, tag + "-carry", 1, expected=("ok", "capacity_exceeded"), token=first["next_cursor"])
                    if page:
                        assert page["entries"][0]["item_id"] == x.ids[1]
                r, b = read(x, tag, 1, expected=("ok", "capacity_exceeded"))
                if not r:
                    assert b.steps["core"] > 75000
                elif first:
                    assert r == first
                else:
                    first = r


def plans():
    """Execution vs compilation, not a reservation for the whole pager."""
    import os

    import native_cost as nc

    with fixture(4) as x:
        db = x.db
        print(f"SQLite {sqlite3.sqlite_version}, STAT4:", db.execute("SELECT sqlite_compileoption_used('ENABLE_STAT4')").fetchone()[0])
        with tx(db):
            add_groups(db, [(f"g{i}", LATER, AT, True, True) for i in range(1000)])
            batch(db, [("n" + str(i), x.extra[0], SELF, T, None, "read") for i in range(1000)])
            batch(db, [("x" + str(i), x.extra[1], SELF, AT, None, "wrong") for i in range(1000)])
            batch(db, [("cur", x.extra[0], SELF, AT, T, "edit")])
        print(
            "grant postings per open grant starting at T (includes start):",
            db.execute("SELECT COUNT(*) FROM ob_slot WHERE ref='n0'").fetchone()[0],
        )
        assert db.execute("SELECT COUNT(*) FROM ob_slot WHERE ref LIKE 'x%'").fetchone()[0] == 0
        mid = db.execute("SELECT membership_id FROM subject_memberships WHERE subject_id='owner' AND group_id='group'").fetchone()[0]
        now = ib.second(BEFORE)
        for stats in (False, True):
            if stats:
                w.old.analyze(x)
            h = nc.P()
            nc.check(nc.open_ro(os.fsencode(x.path), nc.c.byref(h), 1, None))
            try:
                nc.meter(h, "SELECT 1 FROM ob_slot LIMIT 1", [])

                def check(label, sql, args, rows, h=h, stats=stats):
                    plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + sql, args)]
                    assert all("SCAN " not in s or any(k in s for k in ("SCAN d", "SCAN c", "CONSTANT")) for s in plan), plan
                    compile_ticks, first, second = nc.meter(h, sql, args)
                    assert first[0] == second[0] == rows
                    print(
                        label,
                        "stats=" + str(stats),
                        "compile=" + str(compile_ticks),
                        "rows/ticks/VM/reprepare/fullscan",
                        first,
                        second,
                        "; ".join(plan),
                    )

                for label, key, expected in [("present", SELF, 1), ("miss", GROUP, 0)]:
                    check("future-" + label, ib.NEXT, (*key, now), expected)
                    check("point-" + label, ib.POINT.format(101), (*[now >> i for i in range(ib.DEPTH)], *key), expected)
                at = ib.second(T)
                check("overflow", ib.POINT.format(99), (*[at >> i for i in range(ib.DEPTH)], *SELF), 99)
                check("active-members", ib.MEMBERS.format(101), ("member", "owner", now), 1)
                check("pending-members", ib.NEXT, ("member", "owner", now), 1)
                check("grant", ib.G_CHECK.format("(?)"), ("cur",), 1)
                check("member", ib.M_CHECK.format("(?)"), (mid,), 1)
            finally:
                nc.check(nc.close(h))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("pairs", "small", "stress", "delta", "pressure", "plans", "all"))
    choice = parser.parse_args().case
    if choice == "plans":
        plans()
        return
    WRITER.writerow(["case", "roots", "limit", "outcome", "proofs", "core_total", "optional_total", "deadline", *FIELDS])
    if choice in ("pairs", "all"):
        pair(46, 1)
        pair(40, 7)
    if choice in ("small", "all"):
        for n in (1, 7):
            pair(8, n, True)
    if choice in ("stress", "all"):
        stress()
    if choice in ("delta", "all"):
        delta()
    if choice in ("pressure", "all"):
        pressure()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    main()
