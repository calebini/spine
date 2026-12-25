"""SPINE-112: synthetic v3/v4 adoption and offline eligibility recovery only.

No input paths. The injected planner and simulated withdrawal are not
shipping authority. Full-fixture comparisons stay outside online meters.
"""

from contextlib import closing
from types import SimpleNamespace
from unittest.mock import patch

import cost_boundary as b
from durable_fence import STAMP, Fault, ready
from reader_workload import CHECK

from spine.web.ownership_provisioning import OwnershipProvisioningContracts


def same_role(ref, version):
    base = OwnershipProvisioningContracts.will_change

    def predict(self, db, normalized, state):
        assert db._command_write and db.in_transaction
        if base(self, db, normalized, state):
            return True
        # The real planner already resolved the group. In production this
        # flag could join the existing keyed role check (not two lookups).
        for op in normalized["memberships"]:
            assert op["operation"] == "set"
            row = db.execute(
                """SELECT a.group_id IS NOT NULL FROM subject_memberships m
                   LEFT JOIN adopted_access_groups a ON a.group_id=m.group_id
                   WHERE m.membership_id=?""",
                (op["membership_id"],),
            ).fetchone()
            if row is None:
                raise Fault("unresolved membership after plan")
            if not row[0]:
                return True
        return False

    with b.env(ref, 10, adopted=False) as t, patch.object(OwnershipProvisioningContracts, "will_change", predict):
        t.version = version
        t.credits = 80
        intent = b.role(1, "member")
        req = b.body(b.plan(t, intent), "same-first")
        stale = b.body(b.plan(t, b.role(2, "admin")), "stale")
        old = b.ew.state(t.r)
        t.credits = 79
        b.apply(t, req, b.NOTICE)
        t.credits = 80

        def abort():
            assert not ready(t.db) and b.ew.state(t.r) == old
            raise Fault("after postings")

        with patch.object(t.h, "after", abort), b.ew.writer.expect(Fault):
            b.apply(t, req)
        assert not t.db.in_transaction and b.ew.state(t.r) == old
        assert b.apply(t, req)["changed"]
        assert t.h.history[-1] == [80]
        assert b.roster(t.r)["fan0001"] == "member"
        assert t.r.execute("SELECT current_revision FROM subject_memberships WHERE membership_id='fan0001'").fetchone()[0] == 2
        assert t.r.execute("SELECT COUNT(*) FROM ob_slot WHERE kind='member' AND ref LIKE 'fan%'").fetchone()[0] == 10
        assert not t.r.execute("SELECT 1 FROM ob_slot WHERE kind='directory' AND ref LIKE 'fan%'").fetchone()
        t.credits = 0
        assert b.apply(t, req)["replayed"]
        b.apply(t, stale, "access_changed")
        t.credits = 8
        retained = b.body(b.plan(t, {**intent, "expected_revision": "2"}), "same-again")
        assert not b.apply(t, retained)["changed"]
        assert b.apply(t, retained)["replayed"]
        assert t.r.execute("SELECT current_revision FROM subject_memberships WHERE membership_id='fan0001'").fetchone()[0] == 2
        print(
            "PREDICT v",
            version,
            "first same-role: 79 refused, 80 rollback/retry; one epoch and head advance, 10 lane moves, stale denied, retained/replay OK",
        )


def canonical(db):
    """Full offline membership precheck, separate from slot classification."""
    assert db.in_transaction
    if db.execute("""SELECT 1 FROM subject_memberships m LEFT JOIN subject_membership_revisions r
      ON (r.membership_id,r.revision)=(m.membership_id,m.current_revision)
      WHERE r.revision IS NULL OR r.role IS NOT m.role OR r.status IS NOT m.status
        OR r.starts_at_utc IS NOT m.starts_at_utc OR r.ends_at_utc IS NOT m.ends_at_utc
        OR EXISTS(SELECT 1 FROM subject_membership_revisions newer
                  WHERE newer.membership_id=m.membership_id AND newer.revision>m.current_revision) LIMIT 1""").fetchone():
        raise Fault("invalid canonical head")
    if db.execute("""SELECT 1 FROM adopted_access_groups a JOIN subject_groups g ON g.group_id=a.group_id AND g.status='active'
       LEFT JOIN subject_memberships m ON m.group_id=g.group_id AND m.status='active'
       GROUP BY a.group_id HAVING COUNT(*) FILTER(WHERE m.role='owner')!=1
         OR COUNT(m.subject_id)!=COUNT(DISTINCT m.subject_id) LIMIT 1""").fetchone():
        raise Fault("invalid adopted roster")
    return dict(db.execute("SELECT group_id,count(*) FROM subject_memberships WHERE status='active' GROUP BY group_id"))


def snapshot(db):
    return (
        b.facts(db),
        tuple(db.execute("SELECT " + STAMP).fetchone()),
        db.execute("SELECT ready FROM df_state").fetchone()[0],
        tuple(map(tuple, db.execute("SELECT * FROM og_group ORDER BY gid"))),
    )


def reconstruct(t, catalog, *, abort=False):
    """Rebuild only eligibility, not permission truth. All data synthetic.
    The fixture's external maintenance/exclusive access is simulated.
    """
    db = t.db
    with t.h.maintenance(), db.atomic_command():
        assert not ready(db) and not db.execute("SELECT 1 FROM df_dirty").fetchone()
        assert db.execute("PRAGMA integrity_check").fetchall()[0][0] == "ok"
        canonical(db)
        db.execute("DELETE FROM ob_slot")
        for grant in (False, True):
            for batch in b.rm.batches(db, grant):
                b.ib.refresh(db, batch, grant)
        db.execute("DELETE FROM og_group")
        for (gid,) in db.execute("SELECT group_id FROM subject_groups"):
            b.el.g.refresh_group(db, gid)
        db.execute("UPDATE calendar_projection SET incarnation=?", ("d" * 32,))
        db.execute(f"UPDATE df_state SET ready={b.rm.EPOCH}")
        b.el.audit(db)
        b.co.check(db, catalog)
        assert not ready(t.r)
        if abort:
            raise Fault("rollback after full verification")


def recovery(ref):
    # No approved roster edits here. Preserve all 199, including
    # future starts. An independent, explicit repair is still needed.
    with b.env(ref, 199) as t:
        db = t.db
        before = b.facts(t.r)
        with b.ew.writer.expect(Fault), t.h.maintenance(), db.atomic_command():
            # A missing posting AND a bad current revision can look
            # like a correctly omitted ineligible reference to the oracle.
            assert db.execute("DELETE FROM ob_slot WHERE ref='fan0001' AND kind='member'").rowcount == 1
            assert db.execute("UPDATE subject_memberships SET role='admin' WHERE membership_id='fan0001'").rowcount == 1
            assert b.rm.check(db)
            canonical(db)
        assert before == b.facts(t.r)
        with t.h.maintenance(), db.atomic_command():
            assert canonical(db)["fan"] == 199
            assert db.execute("DELETE FROM ob_slot WHERE ref='fan0001' AND kind='member'").rowcount == 1
            assert not b.rm.check(db)
            assert db.execute("UPDATE og_group SET adopted=0 WHERE gid='fan'").rowcount == 1
            db.execute("INSERT INTO ob_slot VALUES('directory','other',-1,1,'orphan')")
            assert ready(db)  # same marker is not a drift detector
            db.execute("UPDATE df_state SET ready=-1")
        withdrawn = snapshot(t.r)
        with b.ew.writer.expect(Fault):
            reconstruct(t, ref[0], abort=True)
        assert withdrawn == snapshot(t.r) and not ready(t.r)
        reconstruct(t, ref[0])
        assert ready(t.r) and b.facts(t.r) == before and len(b.roster(t.r)) == 199
        assert t.h.stamp != t.r.execute("SELECT " + STAMP).fetchone()[0]
        with b.ew.writer.expect(Fault), db.atomic_command():
            raise AssertionError("stale handle admitted")
        with closing(b.ledger_sqlite.connect(t.x.path)) as fresh:
            b.co.check(fresh, ref[0])
            b.rg.Combined(fresh)
            with fresh.atomic_command(write=False):
                assert canonical(fresh)["fan"] == 199
                b.el.audit(fresh)
        print("RECOVERY invalid head + missing posting fools slot comparison alone; canonical guard refused")
        print("RECOVERY 199 preserved, missing/surplus + wrong group rebuilt; rollback stayed withdrawn, stale refused, fresh OK")
    with b.env(ref, 100, duplicate=True) as t:
        with b.ew.writer.expect(Fault), t.db.atomic_command(write=False):
            canonical(t.db)
        print("RECOVERY duplicate active subject independently refused despite exact slots")


def run():
    with b.el.layout(), patch.object(b.p, "os", SimpleNamespace(environ={})), patch.object(b.ib, "G_CHECK", CHECK):
        ref = b.co.reference()
        for v in (3, 4):
            same_role(ref, v)
        recovery(ref)
