"""Local-only fixture generator. No source database argument; no external calls."""

import argparse
import hashlib
import json
import zipfile
from pathlib import Path
from unittest.mock import patch

import reader_trial as trial
from reader_trial import ob, old, w, wal, work

LAB = Path(__file__).parent
FILES = ("setup_native.py", "reader_wal.py")
NATIVE = wal.Native


def digest(rows):
    return hashlib.sha256(json.dumps([tuple(row) for row in rows], separators=(",", ":")).encode()).hexdigest()


def capture(x, limit, token=None, expect="ok"):
    trace = []

    class Capture(NATIVE):
        def execute(self, sql, args=()):
            rows = super().execute(sql, args)
            tx, lane, *_, final, params = self.log[-1]
            # The WAL wrapper adds the marker itself on both builds.
            assert final != "PRAGMA user_version"
            trace.append((tx, lane, final, params, digest(rows)))
            return rows

    api = wal.engine("linked")
    truth = work.truth(x)
    with wal.image(x, api) as (path, _), patch.object(wal, "Native", Capture):
        page, b, db = trial.request(x, api, path, "linked", truth, limit, token, expect)
    assert len(trace) + len(b.passes) == len(db.log)
    if expect == "ok":
        assert page and len(b.passes) == 2
    if not page and expect == "capacity_exceeded":
        assert b.proof_rows == 101
    n, k, h = len(truth[3]), 1 + len(truth[0]["groups"]), len(truth[0]["grants"])
    caps = trial.ceilings(n, k, h)
    caps.update(
        people=trial.prior(n),
        owner=old.linkcost("owner", 2 * n * k, 4),
        pair=old.linkcost("pair", 2 * n * (n - len(x.ids)), 2),
        verify=old.linkcost("verify", 2),
    )
    link = page["entries"][0]["sections"]["linked_items"]["availability"] if page else "-"
    return dict(
        n=n,
        k=k,
        h=h,
        proof=b.proof_rows,
        expected=expect,
        link=link,
        trace=trace,
        caps=caps,
        prior=b.passes[0]["reserved"],
        reserve=trial.bounds(n, k, h),
    ), page


def programs(x, k):
    expected = "capacity_exceeded" if k == 13 else "ok"
    first, page = capture(x, 1, expect=expected)
    result = {"first": first}
    if not page:
        return result
    token = page["next_cursor"]
    following, nxt = capture(x, 1, token)
    assert page["entries"][0]["item_id"] != nxt["entries"][0]["item_id"]
    result["next"] = following
    if k in (2, 18):
        x.clock = ob.T
        result["stale"], _ = capture(x, 1, token, "access_changed")
        result["refresh"], _ = capture(x, 100)
        x.clock = ob.BEFORE
    return result


def inserts(db, tables, action):
    # Hold the epoch fixed for equivalent counterfactuals only.
    before = {t: {tuple(r) for r in db.execute("SELECT * FROM " + t)} for t in tables}
    action()
    out = {}
    for table in tables:
        delta = []
        for r in db.execute("SELECT * FROM " + table):
            if tuple(r) in before[table]:
                before[table].remove(tuple(r))
            else:
                delta.append(tuple(r))
        assert not before[table]
        out[table] = delta
    return out


def permissions(x):
    def batch(tag):
        with ob.tx(x.db):
            if tag == "pending":
                ob.add_groups(x.db, [(f"pending-{i}", ob.LATER, ob.AT, True, True) for i in range(1000)])
            elif tag == "later":
                ob.batch(x.db, [(f"late-{i}", x.extra[1], ob.SELF, ob.LATER, None, "read") for i in range(1000)])
            else:
                ob.batch(
                    x.db,
                    [
                        (f"reject-{i}", x.extra[2], ob.SELF, ob.AT, None, ["revoked", "missing", "stale", "wrong"][i % 4])
                        for i in range(1000)
                    ],
                )

    for tag in ("rejected", "later", "pending"):
        tables = (
            ["subject_groups", "adopted_access_groups", "subject_memberships", "subject_membership_revisions"]
            if tag == "pending"
            else ["access_grants", "access_grant_revisions", "access_grant_operations"]
        )
        yield tag, inserts(x.db, [*tables, "ob_slot"], lambda tag=tag: batch(tag))


def links(x, hidden):
    def private():
        for i, item in enumerate(hidden):
            w.bare(x, x.ids[0], item, f"out-{i}")
            w.bare(x, item, x.ids[0], f"in-{i}", "depends_on")

    def mixed():
        with ob.tx(x.db):
            x.db.executemany(
                "INSERT INTO coordination_item_relations VALUES(?,?,?,'part_of','active',?,'owner','{ }')",
                [(f"opaque-{i}-{j}", s, t, ob.AT) for i, s in enumerate(x.ids) for j, t in enumerate(x.ids) if s != t and (i, j) != (0, 1)],
            )

    yield "private", inserts(x.db, ["coordination_item_relations", "calendar_neighbor"], private)
    yield "mixed", inserts(x.db, ["coordination_item_relations"], mixed)
    yield "opaque", {}


def make(out):
    with zipfile.ZipFile(out, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as z, patch.object(ob.ib, "G_CHECK", work.CHECK):
        for f in FILES:
            z.write(LAB / f, f)
        for n, k in [(30, 2), (30, 11), (30, 12), (30, 13), (19, 18), (19, 19), (19, 16)]:
            with ob.fixture(n, True) as x:
                work.seed(x, k)
                if k == 16:
                    hidden = ob.catalog.grow(x, 1000, ob.PRIVATE)
                    with ob.tx(x.db):
                        ob.add_groups(x.db, [(f"pending-{i}", ob.LATER, ob.AT, True, True) for i in range(200)])
                        ob.batch(x.db, [(f"expired-{i}", s, ob.GROUP, ob.AT, ob.BEFORE, "read") for i, s in enumerate(hidden)])
                assert not x.db.in_transaction and not x.db.execute("PRAGMA foreign_key_check").fetchone()
                assert not x.db.execute("SELECT 1 FROM sqlite_schema WHERE name LIKE 'sqlite_stat%'").fetchone()
                # Every page, including any free pages, originated in this
                # new disposable fixture. Never serialize a caller-supplied path.
                data = x.db.serialize()
                assert len(data) < 64 * 1024 * 1024
                z.writestr(f"{k}.sqlite", data)
                baseline = work.truth(x), ob.epoch(x)
                deltas = {}
                for tag, rows in links(x, hidden) if k == 16 else permissions(x) if k == 18 else ():
                    assert baseline == (work.truth(x), ob.epoch(x))
                    deltas[tag] = rows
                # The T refresh is after the last pressure addition. Its
                # successor start can differ from the original baseline.
                traces = programs(x, k)
                z.writestr(f"{k}.json", json.dumps([traces, deltas], separators=(",", ":")))
                print(k, len(data), list(traces), list(deltas), flush=True)
    print("synthetic bundle bytes", out.stat().st_size)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--linked", required=True, action="store_true")
    p.add_argument("out", type=Path)
    args = p.parse_args()
    assert __debug__ and args.out.parent.stat().st_mode & 0o077 == 0
    make(args.out)
