"""Ledger checks for the isolated agent lane, with no web account for the agent."""

import json
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from spine import timezones
from spine.commands import CommandContext, handle
from spine.commands import trusted_agent_timezone_access as access
from spine.commands.people_runtime import PeopleBudget
from spine.commands.subject_timezone_schedule import persist_schedule
from spine.commands.subject_timezones import update
from spine.commands.trusted_agent_timezone_package import PRIVATE_WRITER
from spine.core import rendering_definitions as codec
from spine.core.errors import SpineValidationError
from spine.ledger import connect, initialize_schema
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.task_completion_migration import install_restoration_candidate
from spine.ledger.trusted_agent_timezone_migration import install_agent_timezone_candidate
from spine.services.subject_timezone_resolution import resolve_basis
from spine.web import provisioning
from spine.web import timezone_provisioning as v4
from spine.web.errors import WebError
from tests.facet_storage_support import DEFINITION
from tests.test_subject_timezone_management import FIXTURES, HOME, body
from tests.test_subject_timezone_provisioning import ADMIN, AT, OPERATOR, WIRE
from tests.test_subject_timezone_resolution import LYNN

NOW = "2027-01-11T15:00:00Z"
END = "2027-01-11T15:00:01Z"


def provision_agent_access(db, command, **fields):
    epoch = str(provisioning.epoch(db))
    proposal = {k: v for k, v in WIRE["grant_plan"]["body"].items() if k != "grants"}
    plan = v4.plan(db, {**proposal, **fields, "expected_access_epoch": epoch}, access=ADMIN)
    if not plan["can_apply"]:
        raise AssertionError(plan["conflicts"])
    request = {**WIRE["apply"]["body"], "command_id": command, "expected_access_epoch": epoch, "plan": plan}
    return v4.apply(db, request, access=ADMIN)["results"]


def seed_agent(db, *, grant_end=None):
    """Provision the wire example with no privileges for the claimed requester."""
    with db:
        for name in (ADMIN.actor_subject_id, "subject_caleb", "subject_lynn", "subject_anchor"):
            kind = "agent" if name == "subject_anchor" else "person"
            db.execute("INSERT INTO subjects VALUES (?,?,?,'active',?,?)", (name, kind, name, AT, AT))
        db.execute("INSERT INTO subject_groups VALUES ('group_family','Family','active',?,?)", (AT, AT))
    target = {
        "command_id": "create-route",
        "actor_subject_id": ADMIN.actor_subject_id,
        "updated_at_utc": AT,
        "owner_kind": "subject_group",
        "owner_group_id": "group_family",
        "delivery_target_id": "target_testroom",
        "channel": "whatsapp",
        "adapter_name": "openclaw",
        "target_ref": "ref_testroom",
    }
    response = handle("delivery_target.upsert", target, CommandContext(ledger=db))
    if not response["ok"]:
        raise AssertionError(response)
    provision_agent_access(
        db,
        "agent-setup",
        operators=[OPERATOR],
        memberships=[
            {"operation": "create", "group_id": "group_family", "subject_id": subject, "role": role, "starts_at_utc": AT}
            for subject, role in (("subject_lynn", "owner"), ("subject_anchor", "member"))
        ],
        grants=[
            {
                **WIRE["grant_plan"]["body"]["grants"][0],
                "grantee": {"owner_kind": "subject", "owner_subject_id": "subject_anchor"},
                "ends_at_utc": grant_end,
            }
        ],
        route_approvals=[
            {
                "operation": "set",
                "delivery_target_id": "target_testroom",
                "owner_group_id": "group_family",
                "expected_route_security_revision": "1",
                "expected_approval_revision": "0",
                "status": "approved",
            }
        ],
    )
    state = db.execute("SELECT * FROM ledger_access_state").fetchone()
    return {
        "ledger_instance_id": read_ledger_instance_id(db),
        "realm_id": state["realm_id"],
        "recovery_epoch": str(state["recovery_epoch"]),
    }


class AgentTimezoneAccessTests(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(closing(connect()))
        initialize_schema(self.db)
        wire = json.loads((Path(__file__).parent / "fixtures/trusted_agent_timezones/wire.json").read_text())["preview"]
        self.initiator = wire["initiator"]
        self.initiator["binding"].update(seed_agent(self.db, grant_end=END))
        self.proposal = wire["request"]["proposed_create"]
        self.budget = PeopleBudget()

    def authorize(self, at=NOW, **params):
        return access.authorize(self.db, self.initiator, self.proposal, self.budget, at, **params)

    def deny(self, *args, **kwargs):
        before = self.db.total_changes
        with self.assertRaises(SpineValidationError) as failure:
            if args:
                args[0](*args[1:], **kwargs)
            else:
                self.authorize(**kwargs)
        self.assertEqual(failure.exception.code, "access_denied")
        self.assertEqual(self.db.total_changes, before)

    def test_explicit_member_without_account_or_requester_rights(self):
        before = self.db.total_changes
        access.check_binding(self.db, self.initiator, NOW)
        admitted = self.authorize()
        self.assertEqual(admitted.subject, "subject_anchor")
        self.assertNotIn("account_id", admitted.identity)
        self.assertEqual(admitted.groups, {"group_family": "member"})
        self.assertIsNone(admitted.prospective["creator_entitlement_subject_id"])
        self.assertEqual(admitted.delivery_target["target_ref"], "ref_testroom")
        self.assertEqual(self.db.total_changes, before)
        self.proposal["actor_subject_id"] = "subject_caleb"
        self.deny()

    def test_binding_fences_actor_requester_and_membership(self):
        binding = self.initiator["binding"]
        for field in ("realm_id", "ledger_instance_id", "recovery_epoch", "owner_group_id", "mode", "identity_mode"):
            with self.subTest(field), patch.dict(binding, {field: "different"}):
                self.deny(access.check_binding, self.db, self.initiator, NOW)
        for change in (
            "UPDATE subjects SET status='inactive' WHERE subject_id='subject_caleb'",
            "UPDATE subjects SET subject_kind='person' WHERE subject_id='subject_anchor'",
            "UPDATE subjects SET status='inactive' WHERE subject_id='subject_anchor'",
            "UPDATE subject_groups SET status='inactive'",
            "UPDATE subject_memberships SET role='admin' WHERE subject_id='subject_anchor'",
            "UPDATE subject_memberships SET role='owner' WHERE subject_id='subject_anchor'",
            "UPDATE subject_memberships SET starts_at_utc='2028-01-01T00:00:00Z' WHERE subject_id='subject_anchor'",
        ):
            with self.subTest(change):
                self.db.execute(change)
                self.deny(access.check_binding, self.db, self.initiator, NOW)
                self.db.rollback()

    def test_use_is_specific_to_actor_target_and_clock(self):
        self.authorize()  # It is valid now, even though it ends before the scheduled task.
        self.deny(at=END)
        self.db.execute("UPDATE subjects SET status='inactive' WHERE subject_id='subject_lynn'")
        self.deny()
        self.db.rollback()
        with patch.dict(self.proposal["scheduled_time"], subject_id="subject_caleb"):
            self.deny()
        grant_id = self.db.execute("SELECT grant_id FROM access_grants").fetchone()[0]
        revoke = {**WIRE["revoke"]["body"]["grants"][0], "grant_id": grant_id}
        provision_agent_access(self.db, "revoke", grants=[revoke])
        provision_agent_access(self.db, "grant-requester", grants=WIRE["grant_plan"]["body"]["grants"])
        self.deny()

    def test_no_inferred_assignment_or_discovery_right(self):
        self.proposal["people"] = {"assignees": []}
        self.authorize()
        self.proposal["people"] = {"assignees": ["subject_caleb"]}
        self.deny()  # Claimed requester is not in this roster.
        self.proposal["people"] = {"assignees": ["subject_lynn"]}
        self.db.execute("UPDATE subject_memberships SET starts_at_utc='2028-01-01T00:00:00Z' WHERE subject_id='subject_lynn'")
        self.deny()
        self.proposal["people"] = {"assignees": []}
        self.authorize()  # A separate time subject need not be an assignee.

    def test_route_default_requires_single_current_approved_route(self):
        self.proposal["delivery"]["target"] = {"resolution": "context_default", "default_key": "room"}
        self.deny()
        self.deny(defaults={"room": ["target_testroom", "other"]})
        defaults = {"room": "target_testroom"}
        self.assertEqual(self.authorize(defaults=defaults).delivery_target["delivery_target_id"], "target_testroom")
        self.db.execute("UPDATE delivery_targets SET target_ref='moved-chat'")
        self.deny(defaults=defaults)  # Previous member approval cannot cover the new footprint.
        self.db.rollback()
        self.db.execute("DELETE FROM route_member_use_approvals")
        self.deny(defaults=defaults)

    def test_preview_must_admit_the_actual_reminders_and_references(self):
        plan = self.proposal["notification_plan"]
        with patch.dict(plan, custom_additions=[]):
            self.deny()
        with patch.dict(plan, rendering_applications=[{"source_kind": "custom_addition", "source_key": "not_in_plan",
                                                       "selection": {"kind": "ordinary"}}]):
            self.deny()
        with patch.dict(self.proposal["item"], primary_location={"mode": "reference", "location_id": "unavailable"}):
            self.deny()
        with patch.dict(plan, mode="explicit", notification_profile_id="unavailable"):
            self.deny()

    def select_rendering(self):
        scope = {"owner_kind": "subject_group", "owner_group_id": "group_family"}

        def local(command, **request):
            payload = {"command_id": command + "-fixture", "actor_subject_id": ADMIN.actor_subject_id, "action_timestamp_utc": AT}
            response = handle(command, {**payload, **request}, CommandContext(ledger=self.db))
            self.assertTrue(response["ok"], response)
            return response

        schema = local(
            "facet_schema.create", contract_version="spine.facet-schemas.v1", owner=scope, schema_key="flight", definition=DEFINITION
        )
        definition = local(
            "notification_rendering_definition.create",
            contract_version=codec.DEFINITIONS,
            owner=scope,
            definition_key="flight",
            revision={
                "display_name": "Flight", "description": None, "compatible_item_types": ["task"],
                "base_rendering_contract": "spine.notification-rendering.v1",
                "base_rendering_profile": "spine.notification-rendering.concise-en-ca.v1",
                "selections": [{
                    "selection_key": "flight", "facet_key": "flight", "facet_schema_revision_id": schema["facet_schema_revision_id"],
                    "field_key": "flight", "projection": "value", "label": "Flight",
                }],
            },
        )["record"]
        ref = {k: definition[k] for k in ("notification_rendering_definition_id", "notification_rendering_definition_revision_id")}
        disclosure = local(
            "notification_rendering_disclosure.provision",
            contract_version=codec.DISCLOSURES,
            scope={
                "item_owner": scope, "definition": ref, "approved_selection_keys": ["flight"],
                "use_scope": {"kind": "direct_policy"},
                "destination": {
                    "recipient": {"kind": "subject_group", "group_id": "group_family"},
                    "delivery_target_id": "target_testroom", "channel": "whatsapp", "adapter_name": "openclaw",
                    "destination_source": "delivery_target", "target_ref": "ref_testroom",
                },
                "permitted_location_ids": [],
            },
        )["record"]
        auth = {"resolution": "exact", "disclosure_authorization_id": disclosure["disclosure_authorization_id"]}
        self.proposal["notification_plan"]["rendering_applications"] = [{
            "source_kind": "custom_addition",
            "source_key": "ten_before",
            "selection": {"kind": "definition", "definition": ref, "effective_selection_keys": ["flight"], "authorization": auth},
        }]
        with patch.dict(auth, disclosure_authorization_id="unapproved"):
            self.deny()

    def test_prospective_owner_matches_persisted_owner_and_replay_does_not_need_use(self):
        class AbortPartialTest(Exception):
            pass

        self.enterContext(patch.object(timezones, "TZPATH", (str(FIXTURES),)))
        update(self.db, body("pref", 0, HOME, "subject_lynn", LYNN), access=LYNN)
        self.select_rendering()
        db, request = self.db, self.proposal
        install_restoration_candidate(db, applied_at_utc=AT)
        install_agent_timezone_candidate(db, applied_at_utc=AT)
        before = tuple(db.iterdump())
        epoch = provisioning.epoch(db)
        # Exercise the real composite but roll back before the outer adapter's
        # private evidence, source claims and commit fence would be required.
        with self.assertRaises(AbortPartialTest), db.atomic_command():
            p = self.authorize()
            answer = resolve_basis(db, request["scheduled_time"])
            result, receipt = persist_schedule(
                db, CommandContext(ledger=db, subject_timezone_admission=PRIVATE_WRITER), request, answer, NOW, self.budget,
                access.agent_rendering(db, request, p, self.budget, p.owner_scope), acting_subject=p.subject, owner_scope=p.owner_scope,
            )
            self.assertEqual(result["policies"][0]["presentation"]["kind"], "definition")
            args = db, self.initiator, request, p, self.budget, NOW, result
            current = access.recheck(*args)
            self.assertEqual(provisioning.epoch(db), epoch + 1)
            self.assertIsNone(current.item(result["item_id"])["creator_entitlement_subject_id"])
            with self.assertRaises(WebError):
                current.item(result["item_id"], edit=True)
            self.assertIsNone(db.execute("SELECT 1 FROM web_receipt_links").fetchone())
            self.deny(access.recheck, db, self.initiator, request, p, self.budget, END, result)
            retry = db, self.initiator, receipt, self.budget, END
            self.assertEqual(access.authorize_replay(*retry).subject, "subject_anchor")
            db.execute("UPDATE delivery_targets SET target_ref='changed'")
            self.deny(access.authorize_replay, *retry)
            raise AbortPartialTest
        self.assertEqual(tuple(db.iterdump()), before)
