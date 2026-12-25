"""SPINE-112: separate a D-02 proof change from hidden volume, on disposable UTC points only.

Run from the root with PYTHONPATH=src:.:tests .venv/bin/python -B <this file>.
The calendar codec, proof comparator, admission and collision policy are unchanged.
No clock sleeps or production paths. No private proof or bearer token on stdout.
"""

import csv
import sys
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

import option_b as b

from spine.web import provisioning
from spine.web.read_pages import ReadPager

RESTART = "2026-09-09T23:59:01Z"
EARLY = "2026-09-09T23:59:30Z"


def page(x, tag, *, people=True, size=1, token=None, denied=False, race=None):
    """Observe the unchanged witness inputs, including both phases on successful requests."""
    events, rows = [], []
    meter = b.w.measurement.Meter
    witness = meter.witness

    def observe(budget, kind, *facts):
        events.append((kind, deepcopy(facts)))
        return witness(budget, kind, *facts)

    # Keep links requested in BOTH variants. The harness's "basic" branch
    # also tells its exhaustive reference not to evaluate directory labels.
    with (
        patch.dict(b.w.MODES, basic=["linked_items"]),
        patch.object(meter, "witness", observe),
        patch.object(b, "WRITER", SimpleNamespace(writerow=rows.append)),
    ):
        result, cost = b.read(
            x,
            tag,
            size,
            mode="both" if people else "basic",
            token=token,
            expected="access_changed" if denied else "ok",
            race=race,
        )
    transitions = [facts[-1] for kind, facts in events if kind == "directory"]
    if result:
        assert len(transitions) == (2 if people else 0)
        if people:
            assert transitions[0] == transitions[1]
    csv.writer(sys.stdout, lineterminator="\n").writerow(
        [*rows[0], b.epoch(x), int(people), "/".join("+".join(t) or "empty" for t in transitions) or "-"]
    )
    return result, events, cost


def chain(x, tag, *, people=True, deadline=b.T):
    first, facts, _ = page(x, tag, people=people)
    token = first["next_cursor"]
    decoded = x.calendar.pager.codec.decode(token)
    assert decoded["issued_at_utc"] == x.clock
    assert decoded["authorization_valid_until_utc"] == deadline
    assert int(decoded["access_epoch"]) == b.epoch(x)
    second, _, _ = page(x, tag + "-next", token=token, people=people)
    assert [first["entries"][0]["item_id"], second["entries"][0]["item_id"]] == x.ids[:2]
    return first, second, facts


def fixed_epoch():
    # Deliberately suppress the epoch bump in this counterfactual only.
    with b.fixture(40, visible=True) as x:
        with b.tx(x.db):
            b.batch(x.db, [("first", x.extra[0], b.SELF, b.T, None, "read")])
        b.w.old.analyze(x)
        before = b.epoch(x)
        pager = x.calendar.pager
        store = pager.pager
        first, nxt, original = chain(x, "fixed")
        links, links_next, links_proof = chain(x, "links", people=False)
        saved = deepcopy(store._proofs)

        def inject():
            with b.tx(x.db):
                b.add_groups(x.db, [("pending", b.LATER, b.AT, True, True)])

        # A first-page release race with a changed private witness cannot
        # mint a proof, even with no previous proof for this page size.
        _, events, _ = page(x, "fixed-race", size=2, denied=True, race=inject)
        assert [f[-1] for k, f in events if k == "directory"] == [[], [b.LATER]]
        b.w.old.analyze(x)
        page(x, "fixed-old", token=first["next_cursor"], denied=True)
        page(x, "fixed-collision", denied=True)
        assert store._proofs == saved
        assert chain(x, "links-after", people=False) == (links, links_next, links_proof)

        # Counterfactual worlds: identical clock, ledger, family fields
        # and calendar signing key. Each store must mint its own proof.
        fresh = ReadPager(store.config, store.contracts)
        with patch.object(pager, "pager", fresh):
            new, new_next, revised = chain(x, "separate")
            assert (new, new_next) == (first, nxt)
            assert len(original) == len(revised)
            differences = [(a, z) for a, z in zip(original, revised, strict=True) if a != z]
            assert len(differences) == 2
            for (k, a), (j, z) in differences:
                assert k == j == "directory" and a[:-1] == z[:-1] and a[-1] == [] and z[-1] == [b.LATER]
            assert len(fresh._proofs) == 1
            (key,) = fresh._proofs
            assert fresh._proofs[key][0].evidence != saved[key][0].evidence
            assert fresh._proofs[key][1] == saved[key][1] == b.T

            with b.tx(x.db):
                b.add_groups(x.db, [(f"p{i}", b.LATER, b.AT, True, True) for i in range(1000)])
            b.w.old.analyze(x)
            assert page(x, "many-carry", token=new["next_cursor"])[0] == new_next
            assert chain(x, "many") == (new, new_next, revised)
        assert store._proofs == saved and b.epoch(x) == before
        page(x, "still-conflicting", token=first["next_cursor"], denied=True)
        x.clock = RESTART
        restarted, _, _ = chain(x, "restart")
        assert restarted["entries"] == first["entries"] and restarted["next_cursor"] != first["next_cursor"]
        page(x, "old-after-restart", token=first["next_cursor"], denied=True)
        x.clock = b.T
        for people, r in ((True, restarted), (False, links)):
            page(x, "grant-expired-chain" if people else "links-expired-chain", people=people, token=r["next_cursor"], denied=True)
        full, _, cost = page(x, "grant-visible", size=100)
        assert {e["item_id"] for e in full["entries"]} == set(x.ids + [x.extra[0]])
        assert cost.transition == b.LATER and b.epoch(x) == before
        assert not x.db.execute("PRAGMA foreign_key_check").fetchall()


def provision(x, *memberships):
    # Exercise the real test-ledger web_access.apply transaction and epoch.
    # Add only the experimental posting refresh at its membership write.
    apply_operation = provisioning._apply_operation
    before = b.epoch(x)

    def apply_with_posting(db, kind, *args):
        result = apply_operation(db, kind, *args)
        assert db is x.db and kind == "memberships" and db.in_transaction
        b.ib.refresh(db, result["row_ids"], False)
        return result

    with patch.object(provisioning, "_apply_operation", apply_with_posting):
        r = x.provision(memberships=list(memberships))
    assert r["changed"] and b.epoch(x) == before + 1 == int(r["access_epoch"])


def label(result):
    value = result["entries"][0]["sections"]["people"]["value"]
    assert value["responsibility_state"] == "assigned"
    return value["projection"]["subjects"][0]["label"]


def provisioned():
    with b.fixture(8, visible=True) as x:
        with b.tx(x.db):
            b.batch(x.db, [("first", x.extra[0], b.SELF, b.T, None, "read")])
            x.db.execute("INSERT INTO subject_groups VALUES('future','Future','active',?,?)", (b.AT, b.AT))
        first, _, _ = chain(x, "epoch")
        links, _, _ = chain(x, "epoch-links", people=False)
        provision(
            x,
            dict(operation="create", group_id="future", subject_id="owner", role="member", starts_at_utc=b.LATER),
            dict(operation="create", group_id="future", subject_id="other", role="owner", starts_at_utc=b.AT),
        )
        page(x, "epoch-old", token=first["next_cursor"], denied=True)
        page(x, "epoch-old-links", people=False, token=links["next_cursor"], denied=True)
        new, _, _ = chain(x, "epoch-restart")
        assert first["entries"] == new["entries"] and first["next_cursor"] != new["next_cursor"]
        assert label(new)["availability"] == "available"

        # End the only current label path, then admit a later rejoin.
        # A target-only start changes D-02 before the next item grant.
        mid = x.db.execute("SELECT membership_id FROM subject_memberships WHERE group_id='group' AND subject_id='other'").fetchone()[0]
        provision(x, dict(operation="revoke", membership_id=mid, expected_revision="1", ends_at_utc=b.BEFORE))
        page(x, "label-revoked", token=new["next_cursor"], denied=True)
        provision(x, dict(operation="create", group_id="group", subject_id="other", role="member", starts_at_utc=EARLY))
        fixed = b.epoch(x)
        withheld, _, _ = chain(x, "label-withheld", deadline=EARLY)
        plain, plain_next, _ = chain(x, "label-plain", people=False)
        assert label(withheld) == {"availability": "not_disclosed"}
        page(x, "label-race", denied=True, race=lambda: setattr(x, "clock", EARLY))
        page(x, "label-stale", token=withheld["next_cursor"], denied=True)
        assert page(x, "plain-current", people=False, token=plain["next_cursor"])[0] == plain_next
        revealed, _, _ = chain(x, "label-visible")
        assert label(revealed) == label(first) and b.epoch(x) == fixed
        assert not x.db.execute("PRAGMA foreign_key_check").fetchall()


def run():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    csv.writer(sys.stdout, lineterminator="\n").writerow(
        [
            "case",
            "roots",
            "limit",
            "outcome",
            "proofs",
            "core_total",
            "optional_total",
            "deadline",
            *b.FIELDS,
            "epoch_after",
            "people",
            "directory_transitions",
        ]
    )
    fixed_epoch()
    provisioned()


if __name__ == "__main__":
    run()
