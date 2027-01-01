"""Synchronous derived Calendar v2 index maintenance and rebuild (ADR 0009)."""

from __future__ import annotations

import hashlib
import sqlite3
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import date, datetime, time, timedelta
from typing import Any

from spine import timezones
from spine.core.canonical_json import canonical_json_bytes
from spine.core.errors import SpineValidationError
from spine.core.schedule import local_instant_candidates, parse_scheduled_fact

Row = tuple[Any, ...]
STOP = 315537897600
DAY = timedelta(days=1)


def _require(condition: object, message: str) -> None:
    if not condition:
        raise SpineValidationError("environment_failure:calendar_index", message)


def blocks(start: int, stop: int) -> Iterator[tuple[int, int]]:
    """Decompose half-open [start, stop) into maximal aligned power-of-two blocks."""
    _require(0 <= start <= stop <= STOP, "Invalid calendar cover interval.")
    while start < stop:
        width = 1 << ((stop - start).bit_length() - 1)
        if start:
            width = min(width, start & -start)
        yield width.bit_length() - 1, start // width
        start += width


def _seconds(value: datetime) -> int:
    return (value.toordinal() - 1) * 86400 + value.hour * 3600 + value.minute * 60 + value.second


def utc_seconds(value: str) -> int:
    parsed = parse_scheduled_fact(value, time_basis="instant_utc", field="instant")
    if not isinstance(parsed, datetime):
        raise ValueError("Invalid UTC instant.")
    return _seconds(parsed)


def _bound(anchor: sqlite3.Row, pins: set[tuple[str, ...]], *, defer: bool = False) -> tuple[str, int, int]:
    kind = anchor["anchor_kind"]
    if kind == "instant_utc":
        instant = utc_seconds(anchor["utc_instant"])
        return "utc", instant, instant
    if kind == "utc_window":
        lo, hi = utc_seconds(anchor["window_start_utc"]), utc_seconds(anchor["window_end_utc"])
        if lo >= hi:
            raise ValueError("Invalid UTC window.")
        return "utc", lo, hi
    name, version = anchor["timezone"], anchor["timezone_database_version"]
    if not name or not version or version == "system_current":
        raise ValueError("Unpinned timezone.")
    captured = timezones.resolve_timezone(name, version)
    pins.add((name, version, captured.sha256, str(len(captured.data))))

    def resolve(local: datetime, *, midnight: bool = False) -> int:
        choices = local_instant_candidates(local, captured.zone)
        if not choices or (midnight and len(choices) != 1):
            raise ValueError("Unresolved wall time.")
        return _seconds(min(choices))

    day = parse_scheduled_fact(anchor["local_date"], time_basis="local_date", field="date")
    if not isinstance(day, date) or isinstance(day, datetime):
        raise ValueError("Invalid local date.")
    if kind == "local_instant":
        wall = parse_scheduled_fact(f"{anchor['local_date']}T{anchor['local_time']}", time_basis=kind, field="time")
        if not isinstance(wall, datetime):
            raise ValueError("Invalid local time.")
        instant = resolve(wall)
        return "utc", instant, instant
    if kind == "local_window":
        first = datetime.combine(day, time.min)
        return "utc", resolve(first, midnight=True), resolve(first + DAY, midnight=True)
    if kind != "local_date":
        raise ValueError("Unknown anchor basis.")
    if defer:
        resolve(datetime.combine(day, time.min), midnight=True)
    return "civil", day.toordinal() - 1, day.toordinal()


def certificate(primary: sqlite3.Row, second: sqlite3.Row | None, event: bool) -> tuple[Row, bytes | None]:
    """Compute canonical (class, pin_key, basis, lo, hi) and serialized zone pins for a stable item."""
    pins: set[tuple[str, ...]] = set()
    basis, lo, hi = _bound(primary, pins)
    if event and primary["anchor_kind"].endswith("window"):
        raise ValueError("Window on event.")
    if second is not None:
        other = _bound(second, pins, defer=not event)
        if event:
            if (primary["anchor_kind"], primary["timezone"]) != (second["anchor_kind"], second["timezone"]):
                raise ValueError("Mixed event anchors.")
            hi = other[1]
    if hi < lo or (basis == "civil" and (hi == lo or hi >= date.max.toordinal())):
        raise ValueError("Invalid span.")
    if primary["anchor_kind"].endswith("window") and hi == lo:
        raise ValueError("Empty window.")
    data = canonical_json_bytes(sorted(pins, key=canonical_json_bytes)) if pins else None
    if data and len(data) > 4096:
        raise ValueError("Unsupported pin set.")
    return ("stable", hashlib.sha256(data).hexdigest() if data else "", basis, lo, hi), data


def _owner_tuple(db: sqlite3.Connection, item_id: str) -> tuple[str, str, int] | None:
    row = db.execute(
        """SELECT owner_kind, owner_subject_id, owner_group_id, current_revision
           FROM item_access_owners WHERE item_id = ?""",
        (item_id,),
    ).fetchone()
    if row is None:
        return None
    owner_kind = str(row["owner_kind"])
    owner_id = str(row["owner_subject_id"] if owner_kind == "subject" else row["owner_group_id"])
    return owner_kind, owner_id, int(row["current_revision"])


def _anchor(db: sqlite3.Connection, key: str | None) -> sqlite3.Row | None:
    if key is None:
        return None
    row: sqlite3.Row | None = db.execute("SELECT * FROM temporal_anchors WHERE anchor_id = ?", (key,)).fetchone()
    return row


def classify(db: sqlite3.Connection, item_id: str) -> tuple[Row, bytes | None] | None:
    """Return the derived calendar_item row + pins for an owned item, or None if deleted/unowned."""
    root = db.execute("SELECT * FROM coordination_items WHERE item_id = ?", (item_id,)).fetchone()
    if root is None:
        return None
    owner = _owner_tuple(db, item_id)
    if owner is None:
        return None
    owner_kind, owner_id, owner_revision = owner
    version = int(root["current_version"])
    header: Row = (item_id, version, owner_kind, owner_id, owner_revision)
    if root["item_type"] in ("project", "collection") or root["status"] == "archived":
        return header + ("excluded", "excluded", "", None, None, None), None
    event = root["item_type"] == "event"
    if not event and root["item_type"] != "task":
        return header + ("excluded", "excluded", "", None, None, None), None
    table, role = ("event_details", "start_anchor_id") if event else ("task_details", "due_anchor_id")
    detail = db.execute(f"SELECT * FROM {table} WHERE item_id = ? AND version = ?", (item_id, version)).fetchone()
    if detail is None:
        return None
    lane = "live" if detail["event_status" if event else "task_status"] in ("scheduled", "open") else "terminal"
    header += (lane,)
    evaluate = header + ("evaluate", "", None, None, None)
    has_series = db.execute(
        "SELECT 1 FROM recurrence_sets WHERE source_item_id = ? LIMIT 1",
        (item_id,),
    ).fetchone()
    if has_series or (
        not event
        and db.execute(
            """SELECT 1 FROM relative_temporal_bindings
               WHERE target_item_id = ? AND target_anchor_role = 'task_due'
                 AND binding_status = 'active' AND binding_mode = 'follow_source'
               LIMIT 1""",
            (item_id,),
        ).fetchone()
    ):
        return evaluate, None
    primary = _anchor(db, detail[role])
    if primary is None:
        if event:
            return evaluate, None
        return header + ("undated", "", None, None, None), None
    second = _anchor(db, detail["end_anchor_id" if event else "defer_until_anchor_id"])
    try:
        facts, data = certificate(primary, second, event)
    except (SpineValidationError, ValueError, TypeError, OverflowError, OSError):
        return evaluate, None
    return header + facts, data


def _partition(row: Row) -> Row:
    return (row[2], row[3], row[5], row[7])


def write_items(db: sqlite3.Connection, items: Iterable[str], *, initial: bool = False) -> None:
    """Update calendar_item, calendar_zone_set, and calendar_cover for the given item IDs."""
    deltas: Counter[Row] = Counter()
    evidence: dict[Row, bytes] = {}
    for item_id in items:
        classified = classify(db, item_id)
        old = None if initial else db.execute("SELECT * FROM calendar_item WHERE item_id = ?", (item_id,)).fetchone()
        if classified is None:
            if old is not None:
                if old["pin_key"]:
                    deltas[_partition(tuple(old))] -= 1
                db.execute("DELETE FROM calendar_cover WHERE item_id = ?", (item_id,))
                db.execute("DELETE FROM calendar_item WHERE item_id = ?", (item_id,))
            continue
        row, pins = classified
        if old is not None:
            if tuple(old) == row:
                continue
            if old["pin_key"]:
                deltas[_partition(tuple(old))] -= 1
            db.execute("DELETE FROM calendar_cover WHERE item_id = ?", (item_id,))
            db.execute("DELETE FROM calendar_item WHERE item_id = ?", (item_id,))
        db.execute("INSERT INTO calendar_item VALUES(?,?,?,?,?,?,?,?,?,?,?)", row)
        key = _partition(row)
        if pins is not None:
            _require(evidence.setdefault(key, pins) == pins, "Calendar zone pin hash collision.")
            deltas[key] += 1
        if row[6] == "stable" and row[9] < row[10]:
            db.executemany(
                "INSERT INTO calendar_cover VALUES(?,?,?,?,?,?,?,?)",
                (key + (row[8], level, block, item_id) for level, block in blocks(row[9] + 1, row[10])),
            )
    match = " WHERE (owner_kind, owner_id, lane, pin_key) = (?, ?, ?, ?)"
    for key, delta in deltas.items():
        if not delta:
            continue
        current = db.execute("SELECT pins, uses FROM calendar_zone_set" + match, key).fetchone()
        _require(current is None or current[0] == evidence.get(key, current[0]), "Calendar zone pin collision.")
        uses = (int(current[1]) if current is not None else 0) + delta
        _require(uses >= 0 and (current is not None or delta > 0), "Invalid calendar_zone_set reference count.")
        if current is None:
            db.execute("INSERT INTO calendar_zone_set VALUES(?,?,?,?,?,?)", key + (evidence[key], uses))
        elif uses == 0:
            db.execute("DELETE FROM calendar_zone_set" + match, key)
        else:
            db.execute("UPDATE calendar_zone_set SET uses = ?" + match, (uses, *key))


def _neighbor_rows(db: sqlite3.Connection, relation_id: str) -> list[Row]:
    row = db.execute(
        """SELECT relation_id, source_item_id, target_item_id, relation_type, relation_status, metadata_json
           FROM coordination_item_relations WHERE relation_id = ?""",
        (relation_id,),
    ).fetchone()
    if (
        row is None
        or row["relation_status"] != "active"
        or row["metadata_json"] not in (None, "{}")
        or row["relation_type"] not in ("part_of", "depends_on")
    ):
        return []
    source, target = str(row["source_item_id"]), str(row["target_item_id"])
    source_owner = _owner_tuple(db, source)
    target_owner = _owner_tuple(db, target)
    if source_owner is None or target_owner is None:
        return []
    return [
        (source, target_owner[0], target_owner[1], "out", target, target_owner[2], relation_id),
        (target, source_owner[0], source_owner[1], "in", source, source_owner[2], relation_id),
    ]


def write_edges(db: sqlite3.Connection, relation_ids: Iterable[str]) -> None:
    """Update calendar_neighbor entries for the given relation IDs."""
    for relation_id in relation_ids:
        expected = _neighbor_rows(db, relation_id)
        prior = db.execute("SELECT * FROM calendar_neighbor WHERE relation_id = ?", (relation_id,)).fetchall()
        if set(expected) != {tuple(r) for r in prior}:
            db.execute("DELETE FROM calendar_neighbor WHERE relation_id = ?", (relation_id,))
            if expected:
                db.executemany("INSERT INTO calendar_neighbor VALUES(?,?,?,?,?,?,?)", expected)


def rebuild_calendar_index(db: sqlite3.Connection) -> tuple[int, int]:
    """Rebuild all derived calendar index tables from canonical Spine tables.

    Caller owns transaction boundaries when called inside a migration; standalone
    calls run inside a single transaction. Returns (indexed_items, indexed_edges).
    """
    owns_tx = not db.in_transaction
    if owns_tx:
        db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("DELETE FROM calendar_cover")
        db.execute("DELETE FROM calendar_zone_set")
        db.execute("DELETE FROM calendar_neighbor")
        db.execute("DELETE FROM calendar_item")
        item_ids = [
            str(r[0])
            for r in db.execute(
                "SELECT item_id FROM item_access_owners ORDER BY item_id"
            ).fetchall()
        ]
        write_items(db, item_ids, initial=True)
        relation_ids = [
            str(r[0])
            for r in db.execute(
                """SELECT relation_id FROM coordination_item_relations
                   WHERE relation_status = 'active'
                     AND relation_type IN ('part_of', 'depends_on')
                     AND (metadata_json IS NULL OR metadata_json = '{}')
                   ORDER BY relation_id"""
            ).fetchall()
        ]
        write_edges(db, relation_ids)
        item_count = int(db.execute("SELECT COUNT(*) FROM calendar_item").fetchone()[0])
        edge_count = int(db.execute("SELECT COUNT(DISTINCT relation_id) FROM calendar_neighbor").fetchone()[0])
        if owns_tx:
            db.commit()
        return item_count, edge_count
    except BaseException:
        if owns_tx and db.in_transaction:
            db.rollback()
        raise
