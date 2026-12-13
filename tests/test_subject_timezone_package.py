"""Installed subject-timezone scheduling schema closure and semantic disclosure checks."""

import json
import unittest
from importlib import resources
from pathlib import Path
from unittest.mock import patch

from spine.commands import subject_timezone_package as package
from spine.commands.people_runtime import PeopleContracts
from spine.core.errors import SpineValidationError

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "subject_timezones"
WIRE = json.loads((FIXTURES / "wire.json").read_bytes())
INVALID = json.loads((FIXTURES / "invalid-wire.json").read_bytes())
PRIVATE = json.loads((FIXTURES / "restricted-evidence.json").read_bytes())


class TimezonePackageTests(unittest.TestCase):
    def test_pinned_create_request_response_and_preview_validate_without_sources(self):
        for kind in ("request", "response"):
            name = f"schedule-create-{kind}.v6.schema.json"
            stored = resources.files("spine.contracts").joinpath("subject-timezone-" + name)
            self.assertEqual(stored.read_bytes(), (ROOT / "contracts/schemas/subject-timezones" / name).read_bytes())
        for name, key in (
            ("createRequest", "create"),
            ("resolveRequest", "relative_preview"),
            ("createResponse", "public_receipt_example"),
            ("resolveResponse", "resolved"),
            ("failure", "denied"),
            ("failure", "clarify"),
        ):
            with self.subTest(key=key):
                row = WIRE[key]
                package.validate(name, row["body"], command=None if row["side"] == "request" else row["command"])

    def test_damaged_and_incomplete_dependencies_fail_closed(self):
        valid = WIRE["create"]["body"]
        self.addCleanup(package._validators.cache_clear)
        package._validators.cache_clear()
        with (
            patch.object(package, "_read", return_value=b"{}"),
            self.assertRaisesRegex(SpineValidationError, "^environment_failure:runtime_contracts:"),
        ):
            package.validate("createRequest", valid)
        people = PeopleContracts.packaged()
        people.registry = people.registry.remove(
            "https://cortext.local/spine/contracts/schemas/people/schedule-create-request-v4.schema.json"
        )
        with (
            patch.object(PeopleContracts, "packaged", return_value=people),
            self.assertRaisesRegex(SpineValidationError, "^environment_failure:runtime_contracts:"),
        ):
            package.validate("createRequest", valid)

    def test_shared_failure_is_tied_to_dispatch_and_restricted_fields_do_not_escape(self):
        for schema, key in (("failure", "wrong_failure_command"), ("resolveResponse", "leak_period_id")):
            row = INVALID[key]
            with self.subTest(key=key), self.assertRaisesRegex(SpineValidationError, "^environment_failure:response:"):
                package.validate(schema, row["body"], command=row["command"])

    def test_create_and_preview_reject_invalid_intent_or_guard_placement(self):
        create = WIRE["create"]["body"]
        guarded = {**create, "preview_guard": "opaque"}
        preview = WIRE["relative_preview"]["body"]
        package.validate("createRequest", guarded)
        package.validate("createRequest", {**create, "item": {**create["item"], "summary": "First line\nSecond line\n"}})
        impossible = {**create["scheduled_time"], "expression": {"kind": "date", "local_date": "2026-02-29", "local_time": "09:00:00"}}
        for schema, request in (
            ("createRequest", INVALID["mixed_time_bases"]["body"]),
            ("createRequest", INVALID["second_reference_zone"]["body"]),
            ("createRequest", {**create, "scheduled_time": impossible}),
            ("createRequest", {**create, "scheduled_time": {**create["scheduled_time"], "subject_id": "subject_lynn\n"}}),
            ("resolveRequest", {**preview, "proposed_create": guarded}),
            ("resolveRequest", {**preview, "proposed_create": {**create, "contract_version": "spine.schedule-create.v4"}}),
        ):
            with self.subTest(schema=schema), self.assertRaisesRegex(SpineValidationError, "^invalid_request:"):
                package.validate(schema, request)

    def test_open_response_objects_cannot_embed_evidence_or_parts_of_it(self):
        response = WIRE["public_receipt_example"]["body"]
        for embedded in (
            {"resolution_evidence": PRIVATE},
            {"unknown": [PRIVATE]},
            {"unknown": [{"evidence_contract": PRIVATE["evidence_contract"]}]},
            {"unknown": [PRIVATE["requested_basis"]]},
            {"reference_conversion": PRIVATE["reference_conversion"]},
            {"selected_source": PRIVATE["selected_source"]},
            {"semantic_facts": {"scheduled_time": PRIVATE["requested_basis"]}},
            {"target_period_id": "trip-1"},
            {"unknown": [PRIVATE["selected_source"]]},
            {"preview_guard": "opaque"},
        ):
            unsafe = {**response, "archetype": embedded}
            with self.subTest(field=next(iter(embedded))):
                # The inherited schema permits extension objects; a separate
                # disclosure check must reject them before release and on replay.
                self.assertTrue(package._validators()["createResponse"].is_valid(unsafe))
                with self.assertRaisesRegex(SpineValidationError, "^environment_failure:response:") as error:
                    package.validate("createResponse", unsafe)
                self.assertNotIn("trip-1", str(error.exception))
                self.assertNotIn("subject_lynn", str(error.exception))

    def test_guard_does_not_match_user_text_or_ordinary_identifiers(self):
        package.check_public(
            {
                "title": PRIVATE["evidence_contract"],
                "item_id": "reference_conversion",
                "semantic_facts_hash": "0" * 64,
                "people": [{"subject_id": PRIVATE["requested_basis"]["subject_id"]}],
                "facets": [{"field_key": "selected_source", "value": "trip-1"}],
                "scheduled_time": {"time_basis": "local_instant", "timezone": "Europe/Paris"},
            }
        )
