"""Calendar release must compare the authorized support, not just public totals."""

import json

from spine.commands import handle
from spine.services.work import start_work
from tests.test_application_calendar_read import AT, CalendarReadCase, MeasuredBudget, instant


class SupportBudget(MeasuredBudget):
    def __init__(self, contracts, config):
        super().__init__(contracts, config)
        self.support = {}

    def witness(self, kind, *facts):
        super().witness(kind, *facts)
        if kind in {"primary_location", "managed_role", "directory", "policy", "notification_application", "work", "attempt"}:
            self.support.setdefault(kind, []).append(facts)


class CalendarSupportTests(CalendarReadCase):
    def capture(self, *sections, **filters):
        budget = SupportBudget(self.reads, self.service.config)
        rows = self.read(budget=budget, include=list(sections), **filters).entries
        self.assertTrue(rows)
        for row in rows:
            for name in sections:
                self.assertEqual(row["sections"][name]["availability"], "available")
        return rows, budget.support

    def event_support(self, *sections):
        return self.capture(*sections, start_date="2026-08-14", end_date_exclusive="2026-08-15")

    def test_equal_counts_still_bind_exact_work_attempt_and_read_route(self):
        item = self.run_command("schedule.create", self.event())["result"]["item_id"]
        work = self.db.execute("SELECT work_instance_id FROM work_instances WHERE item_id=? LIMIT 1", (item,)).fetchone()[0]
        start_work(self.db, work_instance_id=work, started_at_utc=AT)
        with self.db:
            self.db.execute(
                """INSERT INTO side_effect_attempts
                (attempt_id,work_instance_id,item_id,adapter_name,idempotency_key,attempt_status,
                 request_payload_hash,request_hash,attempted_at_utc,completed_at_utc,provider_ref)
                VALUES('selected-attempt',?,?,'openclaw','attempt-key','succeeded',?,?,?,?,'PRIVATE_PROVIDER')""",
                (work, item, "a" * 64, "b" * 64, AT, AT),
            )
        public, before = self.event_support("attempts")
        self.assertIn("selected-attempt", json.dumps(before))
        self.assertNotIn("PRIVATE_PROVIDER", json.dumps(before))
        self.assertNotIn("selected-attempt", json.dumps(public))
        self.assertEqual(len(before["work"]), 6)
        self.assertEqual(len(before["policy"]), 1)
        for kind, update in (
            ("work", "UPDATE work_instances SET updated_at_utc='2026-09-01T09:00:01Z'"),
            ("attempt", "UPDATE side_effect_attempts SET completed_at_utc='2026-09-01T09:00:02Z'"),
            ("policy", "INSERT INTO route_security_revisions VALUES('whatsapp-owner',2) ON CONFLICT DO UPDATE SET revision=revision+1"),
        ):
            with self.db:
                self.db.execute(update)
            current, after = self.event_support("attempts")
            self.assertEqual(current, public)
            self.assertNotEqual(before[kind], after[kind])
            before = after
        _, policies = self.event_support("policies")
        self.assertEqual(set(policies), {"policy"})

    def test_application_witness_waits_for_catalog_access(self):
        template = dict(
            template_key="before",
            schedule=dict(kind="once", at=dict(kind="target_offset", offset_basis="elapsed", offset_seconds="-3600")),
            late_handling={"kind": "skip"},
        )
        profile = self.ok(
            handle(
                "notification_profile.create",
                dict(
                    contract_version="spine.notification-profiles.v1",
                    command_id="profile",
                    actor_subject_id="owner",
                    action_timestamp_utc=AT,
                    owner=dict(owner_kind="subject", owner_subject_id="other"),
                    profile_key="private",
                    display_name="Private profile",
                    revision=dict(compatible_item_types=["event"], templates=[template]),
                ),
                self.ctx,
            )
        )["notification_profile_id"]
        request = self.event()["request"]
        request["notification_plan"] = dict(mode="explicit", notification_profile_id=profile, revision_resolution="current")
        self.own(self.ok(handle("schedule.create", request, self.ctx))["item_id"])
        _, denied = self.event_support("policies", "work")
        self.assertEqual(denied, {})
        self.provision(
            grants=[
                dict(
                    operation="create",
                    resource_kind="notification_profile",
                    resource_id=profile,
                    resource_owner_revision="1",
                    grantee=dict(owner_kind="subject", owner_subject_id="owner"),
                    operations=["catalog.read"],
                    starts_at_utc=AT,
                    ends_at_utc=None,
                )
            ]
        )
        _, proof = self.event_support("policies", "work")
        self.assertEqual(set(proof), {"policy", "notification_application", "work"})
        (application,) = proof["notification_application"][0]
        self.assertEqual(application["profile_subject"], "other")
        self.assertEqual(application["notification_profile_id"], profile)
        self.assertEqual(application["proven_revision"], application["notification_profile_revision_id"])

    def test_only_inline_location_binds_its_authoring_receipt(self):
        request = self.event()
        request["request"]["item"]["primary_location"] = {
            "mode": "create",
            "label": "School",
            "kind": "place",
            "provider_ref": "PRIVATE_PROVIDER",
        }
        item = self.run_command("schedule.create", request)["result"]["item_id"]
        (location,) = self.db.execute("SELECT location_id FROM item_locations WHERE item_id=?", (item,)).fetchone()
        reference = self.event("reference")["request"]
        reference["item"]["primary_location"] = dict(mode="reference", location_id=location)
        shared = self.ok(handle("schedule.create", reference, self.ctx))["item_id"]
        self.adopt(shared)
        rows, proof = self.event_support("primary_location")
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(proof["primary_location"]), 1)
        self.assertNotIn(shared, json.dumps(proof))
        self.assertNotIn("PRIVATE_PROVIDER", json.dumps(proof))
        with self.db:
            self.db.execute("UPDATE item_locations SET created_at_utc='2026-09-01T09:00:01Z' WHERE item_id=?", (item,))
        current, changed = self.event_support("primary_location")
        self.assertEqual(rows, current)
        self.assertNotEqual(proof, changed)

    def test_directory_witness_binds_roles_proofs_metadata_and_future_starts_but_not_denied_names(self):
        item = self.create("prep", "task", due_anchor=instant("2026-12-12T10:00:00Z"))
        self.own(item)
        with self.db:
            self.db.execute("INSERT INTO item_subject_roles VALUES('selected',?,1,'other','assignee','active',?)", (item, AT))
            self.db.execute("INSERT INTO item_subject_roles VALUES('ignored',?,1,'other','watcher','active',?)", (item, AT))
        hidden = self.capture("people")
        with self.db:
            self.db.execute("UPDATE subjects SET display_name='Private' WHERE subject_id='other'")
        self.assertEqual(hidden, self.capture("people"))
        self.assertNotIn("ignored", json.dumps(hidden))
        self.assertIn("selected", json.dumps(hidden[1]))
        with self.db:
            self.db.execute("INSERT INTO subject_groups VALUES('g','Group','active',?,?)", (AT, AT))
            self.db.executemany(
                """INSERT INTO subject_memberships(membership_id,group_id,subject_id,role,status,starts_at_utc)
                   VALUES(?,'g',?,'member','active',?)""",
                [("a", "owner", AT), ("b", "other", "2026-09-03T00:00:00Z")],
            )
        pending, proof = self.capture("people")
        self.assertEqual(pending, hidden[0])
        self.assertIn("2026-09-03T00:00:00Z", json.dumps(proof["directory"]))
        self.assertNotIn("Private", json.dumps(proof))
        with self.db:
            self.db.execute("UPDATE subject_memberships SET starts_at_utc=? WHERE membership_id='b'", (AT,))
        public, before = self.capture("people")
        self.assertIn("Private", json.dumps(public))
        for kind, update in (
            ("directory", "UPDATE subjects SET updated_at_utc='2026-09-01T09:00:01Z' WHERE subject_id='other'"),
            ("directory", "UPDATE subject_memberships SET role='admin' WHERE membership_id='b'"),
            ("managed_role", "UPDATE item_subject_roles SET created_at_utc='2026-09-01T09:00:01Z' WHERE item_subject_role_id='selected'"),
        ):
            with self.db:
                self.db.execute(update)
            current, after = self.capture("people")
            self.assertEqual(current, public)
            self.assertNotEqual(after[kind], before[kind])
            before = after
