"""Private calendar scope assembly, using disposable web ledgers."""

import json

from spine.commands import handle
from spine.services.work import start_work
from tests.test_application_calendar_read import CalendarReadCase, MeasuredBudget
from tests.test_trusted_web_runtime import AT

SUMMARY = ("policies", "work", "attempts")
INCLUDE = ("primary_location", *SUMMARY)


class CalendarEvidenceTests(CalendarReadCase):
    def sections(self, subject="owner", include=INCLUDE, budget=None):
        rows = self.read(
            subject,
            include=list(include),
            start_date="2026-08-14",
            end_date_exclusive="2026-08-15",
            budget=budget,
        ).entries
        return {row["item_id"]: row["sections"] for row in rows}

    def allow(self, item, subject, kind="item"):
        self.provision(
            grants=[
                dict(
                    operation="create",
                    resource_kind=kind,
                    resource_id=item,
                    resource_owner_revision="1",
                    grantee=dict(owner_kind="subject", owner_subject_id=subject),
                    operations=["item.read" if kind == "item" else "catalog.read"],
                    starts_at_utc=AT,
                    ends_at_utc=None,
                )
            ]
        )

    def assert_counts(self, sections, *expected):
        for name, count in zip(SUMMARY, expected, strict=True):
            self.assertEqual(sections[name]["availability"], "available")
            summary = sections[name]["value"]
            self.assertEqual(set(summary), {"count", "status_counts"})
            self.assertEqual(summary["count"], str(count))
            self.assertEqual(sum(map(int, summary["status_counts"].values())), count)

    def test_current_policy_and_historical_work_and_attempt_require_route(self):
        item = self.run_command("schedule.create", self.event())["result"]["item_id"]
        work = self.db.execute("SELECT work_instance_id FROM work_instances WHERE item_id=? LIMIT 1", (item,)).fetchone()[0]
        start_work(self.db, work_instance_id=work, started_at_utc=AT)
        with self.db:
            self.db.execute(
                """INSERT INTO side_effect_attempts
                (attempt_id,work_instance_id,item_id,adapter_name,idempotency_key,attempt_status,
                 request_payload_hash,request_hash,attempted_at_utc,completed_at_utc,provider_ref)
                VALUES('attempt',?,?,'openclaw','attempt-key','succeeded',?,?,?,?,'PRIVATE_PROVIDER')""",
                (work, item, "a" * 64, "b" * 64, AT, AT),
            )
        self.allow(item, "other")
        self.ok(
            handle(
                "event.update",
                dict(
                    command_id="update",
                    actor_subject_id="owner",
                    item_id=item,
                    target_version="1",
                    updated_at_utc=AT,
                    patch={"title": "New title"},
                ),
                self.ctx,
            )
        )
        with self.db:
            self.db.execute("UPDATE delivery_targets SET status='inactive' WHERE delivery_target_id='whatsapp-owner'")
        visible = self.sections()[item]
        self.assert_counts(visible, 1, 6, 1)
        self.assertEqual(visible["attempts"]["value"]["status_counts"]["succeeded"], "1")
        self.assertNotIn("PRIVATE_PROVIDER", json.dumps(visible))
        self.assertNotIn("whatsapp-owner", json.dumps(visible))
        self.assert_counts(self.sections("other")[item], 0, 0, 0)
        only = self.sections(include=["attempts"])[item]
        self.assertEqual(only["attempts"], visible["attempts"])
        self.assertEqual(only["work"]["availability"], "not_requested")
        self.assertEqual(only["policies"]["availability"], "not_requested")

    def test_location_requires_inline_proof_for_this_item(self):
        original = self.event()
        original["request"]["item"]["primary_location"] = {
            "mode": "create",
            "label": "School",
            "kind": "place",
            "provider_ref": "PRIVATE_PROVIDER",
        }
        item = self.run_command("schedule.create", original)["result"]["item_id"]
        location = self.sections()[item]["primary_location"]["value"]
        self.assertEqual(location["label"], "School")
        self.assertNotIn("provider_ref", location)
        reference = self.event("reference")["request"]
        reference["item"]["primary_location"] = dict(mode="reference", location_id=location["location_id"])
        shared = self.ok(handle("schedule.create", reference, self.ctx))["item_id"]
        self.adopt(shared)
        self.ok(
            handle(
                "schedule.update",
                {
                    "contract_version": "spine.schedule-update.v2",
                    "command_id": "update-location",
                    "materialization": {"mode": "none"},
                    "actor_subject_id": "other",
                    "item_id": item,
                    "target_version": "1",
                    "updated_at_utc": AT,
                    "patch": {"primary_location": {"mode": "create", "label": "New place", "kind": "place"}},
                },
                self.ctx,
            )
        )
        both = self.sections()
        self.assertEqual(both[item]["primary_location"]["value"]["label"], "New place")
        self.assertIsNone(both[shared]["primary_location"]["value"])

    def test_profile_application_requires_catalog_access(self):
        template = dict(
            template_key="before",
            schedule=dict(kind="once", at=dict(kind="target_offset", offset_basis="elapsed", offset_seconds="-3600")),
            late_handling={"kind": "skip"},
        )
        profile = self.ok(
            handle(
                "notification_profile.create",
                {
                    "contract_version": "spine.notification-profiles.v1",
                    "command_id": "profile",
                    "actor_subject_id": "owner",
                    "action_timestamp_utc": AT,
                    "owner": {"owner_kind": "subject", "owner_subject_id": "other"},
                    "profile_key": "private",
                    "display_name": "Private profile",
                    "revision": {"compatible_item_types": ["event"], "templates": [template]},
                },
                self.ctx,
            )
        )["notification_profile_id"]
        items = []
        for i in range(3):
            request = self.event(f"private-{i}")["request"]
            request["notification_plan"] = dict(mode="explicit", notification_profile_id=profile, revision_resolution="current")
            items.append(self.ok(handle("schedule.create", request, self.ctx))["item_id"])
        self.own(*items)
        hidden = self.sections()
        for item in items:
            self.assert_counts(hidden[item], 0, 0, 0)
        self.allow(profile, "owner", "notification_profile")
        budget = MeasuredBudget(self.reads, self.service.config)
        visible = self.sections(budget=budget)
        for item in items:
            self.assert_counts(visible[item], 1, 1, 0)
        for table in ("notification_profile_applications", "notification_profiles"):
            self.assertEqual(sum(f"FROM {table} " in sql for sql in budget.sql), 1)

    def test_group_recipient_evidence_is_visible_to_member_without_route_use(self):
        self.ok(
            handle(
                "subject_group.upsert",
                dict(command_id="group", actor_subject_id="owner", group_id="family", display_name="Our group", updated_at_utc=AT),
                self.ctx,
            )
        )
        self.provision(
            memberships=[
                dict(operation="create", group_id="family", subject_id=s, role=r, starts_at_utc=AT)
                for s, r in (("owner", "owner"), ("other", "member"))
            ]
        )
        group = dict(owner_kind="subject_group", owner_group_id="family")
        self.ok(
            handle(
                "delivery_target.upsert",
                dict(
                    command_id="group-route",
                    actor_subject_id="owner",
                    delivery_target_id="group-route",
                    channel="whatsapp",
                    adapter_name="openclaw",
                    target_ref="test-group",
                    updated_at_utc=AT,
                    **group,
                ),
                self.ctx,
            )
        )
        request = self.event()
        request["create_owner_scope"] = group
        request["request"]["delivery"] = dict(
            recipient_kind="subject_group",
            recipient_group_id="family",
            channel="whatsapp",
            target=dict(resolution="explicit", delivery_target_id="group-route"),
        )
        item = self.run_command("schedule.create", request)["result"]["item_id"]
        self.assert_counts(self.sections("other")[item], 1, 6, 0)

    def test_batch_reads_for_distinct_roots(self):
        for i in range(6):
            request = self.event(f"place-{i}")
            request["request"]["item"]["primary_location"] = {"mode": "create", "label": f"Place {i}", "kind": "place"}
            self.run_command("schedule.create", request)
        budget = MeasuredBudget(self.reads, self.service.config)
        results = self.sections(budget=budget)
        self.assertEqual(len(results), 6)
        for sections in results.values():
            self.assert_counts(sections, 1, 6, 0)
            self.assertTrue(sections["primary_location"]["value"]["label"].startswith("Place "))
        for table in ("item_locations", "notification_profile_application_policies", "work_instances", "side_effect_attempts"):
            self.assertEqual(sum(table in sql for sql in budget.sql if "sqlite_schema" not in sql), 1, table)
