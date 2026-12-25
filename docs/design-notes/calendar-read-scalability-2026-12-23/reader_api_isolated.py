"""Run a trusted, digest-bound reader_api_bundle.py ZIP on stdin. No port or paths supplied."""

import argparse
import contextlib
import hashlib
import importlib.metadata
import io
import os
import platform
import resource
import signal
import sqlite3
import sys
import tempfile
import warnings
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

LAB = "docs/design-notes/calendar-read-scalability-2026-12-23"
MIB = 1024**2


def abort(signum, _frame):
    print("PROBE LIMIT", signal.Signals(signum).name, file=sys.stderr, flush=True)
    raise TimeoutError("probe limit")


def isolated(root):
    def inside(path):
        return Path(path).resolve().is_relative_to(root)

    def guard(event, args):
        if event in {"socket.connect", "socket.bind", "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn"}:
            raise PermissionError(event)
        if event == "sqlite3.connect":
            name = os.fsdecode(args[0])
            if name not in ("", ":memory:"):
                assert inside(unquote(urlsplit(name).path) if name.startswith("file:") else name)
        if event == "open" and not isinstance(args[0], int):
            flags = args[2]
            if flags & (os.O_CREAT | os.O_WRONLY | os.O_RDWR | os.O_TRUNC | os.O_APPEND):
                assert inside(os.fsdecode(args[0]))

    sys.addaudithook(guard)


def run(root, matrix):
    target = not matrix.startswith("smoke")
    sys.path[:0] = [str(root / d) for d in (LAB, "src", "tests", ".")]
    if target:
        # Skip .pth / editable checkouts and sitecustomize under -S.
        assert sys.flags.no_site and sys.version_info[:3] == (3, 12, 3)
        packages = Path(sys.executable).parents[1] / "lib/python3.12/site-packages"
        assert packages.is_dir()
        sys.path.append(str(packages))
    isolated(root)
    with contextlib.closing(sqlite3.connect(":memory:")) as db:
        source, stat4 = db.execute("SELECT sqlite_source_id(),sqlite_compileoption_used('ENABLE_STAT4')").fetchone()
        db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_QPSG, True)
        assert db.getconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_QPSG)
    import flask
    import reader_api
    import reader_target

    import spine

    if target:
        assert source == reader_target.TARGET and sqlite3.sqlite_version == "3.45.1" and not stat4
        assert Path(flask.__file__).is_relative_to(packages)
    assert Path(spine.__file__).is_relative_to(root / "src") and spine.__version__ == "0.17.0"
    print("BUILD", platform.machine(), platform.python_version(), sqlite3.sqlite_version, source, "STAT4", stat4, "QPSG yes")
    print(
        "CANDIDATE",
        spine.__version__,
        *[n + "=" + importlib.metadata.version(n) for n in ("Flask", "Werkzeug", "jsonschema", "referencing", "tickerd")],
    )
    sys.argv = ["reader_api.py", "--linked", "--matrix", matrix]
    with warnings.catch_warnings(record=True) as messages:
        warnings.simplefilter("default")
        if matrix in ("access", "links", "smoke"):
            reader_api.main()
        else:
            import cost_gate

            cost_gate.run(matrix.removeprefix("smoke-"))
        for category in sorted({m.category.__name__ for m in messages}):
            print("WARN", category, sum(m.category.__name__ == category for m in messages), "distinct sites")
    assert all(
        Path(m.__file__).is_relative_to(root)
        for n, m in list(sys.modules.items())
        if n.partition(".")[0] in ("spine", "tests") and getattr(m, "__file__", None)
    )


def main():
    parser = argparse.ArgumentParser()
    tests = (
        "fixed",
        "cost",
        "endpoint",
        "race",
        "shape",
        "seal",
        "edges",
        "owned",
        "skew",
        "location",
        "writers",
        "eligibility",
        "incremental",
        "boundary",
        "threshold",
        "read-ready",
        "read-fence",
        "read-reuse",
        "generation",
        "reservation",
        "priced",
        "slot",
        "read-envelope",
        "cold-envelope",
        "seam-envelope",
        "family",
        "safety",
        "design",
        "design-read",
        "density",
        "density-edge",
        "density-stretch",
        "prefix",
        "prefix-proof",
        "prefix-edge",
        "prefix-revoke",
        "prefix-compare",
        "point-envelope",
        "write-envelope",
        "writer-proof",
        "write-ready",
        "recovery-ready",
    )
    parser.add_argument("--target", choices=("access", "links", *tests))
    parser.add_argument("--local", choices=tests)
    parser.add_argument("--linked", required=True, action="store_true")
    parser.add_argument("sha")
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode):
        raise RuntimeError("require -I -B and assertions")
    os.umask(0o077)
    if args.target:
        assert os.nice(0) >= 10
        resource.setrlimit(resource.RLIMIT_AS, (640 * MIB, 640 * MIB))
        resource.setrlimit(resource.RLIMIT_CPU, (180, 205))
        resource.setrlimit(resource.RLIMIT_FSIZE, (64 * MIB, 64 * MIB))
        signal.signal(signal.SIGXCPU, abort)
        signal.signal(signal.SIGALRM, abort)
        signal.alarm(300)
    blob = sys.stdin.buffer.read(12 * MIB + 1)
    assert len(blob) <= 12 * MIB and hashlib.sha256(blob).hexdigest() == args.sha
    with tempfile.TemporaryDirectory(prefix="spine112-api-", dir="/tmp" if args.target else None) as temp:
        root = Path(temp).resolve()
        os.chdir(root)
        tempfile.tempdir = str(root)
        os.environ["TMPDIR"] = str(root)
        try:
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                assert sum(f.file_size for f in z.infolist()) <= 50 * MIB
                for f in z.infolist():
                    p = Path(f.filename)
                    assert not p.is_absolute() and ".." not in p.parts
                    assert p.suffix in (".json", ".sql", ".py", ".md")
                    assert (
                        p.parts[0] in ("src", "contracts", "tests")
                        or p.parent == Path(LAB)
                        or p == Path("specs/application-calendar-storage.md")
                    )
                    assert (f.external_attr >> 16) & 0o170000 != 0o120000
                print("INPUT", args.sha, len(z.namelist()), len(blob), flush=True)
                z.extractall(root)
            run(root, args.target or ("smoke-" + args.local if args.local else "smoke"))
        finally:
            os.chdir(root.parent)
    assert not root.exists()
    print("PRIVATE SCRATCH REMOVED")


if __name__ == "__main__":
    main()
