"""SPINE-114 private command boundary, driven only by a synthetic bound host."""

import json
import unittest
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta
from unittest.mock import patch

from spine import timezones
from spine.commands.trusted_agent_travel import Handoff, PrivateTravelAdapter
from spine.core.canonical_json import canonical_json_bytes
from spine.core.errors import SpineValidationError
from spine.ledger.trusted_agent_travel_storage import verify_private_storage
from spine.services.subject_timezone_resolution import resolve_basis
from spine.services.trusted_agent_timezone_messages import TravelTurn, message_key
from spine.web import provisioning
from tests.test_subject_timezone_management import FIXTURES as ZONES
from tests.test_subject_timezone_resolution import DATE, basis
from tests.test_travel_storage_rehearsal import populated
from tests.test_trusted_agent_timezone_messages import origin
from tests.test_trusted_agent_travel_period_contracts import FIXTURES, read
from tests.travel_grant_rehearsal import _FIXTURE
from tests.travel_history_rehearsal import WIRE, _home, _people, verify_travel_history
from tests.travel_host import Host, send, setup_db, start
from tests.travel_storage_rehearsal import fresh_db, rows, upgrade

REPLIES = read(FIXTURES / "responses.json")
CASES = read(FIXTURES / "sequences.json")


def observation(admission, name, seconds):
    obs = admission["observation"]
    at = datetime.fromisoformat(obs["occurred_at_utc"]) + timedelta(seconds=seconds)
    return {**admission, "observation": {**obs, "message_ref": name, "occurred_at_utc": at.strftime("%Y-%m-%dT%H:%M:%SZ")}}


class PrivateTravelTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(ZONES.parent / "2026e"),)))
        self.link = deepcopy(WIRE["add"])
        self.req = self.link["proposal"]["request"]
        self.admission = self.req["admission"]
        self.db = self.enterContext(closing(setup_db()))
        self.host = Host(self.admission)
        self.owner, self.adapter = start(self.db, self.host)
        self.addCleanup(self.owner.disable)

    def test_exact_chained_receipts_current_resolution_and_replay(self):
        self.owner.disable()
        self.db = populated(self).db
        # The predecessor seeds schedules with 2026c. The new proposals pin
        # 2026e; reading historical claims must not reconvert them under it.
        self.enterContext(patch.object(timezones, "TZPATH", (str(ZONES.parent / "2026e"),)))
        upgrade(self.db)
        with self.db:
            _people(self.db)
            _home(self.db, 0, "Europe/Paris", "2026-12-31T12:00:00Z")
        self.owner, self.adapter = start(self.db, self.host)
        self.addCleanup(self.owner.disable)
        before = rows(self.db)
        self.assertTrue(before["work_instances"])
        for name in ("add", "correct", "unchanged", "withdraw"):
            if name == "unchanged":
                with self.db:
                    _home(self.db, 3, "Europe/London", "2027-01-03T12:00:00Z")
            link = WIRE[name]
            self.host.select(link["proposal"]["request"]["admission"])
            writes = self.db.total_changes
            self.assertTrue(send(self.adapter, link))
            self.assertEqual(self.host.replies[-1], REPLIES[name + "_summary"])
            self.assertEqual(self.db.total_changes, writes)
            with patch("spine.commands.trusted_agent_travel.secrets.token_hex", return_value=link["receipt_ref"][2:]):
                self.assertTrue(send(self.adapter, link, "approve"))
            self.assertEqual(self.host.replies[-1], REPLIES[name + "_receipt"])
            if name == "add":
                with self.db.atomic_command(write=False):
                    for date, instant in (("2027-01-12", "14:00:00"), ("2027-01-18", "08:00:00")):
                        answer = resolve_basis(self.db, basis({**DATE, "local_date": date}))
                        self.assertEqual(answer.resolved["utc_instant"], f"{date}T{instant}Z")
            writes = self.db.total_changes
            with patch("spine.ledger.subject_timezone_mutations.prepare", side_effect=AssertionError):
                for kind in (None, "approve"):
                    self.assertTrue(send(self.adapter, link, kind))
                    self.assertEqual(self.host.replies[-1], {**REPLIES[name + "_receipt"], "outcome": "historical_receipt"})
            self.assertEqual(self.db.total_changes, writes)
        with self.db.atomic_command(write=False):
            verify_private_storage(self.db)
            verify_travel_history(self.db)
        after = rows(self.db)
        for table in set(before) - {
            "subject_timezone_revisions",
            "subject_timezone_periods",
            "subject_timezone_period_revisions",
            "subject_timezone_audit",
            "command_receipts",
            "trusted_agent_travel_links",
            "trusted_agent_timezone_messages",
        }:
            self.assertEqual(before[table], after[table], table)

    def test_no_confirmation_without_exact_question_or_summary_handoff(self):
        for index, (mode, route, payload, expected) in enumerate(CASES["handoffs"]):
            for question in (False, True):
                with self.subTest(mode=mode, route=route, payload=payload, question=question):
                    name = f"ref_test_{index}_{int(question)}"
                    origin = observation(self.admission, name, 0)
                    request = {**self.req, "admission": origin}
                    if question:
                        request.pop("target_subject_id")
                    self.host.at = origin["observation"]["occurred_at_utc"]

                    def simulate(destination, reply, *, mode=mode, route=route, payload=payload):
                        self.assertFalse(self.db.in_transaction)
                        if mode != "success":
                            return None
                        sent = list(destination)
                        if route != "original":
                            sent[["other_integration", "other_conversation", "other_audience"].index(route)] = "ref_other"
                        return Handoff(tuple(sent), reply if payload == "exact" else {}, self.host.at)

                    with patch.object(self.host, "handoff", simulate):
                        delivered = self.adapter.dispatch(TravelTurn(origin), lambda _, req=request: canonical_json_bytes(req))
                    self.assertEqual(delivered, expected)
                    follow = observation(origin, name + "_next", 0)
                    turn = TravelTurn(follow, "answer" if question else "decline", message_key(origin["observation"]))
                    build = (lambda _, obs=follow: canonical_json_bytes({**self.req, "admission": obs})) if question else None
                    self.assertEqual(self.adapter.dispatch(turn, build), expected)
        self.assertFalse(self.db.execute("SELECT 1 FROM trusted_agent_travel_links").fetchone())

    def test_restart_manifest_and_route_gates(self):
        with closing(fresh_db()) as old, self.assertRaises(SpineValidationError):
            PrivateTravelAdapter(old, self.host, self.owner)
        with patch.object(self.host, "selected", replace(self.host.selected, audience_ref="ref_other")):
            self.assertFalse(send(self.adapter, self.link))
        self.assertFalse(self.host.replies)
        self.assertFalse(send(self.adapter, self.link, "approve"))
        self.db.execute("DROP TRIGGER travel_link_insert")
        with self.assertRaises(SpineValidationError):
            PrivateTravelAdapter(self.db, self.host, self.owner)

    def test_older_provisioning_cannot_revoke_or_reveal_the_agent_grant(self):
        for version in ("v1", "v2"):
            request = {**_FIXTURE["revoke"], "contract_version": "spine.trusted-web-provisioning." + version}
            realm = request.pop("realm_id")
            result = provisioning.plan(self.db, request, realm=realm)
            self.assertEqual(result["references"], [])
            self.assertEqual(result["conflicts"], [{"code": "missing_reference", "operation_path": "/grants/0"}])

    def test_sender_and_exact_link_not_group_recency(self):
        other = deepcopy(self.admission)
        other["requester"].update(subject_id="subject_jo", sender_ref="ref_other")
        other["observation"]["sender_ref"] = "ref_other"
        self.host.selected = replace(self.host.selected, mappings=(*self.host.selected.mappings, other["requester"]))
        self.assertTrue(send(self.adapter, self.link))
        first = message_key(self.admission["observation"])
        second = observation(self.admission, "ref_second", 1)
        self.assertTrue(self.adapter.dispatch(TravelTurn(second), lambda _: canonical_json_bytes({**self.req, "admission": second})))
        self.host.at = "2027-01-01T16:01:00Z"
        for index, (source, kind, key) in enumerate(
            (
                (other, "approve", first),
                (self.admission, "approve", None),
                (self.admission, "forward", first),
            )
        ):
            obs = observation(source, f"ref_bad_{index}", 55)
            self.assertFalse(self.adapter.dispatch(TravelTurn(obs, kind, key)))
        self.assertTrue(send(self.adapter, self.link, "decline"))
        self.assertEqual(self.host.replies[-1], REPLIES["declined"])
        self.assertFalse(self.adapter.dispatch(TravelTurn(observation(self.admission, "ref_retry", 60), "approve", first)))
        last = TravelTurn(observation(self.admission, "ref_confirm_second", 60), "approve", message_key(second["observation"]))
        self.assertTrue(self.adapter.dispatch(last))
        self.assertEqual(self.host.replies[-1]["outcome"], "receipt")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM trusted_agent_travel_links").fetchone()[0], 1)

    def test_answer_or_amendment_needs_a_new_summary_and_uses_its_own_deadline(self):
        for index, (case, mode, when, confirm, action, result) in enumerate(CASES["link_cases"]):
            with self.subTest(case=case):
                self.exercise_link(index, mode, when, confirm, action, result)

    def exercise_link(self, index, mode, when, confirm, action, result):
        # A fresh synthetic ledger per timeline, including the same initial message.
        self.owner.disable()
        db = self.enterContext(closing(setup_db()))
        host = Host(self.admission)
        self.owner, adapter = start(db, host)
        self.addCleanup(self.owner.disable)
        host.at = self.admission["observation"]["occurred_at_utc"]
        initial = deepcopy(self.req)
        if mode == "answer":
            initial["instruction"]["period"].pop("end")
        self.assertTrue(adapter.dispatch(TravelTurn(self.admission), lambda _: canonical_json_bytes(initial)))
        self.assertEqual(host.replies[-1]["outcome"], "clarify" if mode == "answer" else "summary")
        obs = observation(self.admission, "ref_answer_" + str(index), when)
        host.at = max(host.at, obs["observation"]["occurred_at_utc"])
        turn = TravelTurn(obs, mode, message_key(self.admission["observation"]))
        revised = deepcopy(self.req)
        revised["admission"] = obs
        revised["instruction"]["period"]["end"]["local_date"] = "2027-01-19"
        explicit = []

        def build(previous):
            explicit.append(previous)
            return canonical_json_bytes(revised)

        delivered = adapter.dispatch(turn, build)
        self.assertFalse(db.execute("SELECT 1 FROM trusted_agent_travel_links").fetchone())
        if result == "unlinked":
            self.assertFalse(delivered)
            self.assertEqual(explicit, [])
            return
        self.assertTrue(delivered)
        self.assertEqual(explicit, [{k: initial[k] for k in ("instruction", "target_subject_id")}])
        self.assertEqual(host.replies[-1]["outcome"], "summary")
        self.assertFalse(adapter.dispatch(turn, build))
        self.assertEqual(len(explicit), 1)
        if confirm is None:
            return
        decision = observation(self.admission, "ref_final", confirm)
        host.at = decision["observation"]["occurred_at_utc"]
        delivered = adapter.dispatch(TravelTurn(decision, action, message_key(obs["observation"])))
        self.assertEqual(delivered, result != "expired")
        self.assertEqual(db.execute("SELECT count(*) FROM trusted_agent_travel_links").fetchone()[0], int(result == "commit"))
        if result == "commit":
            self.assertEqual(host.replies[-1]["change"]["end_exclusive"]["local_date"], "2027-01-19")
        if result == "declined":
            self.assertEqual(host.replies[-1], REPLIES["declined"])

    def test_supplied_invalid_selector_precedes_malformed_edit_or_missing_person(self):
        self.host.at = self.link["action_timestamp_utc"]
        before = self.db.total_changes
        for index, value in enumerate((42, None, "T-" + "0" * 32 + "\n", {}, [])):
            with self.subTest(selector=value):
                source = observation(self.admission, f"ref_wrong_{index}", 1)
                malformed = {"kind": "withdraw_period", "selector": value, "period": 1}
                raw = json.dumps({"admission": source, "instruction": malformed, "contract_version": self.req["contract_version"]}).encode()
                self.assertTrue(self.adapter.dispatch(TravelTurn(source), lambda _, raw=raw: raw))
                self.assertEqual(self.host.replies[-1], REPLIES["refusal"])
                answer = observation(self.admission, f"ref_continue_{index}", 2)
                self.assertFalse(self.adapter.dispatch(TravelTurn(answer, "answer", message_key(source["observation"]))))
        self.assertEqual(before, self.db.total_changes)

    def test_bare_approval_cannot_choose_between_scheduling_and_travel(self):
        self.assertTrue(send(self.adapter, self.link))
        preview = origin("ref_schedule")
        preview["origin"].update({**self.admission["observation"], "message_ref": "ref_schedule"})
        preview["requester"] = self.admission["requester"]
        preview["binding"].update(
            integration_ref=preview["origin"]["integration_ref"],
            conversation_ref=preview["origin"]["conversation_ref"],
            binding_id="ref_separate_scheduling_binding",
        )
        with self.owner.admit(preview, now=self.host.now, lookup=lambda key: None) as claim:
            claim.remember({"preview": True})
        self.host.at = self.link["action_timestamp_utc"]
        ambiguous = observation(self.admission, "ref_ambiguous", 55)
        self.assertFalse(self.adapter.dispatch(TravelTurn(ambiguous, "approve")))
        self.assertFalse(self.db.execute("SELECT 1 FROM trusted_agent_travel_links").fetchone())
        self.assertTrue(send(self.adapter, self.link, "approve"))
        self.assertEqual(self.host.replies[-1]["outcome"], "receipt")

    def test_shared_slots_close_across_lanes_and_preserve_future_watermark(self):
        self.host.at = "2027-01-01T16:00:15Z"

        def schedule(name):
            initiator = origin(name)
            initiator["origin"]["occurred_at_utc"] = self.host.at
            return self.owner.admit(initiator, now=self.host.now, lookup=lambda key: None)

        with schedule("ref_scheduling"):
            pass
        candidate = observation(self.admission, "ref_scheduling", 15)
        self.assertFalse(self.adapter.dispatch(TravelTurn(candidate)))
        self.assertTrue(send(self.adapter, self.link))
        with self.assertRaises(SpineValidationError), schedule("ref_trip0_origin"):
            self.fail("pending travel claim was reused")
        for n in range(254):
            with schedule("ref_schedule_" + str(n)):
                pass
        self.assertFalse(self.adapter.dispatch(TravelTurn(observation(self.admission, "ref_overflow", 15))))
        self.assertFalse(self.adapter.dispatch(TravelTurn(observation(self.admission, "ref_future", 120))))
        self.assertEqual(self.owner.watermark, "2027-01-01T16:02:00Z")
        self.owner.disable()
        self.assertFalse(send(self.adapter, self.link, "approve"))

    def test_disclosure_before_conflict_and_no_current_state_in_historical_receipt(self):
        self.assertTrue(send(self.adapter, self.link))
        self.assertTrue(send(self.adapter, self.link, "approve"))
        saved = self.host.replies[-1]
        with self.db:
            _home(self.db, 2, "Europe/London", "2027-01-01T16:01:02Z")
            self.db.execute("UPDATE ledger_access_state SET access_epoch=11")
        self.host.at = "2027-01-01T16:01:03Z"
        self.assertTrue(send(self.adapter, self.link))
        self.assertEqual(self.host.replies[-1], {**saved, "outcome": "historical_receipt"})
        self.req["instruction"]["period"]["timezone"] = "Europe/Paris"
        self.assertTrue(send(self.adapter, self.link))
        self.assertEqual(self.host.replies[-1], REPLIES["conflict"])
        with self.db:
            self.db.execute("UPDATE subjects SET display_name='Private' WHERE subject_id='subject_lynn'")
        self.assertTrue(send(self.adapter, self.link))
        self.assertEqual(self.host.replies[-1], REPLIES["denied"])
