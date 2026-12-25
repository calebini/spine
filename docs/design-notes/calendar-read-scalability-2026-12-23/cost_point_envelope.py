"""SPINE-112: replay pressure on compact pair pilot; reject bad plan as evidence, never runtime routing."""

import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import cost_read_envelope as env
from cost_generation import co, el, r
from cost_read_envelope import gen, lab, prices


def check(x, root, ticket, ref):
    with gen.lock(root, gen.SH), closing(sqlite3.connect(gen.admit(root, ticket).as_uri() + "?mode=ro", uri=True)) as db:
        stats = co.env.check_stats(db, ref[1]) if co.env.STATS in co.env.catalog(db) else 0
        try:
            fixed, row, detail = env.program_price(db, env.POINT)
        except (ValueError, AssertionError):
            plan = [v[3] for v in db.execute("EXPLAIN QUERY PLAN " + env.POINT, ("group", "other", "now"))]
            print("POINT NOT CERTIFIED", stats, plan)
            return stats, {}
        if stats == 466:
            print("OUTER FILL point terms", fixed, row, detail, "manifest-only (other programs unqualified)")
            return stats, {}
        return stats, {r.LIVE: fixed + 2 * row, r.NEXT: detail}


def controls(tag, logs, k, a, n):
    for handle in logs:
        for i in (1, 2):
            rows = [v for v in handle.log if v[0] == i and v[8] in (r.LIVE, r.NEXT)]
            assert rows and all(not row[5] and not row[6] for row in rows)
            p = handle.budget.passes[i - 1]
            assert len(rows) == p["directory_pairs"] + p["directory_hits"]


def run():
    with (
        el.layout(),
        env.algorithm("point"),
        patch.object(lab, "metadata", check),
        patch.object(prices, "metadata", check),
        patch.object(lab, "analyze", controls),
        patch.object(prices, "evaluate", controls),
    ):
        ref = co.reference()
        lab.inventory(ref)
        print("TRIAL tag cursor proofs upper(A,R,optional) prep reprepare tail directory_hits")
        for case, n, k, a in (
            ("ties", 6, 18, 0),
            ("raw", 6, 2, 32),
            ("base", 30, 9, 0),
            ("base", 46, 2, 0),
            ("inactive", 20, 11, 0),
            ("reject", 6, 18, 0),
        ):
            with tempfile.TemporaryDirectory() as td, gen.contender(Path(td).resolve()) as ask:
                root = Path(td).resolve()
                if case == "base":
                    prices.basic(ref, root, ask, n)
                else:
                    lab.one(root, ask, ref, case, n, k, a)
