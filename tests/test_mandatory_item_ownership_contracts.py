"""Source-only successor. No handler calls, ledgers, time or authority."""

import hashlib
import unittest
from copy import deepcopy
from urllib.parse import urljoin

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from spine import IMPLEMENTED_CONTRACT_VERSIONS
from spine.core.hashing import command_derived_id
from spine.core.hashing import hash_canonical_json as digest
from tests.test_application_calendar_v2_contracts import FORMATS, ROOT, read

SPEC = read("contracts/mandatory-item-ownership.v1.json")
PINS = read("contracts/mandatory-item-ownership-pins.v1.json")["sha256"]
DOCS = {f: read(f) for f in PINS if f.endswith(".schema.json")}
GRAPH = Registry().with_resources((v["$id"], Resource.from_contents(v)) for v in DOCS.values())
FIX = {k: read(v) for k, v in SPEC["fixtures"].items()}
AUTH = FIX["authoring"]


def references(value):
    if isinstance(value, dict):
        if "$ref" in value:
            yield value["$ref"]
        for sub in value.values():
            yield from references(sub)
    if isinstance(value, list):
        for sub in value:
            yield from references(sub)


def row(command, key, role, path):
    return command_derived_id(prefix=role, command=command, command_id=key, row_role=role, request_path=path)


class TestOwnership(unittest.TestCase):
    def validate(self, name, body, ok=True):
        validator = Draft202012Validator(DOCS[SPEC["schemas"][name]], registry=GRAPH, format_checker=FORMATS)
        if ok:
            validator.validate(body)
        else:
            self.assertFalse(validator.is_valid(body), body)

    def test_graph_and_pins(self):
        self.assertNotIn(SPEC["contract_version"], IMPLEMENTED_CONTRACT_VERSIONS)
        for f, sha in PINS.items():
            self.assertEqual(hashlib.sha256((ROOT / f).read_bytes()).hexdigest(), sha, f)
        self.assertEqual(set(PINS), {*DOCS, *SPEC["fixtures"].values(), "contracts/mandatory-item-ownership.v1.json"})
        for schema in DOCS.values():
            Draft202012Validator.check_schema(schema)
            for ref in references(schema):
                GRAPH.resolver().lookup(urljoin(schema["$id"], ref))

    def test_closed_routes(self):
        self.assertEqual(
            {v["command"] for v in AUTH.values()}, set(SPEC["admission"]["local_writes"] + SPEC["admission"]["local_previews"])
        )
        for case, wire in AUTH.items():
            with self.subTest(case=case):
                self.validate("authoring", wire)
                self.validate("authoring", wire["request"], False)
                self.validate("authoring", {**wire, "extra": True}, False)
                for key in wire:
                    self.validate("authoring", {k: v for k, v in wire.items() if k != key}, False)
                for scope in (
                    None,
                    {},
                    {"owner_kind": "system"},
                    {**wire["create_owner_scope"], "owner_group_id": "x", "owner_subject_id": "y"},
                    {"owner_kind": "subject", "owner_subject_id": "x\n"},
                ):
                    self.validate("authoring", {**wire, "create_owner_scope": scope}, False)
                self.validate(
                    "authoring", {**wire, "request": {**wire["request"], "create_owner_scope": wire["create_owner_scope"]}}, False
                )
        for i in range(2, 7):
            self.assertEqual(AUTH[f"v{i}"]["request"]["contract_version"], f"spine.schedule-create.v{i}")
        self.validate("authoring", {**AUTH["task"], "command": "event.create"}, False)

    def test_preview_binding(self):
        for name, preview in FIX["previews"].items():
            self.validate("preview", preview)
            self.validate("preview", {k: v for k, v in preview.items() if k != "ok"}, False)
            self.assertEqual(preview["create_owner_scope"], AUTH[name]["create_owner_scope"])
            self.assertEqual(preview["command"], AUTH[name]["command"])
            if name == "build":
                proposed = preview["result"]["schedule_create_request"]
                self.assertEqual(proposed["command_id"], AUTH["build"]["request"]["command_id"])
            else:
                proposed = {**AUTH[name]["request"]["proposed_create"], "preview_guard": preview["result"]["preview_guard"]}
                self.assertEqual(proposed, AUTH["guarded"]["request"])
                self.assertEqual(preview["create_owner_scope"], AUTH["guarded"]["create_owner_scope"])
            self.validate("authoring", {**AUTH[name], "command": "schedule.create", "request": proposed})

    def test_exact_intent(self):
        v = FIX["intent"]
        wire = AUTH[v["case"]]
        cmd = wire["command"]
        task = wire["request"]

        def normalized(body):
            facts = {**body, "command": cmd, "action_timestamp_utc": body["created_at_utc"]}
            roles = facts.pop("subject_roles", [])
            keys = [(r["subject_id"], r["role"]) for r in roles]
            self.assertEqual(len(keys), len(set(keys)))
            if roles:
                facts["subject_roles"] = sorted(({"status": "active", **r} for r in roles), key=lambda r: (r["subject_id"], r["role"]))
            return facts

        self.assertEqual(v["domain"], normalized(task))
        self.assertEqual(v["domain"], normalized({**task, "subject_roles": []}))
        intent = v["intent"]
        rc = v["role_control"]
        for label in ("wire", "equivalent", "changed"):
            domain = normalized({**task, "subject_roles": rc[label]})
            owned = digest({**intent, "domain_intent_sha256": digest(domain)})
            self.assertEqual(domain == rc["domain"], label != "changed")
            self.assertEqual(owned == rc["intent_sha256"], label != "changed")
        self.validate("intent", intent)
        self.assertEqual(intent["domain_intent_sha256"], digest(v["domain"]))
        self.assertEqual(intent["create_owner_scope"], wire["create_owner_scope"])
        self.assertEqual(v["intent_sha256"], digest(intent))
        self.assertNotEqual(digest({**intent, "create_owner_scope": AUTH["event"]["create_owner_scope"]}), v["intent_sha256"])
        for role, path in [("item_access_owner", "/create_owner_scope"), ("command_receipt", "/")]:
            self.assertEqual(v[role + "_id"], row(cmd, task["command_id"], role, path))

    def check_bundle(self, v):
        plan, approval, receipt = (v[k] for k in ("plan", "approval", "receipt"))
        for part in (plan, approval, receipt):
            self.validate("cutover", part)
        items = [x["item_id"] for x in plan["assignments"]]
        self.assertEqual(items, sorted(set(items)))
        self.assertEqual(approval["inventory_sha256"], digest(plan))
        self.assertEqual(receipt["inventory_sha256"], digest(plan))
        self.assertEqual(receipt["approval_sha256"], digest(approval))
        self.assertEqual(str(len(items)), receipt["assigned"])
        cmd = SPEC["offline"]["command"]
        key = SPEC["offline"]["id_prefix"] + digest(plan)
        self.assertEqual(receipt["command_id"], key)
        self.assertEqual(receipt["command_receipt_id"], row(cmd, key, "command_receipt", "/"))
        self.assertEqual(
            v["owner_ids"], [row(cmd, key, "item_access_owner", f"/assignments/{i}/create_owner_scope") for i in range(len(items))]
        )
        pre = plan["access_state"]
        if pre is None:
            self.assertEqual(
                receipt["access_state"],
                dict(
                    singleton_id="1",
                    ledger_id=plan["ledger_instance_id"],
                    mode="trusted_local",
                    realm_id=None,
                    identity_mode=None,
                    access_epoch="1",
                    recovery_epoch="1",
                ),
            )
        else:
            self.assertEqual(receipt["access_state"], {**pre, "access_epoch": str(int(pre["access_epoch"]) + 1)})

    def test_exact_cutover(self):
        for case in ("configured", "bootstrap"):
            self.check_bundle(FIX["cutover"][case])
        self.assertEqual(FIX["cutover"]["empty"], dict(unowned=[], plan=None, receipt=None, approval=None, epoch_delta="0"))
        v = FIX["cutover"]["configured"]
        plan = v["plan"]
        self.validate("cutover", {**plan, "assignments": []}, False)
        historical = deepcopy(plan)
        historical["assignments"][1]["item_id"] += "\n"
        self.validate("cutover", historical)
        self.assertNotEqual(digest(historical), digest(plan))
        for modify in (
            lambda x: x["plan"].update(ledger_instance_id="ledger_instance_" + "4" * 64),
            lambda x: x["plan"]["assignments"][0].update(current_version="9"),
            lambda x: x["plan"]["assignments"][0].update(item_id="private_task"),
            lambda x: x["plan"]["assignments"].reverse(),
            lambda x: x["plan"]["assignments"].pop(),
            lambda x: x["plan"]["access_state"].update(recovery_epoch="7"),
            lambda x: x["receipt"]["access_state"].update(access_epoch="20"),
            lambda x: x["approval"].update(approved_by_subject_id="other"),
        ):
            altered = deepcopy(v)
            modify(altered)
            with self.assertRaises(AssertionError):
                self.check_bundle(altered)

    def test_provisioning_and_refusal_witnesses(self):
        guards = FIX["guards"]
        errors = {e["case_id"]: e for e in guards["errors"]}
        for case in ("legacy_to_owned", "owned_to_legacy", "changed_owner_retry"):
            self.assertEqual((errors[case]["code"], errors[case]["field"]), ("semantic_conflict", "command_id"))
        self.assertEqual(errors["new_unwrapped"]["code"], "missing_required_field")
        self.assertEqual({e["command"] for e in guards["outer_failures"]}, {"schedule.create", "subject_timezone.resolve"})
        for failure in guards["outer_failures"]:
            self.assertEqual(
                failure,
                dict(
                    ok=False,
                    command=failure["command"],
                    error=dict(code="missing_required_field", field="create_owner_scope", message="Missing create_owner_scope."),
                ),
            )
        for err in guards["errors"]:
            self.assertFalse(err["persist"])
            self.assertEqual(err["exit"], {"semantic_conflict": "6", "referenced_row_not_found": "4"}.get(err["code"], "2"))
        for w in guards["roster"]:
            before, net, after = (int(w[k]) for k in ("before", "net", "after"))
            self.assertEqual(before + net, after)
            if before > 100:
                expect = "offline_review"
            elif after > 100:
                expect = "reject_capacity"
            elif w["operation"] in {"add", "pending_add", "role_change", "end", "revoke", "swap", "owner_handoff"}:
                expect = "incremental"
            else:
                expect = "maintenance"
            self.assertEqual(w["decision"], expect)
