"""SPINE-112: independent offline recovery discriminator on a disposable WAL.

Run under cost_read_ready.extended() and the writer trial's G_CHECK.
Never admit, modify or repair a real ledger. Not a request cost sample.
"""

from unittest import TestCase

import cost_boundary as b
from cost_recovery_ready import canonical
from durable_fence import Fault, ready


def current_item_operations(db):
    """§3.4 permission-enforcement-and-web-admission, not posting eligibility.

    Only active item heads. Revocations need not carry forward operations;
    catalog and timezone grants have their own vocabularies.
    """
    assert db.in_transaction
    if db.execute("""SELECT 1 FROM access_grants g
        WHERE g.status='active' AND g.resource_kind='item' AND (
          NOT EXISTS (SELECT 1 FROM access_grant_operations o
              WHERE (o.grant_id,o.revision)=(g.grant_id,g.current_revision) AND o.operation='item.read')
          OR EXISTS (SELECT 1 FROM access_grant_operations o
              WHERE (o.grant_id,o.revision)=(g.grant_id,g.current_revision) AND o.operation NOT IN ('item.read','item.edit'))
        ) LIMIT 1""").fetchone():
        raise Fault("invalid current item grant operations")


def snapshot(db):
    assert ready(db)
    return b.facts(db), tuple(map(tuple, db.execute("SELECT * FROM access_grant_operations ORDER BY 1,2,3")))


def run():
    with b.el.layout():
        ref = b.co.reference()
        assert len(ref[0]) == 709
        with b.env(ref, 10) as t:
            db = t.db
            with db.atomic_command(write=False):
                current_item_operations(db)
                b.el.audit(db)
            before = snapshot(t.r)
            for case in ("missing", "edit-only", "mixed", "valid-shape"):
                reason = "rollback valid-shaped edit" if case == "valid-shape" else "invalid current item grant operations"
                with TestCase().assertRaisesRegex(Fault, f"^{reason}$"), t.h.maintenance(), db.atomic_command():
                    # Corruption injection only. The online barrier still records debt.
                    if case in ("missing", "edit-only"):
                        assert db.execute("DELETE FROM access_grant_operations WHERE grant_id='fan0000' AND revision=1").rowcount == 1
                    if case != "missing":
                        op = "catalog.read" if case == "mixed" else "item.edit"
                        db.execute("INSERT INTO access_grant_operations VALUES('fan0000',1,?)", (op,))
                    assert not ready(db)
                    if case != "valid-shape":
                        assert not b.rm.check(db)
                        assert db.execute("DELETE FROM ob_slot WHERE ref='fan0000' AND kind='subject_group'").rowcount > 0
                    # Same ID in independent membership and grant namespaces.
                    assert db.execute("SELECT count(*) FROM ob_slot WHERE ref='fan0000' AND kind='member'").fetchone()[0] == 1
                    # The only outstanding FK is intentional deferred publication debt.
                    assert [(row[0], row[2]) for row in db.execute("PRAGMA foreign_key_check")] == [("df_dirty", "df_never")]
                    assert b.rm.check(db)
                    canonical(db)
                    assert snapshot(t.r) == before
                    if case == "valid-shape":
                        # A legal operation set is not proof of authorized history.
                        current_item_operations(db)
                        raise Fault("rollback valid-shaped edit")
                    current_item_operations(db)
                assert not db.in_transaction and snapshot(t.r) == snapshot(db) == before
            print("RECOVERY grant + absent postings: slot and roster checks missed missing/edit-only/mixed, operation check refused all 3")
            print("RECOVERY read to read+edit: legal shape, same postings; need lineage/custody. All 4 dirty, peer unchanged, rollback OK")
