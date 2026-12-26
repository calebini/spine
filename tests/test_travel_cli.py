"""SPINE-114: one trusted Anchor interaction spans independent spine-command processes."""

import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import spine
from spine import timezones
from spine.commands.subject_timezone_admission import Admission
from spine.commands.subject_timezones import ManagementAccess
from spine.commands.travel_cli_session import initialize_session
from spine.core.trusted_agent_travel_contracts import validate
from spine.ledger import connect
from spine.ledger.trusted_agent_travel_storage import verify_private_storage
from spine.runtime.travel_pilot_fixture import create_fixture
from spine.web.travel_provisioning import CONTRACT, TravelProvisioning

ZONES = Path(__file__).resolve().parent / "fixtures" / "timezones" / "2026e"
CONFIG = "SPINE_TRAVEL_CLI_CONFIG"


def now(seconds=0):
    return (datetime.now(UTC) + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def message(ref, seconds=0):
    return {
        "contract_version": "spine.travel-cli.v1",
        "conversation_ref": "ref_testroom",
        "sender_ref": "ref_sender_b",
        "message_ref": ref,
        "occurred_at_utc": now(seconds),
    }


def proposal():
    zone = "America/Toronto"

    def midnight(day):
        return {
            "kind": "zoned_local",
            "local_date": day,
            "local_time": "00:00:00",
            "timezone": zone,
            "timezone_database_version": timezones.capture_zone(zone).version,
        }

    period = {"timezone": zone, "start": midnight("2035-01-10"), "end": midnight("2035-01-18")}
    return {**message("ref_request", -5), "person": "Lynn", "instruction": {"kind": "add_period", "period": period}}


class TravelCliFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source, cls.selected = create_fixture(now(-1200))
        cls.source = cls.enterClassContext(closing(source))

    def setUp(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(ZONES),)))
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = root / "synthetic.sqlite"
        self.config = root / "config.json"
        with closing(connect(self.path)) as copy:
            self.source.backup(copy)
        self.db = self.enterContext(closing(connect(self.path)))
        self.db.enable_recurring_tasks()
        self.binding = self.selected.binding
        config = {
            "contract_version": "spine.travel-cli-config.v1",
            "binding": self.binding,
            "audience_ref": self.selected.audience_ref,
            "mappings": list(self.selected.mappings),
            "secret_hex": "12" * 32,
            "state_path": str(root / "session"),
            "started_at_utc": now(-1100),
        }
        self.config.write_text(json.dumps(config))
        self.config.chmod(0o600)
        initialize_session(str(self.config))
        self.request = proposal()

    def cli(self, op, request, *, configured=True, reject=False):
        env = {
            "PYTHONPATH": str(Path(spine.__file__).resolve().parents[1]),
            "PYTHONTZPATH": str(ZONES),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if configured:
            env[CONFIG] = str(self.config)
        command = [sys.executable, "-m", "spine.commands.cli", "--db", str(self.path), "--openclaw-whatsapp", "subject_timezone"]
        result = subprocess.run([*command, *op.split()], input=json.dumps(request), capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(result.stderr, "")
        response = json.loads(result.stdout)
        self.assertEqual(result.returncode == 0, response["ok"])
        self.assertNotIn("subject_anchor", result.stdout)
        self.assertNotIn(self.binding["ledger_instance_id"], result.stdout)
        if response["ok"]:
            validate("safe-response", response["reply"])
        if reject:
            self.assertNotIn("confirmation_token", response)
            if response["ok"]:
                self.assertIn(response["reply"]["outcome"], ("denied", "conflict"))
        else:
            self.assertTrue(response["ok"], response)
        return response

    def counts(self, n):
        for table, expected in (
            ("subject_timezone_periods", n),
            ("subject_timezone_audit", n),
            ("trusted_agent_travel_links", n),
            ("trusted_agent_timezone_messages", 2 * n),
        ):
            self.assertEqual(self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], expected, table)

    def prepare(self, decision="approve"):
        response = self.cli("travel propose", self.request)
        self.assertEqual(response["reply"]["outcome"], "summary")
        self.assertEqual(response["reply"]["change"]["person"], "Lynn")
        self.assertNotIn(response["confirmation_token"], json.dumps(response["reply"]))
        self.counts(0)
        return {
            **message("ref_decision"),
            "original": self.request,
            "confirmation_token": response["confirmation_token"],
            "summary_handed_off_at_utc": response["issued_at_utc"],
            "decision": decision,
        }


class TravelCliTests(TravelCliFixture):
    def test_exact_approval_and_retry_across_processes(self):
        decision = self.prepare()
        receipt = self.cli("travel decide", decision)["reply"]
        self.assertEqual(receipt["outcome"], "receipt")
        self.assertEqual(receipt["result"], "changed")
        retry = self.cli("travel decide", decision)["reply"]
        self.assertEqual(retry, {**receipt, "outcome": "historical_receipt"})
        self.counts(1)
        self.assertEqual(
            tuple(self.db.execute("SELECT subject_id,start_utc,end_utc FROM subject_timezone_periods").fetchone()),
            ("subject_lynn", "2035-01-10T05:00:00Z", "2035-01-18T05:00:00Z"),
        )
        self.assertEqual(
            tuple(self.db.execute("SELECT actor_subject_id,authority FROM subject_timezone_audit").fetchone()),
            ("subject_anchor", "trusted_agent_travel"),
        )
        evidence = json.loads(self.db.execute("SELECT evidence_json FROM trusted_agent_travel_links").fetchone()[0])
        self.assertEqual(evidence["approval"]["summary_handed_off_at_utc"], decision["summary_handed_off_at_utc"])
        self.assertIs(evidence["approval"]["admission"]["requester"]["verified"], False)
        with self.db.atomic_command(write=False):
            verify_private_storage(self.db)

    def test_decline_and_retries_cannot_become_approval(self):
        decline = self.prepare("decline")
        self.assertEqual(self.cli("travel decide", decline)["reply"]["outcome"], "declined")
        self.cli("travel decide", {**decline, "decision": "approve"}, reject=True)
        self.cli("travel decide", {**decline, **message("ref_late"), "decision": "approve"}, reject=True)
        self.counts(0)

    def test_overlapping_senders_only_decide_their_own_summary(self):
        approval = self.prepare()
        second = {
            **message("ref_other_request"),
            "sender_ref": "ref_sender_a",
            "person": "Caleb",
            "timezone": "America/Toronto",
            "start_date": "2035-01-10",
            "end_date_inclusive": "2035-01-17",
        }
        response = self.cli("travel propose", second)
        change = response["reply"]["change"]
        self.assertEqual(change["person"], "Caleb")
        self.assertEqual(change["end_exclusive"]["local_date"], "2035-01-18")
        crossed = {**approval, **message("ref_crossed"), "confirmation_token": response["confirmation_token"]}
        self.cli("travel decide", crossed, reject=True)
        decline = {
            **message("ref_other_decision"),
            "sender_ref": second["sender_ref"],
            "original": second,
            "confirmation_token": response["confirmation_token"],
            "summary_handed_off_at_utc": response["issued_at_utc"],
            "decision": "decline",
        }
        self.assertEqual(self.cli("travel decide", decline)["reply"]["outcome"], "declined")
        self.counts(0)
        self.assertEqual(self.cli("travel decide", approval)["reply"]["outcome"], "receipt")
        self.counts(1)

    def test_concurrent_duplicate_approvals_use_one_receipt(self):
        decision = self.prepare()
        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = [pool.submit(self.cli, "travel decide", decision) for _ in range(2)]
            replies = [attempt.result()["reply"] for attempt in attempts]
        self.assertCountEqual([reply["outcome"] for reply in replies], ("receipt", "historical_receipt"))
        self.assertEqual(replies[0]["receipt_ref"], replies[1]["receipt_ref"])
        self.counts(1)

    def test_unrelated_or_mutated_decision_is_not_consent(self):
        approval = self.prepare()
        changed = deepcopy(self.request)
        changed["instruction"]["period"]["end"]["local_date"] = "2035-01-20"
        faults = (
            {"sender_ref": "ref_sender_a"},
            {"conversation_ref": "ref_elsewhere"},
            {"confirmation_token": "0" * len(approval["confirmation_token"])},
            {"summary_handed_off_at_utc": self.request["occurred_at_utc"]},
            {"original": changed},
        )
        for i, patch_fields in enumerate(faults):
            with self.subTest(field=next(iter(patch_fields))):
                self.cli("travel decide", {**approval, **message(f"ref_bad_{i}"), **patch_fields}, reject=True)
                self.counts(0)

    def test_not_a_general_timezone_management_surface(self):
        self.cli("travel propose", self.request, configured=False, reject=True)
        self.cli("travel propose", {**self.request, "actor_subject_id": "pilot_operator"}, reject=True)
        self.cli("travel propose", {**self.request, **message("ref_expired", -901)}, reject=True)
        home = {"kind": "set_home", "timezone": "Europe/Paris"}
        self.cli("travel propose", {**self.request, **message("ref_home"), "instruction": home}, reject=True)
        self.cli("update", self.request, reject=True)
        self.counts(0)

    def test_revocation_after_summary(self):
        approval = self.prepare()
        actor = "pilot_operator"
        ledger = self.binding["ledger_instance_id"]
        operator = TravelProvisioning(self.db, Admission(ledger, ManagementAccess(actor, trusted_operator=True)), now=now)
        epoch = str(self.db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0])
        grant = self.db.execute("SELECT grant_id FROM access_grants").fetchone()[0]
        common = {"contract_version": CONTRACT, "expected_access_epoch": epoch}
        plan = operator.plan(
            {
                **common,
                "ledger_id": ledger,
                "realm_id": self.binding["realm_id"],
                "grants": [{"operation": "revoke", "grant_id": grant, "expected_revision": "1"}],
            }
        )
        operator.apply({**common, "plan": plan, "actor_subject_id": actor, "command_id": "revoke-cli", "action_timestamp_utc": now()})
        self.cli("travel decide", approval, reject=True)
        self.counts(0)
