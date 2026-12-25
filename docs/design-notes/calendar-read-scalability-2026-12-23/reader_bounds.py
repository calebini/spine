"""Fixture component checks for the non-STAT4 native counter only."""

from collections import Counter

import setup_reserve as old
from reader_trial import ceilings, prior


def verify(db, b):
    n, k, h = b.candidates, len(b.keys), b.passes[0]["visits"]
    allowed = ceilings(n, k, h)
    for i, phase in enumerate(b.passes, 1):
        core = Counter()
        opt = Counter()
        for tx, lane, prep, total, vm, replan, scan, rows, sql, args in db.log:
            if tx != i:
                continue
            q = " ".join(sql.split())
            if q.startswith("SELECT type,name,sql"):
                assert replan in (0, 1) and (not replan or tx == 2)
                assert rows <= 602 and prep <= total - vm <= old.COLD and vm <= 3024
            else:
                assert not replan and total == vm + prep and not scan, (q, prep, total, vm, replan, scan)
            if lane == "optional":
                for prefix, kind, width in [("WITH q(id,k,o,s)", "owner", 4), ("WITH q(s,t)", "pair", 2), ("WITH q(id)", "verify", 1)]:
                    if q.startswith(prefix):
                        assert total <= old.linkcost(kind, len(args) // width, rows)
                        opt[kind] += total
                        break
                else:
                    opt["people"] += total
            elif "ob_slot" in q or q.startswith("WITH chosen("):
                if (
                    q.startswith("WITH chosen(gid,person)")
                    or "directory" in args
                    or ("subject_membership_revisions" in q and args == ("directory-owner",))
                ):
                    core["shared"] += total
                elif "subject_membership_revisions" in q or "member" in args:
                    core["member"] += total
                else:
                    core["grant"] += total
            elif q.startswith("WITH q("):
                core["ranges"] += total
            elif q.startswith("WITH drive("):
                core["roots" if tx == 1 else "release"] += total
            else:
                core["common"] += total
        assert sum(core.values()) == phase["core"] and sum(opt.values()) == phase["optional"]
        assert core <= Counter(allowed), (core, allowed)
        assert not core["release" if i == 1 else "roots"]
        assert phase["core"] <= b.ceil[i - 1]
        assert opt["people"] <= prior(n), (opt, n)
        if i == 1:
            assert opt["owner"] <= old.linkcost("owner", 2 * n * k, 4)
            assert opt["pair"] <= old.linkcost("pair", 2 * n * len(b.shared), 2)
            assert opt["owner"] + opt["pair"] + opt["verify"] <= phase["reserved"]
        else:
            assert not opt["owner"] and not opt["pair"]
        assert opt["verify"] <= old.linkcost("verify", 2)
