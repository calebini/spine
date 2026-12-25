"""SPINE-112: precomputed permission & directory lanes on disposable WAL only.
Run via cost_gate.run('eligibility') or cost_gate.run('incremental').
"""

import sqlite3
from contextlib import closing

import cost_owned as co
import eligibility_lane as el
import writer_gate as writer
from cost_owned import ob, work


def read(ref, stats):
    # Identical requests, change ONLY the inactive-group population. Offline
    # fixture edits are NOT normal writes. Pin the epoch for this comparison.
    with ob.fixture(19, True) as x:
        work.seed(x, 16)
        co.start(x)
        cache = {}
        with co.managed(x, ref) as inspect:
            f = el.Writer(x.db)
            prev = 0
            for n in (0, 77, 78, 1000):
                if n:
                    with f.maintenance(), ob.tx(x.db):
                        ob.add_groups(x.db, [(f"off{i}", ob.AT, ob.AT, True, False) for i in range(prev, n)])
                        for i in range(prev, n):
                            el.g.refresh_group(x.db, f"off{i}")
                        x.db.execute("DELETE FROM df_dirty")
                prev = n
                with x.db.atomic_command(write=False):
                    el.audit(x.db)
                ok, _ = co.compare(x, f"lanes/{n}", cache)
                assert ok
                old = cache["first"]["next_cursor"]
                assert x.calendar.pager.codec.decode(old)["authorization_valid_until_utc"] == ob.T
                assert cache["first"]["entries"] != cache["next"]["entries"]
                if stats:
                    # Reprepare stress only. Not an online maintenance policy.
                    def refresh():
                        with closing(sqlite3.connect(x.path)) as admin:
                            admin.execute("ANALYZE")

                    p, b, _ = co.sample(x, f"lanes/{n}/reload", cursor=old, race=refresh)
                    assert p == cache["next"]
                    work.validate(x, b, p, cache["truth"])
                    print("STATS", inspect())
                    assert co.compare(x, f"lanes/{n}/stat", cache)[0]
            # A *real* status change races release. Unlike counterfactual
            # additions above, this advances the actual access epoch.
            if not stats:

                def flip(active):
                    with f.request(el.Change("extra2", status=active), 16):
                        x.ok(writer.upsert(x, "extra2", "active" if active else "inactive", "flip-" + str(active)))
                    assert f.last.mutations == 2
                    with x.db.atomic_command(write=False):
                        el.audit(x.db)

                co.sample(x, "lanes/group-race", race=lambda: flip(False), expect="access_changed")
                co.sample(x, "lanes/group-stale", cursor=old, expect="access_changed")
                reduced = {}
                assert co.compare(x, "lanes/removed", reduced)[0]
                assert "extra2" not in reduced["truth"][0]["groups"]
                flip(True)
                co.sample(x, "lanes/restored-stale", cursor=old, expect="access_changed")
                regained = {}
                assert co.compare(x, "lanes/restored", regained)[0]
                assert regained["truth"] == cache["truth"] and regained["epoch"] == cache["epoch"] + 2
                old = regained["first"]["next_cursor"]
            x.clock = ob.T
            co.sample(x, "lanes/deadline", cursor=old, expect="access_changed")
            page, b, _ = co.sample(x, "lanes/fresh", limit=100)
            co.base.check(x, b, page, work.truth(x), continuation=False)
            assert {r[0] for r in b.passes[0]["rights"]["grants"]} == {"edit", "redundant", "future", "tied"}


def run(mode):
    assert __debug__
    if mode == "eligibility":
        co.base.admission()
        print("Original filtered join (unchanged writer)")
        co.skew(co.reference())
        print("Precomputed lanes")
        with el.layout():
            ref = co.reference()
            read(ref, False)
            if not co.base.wal.engine("linked").stat4:
                read(ref, True)
    elif mode == "incremental":
        import eligibility_writer

        with el.layout():
            eligibility_writer.run(co.reference())
    else:
        raise ValueError(mode)
