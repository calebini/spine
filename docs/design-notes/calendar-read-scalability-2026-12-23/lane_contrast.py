"""SPINE-112: isolate query vs persistent layout. Disposable, local-only.

Compare the group join to eligibility lanes reconstructed *offline* under
the same persistent DDL, with no writes while either reader is in use.
The active-lane reader cannot be combined with the group-only writer!
"""

from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from cost_owned import compare, df, env, managed, ob, reference, start, work
from durable_fence import rm


def compare_lanes(ref, n):
    baseline = ob.ib.membership
    with ob.fixture(19, True) as x:
        work.seed(x, 16)
        with ob.tx(x.db):
            ob.add_groups(x.db, [(f"off{i}", ob.AT, ob.AT, True, False) for i in range(n)])
        start(x)
        cache = {}
        with managed(x, ref):
            f = df.attach(x.db)
            ok, _ = compare(x, f"join/{n}", cache, may_fail=True) if not n else (False, None)
            if n:
                # The existing join cannot issue a cursor at this size.
                from cost_owned import sample

                original = work.truth(x)
                _, b, _ = sample(x, "join/1000", expect="capacity_exceeded")
                assert b.steps["core"] > 75000
                cache["truth"] = original
            assert ok == (n == 0)
            with f.maintenance(), ob.tx(x.db):
                x.db.execute("DELETE FROM ob_slot WHERE kind='candidate'")
                for part in rm.batches(x.db, False):
                    ob.ib.refresh(x.db, part, False)
                assert rm.check(x.db) and df.pg.verify(x.db)
            with patch.object(ob.ib, "membership", baseline):
                _, core = compare(x, f"precomputed/{n}", cache)
                assert env.catalog(x.db) == ref[0]
                return (core, cache["truth"][0], cache["truth"][1], cache["first"]["entries"], cache["next"]["entries"])


def admission(ref):
    # Reject the old arbitrary extra-index controls offline without opening
    # a request. Extra indexes exist only in the disposable fixture.
    import sqlite3

    with ob.fixture(3) as x, managed(x, ref):
        gate, path = env.Lease(), Path(x.path).resolve()
        expected = ref[0], set(), ref[1]
        ticket, _ = gate.publish(path, expected)
        with closing(sqlite3.connect(path)) as admin:
            gate.drain()
            with admin:
                admin.execute("CREATE TABLE unrelated(v INTEGER)")
            last = 0
            for n in (755, 1360, 2110):
                with admin:
                    for i in range(last, n):
                        admin.execute(f"CREATE INDEX unrelated{i} ON unrelated(v)")
                last = n
                with env.refused("inventory"):
                    gate.publish(path, expected)
                with env.refused("not-ready"):
                    gate.request(path, ticket, expected)
                assert gate.opens == 0 and gate.ticket is None
                print("offline extra indexes; request opens", n, gate.opens)


if __name__ == "__main__":
    assert __debug__
    with patch.object(ob.ib, "G_CHECK", work.CHECK):
        catalog = reference()
        a, b = (compare_lanes(catalog, n) for n in (0, 1000))
        assert a == b
        print("precomputed control: equal core, rights, D-02 and first + second entries")
        admission(catalog)
