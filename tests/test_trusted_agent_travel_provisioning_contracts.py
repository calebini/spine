"""SPINE-114 private operator provisioning v5. Source vectors only; no Spine imports."""

import hashlib
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "contracts/schemas"
FIXTURES = ROOT / "tests/fixtures"
V5 = "spine.trusted-web-provisioning.v5"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class TravelProvisioningContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        docs = [load(p) for p in SCHEMAS.rglob("*.schema.json")]
        cls.registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in docs if "$id" in s and "$schema" in s)
        cls.case = load(FIXTURES / "trusted_agent_travel_periods/provisioning.json")

    def validator(self, name, *, version=5):
        folder = "trusted-agent-travel-periods" if version == 5 else "subject-timezones"
        schema = load(SCHEMAS / folder / f"provisioning-{name}.v{version}.schema.json")
        Draft202012Validator.check_schema(schema)
        return Draft202012Validator(schema, registry=self.registry, format_checker=FormatChecker())

    def test_operator_envelopes_and_frozen_v4(self):
        old = load(FIXTURES / "subject_timezones/wire.json")
        for key, name in [
            ("plan", "plan-request"),
            ("planned", "plan-response"),
            ("apply", "apply-request"),
            ("applied", "apply-response"),
            ("revoke", "plan-request"),
        ]:
            with self.subTest(key=key):
                validator = self.validator(name)
                validator.validate(self.case[key])
                prior = old["grant_plan" if key == "plan" else key]["body"]
                self.assertFalse(validator.is_valid(prior))
                self.assertFalse(self.validator(name, version=4).is_valid(self.case[key]))
        request = self.case["plan"]
        downgraded = {**request, "contract_version": "spine.trusted-web-provisioning.v4"}
        self.assertFalse(self.validator("plan-request", version=4).is_valid(downgraded))
        mixed = request["grants"] + old["grant_plan"]["body"]["grants"]
        self.validator("plan-request").validate({**request, "grants": mixed})
        mixed_version = {**self.case["apply"], "plan": old["planned"]["body"]}
        self.assertFalse(self.validator("apply-request").is_valid(mixed_version))

    def test_reject_wider_authority_at_each_boundary(self):
        validators = [self.validator(name) for name in ("plan-request", "plan-response", "apply-request")]
        for edit in [
            {"operations": ["subject_timezone.use"]},
            {"operations": ["subject_timezone.travel.manage", "subject_timezone.use"]},
            {"operations": ["subject_timezone.update"]},
            {"resource_kind": "subject_timezone_preferences"},
            {"resource_owner_revision": "2"},
            {"grantee": {"owner_kind": "subject_group", "owner_group_id": "group_family"}},
            {"grantee": {"owner_kind": "subject", "owner_subject_id": " "}},
            {"resource_id": "group_family\n"},
            {"target_subject_id": "subject_lynn"},
            {"binding_id": "chat_1"},
        ]:
            with self.subTest(edit=edit):
                grant = {**self.case["plan"]["grants"][0], **edit}
                planned = self.case["planned"]
                altered = {**planned, "normalized_plan": {**planned["normalized_plan"], "grants": [grant]}}
                self.assertFalse(validators[0].is_valid({**self.case["plan"], "grants": [grant]}))
                self.assertFalse(validators[1].is_valid(altered))
                self.assertFalse(validators[2].is_valid({**self.case["apply"], "plan": altered}))

    def test_bind_agent_group_membership_epoch_and_hash(self):
        rows = self.case["reference_rows"]
        grant = self.case["plan"]["grants"][0]
        self.assertEqual(grant["operations"], ["subject_timezone.travel.manage"])
        self.assertEqual(grant["resource_kind"], "subject_group_travel_periods")
        self.assertEqual(rows["subject"]["subject_kind"], "agent")
        self.assertEqual(rows["membership"]["role"], "member")
        self.assertTrue(all(row["status"] == "active" for row in rows.values()))
        self.assertEqual(rows["membership"]["subject_id"], grant["grantee"]["owner_subject_id"])
        self.assertEqual(rows["membership"]["group_id"], grant["resource_id"])
        plan = self.case["planned"]
        ids = {"subject": "subject_id", "subject_group": "group_id", "membership": "membership_id"}
        refs = [
            {"kind": kind, "id": rows[kind][ids[kind]], "revision": rows[kind].get("current_revision"), "state_hash": digest(rows[kind])}
            for kind in sorted(ids)
        ]
        self.assertEqual(plan["references"], refs)
        self.assertEqual(rows["subject"]["subject_id"], rows["membership"]["subject_id"])
        self.assertEqual(rows["subject_group"]["group_id"], rows["membership"]["group_id"])
        normalized = {**self.case["plan"], "operators": [], "memberships": [], "item_adoptions": [], "route_approvals": []}
        self.assertEqual(plan["normalized_plan"], normalized)
        state = plan["access_state_before"]
        for key in ("ledger_id", "realm_id"):
            self.assertEqual(state[key], normalized[key])
        self.assertEqual(state["access_epoch"], normalized["expected_access_epoch"])
        bootstrap = load(ROOT / "contracts/local-ownership-bootstrap.v1.json")
        self.assertEqual(plan["plan_hash"], digest({k: plan[k] for k in bootstrap["plan_hash_fields"]}))
        apply = self.case["apply"]
        self.assertEqual(apply["plan"], plan)
        self.assertEqual(apply["expected_access_epoch"], normalized["expected_access_epoch"])
        joined = {**apply, "realm_id": state["realm_id"], "normalized_plan": normalized, "plan_hash": plan["plan_hash"]}
        self.assertEqual(digest({k: joined[k] for k in bootstrap["apply_semantic_hash_fields"]}), self.case["apply_semantic_hash"])

    def test_grant_lineage_and_revoke_only_by_revision(self):
        apply, result = self.case["apply"], self.case["applied"]

        def row_id(role, path):
            facts = {
                "derivation_version": "spine.command-id.v1",
                "command": "web_access.apply",
                "command_id": apply["command_id"],
                "row_role": role,
                "request_path": path,
            }
            return role + "_" + digest(facts)

        self.assertEqual(result["contract_version"], V5)
        self.assertEqual(result["command_id"], apply["command_id"])
        self.assertEqual(result["plan_hash"], apply["plan"]["plan_hash"])
        self.assertEqual(int(result["access_epoch"]), int(apply["expected_access_epoch"]) + 1)
        self.assertEqual(result["audit_id"], row_id("access_audit", "/audit"))
        self.assertEqual(result["command_receipt_id"], row_id("command_receipt", "/"))
        grant_id = row_id("access_grant", "/grants/0")
        operation = {"operation_path": "/grants/0", "effect": "created", "row_ids": [grant_id], "current_revision": "1"}
        self.assertEqual(result["results"], [operation])
        self.assertEqual(self.case["revoke"]["expected_access_epoch"], result["access_epoch"])
        self.assertEqual(self.case["revoke"]["grants"], [{"operation": "revoke", "grant_id": grant_id, "expected_revision": "1"}])
