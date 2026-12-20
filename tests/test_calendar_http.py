"""Calendar application HTTP qualification against disposable, selected-operator ledgers."""

import json
from dataclasses import replace
from unittest.mock import patch

from spine.core.canonical_json import canonical_json_bytes
from spine.web.http import create_app
from tests.test_application_calendar_contracts import REG, wire
from tests.test_application_calendar_read import AT, CalendarReadCase, MeasuredBudget, instant

DISCOVERY = REG["discovery"]["path"]
RANGE = REG["capability"]["path"]


class CalendarHTTPTests(CalendarReadCase):
    def setUp(self):
        super().setUp()
        self.app = create_app(self.service.config)
        self.client = self.app.test_client()
        self.calendar = self.app.extensions["spine_calendar_service"]
        self.calendar.now = lambda: AT

    def headers(self, subject="owner"):
        return {
            "Host": self.service.config.host,
            "Origin": self.service.config.origin,
            "Content-Type": "application/json",
            "X-Spine-Account-ID": self.accounts[subject],
            "X-Spine-Selection-ID": "selection",
        }

    def get(self, **kwargs):
        return self.client.get(DISCOVERY, headers=kwargs.pop("headers", self.headers()), **kwargs)

    def post(self, body, **kwargs):
        return self.client.post(RANGE, headers=kwargs.pop("headers", self.headers()), json=body, **kwargs)

    def check_headers(self, response, status):
        self.assertEqual(response.status_code, status, response.get_json())
        self.assertEqual(response.mimetype, "application/json")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertNotIn("Access-Control-Allow-Origin", response.headers)

    def success(self, response, *, discovery=False):
        self.check_headers(response, 200)
        value = response.get_json()
        if discovery:
            self.calendar.contracts.validate_capabilities(value)
        else:
            self.assertTrue(self.schemas.response.is_valid(value))
        self.assertEqual(value["identity_basis"], "self_selected")
        self.assertEqual(value["selection_id"], "selection")
        self.assertEqual(response.data, canonical_json_bytes(value))
        return value

    def failure(self, response, code="invalid_request", *, status=None, echo="selection"):
        self.check_headers(response, status or REG["transport"]["http_status"][code])
        value = response.get_json()
        self.calendar.contracts.validate_error(value)
        self.assertEqual(value["error"], {"code": code, "message": "Read unavailable."})
        self.assertEqual(value["selection_id"], echo)
        self.assertNotIn("result", value)
        return value["correlation_id"]

    def test_exact_discovery_no_graph_queries_and_independent_visibility(self):
        self.assertIs(self.calendar.pager.pager, self.app.extensions["spine_read_service"].pager)
        routes = {
            (rule.rule, method)
            for rule in self.app.url_map.iter_rules()
            if rule.rule.startswith("/api/v1/application/")
            for method in rule.methods - {"HEAD", "OPTIONS"}
        }
        self.assertEqual(routes, {(DISCOVERY, "GET"), (RANGE, "POST")})
        event = self.appointment("private-é", instant("2026-12-12T08:00:00Z"))
        self.own(event)
        before = self.db.execute("PRAGMA data_version").fetchone()[0]
        for subject in ("owner", "other"):
            headers = self.headers(subject)
            get_headers = dict(headers)
            del get_headers["Origin"], get_headers["Content-Type"]
            budget = MeasuredBudget(self.reads, self.service.config)
            with patch("spine.web.calendar_service.CalendarBudget", return_value=budget):
                discovery = self.success(self.get(headers=get_headers), discovery=True)
            self.assertEqual(discovery["result"], REG["capability"])
            self.assertEqual(discovery["subject_id"], subject)
            self.assertEqual(sum("FROM web_operators w" in s for s in budget.sql), 2)
            for table in ("coordination_items", "subject_memberships", "access_grants", "item_access_owners"):
                self.assertFalse(any(f"FROM {table}" in s for s in budget.sql))
            page = self.success(self.post(self.body(), headers=headers))
            self.assertEqual(
                {k: v for k, v in discovery.items() if not k.startswith("result")},
                {k: v for k, v in page.items() if not k.startswith("result")},
            )
            self.assertEqual([r["item_id"] for r in page["result"]["entries"]], [event] if subject == "owner" else [])
        self.assertEqual(self.db.execute("PRAGMA data_version").fetchone()[0], before)

    def test_exact_routes_and_request_integrity(self):
        headers = self.headers()
        for method, path in (
            ("POST", DISCOVERY),
            ("GET", RANGE),
            ("OPTIONS", DISCOVERY),
            ("POST", RANGE + "/"),
            ("POST", RANGE.replace("/calendar", "//calendar")),
            ("GET", DISCOVERY.replace("capabilities", "%63apabilities")),
            ("GET", DISCOVERY + "/extra"),
        ):
            with self.subTest(method=method, path=path):
                self.failure(self.client.open(path, headers=headers, method=method), "operation_unavailable")
        self.failure(self.get(data="{}"))
        self.failure(self.get(data=b"x" * 1048577), status=413)
        self.failure(self.get(query_string={"account": "owner"}))
        self.failure(self.post(self.body(), query_string={"cursor": "x"}))
        for request in (self.get, lambda **kwargs: self.post(self.body(), **kwargs)):
            for change, code in (
                ({"Host": "foreign.invalid"}, 403),
                ({"Origin": "https://foreign.invalid"}, 403),
                ({"X-Spine-Actor-ID": "other"}, 400),
                ({"X-Spine-Owner-ID": "owner"}, 400),
                ({"Forwarded": "for=other"}, 400),
                ({"X-Forwarded-For": "other"}, 400),
                ({"X-Spine-Account-ID": "owner,other"}, 400),
            ):
                with self.subTest(headers=change):
                    self.failure(request(headers={**headers, **change}), status=code)
            self.failure(request(headers={**headers, "X-Spine-Selection-ID": "one,two"}), echo=None)
            self.failure(request(headers={k: v for k, v in headers.items() if k != "X-Spine-Selection-ID"}), echo=None)
            self.failure(request(headers={**headers, "X-Spine-Account-ID": "missing"}), "identity_unavailable")
        self.failure(self.post(self.body(), headers={k: v for k, v in headers.items() if k != "Origin"}), status=403)
        self.failure(self.post(self.body(), headers={**headers, "Content-Type": "text/plain"}))

    def test_oversize_malformed_and_unsupported_body_shapes(self):
        nested = b'{"a":' + b"[" * 600 + b"]" * 600 + b"}"
        for raw in (b'{"request":{},"request":{}}', b'{"a":NaN}', b'{"a":"\\ud800"}', b'{"a":"\xff"}', b"[]", nested):
            self.failure(self.client.post(RANGE, headers=self.headers(), data=raw))
        raw = canonical_json_bytes(self.body()).ljust(1048576)
        self.success(self.client.post(RANGE, headers=self.headers(), data=raw))
        self.failure(self.client.post(RANGE, headers=self.headers(), data=raw + b" "), status=413)
        for invalid in (
            wire("invalid_actor"),
            wire("invalid_client_clock"),
            dict(self.body(), contract_version="spine.trusted-web-api.v2"),
            dict(self.body(), command_id="receipt"),
            self.body(owner="owner"),
            self.body(item_id="id"),
            self.body(limit="1\n"),
            self.body(limit=2),
            self.body(include=["actions", "actions"]),
        ):
            self.failure(self.post(invalid))
        self.failure(self.post(self.body(timezone_database_version="missing")), "domain_failure")

    def test_capacity_denies_both_routes_without_partial_data(self):
        limited = create_app(replace(self.service.config, sql_steps=10)).test_client()
        self.failure(limited.get(DISCOVERY, headers=self.headers()), "capacity_exceeded")
        self.failure(limited.post(RANGE, headers=self.headers(), json=self.body()), "capacity_exceeded")

    def test_no_partial_success_on_authority_change_or_internal_error(self):
        def changed():
            with self.db:
                self.db.execute("UPDATE ledger_access_state SET access_epoch=access_epoch+1")

        self.calendar.before_release = changed
        first = self.failure(self.get(), "access_changed")
        second = self.failure(self.post(self.body()), "access_changed")
        self.assertNotEqual(first, second)
        self.calendar.before_release = None
        with patch.object(self.calendar, "range", side_effect=RuntimeError("private diagnostic detail")):
            result = self.post(self.body())
            self.failure(result, "admission_unavailable")
            self.assertNotIn(b"private diagnostic", result.data)
        with self.db:
            self.db.execute("DROP INDEX calendar_bare_relation_endpoints_idx")
        self.failure(self.get(), "admission_unavailable")
        self.failure(self.post(self.body()), "admission_unavailable")

    def test_paged_calendar_reads_ignore_hidden_followers_and_reject_cross_selection(self):
        a = self.appointment("a", instant("2026-12-12T08:00:00Z"))
        b = self.appointment("b", instant("2026-12-12T10:00:00Z"))
        self.own(a, b)
        body = self.body(limit="1", include=["people", "linked_items"])
        first = self.success(self.post(body))
        hidden = self.related(a)
        self.assertEqual(self.success(self.post(body)), first)
        token = first["result"]["next_cursor"]
        self.assertNotIn(hidden, json.dumps(self.calendar.pager.codec.decode(token)))
        body["request"]["cursor"] = token
        self.failure(self.post(body, headers=self.headers("other")), "access_changed")
        self.failure(self.post(dict(body, expected_access_epoch=first["access_epoch"])))
        self.failure(self.post(self.body(limit="1", cursor=token)))
        final = self.success(self.post(body))["result"]
        self.assertEqual(final["source_snapshot_hash"], first["result"]["source_snapshot_hash"])
        self.assertEqual([entry["item_id"] for entry in final["entries"]], [b])
        self.assertIsNone(final["next_cursor"])
        self.calendar.now = lambda: "2026-09-01T09:15:00Z"
        self.failure(self.post(body), "access_changed")
