"""SPINE-112 contract witnesses. No app, database, clock, service keys or production codec."""

import base64
import hashlib
import hmac
import json
import unittest
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from spine import IMPLEMENTED_CONTRACT_VERSIONS
from spine.core.canonical_json import canonical_json_bytes as canonical
from spine.core.hashing import hash_canonical_json as digest
from tests import test_application_calendar_placement as temporal
from tests.test_application_calendar_contracts import IDENTITY, assert_links, row_key, view_bounds
from tests.test_application_calendar_placement import assert_placement

FORMATS = FormatChecker()
FORMATS.checks("spine-local-date-time", raises=ValueError)(temporal.local_datetime)


@FORMATS.checks("date-time", raises=ValueError)
def exact_utc(value):
    return not isinstance(value, str) or datetime.fromisoformat(value).isoformat().replace("+00:00", "Z") == value


ROOT = Path(__file__).parents[1]


def read(path):
    def unique(pairs):
        assert len(pairs) == len(dict(pairs))
        return dict(pairs)

    return json.loads((ROOT / path).read_text(encoding="utf-8"), object_pairs_hook=unique)


REG = read("contracts/application-calendar.v2.json")
LIMITS = REG["limits"]
GOV = read(REG["governance"])
RULES = read(REG["read"]["cursor_rules"])
MANIFEST = read(REG["fixture_manifest"])
CASES = ROOT / MANIFEST["fixture_directory"]
SCHEMAS = ROOT / REG["schema_directory"]


def example(name):
    return read(CASES / (name + ".json"))


def wire(name):
    return example("wire/" + name)


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def preimage(envelope):
    q = {**RULES["query"]["defaults"], **envelope["request"]}
    q.pop("cursor", None)
    assert len(set(q["include"])) == len(q["include"])
    q["include"] = sorted(q["include"])
    return dict(
        contract_version=envelope["contract_version"],
        route=REG["capability"]["route"],
        request=q,
        expected_access_epoch=envelope.get("expected_access_epoch"),
    )


def check_page(page, request):
    r = page["result"]
    pre = preimage(request)
    q = pre["request"]
    assert q == r["query"] and digest(pre) == r["query_hash"]
    assert view_bounds(q) == [r["range_start_utc"], r["range_end_utc"]]
    if "expected_access_epoch" in request:
        assert page["access_epoch"] == request["expected_access_epoch"]
    rows = r["entries"] + r["unplaced_items"]
    assert len(rows) <= int(q["limit"])
    for row in rows:
        sections = row["sections"]
        assert {k for k, v in sections.items() if v["availability"] != "not_requested"} == set(q["include"])
        if "value" in sections["people"]:
            person = sections["people"]["value"]["projection"]
            assert (person["item_id"], person["item_type"], person["item_version"]) == (
                row["item_id"],
                row["item_type"],
                row["current_version"],
            )
            roles = person["associations"]
            assert len({a["item_subject_role_id"] for a in roles}) == len(roles)
            ids = [a["subject_id"] for a in roles]
            assert ids == sorted(set(ids)) == [a["subject_id"] for a in person["subjects"]]
        links = sections["linked_items"].get("value", {}).get("relation_ids", [])
        assert links == sorted(set(links))
        if "placement" in row:
            p = row["placement"]
            assert_placement(
                p,
                view_zone=q["timezone"],
                range_start=q["start_date"],
                range_end=q["end_date_exclusive"],
                evaluated_at_utc=r["evaluated_at_utc"],
            )
            assert p["actionable"] == (
                row["detail_status"] in ("scheduled", "open")
                and (p["occurrence"] or {}).get("actionable", True)
                and (p["defer"] or {}).get("state") != "deferred"
            )
    assert_links(rows, r["link_map"])
    assert len(canonical(page)) <= LIMITS["response_bytes"]
    return rows


def check_stream(stream):
    seen = set()
    sections = {}
    for core in stream:
        identity = core["item_id"], core["current_version"]
        assert sections.setdefault(identity, core["sections"]) == core["sections"]
        stream_name, key = row_key(core)
        selector = (core["item_id"], key[-1] if stream_name == "resolved" else None)
        assert selector not in seen
        seen.add(selector)


def validity(p, now):
    auth, evaluated, issued, expiry = [
        datetime.fromisoformat(p[k]) for k in ("authorization_evaluated_at_utc", "evaluated_at_utc", "issued_at_utc", "expires_at_utc")
    ]
    end = p["authorization_valid_until_utc"]
    deadline = datetime.fromisoformat(end) if end else None
    if not max(auth, evaluated) <= issued < expiry <= issued + timedelta(seconds=900) or (deadline and deadline <= auth):
        return "invalid_request"
    if not issued <= now < expiry or (deadline and now >= deadline):
        return "access_changed"
    return "ok"


class CalendarSuccessor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        docs = {p.name: read(p) for p in SCHEMAS.glob("*.schema.json")}
        people = read("contracts/schemas/people/types.schema.json")
        registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in [*docs.values(), people])
        cls.val = {}
        for name, doc in docs.items():
            Draft202012Validator.check_schema(doc)
            assert doc["$id"] == "https://cortext.local/spine/" + (SCHEMAS / name).relative_to(ROOT).as_posix()
            cls.val[name.split(".")[0]] = Draft202012Validator(doc, registry=registry, format_checker=FORMATS)

    def test_inventory(self):
        pins = read("contracts/application-calendar-pins.v2.json")
        expected = {str(path.relative_to(ROOT)) for path in SCHEMAS.glob("*.schema.json")}
        expected.update(
            (
                "contracts/application-calendar.v2.json",
                REG["read"]["cursor_rules"],
                REG["governance"],
                "contracts/schemas/people/types.schema.json",
                "contracts/trusted-web-read-cursor.v2.json",
                "contracts/trusted-web-read-normalization.v1.json",
                "contracts/trusted-web-read-projection.v1.json",
                "contracts/people-and-responsibility.v1.json",
            )
        )
        assert set(pins["sha256"]) == expected and pins["scope"] == "source_only"
        for path, sha in pins["sha256"].items():
            assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == sha
        for tag in [
            REG["api_contract"],
            REG["contract_version"],
            REG["capability"]["result_contract"],
            REG["snapshot"]["contract_version"],
            RULES["contract_version"],
        ]:
            assert tag.endswith(".v2") and tag not in IMPLEMENTED_CONTRACT_VERSIONS
        assert not REG["runtime_implemented"] and not RULES["runtime_implemented"]
        assert REG["capability"] == wire("capabilities")["result"]
        assert REG["capability"]["cursor_contract"] == RULES["contract_version"] == RULES["codec"]["mac_domain"]
        assert REG["capability"]["sections"] == sorted(GOV["range"]["context_order"]) == sorted(REG["sections"])
        assert MANIFEST["schema_directory"] == REG["schema_directory"]
        assert set(REG["transport"]["http_status"]) == set(self.val["error"].schema["properties"]["error"]["properties"]["code"]["enum"])
        assert sorted(c["path"] for c in MANIFEST["cases"]) == sorted(p.relative_to(CASES).as_posix() for p in CASES.rglob("*.json"))
        for case in MANIFEST["cases"]:
            with self.subTest(path=case["path"]):
                obj = read(CASES / case["path"])
                if case["expect"] == "computed":
                    continue
                validator = self.val[case["schema"].split(".")[0]]
                if case["expect"] == "accept":
                    validator.validate(obj)
                elif case["expect"] == "semantic_reject":
                    validator.validate(obj)
                    with self.assertRaisesRegex(AssertionError, "empty due window"):
                        temporal.bounds(obj["expressed"])
                else:
                    assert case["expect"] == "schema_reject" and not validator.is_valid(obj)

    def test_complete_chain(self):
        vec = example("cursors/vectors")
        for query in vec["queries"]:
            self.val["request"].validate(query["input"])
            assert preimage(query["input"]) == query["preimage"]
            assert digest(query["preimage"]) == query["query_hash"]
        for kind, names in [
            ("request", ["page_1", "page_2", "page_3", "page_4"]),
            ("request_single", ["single_page"]),
            ("request_minimal", ["empty"]),
        ]:
            first = wire(names[0])
            r = first["result"]
            snap = {k: r[k] for k in ("query_hash", "evaluated_at_utc", "coverage")}
            snap.update(contract_version=REG["snapshot"]["contract_version"], route=RULES["route"], entries=[], unplaced_items=[])
            union = {"relations": {}, "endpoints": {}}
            stream = []
            for i, name in enumerate(names):
                page = wire(name)
                req = wire(kind) if i == 0 else wire(f"resume_{i + 1}")
                assert preimage(req) == preimage(wire(kind))
                rows = check_page(page, req)
                stream.extend(rows)
                result = page["result"]
                for k in IDENTITY:
                    assert first[k] == page[k]
                for k in ("coverage", "source_snapshot_hash", "query_hash", "evaluated_at_utc", "query"):
                    assert r[k] == result[k]
                for group, field in (("relations", "relation_id"), ("endpoints", "item_id")):
                    for part in result["link_map"][group]:
                        assert union[group].setdefault(part[field], part) == part
                for field in ("entries", "unplaced_items"):
                    snap[field].extend(result[field])
                assert result["has_more"] == (i + 1 < len(names))
                if result["has_more"]:
                    vector = vec["tokens"][i]
                    assert wire(f"resume_{i + 2}")["request"]["cursor"] == vector["token"] == result["next_cursor"]
                    p = vector["payload"]
                    assert row_key(rows[-1]) == (p["stream"], p["last_key"])
                    assert all(p[k] == page[k] for k in IDENTITY)
                    assert all(p[k] == r[k] for k in ("source_snapshot_hash", "query_hash", "evaluated_at_utc"))
            snap["link_map"] = {k: [m[key] for key in sorted(m)] for k, m in union.items()}
            assert_links(stream, snap["link_map"])
            keys = list(map(row_key, stream))
            check_stream(stream)
            assert keys == sorted(keys) and len({(k[0], tuple(k[1])) for k in keys}) == len(keys)
            assert not {x["item_id"] for x in snap["entries"]}.intersection(x["item_id"] for x in snap["unplaced_items"])
            assert snap["coverage"] == ("incomplete" if snap["unplaced_items"] else "complete")
            assert set(snap) == set(REG["snapshot"]["fields"])
            assert digest(snap) == r["source_snapshot_hash"]
            if stream:
                baseline = example("cursors/snapshot")["preimage"]
                assert snap == dict(baseline, query_hash=r["query_hash"])
                if kind == "request":
                    assert digest(snap) == example("cursors/snapshot")["source_snapshot_hash"]

    def test_tokens(self):
        v = example("cursors/vectors")
        key = bytes.fromhex(v["test_key_hex"])
        assert len(key) >= 32
        for record in v["tokens"]:
            p = record["payload"]
            self.val["cursor"].validate(p)
            raw = canonical(p)
            mac = hmac.digest(key, b"spine.application-calendar-cursor.v2\0" + raw, "sha256")
            assert record["token"] == f"cal2.{b64(raw)}.{b64(mac)}"
            for name in ("selection_id", "access_epoch", "query_hash", "source_snapshot_hash", "last_key", "expires_at_utc"):
                altered = canonical(dict(p, **{name: None}))
                assert not hmac.compare_digest(mac, hmac.digest(key, b"spine.application-calendar-cursor.v2\0" + altered, "sha256"))
            assert not hmac.compare_digest(mac, hmac.digest(key, b"spine.application-calendar-cursor.v1\0" + raw, "sha256"))
            assert digest({k: x for k, x in p.items() if k not in ("stream", "last_key")}) == v["family_digest"]
            assert len(record["token"]) <= RULES["codec"]["max_token_bytes"]
            for field in ("item_proofs", "catalog_generation", "hidden_neighbor"):
                assert not self.val["cursor"].is_valid(dict(p, **{field: "x"}))
            for at, outcome in example("integration/release")["deadlines"]:
                assert validity(p, datetime.fromisoformat(at)) == outcome
            stamp = datetime.fromisoformat(p["issued_at_utc"])
            assert validity(dict(p, authorization_valid_until_utc=p["authorization_evaluated_at_utc"]), stamp) == "invalid_request"
            assert validity(dict(p, authorization_valid_until_utc=None), stamp) == "ok"
        snapshot = example("cursors/snapshot")["preimage"]
        keys = list(map(row_key, snapshot["entries"] + snapshot["unplaced_items"]))
        for case, last, expected in example("integration/release")["cursor_controls"]:
            payload = dict(v["tokens"][-1]["payload"], stream="unplaced", last_key=last)
            self.val["cursor"].validate(payload)
            resume = (payload["stream"], payload["last_key"])
            assert (resume in keys) == (case != "missing")
            result = "ok" if resume in keys[:-1] else RULES["errors"]["missing_or_final_resume_position"]
            assert result == expected
        assert RULES["errors"]["malformed_selection_headers"] == "invalid_request"
        assert RULES["errors"]["no_admitted_identity"] == "identity_unavailable"

    def test_selectors_and_repeated_context(self):
        first = example("cursors/snapshot")["preimage"]["entries"][0]
        second = deepcopy(first)
        second["placement"]["sort_at_utc"] = "2026-12-13T12:00:00Z"
        for recurring in (False, True):
            if recurring:
                for core in (first, second):
                    core["placement"]["occurrence"] = example("placements/moved_dst")["occurrence"]
            assert row_key(first) != row_key(second)
            with self.assertRaises(AssertionError):
                check_stream([first, second])
        second["placement"]["occurrence"].update(occurrence_id="other", occurrence_key="selector-2026-03-14")
        second["title"] = "Changed for this occurrence"
        check_stream([first, second])
        second["sections"]["people"] = {
            "scope": "authorized_only",
            "availability": "unavailable",
            "coverage": "incomplete",
            "reason_code": "context_unavailable",
        }
        with self.assertRaises(AssertionError):
            check_stream([first, second])

    def test_closed_surfaces(self):
        assert not self.val["response"].is_valid(
            dict(wire("page_1"), result=dict(wire("page_1")["result"], evaluated_at_utc="2026-02-29T12:00:00Z"))
        )
        for name in ("work", "attempts", "policies", "actions", "links"):
            req = wire("request")
            req["request"]["include"] = [name]
            assert not self.val["request"].is_valid(req)
            page = wire("page_1")
            page["result"]["entries"][0]["sections"][name] = {"availability": "not_requested", "scope": "authorized_only"}
            assert not self.val["response"].is_valid(page)
        req = wire("request")
        assert not self.val["request"].is_valid(dict(req, contract_version="spine.application-calendar-api.v1"))
        assert not self.val["request"].is_valid(dict(req, actor_subject_id="client"))
        for k, bad in [
            ("cursor", wire("resume_2")["request"]["cursor"].replace("cal2.", "cal1.")),
            ("include", ["people", "people"]),
            ("timezone", "UTC\n"),
            ("limit", "0"),
            ("limit", "101"),
            ("start_date", "2026-02-29"),
            ("timezone_database_version", "system_current"),
        ]:
            assert not self.val["request"].is_valid(dict(req, request=dict(req["request"], **{k: bad})))
        for typ in ("project", "collection", "unknown"):
            for name in ("page_2", "page_3"):
                page = wire(name)
                r = page["result"]
                (r["entries"] or r["unplaced_items"])[0].update(item_type=typ, detail_status=None)
                assert not self.val["response"].is_valid(page)
        for typ, status in (("task", None), ("event", None), ("project", "open"), ("collection", "scheduled"), ("unknown", None)):
            page = wire("page_2")
            page["result"]["link_map"]["endpoints"][0].update(item_type=typ, detail_status=status)
            assert not self.val["response"].is_valid(page)
        for mutation in ("wrong_owner", "dangling", "query", "wrong_kind", "extra", "missing", "stale_due"):
            page = wire("page_2" if mutation != "stale_due" else "page_3")
            r = page["result"]
            row = (r["entries"] or r["unplaced_items"])[0]
            m = r["link_map"]
            if mutation == "wrong_owner":
                row["sections"]["people"]["value"]["projection"]["item_id"] = "other"
            elif mutation == "dangling":
                m["endpoints"].pop()
            elif mutation == "query":
                r["query"]["include"].reverse()
            elif mutation == "wrong_kind":
                m["relations"][0]["relation_type"] = "contains"
            elif mutation == "extra":
                m["relations"][0]["metadata"] = {}
            elif mutation == "missing":
                del m["endpoints"][-1]["detail_status"]
            else:
                row["due_at_utc"] = "2026-12-12T12:30:00Z"
            if mutation in ("wrong_owner", "dangling"):
                self.val["response"].validate(page)
                with self.assertRaises(AssertionError):
                    check_page(page, wire("request"))
            else:
                assert not self.val["response"].is_valid(page)

    def test_temporal(self):
        v = example("placements/selection_vectors")
        for stem, (zone, start, stop, now) in v["placements"].items():
            assert_placement(example("placements/" + stem), view_zone=zone, range_start=start, range_end=stop, evaluated_at_utc=now)
        # Reuse unchanged calendar arithmetic examples; no v1 discovery or access semantics.
        assert v == temporal.fixture("selection_vectors")
        for stem in v["placements"]:
            assert example("placements/" + stem) == temporal.fixture(stem)

    def test_authority_fences(self):
        v = example("integration/release")
        for bound, echo, current, expect in v["guards"]:
            result = "invalid_request" if bound != echo else "access_changed" if echo is not None and current != echo else "ok"
            assert result == expect
        for key, new, releasing, continuing in v["changes"]:
            old = v["facts"]
            changed = dict(old, **{key: new})
            assert old != changed
            for phase, outcome in (("release", releasing), ("continuation", continuing)):
                ignore = {"hidden_edge", "unrelated_title", "pin_unrelated_addition"}
                if phase == "release":
                    ignore.add("result")  # title/timing only; disclosure of the original remains proved
                result = "ok" if all(old[k] == changed[k] for k in old.keys() - ignore) else "access_changed"
                assert result == outcome
        for state, demand, expected in v["release_races"]:
            first = {
                "ready_failed": "admission_unavailable",
                "identity_denied": "identity_unavailable",
                "epoch_changed": "access_changed",
                "exhausted_before_epoch": "capacity_exceeded",
            }
            assert first.get(state, "capacity_exceeded" if demand > LIMITS["access_proof_rows_by_phase"]["release"] else "ok") == expected

    def test_charges(self):
        b = example("budgets/vectors")
        proofs = LIMITS["access_proof_rows_by_phase"]
        assert proofs == dict(assembly=100, release=100, borrowing=False, aggregate_maximum=200)
        assert read("contracts/people-and-responsibility.v1.json")["limits"]["access_proof_rows"] == 100
        assert GOV["applies_only_to"] == REG["capability"]["result_contract"]
        for a, r, resources, outcome in b["proof_cases"]:
            assert (a <= proofs["assembly"] and r <= proofs["release"] and resources <= LIMITS["resolved_resources"]) == (outcome == "ok")
        d = b["directory"]
        for _ties in d["future_ties"]:
            assert (
                sum(
                    d[k]
                    for k in (
                        "identity",
                        "caller_memberships",
                        "owner_rows",
                        "grants",
                        "non_self_labels",
                        "target_memberships",
                        "additional_directory_only",
                    )
                )
                == d["expected"]
            )
        for roots, owners, grants, expected in b["links"]:
            assert roots + owners + grants <= 100
            assert roots * (owners + 2 * grants) == expected <= GOV["links"]["maximum_assembly_drivers"]
        opt = LIMITS["optional_vm_steps_per_phase"]
        for core, a, r, outcome in b["meter_cases"]:
            result = (
                "capacity_exceeded" if core > LIMITS["authorized_core_vm_steps"] else "context_unavailable" if max(a, r) >= opt else "ok"
            )
            assert result == outcome
        for core, a, r, outcome in b["consumption_cases"]:
            over = core > LIMITS["authorized_core_vm_steps"] or max(a, r) > opt or core + a + r > LIMITS["sqlite_vm_steps"]
            assert ("capacity_exceeded" if over else "within_ceiling") == outcome
        for prior, count, width, expected in b["scope_checks"]:
            ids = [chr(0x10000 + i) * width for i in range(count)]
            lower_bound = sum(len(s.encode("utf-8")) for s in ids)
            if prior + count > proofs["assembly"]:
                outcome = "capacity_exceeded"
            elif lower_bound > LIMITS["section_bytes"]:
                outcome = "context_unavailable"
            else:
                self.fail("A lower bound cannot establish a fitting section")
            assert outcome == expected
        for v in b["pages"]:
            sizes = v["increments"]
            fits = [
                i
                for i in range(1, min(v["limit"], len(sizes)) + 1)
                if v["base"] + sum(sizes[:i]) + (v["nonfinal"] if i < len(sizes) else 0) <= LIMITS["response_bytes"]
            ]
            assert max(fits, default=None) == v["expected"]
