"""SPINE-112: disposable injected planner experiments. No installed handler changes.

The original plan and apply run (including replay and replan). Record the
existing roster query, check net size only on otherwise applicable plans.
A separate opt-in simulation checks narrow reduction of healthy adopted
groups. Neither mode is a new wire version, admission policy or command.
"""

from collections import defaultdict
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

import eligibility_lane as el

from spine.web import provisioning as p
from spine.web.errors import WebError

ROSTER = "SELECT * FROM subject_memberships WHERE group_id=? AND status='active' LIMIT 101"
SURVIVORS = """SELECT * FROM subject_memberships INDEXED BY subject_memberships_group_status_idx
    WHERE group_id=? AND status='active' AND
    (membership_id IS NULL OR membership_id NOT IN ({})) LIMIT 101"""


def refuse():
    raise WebError("capacity_exceeded")


def reduction(db, request, gid):
    """Separate hypothetical path. Never ignore a row simply by subject.
    Single already adopted active group; only exact non-owner revokes.
    """
    ops = request["memberships"]
    if (
        any(request.get(key) for key in p.ARRAYS if key != "memberships")
        or not 1 <= len(ops) <= 49
        or any(op["operation"] != "revoke" for op in ops)
    ):
        refuse()
    subjects = set()
    ids = []
    for op in ops:
        mid = op["membership_id"]
        old = db.execute(el.HEAD, (mid,)).fetchone()
        if (
            not old["revision_ok"]
            or old["group_id"] != gid
            or not old["adopted"]
            or old["group_status"] != "active"
            or old["role"] not in ("member", "admin")
            or old["status"] != "active"
            or old["ends_at_utc"] is not None
            or old["subject_id"] in subjects
            or old["current_revision"] != int(op["expected_revision"])
            or op["ends_at_utc"] < old["starts_at_utc"]
        ):
            refuse()
        subjects.add(old["subject_id"])
        ids.append(mid)
    sql = SURVIVORS.format(",".join("?" for _ in ids))
    rows = db.execute(sql, (gid, *ids)).fetchall()
    # Do not silently drop a second membership of the excluded person.
    if len(rows) > 100 or subjects.intersection(r["subject_id"] for r in rows):
        refuse()
    for r in rows:
        if not r["membership_id"] or not r["subject_id"] or not el.before_after(db, r["membership_id"], gid):
            refuse()
    # Owner and unique subject tests still belong to the unchanged planner.
    return rows


def roster_guard(original, db, request, *, recover, **kwargs):
    """Only intercept this one fixture connection and exact SELECT. Real
    planner still validates every reference, conflict and owner invariant.
    """
    execute = db.execute
    seen = {}

    def watch(sql, *args, **kw):
        if sql != ROSTER:
            return execute(sql, *args, **kw)
        gid = args[0][0]
        if recover:
            with patch.object(db, "execute", execute):
                rows = reduction(db, request, gid)
        else:
            rows = execute(sql, *args, **kw).fetchall()
        seen[gid] = rows
        return SimpleNamespace(fetchall=lambda: rows)

    with patch.object(db, "execute", watch):
        out = original(db, request, **kwargs)
    if not out["can_apply"]:
        return out
    # In a real planner this would be a len(members) check in the existing
    # final owner loop. Here reconstruct the same net set from the batch.
    n = {g: len(rows) for g, rows in seen.items()}
    for op in out["normalized_plan"]["memberships"]:
        if op["operation"] == "create":
            n[op["group_id"]] += 1
        else:
            gid = execute("SELECT group_id FROM subject_memberships WHERE membership_id=?", (op["membership_id"],)).fetchone()[0]
            assert gid in n
            if op["operation"] == "revoke" and not recover:
                n[gid] -= 1
    if any(v > 100 for v in n.values()):
        refuse()
    return out


class Combined(el.Writer):
    """One credit pool for an entire tested batch, not per group.
    Reuse the qualified prefix shape. Charge direct edits even if also
    encountered on an adoption walk, but update each key only once.
    """

    def __init__(self, db):
        super().__init__(db)
        self.tickets = {}
        self.history = []
        self.remaining = None

    def reserve(self, changes, credits):
        self.tickets = {}
        self.remaining = credits
        self.history.append([])
        fixed = sum(2 + 6 * len(ids) for _, ids in changes.values())
        if fixed > credits:
            refuse()  # inadequate even without any group work
        for gid, (active, ids) in sorted(changes.items()):
            # Protect the direct allowance for every other group.
            extra = 6 * max(0, len(ids) - 1)
            fixed -= 2 + 6 * len(ids)
            ticket = el.Reservation(
                self.db, el.Change(gid, status=active, adopt=bool(ids), direct=ids[0] if ids else None), self.remaining - fixed - extra
            )
            ticket.reserved += extra
            for key in ids[1:]:
                if key not in ticket.keys:
                    ticket.keys[key] = el.before_after(self.db, key, gid)
                    el.verify_one(self.db, key, ticket.keys[key])
                    ticket.used += 2
            self.remaining -= ticket.reserved
            assert self.remaining >= fixed
            self.tickets[gid] = (ticket, set(ids))
            self.history[-1].append(ticket.reserved)

    def publish_memberships(self):
        changed = {i for part in self.parts("member") for i in part}
        groups = {r[0] for r in self.db.execute("SELECT id FROM df_dirty WHERE kind='group' LIMIT 101")}
        if not groups and not changed:
            return
        if not groups <= self.tickets.keys() or not changed <= set().union(*(ids for _, ids in self.tickets.values())):
            raise el.df.Fault("unexpected dirty keys")
        for ticket, _ in self.tickets.values():
            ticket.apply(self.db, set())  # dirty IDs checked across the complete bundle above
        self.tickets = {}

    @contextmanager
    def admit(self, *, write=True):
        self.tickets = {}
        try:
            with super().admit(write=write):
                yield
        finally:
            self.tickets = {}


def intents(db, plan, cid):
    result = defaultdict(list)
    for i, op in enumerate(plan["normalized_plan"]["memberships"]):
        if op["operation"] == "create":
            gid = op["group_id"]
            mid = p.derived(cid, "subject_membership", f"/memberships/{i}")
        else:
            mid = op["membership_id"]
            gid = db.execute("SELECT group_id FROM subject_memberships WHERE membership_id=?", (mid,)).fetchone()[0]
        result[gid].append(mid)
    return {g: (None, ids) for g, ids in result.items()}


@contextmanager
def candidate(h, *, apply=None, recover=False, credits=64):
    """The writer re-plans only after actor/replay and epoch checks. Do
    not return maintenance on a mismatched client plan or stale reference.
    """
    original = p.plan

    def wrapped(db, request, **kw):
        assert db is h.db
        if not db.in_transaction:
            # v4 plan opens its own read snapshot and recurses here.
            assert kw.get("bootstrap") and apply is None
            return original(db, request, **kw)
        result = roster_guard(original, db, request, recover=recover, **kw)
        if result["can_apply"]:
            cid = "preview"
            if apply is not None:
                proposed = apply["plan"]
                if any(result.get(key) != proposed.get(key) for key in ("plan_hash", "references", "access_state_before")):
                    return result
                cid = apply["command_id"]
            h.reserve(intents(db, result, cid), credits)
        return result

    with patch.object(p, "plan", wrapped):
        yield
