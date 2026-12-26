"""SPINE-114 private schema closure and immutable derivations, without host, tzdb or ledger."""

import unittest
from copy import deepcopy
from importlib import resources
from unittest.mock import patch

from spine.core import trusted_agent_travel_contracts as travel
from spine.core.canonical_json import canonical_json_bytes
from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json
from tests.test_trusted_agent_travel_period_contracts import COMMITS, CONTRACT, FIXTURES, ROOT, read


def replace(source, path, value):
    body = deepcopy(source)
    *fields, name = path.split(".")
    cursor = body
    for field in fields:
        cursor = cursor[field]
    cursor[name] = value
    return body


class PrivateTravelContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wire = read(FIXTURES / "wire.json")
        cls.replies = read(FIXTURES / "responses.json")

    def test_pins_match_source_and_fail_closed_when_damaged(self):
        for kind in travel._PINS:
            name = f"{kind}.v1.schema.json"
            original = (ROOT / CONTRACT["schema_directory"] / name).read_bytes()
            packaged = resources.files("spine.contracts").joinpath("trusted-agent-travel-" + name)
            self.assertEqual(original, packaged.read_bytes())
        travel._validators.cache_clear()
        with (
            patch.dict(travel._PINS, evidence="0" * 64),
            self.assertRaisesRegex(SpineValidationError, "^environment_failure:runtime_contracts"),
        ):
            travel.validate("proposal", self.wire["add"]["proposal"])

    def test_exact_private_wire_and_safe_projections(self):
        for key in COMMITS:
            with self.subTest(key=key):
                link = self.wire[key]
                proposal = link["proposal"]
                request = proposal["request"]
                for kind, body in (
                    ("request", request),
                    ("admission", request["admission"]),
                    ("instruction", request["instruction"]),
                    ("proposal", proposal),
                    ("decision", link["approval"]),
                    ("evidence", link),
                ):
                    self.assertEqual(travel.decode(kind, canonical_json_bytes(body)), body)
                travel.validate("receiptRef", link["receipt_ref"])
                travel.check_decision(proposal, link["approval"])
                self.assertEqual(travel.summary(proposal), self.replies[key + "_summary"])
                self.assertEqual(travel.receipt(link, historical=False), self.replies[key + "_receipt"])
        travel.check_decision(self.wire["add"]["proposal"], self.wire["decline"])
        self.assertEqual(travel.receipt(self.wire["correct"], historical=True), self.replies["history"])
        for reply in self.replies.values():
            travel.validate("safe-response", reply)

    def test_all_negative_vectors_fail_closed(self):
        for case, base, path, *values in read(FIXTURES / "invalid.json"):
            with self.subTest(case=case):
                reply = base in self.replies
                body = deepcopy((self.replies if reply else self.wire)[base])
                *steps, field = path.split(".")
                obj = body
                for step in steps:
                    obj = obj[step]
                if values:
                    obj[field] = values[0]
                else:
                    del obj[field]
                with self.assertRaises(SpineValidationError):
                    travel.validate("safe-response" if reply else "evidence", body)

    def test_host_can_parse_partial_fields_but_not_ambiguous_or_damaged_json(self):
        partial = b'{"instruction":{"kind":"withdraw_period"}}'
        self.assertEqual(travel.parse(partial), {"instruction": {"kind": "withdraw_period"}})
        with self.assertRaises(SpineValidationError):
            travel.decode("request", partial)
        for bad in (b"NaN", b"Infinity", b"-Infinity", b"1", b"1.0", b"0e999", b'"\\ud800"', b'{"k":true,"k":true}', b'"\xff"'):
            with self.subTest(value=bad), self.assertRaises(SpineValidationError):
                travel.parse(b'{"instruction":' + bad + b"}")
        for raw in (b"{", b"[]", b"null", b'{"\\ud800":null}', partial.ljust(travel.MAX_BYTES + 1)):
            with self.subTest(size=len(raw)), self.assertRaises(SpineValidationError):
                travel.parse(raw)

    def test_decode_respects_raw_size_nested_uniqueness_and_scalar_types(self):
        body = self.wire["add"]["proposal"]["request"]
        raw = canonical_json_bytes(body)
        padded = raw.ljust(CONTRACT["limits"]["max_dispatch_bytes"])
        self.assertEqual(travel.decode("request", padded), body)
        for payload in (
            padded + b" ",
            raw + b"\xff",
            raw + b"{}",
            b"[]",
            raw.replace(b'"verified":false', b'"verified":false,"verified":false'),
            raw.replace(b'"verified":false', b'"verified":0'),
            raw.replace(b'"verified":false', b'"verified":NaN'),
            raw.replace(b'"subject_lynn"', b'"\\ud800"'),
            raw.replace(b'"2027-01-10"', b'"2027-02-29"'),
            raw.replace(b"16:00:00Z", b"16:00:60Z"),
            raw.replace(b"2026e", b"2026e\\n"),
        ):
            with self.subTest(size=len(payload)), self.assertRaisesRegex(SpineValidationError, "^invalid_request"):
                travel.decode("request", payload)

    def test_proposal_checks_temporal_arithmetic_scope_and_immutable_derivations(self):
        proposal = self.wire["add"]["proposal"]
        for path, replacement in (
            ("expected_revision", str(2**63)),
            ("authority.access_epoch", str(2**63)),
            ("authority.target_membership.revision", str(2**63)),
            ("authority.target_membership.membership_id", "membership_anchor"),
            ("request.admission.requester.sender_ref", "ref_sender_b"),
            ("request.admission.requester.subject_id", "subject_anchor"),
            ("request.target_subject_id", "subject_anchor"),
            ("request.admission.binding.conversation_ref", "ref_other"),
            ("request.admission.observation.integration_ref", "ref_other"),
            ("period_id", "other"),
            ("command_id", "tztravel_" + "b" * 64),
            ("interval.timezone", "UTC"),
            ("interval.start.timezone_database_version", "2026f"),
            ("interval.start.offset_seconds", "-14400"),
            ("interval.end.utc_instant", "2027-01-19T05:00:00Z"),
        ):
            with self.subTest(field=path), self.assertRaises(SpineValidationError):
                travel.summary(replace(proposal, path, replacement))
        edit = self.wire["correct"]["proposal"]
        with self.assertRaises(SpineValidationError):
            travel.summary(replace(edit, "selected_period_revision", "3"))

    def test_utc_boundary_is_preserved_and_no_live_conversion_is_required(self):
        proposal = deepcopy(self.wire["add"]["proposal"])
        proposal["expected_revision"] = "0"
        utc = {"kind": "utc", "instant": "2027-01-10T05:00:00Z"}
        period = proposal["request"]["instruction"]["period"]
        interval = proposal["interval"]
        interval["start"] = period["start"] = utc
        period["end"]["timezone_database_version"] = interval["end"]["timezone_database_version"] = "2099z"
        projection = travel.summary(proposal)
        self.assertEqual(projection["change"]["start_inclusive"], utc)
        projection["change"]["start_inclusive"]["instant"] = "redacted"
        self.assertEqual(utc["instant"], "2027-01-10T05:00:00Z")
        for instant in ("2027-01-18T05:00:00Z", "2027-01-18T05:00:01Z"):
            utc["instant"] = instant
            with self.assertRaises(SpineValidationError):
                travel.summary(proposal)

    def test_approval_scope_time_and_receipt_computation_cannot_drift(self):
        link = self.wire["add"]
        for path, replacement in (
            ("approval.admission.binding.generation", "4"),
            ("approval.admission.audience_ref", "ref_other"),
            ("approval.admission.requester.mapping_generation", "8"),
            ("approval.admission.observation.message_ref", "ref_trip0_origin"),
            ("approval.admission.observation.occurred_at_utc", "2027-01-01T16:00:14Z"),
            ("approval.summary_handed_off_at_utc", "2027-01-01T15:59:59Z"),
            ("approval.proposal_sha256", "0" * 64),
            ("approval.command_id", "tztravel_" + "0" * 64),
            ("actor_subject_id", "subject_other"),
            ("executor_subject_id", "subject_other"),
            ("command_receipt_id", "command_receipt_" + "0" * 64),
            ("audit_id", "audit_" + "0" * 64),
            ("semantic_facts_hash", "0" * 64),
            ("revision", "1"),
            ("period_revision", "1"),
            ("action_timestamp_utc", "2027-01-01T16:00:59Z"),
            ("action_timestamp_utc", "2027-01-01T16:15:00Z"),
        ):
            with self.subTest(field=path), self.assertRaises(SpineValidationError):
                travel.receipt(replace(link, path, replacement), historical=True)
        travel.validate("evidence", replace(link, "action_timestamp_utc", "2027-01-01T16:14:59Z"))
        changed = replace(link, "proposal.expected_revision", str(2**63 - 1))
        changed["approval"]["proposal_sha256"] = hash_canonical_json(changed["proposal"])
        changed["period_revision"] = changed["revision"] = str(2**63)
        with self.assertRaises(SpineValidationError):
            travel.validate("evidence", changed)
        with self.assertRaises(SpineValidationError):
            travel.validate("evidence", replace(self.wire["unchanged"], "period_revision", "4"))

    def test_new_selector_scope_ignores_sender_and_rotation_not_audience_or_binding(self):
        origin = self.wire["add"]["proposal"]["request"]
        edit = self.wire["correct"]["proposal"]["request"]
        self.assertTrue(travel.same_scope(origin, edit))
        for name in CONTRACT["correlation"]["stable_binding"]:
            with self.subTest(field=name):
                self.assertFalse(travel.same_scope(origin, replace(edit, "admission.binding." + name, "other")))
        for field in ("admission.audience_ref", "target_subject_id"):
            self.assertFalse(travel.same_scope(origin, replace(edit, field, "other")))
