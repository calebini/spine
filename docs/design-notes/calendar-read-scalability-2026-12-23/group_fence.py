"""Same synthetic group pressure WITH main-schema barriers and real finalizers."""

import sqlite3
from contextlib import closing, nullcontext
from unittest.mock import patch

import durable_fence as df
import writer_gate as writer
from durable_fence import ib, rm
from reader_maintenance import ob
from reader_workload import CHECK


def assess(n, indexed):
    with patch.object(ib, "indexed", nullcontext), ob.fixture(3, True) as x:
        db, gid = x.db, f"g-{n}"
        rm.seed(x, n)
        # Discard the old lab marker and empty grant index. Install strictly
        # from canonical heads, not existing Option B data.
        with db:
            db.execute("BEGIN EXCLUSIVE")
            db.execute("DROP TABLE lab_gate")
            db.execute("DROP TABLE ob_slot")
            df.install(db, receipts=indexed)
        f = df.attach(db)
        with closing(sqlite3.connect(x.path)) as second:
            second.row_factory = sqlite3.Row
            with writer.expect(sqlite3.OperationalError), second:
                second.execute(writer.REPLACE_GROUP.replace("g-1", gid))
            with writer.expect(sqlite3.OperationalError), second:
                second.execute("DELETE FROM access_grant_operations WHERE grant_id='z-timed'")
            assert df.ready(second)
            for status in ("inactive", "active"):
                before = ob.slot_set(db)
                epoch = ob.epoch(x)
                with writer.expect(df.Fault), db.atomic_command():
                    db.execute("INSERT INTO adopted_access_groups VALUES(?)", (gid,))
                assert ob.slot_set(db) == before and df.deep(db)
                f.count.clear()
                total = db.total_changes
                with rm.meter(db) as vm:
                    x.ok(writer.upsert(x, gid, status, status))
                assert f.count == {"group": 1}
                assert ob.epoch(x) == epoch + 1 and ob.slot_set(second) == before
                assert df.deep(second) and df.ready(second)
                print(
                    "status FK indexes, roster, action, VM, all changes, slots unchanged",
                    indexed,
                    n,
                    status,
                    vm[0],
                    db.total_changes - total,
                    len(before),
                )
            if not indexed:
                return
            if n <= 100:
                f.count.clear()
                x.provision(memberships=[dict(operation="set", membership_id="fan0000", expected_revision="1", role="owner")])
                assert f.count == {"group": 1, "member": 1} and ob.slot_set(second) == before
                assert df.deep(second)
                print("adopt", n, dict(f.count), "unchanged candidates")
            for sql in (
                "DELETE FROM og_group WHERE gid='group'",
                "DELETE FROM ob_slot WHERE ref='z-timed'",
                "INSERT INTO ob_slot VALUES('subject','owner',-1,12,'ghost')",
                "DELETE FROM ob_slot WHERE kind='candidate' AND ref='fan0000'",
            ):
                with f.maintenance(), writer.expect(df.Fault), db:
                    assert db.execute(sql).rowcount
                    assert df.ready(db)
                    df.deep(db)
                assert df.deep(db)
            print("4 out-of-band omissions/extras detected only by deep audit; raw group replacement and epoch bypass refused")


if __name__ == "__main__":
    assert __debug__
    with patch.object(ib, "G_CHECK", CHECK):
        for indexed in (False, True):
            for size in (1, 100, 1000):
                assess(size, indexed)
