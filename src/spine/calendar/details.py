"""Authorized Calendar v2 occurrence-scoped reminders and recurring-link metadata."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from itertools import batched
from typing import Any

from spine.calendar.contracts import API
from spine.calendar.query import Authority, Budget
from spine.web.errors import WebError
from spine.web.read_contracts import read_error

MAX_ITEMS = 1000
MAX_RELATIONS = 1000
_EPOCH_RE = re.compile(r"^[1-9][0-9]*$")
_WEEKDAY_LABELS = {
    "MO": "Mon",
    "TU": "Tue",
    "WE": "Wed",
    "TH": "Thu",
    "FR": "Fri",
    "SA": "Sat",
    "SU": "Sun",
}


@dataclass(frozen=True)
class DetailsRequest:
    items: tuple[tuple[str, str], ...]
    relation_ids: tuple[str, ...]
    expected_access_epoch: str | None


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def _reject_constant(_: str) -> Any:
    raise ValueError("non-finite JSON constant")


def _valid_text(value: Any, *, max_len: int = 4096) -> bool:
    return isinstance(value, str) and 1 <= len(value) <= max_len and not any(ord(c) < 32 or ord(c) == 127 for c in value)


def parse_details_request(raw: bytes, max_bytes: int) -> DetailsRequest:
    if len(raw) > max_bytes:
        raise WebError("invalid_request", status=413)
    try:
        body = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
        if not isinstance(body, dict):
            raise ValueError("expected object")
        allowed_keys = {"contract_version", "expected_access_epoch", "items", "relation_ids"}
        if not set(body).issubset(allowed_keys):
            raise ValueError("unexpected field")
        if body.get("contract_version") != API:
            raise ValueError("invalid contract_version")

        guard = body.get("expected_access_epoch")
        if guard is not None:
            if not isinstance(guard, str) or not _EPOCH_RE.fullmatch(guard):
                raise ValueError("invalid expected_access_epoch")

        raw_items = body.get("items", [])
        if not isinstance(raw_items, list) or len(raw_items) > MAX_ITEMS:
            raise ValueError("invalid items")
        specs: list[tuple[str, str]] = []
        seen_specs: set[tuple[str, str]] = set()
        for entry in raw_items:
            if not isinstance(entry, dict) or not set(entry).issubset({"item_id", "occurrence_key"}):
                raise ValueError("invalid item spec")
            item_id = entry.get("item_id")
            if not _valid_text(item_id, max_len=256):
                raise ValueError("invalid item_id")
            occ_raw = entry.get("occurrence_key")
            if occ_raw is None:
                occ = ""
            elif _valid_text(occ_raw, max_len=8192):
                occ = occ_raw
            else:
                raise ValueError("invalid occurrence_key")
            pair = (item_id, occ)
            if pair not in seen_specs:
                seen_specs.add(pair)
                specs.append(pair)

        raw_rels = body.get("relation_ids", [])
        if not isinstance(raw_rels, list) or len(raw_rels) > MAX_RELATIONS:
            raise ValueError("invalid relation_ids")
        rel_ids: list[str] = []
        seen_rels: set[str] = set()
        for rid in raw_rels:
            if not _valid_text(rid, max_len=256):
                raise ValueError("invalid relation_id")
            if rid not in seen_rels:
                seen_rels.add(rid)
                rel_ids.append(rid)

        return DetailsRequest(tuple(specs), tuple(rel_ids), guard)
    except (ValueError, RecursionError, OverflowError):
        raise read_error("invalid_request") from None


def _fmt_duration(seconds: int) -> str:
    sec = abs(int(seconds))
    if sec == 0:
        return "0 min"
    if sec % 86400 == 0:
        d = sec // 86400
        return f"{d} day" if d == 1 else f"{d} days"
    if sec % 3600 == 0:
        h = sec // 3600
        return f"{h} hour" if h == 1 else f"{h} hours"
    if sec >= 3600 and sec % 60 == 0:
        h = sec // 3600
        m = (sec % 3600) // 60
        return f"{h} hr {m} min"
    if sec % 60 == 0:
        m = sec // 60
        return f"{m} min"
    return f"{sec} sec"


def _fmt_cadence(freq: str | None, interval: int | None, weekdays: list[str]) -> str | None:
    if not freq:
        return None
    f = freq.upper()
    n = max(1, int(interval or 1))
    day_str = ", ".join(_WEEKDAY_LABELS.get(w.upper(), w) for w in weekdays)
    if f == "DAILY":
        base = "Daily" if n == 1 else f"Every {n} days"
    elif f == "WEEKLY":
        base = "Weekly" if n == 1 else f"Every {n} weeks"
        if day_str:
            return f"{base} · {day_str}"
    elif f == "MONTHLY":
        base = "Monthly" if n == 1 else f"Every {n} months"
    elif f == "YEARLY":
        base = "Yearly" if n == 1 else f"Every {n} years"
    else:
        base = f.title()
    return f"{base} · {day_str}" if day_str else base


def _fmt_binding_offset(offset_basis: str | None, offset_seconds: int | None, anchor_role: str | None) -> str | None:
    if offset_basis != "elapsed" or offset_seconds is None:
        return None
    sec = int(offset_seconds)
    ref = "due time" if anchor_role == "task_due" else "start"
    if sec == 0:
        return f"At {ref}"
    direction = "before" if sec < 0 else "after"
    return f"{_fmt_duration(sec)} {direction} {ref}"


def _fmt_clock(value: str | None) -> str:
    if not value:
        return ""
    return value[:5] if len(value) >= 5 and value.endswith(":00") else value


def _fmt_offset_row(off: dict[str, Any], anchor_role: str) -> str:
    kind = off.get("boundary_kind")
    if kind == "absolute_utc" and off.get("at_utc"):
        return f"At {str(off['at_utc'])[:16].replace('T', ' ')} UTC"
    basis = off.get("offset_basis")
    ref = "due time" if anchor_role == "task_due" else "start"
    if basis == "calendar_days":
        days = int(off.get("offset_days") or 0)
        clock = _fmt_clock(off.get("local_time"))
        if days == 0:
            base = "Day of"
        elif days < 0:
            d = abs(days)
            base = f"{d} day before" if d == 1 else f"{d} days before"
        else:
            base = f"{days} day after" if days == 1 else f"{days} days after"
        return f"{base} · {clock}" if clock else base
    if basis == "elapsed":
        sec = int(off.get("offset_seconds") or 0)
        if sec == 0:
            return f"At {ref}"
        direction = "before" if sec < 0 else "after"
        return f"{_fmt_duration(sec)} {direction}"
    return "Scheduled reminder"


def _summarize_schedule(sched: dict[str, Any], offsets: list[dict[str, Any]], anchor_role: str) -> str:
    sk = sched.get("schedule_kind")
    if sk == "once":
        if sched.get("once_boundary_kind") == "absolute_utc" and sched.get("once_at_utc"):
            return f"Once at {str(sched['once_at_utc'])[:16].replace('T', ' ')} UTC"
        if offsets:
            return _fmt_offset_row(offsets[0], anchor_role)
        return "Once"
    if sk == "offsets":
        parts = [
            _fmt_offset_row(o, anchor_role)
            for o in sorted(offsets, key=lambda x: (x.get("offset_days") or 0, x.get("offset_seconds") or 0))
        ]
        return " · ".join(parts) if parts else "Multiple reminders"
    if sk == "repeat_window":
        cadence = _fmt_duration(int(sched.get("interval_seconds") or 0)) if sched.get("interval_seconds") else "regularly"
        return f"Repeats every {cadence} until {'due' if anchor_role == 'task_due' else 'start'}"
    if sk == "repeat_while_open":
        sec = int(sched.get("interval_seconds") or 0)
        if sec == 86400:
            return "Daily while open"
        return f"Every {_fmt_duration(sec)} while open" if sec else "Repeats while open"
    return "Reminder"


def assemble_details(
    db: sqlite3.Connection,
    request: DetailsRequest,
    auth: Authority,
    evaluated_at_utc: str,
    budget: Budget,
) -> dict[str, Any]:
    """Resolve occurrence-scoped reminders and recurring-link metadata in one snapshot."""
    auth.expand()
    budget.check()

    active_groups = {
        str(r["group_id"])
        for r in db.execute(
            """SELECT DISTINCT m.group_id
               FROM subject_memberships m
               JOIN subject_groups g USING (group_id)
               WHERE m.subject_id = ? AND m.status = 'active' AND g.status = 'active'
                 AND m.starts_at_utc <= ? AND (m.ends_at_utc IS NULL OR m.ends_at_utc > ?)""",
            (auth.subject_id, evaluated_at_utc, evaluated_at_utc),
        ).fetchall()
    }
    group_names = {
        str(r["group_id"]): str(r["display_name"])
        for r in db.execute("SELECT group_id, display_name FROM subject_groups").fetchall()
    }
    subj_names = {
        str(r["subject_id"]): str(r["display_name"])
        for r in db.execute("SELECT subject_id, display_name FROM subjects").fetchall()
    }

    # 1. Occurrence-scoped reminders for readable items
    requested_item_ids = {iid for iid, _ in request.items}
    readable_ids = auth.filter_readable(requested_item_ids)
    item_versions: dict[str, int] = {}
    for chunk in batched(sorted(readable_ids), 200):
        budget.check()
        marks = ",".join("?" for _ in chunk)
        for r in db.execute(
            f"SELECT item_id, current_version FROM coordination_items WHERE item_id IN ({marks})",
            tuple(chunk),
        ).fetchall():
            item_versions[str(r["item_id"])] = int(r["current_version"])

    reminders_by_key: dict[str, list[dict[str, Any]]] = {
        f"{iid}::{occ}": [] for iid, occ in request.items if iid in item_versions
    }

    if item_versions:
        active_policies: list[sqlite3.Row] = []
        for chunk in batched(sorted(item_versions), 200):
            budget.check()
            marks = ",".join("?" for _ in chunk)
            rows = db.execute(
                f"""SELECT p.policy_id, p.item_id, p.version, p.status, p.channel,
                           p.recipient_kind, p.recipient_subject_id, p.recipient_group_id,
                           p.target_anchor_role, p.application_scope, p.target_occurrence_key, p.schedule_id
                    FROM notification_policies p
                    WHERE p.item_id IN ({marks})""",
                tuple(chunk),
            ).fetchall()
            for p in rows:
                if item_versions.get(str(p["item_id"])) == int(p["version"]):
                    active_policies.append(p)

        sched_ids = sorted({str(p["schedule_id"]) for p in active_policies})
        sched_map: dict[str, dict[str, Any]] = {}
        off_map: dict[str, list[dict[str, Any]]] = {}
        for chunk in batched(sched_ids, 200):
            budget.check()
            marks = ",".join("?" for _ in chunk)
            for s in db.execute(
                f"SELECT * FROM notification_schedules WHERE schedule_id IN ({marks})",
                tuple(chunk),
            ).fetchall():
                sched_map[str(s["schedule_id"])] = dict(s)
            for o in db.execute(
                f"SELECT * FROM notification_schedule_offsets WHERE schedule_id IN ({marks}) ORDER BY offset_index",
                tuple(chunk),
            ).fetchall():
                off_map.setdefault(str(o["schedule_id"]), []).append(dict(o))

        pol_ids = [str(p["policy_id"]) for p in active_policies]
        work_by_pol: dict[str, list[dict[str, Any]]] = {}
        for chunk in batched(pol_ids, 200):
            budget.check()
            marks = ",".join("?" for _ in chunk)
            for w in db.execute(
                f"""SELECT notification_policy_id, status, eligible_at_utc, occurrence_key
                    FROM work_instances
                    WHERE notification_policy_id IN ({marks}) AND status IN ('eligible', 'succeeded')
                    ORDER BY eligible_at_utc ASC""",
                tuple(chunk),
            ).fetchall():
                work_by_pol.setdefault(str(w["notification_policy_id"]), []).append(dict(w))

        policies_by_item: dict[str, list[sqlite3.Row]] = {}
        for p in active_policies:
            policies_by_item.setdefault(str(p["item_id"]), []).append(p)

        for iid, occ in request.items:
            if iid not in item_versions:
                continue
            budget.check()
            ekey = f"{iid}::{occ}"
            for p in policies_by_item.get(iid, []):
                target_occ = p["target_occurrence_key"]
                if target_occ and occ and str(target_occ) != occ:
                    continue
                rk = str(p["recipient_kind"])
                if rk == "subject":
                    if str(p["recipient_subject_id"]) != auth.subject_id:
                        continue
                    audience = subj_names.get(auth.subject_id, "Personal")
                elif rk == "subject_group":
                    gid = str(p["recipient_group_id"])
                    if gid not in active_groups:
                        continue
                    audience = group_names.get(gid, gid)
                else:
                    continue

                sched = sched_map.get(str(p["schedule_id"]), {})
                offs = off_map.get(str(p["schedule_id"]), [])
                timing = _summarize_schedule(sched, offs, str(p["target_anchor_role"]))
                p_status = str(p["status"])
                raw_chan = str(p["channel"])
                channel = "WhatsApp" if raw_chan == "whatsapp" else raw_chan.title()

                state = "muted" if p_status != "active" else "planned"
                at_utc: str | None = None
                if state != "muted":
                    all_works = work_by_pol.get(str(p["policy_id"]), [])
                    if occ:
                        works = [w for w in all_works if w.get("occurrence_key") == occ]
                        sent = [w for w in works if w["status"] == "succeeded"]
                        eligible = [w for w in works if w["status"] == "eligible"]
                        if sent:
                            state = "sent"
                            at_utc = str(sent[-1]["eligible_at_utc"])
                        elif eligible:
                            state = "scheduled"
                            at_utc = str(eligible[0]["eligible_at_utc"])
                    else:
                        works = [w for w in all_works if not w.get("occurrence_key")] or all_works
                        upcoming = [
                            w for w in works if w["status"] == "eligible" and str(w["eligible_at_utc"]) >= evaluated_at_utc
                        ]
                        eligible = [w for w in works if w["status"] == "eligible"]
                        sent = [w for w in works if w["status"] == "succeeded"]
                        if upcoming:
                            state = "scheduled"
                            at_utc = str(upcoming[0]["eligible_at_utc"])
                        elif eligible:
                            state = "scheduled"
                            at_utc = str(eligible[0]["eligible_at_utc"])
                        elif sent:
                            state = "sent"
                            at_utc = str(sent[-1]["eligible_at_utc"])

                lead_sec = 0
                if offs:
                    o0 = offs[0]
                    if o0.get("offset_basis") == "calendar_days":
                        lead_sec = int(o0.get("offset_days") or 0) * 86400
                    elif o0.get("offset_basis") == "elapsed":
                        lead_sec = int(o0.get("offset_seconds") or 0)
                reminders_by_key[ekey].append(
                    {
                        "id": str(p["policy_id"]),
                        "timing": timing,
                        "channel": channel,
                        "audience": audience,
                        "state": state,
                        "at_utc": at_utc,
                        "_sort": (0 if state != "muted" else 1, lead_sec, timing),
                    }
                )

            reminders_by_key[ekey].sort(key=lambda r: r["_sort"])
            for r in reminders_by_key[ekey]:
                r.pop("_sort", None)

    # 2. Recurring link & temporal-binding metadata for authorized active relations
    relation_meta: dict[str, dict[str, Any]] = {}
    if request.relation_ids:
        rel_rows: list[sqlite3.Row] = []
        for chunk in batched(sorted(request.relation_ids), 200):
            budget.check()
            marks = ",".join("?" for _ in chunk)
            rel_rows.extend(
                db.execute(
                    f"""SELECT relation_id, source_item_id, target_item_id
                        FROM coordination_item_relations
                        WHERE relation_id IN ({marks}) AND relation_status = 'active'""",
                    tuple(chunk),
                ).fetchall()
            )
        rel_item_ids = {str(r[col]) for r in rel_rows for col in ("source_item_id", "target_item_id")}
        rel_readable = auth.filter_readable(rel_item_ids)
        auth_rids = [
            str(r["relation_id"])
            for r in rel_rows
            if str(r["source_item_id"]) in rel_readable and str(r["target_item_id"]) in rel_readable
        ]

        if auth_rids:
            binding_by_rel: dict[str, dict[str, Any]] = {}
            gen_by_rel: dict[str, dict[str, Any]] = {}
            for chunk in batched(auth_rids, 200):
                budget.check()
                marks = ",".join("?" for _ in chunk)
                for b in db.execute(
                    f"""SELECT b.relationship_id, b.source_item_id, b.source_anchor_role, b.target_item_id,
                               b.binding_mode, b.binding_status,
                               rev.source_occurrence_key, rev.offset_basis, rev.offset_seconds,
                               rev.target_local_date, rev.target_local_time
                        FROM relative_temporal_bindings b
                        JOIN relative_temporal_binding_revisions rev
                          ON rev.temporal_binding_id = b.temporal_binding_id
                         AND rev.revision_index = (
                             SELECT MAX(r2.revision_index)
                             FROM relative_temporal_binding_revisions r2
                             WHERE r2.temporal_binding_id = b.temporal_binding_id
                         )
                        WHERE b.relationship_id IN ({marks})""",
                    tuple(chunk),
                ).fetchall():
                    binding_by_rel[str(b["relationship_id"])] = dict(b)

                for g in db.execute(
                    f"""SELECT g.relationship_id, r.related_task_rule_id, r.source_item_id, r.status AS rule_status,
                               r.recurrence_set_id, rev.configuration_json
                        FROM related_task_generations g
                        JOIN related_task_assignments a ON a.assignment_id = g.assignment_id
                        JOIN related_task_rules r ON r.related_task_rule_id = a.related_task_rule_id
                        JOIN related_task_rule_revisions rev ON rev.related_task_rule_revision_id = r.current_revision_id
                        WHERE g.relationship_id IN ({marks})""",
                    tuple(chunk),
                ).fetchall():
                    gen_by_rel[str(g["relationship_id"])] = dict(g)

            rec_set_ids = sorted({str(g["recurrence_set_id"]) for g in gen_by_rel.values() if g.get("recurrence_set_id")})
            cadence_by_set: dict[str, str] = {}
            for chunk in batched(rec_set_ids, 200):
                budget.check()
                marks = ",".join("?" for _ in chunk)
                rr_rows = db.execute(
                    f"""SELECT rev.recurrence_set_id, rr.rule_id, rr.frequency, rr.interval_value
                        FROM recurrence_revisions rev
                        JOIN recurrence_rules rr ON rr.recurrence_revision_id = rev.recurrence_revision_id
                        WHERE rev.recurrence_set_id IN ({marks})
                          AND rr.status = 'active'
                          AND rev.revision_number = (
                              SELECT MAX(r2.revision_number)
                              FROM recurrence_revisions r2
                              WHERE r2.recurrence_set_id = rev.recurrence_set_id
                          )""",
                    tuple(chunk),
                ).fetchall()
                rule_ids = [str(rr["rule_id"]) for rr in rr_rows]
                sel_map: dict[str, list[str]] = {}
                for rchunk in batched(rule_ids, 200):
                    rmarks = ",".join("?" for _ in rchunk)
                    for sel in db.execute(
                        f"""SELECT rule_id, selector_value
                            FROM recurrence_rule_selectors
                            WHERE rule_id IN ({rmarks}) AND selector_kind = 'by_weekday'
                            ORDER BY selector_index ASC""",
                        tuple(rchunk),
                    ).fetchall():
                        sel_map.setdefault(str(sel["rule_id"]), []).append(str(sel["selector_value"]))
                for rr in rr_rows:
                    cad = _fmt_cadence(rr["frequency"], rr["interval_value"], sel_map.get(str(rr["rule_id"]), []))
                    if cad and str(rr["recurrence_set_id"]) not in cadence_by_set:
                        cadence_by_set[str(rr["recurrence_set_id"])] = cad

            target_ids = sorted({str(b["target_item_id"]) for b in binding_by_rel.values()})
            task_status_map: dict[str, str] = {}
            for chunk in batched(target_ids, 200):
                budget.check()
                marks = ",".join("?" for _ in chunk)
                for t in db.execute(
                    f"""SELECT i.item_id, td.task_status
                        FROM coordination_items i
                        JOIN task_details td ON td.item_id = i.item_id AND td.version = i.current_version
                        WHERE i.item_id IN ({marks})""",
                    tuple(chunk),
                ).fetchall():
                    task_status_map[str(t["item_id"])] = str(t["task_status"])

            for rid in auth_rids:
                b = binding_by_rel.get(rid)
                g = gen_by_rel.get(rid)
                if not b and not g:
                    continue
                meta: dict[str, Any] = {}
                if g:
                    meta["rule_id"] = str(g["related_task_rule_id"])
                    meta["rule_status"] = str(g["rule_status"])
                    cad = cadence_by_set.get(str(g["recurrence_set_id"]))
                    if cad:
                        meta["cadence"] = cad
                    try:
                        cfg = json.loads(str(g["configuration_json"]))
                    except ValueError:
                        cfg = {}
                    assignees = ((cfg.get("task_template") or {}).get("people") or {}).get("assignees") or []
                    if assignees:
                        meta["assignee"] = ", ".join(subj_names.get(str(sid), str(sid)) for sid in assignees)
                    eff_rem = ((cfg.get("notification_plan") or {}).get("resolved") or {}).get("effective_templates") or []
                    if eff_rem:
                        meta["reminder_count"] = str(len(eff_rem))
                    cfg_off = _fmt_binding_offset(
                        cfg.get("offset_basis"),
                        int(cfg["offset_seconds"]) if cfg.get("offset_seconds") is not None else None,
                        "event_start",
                    )
                    if cfg_off:
                        meta["offset_label"] = cfg_off
                if b:
                    if b.get("source_occurrence_key"):
                        meta["source_occurrence_key"] = str(b["source_occurrence_key"])
                    if b.get("target_local_date"):
                        meta["target_local_date"] = str(b["target_local_date"])
                    if b.get("target_local_time"):
                        meta["target_local_time"] = _fmt_clock(str(b["target_local_time"]))
                    b_off = _fmt_binding_offset(
                        b.get("offset_basis"),
                        b.get("offset_seconds"),
                        b.get("source_anchor_role"),
                    )
                    if b_off and "offset_label" not in meta:
                        meta["offset_label"] = b_off
                    t_status = task_status_map.get(str(b["target_item_id"]))
                    if t_status:
                        meta["target_status"] = t_status
                relation_meta[rid] = meta

    return {
        "evaluated_at_utc": evaluated_at_utc,
        "reminders_by_key": reminders_by_key,
        "relation_meta": relation_meta,
    }
