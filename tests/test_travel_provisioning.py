"""SPINE-114 private operator provisioning, exercised only on disposable ledgers."""

import unittest
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from importlib import resources
from pathlib import Path
from unittest.mock import patch

from spine import IMPLEMENTED_CONTRACT_VERSIONS
from spine.commands import CommandContext, handle
from spine.commands.subject_timezones import ManagementAccess
from spine.ledger import connect
from spine.ledger.receipts import get_command_receipt
from spine.ledger.trusted_agent_travel_storage import MANAGE, verify_private_storage
from spine.web import provisioning
from spine.web import timezone_provisioning as v4
from spine.web import travel_provisioning as v5
from spine.web.errors import WebError
from tests.test_subject_timezone_provisioning import WIRE
from tests.travel_operator import ADMIN, NOW, VECTORS, operator, operator_db
from tests.travel_storage_rehearsal import fresh_db, rows

LATER = "2027-01-02T10:00:00Z"
GRANT_ID = VECTORS["applied"]["results"][0]["row_ids"][0]


def mutation(plan, name, at=NOW):
    return {
        **VECTORS["apply"],
        "command_id": name,
        "action_timestamp_utc": at,
        "plan": plan,
        "expected_access_epoch": plan["normalized_plan"]["expected_access_epoch"],
    }


class TravelOperatorTests(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(closing(operator_db()))
        self.at = NOW
        self.local = operator(self.db, now=lambda: self.at)
        self.create = deepcopy(VECTORS["plan"])
        self.grant = self.create["grants"][0]

    def plan(self, **fields):
        return self.local.plan({**self.create, **fields})

    def conflict(self, expected, **fields):
        before = self.db.total_changes
        plan = self.plan(**fields)
        self.assertFalse(plan["can_apply"])
        self.assertIn({"code": expected, "operation_path": "/grants/0"}, plan["conflicts"])
        self.assertEqual(self.db.total_changes, before)
        return plan

    def test_exact_frozen_plan_commit_audit_replay_revoke_noop(self):
        changes = self.db.total_changes
        self.assertEqual(self.plan(), VECTORS["planned"])
        self.assertEqual(self.db.total_changes, changes)
        self.assertEqual(self.local.apply(VECTORS["apply"]), VECTORS["applied"])
        receipt = get_command_receipt(self.db, "grant-travel")
        self.assertEqual(receipt["semantic_facts_hash"], VECTORS["apply_semantic_hash"])
        self.assertEqual(receipt["result_identity_facts"]["response"], VECTORS["applied"])
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM access_audit_log WHERE audit_id=? AND access_epoch=10", (VECTORS["applied"]["audit_id"],)
            ).fetchone()[0],
            1,
        )
        self.at = LATER
        plan = self.local.plan(VECTORS["revoke"])
        self.assertEqual([(r["kind"], r["id"], r["revision"]) for r in plan["references"]], [("grant", GRANT_ID, "1")])
        request = mutation(plan, "revoke", LATER)
        result = self.local.apply(request)
        self.assertEqual(result["access_epoch"], "11")
        self.assertEqual(
            result["results"], [{"operation_path": "/grants/0", "row_ids": [GRANT_ID], "effect": "revoked", "current_revision": "2"}]
        )
        before = rows(self.db)
        for original, response in ((request, result), (VECTORS["apply"], VECTORS["applied"])):
            self.assertEqual(self.local.apply(original), {**response, "replayed": True})
        self.assertEqual(rows(self.db), before)
        with self.assertRaisesRegex(WebError, "command_id_unavailable"):
            self.local.apply({**request, "command_id": "grant-travel"})
        rev = VECTORS["revoke"]["grants"][0]
        self.conflict("stale_reference", grants=[rev], expected_access_epoch="11")
        already = self.plan(expected_access_epoch="11", grants=[{**rev, "expected_revision": "2"}])
        noop = self.local.apply(mutation(already, "retain", LATER))
        self.assertEqual((noop["access_epoch"], noop["changed"], noop["results"][0]["effect"]), ("11", False, "retained"))
        seals = self.db.execute(
            """SELECT h.revision,h.status,o.operation,h.command_receipt_id FROM access_grant_revisions h
                        LEFT JOIN access_grant_operations o USING(grant_id,revision) WHERE h.grant_id=? ORDER BY h.revision""",
            (GRANT_ID,),
        )
        self.assertEqual(
            list(map(tuple, seals)),
            [(1, "active", MANAGE, receipt["command_receipt_id"]), (2, "revoked", None, result["command_receipt_id"])],
        )
        with self.db.atomic_command(write=False):
            verify_private_storage(self.db)

    def test_only_local_operator_matching_actor_ledger_and_private_schema(self):
        for bad in (
            None,
            replace(ADMIN, account_id="claimed"),
            replace(ADMIN, access=ManagementAccess("operator-subject")),
            replace(ADMIN, access=ManagementAccess("unknown", True)),
        ):
            with self.subTest(bad=bad), self.assertRaisesRegex(WebError, "identity_unavailable"):
                operator(self.db, admission=bad)
        with self.assertRaisesRegex(WebError, "admission_unavailable"):
            operator(self.db, admission=replace(ADMIN, ledger_id="unrelated"))
        with closing(fresh_db()) as old, self.assertRaisesRegex(WebError, "admission_unavailable"):
            operator(old)
        with closing(connect()) as unbound:
            self.db.backup(unbound)
            with self.assertRaisesRegex(WebError, "admission_unavailable"):
                operator(unbound)
        for mismatch in ({"ledger_id": "stale"}, {"realm_id": "other"}):
            with self.assertRaisesRegex(WebError, "admission_unavailable"):
                self.plan(**mismatch)
        with self.assertRaisesRegex(WebError, "identity_unavailable"):
            self.local.apply({**VECTORS["apply"], "actor_subject_id": "subject_caleb"})
        self.local.apply(VECTORS["apply"])
        with self.db:
            self.db.execute("UPDATE subjects SET status='inactive' WHERE subject_id='operator-subject'")
        with self.assertRaisesRegex(WebError, "identity_unavailable"):
            self.local.apply(VECTORS["apply"])
        self.db.execute("PRAGMA foreign_keys=OFF")
        with self.assertRaisesRegex(WebError, "admission_unavailable"):
            self.local.plan(VECTORS["revoke"])

    def test_eligibility_and_reference_pins_are_live_not_caller_controlled(self):
        self.conflict("missing_reference", grants=[{**self.grant, "resource_id": "absent"}])
        self.conflict("missing_reference", grants=[{**self.grant, "grantee": {"owner_kind": "subject", "owner_subject_id": "missing"}}])
        self.conflict("invalid_state", grants=[{**self.grant, "grantee": {"owner_kind": "subject", "owner_subject_id": "subject_lynn"}}])
        self.conflict("invalid_grant", grants=[{**self.grant, "ends_at_utc": NOW}])
        with self.assertRaisesRegex(WebError, "access_changed"):
            self.plan(expected_access_epoch="8")
        with self.assertRaisesRegex(WebError, "capacity_exceeded"):
            self.plan(
                grants=[self.grant] * 100,
                memberships=[{"operation": "set", "membership_id": "owner", "expected_revision": "1", "role": "owner"}],
            )
        self.at = "2026-11-29T23:59:59Z"
        self.conflict("invalid_state")
        self.at = "2026-11-30T00:00:00Z"
        self.assertEqual(self.plan(), VECTORS["planned"])
        for sql in (
            "UPDATE subjects SET subject_kind='person' WHERE subject_id='subject_anchor'",
            "UPDATE subjects SET status='inactive' WHERE subject_id='subject_anchor'",
            "UPDATE subject_groups SET status='inactive'",
            "DELETE FROM adopted_access_groups",
            "UPDATE subject_memberships SET current_revision=2 WHERE membership_id='membership_anchor'",
            "INSERT INTO subject_memberships VALUES "
            "('second','group_family','subject_anchor','member','active','2026-11-01T00:00:00Z',NULL,1)",
            "UPDATE ledger_access_state SET mode='trusted_local',identity_mode=NULL,realm_id=NULL",
        ):
            with self.subTest(sql=sql), closing(operator_db()) as db:
                local = operator(db)
                with db:
                    db.execute(sql)
                planned = local.plan({**self.create, "expected_access_epoch": str(provisioning.epoch(db))})
                self.assertIn({"code": "invalid_state", "operation_path": "/grants/0"}, planned["conflicts"])
                self.assertFalse(planned["can_apply"])

    def test_reject_same_agent_membership_operations_allow_unrelated_mixed_bundle(self):
        change = {"operation": "set", "membership_id": "membership_anchor", "expected_revision": "1", "role": "admin"}
        self.conflict("invalid_state", memberships=[change])
        self.conflict(
            "invalid_state",
            memberships=[
                {"operation": "create", "subject_id": "subject_anchor", "group_id": "group_family", "role": "member", "starts_at_utc": NOW}
            ],
        )
        use = WIRE["grant_plan"]["body"]["grants"][0]
        plan = self.plan(
            memberships=[{**change, "membership_id": "membership_lynn", "expected_revision": "2", "role": "member"}],
            grants=[use, self.grant],
        )
        self.assertTrue(plan["can_apply"], plan["conflicts"])
        result = self.local.apply(mutation(plan, "both"))
        self.assertEqual(result["access_epoch"], "10")
        self.assertEqual(len(result["results"]), 3)
        self.assertCountEqual(
            [row[0] for row in self.db.execute("SELECT operation FROM access_grant_operations")], [MANAGE, "subject_timezone.use"]
        )
        revoke = [
            {"operation": "revoke", "grant_id": row[0], "expected_revision": "1"}
            for row in self.db.execute("SELECT grant_id FROM access_grants")
        ]
        revoked = self.local.apply(mutation(self.plan(expected_access_epoch="10", grants=revoke), "both-revoke"))
        self.assertEqual([r["effect"] for r in revoked["results"]], ["revoked", "revoked"])
        self.assertEqual(revoked["access_epoch"], "11")
        with self.db.atomic_command(write=False):
            verify_private_storage(self.db)

    def test_active_admin_is_not_an_ordinary_agent_member(self):
        promote = {"operation": "set", "membership_id": "membership_anchor", "expected_revision": "1", "role": "admin"}
        plan = self.plan(grants=[], memberships=[promote])
        self.assertTrue(plan["can_apply"])
        changed = self.local.apply(mutation(plan, "promote"))
        self.conflict("invalid_state", expected_access_epoch=changed["access_epoch"])

    def test_revocation_remains_available_after_expiry_membership_loss_and_deactivation(self):
        self.grant["ends_at_utc"] = LATER
        create = mutation(self.plan(), "expiring-grant")
        grant = self.local.apply(create)
        grant_id = grant["results"][0]["row_ids"][0]
        self.at = LATER
        leave = {"operation": "revoke", "membership_id": "membership_anchor", "expected_revision": "1", "ends_at_utc": LATER}
        self.local.apply(mutation(self.plan(expected_access_epoch="10", grants=[], memberships=[leave]), "left", LATER))
        with self.db:
            self.db.execute("UPDATE subjects SET status='inactive' WHERE subject_id='subject_anchor'")
            self.db.execute("UPDATE subject_groups SET status='inactive'")
        epoch = str(provisioning.epoch(self.db))
        revoke = {"operation": "revoke", "grant_id": grant_id, "expected_revision": "1"}
        plan = self.plan(grants=[revoke], expected_access_epoch=epoch)
        self.assertTrue(plan["can_apply"])
        self.assertEqual([r["id"] for r in plan["references"]], [grant_id])
        result = self.local.apply(mutation(plan, "revoked-after-exit", LATER))
        self.assertEqual(result["results"][0]["effect"], "revoked")
        self.assertEqual(self.local.apply(create), {**grant, "replayed": True})
        self.assertEqual(self.db.execute("SELECT status FROM access_grants").fetchone()[0], "revoked")

    def test_reference_drift_before_apply_or_in_result_rolls_back_whole_batch(self):
        sqls = (
            "UPDATE subjects SET display_name='Changed' WHERE subject_id='subject_anchor'",
            "UPDATE subject_groups SET display_name='Renamed'",
            "DELETE FROM adopted_access_groups",
            "UPDATE subject_memberships SET role='admin' WHERE membership_id='membership_anchor'",
            "UPDATE ledger_access_state SET recovery_epoch=2",
        )
        for sql in sqls:
            with self.subTest(stage="before", sql=sql), closing(operator_db()) as db:
                local = operator(db)
                plan = local.plan(self.create)
                with db:
                    db.execute(sql)
                before = rows(db)
                with self.assertRaisesRegex(WebError, "domain_conflict|access_changed"):
                    local.apply(mutation(plan, "stale"))
                self.assertEqual(rows(db), before)
            with self.subTest(stage="after receipt", sql=sql):
                baseline = rows(self.db)

                def change(stage, sql=sql):
                    if stage == "receipt":
                        self.assertTrue(self.db._command_write)
                        self.db.execute(sql)

                with patch.object(self.local, "fault", change), self.assertRaisesRegex(WebError, "domain_conflict|access_changed"):
                    self.local.apply(VECTORS["apply"])
                self.assertEqual(rows(self.db), baseline)
        self.assertEqual(self.local.apply(VECTORS["apply"]), VECTORS["applied"])

    def test_faults_after_epoch_operations_audit_and_receipt_roll_back_both_directions(self):
        for command in (VECTORS["apply"], None):
            if command is None:
                command = mutation(self.local.plan(VECTORS["revoke"]), "revoke")
            before = rows(self.db)
            for point in ("state", "operations", "audit", "receipt"):

                def fail(stage, point=point):
                    if stage == point:
                        raise RuntimeError("injected")

                with self.subTest(point=point, command=command["command_id"]):
                    with patch.object(self.local, "fault", fail), self.assertRaisesRegex(RuntimeError, "injected"):
                        self.local.apply(command)
                    self.assertFalse(self.db.in_transaction)
                    self.assertEqual(rows(self.db), before)
            self.assertTrue(self.local.apply(command)["changed"])
        self.assertEqual(provisioning.epoch(self.db), 11)

    def test_no_downgrade_or_legacy_revoke_and_no_public_v5(self):
        self.assertNotIn(v5.CONTRACT, IMPLEMENTED_CONTRACT_VERSIONS)
        context = CommandContext(ledger=self.db, subject_timezone_admission=ADMIN, transport_metadata={"adapter": "cli"})
        for command, request in (("web_access.plan", self.create), ("web_access.apply", VECTORS["apply"])):
            self.assertFalse(handle(command, request, context)["ok"])
        self.assertEqual(provisioning.epoch(self.db), 9)
        for version in range(1, 5):
            with self.subTest(version=version), self.assertRaisesRegex(WebError, "invalid_request"):
                self.plan(contract_version=f"spine.trusted-web-provisioning.v{version}")
        for alter in (
            {"operations": ["subject_timezone.use"]},
            {"grantee": {"owner_kind": "subject_group", "owner_group_id": "group_family"}},
            {"resource_owner_revision": "2"},
            {"binding_id": "ref_chat"},
            {"resource_id": "group_family\n"},
        ):
            with self.subTest(alter=alter), self.assertRaisesRegex(WebError, "invalid_request"):
                self.plan(grants=[{**self.grant, **alter}])
        for plan in (
            {**VECTORS["planned"], "contract_version": v4.CONTRACT},
            {**VECTORS["planned"], "normalized_plan": {**VECTORS["planned"]["normalized_plan"], "contract_version": v4.CONTRACT}},
        ):
            with self.assertRaisesRegex(WebError, "invalid_request"):
                self.local.apply({**VECTORS["apply"], "plan": plan})
        self.assertEqual(self.local.apply(VECTORS["apply"]), VECTORS["applied"])
        before = rows(self.db)
        for version in range(1, 5):
            request = {**VECTORS["revoke"], "contract_version": f"spine.trusted-web-provisioning.v{version}"}
            if version < 3:
                realm = request.pop("realm_id")
                result = provisioning.plan(self.db, request, realm=realm)
                self.assertFalse(result["references"])
                self.assertEqual(result["conflicts"], [{"operation_path": "/grants/0", "code": "missing_reference"}])
            else:
                self.assertFalse(handle("web_access.plan", request, context)["ok"])
        self.assertEqual(rows(self.db), before)

    def test_pins_match_source_and_damaged_packages_are_denied(self):
        root = Path(__file__).resolve().parents[1] / "contracts/schemas/trusted-agent-travel-periods"
        for key in v5._PINS:
            name = key + ".schema.json"
            raw = resources.files("spine.contracts").joinpath("trusted-agent-travel-" + name).read_bytes()
            self.assertEqual(raw, (root / name).read_bytes())
        self.assertFalse(any("provisioning-plan-request.v5" in key for key in v4._documents()))
        v5._documents.cache_clear()
        self.addCleanup(v5._documents.cache_clear)
        with patch.dict(v5._PINS, {"provisioning-plan-request.v5": "0" * 64}), self.assertRaisesRegex(WebError, "admission_unavailable"):
            operator(self.db)
