"""V4 operator-only use grants on disposable ledgers, with legacy command isolation."""

import json
import unittest
from contextlib import closing
from importlib import resources
from pathlib import Path
from unittest.mock import patch

from spine import IMPLEMENTED_CONTRACT_VERSIONS, timezones
from spine.commands import CommandContext
from spine.commands.subject_timezone_access import can_use
from spine.commands.subject_timezones import ManagementAccess, update
from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json
from spine.ledger import connect, initialize_schema
from spine.ledger.migrate import verify_schema
from spine.web import provisioning
from spine.web import timezone_provisioning as v4
from spine.web.errors import WebError
from tests.test_subject_timezone_management import FIXTURES, HOME, body

ROOT = Path(__file__).resolve().parents[1]
WIRE = json.loads((ROOT / "tests/fixtures/subject_timezones/wire.json").read_text())
ADMIN = ManagementAccess("operator-subject", trusted_operator=True)
AT = "2026-12-01T00:00:00Z"
OPERATOR = {
    "operation": "create",
    "subject_id": ADMIN.actor_subject_id,
    "display_name": "Operator",
    "activation_basis": "trusted_local_approval",
}


class TimezoneProvisioningTests(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(closing(connect()))
        initialize_schema(self.db)
        for subject in ("operator-subject", "subject_lynn", "subject_caleb"):
            self.db.execute("INSERT INTO subjects VALUES (?,'person',?,'active',?,?)", (subject, subject, AT, AT))
        self.db.commit()
        self.request = {**WIRE["grant_plan"]["body"], "expected_access_epoch": "0", "operators": [OPERATOR]}
        self.grant = self.request["grants"][0]

    def proposed(self, **fields):
        return v4.plan(self.db, {**self.request, **fields}, access=ADMIN)

    def mutation(self, plan, cid="grant-use"):
        return {
            **WIRE["apply"]["body"],
            "command_id": cid,
            "expected_access_epoch": plan["normalized_plan"]["expected_access_epoch"],
            "plan": plan,
        }

    def test_operator_creation_epoch_replay_revoke_and_noop(self):
        writes = self.db.total_changes
        proposed = self.proposed()
        self.assertEqual(self.db.total_changes, writes)
        self.assertTrue(proposed["can_apply"])
        self.assertIsNone(proposed["access_state_before"])
        self.assertEqual(
            [(r["kind"], r["id"]) for r in proposed["references"]],
            [("subject", "operator-subject"), ("subject", "subject_caleb"), ("subject", "subject_lynn")],
        )
        self.assertEqual(
            proposed["plan_hash"],
            hash_canonical_json({k: proposed[k] for k in ("contract_version", "normalized_plan", "references", "access_state_before")}),
        )
        request = self.mutation(proposed)
        result = v4.apply(self.db, request, access=ADMIN)
        self.assertEqual(result["access_epoch"], "1")
        self.assertEqual(result["contract_version"], v4.CONTRACT)
        self.assertIsNone(self.db.execute("SELECT 1 FROM subject_timezone_revisions").fetchone())
        grant_id = result["results"][1]["row_ids"][0]
        revoke = {**WIRE["revoke"]["body"]["grants"][0], "grant_id": grant_id}
        stale = self.proposed(grants=[revoke], expected_access_epoch="1", operators=[])
        # Revocation must not depend on continued eligibility of the resource or delegate.
        self.db.execute("UPDATE subjects SET status='inactive' WHERE subject_id='subject_caleb'")
        self.db.execute("UPDATE subjects SET subject_kind='agent' WHERE subject_id='subject_lynn'")
        self.db.commit()
        with self.assertRaisesRegex(WebError, "access_changed"):
            v4.apply(self.db, self.mutation(stale, "revoke"), access=ADMIN)
        before = provisioning.epoch(self.db)
        proposal = self.proposed(grants=[revoke], expected_access_epoch=str(before), operators=[])
        self.assertEqual([(r["kind"], r["id"]) for r in proposal["references"]], [("grant", grant_id)])
        revoked = v4.apply(self.db, self.mutation(proposal, "revoke"), access=ADMIN)
        self.assertEqual(revoked["access_epoch"], str(before + 1))
        self.assertEqual(revoked["results"][0]["effect"], "revoked")
        self.assertEqual(v4.apply(self.db, request, access=ADMIN), {**result, "replayed": True})
        again = self.proposed(grants=[{**revoke, "expected_revision": "2"}], expected_access_epoch=str(before + 1), operators=[])
        retained = v4.apply(self.db, self.mutation(again, "noop"), access=ADMIN)
        self.assertEqual(retained["access_epoch"], revoked["access_epoch"])
        self.assertFalse(retained["changed"])
        history = self.db.execute(
            """SELECT revision,status,operation,command_receipt_id FROM access_grant_revisions
               LEFT JOIN access_grant_operations USING(grant_id,revision) ORDER BY revision"""
        )
        self.assertEqual(
            list(map(tuple, history)),
            [
                (1, "active", "subject_timezone.use", result["command_receipt_id"]),
                (2, "revoked", None, revoked["command_receipt_id"]),
            ],
        )
        self.assertEqual(self.db.execute("SELECT count(*) FROM access_audit_log").fetchone()[0], 3)
        verify_schema(self.db)

    def test_preference_changes_do_not_invalidate_subject_references_or_grant_authority(self):
        proposed = self.proposed()
        subject = self.grant["resource_id"]
        access = ManagementAccess(subject)
        with patch.object(timezones, "TZPATH", (str(FIXTURES),)):
            update(self.db, body("home", 0, HOME, subject, access), access=access)
        self.assertEqual(self.proposed(), proposed)
        self.assertTrue(v4.apply(self.db, self.mutation(proposed), access=ADMIN)["changed"])

    def test_use_window_current_eligibility_and_revocation_are_independent_of_management(self):
        target = self.grant["resource_id"]
        delegate = ManagementAccess("subject_caleb")
        end = "2026-12-02T00:00:00Z"
        self.assertFalse(can_use(self.db, delegate, target, AT))
        proposed = self.proposed(grants=[{**self.grant, "ends_at_utc": end}])
        granted = v4.apply(self.db, self.mutation(proposed), access=ADMIN)
        with self.db.atomic_command(write=False):
            self.assertFalse(can_use(self.db, delegate, target, "2026-11-30T23:59:59Z"))
            self.assertTrue(can_use(self.db, delegate, target, AT))
            self.assertTrue(can_use(self.db, delegate, target, "2026-12-01T23:59:59Z"))
            self.assertFalse(can_use(self.db, delegate, target, end))
            self.assertFalse(can_use(self.db, delegate, ADMIN.actor_subject_id, AT))
            self.assertTrue(can_use(self.db, ADMIN, target, end))
            self.assertTrue(can_use(self.db, ManagementAccess(target), target, end))
            with self.assertRaisesRegex(SpineValidationError, "access_denied"):
                delegate.check(self.db, target)
        for subject, change, allowed in (
            (target, "status='inactive'", False),
            (target, "subject_kind='agent'", False),
            ("subject_caleb", "status='inactive'", False),
            ("subject_caleb", "subject_kind='agent'", True),
        ):
            with self.subTest(subject=subject, change=change):
                self.db.execute(f"UPDATE subjects SET {change} WHERE subject_id=?", (subject,))
                self.assertEqual(can_use(self.db, delegate, target, AT), allowed)
                self.db.rollback()
        revoke = {**WIRE["revoke"]["body"]["grants"][0], "grant_id": granted["results"][1]["row_ids"][0]}
        proposal = self.proposed(grants=[revoke], expected_access_epoch="1", operators=[])
        v4.apply(self.db, self.mutation(proposal, "revoke"), access=ADMIN)
        self.assertFalse(can_use(self.db, delegate, target, AT))

    def test_receipt_failure_rolls_back_access_and_grant_history(self):
        request = self.mutation(self.proposed())
        before = list(self.db.iterdump())
        with (
            patch.object(provisioning, "insert_command_receipt", side_effect=RuntimeError("receipt failure")),
            self.assertRaisesRegex(RuntimeError, "receipt failure"),
        ):
            v4.apply(self.db, request, access=ADMIN)
        self.assertEqual(list(self.db.iterdump()), before)
        self.assertTrue(v4.apply(self.db, request, access=ADMIN)["changed"])

    def test_conflicts_and_apply_recheck_before_any_changes(self):
        request = self.mutation(self.proposed())
        for where, change in (
            ("subject_lynn", "subject_kind='agent'"),
            ("subject_lynn", "status='inactive'"),
            ("subject_caleb", "status='inactive'"),
            ("subject_caleb", "display_name='Changed'"),
        ):
            with self.subTest(change=change, subject=where):
                self.db.execute(f"UPDATE subjects SET {change} WHERE subject_id=?", (where,))
                self.db.commit()
                if "display_name" not in change:
                    self.assertEqual(self.proposed()["conflicts"], [{"code": "invalid_state", "operation_path": "/grants/0"}])
                with self.assertRaisesRegex(WebError, "domain_conflict"):
                    v4.apply(self.db, request, access=ADMIN)
                self.db.execute("UPDATE subjects SET subject_kind='person',status='active',display_name=subject_id")
                self.db.commit()
        self.assertEqual(self.proposed(grants=[self.grant, self.grant])["conflicts"][0]["code"], "duplicate_target")
        self.assertEqual(self.proposed(grants=[{**self.grant, "ends_at_utc": AT}])["conflicts"][0]["code"], "invalid_grant")
        self.assertEqual(self.proposed(grants=[{**self.grant, "resource_id": "absent"}])["conflicts"][0]["code"], "missing_reference")
        self.assertEqual(self.proposed(operators=[])["conflicts"][0]["code"], "eligible_operator_required")
        self.assertEqual(provisioning.epoch(self.db), 0)
        self.assertIsNone(self.db.execute("SELECT 1 FROM command_receipts").fetchone())

    def test_strict_grant_branch_and_operator_admission_including_replay(self):
        for patch_fields in (
            {"operations": ["subject_timezone.manage"]},
            {"operations": ["subject_timezone.use", "item.read"]},
            {"resource_owner_revision": "2"},
            {"grantee": {"owner_kind": "subject_group", "owner_group_id": "group"}},
            {"starts_at_utc": "2026-11-31T12:00:00Z"},
            {"resource_id": "subject_lynn\n"},
        ):
            with self.subTest(patch_fields=patch_fields), self.assertRaisesRegex(WebError, "invalid_request"):
                self.proposed(grants=[{**self.grant, **patch_fields}])
        request = self.mutation(self.proposed())
        with self.assertRaisesRegex(WebError, "identity_unavailable"):
            v4.apply(self.db, {**request, "actor_subject_id": "subject_lynn"}, access=ADMIN)
        v4.apply(self.db, request, access=ADMIN)
        for access in (ManagementAccess("subject_lynn"), ManagementAccess("subject_caleb"), ManagementAccess(ADMIN.actor_subject_id)):
            with self.assertRaisesRegex(WebError, "identity_unavailable"):
                v4.plan(self.db, self.request, access=access)
            with self.assertRaisesRegex(WebError, "identity_unavailable"):
                v4.apply(self.db, request, access=access)
        self.db.execute("UPDATE subjects SET status='inactive' WHERE subject_id=?", (ADMIN.actor_subject_id,))
        self.db.commit()
        with self.assertRaisesRegex(WebError, "identity_unavailable"):
            v4.apply(self.db, request, access=ADMIN)

    def test_v4_requires_operator_admission_and_rejects_legacy_grant_backdoor(self):
        self.assertIn(v4.CONTRACT, IMPLEMENTED_CONTRACT_VERSIONS)
        context = CommandContext(ledger=self.db, transport_metadata={"adapter": "cli"})
        request = self.mutation(self.proposed())
        for command, candidate in (("web_access.plan", self.request), ("web_access.apply", request)):
            self.assertFalse(provisioning.handle(command, candidate, context)["ok"])
        v3 = {**self.request, "contract_version": "spine.trusted-web-provisioning.v3"}
        self.assertFalse(provisioning.handle("web_access.plan", v3, context)["ok"])
        result = v4.apply(self.db, request, access=ADMIN)
        grant_id = result["results"][1]["row_ids"][0]
        revoke = {**WIRE["revoke"]["body"]["grants"][0], "grant_id": grant_id}
        legacy = provisioning.handle("web_access.plan", {**v3, "grants": [revoke], "operators": [], "expected_access_epoch": "1"}, context)
        self.assertFalse(legacy["can_apply"])
        self.assertEqual(legacy["conflicts"][0]["code"], "missing_reference")
        self.assertFalse(legacy["references"])

    def test_pinned_offline_schema_package_and_integrity_failure(self):
        for name in v4._PINS:
            file = name + ".schema.json"
            source = ROOT / "contracts/schemas/subject-timezones" / file
            package = resources.files("spine.contracts").joinpath("subject-timezone-" + file)
            self.assertEqual(package.read_bytes(), source.read_bytes())
        v4._documents.cache_clear()
        self.addCleanup(v4._documents.cache_clear)
        with patch.object(v4, "_read", return_value=b"{}"), self.assertRaisesRegex(WebError, "admission_unavailable"):
            self.proposed()
