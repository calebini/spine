"""One-way, two-item pilot using Spine's existing projection and attempt ledgers."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from spine.adapters.google_calendar import CalendarError
from spine.core.hashing import side_effect_request_payload_hash
from spine.core.schedule import resolve_local_instant
from spine.ledger.attempts import complete_side_effect_attempt, create_started_attempt
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.item_reads import hydrated_item

ADAPTER = "google-calendar-pilot.v1"


def stamp():
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def digest(parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def authorized(db, group, actor, now):
    row = db.execute(
        """SELECT 1 FROM subject_memberships m JOIN subjects s USING(subject_id)
           JOIN subject_groups g USING(group_id) WHERE m.group_id=? AND m.subject_id=?
           AND m.role IN ('owner','admin') AND m.status='active' AND m.starts_at_utc<=?
           AND s.status='active' AND g.status='active'""",
        (group, actor, now),
    ).fetchone()
    if not row:
        raise CalendarError("the binding requires an active group owner or admin")


def group_owns(db, group, item):
    return (
        db.execute(
            """SELECT 1 FROM item_access_owners WHERE item_id=? AND owner_kind='subject_group'
                         AND owner_group_id=?""",
            (item, group),
        ).fetchone()
        is not None
    )


def bind(db, google, *, group, actor, calendar, class_id, pickup_id):
    """Trusted local operator binds two existing items in one SQLite transaction."""
    now = stamp()
    authorized(db, group, actor, now)
    google.destination(calendar)
    ledger = read_ledger_instance_id(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        authorized(db, group, actor, now)
        for kind, item_id, item_type in (("class", class_id, "event"), ("pickup", pickup_id, "task")):
            item = hydrated_item(db, item_id)
            if item["item_type"] != item_type or not group_owns(db, group, item_id):
                raise CalendarError(f"{kind} must belong to the selected group and have type {item_type}")
            event = digest([ADAPTER, ledger, group, calendar, item_id])
            ref = json.dumps(dict(group=group, actor=actor, calendar=calendar, kind=kind, event=event), sort_keys=True)
            projection = ADAPTER + "/" + kind
            old = db.execute("SELECT external_ref FROM external_projections WHERE projection_id=?", (projection,)).fetchone()
            if old:
                if old[0] != ref:
                    raise CalendarError("pilot already bound to another selection")
                continue
            db.execute(
                """INSERT INTO external_projections
                          (projection_id,item_id,adapter_name,external_ref,projection_status,updated_at_utc,stale_reason)
                          VALUES (?,?,?,?,'failed',?,'awaiting_first_publish')""",
                (projection, item_id, ADAPTER, ref, now),
            )


def instant(anchor):
    if anchor["anchor_kind"] == "instant_utc":
        value = anchor["utc_instant"]
    elif anchor["anchor_kind"] == "local_instant":
        resolution = resolve_local_instant(
            anchor["local_date"] + "T" + anchor["local_time"],
            timezone=anchor["timezone"],
            timezone_database_version=anchor["timezone_database_version"],
        )
        if resolution is None:
            raise CalendarError("unresolved local time")
        value = resolution.utc_instant
    else:
        raise CalendarError("pilot requires a timed anchor")
    return datetime.fromisoformat(value).astimezone(UTC)


def desired(db, item, ref, *, published, now, zone):
    detail = item["detail"]
    pickup = ref["kind"] == "pickup"
    if not group_owns(db, ref["group"], item["item_id"]) or detail.get("visibility") not in (None, "public", "group"):
        return None
    status = detail["task_status" if pickup else "event_status"]
    if item["status"] != "active" and status != "cancelled":
        return None
    anchor = detail.get("due_anchor" if pickup else "start_anchor")
    if (
        not anchor
        or anchor.get("recurrence_set_id")
        or detail.get("all_day")
        or anchor["anchor_kind"] not in {"instant_utc", "local_instant"}
    ):
        return None
    start = instant(anchor)
    end_anchor = detail.get("end_anchor")
    end = instant(end_anchor) if end_anchor else start + timedelta(minutes=15)
    if end <= start:
        raise CalendarError("class end must follow start")
    if not published:
        if status in {"cancelled", "done"}:
            return None
        if pickup and start.astimezone(zone).date() < now.astimezone(zone).date():
            return None
        if not pickup and (end <= now if end_anchor else start < now):
            return None
    title = item["version"]["title"]
    if pickup:
        names = db.execute(
            """SELECT s.display_name FROM item_subject_roles r JOIN subjects s USING(subject_id)
            WHERE r.item_id=? AND r.version=? AND r.role='assignee' AND r.status='active' AND s.status='active'
            AND EXISTS (SELECT 1 FROM subject_memberships m WHERE m.subject_id=r.subject_id AND m.group_id=?
                        AND m.status='active' AND m.starts_at_utc<=?) ORDER BY s.display_name,s.subject_id""",
            (item["item_id"], item["current_version"], ref["group"], now.isoformat().replace("+00:00", "Z")),
        )
        labels = [r[0] for r in names]
        if labels:
            title += " — " + ", ".join(labels)
    label = {"cancelled": "Canceled — ", "done": "Done — "}.get(status, "")
    if label and not title.startswith(label):
        title = label + title
    return {
        "summary": title,
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": end.isoformat()},
        "transparency": "transparent" if pickup or not end_anchor or status == "cancelled" else "opaque",
        "reminders": {"useDefault": False},
        "extendedProperties": {"private": {"spineCopy": ref["event"], "spineType": ref["kind"]}},
    }


def private(event):
    return (event or {}).get("extendedProperties", {}).get("private", {})


def finish(db, row, status, provider_ref, reason=None):
    complete_side_effect_attempt(
        db, attempt_id=row["attempt_id"], attempt_status=status, completed_at_utc=stamp(), provider_ref=provider_ref, reason_code=reason
    )


def reconcile(db, google, projection, zone):
    ref = json.loads(projection["external_ref"])
    event_id = ref["event"]
    remote = google.get(ref["calendar"], event_id)
    if remote and remote.get("status") == "cancelled":
        raise CalendarError("bound Google entry was deleted; pilot requires review")
    if remote and (remote.get("id") != event_id or private(remote).get("spineCopy") != event_id):
        raise CalendarError("Google event ownership mismatch")
    projection_id = projection["projection_id"]
    pending = db.execute(
        """SELECT * FROM side_effect_attempts WHERE projection_id=? AND attempt_status='started'""", (projection_id,)
    ).fetchall()
    for attempt in pending:
        removed = attempt["reason_code"] == "retire" and remote is None
        if removed or private(remote).get("spineWrite") == attempt["attempt_id"]:
            finish(db, attempt, "succeeded", projection["external_ref"], "confirmed_by_lookup")
        else:
            finish(db, attempt, "failed", projection["external_ref"], "write_unconfirmed_at_lookup")
    with db:
        db.execute("BEGIN IMMEDIATE")
        now = stamp()
        authorized(db, ref["group"], ref["actor"], now)
        item = hydrated_item(db, projection["item_id"])
        version = item["current_version"]
        body = desired(
            db, item, ref, published=bool(remote or projection["last_projected_version"]), now=datetime.fromisoformat(now), zone=zone
        )
        revision = digest([version, body])
        if body is None and remote is None:
            withhold(db, projection_id)
            return "withheld"
        if body and private(remote).get("spineRevision") == revision:
            evidence = db.execute(
                """SELECT attempt_id FROM side_effect_attempts WHERE attempt_id=? AND projection_id=?
                AND source_item_version=? AND attempt_status='succeeded'""",
                (private(remote).get("spineWrite"), projection_id, version),
            ).fetchone()
            if evidence:
                confirm(db, projection_id, version, evidence[0])
                return "current"
        write_id = str(uuid.uuid4())
        if body:
            body["extendedProperties"]["private"].update(spineWrite=write_id, spineRevision=revision)
        create_started_attempt(
            db,
            projection_id=projection_id,
            item_id=item["item_id"],
            source_item_version=version,
            attempt_id=write_id,
            idempotency_key=write_id,
            adapter_name=ADAPTER,
            request_envelope={"calendar": ref["calendar"], "event": event_id, "body": body},
            attempted_at_utc=now,
            reason_code="publish" if body else "retire",
            manage_transaction=False,
        )
        db.execute(
            """UPDATE external_projections SET last_attempt_id=?, updated_at_utc=?, stale_reason='publish_pending',
                      projection_status=CASE WHEN last_projected_version IS NULL THEN 'failed' ELSE 'stale' END
                      WHERE projection_id=?""",
            (write_id, now, projection_id),
        )
    result = google.write(ref["calendar"], event_id, body, remote)
    if body and (result.get("id") != event_id or private(result).get("spineWrite") != write_id):
        raise CalendarError("Google write confirmation unavailable")
    finish(db, {"attempt_id": write_id}, "succeeded", projection["external_ref"])
    with db:
        if body:
            confirm(db, projection_id, version, write_id)
        else:
            withhold(db, projection_id)
    return "published" if body else "retired"


def withhold(db, projection_id):
    db.execute(
        """UPDATE external_projections SET projection_status='failed',stale_reason='withheld',
                  last_projected_version=NULL,updated_at_utc=? WHERE projection_id=? AND stale_reason IS NOT 'withheld'""",
        (stamp(), projection_id),
    )


def confirm(db, projection_id, version, attempt):
    db.execute(
        """UPDATE external_projections SET projection_status='current',last_projected_version=?,last_attempt_id=?,
                  stale_reason=NULL,updated_at_utc=? WHERE projection_id=?""",
        (version, attempt, stamp(), projection_id),
    )


def locally_current(db, row):
    """Check current source and disclosure facts against the last confirmed request."""
    if row["projection_status"] != "current":
        return False
    item = hydrated_item(db, row["item_id"])
    version = item["current_version"]
    if version != row["last_projected_version"]:
        return False
    ref = json.loads(row["external_ref"])
    body = desired(db, item, ref, published=True, now=datetime.now(UTC), zone=UTC)
    if body is None:
        return False
    write_id = row["last_attempt_id"]
    revision = digest([version, body])
    body["extendedProperties"]["private"].update(spineWrite=write_id, spineRevision=revision)
    request_hash = side_effect_request_payload_hash(
        adapter_name=ADAPTER, request_envelope={"calendar": ref["calendar"], "event": ref["event"], "body": body}
    )
    return (
        db.execute(
            """SELECT 1 FROM side_effect_attempts WHERE attempt_id=? AND projection_id=?
        AND attempt_status='succeeded' AND request_payload_hash=?""",
            (write_id, row["projection_id"], request_hash),
        ).fetchone()
        is not None
    )


def sync(db, google_factory):
    rows = db.execute("SELECT * FROM external_projections WHERE adapter_name=? ORDER BY projection_id", (ADAPTER,)).fetchall()
    if len(rows) != 2:
        raise CalendarError("bind the class and pickup first")
    ref = json.loads(rows[0]["external_ref"])
    authorized(db, ref["group"], ref["actor"], stamp())
    results = {}
    pending = []
    with db:
        db.execute("BEGIN")
        for row in rows:
            if locally_current(db, row):
                results[row["item_id"]] = "current"
            else:
                pending.append(row)
    if not pending:
        return results
    google = google_factory()
    zone = ZoneInfo(google.destination(ref["calendar"]))
    for row in pending:
        try:
            results[row["item_id"]] = reconcile(db, google, row, zone)
        except (CalendarError, OSError) as exc:
            results[row["item_id"]] = {"error": str(exc)}
    return results
