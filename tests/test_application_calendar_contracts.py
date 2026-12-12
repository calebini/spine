"""Cross-document conformance witnesses, not an HTTP service or a persisted calendar."""

import base64
import copy
import hmac
import json
import unittest
from datetime import UTC, date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from spine import IMPLEMENTED_CONTRACT_VERSIONS
from spine.core.canonical_json import canonical_json_bytes
from spine.core.hashing import hash_canonical_json
from tests.test_application_calendar_cursor import DOMAIN, KEY, RULES, VECTORS, family, query_preimage
from tests.test_application_calendar_placement import FORMATS, assert_placement
from tests.test_application_calendar_sections import assert_sections

ROOT = Path(__file__).parents[1]
CONTRACTS = ROOT / "contracts"
SCHEMAS = CONTRACTS / "schemas"
CASES = ROOT / "tests/fixtures/application_calendar"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def wire(stem):
    return load(CASES / "wire" / f"{stem}.json")


REG = load(CONTRACTS / "application-calendar.v1.json")
ROUTE = REG["capability"]["route"]
IDENTITY = (
    "account_id",
    "subject_id",
    "selection_id",
    "account_revision",
    "subject_revision",
    "account_subject_binding_revision",
    "access_epoch",
)


def view_bounds(query):
    first, stop = (date.fromisoformat(query[k]) for k in ("start_date", "end_date_exclusive"))
    assert 1 <= (stop - first).days <= int(REG["capability"]["max_civil_days"])
    zone = ZoneInfo(query["timezone"])
    bounds = []
    for day in first, stop:
        civil = datetime.combine(day, time.min)
        instants = {civil.replace(tzinfo=zone, fold=f).astimezone(UTC) for f in (0, 1)}
        assert len(instants) == 1
        instant = instants.pop()
        assert instant.astimezone(zone).replace(tzinfo=None) == civil
        bounds.append(instant.strftime("%Y-%m-%dT%H:%M:%SZ"))
    return bounds


def row_key(row):
    if "placement" not in row:
        return ("unplaced", [row["item_id"]])
    p = row["placement"]
    return (
        "resolved",
        [
            p["view_local_date"],
            "0" if p["all_day"] else "1",
            p["sort_at_utc"],
            p["anchor_role"],
            row["item_id"],
            (p["occurrence"] or {}).get("occurrence_key", ""),
        ],
    )


def assert_links(rows, link_map):
    """No unclaimed or unreferenced evidence, even on a continuation."""
    relations, endpoints = link_map["relations"], link_map["endpoints"]
    memberships = {}
    for row in rows:
        section = row["sections"]["linked_items"]
        if "value" in section:
            ids = section["value"]["relation_ids"]
            assert memberships.setdefault(row["item_id"], ids) == ids
    required = {key for ids in memberships.values() for key in ids}
    assert [r["relation_id"] for r in relations] == sorted(required)
    referenced = set()
    for edge in relations:
        pair = {edge["source_item_id"], edge["target_item_id"]}
        referenced.update(pair)
        for root, keys in memberships.items():
            assert (root in pair) == (edge["relation_id"] in keys)
    assert [e["item_id"] for e in endpoints] == sorted(referenced)
    for endpoint in endpoints:
        for root in rows:
            if root["item_id"] == endpoint["item_id"]:
                for key in endpoint:
                    if key == "title" and root.get("placement", {}).get("occurrence"):
                        continue  # Effective occurrence overlay, not the endpoint title.
                    assert root[key] == endpoint[key]


def assert_page(page, preimage):
    result = page["result"]
    query = preimage["request"]
    assert result["query"] == query
    assert result["query_hash"] == hash_canonical_json(preimage)
    assert view_bounds(query) == [result["range_start_utc"], result["range_end_utc"]]
    if preimage["expected_access_epoch"] is not None:
        assert page["access_epoch"] == preimage["expected_access_epoch"]
    rows = result["entries"] + result["unplaced_items"]
    assert len(rows) <= int(query["limit"])
    for row in rows:
        assert_sections(row, query["include"])
        if "placement" in row:
            p = row["placement"]
            assert_placement(
                p,
                view_zone=query["timezone"],
                range_start=query["start_date"],
                range_end=query["end_date_exclusive"],
                evaluated_at_utc=result["evaluated_at_utc"],
            )
            open_item = row["detail_status"] in {"scheduled", "open"}
            active_occurrence = p["occurrence"] is None or p["occurrence"]["actionable"]
            deferred = (p["defer"] or {}).get("state") == "deferred"
            assert p["actionable"] == (open_item and active_occurrence and not deferred)
    assert_links(rows, result["link_map"])
    assert len(canonical_json_bytes(page)) <= REG["limits"]["response_bytes"]


def assert_chain(pages):
    results = [page["result"] for page in pages]
    first = results[0]
    entries, unplaced = [], []
    link_map = {"relations": {}, "endpoints": {}}
    sections = {}
    identities = set()
    keys = []
    for i, (page, result) in enumerate(zip(pages, results, strict=True)):
        for k in IDENTITY:
            assert page[k] == pages[0][k]
        for k in ("coverage", "source_snapshot_hash", "query_hash", "evaluated_at_utc", "query"):
            assert result[k] == first[k]
        assert result["has_more"] == (i + 1 < len(pages))
        for kind, field in (("relations", "relation_id"), ("endpoints", "item_id")):
            for item in result["link_map"][kind]:
                assert link_map[kind].setdefault(item[field], item) == item
        entries.extend(result["entries"])
        unplaced.extend(result["unplaced_items"])
        for row in result["entries"] + result["unplaced_items"]:
            root = row["item_id"]
            assert sections.setdefault(root, (row["current_version"], row["sections"])) == (row["current_version"], row["sections"])
            occ = row.get("placement", {}).get("occurrence") or {}
            key = (root, occ.get("occurrence_key"))
            assert key not in identities
            identities.add(key)
            keys.append(row_key(row))
    assert keys == sorted(keys)
    assert not {e["item_id"] for e in entries}.intersection(u["item_id"] for u in unplaced)
    assert first["coverage"] == ("incomplete" if unplaced else "complete")
    whole_map = {k: [items[i] for i in sorted(items)] for k, items in link_map.items()}
    assert_links(entries + unplaced, whole_map)
    snapshot = {
        "contract_version": REG["snapshot"]["contract_version"],
        "route": ROUTE,
        "query_hash": first["query_hash"],
        "evaluated_at_utc": first["evaluated_at_utc"],
        "coverage": first["coverage"],
        "entries": entries,
        "unplaced_items": unplaced,
        "link_map": whole_map,
    }
    assert set(snapshot) == set(REG["snapshot"]["fields"])
    assert hash_canonical_json(snapshot) == first["source_snapshot_hash"]


class CalendarContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        files = sorted((SCHEMAS / "application-calendar").glob("*.schema.json"))
        docs = [load(path) for path in files + [SCHEMAS / "trusted-web-read-types.schema.json", SCHEMAS / "people/types.schema.json"]]
        registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in docs)
        cls.validators = {}
        for path, doc in zip(files, docs[: len(files)], strict=True):
            Draft202012Validator.check_schema(doc)
            assert doc["$id"] == "https://cortext.local/spine/" + path.relative_to(ROOT).as_posix()
            cls.validators[path.name.split(".")[0]] = Draft202012Validator(doc, registry=registry, format_checker=FORMATS)

    def test_ratified_source_only_and_predecessor_ceiling(self):
        manifest = load(ROOT / REG["fixture_manifest"])
        for document in (REG, RULES, manifest):
            self.assertEqual(document["status"], "ratified_source_only")
            self.assertEqual(document["ratified"], REG["ratified"])
        self.assertEqual(RULES["contract_version"], REG["capability"]["cursor_contract"])
        self.assertCountEqual(
            manifest["pending_evidence"],
            ["backend_release_and_query_budget_tests", "live_consumer_request_and_output_trace"],
        )
        self.assertFalse(REG["read"]["writes"] or REG["runtime_implemented"])
        for version in (
            REG["contract_version"],
            REG["api_contract"],
            REG["capability"]["result_contract"],
            REG["capability"]["cursor_contract"],
            REG["snapshot"]["contract_version"],
        ):
            self.assertNotIn(version, IMPLEMENTED_CONTRACT_VERSIONS)
        people = load(CONTRACTS / "people-and-responsibility.v1.json")
        reads = load(CONTRACTS / "trusted-web-read-normalization.v1.json")
        self.assertEqual(REG["prerequisites"], [reads["contract_version"], people["contract_version"]])
        for limits in (people["limits"], reads["bounds"]):
            for key in REG["limits"].keys() & limits.keys():
                self.assertLessEqual(REG["limits"][key], int(limits[key]), key)
        self.assertEqual(REG["capability"]["sections"], sorted(self.validators["sections"].schema["properties"]))
        discovery = wire("capabilities")
        revision = load(CONTRACTS / "trusted-web-read-cursor-vectors.v2.json")["subject_revision_vector"]
        self.assertEqual(discovery["subject_revision"], str(int(hash_canonical_json(revision["preimage"]), 16) + 1))
        self.assertEqual(discovery["subject_id"], revision["preimage"]["subject"]["subject_id"])
        self.validators["capabilities"].validate(discovery)
        self.assertEqual(discovery["result"], REG["capability"])
        self.assertEqual(discovery["result_contract"], REG["contract_version"])
        discovery["result"]["write"] = True
        self.assertFalse(self.validators["capabilities"].is_valid(discovery))

    def test_inventory_and_schema_outcomes(self):
        manifest = load(ROOT / REG["fixture_manifest"])
        self.assertEqual(ROOT / manifest["fixture_directory"], CASES)
        self.assertEqual(manifest["schema_directory"], REG["schema_directory"])
        self.assertEqual(load(ROOT / manifest["registry"]), REG)
        self.assertTrue((ROOT / manifest["companion"]).is_file())
        seen = set()
        for suite in manifest["suites"]:
            self.assertTrue((ROOT / suite["test"]).is_file())
            for case in suite["cases"]:
                path = CASES / case["path"]
                with self.subTest(path=case["path"]):
                    self.assertNotIn(path, seen)
                    seen.add(path)
                    value = load(path)
                    if case["expect"] == "semantic_vectors":
                        self.assertNotIn("schema", case)
                        self.assertTrue(value)
                        continue
                    name, _, fragment = case["schema"].partition("#")
                    validator = self.validators[name.removesuffix(".schema.json")]
                    self.assertTrue(validator.schema["$id"].endswith("/" + name))
                    if fragment:
                        validator = validator.evolve(schema={"$ref": validator.schema["$id"] + "#" + fragment})
                    self.assertIn(case["expect"], {"accept", "schema_reject", "semantic_reject"})
                    self.assertEqual(validator.is_valid(value), case["expect"] != "schema_reject")
        self.assertEqual(seen, set(CASES.rglob("*.json")))

    def test_request_is_not_a_command_or_a_clock(self):
        valid = self.validators["request"]
        for request in [wire("request"), wire("request_minimal"), wire("request_continuation"), *(q["input"] for q in VECTORS["queries"])]:
            valid.validate(request)
        self.assertEqual(query_preimage(wire("request")), query_preimage(wire("request_continuation")))
        self.assertFalse(valid.is_valid(wire("invalid_actor")))
        self.assertFalse(valid.is_valid(wire("invalid_client_clock")))
        base = wire("request_minimal")
        for field, value in (
            ("include", ["people", "people"]),
            ("include", ["owner"]),
            ("limit", 1),
            ("limit", "0"),
            ("limit", "101"),
            ("limit", "1\n"),
            ("limit", "01"),
            ("start_date", "2026-02-29"),
            ("timezone_database_version", "system_current"),
            ("cursor", "v2.invalid"),
            ("item_ids", ["class"]),
            ("access_epoch", "4"),
        ):
            with self.subTest(field=field, value=value):
                self.assertFalse(valid.is_valid(dict(base, request={**base["request"], field: value})))
        for guard in (None, "0", "01", 4):
            self.assertFalse(valid.is_valid(dict(base, expected_access_epoch=guard)))
        for field in REG["query"]["required"]:
            partial = copy.deepcopy(base)
            del partial["request"][field]
            self.assertFalse(valid.is_valid(partial))
        for change in (
            {"end_date_exclusive": "2026-12-12"},
            {"end_date_exclusive": "2027-01-13"},
            {"timezone": "Unavailable/Zone"},
            {"timezone": "Pacific/Apia", "start_date": "2011-12-30", "end_date_exclusive": "2012-01-01"},
        ):
            with self.assertRaises((AssertionError, ZoneInfoNotFoundError)):
                view_bounds({**base["request"], **change})

    def test_signed_pages_and_full_snapshot(self):
        pages = [wire(f"page_{i}") for i in range(1, 4)]
        for field in IDENTITY:
            self.assertEqual(pages[0][field], wire("capabilities")[field])
        preimage = query_preimage(wire("request"))
        families = set()
        for page in pages:
            self.validators["response"].validate(page)
            assert_page(page, preimage)
            result = page["result"]
            if result["has_more"]:
                prefix, data, signature = result["next_cursor"].split(".")
                self.assertEqual(prefix, "cal1")
                raw = base64.urlsafe_b64decode(data + "==")
                self.assertEqual(base64.urlsafe_b64decode(signature + "="), hmac.digest(KEY, DOMAIN + raw, "sha256"))
                payload = json.loads(raw)
                self.assertEqual(canonical_json_bytes(payload), raw)
                self.validators["cursor"].validate(payload)
                families.add(family(payload))
                for field in IDENTITY:
                    self.assertEqual(payload[field], page[field])
                for field in ("query_hash", "source_snapshot_hash", "evaluated_at_utc"):
                    self.assertEqual(payload[field], result[field])
                self.assertEqual((payload["stream"], payload["last_key"]), row_key((result["entries"] + result["unplaced_items"])[-1]))
        self.assertEqual(len(families), 1)
        self.assertEqual(pages[0]["result"]["next_cursor"], wire("request_continuation")["request"]["cursor"])
        assert_chain(pages)

    def test_single_page_equivalence_and_empty_is_not_unknown(self):
        request = wire("request")
        request["request"]["limit"] = "100"
        single = wire("single_page")
        assert_page(single, query_preimage(request))
        assert_chain([single])
        first, second, last = (wire(f"page_{i}")["result"] for i in range(1, 4))
        full = single["result"]
        self.assertEqual(full["entries"], first["entries"] + second["entries"])
        self.assertEqual(full["unplaced_items"], last["unplaced_items"])
        self.assertEqual(full["link_map"], first["link_map"])
        self.assertNotEqual(full["source_snapshot_hash"], first["source_snapshot_hash"])
        self.assertEqual(full["coverage"], "incomplete")
        empty = wire("empty")
        assert_page(empty, query_preimage(wire("request_minimal")))
        assert_chain([empty])
        self.assertEqual(empty["result"]["coverage"], "complete")
        self.assertFalse(empty["result"]["entries"] or empty["result"]["unplaced_items"])

    def test_terminal_filter_and_parent_occurrence_actionability(self):
        # A terminal parent does not rewrite the occurrence's own lifecycle or flag.
        for parent, lifecycle, actionable in (
            ("scheduled", None, True),
            ("cancelled", None, False),
            ("scheduled", "active", True),
            ("scheduled", "cancelled", False),
            ("cancelled", "active", False),
        ):
            for include in (False, True):
                with self.subTest(parent=parent, lifecycle=lifecycle, include_terminal=include):
                    page = wire("empty")
                    result = page["result"]
                    result["query"]["include_terminal"] = include
                    preimage = query_preimage({"contract_version": REG["api_contract"], "request": result["query"]})
                    result["query_hash"] = hash_canonical_json(preimage)
                    placement = wire("page_2")["result"]["entries"][0]["placement"]
                    placement["actionable"] = actionable
                    if lifecycle is not None:
                        placement["occurrence"] = {
                            "occurrence_id": "class-r2",
                            "occurrence_key": "selector-2026-12-12",
                            "recurrence_set_id": "class-series",
                            "recurrence_revision_id": "revision-2",
                            "source_item_version": "2",
                            "lifecycle": lifecycle,
                            "actionable": lifecycle == "active",
                        }
                    else:
                        self.assertIsNone(placement["occurrence"])
                    result["entries"] = [
                        {
                            "item_id": "class",
                            "item_type": "event",
                            "current_version": "2",
                            "status": "active",
                            "detail_status": parent,
                            "title": "Science class",
                            "placement": placement,
                            "sections": {
                                key: {"scope": "authorized_only", "availability": "not_requested"} for key in REG["capability"]["sections"]
                            },
                        }
                    ]
                    snapshot = result | {"route": ROUTE, "contract_version": REG["snapshot"]["contract_version"]}
                    result["source_snapshot_hash"] = hash_canonical_json({k: snapshot[k] for k in REG["snapshot"]["fields"]})
                    if not include and (parent == "cancelled" or lifecycle == "cancelled"):
                        self.assertFalse(self.validators["response"].is_valid(page))
                        continue
                    self.validators["response"].validate(page)
                    assert_page(page, preimage)
                    assert_chain([page])
                    placement["actionable"] = not actionable
                    with self.assertRaises(AssertionError):
                        assert_page(page, preimage)

    def test_protected_facts_and_false_completion_are_rejected(self):
        valid = self.validators["response"]
        for page_id, path, value in (
            (1, ("query", "cursor"), wire("page_1")["result"]["next_cursor"]),
            (1, ("entries", 0, "detail_status"), "scheduled"),
            (1, ("entries", 0, "detail_status"), "done"),
            (1, ("entries", 0, "placement", "actionable"), True),
            (1, ("link_map", "relations", 0, "binding_id"), "private"),
            (1, ("link_map", "relations", 0, "metadata"), {}),
            (1, ("link_map", "endpoints", 0, "owner_id"), "hidden"),
            (1, ("entries",), []),
            (1, ("next_cursor",), None),
            (2, ("entries", 0, "placement", "anchor_role"), "task_due"),
            (3, ("unplaced_items", 0, "time", "due"), "2026-12-10"),
            (3, ("unplaced_items", 0, "actionable"), False),
            (3, ("unplaced_items", 0, "time", "reason_code"), "source_forbidden"),
            (3, ("coverage",), "complete"),
            (3, ("unplaced_items",), []),
        ):
            page = wire(f"page_{page_id}")
            node = page["result"]
            for field in path[:-1]:
                node = node[field]
            node[path[-1]] = value
            with self.subTest(path=path):
                self.assertFalse(valid.is_valid(page))
        for mutation in ("unrelated", "missing", "inverted", "private", "double", "changed"):
            page = wire("page_1")
            data = page["result"]
            links = data["link_map"]
            if mutation == "unrelated":
                links["endpoints"].append(dict(links["endpoints"][0], item_id="x"))
            elif mutation == "missing":
                links["endpoints"].pop()
            elif mutation == "inverted":
                links["relations"][0]["source_item_id"] = "stranger"
            elif mutation == "private":
                data["entries"][0]["sections"]["linked_items"]["value"]["relation_ids"] = []
            elif mutation == "double":
                data["unplaced_items"] = wire("page_3")["result"]["unplaced_items"]
            else:
                data["entries"][0]["current_version"] = "8"
            with self.subTest(mutation=mutation), self.assertRaises(AssertionError):
                assert_page(page, query_preimage(wire("request")))
        pages = [wire(f"page_{i}") for i in range(1, 4)]
        for field, altered in (("coverage", "complete"), ("evaluated_at_utc", "2026-12-12T08:01:00Z"), ("source_snapshot_hash", "1" * 64)):
            changed = copy.deepcopy(pages)
            changed[0]["result"][field] = altered
            with self.assertRaises(AssertionError):
                assert_chain(changed)
        pages[-1]["result"]["unplaced_items"][0]["title"] = "Another revision"
        with self.assertRaises(AssertionError):
            assert_chain(pages)

    def test_failure_is_generic(self):
        error = wire("error_access_changed")
        valid = self.validators["error"]
        for code in REG["transport"]["http_status"]:
            error["error"]["code"] = code
            valid.validate(error)
        self.assertFalse(valid.is_valid(dict(error, result={})))
        error["error"]["message"] = "Lost access to class."
        self.assertFalse(valid.is_valid(error))
