"""Only synthetic, fixed fixtures. Never build or maintain a real ledger projection."""

from contextlib import contextmanager
from datetime import date

from plans import install

from spine.commands import handle
from tests.test_calendar_http import AT, CalendarHTTPTests, instant

SELF = ("subject", "owner")
GROUP = ("subject_group", "group")
PRIVATE = ("subject", "other")
START = date(2026, 12, 1)
DAY = 86400
A = (START.toordinal() - 1) * DAY
B = A + 31 * DAY


def scope(key):
    kind, identity = key
    return {"owner_kind": kind, "owner_subject_id" if kind == "subject" else "owner_group_id": identity}


def adopt(x, ids, key):
    for i in range(0, len(ids), 40):
        x.provision(
            item_adoptions=[
                dict(operation="create", item_id=item, expected_item_version="1", owner_scope=scope(key)) for item in ids[i : i + 40]
            ]
        )
    if not ids:
        return
    with x.db:
        x.db.execute(
            """INSERT INTO calendar_owner_stamp VALUES(?,?,1)
                        ON CONFLICT DO UPDATE SET generation=generation+1""",
            key,
        )
        x.db.executemany(
            "INSERT INTO calendar_item VALUES(?,1,?,?,1,'live','stable','','utc',?,?)",
            [(item, *key, x.lo[item], x.lo[item]) for item in ids],
        )


def event(x, name, old=False):
    point = "2026-03-01T10:00:00Z" if old else "2026-12-30T12:00:00Z"
    item = x.appointment(name, instant(point))
    x.lo[item] = (date.fromisoformat(point[:10]).toordinal() - 1) * DAY + int(point[11:13]) * 3600
    return item


def grow(x, total, key=None):
    assert total >= x.size
    ids = [event(x, f"past-{j}", True) for j in range(x.size, total)]
    adopt(x, ids, key or x.key)
    x.size = total
    return ids


def bare(x, source, target, rid, kind="part_of"):
    x.connect(source, target, kind, relation_id=rid)
    with x.db:
        for root, other, side in [(source, target, "out"), (target, source, "in")]:
            x.db.execute(
                """INSERT INTO calendar_neighbor
                SELECT ?,owner_kind,coalesce(owner_subject_id,owner_group_id),?,0,item_id,current_revision,?
                FROM item_access_owners WHERE item_id=?""",
                (root, side, rid, other),
            )


@contextmanager
def fixture(key, n=30, *, edge=True, role=True):
    x = CalendarHTTPTests()
    try:
        x.setUp()
        x.key, x.size, x.lo, x.ids = key, n, {}, []
        install(x.db)
        if key == GROUP:
            x.ok(
                handle(
                    "subject_group.upsert",
                    dict(command_id="group", actor_subject_id="owner", group_id="group", display_name="Family", updated_at_utc=AT),
                    x.ctx,
                )
            )
            x.provision(
                memberships=[
                    dict(operation="create", group_id="group", subject_id=s, role=r, starts_at_utc=AT)
                    for s, r in (("owner", "owner"), ("other", "member"))
                ]
            )
        for i in range(n):
            day = min(30, i + 1)
            pin = instant(f"2026-12-{day:02d}T12:00:00Z")
            item = x.appointment(f"event-{i}", pin) if i else x.create("prep", "task", due_anchor=pin)
            x.ids.append(item)
            x.lo[item] = A + (day - 1) * DAY + 43200
        adopt(x, x.ids, key)
        if edge:
            bare(x, *x.ids[:2], "edge")
        if role:
            with x.db:
                x.db.execute("INSERT INTO item_subject_roles VALUES('role',?,1,'other','assignee','active',?)", (x.ids[0], AT))
        yield x
    finally:
        x.doCleanups()


CalendarHTTPTests.setUpClass()
