"""Local-only bundler. Select imported project sources and actual fixture reads.
No input directory, archives, service settings, database files or dependencies.
"""

import argparse
import hashlib
import sys
import zipfile
from collections import Counter
from pathlib import Path


def build(out, gate=None):
    root = Path.cwd().resolve()
    lab = Path(__file__).resolve().parent.relative_to(root)
    assert __debug__ and (out.parent.stat().st_mode & 0o077) == 0
    files = set()

    def opened(event, args):
        if event == "open" and isinstance(args[0], str):
            p = Path(args[0])
            if not p.is_absolute():
                p = root / p
            if p.is_relative_to(root) and p.suffix in {".json", ".sql", ".md"}:
                files.add(p.relative_to(root))

    sys.addaudithook(opened)
    import reader_api as probe

    if gate is not None:
        # Include only the selected extension and its imported sources.
        import importlib

        importlib.import_module("cost_gate")
        if gate == "design":
            importlib.import_module("cost_design_read")
        if gate in ("shape", "owned", "seam_envelope", "family", "density", "prefix", "design"):
            importlib.import_module("shape_gate_pressure")
            # Exercise the synthetic setup to capture lazy writer imports too.
            import contextlib
            import io

            with contextlib.redirect_stdout(io.StringIO()):
                importlib.import_module("shape_gate").run()
        if gate == "generation":
            importlib.import_module("cost_generation")
        elif gate == "readiness":
            importlib.import_module("cost_read_fence")
            importlib.import_module("cost_read_reuse")
            for component in ("read", "write", "recovery"):
                importlib.import_module("cost_" + component + "_ready")
        elif gate != "fixed":
            importlib.import_module("shape_gate" if gate == "shape" else "cost_" + gate)
        if gate == "eligibility":
            importlib.import_module("eligibility_writer")
        if gate in ("boundary", "readiness", "writer_proof", "write_envelope", "family", "safety", "design"):
            if gate == "family":
                importlib.import_module("family_writer")
            if gate == "write_envelope":
                importlib.import_module("cost_recovery_envelope")
            if gate in ("writer_proof", "write_envelope", "safety", "design"):
                importlib.import_module("cost_read_ready")
            # web_access v4 loads this route lazily on first command.
            importlib.import_module("spine.commands.subject_timezone_runtime")
            importlib.import_module("cost_boundary").packages()
    probe.admission()
    with probe.ob.fixture(5, True) as x, probe.patch.object(probe.ob.ib, "G_CHECK", probe.work.CHECK):
        probe.work.seed(x, 2)
        x.api = probe.wal.engine("linked")
        probe.baseline(x)
        probe.run(x, "inventory", probe.truth(x))
    for module in list(sys.modules.values()):
        path = getattr(module, "__file__", None)
        if path and Path(path).is_relative_to(root):
            files.add(Path(path).relative_to(root))

    def allowed(p):
        return (
            (p.parent == lab and p.suffix == ".py")
            or p == Path("specs/application-calendar-storage.md")
            or (p.is_relative_to("src/spine") and p.suffix in {".py", ".sql", ".json"})
            or (p.is_relative_to("contracts") and p.suffix == ".json")
            or (p.parent == Path("tests") and p.suffix == ".py")
            or (p.is_relative_to("tests/fixtures/application_calendar") and p.suffix == ".json")
        )

    selected = [p for p in sorted(files) if allowed(p) and p.is_file() and p != lab / "reader_api_bundle.py"]
    assert all(p.resolve() == root / p for p in selected)
    assert not [p for p in files if p.parts[0] in {"src", "tests", "contracts", "specs"} and p.is_file() and p not in selected]
    with zipfile.ZipFile(out, "x") as z:
        for p in selected:
            z.writestr(zipfile.ZipInfo(p.as_posix()), p.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    print("Selected", len(selected), Counter((p.parts[0], p.suffix) for p in selected))
    print("SHA256", hashlib.sha256(out.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--gate",
        choices=(
            "fixed",
            "budget",
            "endpoint",
            "races",
            "shape",
            "seal",
            "edges",
            "owned",
            "eligibility",
            "boundary",
            "readiness",
            "generation",
            "reservation",
            "priced",
            "slot",
            "read_envelope",
            "cold_envelope",
            "seam_envelope",
            "family",
            "safety",
            "design",
            "density",
            "prefix",
            "point_envelope",
            "write_envelope",
            "writer_proof",
        ),
    )
    args = parser.parse_args()
    build(args.out, args.gate)
