"""SPINE-113 contract checks: synthetic vectors only, no Spine, adapter, or ledger."""

import hashlib
import hmac
import json
import unittest
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "contracts/schemas"
CONTRACT = json.loads((ROOT / "contracts/trusted-agent-timezones.v1.json").read_text())
FIXTURES = ROOT / CONTRACT["fixture_directory"]


def load(path):
    return json.loads(path.read_text())


def canonical(facts):
    # Synthetic vectors use ASCII strings, booleans and null, never JSON numbers.
    return json.dumps(facts, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def digest(facts):
    return hashlib.sha256(canonical(facts)).hexdigest()


def command_id(initiator):
    binding, origin = initiator["binding"], initiator["origin"]
    return "tzchat_" + digest(
        [
            "spine.trusted-agent-timezone-command.v1",
            binding["ledger_instance_id"],
            origin["integration_ref"],
            origin["conversation_ref"],
            origin["message_ref"],
        ]
    )


def semantic(proposal):
    # Single assignee and single direct policy are already normalized in these vectors.
    return {**proposal, "command": "schedule.create", "action_timestamp_utc": proposal["created_at_utc"]}


def synthetic_guard(initiator, proposal, resolved, reference=None):
    ledger = initiator["binding"]["ledger_instance_id"]
    scope = ["spine.subject-timezone-keys.v1", "subject_timezone.resolve", ledger, "fixture", "1", "32"]
    key = hmac.digest(bytes(32), canonical(scope), "sha256")
    facts = {
        "initiator": initiator,
        "intent": semantic(proposal),
        "preference_revision": "2",
        "target_period": ["trip-1", "2"],
        "resolved": resolved,
        "reference_period": ["trip-1", "2"] if reference else None,
        "reference_conversion": reference,
    }
    assert set(facts) == set(CONTRACT["correlation"]["guard_facts"])
    return "tzp1." + hmac.digest(key, canonical(facts), "sha256").hex()


def same_source(call, pinned):
    """Source and attribution only: body equality is NOT a disclosure gate."""
    actor = call["initiator"]
    origin, binding, requester = actor["origin"], actor["binding"], actor["requester"]
    proposal = call["request"].get("proposed_create", call["request"])
    if not (
        actor == pinned["initiator"]
        and proposal["actor_subject_id"] == binding["agent_subject_id"]
        and proposal["command_id"] == command_id(actor)
        and all(binding[k] == origin[k] for k in ("integration_ref", "conversation_ref"))
        and origin["sender_ref"] == requester["sender_ref"]
    ):
        return False
    follow = call["confirmation"]
    if follow is None:
        return call["command"] == "subject_timezone.resolve" or actor["instruction"] == "schedule"
    message = follow["observation"]
    return (
        follow["binding_id"] == binding["binding_id"]
        and follow["binding_generation"] == binding["generation"]
        and follow["requester"] == requester
        and follow["confirms_command_id"] == proposal["command_id"]
        and all(message[k] == origin[k] for k in ("integration_ref", "conversation_ref", "sender_ref"))
        and message["message_ref"] != origin["message_ref"]
        and 0
        <= (datetime.fromisoformat(message["occurred_at_utc"]) - datetime.fromisoformat(origin["occurred_at_utc"])).total_seconds()
        < CONTRACT["limits"]["retry_seconds"]
    )


def matches_pending(call, preview):
    proposal = call["request"].get("proposed_create", call["request"])
    origin = preview["initiator"]["origin"]
    expression = proposal["scheduled_time"]["expression"]
    if expression["kind"] == "relative_day" and expression["reference_utc"] != origin["occurred_at_utc"]:
        return False
    return (
        same_source(call, preview)
        and proposal["created_at_utc"] == origin["occurred_at_utc"]
        and proposal["delivery"]["recipient_group_id"] == preview["initiator"]["binding"]["owner_group_id"]
        and {k: v for k, v in proposal.items() if k != "preview_guard"} == preview["request"]["proposed_create"]
    )


def prior_outcome(call, link, *, disclosure):
    """Already-validated stored receipt; disclosure includes all current checks."""
    request = call["request"]
    if not (
        same_source(call, link)
        and call["confirmation"] == link["confirmation"]
        and request["command_id"] == link["command_id"]
        and disclosure
    ):
        return "denied"
    intent = semantic({k: v for k, v in request.items() if k != "preview_guard"})
    return "replayed" if digest(intent) == link["semantic_facts_hash"] else "conflict"


class TrustedAgentTimezoneContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        docs = [load(p) for p in SCHEMAS.rglob("*.schema.json")]
        cls.registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in docs if "$id" in s and "$schema" in s)
        cls.wire = load(FIXTURES / "wire.json")
        cls.responses = load(FIXTURES / "responses.json")
        cls.sequences = load(FIXTURES / "sequences.json")

    def validator(self, name):
        path = ROOT / CONTRACT["schema_directory"] / CONTRACT["schemas"].get(name, name)
        file, _, pointer = str(path).partition("#")
        uri = load(Path(file))["$id"] + ("#" + pointer if pointer else "")
        return Draft202012Validator({"$ref": uri}, registry=self.registry, format_checker=FormatChecker())

    def test_ratified_source_only_and_offline_inventory(self):
        self.assertEqual(CONTRACT["status"], "ratified_source_only")
        self.assertEqual(CONTRACT["ratified"], "2026-12-21")
        self.assertFalse(CONTRACT["runtime_verified"])
        self.assertFalse(CONTRACT["enabled_by_default"])
        self.assertEqual(set(CONTRACT["commands"]), {"subject_timezone.resolve", "schedule.create"})
        self.assertEqual(set(CONTRACT["fixtures"]), {p.name for p in FIXTURES.glob("*.json")})
        files = list((ROOT / CONTRACT["schema_directory"]).glob("*.schema.json"))
        self.assertEqual(set(CONTRACT["schemas"].values()), {p.name for p in files})
        for path in files:
            schema = load(path)
            Draft202012Validator.check_schema(schema)
            self.assertEqual(schema["$id"], "https://cortext.local/spine/" + str(path.relative_to(ROOT)))
        base = load(ROOT / CONTRACT["base_contract"])
        self.assertEqual(base["status"], "implemented_trusted_local")
        self.assertTrue(CONTRACT["commands"].keys() <= base["commands"].keys())
        self.assertEqual(
            CONTRACT["limits"],
            {"retry_seconds": 900, "max_source_messages_per_ledger": 256, "max_mappings_per_binding": 256, "max_dispatch_bytes": 65536},
        )

    def test_released_schemas_and_private_only_links(self):
        for name in ("preview", "create", "immediate_preview", "immediate_create"):
            call = self.wire[name]
            with self.subTest(name=name):
                self.validator("dispatch").validate(call)
                self.validator("initiator").validate(call["initiator"])
                self.assertEqual(call["request"]["contract_version"], CONTRACT["commands"][call["command"]]["inner_contract"])
                self.assertLessEqual(len(canonical(call)), CONTRACT["limits"]["max_dispatch_bytes"])
                self.assertTrue(matches_pending(call, self.wire["immediate_preview" if name.startswith("immediate") else "preview"]))
        self.validator("restricted_link").validate(self.wire["link"])
        self.validator("../subject-timezones/resolution-evidence.v1.schema.json").validate(self.wire["evidence"])
        self.validator("../subject-timezones/commands.v1.schema.json#/$defs/resolveResponse").validate(self.wire["private_answer"])
        self.validator("../subject-timezones/commands.v1.schema.json#/$defs/instant").validate(self.wire["reference_conversion"])

    def test_one_fault_wire_mutations(self):
        cases = load(FIXTURES / "invalid.json")
        self.assertEqual(len(cases), len({case[0] for case in cases}))
        for label, name, path, *replacement in cases:
            with self.subTest(case=label):
                sample = deepcopy(self.wire[name])
                obj = sample
                for field in path[:-1]:
                    obj = obj[field]
                if replacement:
                    (obj[path[-1]],) = replacement
                else:
                    del obj[path[-1]]
                validator = self.validator("restricted_link" if name == "link" else "dispatch")
                self.assertFalse(validator.is_valid(sample))

    def test_projection_is_closed_and_matches_the_private_answer(self):
        release = self.validator("release")
        self.assertEqual(
            set(self.responses),
            {"preview", "created", "replayed", "denied", "date_required", "time_unresolved", "stale_preview", "conflict"},
        )
        for outcome, response in self.responses.items():
            release.validate(response)
            self.assertEqual(response["outcome"], outcome)
            fields = {"ok", "outcome", "response_contract"}
            if response["ok"]:
                fields.update({"time_basis", "local_date", "local_time", "item_type"})
                self.assertEqual(response["time_basis"], "requested_subject_local")
                self.assertEqual(response["item_type"], self.wire["create"]["request"]["item"]["item_type"])
                for key in ("local_date", "local_time"):
                    self.assertEqual(response[key], self.wire["evidence"]["resolved"][key])
            self.assertEqual(set(response), fields)
            for key in (
                "timezone",
                "utc_instant",
                "offset_seconds",
                "requester",
                "title",
                "preview_guard",
                "message",
                "raw_receipt",
                "subject_id",
                "time_source",
                "details",
            ):
                self.assertFalse(release.is_valid({**response, key: "private"}))
        for key, bad in (
            ("local_date", "2027-02-29"),
            ("local_time", "09:00:00Z"),
            ("local_time", "09:00:00\n"),
            ("time_basis", "America/Toronto"),
            ("ok", False),
        ):
            self.assertFalse(release.is_valid({**self.responses["preview"], key: bad}))
        for sample in self.wire.values():
            self.assertFalse(release.is_valid(sample))

    def test_confirmed_and_immediate_guards(self):
        for prefix in ("", "immediate_"):
            preview = self.wire[prefix + "preview"]
            proposal = preview["request"]["proposed_create"]
            initiator = preview["initiator"]
            resolved = self.wire["private_answer"]["resolved"]
            ref = self.wire["reference_conversion"] if prefix else None
            expected = synthetic_guard(initiator, proposal, resolved, ref)
            self.assertEqual(self.wire[prefix + "create"]["request"]["preview_guard"], expected)
            if not prefix:
                self.assertEqual(expected, self.wire["private_answer"]["preview_guard"])
            else:
                self.assertEqual(ref["utc_instant"], proposal["scheduled_time"]["expression"]["reference_utc"])
            for component, field in (
                ("binding", "generation"),
                ("binding", "owner_group_id"),
                ("origin", "message_ref"),
                ("requester", "mapping_generation"),
                ("requester", "subject_id"),
            ):
                changed = deepcopy(initiator)
                changed[component][field] += "2"
                self.assertNotEqual(expected, synthetic_guard(changed, proposal, resolved, ref))
            self.assertNotEqual(expected, synthetic_guard(initiator, proposal, {**resolved, "timezone": "Europe/Paris"}, ref))
            self.assertNotEqual(expected, synthetic_guard(initiator, {**proposal, "people": {"assignees": []}}, resolved, ref))
        for answer in (self.wire["private_answer"]["resolved"], self.wire["reference_conversion"]):
            local = datetime.fromisoformat(answer["utc_instant"]).astimezone(ZoneInfo("America/Toronto"))
            self.assertEqual(local.strftime("%Y-%m-%dT%H:%M:%S"), answer["local_date"] + "T" + answer["local_time"])
            self.assertEqual(local.utcoffset().total_seconds(), int(answer["offset_seconds"]))

    def test_persisted_identity_cross_checks(self):
        create, link, evidence = (self.wire[key] for key in ("create", "link", "evidence"))
        proposal = self.wire["preview"]["request"]["proposed_create"]
        self.assertEqual(link["semantic_facts_hash"], digest(semantic(proposal)))
        self.assertEqual(evidence["requested_basis"], proposal["scheduled_time"])
        self.assertEqual(evidence["resolved"], self.wire["private_answer"]["resolved"])
        self.assertEqual(evidence["command_id"], link["command_id"])
        self.assertEqual(link["command_id"], proposal["command_id"])
        for k in ("initiator", "confirmation"):
            self.assertEqual(link[k], create[k])
        for k in ("actor_subject_id", "executor_subject_id"):
            self.assertEqual(link[k], proposal["actor_subject_id"])
            self.assertNotEqual(link[k], link["initiator"]["requester"]["subject_id"])
        for name, path, actual in (("command_receipt", "/", link["command_receipt_id"]), ("item", "/item", evidence["item_id"])):
            self.assertEqual(
                actual,
                name
                + "_"
                + digest(
                    {
                        "command": "schedule.create",
                        "command_id": link["command_id"],
                        "derivation_version": "spine.command-id.v1",
                        "request_path": path,
                        "row_role": name,
                    }
                ),
            )

    def test_repeated_delivery_is_not_a_new_instruction(self):
        actor = self.wire["create"]["initiator"]
        for component, field in (("binding", "generation"), ("requester", "subject_id"), ("origin", "sender_ref")):
            other = deepcopy(actor)
            other[component][field] += "2"
            self.assertEqual(command_id(actor), command_id(other))
        for field in CONTRACT["correlation"]["message_key"]:
            different = deepcopy(actor)
            different["origin"][field] += "2"
            self.assertNotEqual(command_id(actor), command_id(different))

    def test_claims_are_unique_across_message_roles(self):
        stored = load(FIXTURES / "claims.json")
        correlation = CONTRACT["correlation"]
        link = self.wire["link"]
        receipt = link["command_receipt_id"]
        self.assertEqual(stored[correlation["resolution_link_column"]], receipt)
        self.assertEqual(
            stored["owner"],
            {
                "owner_kind": "subject_group",
                "owner_group_id": link["initiator"]["binding"]["owner_group_id"],
                "creator_entitlement_subject_id": None,
            },
        )
        observed = {"origin": link["initiator"]["origin"], "confirmation": link["confirmation"]["observation"]}
        keys = correlation["message_key"]
        self.assertEqual(keys, ["integration_ref", "conversation_ref", "message_ref"])
        self.assertEqual(correlation["command_id_preimage"], ["spine.trusted-agent-timezone-command.v1", "ledger_instance_id", *keys])
        self.assertEqual(correlation["command_id_prefix"], "tzchat_")
        self.assertEqual(
            stored["messages"],
            [{**{k: row[k] for k in keys}, "command_receipt_id": receipt, "role": role} for role, row in observed.items()],
        )

        def claim_key(row):
            return tuple(row[k] for k in keys)

        occupied = {claim_key(row) for row in stored["messages"]}
        self.assertEqual(len(occupied), 2)
        pairs = set()
        for case in stored["collision_cases"]:
            prior, incoming = case["occupied_role"], case["incoming_role"]
            pairs.add((prior, incoming))
            competitor = {**observed[prior], "role": incoming, "command_receipt_id": "another", "sender_ref": "ref_other"}
            self.assertIn(claim_key(competitor), occupied)
        self.assertEqual(pairs, {(a, b) for a in observed for b in observed})

    def test_well_formed_but_mismatched_confirmations_and_callbacks(self):
        preview = self.wire["preview"]
        for path, replacement in (
            ("confirmation.observation.sender_ref", "ref_other"),
            ("confirmation.observation.message_ref", "ref_question"),
            ("confirmation.observation.conversation_ref", "ref_other"),
            ("confirmation.observation.occurred_at_utc", "2027-01-11T15:15:00Z"),
            ("confirmation.requester.subject_id", "subject_lynn"),
            ("confirmation.binding_generation", "4"),
            ("confirmation.confirms_command_id", "tzchat_" + "0" * 64),
            ("initiator.requester.mapping_generation", "8"),
            ("initiator.origin.sender_ref", "ref_other"),
            ("request.actor_subject_id", "subject_caleb"),
            ("request.delivery.recipient_group_id", "other_group"),
            ("request.item.title", "Not the approved task"),
        ):
            with self.subTest(path=path):
                changed = deepcopy(self.wire["create"])
                obj = changed
                *keys, last = path.split(".")
                for key in keys:
                    obj = obj[key]
                obj[last] = replacement
                self.validator("dispatch").validate(changed)
                self.assertFalse(matches_pending(changed, preview))

    def test_prior_context_and_disclosure_precede_changed_intent(self):
        case = self.sequences["changed_title"]
        call = deepcopy(self.wire[case["base"]])
        link = self.wire["link"]
        self.assertEqual(prior_outcome(call, link, disclosure=True), "replayed")
        call["request"]["item"]["title"] = case["title"]
        self.validator("dispatch").validate(call)
        self.assertTrue(same_source(call, link))
        self.assertEqual("eligible" if matches_pending(call, self.wire["preview"]) else "denied", case["fresh"])
        self.assertEqual(prior_outcome(call, link, disclosure=True), case["committed_with_disclosure"])
        self.assertEqual(prior_outcome(call, link, disclosure=False), case["committed_without_disclosure"])
        call["confirmation"]["observation"]["message_ref"] = "ref_another_yes"
        self.assertEqual(prior_outcome(call, link, disclosure=True), "denied")

    def test_definite_date_answer_is_a_new_preview_not_a_confirmation(self):
        case = self.sequences["date_clarification"]
        rule = CONTRACT["correlation"]["clarification"]
        answer = self.wire[case["base"]]
        question = deepcopy(answer)
        details = case["question"]
        initial = question["initiator"]
        initial["origin"].update({key: details[key] for key in ("message_ref", "occurred_at_utc")})
        initial["instruction"] = details["instruction"]
        proposed = question["request"]["proposed_create"]
        proposed.update(command_id=command_id(initial), created_at_utc=details["occurred_at_utc"])
        proposed["scheduled_time"]["expression"] = details["expression"]
        self.assertEqual(proposed["command_id"], details["command_id"])
        self.validator("dispatch").validate(question)
        self.assertTrue(matches_pending(question, question))
        self.assertIsNone(case["home"])
        self.assertLess(details["expression"]["reference_utc"], case["period_start"])
        self.assertIn("date_required", rule["terminal_outcomes"])

        # The date answer uses its own host observation and keeps only explicit choices.
        new = answer["initiator"]
        self.assertEqual(new["binding"], initial["binding"])
        self.assertEqual(new["requester"], initial["requester"])
        self.assertFalse(case["answer"]["explicit_schedule"])
        self.assertEqual(new["instruction"], rule["bare_answer_instruction"])
        self.assertEqual(rule["answer_role"], "origin")
        self.assertNotEqual(command_id(initial), command_id(new))
        elapsed = datetime.fromisoformat(new["origin"]["occurred_at_utc"]) - datetime.fromisoformat(proposed["created_at_utc"])
        self.assertTrue(0 <= elapsed.total_seconds() < CONTRACT["limits"]["retry_seconds"])
        expected = deepcopy(proposed)
        expected.update(command_id=command_id(new), created_at_utc=new["origin"]["occurred_at_utc"])
        expected["scheduled_time"]["expression"] = {
            "kind": "date",
            "local_date": case["answer"]["local_date"],
            "local_time": details["expression"]["local_time"],
        }
        self.assertEqual(answer["request"]["proposed_create"], expected)
        self.assertIsNone(self.wire["evidence"]["reference_conversion"])
        self.assertTrue(case["period_start"] <= self.wire["evidence"]["resolved"]["utc_instant"] < case["period_end"])
        self.assertTrue(matches_pending(self.wire["create"], answer))
        self.assertFalse(matches_pending(self.wire["create"], question))

        first, second = initial["origin"]["message_ref"], new["origin"]["message_ref"]
        yes = self.wire["create"]["confirmation"]["observation"]["message_ref"]
        markers, commits = {}, []
        for step in case["deliveries"]:
            ref = step["message"]
            if ref in markers:
                outcome = markers[ref]
            elif ref == first:
                outcome, markers[first] = "date_required", "closed"
            elif ref == second:
                self.assertEqual(markers[first], "closed")
                outcome, markers[second] = "preview", "reuse_preview"
            else:
                self.assertEqual(ref, yes)
                self.assertEqual(markers[second], "reuse_preview")
                commits.append(self.wire["create"]["request"]["command_id"])
                outcome, markers[second], markers[yes] = "created", "replayed", "replayed"
            self.assertEqual(outcome, step["expect"])
        self.assertEqual(commits, [command_id(new)])

    def test_overflow_fences_future_source_even_after_slot_expiry(self):
        def instant(stamp):
            return datetime.fromisoformat("2027-01-11T" + stamp + "Z")

        case = self.sequences["overflow"]
        self.assertEqual(
            CONTRACT["correlation"]["unmarked_rejection_watermark_max"], ["prior_watermark", "trusted_now", "rejected_source_upper_bound"]
        )
        limits = CONTRACT["limits"]
        for restart in (False, True):
            watermark = datetime.fromisoformat(case["initial_watermark"])
            sources = {}
            for step in case["deliveries"]:
                now = instant(step["now"])
                if "restart_upper_bound" in step:
                    if restart:
                        bound = instant(step["restart_upper_bound"])
                        self.assertGreaterEqual(bound, watermark)
                        watermark = max(now, bound)
                    self.assertEqual(watermark, instant(step["watermark"]))
                    continue
                if step["source"] is None:
                    self.assertEqual(step["expect"], "disabled")
                    break
                source = instant(step["source"])
                self.assertEqual(sources.setdefault(step["message"], source), source)
                allowed = (
                    step["live"] < limits["max_source_messages_per_ledger"]
                    and source > watermark
                    and 0 <= (now - source).total_seconds() < limits["retry_seconds"]
                )
                if not allowed:
                    watermark = max(watermark, now, source)
                self.assertEqual("admit" if allowed else "reject", step["expect"])
                self.assertEqual(watermark, instant(step["watermark"]))

    def test_observed_authorities_fenced_at_commit_and_again_at_handoff(self):
        def fenced(actor, case, phase):
            if actor["binding"]["mapping_mode"] == "subject_only":
                return True
            if case.get("fence_unavailable"):
                return False
            pinned = actor["requester"]["account"]
            current = deepcopy(pinned)
            if case["before"] == phase:
                key = case["changed"]
                current[key] = str(int(current[key]) + 1)
            return current == pinned

        for case in self.sequences["account_rechecks"]:
            with self.subTest(case=case):
                actor = self.wire[case["base"]]["initiator"]
                committed = fenced(actor, case, "commit")
                released = committed and fenced(actor, case, "handoff")
                self.assertEqual(int(committed), case["commits"])
                self.assertEqual(released, case["released"])

    def test_decision_table_precedence_and_commit_counts(self):
        common = {"binding_active", "attribution", "ordinary_member", "references", "correlation", "audience", "subject_local"}
        fresh = {"create_scope", "people", "approved_route", "content_release", "agent_use"}
        replay = {"same_context", "item_disclosure", "receipt_disclosure"}
        cases = load(FIXTURES / "transitions.json")
        self.assertEqual(len(cases), len({c["case"] for c in cases}))
        seen = set()
        for case in cases:
            with self.subTest(case=case["case"]):
                phase = case["phase"]
                self.assertIn(phase, {"preview", "create", "replay"})
                missing = set(case.get("missing", []))
                seen |= missing
                age = case.get("age", 0)
                required = common | (replay if phase == "replay" else fresh)
                commits = 0
                if missing & required or not 0 <= age < CONTRACT["limits"]["retry_seconds"]:
                    result = "denied"
                elif phase == "replay":
                    result = "conflict" if "same_intent" in missing else "replayed"
                elif phase == "preview":
                    result = case.get("resolution", "preview")
                elif "guard_current" in missing:
                    result = "stale_preview"
                else:
                    commits = 1
                    result = "denied" if "post_commit_release" in missing else "created"
                self.assertEqual(result, case["outcome"])
                self.assertIn(result, self.responses)
                self.assertEqual(commits, case.get("commits", 0))
                self.assertEqual(case.get("invalidate_pending", False), result == "stale_preview" or "subject_local" in missing)
        self.assertEqual(seen, common | fresh | replay | {"same_intent", "guard_current", "post_commit_release"})
