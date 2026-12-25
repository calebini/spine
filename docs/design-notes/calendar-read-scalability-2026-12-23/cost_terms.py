"""SPINE-112 shadow accounting. Not an admissible release rule."""

from math import ceil
from unittest.mock import patch

from cost_budget import terms
from cost_gate import execute, ob, start, trial, w, work


def reserve(n, k, h, d, y):
    # Sensitivity: fully occupied trial schema including +32 seal and
    # expiry objects, ordinary stat1 only. Fixed/prepare terms remain trial
    # assumptions (not SQLite guarantees). Allow the terminal grant witness.
    c = trial.ceilings(n, k, h)
    c["common"] = 12 * 633 + 5 * 455 + 46 + 322
    c["member"] = 168 + 101 * (k - 1)
    c["grant"] = 728 * k + 96 + 216 * h + 5
    pairs = (k - 1 + d) * y
    c["shared"] = 168 + 101 * d + 51 * ceil(pairs / 100) + 26 * pairs
    fixed = sum(c[a] for a in ("common", "member", "grant", "shared"))
    return (fixed + c["ranges"] + c["roots"], fixed + c["release"])


def corrected(name, k, n, h, d, db, b):
    # Compare to whole phases and separate raw components. Do not refund
    # misses. No production admission is based on this calculation.
    cap = reserve(n, k, h, d, 3)
    print(
        "SHADOW",
        name,
        "old",
        sum(b.ceil),
        "changed",
        *cap,
        sum(cap),
        "pairs,rows",
        *[(p["directory_pairs"], p["directory_hits"]) for p in b.passes],
    )
    for i, phase in enumerate(b.passes):
        assert phase["directory_pairs"] == 3 * (k - 1 + d)
        assert phase["member_hit"] == k - 1 + d
        actual = sum(max(r[3], (r[2] or 0) + (r[4] or 0)) for r in db.log if r[0] == i + 1 and r[1] == "core")
        if actual > cap[i]:
            print("UNDER", name, i, actual, cap[i])


def directory():
    for extra in (10, 31, 32, 35, 36):
        with ob.fixture(5, True) as x:
            work.seed(x, 2)
            start(x)
            with ob.tx(x.db):
                ob.add_groups(x.db, [(f"aux{i}", ob.AT, ob.AT, False, True) for i in range(extra)])
            w.old.analyze(x)
            tag = f"multi/{extra}"
            p, b, db = execute(x, tag, expect="ok" if extra <= 35 else "capacity_exceeded")
            if p:
                ref = work.truth(x)
                assert [r["rights"] for r in b.passes] == [ref[0], ref[0]] and b.dir_checks == [ref[1], ref[1]]
                assert b.proof_rows == 2 * (15 + extra)
                terms(tag, db, b, 6, 2, 3)
                corrected(tag, 2, 6, 3, 1 + extra, db, b)
            else:
                assert b.proof_rows > 100 or b.passes[-1]["member_hit"] > 100 - b.proof_rows
    for k in (12, 16, 18):
        n = 20 if k >= 16 else 31
        with ob.fixture(n - 1, True) as x:
            work.seed(x, k)
            start(x)
            w.old.analyze(x)
            tag = f"budget/{n}/{k}"
            p, b, db = execute(x, tag)
            work.validate(x, b, p, work.truth(x))
            corrected(tag, k, n, 3, 1, db, b)
            original = trial.old.linkcost

            def revised(key, num, emits=0, original=original):
                return 64 * ceil(num / 100) + 45 * num if key == "verify" else original(key, num, emits)

            with patch.object(trial.old, "linkcost", revised):
                for i, token in enumerate((None, p["next_cursor"])):
                    q, b, db = execute(x, tag + f"/check{i}", cursor=token)
                    work.validate(x, b, q, work.truth(x))
                    assert i or q == p
