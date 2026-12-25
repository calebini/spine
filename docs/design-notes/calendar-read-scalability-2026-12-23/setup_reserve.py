"""Trial fixed reservations for the setup experiment ONLY, not general planner constants.

UTC point fixtures: n admitted roots with one anchor each, one managed
role, d=0/1 bare in-window edge, k owner keys incl caller, no current grants,
one shared target, all current caller groups adopted. QPSG, exact cold
schema (600 rows + stat1/4), clean analyzed or unanalysed files.
"""

from collections import Counter
from contextlib import contextmanager
from unittest.mock import patch

import measurement
from plans import reserve as original
from snapshot_window import calendar_read

from spine.web import calendar_people
from spine.web.read_contracts import read_error

# Reader 3.51.0 without STAT4: 602 x 7 cold schema + up to 452 x 5
# table/index statistics + fixed work. Re-reserve even on release.
COLD = 6520


def costs(n, k):
    m = k - 1
    common = COLD + 3300  # schema pass 5x602+7, PRAGMAs, admission, BEGIN/end
    member = 168 + 82 * m  # 46+5m started, 49 next, 24+75m canonical
    grant = 728 * k  # 39 misses x 16 + 13, prepare <=40; next <=21+32
    shared = 136 + 27 * m  # separate empty lane + next and m exact target pairs
    # Guard each range incl one possible extra hit. Core has no
    # post-filtered/overlap hits or recurrence in these fixed shapes.
    ranges = 2 * (48 + 12 * k) + 224 + 23 * k + 5 * n + 64 * ((39 * k + 99) // 100) + 20 * 39 * k + 48 + 40 * n + 32
    roots = 128 + 94 * n + 48 + 24 * n
    release = 48 + 28 * n
    return dict(common=common, member=member, grant=grant, shared=shared, ranges=ranges, roots=roots, release=release)


def ceilings(n, k):
    c = costs(n, k)
    fixed = sum(c[a] for a in ("common", "member", "grant", "shared"))
    return fixed + c["ranges"] + c["roots"], fixed + c["release"]


def prior(n):
    # Managed role seeks for n versions, one row and one eligible label.
    # All membership lookups, including D-02, go on the core meter.
    return 100 + 25 * n


def linkcost(name, keys, emits=0):
    # Two programs only. Owner: coroutine <=13 fixed +14/key +9/hit;
    # <=32 prepare. Verify: <=24 fixed +42/key, <=32 prepare.
    if name not in ("owner", "verify"):
        return original(name, keys, emits)
    return (48 if name == "owner" else 64) * ((keys + 99) // 100) + (14 if name == "owner" else 42) * keys + 9 * emits


@contextmanager
def reservation(enforce):
    assemble = calendar_read.assemble_context
    shared = calendar_people._CalendarDirectory._shared

    def scoped(directory, targets):
        b = directory.budget
        assert b.phase == "optional"
        b.phase = "core"
        try:
            return shared(directory, targets)
        finally:
            b.phase = "optional"

    def guard(s, schemas, result, parents, targets):
        b = s.budget
        n, k = len(result.entries), len(b.keys)
        assert not b.shared and not b.count["visits"] and n == b.candidates and not result.unplaced_items
        b.ceil = ceilings(n, k)
        # Exact pre-optional envelope, no credit for a smaller observed
        # debit. Don't promise a page with a known-unfunded release.
        if enforce and sum(b.ceil) > 75000:
            b.refused = True
            raise read_error("capacity_exceeded")
        # Previous optional scopes are reserved, not priced by hidden hits.
        b.room = 12500 - prior(n)
        assemble(s, schemas, result, parents, targets)

    with (
        patch.object(calendar_people._CalendarDirectory, "_shared", scoped),
        patch.object(calendar_read, "assemble_context", guard),
        patch.object(measurement, "reserve", linkcost),
    ):
        yield


def validate(db, b, n, k, edge):
    # Verify each component, not just totals; include prepare, failed
    # probes and finalization. Assembly-only booking counts the extra
    # possible link match even on an empty index.
    c = costs(n, k)
    for i, phase in enumerate(b.passes, 1):
        assert phase["visits"] == 0 and phase["member_hit"] == k - 1
        assert phase["point_seek"] == 39 * k and phase["next_seek"] == k + 2
        core = Counter()
        opt = Counter()
        for tx, lane, prep, total, vm, replan, scan, rows, sql, args in db.log:
            if tx != i:
                continue
            q = " ".join(sql.split())
            if q.startswith("SELECT type,name,sql"):
                # If schema cookie changed, reprepare/reload appears in
                # execution callbacks, not initial prepare or VM_STEP.
                assert replan in (0, 1) and (not replan or tx == 2)
                assert rows <= 602 and prep <= total - vm <= COLD and vm <= 3024
            else:
                assert not replan and total == vm + prep, (q, vm, prep, total)
                assert not scan, (q, scan)
            if lane == "optional":
                if q.startswith("WITH q(id,k,o,s)"):
                    assert prep <= 32 and total <= linkcost("owner", len(args) // 4, rows)
                    opt["owner"] += total
                elif q.startswith("WITH q(id)"):
                    assert prep <= 32 and total <= linkcost("verify", len(args))
                    opt["verify"] += total
                else:
                    opt["people"] += total
            elif "ob_slot" in q or q.startswith("WITH chosen("):
                if q.startswith("WITH chosen(gid)") or "directory" in args:
                    core["shared"] += total
                elif q.startswith("WITH chosen(id)") or "member" in args:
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
        assert core <= Counter(c), (core, c)
        assert not core["release" if i == 1 else "roots"]
        assert opt["people"] <= prior(n)
        assert opt["owner"] <= linkcost("owner", 2 * k * n, 2 * edge + 1) if i == 1 else not opt["owner"]
        assert opt["verify"] <= linkcost("verify", edge)
        # Compare policy with a fixed upper bound, not actual outcome.
        if i == 1:
            ok = prior(n) + linkcost("owner", 2 * k * n, 1 + 2 * edge) + linkcost("verify", edge) < 12500
            assert bool(phase["link_vm"]) == ok, (ok, phase)
        else:
            assert prior(n) + linkcost("verify", edge) < 12500
        assert phase["core"] <= b.ceil[i - 1]
