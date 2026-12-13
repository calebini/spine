"""Calendar packing is a pure projection of the two frozen streams."""

import base64
import json
import unittest
from copy import deepcopy
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo

from spine.core.canonical_json import canonical_json_bytes
from spine.core.hashing import hash_canonical_json
from spine.web.calendar_packing import pack_page, source_snapshot_hash
from spine.web.calendar_placement import CalendarRange
from spine.web.calendar_read import CalendarCores
from spine.web.errors import WebError
from spine.web.read_contracts import read_error
from tests.test_application_calendar_contracts import IDENTITY, REG, row_key, wire


def _size(value):
    return len(canonical_json_bytes(value))


def _position(row):
    stream, key = row_key(row)
    return {"stream": stream, "last_key": key}


class CalendarPackingTests(unittest.TestCase):
    def setUp(self):
        self.pages = [wire(f"page_{n}") for n in (1, 2, 3)]
        first = self.pages[0]
        self.identity = {k: first[k] for k in IDENTITY}
        self.identity.update(ledger_id="private", realm_id="private", recovery_epoch="2")
        result = first["result"]
        view = CalendarRange(
            query=result["query"].copy(),
            expected_epoch=None,
            query_hash=result["query_hash"],
            zone=ZoneInfo(result["query"]["timezone"]),
            start=datetime.fromisoformat(result["range_start_utc"]),
            stop=datetime.fromisoformat(result["range_end_utc"]),
        )
        self.cores = CalendarCores(
            first["selection_id"],
            view,
            result["evaluated_at_utc"],
            [page["result"]["entries"][0] for page in self.pages[:2]],
            self.pages[2]["result"]["unplaced_items"],
            result["link_map"],
        )
        self.budget = SimpleNamespace(bounds=REG["limits"].copy(), check=Mock())
        self.token = Mock(return_value="signed-token")

    def pack(self, previous=None):
        return pack_page(
            self.cores,
            previous=previous,
            token=self.token,
            budget=self.budget,
            identity=self.identity,
            snapshot_hash=source_snapshot_hash(self.cores),
        )

    def test_exact_frozen_chain_across_streams(self):
        self.assertEqual(source_snapshot_hash(self.cores), self.pages[0]["result"]["source_snapshot_hash"])
        previous = None
        for expected in self.pages:
            self.token.reset_mock()
            self.token.return_value = expected["result"]["next_cursor"]
            self.assertEqual(self.pack(previous), expected)
            if self.token.return_value:
                body = self.token.return_value.split(".")[1]
                previous = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
                self.token.assert_called_once_with(previous["stream"], previous["last_key"])
            else:
                self.token.assert_not_called()

    def test_resume_requires_exact_key_in_right_stream_with_remaining_row(self):
        previous = _position(self.cores.entries[1])
        for invalid in (
            {**previous, "stream": "unplaced"},
            {**previous, "last_key": [*previous["last_key"][:-1], "different-occurrence"]},
            _position(self.cores.unplaced_items[0]),
        ):
            with self.subTest(previous=invalid), self.assertRaisesRegex(WebError, "access_changed"):
                self.pack(invalid)
        self.token.assert_not_called()

    def test_unplaced_position_and_empty_terminal(self):
        self.cores.entries = []
        self.cores.link_map = {"relations": [], "endpoints": []}
        first = self.cores.unplaced_items[0]
        self.cores.unplaced_items.append({**first, "item_id": "second"})
        self.assertTrue(self.pack()["result"]["has_more"])
        self.token.assert_called_once_with("unplaced", [first["item_id"]])
        self.assertEqual(self.pack(_position(first))["result"]["unplaced_items"][0]["item_id"], "second")
        self.cores.unplaced_items = []
        page = self.pack()
        self.assertFalse(page["result"]["has_more"])
        self.assertEqual(page["result"]["coverage"], "complete")
        self.budget.bounds["response_bytes"] = _size(page) - 1
        with self.assertRaisesRegex(WebError, "capacity_exceeded"):
            self.pack()

    def test_whole_envelope_includes_exact_cursor_and_utf8_increments(self):
        self.cores.view.query["limit"] = "2"
        self.cores.entries[0]["title"] = 'π "🧪"\n'
        self.token.return_value = "x" * 8000
        full = self.pack()
        self.assertEqual(len(full["result"]["entries"]), 2)
        self.budget.bounds["response_bytes"] = _size(full)
        self.assertEqual(self.pack(), full)
        self.budget.bounds["response_bytes"] -= 1
        shorter = self.pack()
        self.assertEqual(len(shorter["result"]["entries"]), 1)
        self.budget.bounds["response_bytes"] = _size(shorter) - 1
        with self.assertRaisesRegex(WebError, "capacity_exceeded"):
            self.pack()
        # A longer page can fit after a shorter one overflows: no cursor on the final page.
        self.cores.view.query["limit"] = "3"
        final = self.pack()
        self.assertEqual(final["result"]["unplaced_items"], self.cores.unplaced_items)
        self.assertIsNone(final["result"]["next_cursor"])
        self.budget.bounds["response_bytes"] = _size(final)
        self.assertEqual(self.pack(), final)
        self.budget.bounds["response_bytes"] -= 1
        with self.assertRaisesRegex(WebError, "capacity_exceeded"):
            self.pack()

    def test_unencodable_nonfinal_key_does_not_skip_or_truncate_rows(self):
        self.cores.view.query["limit"] = "2"
        self.token.side_effect = [read_error("capacity_exceeded"), "short-token"]
        result = self.pack()["result"]
        self.assertEqual(result["entries"], self.cores.entries[:1])
        self.assertEqual(result["next_cursor"], "short-token")
        self.token.side_effect = read_error("capacity_exceeded")
        with self.assertRaisesRegex(WebError, "capacity_exceeded"):
            self.pack()
        self.token.side_effect = read_error("admission_unavailable")
        with self.assertRaisesRegex(WebError, "admission_unavailable"):
            self.pack()

    def test_linked_items_section_charges_map_once_and_all_wrappers(self):
        self.cores.view.query["limit"] = "2"
        self.cores.link_map["endpoints"][0]["title"] = "🧪" * 200
        linked = _size(self.cores.link_map) + sum(_size(r["sections"]["linked_items"]) for r in self.cores.entries)
        self.budget.bounds["section_bytes"] = linked
        result = self.pack()["result"]
        self.assertEqual(result["entries"], self.cores.entries)
        self.assertEqual(result["link_map"], self.cores.link_map)
        self.budget.bounds["section_bytes"] -= 1
        self.assertEqual(self.pack()["result"]["entries"], self.cores.entries[:1])
        self.budget.bounds["section_bytes"] = _size(self.cores.link_map)
        with self.assertRaisesRegex(WebError, "capacity_exceeded"):
            self.pack()

    def test_map_selects_incident_edges_only_and_counts_shared_endpoint_once(self):
        links = self.cores.link_map
        first_map = deepcopy(links)
        edge = {**links["relations"][0], "relation_id": "z-class", "source_item_id": "z"}
        endpoint = {**links["endpoints"][1], "item_id": "z", "title": "Prep 📚"}
        links["relations"].append(edge)
        links["endpoints"].append(endpoint)
        self.cores.entries[1]["sections"]["linked_items"]["value"]["relation_ids"].append("z-class")
        self.assertEqual(self.pack()["result"]["link_map"], first_map)
        self.cores.view.query["limit"] = "2"
        both = self.pack()
        self.assertEqual(both["result"]["link_map"], links)
        self.budget.bounds["response_bytes"] = _size(both)
        self.assertEqual(self.pack(), both)
        self.budget.bounds["response_bytes"] -= 1
        self.assertEqual(self.pack()["result"]["link_map"], first_map)

    def test_repeated_sections_count_per_occurrence_and_hash_matches_whole_preimage(self):
        self.cores.view.query["limit"] = "3"
        duplicate = deepcopy(self.cores.entries[1])
        duplicate["sections"] = self.cores.entries[1]["sections"]
        duplicate["placement"]["occurrence"] = {"occurrence_key": "later"}
        self.cores.entries.append(duplicate)
        c = self.cores
        whole = {
            "contract_version": REG["snapshot"]["contract_version"],
            "route": "calendar.range",
            "query_hash": c.view.query_hash,
            "coverage": c.coverage,
            "evaluated_at_utc": c.evaluated_at_utc,
            "entries": c.entries,
            "unplaced_items": c.unplaced_items,
            "link_map": c.link_map,
        }
        self.assertEqual(source_snapshot_hash(c), hash_canonical_json(whole))
        combined = _size(c.link_map) + sum(_size(s) for row in c.entries for s in row["sections"].values())
        self.budget.bounds["optional_total_bytes"] = combined
        self.assertEqual(self.pack()["result"]["entries"], c.entries)
        self.token.assert_called_once_with(*row_key(duplicate))
        self.budget.bounds["optional_total_bytes"] -= 1
        self.assertEqual(self.pack()["result"]["entries"], c.entries[:2])
