"""CAL4 codec against the ratified vectors, re-signed with a non-fixture service key."""

import hmac
import secrets
import unittest
from unittest.mock import patch

from spine.core.canonical_json import canonical_json_bytes
from spine.web.calendar_cursor import CalendarCursorCodec
from spine.web.calendar_placement import CalendarSchemas
from spine.web.errors import WebError
from spine.web.read_contracts import ReadContracts
from tests.test_application_calendar_cursor import CASES, CONTRACTS, DOMAIN, KEY, RULES, VECTORS, b64


class CalendarCursorCodecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reads = ReadContracts(CONTRACTS)
        cls.schemas = CalendarSchemas(CONTRACTS / "schemas", cls.reads)
        cls.key = secrets.token_bytes(32)
        cls.codec = CalendarCursorCodec(cls.schemas, key=cls.key)
        cls.first = VECTORS["tokens"][0]["payload"]

    def sign(self, raw, *, domain=DOMAIN):
        return f"cal1.{b64(raw)}.{b64(hmac.digest(self.key, domain + raw, 'sha256'))}"

    def test_vectors_both_streams_and_key_rotation(self):
        rotated = CalendarCursorCodec(self.schemas)
        for case in VECTORS["tokens"]:
            payload = case["payload"]
            token = self.codec.encode(payload)
            self.assertEqual(token, self.sign(canonical_json_bytes(payload)))
            self.assertEqual(self.codec.decode(token), payload)
            with self.assertRaisesRegex(WebError, "invalid_request"):
                rotated.decode(token)
            with self.assertRaisesRegex(WebError, "invalid_request"):
                self.codec.decode(case["wire"])

    def test_refuse_short_non_bytes_and_public_keys(self):
        web_fixture_key = self.reads.artifacts["trusted-web-read-cursor-vectors.v2.json"]["public_test_key"].encode()
        for key in (b"", b"x" * 31, "x" * 32, KEY, web_fixture_key):
            with self.assertRaisesRegex(WebError, "admission_unavailable"):
                CalendarCursorCodec(self.schemas, key=key)

    def test_reject_bad_transport_and_wrong_domains_before_interpreting_json(self):
        raw = canonical_json_bytes(self.first)
        wire = self.sign(raw)
        _, data, signature = wire.split(".")
        # A noncanonical trailing sextet can decode to the very same MAC.
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        bad_tail = alphabet[alphabet.index(signature[-1]) + 1]
        invalid = (
            None,
            "",
            "cal1..",
            wire + ".",
            wire + "=",
            wire + "\n",
            wire + "é",
            wire[:-1] + bad_tail,
            f"cal1.{data}=.{signature}",
            f"cal1.A.{signature}",
            f"cal1.{data}.{b64(bytes(31))}",
            f"cal1.{data}.{b64(bytes(32))}",
            f"v2.{data}.{signature}",
            f"pc1.{data}.{signature}",
            self.sign(raw, domain=b"spine.trusted-web-cursor.v2\0"),
            self.sign(raw, domain=b"spine.people-cursor.v1\0"),
        )
        with patch("spine.web.calendar_cursor.json.loads", side_effect=AssertionError("unauthenticated JSON")):
            for token in invalid:
                with self.assertRaisesRegex(WebError, "invalid_request"):
                    self.codec.decode(token)

    def test_authenticated_noncanonical_bytes_and_invalid_payloads(self):
        raw = canonical_json_bytes(self.first)
        for malformed in (b"\xff", b" " + raw, b'{"route":"calendar.range",' + raw[1:], b'{"x":1}', b'"\\ud800"'):
            with self.assertRaisesRegex(WebError, "invalid_request"):
                self.codec.decode(self.sign(malformed))
        for overlay in [
            *CASES["invalid_payload_overlays"],
            {"issued_at_utc": "2026-02-29T08:00:01Z"},
            {"authorization_evaluated_at_utc": "2026-12-12T08:00:02Z"},
            {"expires_at_utc": self.first["issued_at_utc"]},
        ]:
            with self.subTest(overlay=overlay), self.assertRaisesRegex(WebError, "invalid_request"):
                self.codec.decode(self.sign(canonical_json_bytes({**self.first, **overlay})))

    def test_static_order_then_live_clock_and_transition(self):
        for case in CASES["time_cases"]:
            with self.subTest(case=case):
                payload = {**self.first, **case.get("overlay", {})}
                token = self.sign(canonical_json_bytes(payload))
                if case["error"] == "invalid_request":
                    with self.assertRaisesRegex(WebError, "invalid_request"):
                        self.codec.decode(token)
                    continue
                decoded = self.codec.decode(token)
                if case["error"]:
                    with self.assertRaisesRegex(WebError, case["error"]):
                        self.codec.check_time(decoded, case["now"])
                else:
                    self.codec.check_time(decoded, case["now"])
        with self.assertRaisesRegex(WebError, "admission_unavailable"):
            self.codec.check_time(self.first, "bad-clock")

    def test_token_byte_ceiling_never_truncates_occurrence_identity(self):
        limit = RULES["codec"]["max_token_bytes"]
        max_payload = (limit - len("cal1..") - len(b64(bytes(32)))) * 3 // 4
        key = "x" * (max_payload - len(canonical_json_bytes(self.first)))
        payload = dict(self.first, last_key=[*self.first["last_key"][:-1], key])
        token = self.codec.encode(payload)
        self.assertEqual(len(token), limit)
        self.assertEqual(self.codec.decode(token), payload)
        payload["last_key"][-1] += "x"
        with self.assertRaisesRegex(WebError, "capacity_exceeded"):
            self.codec.encode(payload)
        with self.assertRaisesRegex(WebError, "invalid_request"):
            self.codec.decode(self.sign(canonical_json_bytes(payload)))
