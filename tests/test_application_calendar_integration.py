"""Render-ready contract examples only: no backend, UI or live permission data."""

from copy import deepcopy
from datetime import datetime, timedelta
from unittest import TestCase

from spine.core.hashing import hash_canonical_json
from tests.test_application_calendar_contracts import CASES, REG, assert_links, load, row_key, wire
from tests.test_application_calendar_cursor import query_preimage
from tests.test_application_calendar_placement import assert_placement
from tests.test_application_calendar_sections import assert_sections


def example_rows(case):
    prep, lesson, other = (load(CASES / case["seed"][k])["result"] for k in ("prep", "class", "unassigned"))
    rows = []
    for pos in range(1, case["count"] + 1):
        if pos == case["positions"]["prep"]:
            rows.append(prep["entries"][0])
            continue
        if pos == case["positions"]["class"]:
            rows.append(lesson["entries"][0])
            continue
        if pos == case["positions"]["unassigned"]:
            # Reuse only the authorized core/roles. This is a different snapshot with a known due.
            row = other["unplaced_items"][0]
            del row["time"], row["recurrence"]
            row["placement"] = deepcopy(prep["entries"][0]["placement"])
            row["placement"].update(actionable=True, defer={"state": "not_deferred", "until_utc": None})
            clock = case["unassigned_due"]
        else:
            row = deepcopy(lesson["entries"][0])
            row["item_id"] = f"example-{pos:02d}"
            row["sections"]["people"]["value"]["projection"]["item_id"] = row["item_id"]
            row["sections"]["linked_items"]["value"]["relation_ids"] = []
            offset = pos - case["positions"]["unassigned"] - 1
            timing = case["appointments"]
            base = timing["before" if offset < 0 else "after"]
            minutes = (pos - 1 if offset < 0 else offset) * timing["spacing_minutes"]
            clock = (datetime.fromisoformat(case["date"] + "T" + base) + timedelta(minutes=minutes)).time().isoformat()
        placement = row["placement"]
        placement.update(view_local_time=clock, sort_at_utc=case["date"] + "T" + clock + "Z")
        for side in ("original", "expressed"):
            placement[side]["primary"]["utc_instant"] = placement["sort_at_utc"]
        rows.append(row)
    return rows, prep["link_map"]


class CalendarIntegrationTests(TestCase):
    def test_render_ready_oracle_not_just_page_counts(self):
        case = load(CASES / "integration/consumer.json")
        fixed = case["invariants"]
        for mode in case["render_ready"]:
            rows, links = example_rows(case)
            self.assertEqual(list(map(row_key, rows)), sorted(map(row_key, rows)))
            baseline = None
            for query in case["queries"]:
                facts, edges = {}, set()
                limit = int(query["limit"])
                pages = [rows[i : i + limit] for i in range(0, len(rows), limit)]
                self.assertEqual(list(map(len, pages)), query["page_sizes"])
                for page in pages:
                    for row in page:
                        if mode["unavailable"]:
                            row["sections"][mode["unavailable"]] = {
                                "scope": "authorized_only",
                                "availability": "unavailable",
                                "coverage": "incomplete",
                                "reason_code": "context_unavailable",
                            }
                        assert_sections(row, case["include"])
                        p = row["placement"]
                        assert_placement(
                            p,
                            view_zone=case["zone"],
                            range_start=case["date"],
                            range_end=fixed["last_occupied_date_exclusive"],
                            evaluated_at_utc=case["evaluated_at_utc"],
                        )
                        people = row["sections"]["people"].get("value", {})
                        facts[row["item_id"]] = (
                            p["occupied_start_date"],
                            p["occupied_end_date_exclusive"],
                            row["detail_status"],
                            (p["defer"] or {}).get("state"),
                            p["actionable"],
                            people.get("responsibility_state"),
                        )
                    linked = any(r["sections"]["linked_items"].get("value", {}).get("relation_ids") for r in page)
                    mapping = links if linked else {"relations": [], "endpoints": []}
                    assert_links(page, mapping)
                    edges.update((e["source_item_id"], e["relation_type"], e["target_item_id"]) for e in mapping["relations"])
                self.assertEqual(len(facts), case["count"])
                self.assertEqual(
                    facts["prep"],
                    (
                        fixed["first_occupied_date"],
                        fixed["last_occupied_date_exclusive"],
                        "open",
                        fixed["prep_defer"],
                        fixed["prep_actionable"],
                        mode["prep"],
                    ),
                )
                self.assertEqual(facts["pickup"][-1], mode["unassigned"])
                self.assertEqual([list(e) for e in sorted(edges)] if mode["unavailable"] != "linked_items" else None, mode["edges"])
                trace = list(facts.items()), edges
                if baseline is not None:
                    self.assertEqual(trace, baseline)
                baseline = trace

    def test_initial_epoch_guard_and_continuation_binding(self):
        bound = wire("page_1")["result"]
        for case in load(CASES / "integration/release.json")["guard_cases"]:
            with self.subTest(case=case):
                request = wire(case["request"])
                if "expected_access_epoch" in case:
                    request["expected_access_epoch"] = case["expected_access_epoch"]
                else:
                    request.pop("expected_access_epoch")
                cursor = request["request"].get("cursor")
                if cursor is not None:
                    self.assertEqual(cursor, bound["next_cursor"])
                if cursor is not None and hash_canonical_json(query_preimage(request)) != bound["query_hash"]:
                    outcome = "invalid_request"
                elif "expected_access_epoch" in request and request["expected_access_epoch"] != case["live_epoch"]:
                    outcome = "access_changed"
                else:
                    outcome = "unchanged"
                self.assertEqual(case["expect"], outcome)

    def test_private_fence_is_distinct_from_public_page_equality(self):
        fixture = load(CASES / "integration/release.json")
        first = fixture["baseline"]
        self.assertEqual(set(fixture["phases"]), {"before_first_release", "between_pages", "before_continuation_release"})
        for change in fixture["cases"]:
            observations = {"baseline": first, "changed": first | change["delta"], None: None}
            for name, phase in fixture["phases"].items():
                with self.subTest(phase=name, change=change["change"]):
                    original = observations[phase["original"]]
                    assembled = observations[phase["assembled"]]
                    fresh = observations[phase["fresh"]]
                    # The continuation must match the family both at assembly and at release.
                    self.assertEqual(original is None, name == "before_first_release")
                    if name == "before_continuation_release":
                        self.assertEqual(original, assembled)
                    if assembled["selection_id"] is None or fresh["selection_id"] is None:
                        outcome = "identity_unavailable"
                    elif fresh != assembled or (original is not None and assembled != original):
                        outcome = "access_changed"
                    else:
                        outcome = "unchanged"
                    self.assertEqual(change["expect"], outcome)
                    if outcome != "unchanged":
                        self.assertIn(outcome, REG["transport"]["http_status"])
