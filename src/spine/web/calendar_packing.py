"""Public calendar snapshot and page sizing over already-authorized facts."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256

from spine.core.canonical_json import canonical_json_bytes
from spine.web.calendar_links import CalendarLinks
from spine.web.calendar_placement import _utc, entry_key
from spine.web.errors import WebError
from spine.web.read_contracts import read_error

_PUBLIC_IDENTITY = (
    "account_id",
    "subject_id",
    "selection_id",
    "account_revision",
    "subject_revision",
    "account_subject_binding_revision",
    "access_epoch",
)


def _update_stream(digest, rows):
    """Hash a canonical array one row at a time; occurrences share their parent's sections."""
    sections = {}
    digest.update(b"[")
    for i, row in enumerate(rows):
        if i:
            digest.update(b",")
        ref = id(row["sections"])
        if ref not in sections:
            sections[ref] = canonical_json_bytes(row["sections"])
        digest.update(b"{")
        for j, field in enumerate(sorted(row)):
            if j:
                digest.update(b",")
            digest.update(canonical_json_bytes(field) + b":")
            digest.update(sections[ref] if field == "sections" else canonical_json_bytes(row[field]))
        digest.update(b"}")
    digest.update(b"]")


def source_snapshot_hash(cores) -> str:
    """Hash the full canonical preimage, without inflating repeated series context in memory."""
    snapshot = {
        "contract_version": "spine.application-calendar-snapshot.v1",
        "route": "calendar.range",
        "query_hash": cores.view.query_hash,
        "evaluated_at_utc": cores.evaluated_at_utc,
        "coverage": cores.coverage,
        "entries": cores.entries,
        "unplaced_items": cores.unplaced_items,
        "link_map": cores.link_map,
    }
    digest = sha256()
    digest.update(b"{")
    for i, key in enumerate(sorted(snapshot)):
        if i:
            digest.update(b",")
        digest.update(canonical_json_bytes(key) + b":")
        if key in ("entries", "unplaced_items"):
            _update_stream(digest, snapshot[key])
        else:
            digest.update(canonical_json_bytes(snapshot[key]))
    digest.update(b"}")
    return digest.hexdigest()


def _position(row):
    if "placement" not in row:
        return "unplaced", [row["item_id"]]
    date, timed, *rest = entry_key(row)
    return "resolved", [date, "1" if timed else "0", *rest]


def _members(row):
    return row["sections"]["linked_items"].get("value", {}).get("relation_ids", ())


def _prefix_sizes(rows, links, budget):
    """Byte increments over the four empty arrays. Section charges are monotone; token size is not."""
    bounds = budget.bounds
    sizes = Counter(linked_items=len(canonical_json_bytes(links.project(()))))
    if not rows:
        if sizes["linked_items"] <= min(bounds["section_bytes"], bounds["optional_total_bytes"]):
            yield 0, 0
        return

    relations, endpoints = set(), set()
    map_bytes = stream_bytes = 0
    for i, row in enumerate(rows):
        budget.check()
        for name, section in row["sections"].items():
            sizes[name] += len(canonical_json_bytes(section))
        before = map_bytes
        for relation_id in _members(row):
            if relation_id in relations:
                continue
            edge = links.relations[relation_id]
            map_bytes += len(canonical_json_bytes(edge)) + bool(relations)
            relations.add(relation_id)
            for side in ("source_item_id", "target_item_id"):
                item_id = edge[side]
                if item_id not in endpoints:
                    map_bytes += len(canonical_json_bytes(links.endpoints[item_id])) + bool(endpoints)
                    endpoints.add(item_id)
        sizes["linked_items"] += map_bytes - before
        if max(sizes.values()) > bounds["section_bytes"] or sizes.total() > bounds["optional_total_bytes"]:
            break
        # A comma separates rows only within a stream.
        comma = i > 0 and ("placement" in row) == ("placement" in rows[i - 1])
        stream_bytes += len(canonical_json_bytes(row)) + comma
        yield i + 1, stream_bytes + map_bytes


def pack_page(cores, *, previous, token, budget, identity, snapshot_hash) -> dict:
    """Resume at an authenticated exact position and return the longest fitting consecutive page."""
    rows = cores.entries + cores.unplaced_items
    if previous is not None:
        position = previous["stream"], previous["last_key"]
        start = next((i + 1 for i, row in enumerate(rows) if _position(row) == position), None)
        if start is None or start == len(rows):
            raise read_error("access_changed")
        rows = rows[start:]

    links = CalendarLinks(
        relations={r["relation_id"]: r for r in cores.link_map["relations"]},
        endpoints={e["item_id"]: e for e in cores.link_map["endpoints"]},
    )
    result = {
        "query": cores.view.query,
        "range_start_utc": _utc(cores.view.start),
        "range_end_utc": _utc(cores.view.stop),
        "evaluated_at_utc": cores.evaluated_at_utc,
        "query_hash": cores.view.query_hash,
        "source_snapshot_hash": snapshot_hash,
        "coverage": cores.coverage,
        "entries": [],
        "unplaced_items": [],
        "link_map": links.project(()),
    }
    envelope = {
        "contract_version": "spine.application-calendar-api.v1",
        "ok": True,
        "identity_basis": "self_selected",
        **{k: identity[k] for k in _PUBLIC_IDENTITY},
        "result_contract": "spine.application-calendar-range.v1",
        "result": result,
    }
    prefixes = list(_prefix_sizes(rows[: int(cores.view.query["limit"])], links, budget))
    for count, content_bytes in reversed(prefixes):
        budget.check()
        result["has_more"] = count < len(rows)
        try:
            result["next_cursor"] = token(*_position(rows[count - 1])) if result["has_more"] else None
        except WebError as exc:
            if exc.code != "capacity_exceeded":
                raise
            continue  # An exact, shorter ordering key might still be encodable.
        if len(canonical_json_bytes(envelope)) + content_bytes > budget.bounds["response_bytes"]:
            continue
        page = rows[:count]
        result["entries"] = [row for row in page if "placement" in row]
        result["unplaced_items"] = [row for row in page if "placement" not in row]
        result["link_map"] = links.project({key for row in page for key in _members(row)})
        budget.check()
        return envelope
    raise read_error("capacity_exceeded")
