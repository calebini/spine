"""SPINE-112: one-group synthetic WAL trial, not an installed writer.

Replace the owned trial's candidate rows with disjoint authority and
directory lanes. Never attach the old writer to the new layout. No file
argument. Test-only work units are *not* a local SQL or roster policy.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from unittest.mock import patch

import cost_owned as co
import durable_fence as df
import group_key as g
import reader_maintenance as rm
from option_b import ib, tx

# Explicit projections, no ended history or grantee namespace. Role-only
# writes can leave a posting in place: the reader revalidates the head.
ROSTER = """SELECT membership_id FROM subject_memberships INDEXED BY subject_memberships_group_status_idx
    WHERE group_id=? AND status='active' LIMIT ?"""
GROUP = """SELECT g.status='active',a.group_id IS NOT NULL,o.active,o.adopted,o.generation
    FROM subject_groups g LEFT JOIN adopted_access_groups a ON a.group_id=g.group_id
    LEFT JOIN og_group o ON o.gid=g.group_id WHERE g.group_id=?"""
HEAD = ib.M_CHECK.format("(?)")
GET = """SELECT * FROM ob_slot INDEXED BY ob_delta WHERE ref=? AND kind IN ('member','directory') LIMIT 2"""
DELETE = "DELETE FROM ob_slot WHERE kind=? AND who=? AND level=? AND slot=? AND ref=?"
INSERT = "INSERT INTO ob_slot VALUES (?,?,?,?,?)"
FN = "df_eligible_v2"


def rebuild(db):
    db.execute(g.DDL)
    for (gid,) in db.execute("SELECT group_id FROM subject_groups"):
        g.refresh_group(db, gid)
    db.execute("DELETE FROM ob_slot WHERE kind IN ('candidate','member','directory')")
    for batch in rm.batches(db, False):
        ib.refresh(db, batch, False)


def audit(db):
    """Independent expected slots (incl grants), not a readiness check."""
    assert db.in_transaction and df.ready(db)
    if not rm.check(db):
        raise df.Fault("slot drift")
    ids = {r[0] for r in db.execute("SELECT group_id FROM subject_groups")}
    assert ids == {r[0] for r in db.execute("SELECT gid FROM og_group")}
    assert all(g.group_ok(db, group) for group in ids)
    assert df.pg.verify(db) and not db.execute("PRAGMA foreign_key_check").fetchone()


def build(x, *, mixed=False):
    assert not mixed
    old = df.require
    with tx(x.db), patch.object(g, "install", rebuild), patch.object(df, "require", lambda role: old(role).replace("df_writer_v1", FN)):
        for stmt in co.EXPIRY_DDL.rstrip(";").split(";"):
            x.db.execute(stmt)
        df.install(x.db, existing=True, project=False)
        audit(x.db)


def before_after(db, mid, gid):
    row = db.execute(HEAD, (mid,)).fetchone()
    if row["membership_id"] is None:
        return None
    if row["group_id"] != gid or not row["revision_ok"] or row["group_status"] is None:
        raise df.Fault("wrong group or bad head")
    if row["role"] not in ("member", "admin", "owner") or (row["status"] == "active") != (row["ends_at_utc"] is None):
        raise df.Fault("invalid membership")
    lane = ib.mkey(row)
    if lane:
        return (*lane, -1, ib.second(row["starts_at_utc"]), mid)
    return None


def verify_one(db, mid, wanted):
    got = list(map(tuple, db.execute(GET, (mid,))))
    if got != ([wanted] if wanted else []):
        raise df.Fault("missing, stale or surplus posting")


class Blocked(Exception):
    """Only on known pre-mutation refusal; no real notice or wire format."""


@dataclass(frozen=True)
class Change:
    gid: str
    status: bool | None = None
    adopt: bool = False
    direct: str | None = None


def lane(active, adopted):
    return ("member" if adopted else "directory") if active else None


class Reservation:
    """Upper bound in prefix rows + submitted statements, not VM steps.

    One group lookup before and after. Direct edit: four membership
    reads and <=2 DML. Transition: a prefix seek, plus one row, four
    reads and delete/insert as required per active head. The cap+1
    witness is charged even on empty input. No unlimited count.
    """

    def __init__(self, db, change, credits):
        assert db.in_transaction
        self.change = change
        cur = db.execute(GROUP, (change.gid,)).fetchone()
        if not cur or cur[:2] != cur[2:4] or not cur[4]:
            raise df.Fault("bad group preimage")
        self.target = (cur[0] if change.status is None else int(change.status), int(change.adopt or cur[1]))
        old, new = lane(*cur[:2]), lane(*self.target)
        self.wide = old != new
        self.used = 1
        self.keys = {}
        self.mutations = 0
        self.visits = 0
        reserve = 2 + 6 * int(bool(change.direct))
        if self.wide:
            reserve += 2
            per = 5 + int(bool(old)) + int(bool(new))
            room = (credits - reserve) // per
            if room < 0:
                raise Blocked
            keys = [r[0] for r in db.execute(ROSTER, (change.gid, room + 1))]
            if len(keys) > room:
                raise Blocked
            self.visits = len(keys)
            self.used += 1 + len(keys)
            reserve += len(keys) * per
            if len(set(keys)) != len(keys) or not all(keys):
                raise df.Fault("bad roster")
        else:
            keys = []
            if reserve > credits:
                raise df.Fault("inadequate single-member test envelope")
        self.reserved = reserve
        if change.direct:
            keys.append(change.direct)
        for key in dict.fromkeys(keys):
            self.keys[key] = before_after(db, key, change.gid)
            verify_one(db, key, self.keys[key])
            self.used += 2

    def apply(self, db, dirty):
        c = self.change
        row = db.execute(GROUP, (c.gid,)).fetchone()
        if not row or row[:2] != self.target or row[2:4] != self.target:
            raise df.Fault("unexpected transition")
        self.used += 1
        if dirty - ({c.direct} if c.direct else set()):
            raise df.Fault("unplanned membership")
        for mid, previous in self.keys.items():
            current = before_after(db, mid, c.gid)
            self.used += 2
            if previous != current:
                for sql, args in ((DELETE, previous), (INSERT, current)):
                    if args:
                        if db.execute(sql, args).rowcount != 1:
                            raise df.Fault("slot write")
                        self.used += 1
                        self.mutations += 1
            verify_one(db, mid, current)
        if self.used > self.reserved:
            raise df.Fault("work overrun")


class Writer(df.Hook):
    def __init__(self, db):
        super().__init__(db)
        self.ticket = None
        self.last = None
        self.pending = None
        db.create_function(FN, 2, self.guard)

    @contextmanager
    def request(self, change, credits):
        assert self.pending is None and not self.db.in_transaction
        self.pending = (change, credits)
        self.last = None
        self.count.clear()
        try:
            yield
        finally:
            self.pending = None

    @contextmanager
    def admit(self, *, write=True):
        # Caller supplies known validated lab intents. Repeat under the
        # actual BEGIN IMMEDIATE; never carry keys out of a trial plan.
        try:
            with super().admit(write=write):
                if write and self.pending:
                    self.ticket = Reservation(self.db, *self.pending)
                    self.last = self.ticket
                yield
        finally:
            self.ticket = None

    def publish_memberships(self):
        changed = {i for part in self.parts("member") for i in part}
        groups = {r[0] for r in self.db.execute("SELECT id FROM df_dirty WHERE kind='group' LIMIT 2")}
        if not (groups or changed):
            return
        if not self.ticket or groups - {self.ticket.change.gid}:
            raise df.Fault("no group reservation")
        self.ticket.apply(self.db, changed)
        # No ticket carried into a second finalization.
        self.ticket = None


@contextmanager
def layout():
    # Keep DDL hash distinct (including guard name) and never invoke
    # the candidate-row reader on the precomputed data or vice versa.
    with patch.object(co, "build", build), patch.object(g, "indexed", _indexed):
        yield


@contextmanager
def _indexed():
    assert ib.membership.__module__ == "option_b_index"
    yield
