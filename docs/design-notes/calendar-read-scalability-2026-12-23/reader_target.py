"""SPINE-112: replay the locally validated bounded SQL traces, not HTTP.

Supply only the digest-verified reader_target_bundle.py archive on stdin.
No caller-supplied DB path. Run under isolated stdlib Python with -I -B.
"""

import argparse
import contextlib
import hashlib
import io
import json
import os
import platform
import resource
import signal
import sqlite3
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

TARGET = "2024-01-30 16:01:20 e876e51a0ed5c5b3126f52e532044363a014bc594cfefa87ffb5b82257ccalt1"
MIB = 1024**2
PLANS = set()


def digest(rows):
    return hashlib.sha256(json.dumps([tuple(row) for row in rows], separators=(",", ":")).encode()).hexdigest()


class Meter:
    def __init__(self):
        self.steps = Counter()
        self.optional = 0
        self.phase = "core"
        self.interrupted = False

    def progress(self):
        self.steps[self.phase] += 1
        self.optional += self.phase == "optional"
        self.interrupted = self.steps["core"] > 75000 or self.optional >= 12500 or self.steps["optional"] > 25000
        return int(self.interrupted)


def component(tx, lane, q, args):
    if lane == "optional":
        for prefix, name in (("WITH q(id,k,o,s)", "owner"), ("WITH q(s,t)", "pair"), ("WITH q(id)", "verify")):
            if q.startswith(prefix):
                return name
        return "people"
    if "ob_slot" in q or q.startswith("WITH chosen("):
        if q.startswith("WITH chosen(gid,person)") or "directory" in args or args == ["directory-owner"]:
            return "shared"
        if "subject_membership_revisions" in q or "member" in args:
            return "member"
        return "grant"
    if q.startswith("WITH q("):
        return "ranges"
    if q.startswith("WITH drive("):
        return "roots" if tx == 1 else "release"
    return "common"


def assess(db, program):
    costs = [Counter(), Counter()]
    issues = set()
    stats = Counter()
    for tx, lane, prep, total, vm, replan, scan, rows, sql, args in db.log:
        q = " ".join(sql.split())
        key = component(tx, lane, q, list(args))
        costs[tx - 1][key] += total
        stats[f"{lane}{tx}"] += total
        if q.startswith("PRAGMA"):
            stats["setup"] += total
        if vm is None:
            continue
        stats["vm"] += vm
        stats["replan"] += replan
        meta = q.startswith("SELECT type,name,sql")
        stats["load" if meta else "prepare"] += prep
        if meta:
            if total - vm > 6520 or vm > 3024 or rows > 602:
                issues.add("cold")
        elif scan or replan:
            issues.add(f"{key}:scan={scan}:replan={replan}")
        if total != vm + prep:
            stats["delta"] += total - vm - prep
        if key in ("owner", "verify", "pair"):
            width, base, per, hit = {"owner": (4, 48, 14, 9), "verify": (1, 64, 42, 0), "pair": (2, 139, 10, 10)}[key]
            cap = base + per * (len(args) // width) + hit * rows
            if total > cap:
                issues.add(f"{key}-batch+{total - cap}")
    for i, cost in enumerate(costs):
        for name, val in cost.items():
            cap = program["caps"][name]
            if val > cap:
                issues.add(f"{i + 1}:{name}+{val - cap}")
        if stats[f"core{i + 1}"] > program["reserve"][i]:
            issues.add(f"core{i + 1}")
    if sum(costs[0][name] for name in ("owner", "pair", "verify")) > program["prior"]:
        issues.add("link-total")
    return stats, ";".join(sorted(issues)) or "-"


def replay(wal, api, path, writer, program, python, refresh):
    meter = Meter()
    db = wal.Python(api, path, meter, factory=sqlite3.Connection) if python else wal.Native(api, path, meter)
    error = "-"
    try:
        # Traces contain the final SQL after pin(), not its input.
        with patch.object(wal.native, "pin", lambda sql, args: sql):
            for tx, lane, sql, args, expected in program["trace"]:
                if tx != db.phase:
                    assert not db.in_transaction and tx == db.phase + 1
                    if tx == 2 and refresh:
                        writer.execute("ANALYZE")
                    db.phase = tx
                    meter.optional = 0
                meter.phase = lane
                assert sql.lstrip().startswith(("SELECT", "WITH", "BEGIN", "PRAGMA", "COMMIT", "ROLLBACK"))
                try:
                    rows = db.execute(sql, args)
                except sqlite3.OperationalError:
                    if not meter.interrupted:
                        raise
                    error = "interrupt"
                    break
                if "FROM sqlite_schema" in sql:
                    # Only generated statistics objects differ. Meter the whole scan.
                    rows = [r for r in rows if r[1] not in ("sqlite_stat1", "sqlite_stat4")]
                if digest(rows) != expected:
                    error = "mismatch:" + component(tx, lane, " ".join(sql.split()), args)
                    break
        if error == "-":
            assert not db.in_transaction and not db.total_changes
    finally:
        if db.in_transaction:
            meter.phase = "core"
            db.execute("ROLLBACK")
        db.finish()
    assert sum(row[3] for row in db.log) == db.ticks
    stats, issues = assess(db, program)
    # Compare per-statement callback counts. Interrupted native steps
    # can expose partial driver rows; fetchall discards those on error.
    return error, stats, issues, db.tail, [(r[0], r[1], r[3]) for r in db.log]


def plans(db, trace, tag):
    for tx, lane, sql, args, _ in trace:
        q = " ".join(sql.split())
        if not q.startswith(("WITH", "SELECT")):
            continue
        key = component(tx, lane, q, args)
        short = q[:25]
        if (tag, key, short) in PLANS or key in ("common", "people") and not q.startswith(("WITH", "SELECT * FROM (SELECT item_id")):
            continue
        PLANS.add((tag, key, short))
        plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + sql, args)]
        code = [r[1] for r in db.execute("EXPLAIN " + sql, args)]
        ops = Counter(op for op in code if op in ("Next", "Prev", "OpenEphemeral", "SeekGE", "SorterOpen", "IdxGT", "Yield"))
        print("PLAN", tag, key, short, dict(ops), "; ".join(dict.fromkeys(plan))[:750])


def run_case(wal, api, path, db, k, case, programs, pages):
    for page in pages:
        program = programs[page]
        stats = db.execute("SELECT COUNT(*) FROM sqlite_schema WHERE name='sqlite_stat1'").fetchone()[0]
        if stats:
            stats = db.execute("SELECT COUNT(*) FROM sqlite_stat1").fetchone()[0]
        if page == "first" and k == 18 and case in ("plain", "pending"):
            # Use a distinct read-only handle with QPSG, like the reader.
            with contextlib.closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, cached_statements=0)) as aux:
                aux.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_QPSG, True)
                plans(aux, program["trace"], case)
        native = replay(wal, api, path, db, program, False, case == "reload")
        err, t, issues, tail, calls = native
        parity = "-"
        if case != "reload":
            check = replay(wal, api, path, db, program, True, False)
            parity = "same" if check[0] == err and check[3:] == native[3:] else "DIFF"
        print(
            "ROW",
            k,
            case,
            page,
            program["n"],
            program["h"],
            program["proof"],
            program["expected"],
            program["link"],
            stats,
            t["core1"],
            t["core2"],
            t["optional1"],
            t["optional2"],
            t["setup"],
            t["load"],
            t["prepare"],
            t["vm"],
            t["replan"],
            t["delta"],
            tail,
            sum(program["reserve"]),
            err,
            issues,
            parity,
            flush=True,
        )


def apply(db, tag, delta):
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("PRAGMA defer_foreign_keys=ON")
        for table, rows in delta.items():
            assert table.isidentifier()
            if not rows:
                assert table == "ob_slot" and tag == "rejected"
                continue
            db.executemany(f"INSERT INTO {table} VALUES(" + ",".join("?" * len(rows[0])) + ")", rows)
        if tag == "opaque":
            for table in ("calendar_neighbor", "coordination_item_relations"):
                db.execute(f"DELETE FROM {table} WHERE relation_id LIKE 'out-%' OR relation_id LIKE 'in-%'")


def experiment(root, z, target):
    sys.path.insert(0, str(root))
    import reader_wal as wal

    api = wal.engine("linked")
    with contextlib.closing(sqlite3.connect(":memory:")) as meta:
        source = meta.execute("SELECT sqlite_source_id()").fetchone()[0]
        print("BUILD", platform.machine(), sys.version.split()[0], sqlite3.sqlite_version, source, "STAT4", int(api.stat4))
        print("OPTIONS", " ".join(row[0] for row in meta.execute("PRAGMA compile_options")))
        assert api.version == sqlite3.sqlite_version
        if target:
            assert sys.version_info[:3] == (3, 12, 3) and api.version == "3.45.1" and source == TARGET and not api.stat4
    print(
        "ROW k variant page n grants local_proofs local_status local_links stat1 A R OA OR "
        "setup load prep VM replan delta tail cap status gaps python"
    )
    for k in (2, 11, 12, 13, 18, 19, 16):
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            path = Path(tmp) / "example.sqlite"
            path.write_bytes(z.read(f"{k}.sqlite"))
            programs, deltas = json.loads(z.read(f"{k}.json"))
            with contextlib.closing(sqlite3.connect(path, isolation_level=None)) as db:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("PRAGMA temp_store=MEMORY")
                db.execute("PRAGMA wal_autocheckpoint=0")
                assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
                assert db.execute("PRAGMA user_version").fetchone()[0] == 0
                db.execute("PRAGMA user_version=112")
                assert Path(str(path) + "-wal").stat().st_size > 32 and Path(str(path) + "-shm").is_file()
                assert int.from_bytes(path.read_bytes()[60:64], "big") == 0
                assert not db.execute("PRAGMA foreign_key_check").fetchone()

                def run(case, pages, db=db, k=k, path=path, programs=programs):
                    assert not db.in_transaction
                    run_case(wal, api, path, db, k, case, programs, pages)

                pair = [s for s in ("first", "next") if s in programs]
                run("plain", pair)
                if k == 18:
                    run("reload", ["first"])
                db.execute("ANALYZE")
                run("seed", pair)
                for tag, delta in deltas.items():
                    apply(db, tag, delta)
                    run(tag + "-prior", pair)
                    db.execute("ANALYZE")
                    run(tag, pair)
                if "stale" in programs:
                    run("deadline", ["stale", "refresh"])
                assert not db.execute("PRAGMA foreign_key_check").fetchone()
                print("WAL", k, "checked, FK clean, max MiB", round(sum(p.stat().st_size for p in Path(tmp).iterdir()) / MIB, 2))


def abort(*_):
    raise TimeoutError("bounded experiment aborted")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--linked", required=True, action="store_true")
    parser.add_argument("--target", action="store_true")
    parser.add_argument("digest")
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
        raise RuntimeError("Run isolated -I -B with assertions")
    os.umask(0o077)
    for sig in (signal.SIGALRM, signal.SIGXCPU, signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, abort)
    signal.alarm(120)
    if args.target:
        resource.setrlimit(resource.RLIMIT_CPU, (30, 40))
        resource.setrlimit(resource.RLIMIT_FSIZE, (64 * MIB, 64 * MIB))
        resource.setrlimit(resource.RLIMIT_AS, (384 * MIB, 384 * MIB))
    payload = sys.stdin.buffer.read(12 * MIB + 1)
    assert len(payload) <= 12 * MIB and hashlib.sha256(payload).hexdigest() == args.digest
    modules = {"setup_native.py", "reader_wal.py"}
    with zipfile.ZipFile(io.BytesIO(payload)) as z, tempfile.TemporaryDirectory(prefix="spine112-wal-", dir="/tmp") as tmp:
        root = Path(tmp)
        info = os.statvfs(root)
        assert info.f_bavail * info.f_frsize > 512 * MIB and root.stat().st_mode & 0o077 == 0
        assert set(z.namelist()) == modules | {f"{k}.{ext}" for k in (2, 11, 12, 13, 16, 18, 19) for ext in ("json", "sqlite")}
        assert sum(f.file_size for f in z.infolist()) < 80 * MIB
        for name in modules:
            (root / name).write_bytes(z.read(name))
        os.chdir(root)
        try:
            experiment(root, z, args.target)
        finally:
            os.chdir("/")
    assert not root.exists()
    print("CLEAN private scratch removed")


if __name__ == "__main__":
    main()
