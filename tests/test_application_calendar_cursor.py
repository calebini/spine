"""Offline calendar continuation vectors; no service, key provisioning or authority checks."""

import base64
import hashlib
import hmac
import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from spine.core.canonical_json import canonical_json_bytes
from spine.core.hashing import hash_canonical_json

CONTRACTS = Path(__file__).parents[1] / "contracts"
FIXTURES = CONTRACTS.parent / "tests/fixtures/application_calendar/cursors"
RULES = json.loads((CONTRACTS / "application-calendar-cursor.v1.json").read_text())
VECTORS = json.loads((FIXTURES / "vectors.json").read_text())
CASES = json.loads((FIXTURES / "rejections.json").read_text())
DOMAIN = b"spine.application-calendar-cursor.v1\0"
KEY = bytes.fromhex(VECTORS["test_key_hex"])


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def query_preimage(envelope):
    request = {**RULES["query"]["defaults"], **envelope["request"]}
    request.pop("cursor", None)
    if len(set(request["include"])) != len(request["include"]):
        raise ValueError("duplicate include")
    request["include"] = sorted(request["include"])
    return {
        "contract_version": envelope["contract_version"], "route": RULES["route"],
        "request": request, "expected_access_epoch": envelope.get("expected_access_epoch"),
    }


def family(payload):
    return hash_canonical_json({k: v for k, v in payload.items() if k not in {"stream", "last_key"}})


class CalendarCursorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema = json.loads((CONTRACTS.parent / RULES["payload_schema"]).read_text())
        shared = json.loads((CONTRACTS / "schemas/trusted-web-read-types.schema.json").read_text())
        Draft202012Validator.check_schema(schema)
        registry = Registry().with_resource(shared["$id"], Resource.from_contents(shared))
        cls.validator = Draft202012Validator(schema, registry=registry, format_checker=FormatChecker())
        cls.token = Draft202012Validator(schema["$defs"]["token"])
        cls.first = VECTORS["tokens"][0]["payload"]

    def test_normalization_and_query_rebinding(self):
        for case in VECTORS["queries"]:
            preimage = query_preimage(case["input"])
            self.assertEqual(preimage, case["preimage"])
            self.assertEqual(set(preimage), set(RULES["query"]["preimage_fields"]))
            self.assertEqual(hash_canonical_json(preimage), case["query_hash"])
        query = VECTORS["queries"][1]
        self.assertEqual(query["query_hash"], self.first["query_hash"])
        envelope, request = query["input"], query["input"]["request"]
        replay = dict(request, cursor=VECTORS["tokens"][0]["wire"], include=sorted(request["include"]))
        self.assertEqual(query_preimage(dict(envelope, request=replay)), query["preimage"])
        with self.assertRaises(ValueError):
            query_preimage(dict(envelope, request=dict(request, include=["people", "people"])))
        self.assertEqual(set(request), set(CASES["query_changes"]))
        for field, change in CASES["query_changes"].items():
            changed = dict(envelope, request={**request, field: change})
            self.assertNotEqual(hash_canonical_json(query_preimage(changed)), query["query_hash"], field)
        changed = dict(envelope, expected_access_epoch="5")
        self.assertNotEqual(hash_canonical_json(query_preimage(changed)), query["query_hash"])

    def test_exact_tokens_and_mac_namespace(self):
        self.assertEqual(KEY, bytes(range(32)))
        self.assertEqual(DOMAIN, RULES["codec"]["mac_domain"].encode("ascii") + b"\0")
        self.assertEqual([v["payload"]["stream"] for v in VECTORS["tokens"]], RULES["stream_order"])
        for case in VECTORS["tokens"]:
            payload = case["payload"]
            self.validator.validate(payload)
            self.assertEqual(payload["contract_version"], RULES["contract_version"])
            self.assertEqual(family(payload), VECTORS["family_digest"])
            raw = canonical_json_bytes(payload)
            mac = hmac.digest(KEY, DOMAIN + raw, hashlib.sha256)
            wire = f"cal1.{b64(raw)}.{b64(mac)}"
            self.assertEqual(wire, case["wire"])
            self.token.validate(wire)
            for other in (b"spine.trusted-web-cursor.v2\0", b"spine.people-cursor.v1\0"):
                self.assertFalse(hmac.compare_digest(mac, hmac.digest(KEY, other + raw, hashlib.sha256)))
            for altered in (
                "v2" + wire[4:], "pc1" + wire[4:], wire + "=", wire + "\n", wire[:-1] + "B",
                "cal1." + "a" * 8192 + "." + b64(mac),
            ):
                self.assertFalse(self.token.is_valid(altered))

    def test_closed_stream_keys_and_no_private_fields(self):
        for overlay in CASES["invalid_payload_overlays"]:
            self.assertFalse(self.validator.is_valid({**self.first, **overlay}), overlay)
        for field in self.first:
            self.assertFalse(self.validator.is_valid({k: v for k, v in self.first.items() if k != field}), field)
        for occurrence in ("selector", "a" * 300):
            self.validator.validate(dict(self.first, last_key=[*self.first["last_key"][:-1], occurrence]))
        self.assertFalse(self.validator.is_valid(dict(VECTORS["tokens"][1]["payload"], last_key=self.first["last_key"])))

    def test_mutated_bindings_invalidate_mac_and_private_family(self):
        changes = CASES["family_changes"]
        self.assertEqual(set(changes), set(self.first) - {"route", "contract_version", "stream", "last_key"})
        mac = hmac.digest(KEY, DOMAIN + canonical_json_bytes(self.first), "sha256")
        for field, replacement in changes.items():
            changed = {**self.first, field: replacement}
            self.validator.validate(changed)
            self.assertNotEqual(family(changed), VECTORS["family_digest"], field)
            changed_mac = hmac.digest(KEY, DOMAIN + canonical_json_bytes(changed), "sha256")
            self.assertFalse(hmac.compare_digest(mac, changed_mac), field)
        moved = dict(self.first, last_key=[*self.first["last_key"][:-1], "replayed"])
        self.assertEqual(family(moved), VECTORS["family_digest"])
        self.assertFalse(hmac.compare_digest(mac, hmac.digest(KEY, DOMAIN + canonical_json_bytes(moved), "sha256")))

    def test_original_deadlines_and_permission_transition(self):
        ttl = timedelta(seconds=RULES["lifetime"]["max_seconds"])
        for case in CASES["time_cases"]:
            p = {**self.first, **case.get("overlay", {})}
            self.validator.validate(p)
            issued, expires = (datetime.fromisoformat(p[k]) for k in ("issued_at_utc", "expires_at_utc"))
            evaluated = max(p["evaluated_at_utc"], p["authorization_evaluated_at_utc"])
            transition = p["authorization_valid_until_utc"]
            deadline = min(transition or p["expires_at_utc"], p["expires_at_utc"])
            error = None
            valid_window = evaluated <= p["issued_at_utc"] and issued < expires <= issued + ttl
            if not valid_window or (transition and transition <= p["authorization_evaluated_at_utc"]):
                error = "invalid_request"
            elif not p["issued_at_utc"] <= case["now"] < deadline:
                error = "access_changed"
            self.assertEqual(error, case["error"], case)
