"""SPINE-111 §§4–6: offline size and accounting witnesses, not a calendar service."""

import json
import unittest
from collections import Counter
from itertools import accumulate
from pathlib import Path

ROOT = Path(__file__).parents[1]
REGISTRY = json.loads((ROOT / "contracts/application-calendar.v1.json").read_text())
LIMITS = REGISTRY["limits"]
VECTORS = json.loads((ROOT / "tests/fixtures/application_calendar/budgets/vectors.json").read_text())


def _size(value):
    return len(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())


def _links(root, size):
    """Create one complete, disjoint, authorized star at the specified UTF-8 byte count."""
    peers = [f"{root}-{i:02}" for i in range(16)]
    relations = [
        {
            "relation_id": f"r-{peer}", "relation_type": "part_of", "relation_status": "active",
            "source_item_id": peer, "target_item_id": root,
        }
        for peer in peers
    ]
    endpoints = [
        {
            "item_id": item_id, "current_version": "1", "status": "active", "title": item_id,
            "item_type": "event" if item_id == root else "task",
            "detail_status": "scheduled" if item_id == root else "open",
        }
        for item_id in [root, *peers]
    ]
    section = {
        "availability": "available", "scope": "authorized_only", "coverage": "complete",
        "value": {"relation_ids": [r["relation_id"] for r in relations]},
    }
    link_map = {"relations": relations, "endpoints": endpoints}
    pad, remainder = divmod(size - _size(section) - _size(link_map), len(peers))
    for index, endpoint in enumerate(endpoints[1:]):
        pairs, odd = divmod(pad + (index < remainder), 2)
        endpoint["title"] += "é" * pairs + "x" * odd
    return section, link_map


def _page_bytes(prefix, sections, maps):
    # These stars are disjoint; dedupe maps only. Every occurrence pays for its own membership.
    shared = {
        key: [row for root in sorted(set(prefix)) for row in maps[root][key]]
        for key in ("relations", "endpoints")
    }
    return sum(_size(sections[root]) for root in prefix) + _size(shared)


def _mandatory_charges(case):
    """Measure capacity only, independently of any release-time evidence drift."""
    work = Counter()
    resources = set()
    windows = []
    snapshots = []
    for phase in ("assembly", "release"):
        meters = case[phase].copy()
        # Compact inclusive ranges name the same synthetic resource IDs in both passes.
        ids = meters.pop("resolved_resources", None)
        if ids:
            resources.update(range(ids["first_id"], ids["last_id"] + 1))
        windows.extend(meters.pop("regular_window_days", []))
        snapshots.append(meters.pop("logical_rows", 0))
        work.update(meters)
    work["resolved_resources"] = len(resources)
    work["regular_window_days"] = max(windows, default=0)
    work["logical_rows"] = max(snapshots)
    return work


class CalendarBudgetTests(unittest.TestCase):
    def test_links_stable_before_page_deduplication(self):
        bound = LIMITS["section_bytes"]
        for case in VECTORS["links"]:
            sections, maps = {}, {}
            for root, size in case["standalone_bytes"].items():
                section, link_map = _links(root, size)
                self.assertEqual(_size(section) + _size(link_map), size)
                if size > bound:
                    section = {
                        "availability": "unavailable", "scope": "authorized_only",
                        "coverage": "incomplete", "reason_code": "context_unavailable",
                    }
                    link_map = {"relations": [], "endpoints": []}
                sections[root], maps[root] = section, link_map
            unavailable = [r for r, s in sections.items() if s["availability"] == "unavailable"]
            self.assertEqual(unavailable, case["unavailable"])
            for limit, expected in case["pages"].items():
                with self.subTest(stream=case["stream"], limit=limit):
                    remaining = case["stream"]
                    pages = []
                    while remaining:
                        fits = [
                            n for n in range(1, min(len(remaining), int(limit)) + 1)
                            if _page_bytes(remaining[:n], sections, maps) <= bound
                        ]
                        self.assertTrue(fits)
                        pages.append(remaining[:max(fits)])
                        remaining = remaining[max(fits):]
                    self.assertEqual(pages, expected)

    def test_longest_prefix_with_actual_continuation(self):
        # Symbolic size vectors: all other ceilings hold; increments include JSON separators.
        for case in VECTORS["sizes"]:
            with self.subTest(case=case["case"]):
                entries = case["entry_increments"]
                sizes = [
                    case["final_envelope_bytes"] + content
                    + (case["continuation_increment"] if n < len(entries) else 0)
                    for n, content in enumerate(accumulate(entries[:case["limit"]]), 1)
                ]
                self.assertEqual(sizes, case["prefix_bytes"])
                fits = [n for n, size in enumerate(sizes, 1) if size <= LIMITS["response_bytes"]]
                self.assertEqual(max(fits, default="capacity_exceeded"), case["expect"])

    def test_mandatory_checks_share_request_allowances(self):
        # Neither a small page nor a fresh release snapshot resets the work allowance.
        for case in VECTORS["mandatory"]:
            charged = _mandatory_charges(case)
            overflow = any(count > LIMITS[k] for k, count in charged.items())
            for limit in (1, int(REGISTRY["capability"]["limit_max"])):
                with self.subTest(case=case["case"], limit=limit):
                    rows = case["assembly"].get("logical_rows", 1)
                    result = "capacity_exceeded" if overflow else min(rows, limit)
                    expected = case["expect"]
                    self.assertEqual(result, expected[str(limit)] if isinstance(expected, dict) else expected)
