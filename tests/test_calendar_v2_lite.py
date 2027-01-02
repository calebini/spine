"""End-to-end tests for plain-SQLite Calendar v2 Lite (ADR 0009)."""

from __future__ import annotations

import json
import secrets
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from spine.calendar.contracts import API, CalendarV2Contracts
from spine.calendar.postings import rebuild_calendar_index
from spine.calendar.service import CalendarConfig, CalendarV2Service
from spine.commands import CommandContext, handle
from spine.core.schedule import system_timezone_database_version
from spine.ledger.facets import insert_snapshot
from spine.ledger.migrate import migrate_schema
from spine.ledger.preflight import verify_runtime_schema
from spine.ledger.sqlite import connect, initialize_schema
from spine.web.errors import WebError
from spine.web.provisioning import apply as apply_provisioning
from spine.web.provisioning import plan as plan_provisioning

AT = "2026-12-01T08:00:00Z"
KEY = secrets.token_bytes(32)


def _ok(result: dict) -> dict:
    assert result.get("ok"), result
    return result


class CalendarV2LiteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / "spine.db"
        self.db = connect(self.db_path)
        self.addCleanup(self.db.close)
        initialize_schema(self.db)
        self.ctx = CommandContext(ledger=self.db, ledger_path=str(self.db_path))
        self.tzdb = system_timezone_database_version()
        self.ledger_id = "ledger-cal-v2-lite"
        self.realm_id = "local"
        self._cmd_seq = 0
        self._now_value = AT

        for sid, name in (("alice", "Alice"), ("bob", "Bob"), ("carol", "Carol")):
            _ok(
                handle(
                    "subject.upsert",
                    {
                        "command_id": self._next_cmd("subj"),
                        "actor_subject_id": "alice",
                        "subject_id": sid,
                        "subject_kind": "person",
                        "display_name": name,
                        "updated_at_utc": AT,
                    },
                    self.ctx,
                )
            )
        _ok(
            handle(
                "subject_group.upsert",
                {
                    "command_id": self._next_cmd("grp"),
                    "actor_subject_id": "alice",
                    "group_id": "grp-home",
                    "display_name": "Household",
                    "updated_at_utc": AT,
                },
                self.ctx,
            )
        )

        self._provision(
            operators=[
                {"operation": "create", "subject_id": s, "display_name": s.title(), "activation_basis": "trusted_local_approval"}
                for s in ("alice", "bob")
            ],
            memberships=[
                {"operation": "create", "group_id": "grp-home", "subject_id": "alice", "role": "owner", "starts_at_utc": "2026-01-01T00:00:00Z"},
                {"operation": "create", "group_id": "grp-home", "subject_id": "bob", "role": "member", "starts_at_utc": "2026-01-01T00:00:00Z"},
            ],
        )
        self.accounts = {
            str(r["subject_id"]): str(r["account_id"])
            for r in self.db.execute("SELECT subject_id, account_id FROM account_subject_bindings").fetchall()
        }
        self.config = CalendarConfig(
            database=str(self.db_path),
            ledger_id=self.ledger_id,
            realm_id=self.realm_id,
        )
        self.service = CalendarV2Service(
            self.config,
            contracts=CalendarV2Contracts.packaged(),
            cursor_key=KEY,
            now=lambda: self._now_value,
        )

    def _next_cmd(self, prefix: str = "cmd") -> str:
        self._cmd_seq += 1
        return f"{prefix}-{self._cmd_seq}"

    def _provision(self, **operations: object) -> dict:
        row = self.db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()
        epoch = str(row[0] if row else 0)
        proposed = plan_provisioning(
            self.db,
            {
                "contract_version": "spine.trusted-web-provisioning.v1",
                "ledger_id": self.ledger_id,
                "expected_access_epoch": epoch,
                **operations,
            },
            realm=self.realm_id,
        )
        self.assertTrue(proposed["can_apply"], proposed)
        return apply_provisioning(
            self.db,
            {
                "contract_version": "spine.trusted-web-provisioning.v1",
                "command_id": self._next_cmd("prov"),
                "actor_subject_id": "alice",
                "action_timestamp_utc": AT,
                "expected_access_epoch": epoch,
                "plan": proposed,
            },
            realm=self.realm_id,
        )

    def _own(self, item_id: str, owner_kind: str = "subject_group", owner_id: str = "grp-home", *, version: str = "1") -> None:
        scope = (
            {"owner_kind": "subject", "owner_subject_id": owner_id}
            if owner_kind == "subject"
            else {"owner_kind": "subject_group", "owner_group_id": owner_id}
        )
        self._provision(
            item_adoptions=[
                {
                    "operation": "create",
                    "item_id": item_id,
                    "expected_item_version": version,
                    "owner_scope": scope,
                }
            ]
        )

    def _create_event(
        self,
        title: str,
        *,
        start_utc: str | None = None,
        end_utc: str | None = None,
        all_day_date: str | None = None,
        all_day_end: str | None = None,
        owner_kind: str = "subject_group",
        owner_id: str = "grp-home",
        status: str | None = None,
        actor: str = "alice",
    ) -> str:
        if all_day_date is not None:
            start_anchor = {
                "anchor_kind": "local_date",
                "local_date": all_day_date,
                "timezone": "UTC",
                "timezone_database_version": self.tzdb,
            }
            end_anchor = (
                {
                    "anchor_kind": "local_date",
                    "local_date": all_day_end,
                    "timezone": "UTC",
                    "timezone_database_version": self.tzdb,
                }
                if all_day_end
                else None
            )
            all_day = True
        else:
            assert start_utc is not None
            start_anchor = {"anchor_kind": "instant_utc", "utc_instant": start_utc}
            end_anchor = {"anchor_kind": "instant_utc", "utc_instant": end_utc} if end_utc else None
            all_day = False
        req: dict = {
            "command_id": self._next_cmd("evt"),
            "actor_subject_id": actor,
            "created_at_utc": AT,
            "title": title,
            "all_day": all_day,
            "start_anchor": start_anchor,
        }
        if end_anchor is not None:
            req["end_anchor"] = end_anchor
        item_id = _ok(handle("event.create", req, self.ctx))["item_id"]
        if status == "cancelled":
            _ok(
                handle(
                    "event.cancel",
                    {
                        "command_id": self._next_cmd("cancel"),
                        "actor_subject_id": actor,
                        "cancelled_at_utc": AT,
                        "item_id": item_id,
                        "target_version": 1,
                    },
                    self.ctx,
                )
            )
        self._own(item_id, owner_kind=owner_kind, owner_id=owner_id, version="2" if status == "cancelled" else "1")
        return item_id

    def _create_task(
        self,
        title: str,
        *,
        due_utc: str | None = None,
        defer_utc: str | None = None,
        owner_kind: str = "subject_group",
        owner_id: str = "grp-home",
        assignees: list[str] | None = None,
        actor: str = "alice",
    ) -> str:
        req: dict = {
            "command_id": self._next_cmd("task"),
            "actor_subject_id": actor,
            "created_at_utc": AT,
            "title": title,
        }
        if due_utc is not None:
            req["due_anchor"] = {"anchor_kind": "instant_utc", "utc_instant": due_utc}
        if defer_utc is not None:
            req["defer_until_anchor"] = {"anchor_kind": "instant_utc", "utc_instant": defer_utc}
        if assignees:
            req["subject_roles"] = [{"subject_id": sid, "role": "assignee"} for sid in assignees]
        item_id = _ok(handle("task.create", req, self.ctx))["item_id"]
        self._own(item_id, owner_kind=owner_kind, owner_id=owner_id)
        return item_id

    def _create_relation(self, source_id: str, target_id: str, *, rel_type: str = "part_of", metadata: dict | None = None) -> str:
        req: dict = {
            "command_id": self._next_cmd("rel"),
            "actor_subject_id": "alice",
            "created_at_utc": AT,
            "source_item_id": source_id,
            "source_target_version": "1",
            "target_item_id": target_id,
            "target_target_version": "1",
            "relation_type": rel_type,
        }
        if metadata is not None:
            req["metadata"] = metadata
        return _ok(handle("relation.create", req, self.ctx))["relation_id"]

    def _range(
        self,
        *,
        subject: str = "alice",
        selection_id: str = "sel-1",
        start_date: str = "2026-12-10",
        end_date_exclusive: str = "2026-12-20",
        timezone: str = "UTC",
        tzdb: str | None = None,
        include_terminal: bool = False,
        include: list[str] | None = None,
        limit: str | None = None,
        cursor: str | None = None,
        expected_access_epoch: str | None = None,
    ) -> dict:
        inner: dict = {
            "start_date": start_date,
            "end_date_exclusive": end_date_exclusive,
            "timezone": timezone,
            "timezone_database_version": self.tzdb if tzdb is None else tzdb,
            "include_terminal": include_terminal,
        }
        if include is not None:
            inner["include"] = include
        if limit is not None:
            inner["limit"] = limit
        if cursor is not None:
            inner["cursor"] = cursor
        body: dict = {"contract_version": API, "request": inner}
        if expected_access_epoch is not None:
            body["expected_access_epoch"] = expected_access_epoch
        raw = json.dumps(body).encode("utf-8")
        encoded = self.service.range(raw, selection=(self.accounts[subject], selection_id))
        return json.loads(encoded)

    # 1. Capabilities and strict wire validation
    def test_capabilities_and_request_validation(self) -> None:
        caps = json.loads(self.service.capabilities(selection=(self.accounts["alice"], "sel-1")))
        self.assertTrue(caps["ok"])
        self.assertEqual(caps["contract_version"], API)
        self.assertEqual(caps["result"]["path"], "/api/application/calendar/v2/range")
        self.assertEqual(caps["account_id"], self.accounts["alice"])
        self.assertEqual(caps["subject_id"], "alice")

        # Duplicate JSON key rejected
        dup_raw = b'{"contract_version":"spine.application-calendar-api.v2","contract_version":"spine.application-calendar-api.v2","request":{}}'
        with self.assertRaises(WebError) as ctx:
            self.service.range(dup_raw, selection=(self.accounts["alice"], "sel-1"))
        self.assertEqual(ctx.exception.code, "invalid_request")

        # Numeric limit rejected
        num_raw = json.dumps(
            {
                "contract_version": API,
                "request": {
                    "start_date": "2026-12-10",
                    "end_date_exclusive": "2026-12-11",
                    "timezone": "UTC",
                    "timezone_database_version": self.tzdb,
                    "include_terminal": False,
                    "limit": 10,
                },
            }
        ).encode("utf-8")
        with self.assertRaises(WebError) as ctx:
            self.service.range(num_raw, selection=(self.accounts["alice"], "sel-1"))
        self.assertEqual(ctx.exception.code, "invalid_request")

        # Span > 31 days rejected
        with self.assertRaises(WebError) as ctx:
            self._range(start_date="2026-12-01", end_date_exclusive="2027-01-02")
        self.assertEqual(ctx.exception.code, "invalid_request")

        # Unsupported include rejected
        with self.assertRaises(WebError) as ctx:
            self._range(include=["policies"])
        self.assertEqual(ctx.exception.code, "invalid_request")

        # Wrong expected_access_epoch -> 409 access_changed
        with self.assertRaises(WebError) as ctx:
            self._range(expected_access_epoch="999999")
        self.assertEqual(ctx.exception.code, "access_changed")

        # Unknown tzdb release -> 422 domain_failure
        with self.assertRaises(WebError) as ctx:
            self._range(tzdb="1999z")
        self.assertEqual(ctx.exception.code, "domain_failure")

        # Oversize body -> 413
        with self.assertRaises(WebError) as ctx:
            self.service.range(b" " * (1048576 + 1), selection=(self.accounts["alice"], "sel-1"))
        self.assertEqual(ctx.exception.status, 413)

    # 2. Schema 25 -> 26 migration, synchronous postings, and rebuild
    def test_migration_from_schema_25_and_rebuild(self) -> None:
        db25 = connect()
        self.addCleanup(db25.close)
        with patch("spine.ledger.sqlite.IMPLEMENTED_LEDGER_SCHEMA_VERSION", 25):
            initialize_schema(db25)
            verify_runtime_schema(db25, expected_version=25)

        result = migrate_schema(db25)
        self.assertEqual((result.before_version, result.applied_versions, result.after_version), (25, (26,), 26))

        # Synchronous posting maintenance + rebuild recovery
        ev_id = self._create_event("Long camp", start_utc="2026-12-01T10:00:00Z", end_utc="2026-12-15T10:00:00Z")
        self.assertEqual(self.db.execute("SELECT class FROM calendar_item WHERE item_id = ?", (ev_id,)).fetchone()[0], "stable")
        self.assertGreater(self.db.execute("SELECT COUNT(*) FROM calendar_cover WHERE item_id = ?", (ev_id,)).fetchone()[0], 0)

        # Wipe derived tables and verify rebuild restores them cleanly
        self.db.execute("DELETE FROM calendar_cover")
        self.db.execute("DELETE FROM calendar_item")
        self.db.commit()
        items_count, _edges_count = rebuild_calendar_index(self.db)
        self.assertEqual(items_count, 1)
        self.assertEqual(self.db.execute("SELECT class FROM calendar_item WHERE item_id = ?", (ev_id,)).fetchone()[0], "stable")

    # 3. Placement: carry-in, boundaries, St. John's DST, defer, all-day, terminal, recurring
    def test_placement_carry_in_boundaries_dst_defer_and_all_day(self) -> None:
        carry = self._create_event("Carry-in trip", start_utc="2026-12-05T12:00:00Z", end_utc="2026-12-12T06:00:00Z")
        exact_end = self._create_event("Ends at start", start_utc="2026-12-09T22:00:00Z", end_utc="2026-12-10T00:00:00Z")
        point_start = self._create_event("Point at start", start_utc="2026-12-10T00:00:00Z")
        all_day = self._create_event("Holiday", all_day_date="2026-12-12", all_day_end="2026-12-14")
        deferred = self._create_task("Deferred chore", due_utc="2026-12-11T09:00:00Z", defer_utc="2026-12-15T00:00:00Z")
        cancelled = self._create_event("Cancelled", start_utc="2026-12-11T10:00:00Z", status="cancelled")

        res = self._range(start_date="2026-12-10", end_date_exclusive="2026-12-16", include_terminal=False)["result"]
        ids = {e["item_id"] for e in res["entries"]}
        self.assertEqual(ids, {carry, point_start, all_day, deferred})
        self.assertNotIn(exact_end, ids)
        self.assertNotIn(cancelled, ids)
        self.assertEqual(res["coverage"], "complete")

        by_id = {e["item_id"]: e for e in res["entries"]}
        self.assertEqual(by_id[carry]["placement"]["occupied_start_date"], "2026-12-10")
        self.assertEqual(by_id[carry]["placement"]["occupied_end_date_exclusive"], "2026-12-13")
        self.assertFalse(by_id[deferred]["placement"]["actionable"])
        self.assertEqual(by_id[deferred]["placement"]["defer"]["state"], "deferred")
        self.assertTrue(by_id[all_day]["placement"]["all_day"])
        self.assertEqual(by_id[all_day]["placement"]["occupied_start_date"], "2026-12-12")
        self.assertEqual(by_id[all_day]["placement"]["occupied_end_date_exclusive"], "2026-12-14")

        # Terminal inclusion
        res_term = self._range(start_date="2026-12-10", end_date_exclusive="2026-12-16", include_terminal=True)["result"]
        self.assertIn(cancelled, {e["item_id"] for e in res_term["entries"]})

        # America/St_Johns fall-back across midnight (2009-11-01 02:31:00Z -> Oct 31 23:01)
        st_johns = self._create_event("St Johns span", start_utc="2009-11-01T02:30:00Z", end_utc="2009-11-01T02:32:00Z")
        sj_res = self._range(
            start_date="2009-10-31",
            end_date_exclusive="2009-11-02",
            timezone="America/St_Johns",
        )["result"]
        sj_entry = next(e for e in sj_res["entries"] if e["item_id"] == st_johns)
        self.assertEqual(sj_entry["placement"]["occupied_start_date"], "2009-10-31")
        self.assertEqual(sj_entry["placement"]["occupied_end_date_exclusive"], "2009-11-02")

    def test_recurring_series_with_distant_override(self) -> None:
        req = {
            "command_id": self._next_cmd("rec"),
            "actor_subject_id": "alice",
            "created_at_utc": AT,
            "title": "Daily standup",
            "all_day": False,
            "start_anchor": {
                "anchor_kind": "instant_utc",
                "utc_instant": "2026-11-01T10:00:00Z",
                "recurrence_set": {
                    "time_basis": "instant_utc",
                    "rules": [
                        {
                            "frequency": "DAILY",
                            "seed": "2026-11-01T10:00:00Z",
                            "start_bound": "2026-11-01T10:00:00Z",
                            "end_condition": {"kind": "count", "count": "50"},
                        }
                    ],
                },
            },
            "end_anchor": {"anchor_kind": "instant_utc", "utc_instant": "2026-11-01T11:00:00Z"},
        }
        created = _ok(handle("event.create", req, self.ctx))
        rec_id = created["item_id"]
        rec_set_id = self.db.execute(
            "SELECT recurrence_set_id FROM recurrence_sets WHERE source_item_id = ?", (rec_id,)
        ).fetchone()[0]
        rec_rev_id = self.db.execute(
            "SELECT recurrence_revision_id FROM recurrence_revisions WHERE recurrence_set_id = ?", (rec_set_id,)
        ).fetchone()[0]
        occs = _ok(
            handle(
                "item.occurrences",
                {
                    "item_id": rec_id,
                    "range_start": "2026-11-01T00:00:00Z",
                    "range_end": "2026-12-15T00:00:00Z",
                },
                self.ctx,
            )
        )["occurrences"]
        by_fact = {o["original_scheduled_fact"]: o["occurrence_key"] for o in occs}

        removed = _ok(
            handle(
                "recurrence.instance.remove",
                {
                    "command_id": self._next_cmd("rec-rem"),
                    "actor_subject_id": "alice",
                    "item_id": rec_id,
                    "target_version": "1",
                    "recurrence_set_id": rec_set_id,
                    "recurrence_revision_id": rec_rev_id,
                    "removed_at_utc": AT,
                    "target_occurrence_key": by_fact["2026-12-13T10:00:00Z"],
                    "reason_code": "skip_one",
                },
                self.ctx,
            )
        )
        _ok(
            handle(
                "recurrence.instance.override",
                {
                    "command_id": self._next_cmd("rec-ovr"),
                    "actor_subject_id": "alice",
                    "item_id": rec_id,
                    "target_version": "2",
                    "recurrence_set_id": removed["recurrence_set_id"],
                    "recurrence_revision_id": removed["recurrence_revision_id"],
                    "overridden_at_utc": AT,
                    "target_occurrence_key": by_fact["2026-11-02T10:00:00Z"],
                    "expressed_scheduled_fact": "2026-12-12T15:00:00Z",
                    "common_detail_patch": {"title": "Moved standup"},
                    "reason_code": "move_once",
                },
                self.ctx,
            )
        )
        self._own(rec_id, version="3")

        res = self._range(start_date="2026-12-12", end_date_exclusive="2026-12-14")["result"]
        titles = sorted(e["title"] for e in res["entries"] if e["item_id"] == rec_id)
        # Dec 12 regular + Nov 2 moved into Dec 12; Dec 13 excluded
        self.assertEqual(titles, ["Daily standup", "Moved standup"])

    # 4. Multi-operator authorization, direct grants, people, links, and containers
    def test_authorization_privacy_context_and_containers(self) -> None:
        shared_class = self._create_event("Science class", start_utc="2026-12-12T09:00:00Z", end_utc="2026-12-12T10:00:00Z")
        prep_task = self._create_task(
            "Pack lab coat",
            due_utc="2026-12-12T08:00:00Z",
            assignees=["bob", "carol"],  # bob shares grp-home; carol does not
        )
        unassigned_task = self._create_task("Read notes", due_utc="2026-12-12T11:00:00Z")
        bob_private = self._create_event(
            "Bob secret",
            start_utc="2026-12-12T13:00:00Z",
            owner_kind="subject",
            owner_id="bob",
            actor="bob",
        )
        bob_shared = self._create_event(
            "Bob shared dinner",
            start_utc="2026-12-12T18:00:00Z",
            owner_kind="subject",
            owner_id="bob",
            actor="bob",
        )
        project = "proj-term-2"
        zero_hash = "0" * 64
        with self.db, self.db.version_allocation("item_create"):
            self.db.execute(
                """INSERT INTO coordination_items (item_id, item_type, status, current_version, created_at_utc, updated_at_utc)
                   VALUES (?, 'project', 'active', 1, ?, ?)""",
                (project, AT, AT),
            )
            self.db.execute(
                """INSERT INTO coordination_item_versions
                   (item_id, version, title, intent_hash, normalized_fields_hash, created_at_utc, created_by_subject_id)
                   VALUES (?, 1, 'Term 2', ?, ?, ?, 'alice')""",
                (project, zero_hash, zero_hash, AT),
            )
            insert_snapshot(self.db, project, 1, ())
        self._own(project)

        # Grant Alice read on bob_shared only (not bob_private)
        self._provision(
            grants=[
                {
                    "operation": "create",
                    "resource_kind": "item",
                    "resource_id": bob_shared,
                    "resource_owner_revision": "1",
                    "grantee": {"owner_kind": "subject", "owner_subject_id": "alice"},
                    "operations": ["item.read"],
                    "starts_at_utc": "2026-01-01T00:00:00Z",
                    "ends_at_utc": None,
                }
            ]
        )

        bare_edge = self._create_relation(prep_task, shared_class, rel_type="part_of")
        proj_edge = self._create_relation(shared_class, project, rel_type="part_of")
        opaque_edge = self._create_relation(unassigned_task, shared_class, rel_type="depends_on")
        with self.db:
            self.db.execute(
                "UPDATE coordination_item_relations SET metadata_json = ? WHERE relation_id = ?",
                ('{"private":true}', opaque_edge),
            )
        hidden_edge = self._create_relation(bob_private, shared_class, rel_type="depends_on")

        res = self._range(
            subject="alice",
            start_date="2026-12-12",
            end_date_exclusive="2026-12-13",
            include=["people", "linked_items", "primary_location"],
        )["result"]

        entry_ids = {e["item_id"] for e in res["entries"]}
        self.assertEqual(entry_ids, {shared_class, prep_task, unassigned_task, bob_shared})
        self.assertNotIn(bob_private, entry_ids)
        self.assertNotIn(project, entry_ids)  # container never promoted to root

        # Check links: bare + project edge visible; opaque + hidden edges omitted
        rel_ids = {r["relation_id"] for r in res["link_map"]["relations"]}
        self.assertEqual(rel_ids, {bare_edge, proj_edge})
        self.assertNotIn(opaque_edge, rel_ids)
        self.assertNotIn(hidden_edge, rel_ids)

        endpoints = {e["item_id"]: e for e in res["link_map"]["endpoints"]}
        self.assertIn(project, endpoints)
        self.assertIsNone(endpoints[project]["detail_status"])
        self.assertNotIn(bob_private, endpoints)

        # Check people section: bob disclosed, carol not_disclosed, responsibility states exact
        by_id = {e["item_id"]: e for e in res["entries"]}
        prep_people = by_id[prep_task]["sections"]["people"]["value"]
        self.assertEqual(prep_people["responsibility_state"], "assigned")
        subj_map = {s["subject_id"]: s["label"] for s in prep_people["projection"]["subjects"]}
        self.assertEqual(subj_map["bob"]["availability"], "available")
        self.assertEqual(subj_map["bob"]["display_name"], "Bob")
        self.assertEqual(subj_map["carol"]["availability"], "not_disclosed")

        unassigned_people = by_id[unassigned_task]["sections"]["people"]["value"]
        self.assertEqual(unassigned_people["responsibility_state"], "unassigned")

    # 5. History scaling regression (1,200 old events + 25 in-month events)
    def test_scaling_with_1200_historical_items_and_indexed_plan(self) -> None:
        # Insert 1,200 historical owned events across 2020-2025 directly and rebuild index
        base = datetime(2020, 1, 1, 9, 0, 0, tzinfo=UTC)
        zero_hash = "0" * 64
        receipt_id, existing_cmd = self.db.execute(
            "SELECT command_receipt_id, command_id FROM command_receipts LIMIT 1"
        ).fetchone()
        with self.db, self.db.version_allocation("item_create"):
            for idx in range(1200):
                item_id = f"hist-evt-{idx:04d}"
                anchor_id = f"hist-anc-{idx:04d}"
                owner_id = f"owner-{item_id}"
                when = (base + timedelta(days=idx)).isoformat().replace("+00:00", "Z")
                self.db.execute(
                    """INSERT INTO coordination_items (item_id, item_type, status, current_version, created_at_utc, updated_at_utc)
                       VALUES (?, 'event', 'active', 1, ?, ?)""",
                    (item_id, AT, AT),
                )
                self.db.execute(
                    """INSERT INTO coordination_item_versions
                       (item_id, version, title, intent_hash, normalized_fields_hash, created_at_utc, created_by_subject_id)
                       VALUES (?, 1, ?, ?, ?, ?, 'alice')""",
                    (item_id, f"Historical {idx}", zero_hash, zero_hash, AT),
                )
                insert_snapshot(self.db, item_id, 1, ())
                self.db.execute(
                    """INSERT INTO temporal_anchors (anchor_id, anchor_kind, utc_instant, created_at_utc)
                       VALUES (?, 'instant_utc', ?, ?)""",
                    (anchor_id, when, AT),
                )
                self.db.execute(
                    """INSERT INTO event_details (item_id, version, event_status, all_day, start_anchor_id)
                       VALUES (?, 1, 'scheduled', 0, ?)""",
                    (item_id, anchor_id),
                )
                self.db.execute(
                    """INSERT INTO item_access_owners
                       (item_id, item_access_owner_id, current_revision, owner_kind, owner_group_id, created_by_command_id)
                       VALUES (?, ?, 1, 'subject_group', 'grp-home', ?)""",
                    (item_id, owner_id, existing_cmd),
                )
                self.db.execute(
                    """INSERT INTO item_access_owner_revisions
                       (item_id, item_access_owner_id, revision, owner_kind, owner_group_id,
                        created_by_command_id, changed_at_utc, changed_by_subject_id, command_receipt_id)
                       VALUES (?, ?, 1, 'subject_group', 'grp-home', ?, ?, 'alice', ?)""",
                    (item_id, owner_id, existing_cmd, AT, receipt_id),
                )
        rebuild_calendar_index(self.db)

        # Add 25 events in December 2026
        in_month: set[str] = set()
        for day in range(1, 26):
            in_month.add(self._create_event(f"Dec event {day}", start_utc=f"2026-12-{day:02d}T10:00:00Z"))

        res = self._range(
            start_date="2026-12-01",
            end_date_exclusive="2027-01-01",
            include=["people", "linked_items", "primary_location"],
            limit="50",
        )["result"]
        self.assertEqual(len(res["entries"]), 25)
        self.assertEqual({e["item_id"] for e in res["entries"]}, in_month)
        self.assertFalse(res["has_more"])

        # Verify SQLite uses the calendar_start index rather than scanning coordination_items
        plan = " ".join(
            str(r[3])
            for r in self.db.execute(
                """EXPLAIN QUERY PLAN
                   SELECT item_id FROM calendar_item INDEXED BY calendar_start
                   WHERE class = 'stable' AND owner_kind = 'subject_group' AND owner_id = 'grp-home'
                     AND lane = 'live' AND pin_key = '' AND basis = 'utc' AND lo >= 0 AND lo < 100"""
            ).fetchall()
        )
        self.assertIn("USING COVERING INDEX calendar_start", plan)

    # 6. Stateless HMAC pagination and snapshot invalidation
    def test_stateless_pagination_and_snapshot_invalidation(self) -> None:
        ev_ids = [
            self._create_event(f"Event {i}", start_utc=f"2026-12-{10 + i:02d}T10:00:00Z")
            for i in range(5)
        ]
        full = self._range(start_date="2026-12-10", end_date_exclusive="2026-12-20", limit="50")["result"]
        self.assertEqual(len(full["entries"]), 5)
        self.assertFalse(full["has_more"])
        self.assertIsNone(full["next_cursor"])

        # Paginate with limit="2"
        collected: list[dict] = []
        cursor = None
        pages = 0
        chain_snapshot: str | None = None
        while True:
            page = self._range(start_date="2026-12-10", end_date_exclusive="2026-12-20", limit="2", cursor=cursor)["result"]
            pages += 1
            if chain_snapshot is None:
                chain_snapshot = page["source_snapshot_hash"]
            else:
                self.assertEqual(page["source_snapshot_hash"], chain_snapshot)
            collected.extend(page["entries"])
            if not page["has_more"]:
                self.assertIsNone(page["next_cursor"])
                break
            cursor = page["next_cursor"]
            self.assertTrue(cursor.startswith("cal2."))
        self.assertEqual(pages, 3)
        self.assertEqual(collected, full["entries"])

        # Save a valid cursor from page 1, then mutate a visible event -> 409 access_changed
        page1 = self._range(start_date="2026-12-10", end_date_exclusive="2026-12-20", limit="2")["result"]
        saved_cursor = page1["next_cursor"]
        self._create_event("New in-range event", start_utc="2026-12-11T15:00:00Z")
        with self.assertRaises(WebError) as ctx:
            self._range(start_date="2026-12-10", end_date_exclusive="2026-12-20", limit="2", cursor=saved_cursor)
        self.assertEqual(ctx.exception.code, "access_changed")

        # Expired cursor (> 900s) -> 409 access_changed
        page1_fresh = self._range(start_date="2026-12-10", end_date_exclusive="2026-12-20", limit="2")["result"]
        self._now_value = "2026-12-01T08:16:00Z"  # +960s
        with self.assertRaises(WebError) as ctx:
            self._range(start_date="2026-12-10", end_date_exclusive="2026-12-20", limit="2", cursor=page1_fresh["next_cursor"])
        self.assertEqual(ctx.exception.code, "access_changed")

        # Rebound query (different end_date) -> 400 invalid_request
        self._now_value = AT
        with self.assertRaises(WebError) as ctx:
            self._range(start_date="2026-12-10", end_date_exclusive="2026-12-21", limit="2", cursor=page1_fresh["next_cursor"])
        self.assertEqual(ctx.exception.code, "invalid_request")

        # Wrong account -> 409 access_changed
        with self.assertRaises(WebError) as ctx:
            self._range(subject="bob", start_date="2026-12-10", end_date_exclusive="2026-12-20", limit="2", cursor=page1_fresh["next_cursor"])
        self.assertEqual(ctx.exception.code, "access_changed")
        self.assertEqual(len(ev_ids), 5)

    # 7. Occurrence-scoped reminders, privacy isolation, and HTTP /details route
    def test_details_occurrence_scoped_reminders_and_privacy(self) -> None:
        import importlib.util

        # Create a shared delivery target for grp-home and a private one for alice
        _ok(
            handle(
                "delivery_target.upsert",
                {
                    "command_id": self._next_cmd("dt"),
                    "actor_subject_id": "alice",
                    "delivery_target_id": "dt-home",
                    "owner_kind": "subject_group",
                    "owner_group_id": "grp-home",
                    "channel": "whatsapp",
                    "adapter_name": "openclaw",
                    "target_ref": "home-group",
                    "updated_at_utc": AT,
                },
                self.ctx,
            )
        )
        _ok(
            handle(
                "delivery_target.upsert",
                {
                    "command_id": self._next_cmd("dt"),
                    "actor_subject_id": "alice",
                    "delivery_target_id": "dt-alice",
                    "owner_kind": "subject",
                    "owner_subject_id": "alice",
                    "channel": "whatsapp",
                    "adapter_name": "openclaw",
                    "target_ref": "alice-dm",
                    "updated_at_utc": AT,
                },
                self.ctx,
            )
        )

        # Create a recurring weekly event via schedule.create with 2 reminders
        ev_id = _ok(
            handle(
                "schedule.create",
                {
                    "contract_version": "spine.schedule-create.v4",
                    "command_id": self._next_cmd("sched"),
                    "actor_subject_id": "alice",
                    "created_at_utc": AT,
                    "item": {
                        "item_type": "event",
                        "title": "Weekly Club",
                        "event_detail": {"all_day": False, "visibility": "private"},
                    },
                    "scheduled_time": {
                        "time_basis": "local_instant",
                        "local_date": "2026-12-05",
                        "local_time": "10:00:00",
                        "timezone": "UTC",
                        "timezone_database_version": {"kind": "explicit", "version": self.tzdb},
                        "recurrence": {
                            "rules": [
                                {
                                    "frequency": "WEEKLY",
                                    "interval": "1",
                                    "by_weekday": ["SA"],
                                    "seed": "2026-12-05T10:00:00",
                                    "start_bound": "2026-12-05T10:00:00",
                                    "end_condition": {"kind": "count", "count": "3"},
                                }
                            ]
                        },
                    },
                    "people": {"participants": ["alice", "bob"]},
                    "delivery": {
                        "recipient_kind": "subject_group",
                        "recipient_group_id": "grp-home",
                        "channel": "whatsapp",
                        "target": {"resolution": "explicit", "delivery_target_id": "dt-home"},
                    },
                    "notification_plan": {
                        "mode": "none",
                        "custom_additions": [
                            {
                                "policy_key": "one_day_before",
                                "schedule": {
                                    "kind": "once",
                                    "at": {"kind": "target_offset", "offset_basis": "elapsed", "offset_seconds": "-86400"},
                                },
                                "late_handling": {"kind": "skip"},
                            },
                            {
                                "policy_key": "one_hour_before",
                                "schedule": {
                                    "kind": "once",
                                    "at": {"kind": "target_offset", "offset_basis": "elapsed", "offset_seconds": "-3600"},
                                },
                                "late_handling": {"kind": "skip"},
                            },
                        ],
                    },
                    "materialization": {"mode": "none"},
                },
                self.ctx,
            )
        )["item_id"]
        self._own(ev_id, owner_kind="subject_group", owner_id="grp-home")

        # Also create an alice-private event with a private reminder
        priv_id = _ok(
            handle(
                "schedule.create",
                {
                    "contract_version": "spine.schedule-create.v4",
                    "command_id": self._next_cmd("sched"),
                    "actor_subject_id": "alice",
                    "created_at_utc": AT,
                    "item": {
                        "item_type": "event",
                        "title": "Alice Private",
                        "event_detail": {"all_day": False, "visibility": "private"},
                    },
                    "scheduled_time": {
                        "time_basis": "local_instant",
                        "local_date": "2026-12-05",
                        "local_time": "14:00:00",
                        "timezone": "UTC",
                        "timezone_database_version": {"kind": "explicit", "version": self.tzdb},
                    },
                    "people": {"participants": ["alice"]},
                    "delivery": {
                        "recipient_kind": "subject",
                        "recipient_subject_id": "alice",
                        "channel": "whatsapp",
                        "target": {"resolution": "explicit", "delivery_target_id": "dt-alice"},
                    },
                    "notification_plan": {
                        "mode": "none",
                        "custom_additions": [
                            {
                                "policy_key": "priv_rem",
                                "schedule": {
                                    "kind": "once",
                                    "at": {"kind": "target_offset", "offset_basis": "elapsed", "offset_seconds": "-1800"},
                                },
                                "late_handling": {"kind": "skip"},
                            }
                        ],
                    },
                    "materialization": {"mode": "none"},
                },
                self.ctx,
            )
        )["item_id"]
        self._own(priv_id, owner_kind="subject", owner_id="alice")

        # Read the range covering Dec 5 and Dec 12 occurrences
        res = self._range(start_date="2026-12-05", end_date_exclusive="2026-12-13", limit="50")["result"]
        club_entries = [e for e in res["entries"] if e["item_id"] == ev_id]
        self.assertEqual(len(club_entries), 2)
        occ_dec5 = club_entries[0]["placement"]["occurrence"]["occurrence_key"]
        occ_dec12 = club_entries[1]["placement"]["occurrence"]["occurrence_key"]

        # Seed materialized work_instances: Dec 5 succeeded for both policies; Dec 12 eligible for 1-day only
        pols = self.db.execute(
            "SELECT policy_id, notification_intent_id, normalized_notification_schedule_hash, delivery_target_id FROM notification_policies WHERE item_id = ? ORDER BY policy_id",
            (ev_id,),
        ).fetchall()
        self.assertEqual(len(pols), 2)
        with self.db:
            for idx, p in enumerate(pols):
                self.db.execute(
                    """INSERT INTO work_instances (
                        work_instance_id, item_id, item_version, notification_policy_id, notification_policy_item_version,
                        notification_intent_id, notification_opportunity_id, normalized_notification_schedule_hash,
                        target_anchor_role, application_scope, target_scheduled_fact, target_at_utc, occurrence_key,
                        delivery_target_id, generation_source_kind, generation_source_ref, work_subject_ref, work_kind,
                        purpose_detail_ref, policy_basis_ref, eligible_at_utc, status, attempt_count, created_at_utc, updated_at_utc
                    ) VALUES (?, ?, 1, ?, 1, ?, ?, ?, 'event_start', 'each_occurrence', '2026-12-05T10:00:00', '2026-12-05T10:00:00Z', ?, ?, 'notification_policy', ?, ?, 'notification_reminder', 'p', 'b', ?, 'succeeded', 1, ?, ?)""",
                    (
                        f"wi-dec5-{idx}", ev_id, p["policy_id"], p["notification_intent_id"], f"opp-dec5-{idx}",
                        p["normalized_notification_schedule_hash"], occ_dec5, p["delivery_target_id"], p["policy_id"],
                        ev_id, "2026-12-04T10:00:00Z" if idx == 0 else "2026-12-05T09:00:00Z", AT, AT,
                    ),
                )
            p0 = pols[0]
            self.db.execute(
                """INSERT INTO work_instances (
                    work_instance_id, item_id, item_version, notification_policy_id, notification_policy_item_version,
                    notification_intent_id, notification_opportunity_id, normalized_notification_schedule_hash,
                    target_anchor_role, application_scope, target_scheduled_fact, target_at_utc, occurrence_key,
                    delivery_target_id, generation_source_kind, generation_source_ref, work_subject_ref, work_kind,
                    purpose_detail_ref, policy_basis_ref, eligible_at_utc, status, attempt_count, created_at_utc, updated_at_utc
                ) VALUES ('wi-dec12-0', ?, 1, ?, 1, ?, 'opp-dec12-0', ?, 'event_start', 'each_occurrence', '2026-12-12T10:00:00', '2026-12-12T10:00:00Z', ?, ?, 'notification_policy', ?, ?, 'notification_reminder', 'p', 'b', '2026-12-11T10:00:00Z', 'eligible', 0, ?, ?)""",
                (ev_id, p0["policy_id"], p0["notification_intent_id"], p0["normalized_notification_schedule_hash"], occ_dec12, p0["delivery_target_id"], p0["policy_id"], ev_id, AT, AT),
            )

        # Call details as alice: Dec 5 shows both sent; Dec 12 shows 1 scheduled + 1 planned (no bleed from Dec 5!)
        req_body = json.dumps({
            "contract_version": API,
            "items": [
                {"item_id": ev_id, "occurrence_key": occ_dec5},
                {"item_id": ev_id, "occurrence_key": occ_dec12},
                {"item_id": priv_id, "occurrence_key": None},
            ],
            "relation_ids": [],
        }).encode("utf-8")
        alice_details = json.loads(self.service.details(req_body, selection=(self.accounts["alice"], "sel-d1")).decode("utf-8"))
        self.assertTrue(alice_details["ok"])
        rem_map = alice_details["result"]["reminders_by_key"]
        self.assertEqual([r["state"] for r in rem_map[f"{ev_id}::{occ_dec5}"]], ["sent", "sent"])
        self.assertEqual(sorted(r["state"] for r in rem_map[f"{ev_id}::{occ_dec12}"]), ["planned", "scheduled"])
        self.assertEqual(len(rem_map[f"{priv_id}::"]), 1)
        self.assertEqual(rem_map[f"{priv_id}::"][0]["audience"], "Alice")

        # Call details as bob: sees grp-home club reminders, NEVER sees alice's private item
        bob_details = json.loads(self.service.details(req_body, selection=(self.accounts["bob"], "sel-d2")).decode("utf-8"))
        bob_rem = bob_details["result"]["reminders_by_key"]
        self.assertIn(f"{ev_id}::{occ_dec12}", bob_rem)
        self.assertNotIn(f"{priv_id}::", bob_rem)

        # Epoch guard mismatch -> 409 access_changed; bad payload -> 400 invalid_request
        stale_body = json.dumps({"contract_version": API, "expected_access_epoch": "999", "items": []}).encode("utf-8")
        with self.assertRaises(WebError) as ctx_err:
            self.service.details(stale_body, selection=(self.accounts["alice"], "sel-d3"))
        self.assertEqual(ctx_err.exception.code, "access_changed")
        with self.assertRaises(WebError) as bad_err:
            self.service.details(b'{"contract_version":"wrong"}', selection=(self.accounts["alice"], "sel-d4"))
        self.assertEqual(bad_err.exception.code, "invalid_request")

        # Verify Flask HTTP adapter exposes POST /api/application/calendar/v2/details cleanly when flask is installed
        if importlib.util.find_spec("flask") is not None:
            from spine.web.http import create_app
            from spine.web.service import WebConfig

            app = create_app(
                WebConfig(str(self.db_path), self.ledger_id, self.realm_id, "127.0.0.1:8090", "http://127.0.0.1:8090", "UTC"),
                cursor_key="k" * 32,
            )
            client = app.test_client()
            resp = client.post(
                "/api/application/calendar/v2/details",
                data=req_body,
                headers={
                    "Host": "127.0.0.1:8090",
                    "Origin": "http://127.0.0.1:8090",
                    "Content-Type": "application/json",
                    "X-Spine-Account-ID": self.accounts["alice"],
                    "X-Spine-Selection-ID": "sel-http-1",
                },
            )
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
            payload = resp.get_json()
            self.assertTrue(payload["ok"])
            self.assertIn(f"{ev_id}::{occ_dec12}", payload["result"]["reminders_by_key"])

    # 8. Completed unbounded recurring tasks stop projecting after their completion date
    def test_terminal_recurring_task_stops_after_completion_date(self) -> None:
        _ok(
            handle(
                "delivery_target.upsert",
                {
                    "command_id": self._next_cmd("dt"),
                    "actor_subject_id": "alice",
                    "delivery_target_id": "dt-task-rec",
                    "owner_kind": "subject_group",
                    "owner_group_id": "grp-home",
                    "channel": "whatsapp",
                    "adapter_name": "openclaw",
                    "target_ref": "home-group",
                    "updated_at_utc": AT,
                },
                self.ctx,
            )
        )
        task_id = _ok(
            handle(
                "schedule.create",
                {
                    "contract_version": "spine.schedule-create.v4",
                    "command_id": self._next_cmd("sched"),
                    "actor_subject_id": "alice",
                    "created_at_utc": AT,
                    "item": {
                        "item_type": "task",
                        "title": "Pay parking ticket",
                        "task_detail": {"priority": "normal"},
                    },
                    "scheduled_time": {
                        "time_basis": "local_instant",
                        "local_date": "2026-12-02",
                        "local_time": "09:00:00",
                        "timezone": "UTC",
                        "timezone_database_version": {"kind": "explicit", "version": self.tzdb},
                        "recurrence": {
                            "rules": [
                                {
                                    "frequency": "DAILY",
                                    "interval": "1",
                                    "seed": "2026-12-02T09:00:00",
                                    "start_bound": "2026-12-02T09:00:00",
                                    "end_condition": {"kind": "unbounded"},
                                }
                            ]
                        },
                    },
                    "people": {"assignees": ["alice"]},
                    "delivery": {
                        "recipient_kind": "subject_group",
                        "recipient_group_id": "grp-home",
                        "channel": "whatsapp",
                        "target": {"resolution": "explicit", "delivery_target_id": "dt-task-rec"},
                    },
                    "notification_plan": {
                        "mode": "none",
                        "custom_additions": [
                            {
                                "policy_key": "at_due",
                                "schedule": {
                                    "kind": "once",
                                    "at": {"kind": "target_offset", "offset_basis": "elapsed", "offset_seconds": "0"},
                                },
                                "late_handling": {"kind": "skip"},
                            }
                        ],
                    },
                    "materialization": {"mode": "none"},
                },
                self.ctx,
            )
        )["item_id"]
        _ok(
            handle(
                "task.complete",
                {
                    "command_id": self._next_cmd("done"),
                    "actor_subject_id": "alice",
                    "completed_at_utc": "2026-12-05T08:30:00Z",
                    "item_id": task_id,
                    "target_version": 1,
                },
                self.ctx,
            )
        )
        self._own(task_id, owner_kind="subject_group", owner_id="grp-home", version="2")

        # Across Dec 1..Dec 15 with include_terminal=True: shows Dec 2, 3, 4, 5 (inclusive of completion day) and stops!
        res = self._range(start_date="2026-12-01", end_date_exclusive="2026-12-15", include_terminal=True)["result"]
        dates = [e["placement"]["view_local_date"] for e in res["entries"] if e["item_id"] == task_id]
        self.assertEqual(dates, ["2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05"])

        # In a future window (Dec 10..Dec 20): zero ghost occurrences emitted
        future = self._range(start_date="2026-12-10", end_date_exclusive="2026-12-20", include_terminal=True)["result"]
        self.assertEqual([e for e in future["entries"] if e["item_id"] == task_id], [])


if __name__ == "__main__":
    unittest.main()
