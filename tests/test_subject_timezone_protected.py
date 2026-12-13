"""Trusted-local selected-account scheduling; tests do not expose an HTTP endpoint."""

import unittest
from contextlib import closing
from dataclasses import replace
from unittest.mock import patch

from spine import timezones
from spine.commands import CommandContext, handle
from spine.commands.subject_timezone_admission import Admission
from spine.commands.subject_timezone_keys import TimezoneKeys
from spine.commands.subject_timezones import update
from spine.ledger import connect, initialize_schema
from spine.ledger.identity import read_ledger_instance_id
from spine.web import provisioning
from spine.web import timezone_provisioning as v4
from spine.web.permissions import Permissions
from tests import test_schedule_create_command as schedules
from tests.facet_storage_support import all_rows
from tests.test_subject_timezone_management import FIXTURES, HOME, KEY, VERSION, body
from tests.test_subject_timezone_provisioning import ADMIN, AT, OPERATOR, WIRE
from tests.test_subject_timezone_resolution import CALEB, GRANT, GROUP, LYNN, MINE, basis

AUTHORIZED_AT = "2026-12-01T00:02:00Z"
EXPIRES_AT = "2026-12-01T00:03:00Z"


class ProtectedTimezoneTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(FIXTURES),)))
        self.enterContext(patch("spine.commands.subject_timezone_schedule.now_utc", return_value=AUTHORIZED_AT))
        self.db = self.enterContext(closing(connect()))
        initialize_schema(self.db)
        with self.db:
            for access in (ADMIN, CALEB, LYNN):
                name = access.actor_subject_id
                self.db.execute("INSERT INTO subjects VALUES (?,'person',?,'active',?,?)", (name, name, AT, AT))
            self.db.execute("INSERT INTO subject_groups VALUES ('crew','Crew','active',?,?)", (AT, AT))
        update(self.db, body("pref", 0, HOME, subject=LYNN.actor_subject_id, access=LYNN), access=LYNN)
        self.provision(
            "setup", operators=[{**OPERATOR, "subject_id": a.actor_subject_id, "display_name": a.actor_subject_id} for a in (CALEB, LYNN)]
        )
        self.accounts = dict(self.db.execute("SELECT subject_id,account_id FROM account_subject_bindings"))
        ledger = read_ledger_instance_id(self.db)
        self.actor = Admission(ledger, CALEB, self.accounts[CALEB.actor_subject_id], MINE, keys=TimezoneKeys("local", "1", ledger, KEY))
        self.route("personal-route", MINE)

    def provision(self, command, **fields):
        epoch = str(provisioning.epoch(self.db))
        proposal = {k: v for k, v in WIRE["grant_plan"]["body"].items() if k != "grants"}
        plan = v4.plan(self.db, {**proposal, **fields, "expected_access_epoch": epoch}, access=ADMIN)
        self.assertTrue(plan["can_apply"], plan["conflicts"])
        request = {**WIRE["apply"]["body"], "command_id": command, "expected_access_epoch": epoch, "plan": plan}
        return v4.apply(self.db, request, access=ADMIN)["results"]

    def route(self, key, owner):
        request = {
            "command_id": key,
            "actor_subject_id": CALEB.actor_subject_id,
            "updated_at_utc": AT,
            **owner,
            "delivery_target_id": key,
            "channel": "whatsapp",
            "adapter_name": "openclaw",
            "target_ref": key,
        }
        result = handle("delivery_target.upsert", request, CommandContext(ledger=self.db))
        self.assertTrue(result["ok"], result)

    def request(self, *, group=False):
        request = schedules.ScheduleCreateCommandTests.event_request(self, command_id="local-create")
        request.update(
            contract_version="spine.schedule-create.v6",
            actor_subject_id=CALEB.actor_subject_id,
            created_at_utc=AT,
            scheduled_time=basis(),
            materialization={"mode": "none"},
        )
        request["delivery"] = {
            **(
                {"recipient_kind": "subject_group", "recipient_group_id": "crew"}
                if group
                else {"recipient_kind": "subject", "recipient_subject_id": CALEB.actor_subject_id}
            ),
            "channel": "whatsapp",
            "target": {"resolution": "explicit", "delivery_target_id": "group-route" if group else "personal-route"},
        }
        return request

    def execute(self, request, *, actor=None, resolve=False, dry=False, error=None):
        command = "subject_timezone.resolve" if resolve else "schedule.create"
        request = {"contract_version": VERSION, "proposed_create": request} if resolve else request
        context = CommandContext(ledger=self.db, subject_timezone_admission=actor or self.actor, dry_run=dry)
        before = all_rows(self.db) if error or dry or resolve else None
        result = handle(command, request, context)
        self.assertEqual(result["ok"], error is None, result)
        if error:
            self.assertEqual(result["error"]["code"], error, result)
            self.assertNotIn("command_receipt_id", result)
            self.assertNotIn("resolved", result)
        if before is not None:
            self.assertEqual(all_rows(self.db), before)
        return result

    def test_timezone_use_does_not_assign_the_subject_or_grant_directory_or_route_access(self):
        req = self.request()
        self.execute(req, resolve=True, error="access_denied")
        self.execute(req, error="access_denied")
        self.provision("grant", grants=[GRANT])
        for request, actor in (
            (req, replace(self.actor, account_id=self.accounts[LYNN.actor_subject_id])),
            (req, replace(self.actor, create_owner=GROUP)),
            (req, replace(self.actor, create_owner=None)),
            ({**req, "people": {"participants": [LYNN.actor_subject_id]}}, self.actor),
            ({**req, "delivery": self.request(group=True)["delivery"]}, self.actor),
        ):
            for operation in ({"resolve": True}, {"dry": True}, {}):
                with self.subTest(actor=actor, operation=operation, request=request):
                    self.execute(request, actor=actor, error="access_denied", **operation)
        preview = self.execute(req, resolve=True)
        self.assertEqual(preview["resolved"]["utc_instant"], "2026-12-15T08:00:00Z")
        dry = self.execute(req, dry=True)
        self.assertTrue(dry["dry_run"])
        made = self.execute({**req, "preview_guard": preview["preview_guard"]})
        self.assertEqual(made["item_id"], dry["item_id"])
        self.assertEqual(made["people"], [])
        account = self.actor.account_id
        owner = Permissions(self.db, account, AT).item(made["item_id"])
        self.assertEqual(owner["owner_subject_id"], CALEB.actor_subject_id)
        link = self.db.execute("SELECT * FROM web_receipt_links WHERE command_id=?", (req["command_id"],)).fetchone()
        self.assertEqual(link["account_id"], account)
        self.assertEqual(link["subject_id"], CALEB.actor_subject_id)
        self.assertEqual(link["command_receipt_id"], made["command_receipt_id"])

    def test_preview_and_dry_run_do_not_reserve_timezone_permission(self):
        grant_id = self.provision("grant", grants=[GRANT])[0]["row_ids"][0]
        req = self.request()
        req["preview_guard"] = self.execute(req, resolve=True)["preview_guard"]
        self.assertTrue(self.execute(req, dry=True)["dry_run"])
        self.provision("revoke", grants=[{**WIRE["revoke"]["body"]["grants"][0], "grant_id": grant_id}])
        self.execute(req, error="access_denied")

    def test_expiry_at_release_withholds_preview_and_rolls_back_create(self):
        self.provision("grant", grants=[{**GRANT, "ends_at_utc": EXPIRES_AT}])
        for operation in ({"resolve": True}, {"dry": True}, {}):
            with (
                self.subTest(operation=operation),
                patch("spine.commands.subject_timezone_schedule.now_utc", side_effect=[AUTHORIZED_AT, EXPIRES_AT]),
            ):
                self.execute(self.request(), error="access_denied", **operation)

    def test_replay_survives_revoked_use_but_loss_of_receipt_authority_hides_even_conflicts(self):
        grant_id = self.provision("grant", grants=[GRANT])[0]["row_ids"][0]
        req = self.request()
        req["preview_guard"] = self.execute(req, resolve=True)["preview_guard"]
        made = self.execute(req)
        revoke = {**WIRE["revoke"]["body"]["grants"][0], "grant_id": grant_id}
        self.provision("revoke", grants=[revoke])
        self.execute({**req, "command_id": "unrelated"}, error="access_denied")
        actor = replace(self.actor, keys=None)
        changed = {**req, "item": {**req["item"], "title": "Another appointment"}}
        before = all_rows(self.db)
        with patch.object(timezones, "capture_zone", side_effect=AssertionError("replay attempted a conversion")):
            replay = self.execute(req, actor=actor)
            self.assertEqual(replay["effect"], "schedule_create_replay")
            for field in ("item_id", "scheduled_time", "command_receipt_id"):
                self.assertEqual(replay[field], made[field])
            self.execute(changed, actor=actor, error="command_id_conflict")
        self.assertEqual(all_rows(self.db), before)
        # Withhold the standalone receipt link, not the caller's independent item grant.
        with self.db:
            self.db.execute("DELETE FROM web_receipt_links WHERE command_id=?", (req["command_id"],))
        Permissions(self.db, actor.account_id, AT).item(made["item_id"])
        for request in (req, changed):
            self.execute(request, actor=actor, error="access_denied")

    def test_group_scope_and_timezone_grant_are_independent_and_replay_is_principal_bound(self):
        self.provision(
            "join",
            memberships=[
                {"operation": "create", "group_id": "crew", "subject_id": access.actor_subject_id, "role": role, "starts_at_utc": AT}
                for access, role in ((LYNN, "owner"), (CALEB, "admin"))
            ],
        )
        self.route("group-route", GROUP)
        actor = replace(self.actor, create_owner=GROUP)
        req = {**self.request(group=True), "people": {"participants": [LYNN.actor_subject_id]}}
        self.execute(req, actor=actor, resolve=True, error="access_denied")
        self.execute(req, actor=actor, error="access_denied")
        self.provision("grant", grants=[GRANT])
        made = self.execute(req, actor=actor)
        self.assertEqual([p["subject_id"] for p in made["people"]], [LYNN.actor_subject_id])
        owner = Permissions(self.db, actor.account_id, AT).item(made["item_id"])
        self.assertEqual(owner["owner_group_id"], "crew")
        self.assertEqual(owner["creator_entitlement_subject_id"], CALEB.actor_subject_id)
        # A group owner with item access and self-use cannot retrieve Caleb's receipt.
        other = replace(actor, access=LYNN, account_id=self.accounts[LYNN.actor_subject_id])
        Permissions(self.db, other.account_id, AT).item(made["item_id"])
        self.execute(req, actor=other, error="access_denied")
        self.execute({**req, "actor_subject_id": LYNN.actor_subject_id}, actor=other, error="access_denied")
        self.execute(req, actor=self.actor, error="access_denied")
        self.assertEqual(self.execute(req, actor=actor)["effect"], "schedule_create_replay")
        membership = self.db.execute(
            "SELECT membership_id FROM subject_memberships WHERE subject_id=?", (CALEB.actor_subject_id,)
        ).fetchone()[0]
        self.provision(
            "leave",
            memberships=[
                {
                    "operation": "revoke",
                    "membership_id": membership,
                    "expected_revision": "1",
                    "ends_at_utc": "2026-12-01T00:01:00Z",
                }
            ],
        )
        # Losing group access must hide the result even with the original use grant and receipt link.
        self.execute(req, actor=actor, error="access_denied")
        self.execute({**req, "item": {**req["item"], "title": "Changed"}}, actor=actor, error="access_denied")
