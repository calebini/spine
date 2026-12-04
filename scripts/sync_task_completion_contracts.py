"""Build the offline task-completion schema closure; reuse byte-identical frozen resources."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urljoin

from sync_people_contracts import references

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src/spine/contracts"
DEST = PACKAGE / "task_completion"
SCHEMAS = ROOT / "contracts/schemas"
BASE = "https://cortext.local/spine/contracts/schemas/"
FAMILY = BASE + "task-completion-reminders/"
FROZEN = ("web", "rendering", "people", "recurring_tasks", "ownership", "revision_readback")


def expected():
    manifest = json.loads((ROOT / "contracts/task-completion-reminder-fixture-manifest.json").read_bytes())
    commands = {cmd: {k: urljoin(FAMILY, ref) for k, ref in refs.items()} for cmd, refs in manifest["commands"].items()}
    pending = {ref.split("#")[0] for refs in commands.values() for ref in refs.values()}
    pending.add(FAMILY + "title-rendering.schema.json")
    docs, files = {}, {}
    while pending:
        uri = pending.pop()
        if uri in docs:
            continue
        rel = Path(uri.removeprefix(BASE))
        if not uri.startswith(BASE) or rel.is_absolute() or ".." in rel.parts:
            raise ValueError(f"nonlocal contract URI {uri}")
        data = (SCHEMAS / rel).read_bytes()
        schema = json.loads(data)
        if schema["$id"] != uri:
            raise ValueError(f"mismatched canonical schema id: {uri}")
        candidates = [PACKAGE / family / "schemas" / rel for family in FROZEN]
        if rel.parts[0] == "people" and len(rel.parts) == 2:
            candidates.append(PACKAGE / "people/schemas" / rel.name)
        shared = next((p for p in candidates if p.is_file() and p.read_bytes() == data), None)
        if shared is None:
            shared = DEST / "schemas" / rel
            files[shared.relative_to(DEST).as_posix()] = data
        docs[uri] = {"resource": shared.relative_to(PACKAGE).as_posix(), "sha256": hashlib.sha256(data).hexdigest()}
        pending.update(references(schema, uri))
    pins = {"contract_version": "spine.task-completion-package-pins.v1", "commands": commands, "documents": docs}
    files["pins.v1.json"] = (json.dumps(pins, indent=2, sort_keys=True) + "\n").encode()
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    files = expected()
    if args.check:
        actual = {p.relative_to(DEST).as_posix(): p.read_bytes() for p in DEST.rglob("*.json")}
        if actual != files:
            raise SystemExit("task-completion schema package differs from the canonical closure")
    else:
        for name, data in files.items():
            path = DEST / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    print(hashlib.sha256(files["pins.v1.json"]).hexdigest())


if __name__ == "__main__":
    main()
