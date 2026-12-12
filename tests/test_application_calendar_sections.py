"""Offline witnesses for SPINE-111 §4. These do not grant rights or test an HTTP endpoint."""

import copy
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

ROOT = Path(__file__).parents[1]
SCHEMAS = ROOT / "contracts/schemas"
CASES = ROOT / "tests/fixtures/application_calendar/sections"


def _case(name):
    return json.loads((CASES / f"{name}.json").read_text())


def assert_sections(entry, include, *, root_evidence=None):
    """Cross-field checks on an already schema-validated dated or unplaced entry."""
    sections = entry["sections"]
    assert {k for k, v in sections.items() if v["availability"] != "not_requested"} == set(include)
    if "value" in sections["people"]:
        people = sections["people"]["value"]["projection"]
        assert people["item_id"] == entry["item_id"]
        assert people["item_type"] == entry["item_type"]
        assert people["item_version"] == entry["current_version"]
        roles = people["associations"]
        assert len({r["item_subject_role_id"] for r in roles}) == len(roles)
        ids = [r["subject_id"] for r in roles]  # One managed role kind per item type.
        assert ids == sorted(set(ids)) == [s["subject_id"] for s in people["subjects"]]
    for section in ("attempts", "policies", "work"):
        if "value" in sections[section]:
            summary = sections[section]["value"]
            assert int(summary["count"]) == sum(map(int, summary["status_counts"].values()))
    if "value" in sections["linked_items"]:
        links = sections["linked_items"]["value"]["relation_ids"]
        assert links == sorted(set(links))
    if "value" in sections["actions"]:
        target = sections["actions"]["value"]
        placed = entry.get("placement")
        series = placed["occurrence"] if placed is not None else entry["recurrence"]
        assert target["target_scope"] == ("item" if series is None else "series")
        assert target["item_id"] == entry["item_id"]
        assert target["target_version"] == entry["current_version"]
        for operation, state in target["eligibility"].items():
            assert (state == "unsupported") == (operation == "task.complete" and entry["item_type"] == "event")
            if state == "eligible":
                assert entry["status"] == "active" and entry["detail_status"] in ("scheduled", "open")
        # A wire placement cannot prove current parent preconditions. Only the
        # offline vectors supply edit authority and independent root evidence.
        if root_evidence is not None:
            eligible = root_evidence["edit"] and entry["detail_status"] in ("scheduled", "open")
            base = "eligible" if eligible else "unmet"
            update = base
            if eligible and root_evidence["root_anchor"] != "local_instant":
                update = "not_established" if root_evidence["root_anchor"] is None else "unmet"
            assert target["eligibility"] == {
                "schedule.cancel": base, "schedule.update": update,
                "task.complete": base if entry["item_type"] == "task" else "unsupported",
            }


class CalendarSectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        docs = [json.loads((SCHEMAS / path).read_text()) for path in (
            "application-calendar/sections.schema.json", "trusted-web-read-types.schema.json", "people/types.schema.json"
        )]
        registry = Registry().with_resources((doc["$id"], Resource.from_contents(doc)) for doc in docs)
        Draft202012Validator.check_schema(docs[0])
        cls.sections = Draft202012Validator(docs[0], registry=registry)
        cls.links = Draft202012Validator({"$ref": docs[0]["$id"] + "#/$defs/link_map"}, registry=registry)

    def test_summary_and_people_evidence(self):
        sections = _case("all_available_task")
        entry = {
            **_case("link_map")["endpoints"][1], "sections": sections,
            "placement": {"occurrence": None},
        }
        self.sections.validate(sections)
        assert_sections(entry, sections)
        self.assertFalse(self.sections.is_valid(_case("invalid_assigned_as_unassigned")))
        people = sections["people"]["value"]
        people["projection"]["associations"][0]["status"] = "inactive"
        self.assertFalse(self.sections.is_valid(sections))
        people["responsibility_state"] = "unassigned"
        self.sections.validate(sections)
        people["projection"]["associations"].clear()
        with self.assertRaises(AssertionError):
            assert_sections(entry, sections)  # Orphaned label, even if not disclosed.
        people["projection"]["subjects"].clear()
        self.sections.validate(sections)
        assert_sections(entry, sections)
        sections["attempts"]["value"]["count"] = "1"
        with self.assertRaises(AssertionError):
            assert_sections(entry, sections)

    def test_current_policy_but_item_linked_work_and_attempts(self):
        root = _case("link_map")["endpoints"][1]
        # Offline source evidence only: authorized means the row and its full
        # prerequisite chain are disclosable. No provenance goes on the wire.
        evidence = {
            "policies": [("pickup", "3", "active", True), ("pickup", "2", "disabled", True)],
            "work": [("pickup", "3", "eligible", True), ("pickup", "2", "succeeded", True),
                     ("pickup", "2", "failed", False), ("other", "2", "succeeded", True)],
            "attempts": [("pickup", "2", "succeeded", True), ("pickup", "2", "failed", False),
                         ("other", "2", "succeeded", True)],
        }
        sections = _case("all_available_task")
        for name, rows in evidence.items():
            value = sections[name]["value"]
            counts = dict.fromkeys(value["status_counts"], 0)
            for item_id, version, status, authorized in rows:
                if authorized and item_id == root["item_id"] and (name != "policies" or version == root["current_version"]):
                    counts[status] += 1
            value.update(count=str(sum(counts.values())), status_counts={s: str(n) for s, n in counts.items()})

        self.sections.validate(sections)
        assert_sections({**root, "placement": {"occurrence": None}, "sections": sections}, sections)
        expected = _case("all_available_task")
        for name, total in (("work", "2"), ("attempts", "1")):
            expected[name]["value"]["count"] = total
            expected[name]["value"]["status_counts"]["succeeded"] = "1"
        self.assertEqual(sections, expected)

    def test_no_disclosure_by_fallback_or_unknown_fields(self):
        partial = _case("people_unavailable")
        self.sections.validate(partial)
        assert_sections({"sections": partial}, ["people", "linked_items"])
        partial["people"]["value"] = _case("all_available_task")["people"]["value"]
        self.assertFalse(self.sections.is_valid(partial))
        for key, extra in (
            ("actions", {"show_edit_button": True}), ("actions", {"target_scope": "occurrence"}),
            ("linked_items", {"relation_ids": ["r", "r"]}), ("linked_items", {"hidden_count": "1"}),
            ("attempts", {"recipient": "private"}), ("people", {"phone": "private"}),
            ("primary_location", {"occurrence_id": "not-an-item-location"}),
        ):
            with self.subTest(section=key, extra=extra):
                bad = _case("all_available_task")
                bad[key]["value"].update(extra)
                self.assertFalse(self.sections.is_valid(bad))

    def test_edge_disclosure_precedes_summary_selection_and_accounting(self):
        visible = _case("link_map")
        self.links.validate(visible)
        hidden = {"relations": [], "endpoints": []}
        self.links.validate(hidden)
        vectors = _case("edge_cases")
        bare = visible["relations"][0]
        for case in vectors["cases"]:
            facts = bare | vectors["base"] | case["vary"]
            disclosed = (
                facts["relation_status"] == "active" and facts["relation_type"] in ("part_of", "depends_on")
                and facts["metadata_json"] in (None, "{}") and not facts["relation_restricted"]
                and facts["group_read_class"] and facts["direct_read_pickup"] and facts["fields_readable"]
            )
            for root in ("pickup", "class"):
                with self.subTest(root=root, variant=case["vary"]):
                    projected = {k: facts[k] for k in bare}
                    rows = [projected] if disclosed and root in (projected["source_item_id"], projected["target_item_id"]) else []
                    refs = {r[k] for r in rows for k in ("source_item_id", "target_item_id")}
                    charged = {"relations": rows, "endpoints": [e for e in visible["endpoints"] if e["item_id"] in refs]}
                    expected = copy.deepcopy(visible) if case["visible"] else hidden
                    if case["visible"]:
                        expected["relations"][0]["relation_type"] = facts["relation_type"]
                    self.assertEqual(charged, expected)
                    self.links.validate(charged)
        for extra in ({"metadata_json": "{}"}, {"binding": "absent"}, {"relation_status": "inactive"}, {"relation_type": "contains"}):
            bad = copy.deepcopy(visible)
            bad["relations"][0].update(extra)
            self.assertFalse(self.links.is_valid(bad))

    def test_action_hints_are_whole_root_facts(self):
        for case in _case("action_cases"):
            with self.subTest(case=case):
                sections = _case("people_unavailable")
                sections["actions"] = _case("all_available_task")["actions"]
                target = sections["actions"]["value"]
                target["eligibility"] = case["expect"].copy()
                entry = {
                    "item_id": target["item_id"], "current_version": "3", "status": "active",
                    "item_type": case["item_type"], "detail_status": case["detail_status"], "sections": sections,
                }
                if "occurrence_fixture" in case:
                    fixture = CASES.parent / "placements" / (case["occurrence_fixture"] + ".json")
                    entry["placement"] = json.loads(fixture.read_text())
                    target["target_scope"] = "series"
                elif case["root_anchor"] is None:
                    entry["recurrence"] = {"recurrence_set_id": "series"}
                    target["target_scope"] = "series"
                else:
                    entry["placement"] = {"occurrence": None}
                self.sections.validate(sections)
                include = ["actions", "people", "linked_items"]
                assert_sections(entry, include, root_evidence=case)
                if "occurrence_fixture" in case and case["root_anchor"] is None:
                    self.assertEqual(entry["placement"]["expressed"]["primary"]["anchor_kind"], "local_instant")
                    target["eligibility"]["schedule.update"] = "eligible"
                    with self.assertRaises(AssertionError):
                        assert_sections(entry, include, root_evidence=case)
                    target["eligibility"] = case["expect"].copy()
                target["target_scope"] = "item" if target["target_scope"] == "series" else "series"
                with self.assertRaises(AssertionError):
                    assert_sections(entry, include)
