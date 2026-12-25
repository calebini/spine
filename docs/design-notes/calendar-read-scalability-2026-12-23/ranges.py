"""Isolate UTC/civil start, carry, pin fallback and unresolved SQL (not a timezone resolver)."""

import hashlib
from collections import Counter

from catalog import DAY, GROUP, A, B, fixture
from plans import reserve, statement

from spine.core.canonical_json import canonical_json_bytes
from spine.timezones import capture_zone
from tests.test_application_calendar_read import civil


def query(db, name, keys, limit=101):
    args = [v for row in keys for v in row]
    ticks = 0

    def progress():
        nonlocal ticks
        ticks += 1
        return 0

    db.set_progress_handler(progress, 1)
    try:
        rows = db.execute(statement(name, len(keys), limit), args).fetchall()
    finally:
        db.set_progress_handler(None, 0)
    assert ticks <= reserve(name, len(keys), len(rows))
    return [r[0] for r in rows], ticks


def run(x):
    db = x.db

    def local(day):
        return civil(day, zone="Etc/UTC")

    def timed(day):
        return dict(local(day), anchor_kind="local_instant", local_time="00:00:00")

    zone = capture_zone("Etc/UTC")
    data = canonical_json_bytes([["Etc/UTC", local("2026-12-01")["timezone_database_version"], zone.sha256, str(len(zone.data))]])
    pin = hashlib.sha256(data).hexdigest()
    a, b = A // DAY, B // DAY
    lane = (*GROUP, "live")
    start = x.appointment("starts-at-A", timed("2026-12-01"))
    stop = x.appointment("starts-at-B", local("2027-01-01"))
    ends = x.appointment("ends-at-A", local("2026-11-30"))
    civil_hit = x.appointment("prior-day", local("2026-11-30"), local("2026-12-02"))
    utc_hit = x.appointment("overnight", dict(timed("2026-11-30"), local_time="23:59:59"), dict(timed("2026-12-01"), local_time="00:00:01"))
    t = "2026-11-01T10:00:00Z"
    unknown = x.create("unknown", "task", due_anchor=dict(anchor_kind="utc_window", window_start_utc=t, window_end_utc=t))
    with db:
        db.execute("INSERT INTO calendar_owner_stamp VALUES(?,?,1)", GROUP)
    lower = 0
    for upper in (6, 300, 1000):
        facts = (
            [
                (start, "utc", A, A),
                (stop, "civil", b, b + 1),
                (ends, "civil", a - 1, a),
                (civil_hit, "civil", a - 1, a + 1),
                (utc_hit, "utc", A - 1, A + 1),
            ]
            if lower == 0
            else []
        )
        for j in range(max(lower, 6), upper):
            facts.append((x.appointment(f"past-{j}", local("2026-11-28")), "civil", a - 3, a - 2))
        ids = [r[0] for r in facts] + ([unknown] if not lower else [])
        for i in range(0, len(ids), 40):
            x.provision(
                item_adoptions=[
                    dict(
                        operation="create",
                        item_id=item,
                        expected_item_version="1",
                        owner_scope=dict(owner_kind="subject_group", owner_group_id="group"),
                    )
                    for item in ids[i : i + 40]
                ]
            )
        with db:
            db.executemany(
                "INSERT INTO calendar_item VALUES(?,1,?,?,1,'live','stable',?,?,?,?)",
                [(item, *GROUP, pin, basis, s, e) for item, basis, s, e in facts],
            )
            if not lower:
                db.execute("INSERT INTO calendar_item VALUES(?,1,?,?,1,'live','evaluate','',NULL,NULL,NULL)", (unknown, *GROUP))
                db.executemany(
                    "INSERT INTO calendar_cover VALUES(?,?,?,?,?,0,?,?)",
                    [(*lane, pin, "utc", A, utc_hit), (*lane, pin, "civil", a, civil_hit)],
                )
            db.execute(
                "INSERT INTO calendar_zone_set VALUES(?,?,?,?,?,?) ON CONFLICT DO UPDATE SET uses=excluded.uses",
                (*lane, pin, data, upper - 1),
            )
            db.execute("UPDATE calendar_owner_stamp SET generation=generation+1")
        lower = upper
        queries = [("directory", [lane]), ("evaluate", [lane])]
        for basis, lo, hi, levels in [("utc", A, B, 39), ("civil", a, b, 22)]:
            k = (*lane, pin, basis)
            queries.extend([("start", [(*k, lo, hi)]), ("cover", [(*k, level, lo >> level) for level in range(levels)])])
        for _ in range(2):
            with db.atomic_command(write=False):
                found = Counter()
                ticks = 0
                for name, keys in queries:
                    rows, cost = query(db, name, keys)
                    ticks += cost
                    if name != "directory":
                        found.update(rows)
                    else:
                        assert rows == ["subject_group"]
                assert found == Counter([start, unknown, civil_hit, utc_hit])
                # Simulate lost evidence with 45 remaining slots. Stop on witness 46.
                fallback, cost = query(db, "fallback", [(*lane, pin)], 46)
                assert len(fallback) == min(upper - 1, 46)
                print(upper, "valid", ticks, "fallback", cost, len(fallback))


if __name__ == "__main__":
    with fixture(GROUP, 0, edge=False, role=False) as x:
        run(x)
