"""SPINE-112 disposable only: distribute future witnesses across hidden pairs.
D-02, labels, access epoch and aggregate transitions stay fixed before T.
"""

import io
import sqlite3
import tempfile
from contextlib import closing, contextmanager, redirect_stdout
from functools import partial
from pathlib import Path
from unittest.mock import patch

import cost_generation as gen
import cost_priced as prices
import cost_reservation as lab
from cost_generation import co, el, fence, ob, r, reuse, work
from setup_native import Reader

# No field of a future member except the earliest date leaves the VM.
DATES = (
    "SELECT starts_at_utc,CASE WHEN starts_at_utc<=?3 THEN rowid END"
    + lab.TABLE
    + lab.KEY
    + ">="
    + lab.LOW
    + " AND "
    + lab.BOUND
    + lab.ORDER
    + " LIMIT 2"
)
BY_ROW = "SELECT * FROM subject_memberships WHERE rowid=?"
# Compact comparator only. Verify each plan offline. Not a data-dependent
# dispatch rule or a substitute for proving the plan across allowed states.
POINT = DATES.split(" WHERE ")[0] + " WHERE group_id=?1 AND status='active' AND subject_id=?2" + lab.ORDER + " LIMIT 2"


def ordered(db, args):
    rows = []
    for date, ref in db.execute(r.LIVE, args):
        if date > args[2]:
            assert ref is None
            return rows, (date,)
        (member,) = db.execute(BY_ROW, (ref,))
        assert (member["group_id"], member["subject_id"], member["status"], member["starts_at_utc"]) == (*args[:2], "active", date)
        rows.append(member)
    return rows, None


@contextmanager
def algorithm(fused):
    query = POINT if fused == "point" else DATES
    with (
        patch.object(r, "LIVE", query if fused else lab.CURRENT),
        patch.object(r, "NEXT", BY_ROW if fused else lab.FUTURE),
        patch.object(Reader, "stop_on_future", query, create=True),
        patch.object(reuse, "uncached", partial(r.shared, debit_current=True, lookup=ordered if fused else None)),
    ):
        yield


def program_price(db, q):
    db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_QPSG, True)
    sample = ("group", "other", ob.AT)
    plan = list(db.execute("EXPLAIN " + q, sample))
    ops = [v[1] for v in plan]
    seek, back, nextpc, end = (ops.index(op) for op in ("SeekGE", "IdxGT", "Next", "Halt"))
    assert plan[seek][5] == ("3" if q == POINT else "4") and plan[back][5] == "3"
    assert plan[seek][3] == plan[back][3] == end == nextpc + 1 and plan[nextpc][3] == back
    assert ops.count("Next") == ops.count("Halt") == ops.count("IdxGT") == ops.count("SeekGE") == 1
    assert ops[nextpc - 2 : nextpc] == ["ResultRow", "DecrJumpZero"] and plan[nextpc - 1][3] == end
    assert plan[0][3] == end + 1 and plan[-1][1:4] == ("Goto", 0, 1)
    if q == POINT:
        # 14 through SeekGE (Init, tail, 1..10); then miss at most
        # IdxGT + Halt, or 6 more through the first future ResultRow.
        # Reset there before stepping Next. A current row can add 9,
        # including a successful Next, plus its separate rowid hit.
        assert ops[:11] == [
            "Init",
            "Noop",
            "Integer",
            "OpenRead",
            "Variable",
            "IsNull",
            "String8",
            "Variable",
            "IsNull",
            "Affinity",
            "SeekGE",
        ]
        assert ops[11:] == [
            "IdxGT",
            "Column",
            "Column",
            "Gt",
            "IdxRowid",
            "Goto",
            "Null",
            "ResultRow",
            "DecrJumpZero",
            "Next",
            "Halt",
            "Transaction",
            "Variable",
            "Goto",
        ]
        assert (plan[14][3], plan[16][3], plan[2][2]) == (17, 18, 2)
    assert set(ops) <= set(
        [
            "Init",
            "Noop",
            "Integer",
            "OpenRead",
            "Variable",
            "String8",
            "IsNull",
            "Affinity",
            "SeekGE",
            "IdxGT",
            "Column",
            "Gt",
            "ElseEq",
            "ZeroOrNull",
            "Goto",
            "Ge",
            "IfNot",
            "Lt",
            "Le",
            "IdxRowid",
            "Null",
            "ResultRow",
            "DecrJumpZero",
            "Next",
            "Halt",
            "Transaction",
        ]
    ), ops
    assert all(v[3] > v[0] for v in plan[:-1] if v[1] in ("Goto", "IfNot", "IsNull", "DecrJumpZero", "Gt", "Ge", "Lt", "Le", "ElseEq"))
    # Full-key lower/prefix upper (or exact prefix), no discarded keys.
    # Every pair can have a future witness; at most one extra visit
    # for each contributing current hit or the stopping duplicate.
    exact = list(db.execute("EXPLAIN " + BY_ROW, (1,)))
    assert [v[1] for v in exact] == ["Init", "OpenRead", "Variable", "SeekRowid"] + ["Column"] * 8 + [
        "ResultRow",
        "Halt",
        "Transaction",
        "Goto",
    ]
    return len(ops) - (nextpc - back), prices.branch(plan, back, nextpc), len(exact)


def audit(db, price, k, j):
    p = k * (3 + j)
    t = k + 1 - j
    if price:
        base, hit, one = price
        cap = (base + hit) * p + (hit + one) * (t + 2)
        if r.LIVE == POINT:
            assert price == (16, 9, 16)
            cap = 20 * p + 25 * (t + 2)
    else:
        cap = 89 * p + 41 * (t + 2)
    fixed = prices.partial_price(k, 0, 3, 3) - 89 * 3 * k - 41 * (k + 3)
    pairs = []
    required = 0
    for phase in (1, 2):
        ran = [row for row in db.log if row[0] == phase and row[8] in (r.LIVE, r.NEXT)]
        if phase == 1:
            pairs = ran
            assert len(ran) == (p + t if price else 2 * p)
        if not db.served and phase == 2:
            # Lower discriminator: identical paired programs in the
            # unchanged second snapshot. Count only the not-yet-started
            # executions, not the interrupted one. No live retry.
            assert len(ran) < len(pairs)
            assert [v[8:] for v in ran] == [v[8:] for v in pairs[: len(ran)]]
            assert all(v[4] == w[4] for v, w in zip(ran[:-1], pairs, strict=False))
            required = sum(row[4] for row in pairs[len(ran) :])
        assert sum(v[4] for v in ran) <= cap
        if r.LIVE == POINT:
            for idx, v in enumerate(ran):
                if v[8] == POINT:
                    hits = sum(row[8] == BY_ROW for row in ran[idx + 1 : idx + 2])
                    assert v[4] <= 20 + 9 * hits
                else:
                    assert v[4] <= 16
        assert all(not v[6] for v in ran)
    return cap, 2 * (fixed + cap), required


def setup(x, k, names):
    original = ob.add_groups
    heads = ob.member_heads

    def add(db, rows):
        # Trade one current membership for each extra label, no more proof rows.
        # Keep a current owner even where that owner isn't a target label.
        db.execute("INSERT INTO subjects VALUES('steward','person','steward','active',?,?)", (ob.AT, ob.AT))

        def assign(db, ids):
            db.executemany(
                "UPDATE subject_memberships SET subject_id='steward' WHERE membership_id=? AND role='owner'",
                [(f"extra{i + 2}-other",) for i in range(len(names))],
            )
            assert db.execute("SELECT COUNT(*) FROM subject_memberships WHERE subject_id='steward'").fetchone()[0] == len(names)
            heads(db, ids)

        with patch.object(ob, "member_heads", assign):
            original(db, rows)

    with patch.object(ob, "add_groups", add):
        work.seed(x, k)
    with ob.tx(x.db, True):
        x.db.executemany("INSERT INTO subjects VALUES(?,'person',?,'active',?,?)", [(s, s, ob.AT, ob.AT) for s in names])
        x.db.executemany(
            "INSERT INTO item_subject_roles VALUES(?,?,1,?,'participant','active',?)",
            [(f"label{i}", x.ids[1], s, ob.AT) for i, s in enumerate(names)],
        )


def subtotal(root, ticket, db, k, j, cap):
    # Independent plan checks for the previously priced grant and caller
    # terms. Replace (do NOT add) the earlier pair certificate. Diagnostics
    # after close, never a production discovery or a refund on a miss.
    with gen.lock(root, gen.SH), closing(sqlite3.connect(gen.admit(root, ticket).as_uri() + "?mode=ro", uri=True)) as inspect:
        inspect.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_QPSG, True)
        total = prep = unknown = 0
        for phase in (1, 2):
            logs = [v for v in db.log if v[0] == phase and v[1] == "core"]
            trace = [v for v in logs if v[8] not in (r.LIVE, r.NEXT)]
            assert sum(v[4] for v in logs if v[8] in (r.LIVE, r.NEXT)) <= cap
            known, gap, *_ = prices.subset(inspect, trace, k, 0, 3, 3)
            total += known - 89 * 3 * k - 41 * (k + 3) + cap
            prep += sum(max(v[2], v[3] - v[4]) for v in logs)
            unknown += gap
        print(
            "PARTIAL",
            j,
            "priced",
            total,
            "unpriced execution",
            unknown,
            "load+prep+excess",
            prep,
            "diagnostic room",
            75000 - total - unknown - prep,
        )


def trial(ref, k, j, *, compact=False):
    names = tuple(f"visitor{i}" for i in range(j))
    n = 42 - 2 * k
    with tempfile.TemporaryDirectory() as td, gen.contender(Path(td).resolve()) as ask, ob.fixture(n - 1, True) as x:
        root = Path(td).resolve()
        setup(x, k, names)
        co.start(x)
        with co.managed(x, ref), fence.cookie(), patch.object(work, "PEOPLE", (*work.PEOPLE, *names)):
            h = el.Writer(x.db)
            original = work.truth(x), ob.epoch(x)
            pager = x.calendar.pager
            population = ["group", "directory", *(f"extra{i}" for i in range(2, k))]
            answers = {}
            for slot in ("a", "b"):
                if slot == "b":
                    r.extra(x, h, [(f"later-{g}-{s}", g, s, ob.T) for g in population for s in names])
                    assert (work.truth(x), ob.epoch(x)) == original
                cache = {}
                with (
                    patch.object(pager, "codec", type(pager.codec)(pager.schemas)),
                    patch.object(pager.pager, "_proofs", type(pager.pager._proofs)()),
                ):
                    for form in ("plain",) if x.api.stat4 else ("plain", "real"):
                        with redirect_stdout(io.StringIO()):
                            ticket = gen.publish(root, x, ref, slot, refresh=form == "real")
                        with (
                            gen.lock(root, gen.SH),
                            closing(sqlite3.connect(gen.admit(root, ticket).as_uri() + "?mode=ro", uri=True)) as db,
                        ):
                            prices.pair(db)
                            bounds = {"point": program_price(db, POINT), True: program_price(db, DATES), False: None}
                            print("TERMS", j, slot, form, bounds)
                        for fused in ("point",) if compact else ("point", True, False):
                            with algorithm(fused):
                                for c in (False, True):
                                    if c:
                                        assert cache["first"]["next_cursor"]
                                    out = io.StringIO()
                                    try:
                                        with redirect_stdout(out):
                                            db = gen.post(x, root, ask, ticket, "shape", cache, cursor=c, stop="sweep")
                                    except BaseException:
                                        print(out.getvalue())
                                        raise
                                    b = db.budget
                                    if db.served:
                                        key = "next" if c else "first"
                                        page = cache[key]
                                        content = {**page, "next_cursor": bool(page["next_cursor"])}
                                        assert answers.setdefault(key, content) == content
                                        assert b.proof_rows == 100
                                        assert all(
                                            p["directory_hits"] == k + 1 - j and p["directory_pairs"] == k * (3 + j) for p in b.passes
                                        )
                                    else:
                                        assert db.core_stop and db.done
                                    terms = gen.costs(db)
                                    pair = [v for v in db.log if v[8] in (r.LIVE, r.NEXT)]
                                    result = audit(db, bounds[fused], k, j)
                                    if compact and db.served and not c and not x.api.stat4:
                                        subtotal(root, ticket, db, k, j, result[0])
                                    print(
                                        "BOUND",
                                        k,
                                        j,
                                        slot,
                                        form,
                                        ("point" if fused == "point" else "ordered" if fused else "two"),
                                        int(c),
                                        int(db.served),
                                        b.proof_rows,
                                        *(t[0] for t in terms),
                                        sum(t[0] for t in terms),
                                        sum(t[2] for t in terms),
                                        sum(r.upper(v) for v in db.log if v[1] == "optional"),
                                        sum(v[4] for v in pair),
                                        db.tail,
                                        *result,
                                        flush=True,
                                    )


def run():
    with el.layout():
        ref = co.reference()
        lab.inventory(ref)
        for j in (4, 7, 8):
            trial(ref, 18, j)
        for j in (8, 16):
            trial(ref, 18, j, compact=True)
