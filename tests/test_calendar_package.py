"""One pinned, locally resolvable application calendar package for discovery and range."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urljoin

from referencing import Registry, Resource

from spine import IMPLEMENTED_CONTRACT_VERSIONS
from spine.web.calendar_contracts import CALENDAR_PIN_MANIFEST_SHA256, CALENDAR_RUNTIME_CONTRACTS, CalendarContracts
from spine.web.errors import WebError
from spine.web.read_contracts import ReadContracts
from tests.test_application_calendar_contracts import CONTRACTS, REG, ROOT, wire

PACKAGE = ROOT / "src/spine/contracts"
MANIFEST = "web/application-calendar-pins.v1.json"


class CalendarPackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reads = ReadContracts.packaged()
        cls.files = json.loads((PACKAGE / MANIFEST).read_bytes())["files"]

    def test_exact_pins_source_parity_and_local_reference_closure(self):
        def walk(value, base):
            if isinstance(value, list):
                for child in value:
                    walk(child, base)
            elif isinstance(value, dict):
                base = urljoin(base, value.get("$id", ""))
                if "$ref" in value:
                    registry.resolver().lookup(urljoin(base, value["$ref"]))
                for child in value.values():
                    walk(child, base)

        self.assertEqual(hashlib.sha256((PACKAGE / MANIFEST).read_bytes()).hexdigest(), CALENDAR_PIN_MANIFEST_SHA256)
        self.assertEqual(
            {name.removeprefix("web/") for name in self.files if name.startswith("web/schemas/application-calendar/")},
            {path.relative_to(CONTRACTS).as_posix() for path in (CONTRACTS / "schemas/application-calendar").glob("*.schema.json")},
        )
        docs = []
        for name, digest in self.files.items():
            source = "schemas/people/types.schema.json" if name == "people/schemas/types.schema.json" else name.split("/", 1)[1]
            raw = (PACKAGE / name).read_bytes()
            self.assertEqual(raw, (CONTRACTS / source).read_bytes(), name)
            self.assertEqual(hashlib.sha256(raw).hexdigest(), digest, name)
            if source.endswith(".schema.json"):
                doc = json.loads(raw)
                self.assertEqual(doc["$id"], "https://cortext.local/spine/contracts/" + source)
                docs.append(doc)
        registry = Registry().with_resources((doc["$id"], Resource.from_contents(doc)) for doc in docs)
        self.assertEqual(len(registry), len(docs))
        for doc in docs:
            walk(doc, doc["$id"])

    def test_installed_validators_and_exact_capability(self):
        contracts = CalendarContracts.packaged(self.reads)
        self.assertEqual(contracts.registry, REG)
        self.assertEqual(contracts.capability, wire("capabilities")["result"])
        contracts.validate_capabilities(wire("capabilities"))
        contracts.validate_error(wire("error_access_changed"))
        self.assertTrue(contracts.schemas.response.is_valid(wire("page_1")))
        self.assertTrue(contracts.schemas.request.is_valid(wire("request")))
        with self.assertRaisesRegex(WebError, "admission_unavailable"):
            contracts.validate_capabilities(dict(wire("capabilities"), result={"route": "calendar.range"}))
        with self.assertRaisesRegex(WebError, "admission_unavailable"):
            contracts.validate_error(dict(wire("error_access_changed"), private_reason="not allowed"))
        page = wire("page_1")
        page["result"]["evaluated_at_utc"] = "2026-02-29T00:00:00Z"
        self.assertFalse(contracts.schemas.response.is_valid(page))

    def test_every_missing_or_drifted_pinned_resource_denies_both_routes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            required = [MANIFEST, *self.files]
            for name in required:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((PACKAGE / name).read_bytes())
            with patch("spine.web.calendar_contracts.resources.files", return_value=root):
                self.assertEqual(CalendarContracts.packaged(self.reads).registry, REG)
                for name in required:
                    target = root / name
                    original = target.read_bytes()
                    target.unlink()
                    with self.subTest(missing=name), self.assertRaisesRegex(WebError, "admission_unavailable"):
                        CalendarContracts.packaged(self.reads)
                    target.write_bytes(original + b" ")
                    with self.subTest(drifted=name), self.assertRaisesRegex(WebError, "admission_unavailable"):
                        CalendarContracts.packaged(self.reads)
                    target.write_bytes(original)

    def test_incomplete_runtime_or_different_independent_read_assets_deny_admission(self):
        for version in CALENDAR_RUNTIME_CONTRACTS | {"spine.trusted-web-api.v2", "spine.people-and-responsibility.v1"}:
            with (
                self.subTest(missing=version),
                patch("spine.web.calendar_contracts.IMPLEMENTED_CONTRACT_VERSIONS", IMPLEMENTED_CONTRACT_VERSIONS - {version}),
                self.assertRaisesRegex(WebError, "admission_unavailable"),
            ):
                CalendarContracts.packaged(self.reads)
        with (
            patch.dict(self.reads.artifacts, {"trusted-web-read-projection.v1.json": {}}),
            self.assertRaisesRegex(WebError, "admission_unavailable"),
        ):
            CalendarContracts.packaged(self.reads)
