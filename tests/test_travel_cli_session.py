"""Private trusted-CLI guard and lifecycle checks; all inputs are synthetic."""

import json
from contextlib import closing
from unittest.mock import patch

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from spine.commands.travel_cli import run
from spine.commands.travel_cli_session import initialize_session, locked_session
from spine.core.errors import SpineValidationError
from spine.ledger import connect
from spine.ledger import trusted_agent_travel_evidence as links
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.migrate import migrate_schema
from spine.ledger.preflight import current_schema_version
from spine.ledger.trusted_agent_travel_storage import MANAGE
from spine.web.history import record
from tests.test_travel_cli import TravelCliFixture, message, now
from tests.test_trusted_agent_travel_period_contracts import SCHEMAS, read


class TravelCliSessionTests(TravelCliFixture):
    def call(self, body, verb="propose"):
        return run(f"subject_timezone.travel.{verb}", str(self.path), str(self.config), json.dumps(body).encode())

    def decision(self, request, ticket, ref="ref_answer"):
        return {
            **message(ref),
            "original": request,
            "confirmation_token": ticket["confirmation_token"],
            "summary_handed_off_at_utc": ticket["issued_at_utc"],
            "decision": "approve",
        }

    @property
    def state(self):
        return self.config.with_name("session")

    def test_inclusive_range_retry_and_same_chat_correction_withdrawal(self):
        original = {
            **message("ref_arrival", -7),
            "person": "Lynn",
            "timezone": "America/Toronto",
            "start_date": "2035-01-10",
            "end_date_inclusive": "2035-01-17",
        }
        ticket = self.call(original)
        self.assertEqual(ticket, self.call(original))
        self.assertEqual(ticket["reply"]["change"]["end_exclusive"]["local_date"], "2035-01-18")
        self.counts(0)
        for private in ("Toronto", "Lynn", "ref_arrival", "ref_sender_b", ticket["confirmation_token"], "subject_anchor", "2035-01"):
            self.assertNotIn(private, self.state.read_text())
        receipt = self.call(self.decision(original, ticket), "decide")["reply"]
        self.assertEqual(receipt["outcome"], "receipt")
        self.counts(1)
        evidence = json.loads(self.db.execute("SELECT evidence_json FROM trusted_agent_travel_links").fetchone()[0])
        self.assertTrue(evidence["proposal"]["request"]["admission"]["binding"]["binding_id"].startswith("cli:"))
        period = self.request["instruction"]["period"]
        period["end"]["local_date"] = "2035-01-19"
        for verb, extra in (("correct_period", {"period": period}), ("withdraw_period", {})):
            edit = {**message(f"ref_{verb}"), "person": "Lynn", "instruction": {"kind": verb, "selector": receipt["receipt_ref"], **extra}}
            summary = self.call(edit)
            self.assertEqual(summary["reply"]["change"]["kind"], verb)
            receipt = self.call(self.decision(edit, summary, f"ref_ok_{verb}"), "decide")["reply"]
            self.assertEqual(receipt["outcome"], "receipt")
        self.assertEqual(self.db.execute("SELECT count(*) FROM subject_timezone_audit").fetchone()[0], 3)
        self.assertEqual(self.db.execute("SELECT count(*) FROM subject_timezone_periods WHERE status='live'").fetchone()[0], 0)

    def test_clarify_and_unusable_reference_never_issue_tokens(self):
        missing = {**self.request, "person": "Absent"}
        self.assertEqual(self.call(missing)["reply"]["field"], "person")
        bad = {**missing, **message("ref_unknown"), "instruction": {"kind": "withdraw_period", "selector": "T-" + "0" * 32}}
        reply = self.call(bad)
        self.assertEqual(reply["reply"]["outcome"], "unusable_reference")
        self.assertNotIn("confirmation_token", reply)
        for i, malformed in enumerate((42, "T-" + "0" * 32 + "\n")):
            bad["message_ref"] = f"ref_invalid_{i}"
            bad["instruction"]["selector"] = malformed
            self.assertEqual(self.call(bad), reply)
        self.counts(0)

    def test_preexisting_grant_entering_window_does_not_displace_selected_grant(self):
        later = now(120)
        with self.db:
            grant, receipt = self.db.execute("SELECT grant_id,command_receipt_id FROM access_grant_revisions").fetchone()
            self.db.execute(
                """INSERT INTO access_grants SELECT 'aaa',1,resource_kind,resource_id,1,'subject',
                grantee_subject_id,NULL,'active',?,NULL,created_by_command_id,grantor_subject_id FROM access_grants""",
                (later,),
            )
            self.db.execute("INSERT INTO access_grant_operations VALUES ('aaa',1,?)", (MANAGE,))
            record(self.db, "grant", "aaa", "pilot_operator", now(-10), receipt)
        self.assertLess("aaa", grant)
        preview = self.call(self.request)
        with patch("spine.commands.travel_cli_session.now", return_value=later):
            self.assertEqual(self.call(self.request), preview)
            answer = self.decision(self.request, preview)
            answer["occurred_at_utc"] = later
            self.assertEqual(self.call(answer, "decide")["reply"]["outcome"], "receipt")
        evidence = json.loads(self.db.execute("SELECT evidence_json FROM trusted_agent_travel_links").fetchone()[0])
        self.assertEqual(evidence["proposal"]["authority"]["grant_id"], grant)

    def test_selected_trip_superseded_before_confirmation_has_one_privacy_response(self):
        initial = self.decision(self.request, self.call(self.request))
        receipt = self.call(initial, "decide")["reply"]
        withdraw = {"kind": "withdraw_period", "selector": receipt["receipt_ref"]}
        first = {**message("ref_cancel1"), "person": "Lynn", "instruction": withdraw}
        second = {**first, **message("ref_cancel2"), "sender_ref": "ref_sender_a"}
        one = self.decision(first, self.call(first), "ref_answer1")
        two = {**self.decision(second, self.call(second), "ref_answer2"), "sender_ref": "ref_sender_a"}
        self.assertEqual(self.call(one, "decide")["reply"]["outcome"], "receipt")
        self.assertEqual(self.call(two, "decide")["reply"]["outcome"], "unusable_reference")
        self.assertEqual(self.db.execute("SELECT count(*) FROM subject_timezone_audit").fetchone()[0], 2)

    def test_supersession_prevents_late_decision_or_retargeted_reply(self):
        first = self.decision(self.request, self.call(self.request))
        replacement = {**self.request, **message("ref_new")}
        second = self.decision(replacement, self.call(replacement))
        for stale in (first, second):
            with self.assertRaises((KeyError, SpineValidationError)):
                self.call(stale, "decide")
        self.counts(0)
        self.assertEqual(self.call({**second, **message("ref_new_answer")}, "decide")["reply"]["outcome"], "receipt")
        self.counts(1)

    def test_origin_expiry_applies_even_with_fresh_decision(self):
        ticket = self.call(self.request)
        with patch("spine.commands.travel_cli_session.now", return_value=ticket["expires_at_utc"]):
            answer = self.decision(self.request, ticket)
            answer["occurred_at_utc"] = ticket["expires_at_utc"]
            with self.assertRaises((KeyError, SpineValidationError)):
                self.call(answer, "decide")
        self.counts(0)

    def test_lost_commit_result_cannot_reenter_writer(self):
        ticket = self.call(self.request)
        answer = self.decision(self.request, ticket)
        with patch.object(links, "persist", side_effect=RuntimeError("rollback")) as write:
            self.assertEqual(self.call(answer, "decide")["reply"]["outcome"], "denied")
            write.assert_called_once()
        with self.assertRaises(SpineValidationError):
            self.call(answer, "decide")
        self.counts(0)

    def test_missing_tampered_or_replaced_session_cannot_continue(self):
        answer = self.decision(self.request, self.call(self.request))
        with self.assertRaises(FileExistsError):
            initialize_session(str(self.config))
        original = self.state.read_text()
        self.state.write_text(original.replace('"rows":', '"extra":null,"rows":'))
        self.cli("travel decide", answer, reject=True)
        self.state.unlink()
        self.cli("travel decide", answer, reject=True)
        self.assertFalse(self.state.exists())
        initialize_session(str(self.config))
        self.cli("travel decide", answer, reject=True)
        self.counts(0)

    def test_changed_mapping_generation_or_private_mode_denies(self):
        answer = self.decision(self.request, self.call(self.request))
        self.config.chmod(0o644)
        self.cli("travel decide", answer, reject=True)
        self.config.chmod(0o600)
        cfg = json.loads(self.config.read_text())
        cfg["mappings"][1]["mapping_generation"] = "2"
        self.config.write_text(json.dumps(cfg))
        self.cli("travel decide", answer, reject=True)
        self.counts(0)

    def test_bounded_session_stops_at_capacity(self):
        with locked_session(str(self.config)) as session:
            for i in range(256):
                session.rows[str(i)] = {"expires": now(60)}
        self.cli("travel propose", self.request, reject=True)
        self.counts(0)

    def test_existing_ledger_only_no_public_schema_upgrade(self):
        self.path = self.path.with_name("public.sqlite")
        self.cli("travel propose", self.request, reject=True)
        self.assertFalse(self.path.exists())
        with closing(connect(self.path)) as db:
            migrate_schema(db, initialize_if_empty=True)
            self.assertEqual(current_schema_version(db), 25)
            config = json.loads(self.config.read_text())
            config["binding"]["ledger_instance_id"] = read_ledger_instance_id(db)
            config["state_path"] += "-public"
            self.config.write_text(json.dumps(config))
            initialize_session(str(self.config))
            before = list(db.iterdump())
            self.cli("travel propose", self.request, reject=True)
            self.assertEqual(list(db.iterdump()), before)
            self.assertEqual(current_schema_version(db), 25)

    def test_unrelated_revision_drift_requires_a_new_summary(self):
        first = self.decision(self.request, self.call(self.request))
        second = {
            **message("ref_else"),
            "sender_ref": "ref_sender_a",
            "person": "Lynn",
            "timezone": "America/Toronto",
            "start_date": "2035-02-01",
            "end_date_inclusive": "2035-02-03",
        }
        approved = {**self.decision(second, self.call(second), "ref_answer2"), "sender_ref": "ref_sender_a"}
        self.assertEqual(self.call(approved, "decide")["reply"]["outcome"], "receipt")
        with self.assertRaises(SpineValidationError):
            self.call(first, "decide")
        self.counts(1)

    def test_versioned_private_envelopes(self):
        schemas = (read(p) for p in SCHEMAS.rglob("*.schema.json"))
        registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in schemas if "$id" in s and "$schema" in s)
        document = read(SCHEMAS / "travel-cli.v1.schema.json")
        Draft202012Validator.check_schema(document)
        validator = Draft202012Validator(document, registry=registry, format_checker=FormatChecker())
        summary = self.call(self.request)
        answer = self.decision(self.request, summary)
        receipt = self.call(answer, "decide")
        for body in (
            self.request,
            summary,
            answer,
            receipt,
            {
                **message("ref_trip"),
                "person": "Lynn",
                "timezone": "America/Toronto",
                "start_date": "2035-01-10",
                "end_date_inclusive": "2035-01-17",
            },
        ):
            validator.validate(body)
        for bad in (
            {**self.request, "group_id": "group_family"},
            {**answer, "decision": "yes"},
            {**receipt, "confirmation_token": answer["confirmation_token"]},
        ):
            self.assertFalse(validator.is_valid(bad))
