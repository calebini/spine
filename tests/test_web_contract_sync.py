"""Offline package parity includes independent reads and authorized calendar views."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.sync_web_contracts import CALENDAR_FILES, CALENDAR_PINS, CALENDAR_SHARED

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/sync_web_contracts.py"


class WebContractSyncTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.script = self.root / "scripts/sync_web_contracts.py"
        self.script.parent.mkdir()
        shutil.copyfile(SCRIPT, self.script)
        self.source = self.root / "contracts"
        self.target = self.root / "src/spine/contracts/web"
        (self.source / "schemas").mkdir(parents=True)
        # Future schemas must remain synchronized alongside both web families.
        self.current = (
            "trusted-web-schema-pins.v1.json",
            "spine.trusted-web-command-registry.v1.json",
            "spine.trusted-web-facet-registry.v1.json",
            "archetype-facet-integration.v1.json",
            "schemas/archetype-facet-types.schema.json",
            "schemas/future-current.schema.json",
        )
        self.read_assets = (
            "trusted-web-read-cursor.v2.json",
            "trusted-web-read-projection.v1.json",
            "spine.trusted-web-read-registry.v1.json",
            "schemas/trusted-web-read-types.schema.json",
        )
        self.calendar = (*CALENDAR_FILES, *(path for resource, path in CALENDAR_SHARED.items() if resource.startswith("web/")))
        for name in (*self.current, *self.read_assets, *self.calendar, *CALENDAR_SHARED.values()):
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('{"fixture": "' + name + '"}\n')
        for resource, name in CALENDAR_SHARED.items():
            if resource.startswith("people/"):
                shared = self.target.parent / resource
                shared.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(self.source / name, shared)

    def run_sync(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(self.script), *args], capture_output=True, text=True, check=False)

    def test_repository_package_is_synchronized(self) -> None:
        result = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_generation_includes_complete_read_family_and_existing_assets(self) -> None:
        result = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        expected = {*self.current, *self.read_assets, *self.calendar}
        self.assertEqual({str(path.relative_to(self.target)) for path in self.target.rglob("*.json")}, expected | {CALENDAR_PINS})
        for name in expected:
            self.assertEqual((self.target / name).read_bytes(), (self.source / name).read_bytes())
        self.assertEqual(self.run_sync("--check").returncode, 0)

    def test_check_detects_missing_and_changed_assets_without_writing(self) -> None:
        missing = self.run_sync("--check")
        self.assertEqual(missing.returncode, 1)
        self.assertIn("schemas/future-current.schema.json", missing.stdout)
        self.assertIn("trusted-web-read-", missing.stdout)
        self.assertFalse(self.target.exists())
        self.assertEqual(self.run_sync().returncode, 0)
        changed = self.target / self.current[0]
        changed.write_text("stale\n")
        result = self.run_sync("--check")
        self.assertEqual(result.returncode, 1)
        self.assertIn(self.current[0], result.stdout)
        self.assertEqual(changed.read_text(), "stale\n")

    def test_calendar_sync_updates_its_own_pins_and_preserves_people_package(self) -> None:
        self.assertEqual(self.run_sync().returncode, 0)
        pins = self.target / CALENDAR_PINS
        before = pins.read_bytes()
        (self.source / "schemas/application-calendar-v2/cursor.schema.json").write_text("{}\n")
        self.assertEqual(self.run_sync("--check").returncode, 1)
        self.assertEqual(before, pins.read_bytes())
        self.assertEqual(self.run_sync().returncode, 0)
        self.assertNotEqual(before, pins.read_bytes())
        shared = self.target.parent / "people/schemas/types.schema.json"
        shared.write_text("stale")
        self.assertNotEqual(self.run_sync().returncode, 0)
        self.assertEqual(shared.read_text(), "stale")

    def test_check_rejects_unexpected_assets(self) -> None:
        self.assertEqual(self.run_sync().returncode, 0)
        for name in ("unexpected.json", "schemas/unexpected-read.schema.json"):
            with self.subTest(asset=name):
                extra = self.target / name
                extra.write_text("{}\n")
                result = self.run_sync("--check")
                self.assertEqual(result.returncode, 1)
                self.assertIn(name, result.stdout)
                self.assertTrue(extra.exists())
                extra.unlink()

    def test_rendering_definition_drafts_are_not_packaged_or_silently_activated(self) -> None:
        names = (
            "types",
            "commands",
            "responses",
            "evidence",
            "vectors",
            "obligations",
        )
        for suffix in names:
            name = f"notification-rendering-definition-{suffix}.schema.json"
            (self.source / "schemas" / name).write_text('{"draft": true}\n')
        self.assertEqual(self.run_sync().returncode, 0)
        self.assertEqual(self.run_sync("--check").returncode, 0)
        for suffix in names:
            name = f"notification-rendering-definition-{suffix}.schema.json"
            self.assertFalse((self.target / "schemas" / name).exists())
        extra = self.target / "schemas/notification-rendering-definition-types.schema.json"
        extra.write_text('{"draft": true}\n')
        result = self.run_sync("--check")
        self.assertEqual(result.returncode, 1)
        self.assertIn(extra.name, result.stdout)


if __name__ == "__main__":
    unittest.main()
