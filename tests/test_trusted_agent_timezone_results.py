"""Join private creation evidence to the safe replies, without Spine or a ledger."""

import unittest

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from tests.test_trusted_agent_timezone_contracts import FIXTURES, SCHEMAS, digest, load, semantic


def row_id(request, role, path, prefix=None):
    preimage = {
        "derivation_version": "spine.command-id.v1",
        "command": "schedule.create",
        "command_id": request["command_id"],
        "row_role": role,
        "request_path": path,
    }
    return (prefix or role) + "_" + digest(preimage)


def reminder_ids(request, item_id):
    """The direct ten-minute reminder uses the schedule.create per-policy token."""
    (reminder,) = request["notification_plan"]["custom_additions"]
    versions = {
        "canonical_json_version": "spine.canonical-json.v1",
        "contract_version": "spine.notification-schedule.contract.v1",
        "normalization_version": "spine.notification-schedule.normalization.v1",
    }
    token = request["command_id"] + ":" + reminder["policy_key"]
    intent = {"item_id": item_id, "intent_created_item_version": "1", "intent_created_by_command_id": token}
    target = {"anchor_role": "task_due", "application_scope": "item"}
    schedule_hash = digest(
        {
            **versions,
            "derivation_version": "spine.normalized-notification-schedule-hash.v1",
            "target": target,
            "schedule": reminder["schedule"],
            "late_handling": reminder["late_handling"],
        }
    )

    def identity(kind, fields):
        return (
            "notification_"
            + kind
            + "_"
            + digest(
                {
                    **versions,
                    "derivation_version": f"spine.notification-{kind}-id.v1",
                    **fields,
                }
            )
        )

    schedule = {
        "item_id": item_id,
        "item_version": "1",
        "notification_intent_id": identity("intent", intent),
        "normalized_notification_schedule_hash": schedule_hash,
    }
    route = request["delivery"]
    policy = {
        **intent,
        **schedule,
        "notification_schedule_id": identity("schedule", schedule),
        "recipient_kind": route["recipient_kind"],
        "recipient_group_id": route["recipient_group_id"],
        "channel": route["channel"],
        "delivery_target_id": route["target"]["delivery_target_id"],
        "target": target,
        "status": "active",
        "created_at_utc": request["created_at_utc"],
        "created_by_command_id": token,
    }
    return {
        "notification_intent_id": schedule["notification_intent_id"],
        "notification_schedule_id": policy["notification_schedule_id"],
        "notification_policy_id": identity("policy", policy),
        "normalized_notification_schedule_hash": schedule_hash,
    }


class PrivateTimezoneResults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schemas = [load(p) for p in SCHEMAS.rglob("*.schema.json")]
        cls.registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in schemas if "$id" in s and "$schema" in s)
        cls.wire = load(FIXTURES / "wire.json")
        cls.results = load(FIXTURES / "private-results.json")
        cls.safe = load(FIXTURES / "responses.json")

    def validator(self, name):
        return Draft202012Validator(load(SCHEMAS / (name + ".schema.json")), registry=self.registry, format_checker=FormatChecker())

    def test_creation_joins(self):
        for prefix, result_name in (("", "confirmed_result"), ("immediate_", "immediate_result")):
            with self.subTest(result=result_name):
                result = self.results[result_name]
                dispatch = self.wire[prefix + "create"]
                proposal = self.wire[prefix + "preview"]["request"]["proposed_create"]
                link = self.results["immediate_link"] if prefix else self.wire["link"]
                evidence = self.results["immediate_evidence"] if prefix else self.wire["evidence"]
                claims = self.results["immediate_claims"] if prefix else load(FIXTURES / "claims.json")
                self.validator("subject-timezones/schedule-create-response.v6").validate(result)
                self.validator("trusted-agent-timezones/attribution.v1").validate(link)
                self.validator("subject-timezones/resolution-evidence.v1").validate(evidence)
                self.assertNotIn("dry_run", result)
                self.assertEqual(result["effect"], "schedule_created")
                self.assertEqual(result["command_id"], proposal["command_id"])
                self.assertEqual(result["item_id"], row_id(proposal, "item", "/item"))
                self.assertEqual(result["audit_id"], row_id(proposal, "audit", "/audit"))
                self.assertEqual(result["title"], proposal["item"]["title"])
                self.assertEqual(result["created_at_utc"], proposal["created_at_utc"])
                self.assertEqual(result["current_version"], "1")
                receipt = row_id(proposal, "command_receipt", "/")
                self.assertEqual(result["command_receipt_id"], receipt)
                self.assertEqual(
                    result["receipt"],
                    {
                        "receipt_contract": "spine.schedule-create-receipt.v6",
                        "command_receipt_id": receipt,
                        "effect": "schedule_created",
                        "semantic_facts_hash": digest(semantic(proposal)),
                        "created_at_utc": proposal["created_at_utc"],
                    },
                )
                self.assertEqual(link["initiator"], dispatch["initiator"])
                self.assertEqual(link["confirmation"], dispatch["confirmation"])
                for key in ("actor_subject_id", "executor_subject_id"):
                    self.assertEqual(link[key], proposal["actor_subject_id"])
                self.assertEqual(link["command_id"], result["command_id"])
                self.assertEqual(link["command_receipt_id"], receipt)
                self.assertEqual(link["semantic_facts_hash"], result["receipt"]["semantic_facts_hash"])
                self.assertEqual(evidence["command_id"], result["command_id"])
                self.assertEqual(evidence["item_id"], result["item_id"])
                self.assertEqual(evidence["item_version"], result["current_version"])
                self.assertEqual(evidence["requested_basis"], proposal["scheduled_time"])
                self.assertEqual(evidence["reference_conversion"], self.wire["reference_conversion"] if prefix else None)
                self.assertEqual(evidence["resolved"], self.wire["private_answer"]["resolved"])
                self.assertEqual(evidence["preference_revision"], "2")
                self.assertEqual(evidence["selected_source"], {"kind": "period", "period_id": "trip-1"})
                self.assertEqual(
                    result["scheduled_time"],
                    {
                        "anchor_id": row_id(proposal, "due_anchor", "/scheduled_time", "anchor"),
                        "time_basis": "local_instant",
                        "resolution_kind": "unambiguous",
                        **evidence["resolved"],
                    },
                )
                self.assertEqual(claims["agent_link_receipt_id"], receipt)
                observations = {"origin": link["initiator"]["origin"]}
                if prefix:
                    self.assertIsNone(link["confirmation"])
                else:
                    observations["confirmation"] = link["confirmation"]["observation"]
                self.assertEqual(
                    claims["messages"],
                    [
                        {
                            "role": role,
                            "command_receipt_id": receipt,
                            **{k: message[k] for k in ("integration_ref", "conversation_ref", "message_ref")},
                        }
                        for role, message in observations.items()
                    ],
                )
                self.assertEqual(
                    claims["owner"],
                    {
                        "owner_kind": "subject_group",
                        "owner_group_id": link["initiator"]["binding"]["owner_group_id"],
                        "creator_entitlement_subject_id": None,
                    },
                )

    def test_assigned_task_and_authoring_only(self):
        for prefix, result_name in (("", "confirmed_result"), ("immediate_", "immediate_result")):
            with self.subTest(result=result_name):
                dispatch = self.wire[prefix + "create"]
                request = dispatch["request"]
                result = self.results[result_name]
                self.assertEqual(result["item_type"], "task")
                self.assertEqual(request["people"]["assignees"], ["subject_lynn"])
                self.assertEqual(
                    result["people"],
                    [
                        {
                            "item_subject_role_id": row_id(request, "item_subject_role", "/people/assignees/0"),
                            "subject_id": "subject_lynn",
                            "role": "assignee",
                            "status": "active",
                        }
                    ],
                )
                route = request["delivery"]
                binding = dispatch["initiator"]["binding"]
                self.assertEqual(route["recipient_group_id"], binding["owner_group_id"])
                self.assertEqual(
                    result["delivery"],
                    {
                        "recipient_kind": "subject_group",
                        "recipient_group_id": route["recipient_group_id"],
                        "channel": binding["channel"],
                        "resolution_source": "explicit",
                        "delivery_target_id": route["target"]["delivery_target_id"],
                        "adapter_name": "openclaw",
                        "target_ref": binding["conversation_ref"],
                        "delivery_state": "not_attempted_by_command",
                    },
                )
                (direct,) = request["notification_plan"]["custom_additions"]
                self.assertEqual(
                    direct["schedule"],
                    {"kind": "once", "at": {"kind": "target_offset", "offset_basis": "elapsed", "offset_seconds": "-600"}},
                )
                self.assertEqual(direct["late_handling"], {"kind": "skip"})
                self.assertIsNone(result["notification_profile"])
                self.assertIsNone(result["archetype"])
                self.assertEqual(
                    result["policies"],
                    [
                        {
                            **reminder_ids(request, result["item_id"]),
                            "policy_key": direct["policy_key"],
                            "status": "active",
                            "presentation": {"kind": "ordinary"},
                            "presentation_hash": digest(
                                {
                                    "canonical_json_version": "spine.canonical-json.v1",
                                    "derivation_version": "spine.notification-policy-presentation-hash.v1",
                                    "presentation": {"kind": "ordinary"},
                                }
                            ),
                        }
                    ],
                )
                self.assertEqual(request["materialization"], {"mode": "none"})
                self.assertEqual(
                    result["materialization"],
                    {
                        "mode": "none",
                        "state": "not_requested",
                        "opportunity_count": "0",
                        "work_instance_count": "0",
                        "opportunity_work": [],
                        "work_instance_ids": [],
                    },
                )
                self.assertEqual(
                    result["phases"],
                    {
                        "item": "created",
                        "policies": "authored",
                        "provenance": "not_applicable",
                        "opportunities": "not_requested",
                        "work": "not_requested",
                        "delivery": "not_attempted",
                    },
                )

    def test_private_results_never_cross_release_boundary(self):
        release = self.validator("trusted-agent-timezones/safe-response.v1")
        for raw in self.results.values():
            self.assertFalse(release.is_valid(raw))
        for name in ("confirmed_result", "immediate_result"):
            result = self.results[name]
            for outcome in ("created", "replayed"):
                with self.subTest(result=name, outcome=outcome):
                    projected = {
                        "response_contract": "spine.trusted-agent-timezone-response.v1",
                        "ok": True,
                        "outcome": outcome,
                        "time_basis": "requested_subject_local",
                        "item_type": result["item_type"],
                        "local_date": result["scheduled_time"]["local_date"],
                        "local_time": result["scheduled_time"]["local_time"],
                    }
                    self.assertEqual(projected, self.safe[outcome])
                    release.validate(projected)
                    for key in ("receipt", "delivery", "scheduled_time", "people", "policies"):
                        self.assertFalse(release.is_valid({**projected, key: result[key]}))
