"""Synthetic private host, real grants, transactions, pinned receipts and audience release."""

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from spine import timezones
from spine.commands import CommandContext, core, handle
from spine.commands.subject_timezone_keys import TimezoneKeys
from spine.commands.subject_timezones import update
from spine.commands.trusted_agent_timezone import PrivateAdapter
from spine.commands.trusted_agent_timezone_host import Binding, Turn
from spine.ledger import connect, initialize_schema
from spine.ledger.migrate import verify_schema
from spine.ledger.receipts import get_command_receipt
from spine.ledger.task_completion_migration import install_restoration_candidate
from spine.services.trusted_agent_timezone_messages import MessageOwner
from spine.web import provisioning
from spine.web.errors import WebError
from spine.web.service import WebService
from tests.test_subject_timezone_management import FIXTURES as ZONES
from tests.test_subject_timezone_management import HOME, body, period
from tests.test_subject_timezone_resolution import LYNN
from tests.test_trusted_agent_timezone_access import NOW, WIRE, seed_agent
from tests.test_trusted_agent_timezone_contracts import FIXTURES, canonical, command_id, load
from tests.test_trusted_agent_timezone_storage import snapshot, upgrade

START = "2027-01-11T14:59:59Z"
CONFIRMED = "2027-01-11T15:02:00Z"
RESPONSES = load(FIXTURES / "responses.json")
AUTHORITIES = {"account", "identifier", "binding", "registration"}


class SimulatedHost:
    def __init__(self, db, initiator):
        self.db = db
        self.at = NOW
        self.selected = Binding(
            deepcopy(initiator["binding"]),
            (deepcopy(initiator["requester"]),),
            "target_testroom",
            "openclaw",
            None,
            "ref_testroom",
        )
        self.secret = TimezoneKeys("fixture", "1", self.selected.binding["ledger_instance_id"], bytes(32))
        self.held = set()
        self.current = set(AUTHORITIES)
        self.replies = []
        self.after = None
        self.locked = False

    def now(self):
        return self.at

    def keys(self):
        assert self.locked
        return self.secret

    @contextmanager
    def binding_fence(self, ledger_id, integration, conversation):
        assert not self.locked
        assert ledger_id == self.selected.binding["ledger_instance_id"]
        assert (integration, conversation) == ("ref_gateway", "ref_testroom")
        self.locked = True
        try:
            yield self.selected
        finally:
            self.locked = False
            if self.after:
                self.after()

    @contextmanager
    def account_fence(self, authority, binding, requester):
        assert self.locked and binding["mapping_mode"] == "observed_account"
        assert requester["account"] == self.selected.mappings[0]["account"]
        self.held.add(authority)
        try:
            yield authority in self.current
        finally:
            self.held.remove(authority)

    def handoff(self, integration, conversation, reply):
        assert self.locked and not self.db.in_transaction
        assert (integration, conversation) == ("ref_gateway", "ref_testroom")
        assert self.held == (AUTHORITIES if self.selected.binding["mapping_mode"] == "observed_account" else set())
        self.replies.append(reply)


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(ZONES.parent / "2026e"),)))
        self.db = self.enterContext(closing(connect()))
        # Reproduce the pinned wire vectors, including their synthetic ledger ID.
        with patch("spine.ledger.identity.secrets.token_hex", return_value="a" * 64):
            initialize_schema(self.db)
        with patch.dict(WIRE["grant_plan"]["body"], realm_id="fixture"):
            self.state = seed_agent(self.db, grant_end="2027-01-11T15:05:00Z")
        self.ledger = self.state["ledger_instance_id"]
        self.preference(0, HOME)
        self.preference(1, period("trip-1", "2027-01-11T00:00:00Z", "2027-01-13T00:00:00Z"))
        install_restoration_candidate(self.db, applied_at_utc=START)
        upgrade(self.db)
        self.wire = load(FIXTURES / "wire.json")
        for key in ("preview", "create", "immediate_preview", "immediate_create"):
            entry = self.wire[key]
            initiator = entry["initiator"]
            self.assertEqual({k: initiator["binding"][k] for k in self.state}, self.state)
        self.preview = self.wire["preview"]
        self.create = self.wire["create"]
        self.immediate = self.wire["immediate_preview"]
        self.host = SimulatedHost(self.db, self.preview["initiator"])
        self.start()

    def preference(self, revision, change):
        update(self.db, body(f"pref-{revision}", revision, change, "subject_lynn", LYNN), access=LYNN)

    def start(self, now=START):
        self.owner = MessageOwner(self.ledger, now=now, recovered_through=now)
        self.addCleanup(self.owner.disable)
        self.adapter = PrivateAdapter(self.db, self.host, self.owner)

    def send(self, entry, outcome, *, build=True, clarifies=None, raw=None):
        turn = Turn(entry["initiator"], entry["confirmation"], clarifies)
        before = len(self.host.replies)
        sent = self.adapter.dispatch(turn, (lambda _: raw or canonical(entry)) if build else None)
        self.assertEqual(self.host.replies[before:], [RESPONSES[outcome]] if outcome else [])
        self.assertEqual(sent, bool(outcome))
        self.assertFalse(self.db.in_transaction)

    def confirm(self, outcome="created"):
        self.host.at = CONFIRMED
        self.send(self.create, outcome, build=False)

    def count(self, table):
        return self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    def check_commit(self, epoch, messages):
        self.assertEqual(provisioning.epoch(self.db), epoch + 1)
        for table in ("coordination_items", "notification_policies", "trusted_agent_timezone_links", "subject_timezone_resolutions"):
            self.assertEqual(self.count(table), 1, table)
        self.assertEqual(self.count("trusted_agent_timezone_messages"), messages)
        for table in ("web_receipt_links", "work_instances", "side_effect_attempts"):
            self.assertEqual(self.count(table), 0, table)
        row = self.db.execute("SELECT * FROM item_access_owners").fetchone()
        self.assertEqual((row["owner_group_id"], row["creator_entitlement_subject_id"]), ("group_family", None))
        evidence = self.db.execute("SELECT evidence_json FROM subject_timezone_resolutions").fetchone()[0]
        self.assertIn("2027-01-12T14:00:00Z", evidence)
        verify_schema(self.db, expected_version=27)

    def check_vector(self, immediate):
        private = load(FIXTURES / "private-results.json")
        source = private if immediate else self.wire
        prefix = "immediate_" if immediate else ""
        row = self.db.execute("SELECT command_id, attribution_json FROM trusted_agent_timezone_links").fetchone()
        self.assertEqual(row["attribution_json"].encode(), canonical(source[prefix + "link"]))
        evidence = self.db.execute("SELECT evidence_json FROM subject_timezone_resolutions").fetchone()[0]
        self.assertEqual(evidence.encode(), canonical(source[prefix + "evidence"]))
        receipt = get_command_receipt(self.db, row["command_id"])
        self.assertEqual(
            core._schedule_create_response(receipt, response_effect="schedule_created"),
            private["immediate_result" if immediate else "confirmed_result"],
        )

    def test_confirmed(self):
        before, epoch = snapshot(self.db), provisioning.epoch(self.db)
        self.send(self.preview, "preview")
        self.send(self.preview, "preview", build=False)
        self.assertEqual(snapshot(self.db), before)
        self.host.at = CONFIRMED
        self.send(self.create, "created")
        self.check_commit(epoch, 2)
        self.check_vector(False)
        committed = snapshot(self.db)
        self.send(self.preview, "replayed")
        self.confirm("replayed")
        self.assertEqual(snapshot(self.db), committed)

    def immediate_subject(self):
        self.preview["initiator"]["instruction"] = "schedule"
        return self.preview

    def account_mode(self):
        self.host = SimulatedHost(self.db, self.immediate["initiator"])
        self.adapter = PrivateAdapter(self.db, self.host, self.owner)

    def test_immediate_subject_only_no_account_authorities(self):
        epoch = provisioning.epoch(self.db)
        self.send(self.immediate_subject(), "created")
        self.check_commit(epoch, 1)
        self.send(self.preview, "replayed", build=False)

    def test_immediate_observed_account_fenced_and_relative_reference(self):
        epoch = provisioning.epoch(self.db)
        self.account_mode()
        commits = []
        commit = self.db._commit_checked

        def check_commit():
            if self.db._command_write:
                commits.append(set(self.host.held))
            return commit()

        with patch.object(self.db, "_commit_checked", side_effect=check_commit):
            self.send(self.wire["immediate_create"], "created")
        self.assertEqual(commits, [AUTHORITIES])
        self.check_commit(epoch, 1)
        self.check_vector(True)
        self.host.current.remove("registration")
        self.send(self.immediate, None)
        self.assertEqual(self.count("coordination_items"), 1)

    def test_each_account_authority_is_mandatory(self):
        self.account_mode()
        before = snapshot(self.db)
        for authority in AUTHORITIES:
            with self.subTest(authority):
                self.host.current = AUTHORITIES - {authority}
                self.immediate["initiator"]["origin"]["message_ref"] = "ref_" + authority
                self.send(self.immediate, None)
        self.assertEqual(before, snapshot(self.db))

    def test_grant_expiry_blocks_create(self):
        self.send(self.preview, "preview")
        self.host.at = "2027-01-11T15:05:01Z"
        self.send(self.create, "denied", build=False)
        self.assertEqual(self.count("coordination_items"), 0)

    def test_lost_reply_and_restart_recover_each_claim_without_new_keys_use_or_conversion(self):
        self.send(self.preview, "preview")
        self.host.at = CONFIRMED
        with patch.object(self.host, "handoff", side_effect=TimeoutError):
            self.send(self.create, None, build=False)
        self.assertEqual(self.count("coordination_items"), 1)
        self.preference(2, {"kind": "withdraw_period", "period_id": "trip-1"})
        self.owner.disable()
        self.host.at = "2027-01-11T15:05:01Z"
        self.start(self.host.at)
        before = snapshot(self.db)
        with (
            patch.object(self.host, "keys", side_effect=AssertionError),
            patch("spine.commands.trusted_agent_timezone_schedule.resolve_basis", side_effect=AssertionError),
        ):
            self.send(self.create, "replayed", build=False)
            self.send(self.preview, "replayed", build=False)
            self.send(self.create, "replayed")  # retired guard is not a replay credential
            self.create["request"]["item"]["title"] = "Changed"
            self.send(self.create, "conflict")
        self.assertEqual(snapshot(self.db), before)
        with self.db:
            self.db.execute("UPDATE delivery_targets SET target_ref='moved'")
        self.send(self.create, "denied")

    def test_changed_mapping_before_confirmation_cannot_recover(self):
        self.send(self.preview, "preview")
        new = {**self.host.selected.mappings[0], "mapping_generation": "8"}
        self.host.selected = replace(self.host.selected, mappings=(new,))
        self.confirm(None)
        self.assertEqual(self.count("coordination_items"), 0)

    def test_denied_early_turn_remains_closed_after_mapping_reappears(self):
        selected = self.host.selected
        self.host.selected = replace(selected, mappings=())
        self.send(self.preview, None)
        self.host.selected = selected
        self.send(self.preview, None)
        self.assertEqual(self.count("trusted_agent_timezone_links"), 0)

    def test_observed_authority_withdrawal_between_preview_and_commit(self):
        self.account_mode()
        checks = 0

        def revoke():
            nonlocal checks
            checks += 1
            if checks == 2:  # After independent ingress and the internal preview.
                self.host.current.remove("identifier")

        before = snapshot(self.db)
        self.host.after = revoke
        self.send(self.immediate, None)
        self.assertGreaterEqual(checks, 2)
        self.assertEqual(snapshot(self.db), before)

    def test_disabled_owner_stops_replay_and_confirmation_but_not_scheduled_work(self):
        self.send(self.preview, "preview")
        other = self.different("ref_other")
        other["initiator"]["instruction"] = "schedule"
        self.send(other, "created")
        committed = snapshot(self.db)
        self.owner.disable()
        self.confirm(None)
        self.send(other, None, build=False)
        self.assertEqual(snapshot(self.db), committed)

    def test_same_chat_but_second_sender_cannot_consume_a_confirmation(self):
        self.send(self.preview, "preview")
        other = deepcopy(self.create)
        person = other["initiator"]["requester"]
        person.update(sender_ref="ref_other", subject_id="subject_lynn")
        other["initiator"]["origin"]["sender_ref"] = person["sender_ref"]
        other["confirmation"]["requester"] = person
        observation = other["confirmation"]["observation"]
        observation.update(sender_ref=person["sender_ref"], message_ref="ref_wrong_yes")
        self.host.selected = replace(self.host.selected, mappings=(*self.host.selected.mappings, person))
        self.host.at = CONFIRMED
        self.send(other, None, build=False)
        self.confirm()
        self.assertEqual(self.count("coordination_items"), 1)

    def test_decline_changed_route_and_reject_forged_sender(self):
        self.host.selected = replace(self.host.selected, target_ref="some-other-chat")
        self.send(self.immediate_subject(), "denied")
        self.assertEqual(self.count("coordination_items"), 0)
        self.host.selected = replace(self.host.selected, target_ref="ref_testroom")
        forged = deepcopy(self.immediate)
        forged["initiator"]["requester"]["subject_id"] = "subject_lynn"
        self.account_mode()
        self.send(self.immediate, "denied", raw=canonical(forged))
        self.assertEqual(self.count("coordination_items"), 0)

    def test_host_account_revocation_after_commit_withholds_response_only(self):
        self.account_mode()

        def revoke():
            if self.count("trusted_agent_timezone_links"):
                self.host.current.clear()

        self.host.after = revoke
        self.send(self.immediate, None)
        self.assertEqual(self.count("trusted_agent_timezone_links"), 1)

    def test_preview_key_rotation_and_invalid_confirmation_do_not_allow_later_commit(self):
        self.send(self.preview, "preview")
        self.host.secret = replace(self.host.secret, key_generation="2")
        self.confirm("stale_preview")
        self.confirm(None)
        self.assertEqual(self.count("coordination_items"), 0)

    def test_reject_cross_mode_ids_and_mismatched_caller_without_conflict_detail(self):
        self.send(self.immediate_subject(), "created")
        request = self.preview["request"]["proposed_create"]
        result = handle("schedule.create", request, CommandContext(ledger=self.db))
        self.assertEqual(result["error"]["code"], "access_denied")
        with self.assertRaises(WebError) as caught:
            WebService.command(None, self.db, None, "schedule.create", {"request": request}, {"access_mode": "write"})
        self.assertEqual(caught.exception.code, "command_id_unavailable")
        changed = deepcopy(self.preview)
        changed["initiator"]["origin"]["sender_ref"] = "ref_other"
        changed["initiator"]["requester"]["sender_ref"] = "ref_other"
        changed["request"]["proposed_create"]["item"]["title"] = "Changed"
        self.send(changed, None)

    def different(self, ref, at=NOW):
        entry = deepcopy(self.preview)
        origin = entry["initiator"]["origin"]
        origin.update(message_ref=ref, occurred_at_utc=at)
        entry["request"]["proposed_create"].update(
            command_id=command_id(entry["initiator"]),
            created_at_utc=at,
        )
        return entry

    def test_date_only_clarification_is_not_consent_to_write(self):
        self.preference(2, {"kind": "clear_home"})
        self.preference(3, period("trip-1", "2027-01-12T00:00:00Z", "2027-01-13T00:00:00Z", kind="correct_period"))
        question = self.different("ref_relative", "2027-01-11T15:00:00Z")
        request = question["request"]["proposed_create"]
        request["scheduled_time"]["expression"] = self.immediate["request"]["proposed_create"]["scheduled_time"]["expression"]
        question["initiator"]["instruction"] = "schedule"
        before = snapshot(self.db)
        self.send(question, "date_required")
        self.send(self.preview, "preview", clarifies=request["command_id"])
        self.assertEqual(snapshot(self.db), before)
        self.confirm()
        self.assertEqual(self.count("trusted_agent_timezone_messages"), 2)

    def test_explicit_target_switch_closes_pending(self):
        self.send(self.preview, "preview")
        changed = self.different("ref_switch")
        changed["request"]["proposed_create"]["scheduled_time"] = {"time_basis": "utc", "utc_instant": NOW}
        self.send(changed, None, clarifies=command_id(self.preview["initiator"]))
        self.confirm(None)
        self.assertEqual(self.count("coordination_items"), 0)

    def test_ambiguous_or_nonexistent_time_returns_only_question(self):
        before = snapshot(self.db)
        for day in ("2027-03-28", "2027-10-31"):
            case = self.different("ref_" + day)
            case["request"]["proposed_create"]["scheduled_time"]["expression"].update(local_date=day, local_time="02:30:00")
            self.send(case, "time_unresolved")
        self.assertEqual(snapshot(self.db), before)

    def test_expiry_at_final_commit_sample_rolls_back(self):
        before = snapshot(self.db)
        reads = 0

        def clock():
            nonlocal reads
            if self.db.in_transaction and self.count("trusted_agent_timezone_links"):
                reads += 1
            return "2027-01-11T15:05:00Z" if reads >= 2 else NOW

        with patch.object(self.host, "now", side_effect=clock):
            self.send(self.immediate_subject(), "denied")
        self.assertGreaterEqual(reads, 2)
        self.assertEqual(snapshot(self.db), before)

    def test_expiry_at_preview_release(self):
        before = snapshot(self.db)

        def clock():
            if self.host.locked and not self.db.in_transaction:
                self.host.at = "2027-01-11T15:05:00Z"
            return self.host.at

        with patch.object(self.host, "now", side_effect=clock):
            self.send(self.preview, "denied")
        self.assertEqual(snapshot(self.db), before)

    def test_withdrawn_trip_invalidates_confirmation(self):
        self.send(self.preview, "preview")
        self.preference(2, {"kind": "withdraw_period", "period_id": "trip-1"})
        before = snapshot(self.db)
        self.confirm("stale_preview")
        self.assertEqual(snapshot(self.db), before)

    def test_materialized_work_and_every_write_boundary_roll_back(self):
        before = snapshot(self.db)
        self.immediate_subject()
        self.preview["request"]["proposed_create"]["materialization"] = {
            "mode": "bounded",
            "evaluated_at_utc": NOW,
            "limit": "10",
            "range": {"kind": "item_relative", "start_offset_seconds": "-7200", "end_offset_seconds": "1"},
        }
        for table in (
            "coordination_items",
            "coordination_item_versions",
            "item_subject_roles",
            "item_access_owners",
            "item_access_owner_revisions",
            "notification_policies",
            "work_instances",
            "audit_log",
            "command_receipts",
            "subject_timezone_resolutions",
            "trusted_agent_timezone_links",
            "trusted_agent_timezone_messages",
        ):
            with self.subTest(table):
                entry = self.different("ref_fault_" + table)
                self.db.execute(f"""CREATE TEMP TRIGGER fail_write AFTER INSERT ON {table}
                                    BEGIN SELECT RAISE(ABORT,'rollback test'); END""")
                try:
                    self.send(entry, "denied")
                finally:
                    self.db.execute("DROP TRIGGER fail_write")
                self.assertEqual(snapshot(self.db), before)
        self.send(self.preview, "created")
        self.assertEqual(self.count("work_instances"), 1)
        self.assertEqual(self.count("side_effect_attempts"), 0)

    def test_reopened_file_simultaneous_deliveries_create_at_most_once(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "candidate.db"
        with closing(connect(path)) as target:
            self.db.backup(target)
        barrier = Barrier(2)
        entry = self.immediate_subject()

        def dispatch():
            with closing(connect(path)) as db:
                host = SimulatedHost(db, entry["initiator"])
                adapter = PrivateAdapter(db, host, self.owner)
                barrier.wait(timeout=10)
                self.assertTrue(adapter.dispatch(Turn(entry["initiator"]), lambda _: canonical(entry)))
                return host.replies[0]

        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(dispatch) for _ in range(2)]
            self.assertCountEqual([c.result() for c in calls], [RESPONSES["created"], RESPONSES["replayed"]])
        with closing(connect(path)) as final:
            self.assertEqual(final.execute("SELECT COUNT(*) FROM coordination_items").fetchone()[0], 1)
            verify_schema(final, expected_version=27)

    def test_never_authorize_from_mapping_ambiguity_or_an_oversized_directory(self):
        original = self.host.selected
        for n in (2, 257):
            with self.subTest(n=n):
                self.host.selected = replace(original, mappings=original.mappings * n)
                self.send(self.different("ref_mapping_" + str(n)), None)
        self.assertEqual(self.count("trusted_agent_timezone_links"), 0)

    def test_strict_envelope_and_no_untrusted_diagnostics(self):
        before = snapshot(self.db)
        for key in ("duplicate", "oversize", "utf8", "wrong_id", "extra"):
            entry = self.different("ref_" + key)
            raw = canonical(entry)
            invalid = {
                "duplicate": b'{"confirmation":null,' + raw[1:],
                "oversize": b" " * 65536 + raw,
                "utf8": raw + b"\xff",
                "wrong_id": canonical(self.preview),
                "extra": canonical({**entry, "dry_run": True}),
            }
            with self.subTest(key), self.assertNoLogs():
                self.send(entry, "denied", raw=invalid[key])
                self.send(entry, None)
        self.assertEqual(snapshot(self.db), before)

    def test_mapped_but_unapproved_use_does_not_inherit_grant_from_requester(self):
        entry = self.immediate_subject()
        entry["request"]["proposed_create"]["scheduled_time"]["subject_id"] = "subject_caleb"
        self.send(entry, "denied")
        self.assertEqual(self.count("coordination_items"), 0)

    def test_confirmation_must_preserve_frozen_request_even_with_a_valid_old_guard(self):
        self.send(self.preview, "preview")
        self.host.at = CONFIRMED
        self.create["request"]["item"]["title"] = "Different title"
        self.send(self.create, "denied")
        self.confirm(None)
        self.assertEqual(self.count("coordination_items"), 0)
