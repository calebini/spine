"""Generate the offline wheel copy of web contracts; --check never writes."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

# Local rendering successors and trusted-local facet revision reads are not part of the frozen web release.
# Only a separately versioned HTTP admission contract may change this exclusion.
SOURCE_ONLY_SCHEMAS = frozenset({
    "owned-schedule-create-request-v1.schema.json",
    "owned-schedule-create-response-v1.schema.json",
    "owned-schedule-show-request-v1.schema.json",
    "owned-schedule-show-response-v1.schema.json",
    "schedule-owner-access.v1.schema.json",
    "schedule-owner-resolve.v1.schema.json",
    "facet-schema-revision-show-request.schema.json",
    "facet-schema-revision-show-response.schema.json",
    "facet-schema-revision-show-failure.schema.json",
    "notification-rendering-definition-types.schema.json",
    "notification-rendering-definition-commands.schema.json",
    "notification-rendering-definition-responses.schema.json",
    "notification-rendering-definition-evidence.schema.json",
    "notification-rendering-definition-vectors.schema.json",
    "notification-rendering-definition-obligations.schema.json",
    "notification-rendering-disclosures-v2.schema.json",
    "notification-rendering-integration-types.schema.json",
    "notification-profile-types-v2.schema.json",
    "notification-profile-commands-v2.schema.json",
    "notification-authoring-v2.schema.json",
    "notification-command-v2.schema.json",
    "notification-rendering-integration-failure.schema.json",
    "schedule-create-request-v3.schema.json",
    "schedule-update-request-v3.schema.json",
    "schedule-show-request-v2.schema.json",
    "notification-rendering-v2.schema.json",
    "notification-profile-application-v2.schema.json",
    "notification-profile-readback-v2.schema.json",
    "schedule-create-response-v3.schema.json",
    "schedule-update-response-v3.schema.json",
    "schedule-show-response-v2.schema.json",
    "notification-profile-responses-v2.schema.json",
    "notification-rendering-cursor.schema.json",
    "notification-rendering-cursor-config.schema.json",
})


CALENDAR_PINS = "application-calendar-pins.v2.json"
CALENDAR_FILES = (
    "application-calendar.v2.json",
    "application-calendar-cursor.v2.json",
    "schemas/application-calendar-v2/capabilities.schema.json",
    "schemas/application-calendar-v2/cursor.schema.json",
    "schemas/application-calendar-v2/error.schema.json",
    "schemas/application-calendar-v2/placement.schema.json",
    "schemas/application-calendar-v2/request.schema.json",
    "schemas/application-calendar-v2/response.schema.json",
    "schemas/application-calendar-v2/sections.schema.json",
    "schemas/application-calendar-v2/types.schema.json",
)
# Freeze the exact bytes used across the three families. Do not copy the
# people contracts into the web bundle or broaden the existing web pins.
CALENDAR_SHARED = {
    "web/schemas/trusted-web-types.schema.json": "schemas/trusted-web-types.schema.json",
    "web/schemas/trusted-web-read-types.schema.json": "schemas/trusted-web-read-types.schema.json",
    "web/trusted-web-read-normalization.v1.json": "trusted-web-read-normalization.v1.json",
    "web/trusted-web-read-projection.v1.json": "trusted-web-read-projection.v1.json",
    "web/trusted-web-read-cursor.v2.json": "trusted-web-read-cursor.v2.json",
    "people/schemas/types.schema.json": "schemas/people/types.schema.json",
    "people/people-and-responsibility.v1.json": "people-and-responsibility.v1.json",
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    source = root / "contracts"
    target = root / "src/spine/contracts/web"
    files = sorted(source.glob("trusted-web-*.json")) + [
        source / "spine.trusted-web-command-registry.v1.json", source / "spine.trusted-web-read-registry.v1.json",
        source / "spine.trusted-web-facet-registry.v1.json", source / "archetype-facet-integration.v1.json",
    ]
    files += sorted(p for p in (source / "schemas").glob("*.schema.json") if p.name not in SOURCE_ONLY_SCHEMAS)
    expected = {target / p.relative_to(source): p.read_bytes() for p in files}
    expected.update({target / name: (source / name).read_bytes() for name in CALENDAR_FILES})
    calendar = {"web/" + name: expected[target / name] for name in CALENDAR_FILES}
    for resource, path in CALENDAR_SHARED.items():
        raw = (source / path).read_bytes()
        shared = target.parent / resource
        if shared not in expected and shared.read_bytes() != raw:
            raise SystemExit(f"stale shared calendar dependency: {resource}")
        calendar[resource] = raw
    pins = {
        "contract_version": "spine.application-calendar-package-pins.v2",
        "files": {resource: hashlib.sha256(raw).hexdigest() for resource, raw in sorted(calendar.items())},
    }
    expected[target / CALENDAR_PINS] = (json.dumps(pins, indent=2) + "\n").encode()
    if args.check:
        mismatched = [str(p.relative_to(root)) for p, value in expected.items() if not p.exists() or p.read_bytes() != value]
        extra = set(target.rglob("*.json")) - set(expected)
        for p in mismatched + sorted(str(p.relative_to(root)) for p in extra):
            print(p)
        return int(bool(mismatched or extra))
    for path, value in expected.items():
        if path.is_file() and path.read_bytes() == value:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
    print(f"Calendar pin manifest SHA-256: {hashlib.sha256(expected[target / CALENDAR_PINS]).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
