"""SPINE-114 offline contract witnesses only. No host, Spine modules, ledger or transport."""

import hashlib
import json
import unittest
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "contracts/schemas"
CONTRACT = json.loads((ROOT / "contracts/trusted-agent-travel-periods.v1.json").read_text())
FIXTURES = ROOT / CONTRACT["fixture_directory"]
CORRELATION = CONTRACT["correlation"]
WINDOW = CONTRACT["limits"]["retry_seconds"]
COMMITS = ("add", "correct", "unchanged", "withdraw")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def row_id(command_id, role, path):
    return (
        role
        + "_"
        + digest(
            {
                "derivation_version": "spine.command-id.v1",
                "command": "subject_timezone.travel.change",
                "command_id": command_id,
                "row_role": role,
                "request_path": path,
            }
        )
    )


def key(observation):
    return tuple(observation[k] for k in CORRELATION["message_key"])


def correlated(proposal, decision):
    first = proposal["request"]["admission"]
    second = decision["admission"]
    origin, answer = first["observation"], second["observation"]
    handoff = decision["summary_handed_off_at_utc"]
    return (
        decision["command_id"] == proposal["command_id"]
        and decision["proposal_sha256"] == digest(proposal)
        and second == {**first, "observation": answer}
        and key(origin)[:2] == key(answer)[:2]
        and key(origin) != key(answer)
        and origin["sender_ref"] == answer["sender_ref"] == first["requester"]["sender_ref"]
        and origin["occurred_at_utc"] <= handoff <= answer["occurred_at_utc"]
        and (datetime.fromisoformat(answer["occurred_at_utc"]) - datetime.fromisoformat(origin["occurred_at_utc"])).total_seconds() < WINDOW
    )


def scope(request):
    admission = request["admission"]
    return (
        tuple(admission["binding"][k] for k in CORRELATION["stable_binding"]),
        admission["audience_ref"],
        request["target_subject_id"],
    )


class TravelContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        docs = [read(p) for p in SCHEMAS.rglob("*.schema.json")]
        cls.registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in docs if "$id" in s and "$schema" in s)
        cls.wire = read(FIXTURES / "wire.json")
        cls.replies = read(FIXTURES / "responses.json")
        cls.cases = read(FIXTURES / "sequences.json")
        cls.grant = read(FIXTURES / "provisioning.json")

    def validator(self, name):
        path = ROOT / CONTRACT["schema_directory"] / CONTRACT["schemas"].get(name, name)
        return Draft202012Validator(read(path), registry=self.registry, format_checker=FormatChecker())

    def test_candidate_closure_and_separation(self):
        self.assertEqual(CONTRACT["status"], "candidate_source_only")
        self.assertFalse(CONTRACT["enabled_by_default"] or CONTRACT["runtime_verified"])
        self.assertEqual(set(CONTRACT["fixtures"]), {p.name for p in FIXTURES.glob("*.json")})
        files = list((ROOT / CONTRACT["schema_directory"]).glob("*.schema.json"))
        self.assertEqual(set(CONTRACT["schemas"].values()), {p.name for p in files})
        local, scheduling = [read(ROOT / name) for name in CONTRACT["dependencies"]]
        self.assertNotIn(CORRELATION["command"], local["commands"])
        self.assertEqual(scheduling["limits"], CONTRACT["limits"])
        for field in ("message_key", "message_table"):
            self.assertEqual(CORRELATION[field], scheduling["correlation"][field])
        self.assertNotEqual(CORRELATION["attribution_table"], scheduling["correlation"]["attribution_table"])

        def refs(obj):
            if isinstance(obj, dict):
                if "$ref" in obj:
                    yield obj["$ref"]
                for value in obj.values():
                    yield from refs(value)
            elif isinstance(obj, list):
                for value in obj:
                    yield from refs(value)

        for file in files:
            schema = read(file)
            Draft202012Validator.check_schema(schema)
            self.assertEqual(schema["$id"], "https://cortext.local/spine/" + str(file.relative_to(ROOT)))
            resolver = self.registry.resolver(schema["$id"])
            for ref in refs(schema):
                self.assertIsInstance(resolver.lookup(ref).contents, dict)

    def test_wire_and_older_contracts(self):
        self.assertEqual(set(self.wire), {*COMMITS, "decline"})
        for name in COMMITS:
            evidence = self.wire[name]
            proposal = evidence["proposal"]
            request = proposal["request"]
            for part, body in [
                ("request", request),
                ("proposal", proposal),
                ("decision", evidence["approval"]),
                ("restricted_link", evidence),
            ]:
                self.assertLessEqual(len(canonical(body)), CONTRACT["limits"]["max_dispatch_bytes"])
                self.validator(part).validate(body)
            for schema in ("../subject-timezones/commands.v1.schema.json", "../trusted-agent-timezones/dispatch.v1.schema.json"):
                self.assertFalse(self.validator(schema).is_valid(request))
        self.validator("decision").validate(self.wire["decline"])
        self.assertEqual(self.wire["decline"], {**self.wire["add"]["approval"], "decision": "decline"})

        # A first trip need not invent a home, and an explicit UTC boundary
        # must not be reinterpreted as a destination-local wall time.
        first = deepcopy(self.wire["add"]["proposal"])
        first["expected_revision"] = "0"
        utc = {"kind": "utc", "instant": first["interval"]["start"]["utc_instant"]}
        first["interval"]["start"] = utc
        first["request"]["instruction"]["period"]["start"] = utc
        self.validator("proposal").validate(first)
        summary = deepcopy(self.replies["add_summary"])
        summary["change"]["start_inclusive"] = utc
        self.validator("release").validate(summary)
        self.assertFalse(correlated(first, self.wire["add"]["approval"]))

    def test_single_fault_rejections(self):
        for case, base, path, *values in read(FIXTURES / "invalid.json"):
            with self.subTest(case=case):
                reply = base in self.replies
                body = deepcopy((self.replies if reply else self.wire)[base])
                *steps, field = path.split(".")
                obj = body
                for step in steps:
                    obj = obj[step]
                if values:
                    obj[field] = values[0]
                else:
                    del obj[field]
                self.assertFalse(self.validator("release" if reply else "restricted_link").is_valid(body))

    def test_computed_command_evidence_and_shared_claims(self):
        claims = set()
        grant = self.grant["plan"]["grants"][0]
        self.assertEqual(grant["resource_kind"], CONTRACT["authority"]["resource_kind"])
        self.assertEqual(grant["operations"], [CONTRACT["authority"]["operation"]])
        self.assertEqual(CORRELATION["message_key"], ["integration_ref", "conversation_ref", "message_ref"])
        for name in COMMITS:
            link = self.wire[name]
            p = link["proposal"]
            request = p["request"]
            source = request["admission"]
            actor = grant["grantee"]["owner_subject_id"]
            binding = source["binding"]
            self.assertEqual(binding["owner_group_id"], grant["resource_id"])
            self.assertEqual(binding["agent_subject_id"], actor)
            self.assertEqual(binding["ledger_instance_id"], self.grant["plan"]["ledger_id"])
            self.assertEqual(binding["realm_id"], self.grant["plan"]["realm_id"])
            self.assertEqual(p["authority"]["grant_id"], self.grant["applied"]["results"][0]["row_ids"][0])
            self.assertEqual(p["authority"]["access_epoch"], self.grant["applied"]["access_epoch"])
            self.assertEqual(p["authority"]["operation"], grant["operations"][0])
            row = self.grant["reference_rows"]["membership"]
            self.assertEqual(
                p["authority"]["agent_membership"],
                {"membership_id": row["membership_id"], "role": row["role"], "revision": row["current_revision"]},
            )
            self.assertEqual(link["actor_subject_id"], actor)
            self.assertEqual(link["executor_subject_id"], actor)
            self.assertNotEqual(source["requester"]["subject_id"], actor)
            original = source["observation"]
            self.assertEqual(key(original)[:2], (binding["integration_ref"], binding["conversation_ref"]))
            command = "tztravel_" + digest(["spine.trusted-agent-travel-command.v1", binding["ledger_instance_id"], *key(original)])
            self.assertEqual(p["command_id"], command)
            self.assertEqual(link["command_receipt_id"], row_id(command, "command_receipt", "/"))
            self.assertEqual(link["audit_id"], row_id(command, "audit", "/audit"))
            intent = {
                "contract_version": request["contract_version"],
                "actor_subject_id": actor,
                "subject_id": request["target_subject_id"],
                "instruction_sha256": digest(request["instruction"]),
            }
            self.assertEqual(list(intent), CORRELATION["semantic_facts"])
            self.assertEqual(link["semantic_facts_hash"], digest(intent))
            self.assertTrue(correlated(p, link["approval"]))
            later = link["approval"]["admission"]["observation"]
            self.assertLessEqual(later["occurred_at_utc"], link["action_timestamp_utc"])
            elapsed = datetime.fromisoformat(link["action_timestamp_utc"]) - datetime.fromisoformat(original["occurred_at_utc"])
            self.assertLess(elapsed.total_seconds(), WINDOW)
            for message in (original, later):
                self.assertNotIn(key(message), claims)
                claims.add(key(message))
                self.assertIn(key({**message, "sender_ref": "ref_different", "lane": "schedule"}), claims)
        self.assertEqual(len(claims), 2 * len(COMMITS))

    def test_unchanged_audit_and_preserved_schedule_claims(self):
        fixture = read(FIXTURES / "claims.json")
        link = self.wire[fixture["wire_key"]]
        proposal = link["proposal"]
        request = proposal["request"]
        receipt_id = link["command_receipt_id"]
        receipt, audit = fixture["command_receipt"], fixture["audit"]
        for field in ("command_receipt_id", "actor_subject_id", "action_timestamp_utc"):
            self.assertEqual(receipt[field], link[field])
            self.assertEqual(audit[field], link[field])
        self.assertEqual(receipt["command"], CORRELATION["command"])
        self.assertEqual(receipt["command_id"], proposal["command_id"])
        self.assertEqual(receipt["effect"], "subject_timezone_unchanged")
        self.assertEqual(receipt["created_at_utc"], link["action_timestamp_utc"])
        self.assertEqual(receipt["semantic_facts_hash"], link["semantic_facts_hash"])
        self.assertEqual((receipt["item_id"], receipt["target_version"]), (None, None))
        self.assertEqual(
            receipt["result_identity_facts"],
            {"audit_id": link["audit_id"], "subject_id": request["target_subject_id"], "revision": link["revision"], "changed": False},
        )
        self.assertEqual(audit["authority"], "trusted_agent_travel")
        self.assertEqual(audit["subject_id"], request["target_subject_id"])
        self.assertEqual(audit["audit_id"], link["audit_id"])
        self.assertEqual(audit["travel_link_receipt_id"], receipt_id)
        self.assertEqual(audit["before_revision"], audit["after_revision"])
        self.assertEqual(audit["after_revision"], link["revision"])
        self.assertEqual(fixture["period_revision"], link["period_revision"])
        self.assertLess(int(link["period_revision"]), int(link["revision"]))
        instruction = request["instruction"]
        self.assertEqual(
            audit["change"], {"period_id": proposal["period_id"], "kind": instruction["kind"], "period": instruction["period"]}
        )
        legacy = read(FIXTURES.parent / "trusted_agent_timezones/claims.json")
        self.assertEqual(
            fixture["preserved_schedule_messages"],
            [{**row, "schedule_receipt_id": row["command_receipt_id"], "travel_receipt_id": None} for row in legacy["messages"]],
        )
        for claim, admission, role in zip(
            fixture["messages"], [request["admission"], link["approval"]["admission"]], ["origin", "confirmation"], strict=True
        ):
            self.assertEqual(key(claim), key(admission["observation"]))
            self.assertEqual(claim["role"], role)
            self.assertEqual((claim["travel_receipt_id"], claim["command_receipt_id"]), (receipt_id, receipt_id))
            self.assertIsNone(claim["schedule_receipt_id"])
        both = fixture["messages"] + fixture["preserved_schedule_messages"]
        self.assertEqual(len({key(row) for row in both}), len(both))
        for lane, incoming in ((fixture["messages"], legacy["messages"]), (legacy["messages"], fixture["messages"])):
            for claim in lane:
                for other in incoming:
                    collision = {**other, "message_ref": claim["message_ref"]}
                    self.assertEqual(key(collision), key(claim))
                    self.assertNotEqual(collision["command_receipt_id"], claim["command_receipt_id"])

    def test_well_formed_decision_is_not_proof(self):
        p = self.wire["add"]["proposal"]
        approval = self.wire["add"]["approval"]
        self.assertTrue(correlated(p, self.wire["decline"]))
        for path, replacement in {
            "admission.binding.generation": "5",
            "admission.binding.owner_group_id": "group_other",
            "admission.audience_ref": "ref_another",
            "admission.requester.subject_id": "subject_jo",
            "admission.requester.mapping_generation": "8",
            "admission.observation.message_ref": "ref_trip0_origin",
            "admission.observation.sender_ref": "ref_sender_b",
            "admission.observation.conversation_ref": "ref_other",
            "admission.observation.occurred_at_utc": "2027-01-01T16:00:10Z",
            "summary_handed_off_at_utc": "2027-01-01T16:02:00Z",
            "command_id": self.wire["correct"]["proposal"]["command_id"],
            "proposal_sha256": "0" * 64,
        }.items():
            with self.subTest(path=path):
                copy = deepcopy(approval)
                *steps, field = path.split(".")
                obj = copy
                for step in steps:
                    obj = obj[step]
                obj[field] = replacement
                self.validator("decision").validate(copy)
                self.assertFalse(correlated(p, copy))
        changed = deepcopy(p)
        changed["authority"]["target_membership"]["revision"] = "3"
        self.assertFalse(correlated(changed, approval))

    def test_receipt_selects_live_period_not_aggregate_or_requester(self):
        seen = {}
        aggregate = 1
        period = None
        for name in COMMITS:
            link = self.wire[name]
            p = link["proposal"]
            request = p["request"]
            instruction = request["instruction"]
            if name == "unchanged":
                aggregate += 1  # unrelated private change
            self.assertEqual(p["expected_revision"], str(aggregate))
            if name == "add":
                self.assertEqual(p["period_id"], "trip_" + digest(["spine.trusted-agent-travel-period.v1", p["command_id"]]))
                self.assertIsNone(p["selected_period_revision"])
            else:
                prior = seen[instruction["selector"]]
                self.assertEqual(scope(request), scope(prior["proposal"]["request"]))
                self.assertEqual(p["period_id"], prior["proposal"]["period_id"])
                self.assertEqual(p["selected_period_revision"], prior["period_revision"])
                self.assertEqual(p["selected_period_revision"], str(period))
                if name == "correct":
                    old = prior["proposal"]["request"]["admission"]
                    new = request["admission"]
                    self.assertNotEqual(old["requester"], new["requester"])
                    self.assertNotEqual(old["binding"]["generation"], new["binding"]["generation"])
                    gap = datetime.fromisoformat(new["observation"]["occurred_at_utc"]) - datetime.fromisoformat(
                        old["observation"]["occurred_at_utc"]
                    )
                    self.assertGreater(gap.total_seconds(), WINDOW)
                if name in ("unchanged", "withdraw"):
                    self.assertEqual(p["interval"], prior["proposal"]["interval"])
            self.assertEqual(link["changed"], name != "unchanged")
            if link["changed"]:
                aggregate += 1
                period = aggregate
            self.assertEqual((link["revision"], link["period_revision"]), (str(aggregate), str(period)))
            self.assertNotIn(link["receipt_ref"], seen)
            seen[link["receipt_ref"]] = link

    def test_exact_summary_and_receipt_projection(self):
        release = self.validator("release")
        for reply in self.replies.values():
            release.validate(reply)
        self.assertEqual({r["outcome"] for r in self.replies.values()}, set(release.schema["properties"]["outcome"]["enum"]))
        for name in COMMITS:
            link = self.wire[name]
            p = link["proposal"]
            instruction = p["request"]["instruction"]
            interval = p["interval"]
            change = {"person": p["target_label"], "kind": instruction["kind"], "timezone": interval["timezone"]}
            if "selector" in instruction:
                change["selector"] = instruction["selector"]
            for side, field in [("start", "start_inclusive"), ("end", "end_exclusive")]:
                fact = interval[side]
                change[field] = {"kind": "zoned_local", **{k: fact[k] for k in ("local_date", "local_time", "timezone")}}
                if "period" in instruction:
                    self.assertEqual(
                        instruction["period"][side], {**change[field], "timezone_database_version": fact["timezone_database_version"]}
                    )
                    self.assertEqual(instruction["period"]["timezone"], change["timezone"])
                wall = datetime.fromisoformat(fact["local_date"] + "T" + fact["local_time"]).replace(tzinfo=ZoneInfo(fact["timezone"]))
                self.assertEqual(wall.astimezone(UTC), datetime.fromisoformat(fact["utc_instant"]))
                self.assertEqual(int(wall.utcoffset().total_seconds()), int(fact["offset_seconds"]))
            self.assertLess(interval["start"]["utc_instant"], interval["end"]["utc_instant"])
            common = {"contract_version": "spine.trusted-agent-travel-reply.v1", "change": change}
            self.assertEqual(self.replies[name + "_summary"], {**common, "outcome": "summary", "choices": ["approve", "decline"]})
            self.assertEqual(
                self.replies[name + "_receipt"],
                {
                    **common,
                    "outcome": "receipt",
                    "receipt_ref": link["receipt_ref"],
                    "result": "changed" if link["changed"] else "unchanged",
                },
            )
        self.assertEqual(self.replies["history"], {**self.replies["correct_receipt"], "outcome": "historical_receipt"})

    def test_unusable_selectors_collapse_to_one_reply(self):
        old = self.wire["add"]
        request = self.wire["correct"]["proposal"]["request"]
        fields = {
            "ledger": "ledger_instance_id",
            "realm": "realm_id",
            "binding": "binding_id",
            "agent": "agent_subject_id",
            "group": "owner_group_id",
            "integration": "integration_ref",
            "chat": "conversation_ref",
        }
        for case in self.cases["unusable_selectors"]:
            source = deepcopy(request)
            if case == "wrong_target":
                source["target_subject_id"] = "subject_other"
            elif case == "different_audience":
                source["admission"]["audience_ref"] = "ref_other"
            elif case.startswith("different_"):
                source["admission"]["binding"][fields[case.removeprefix("different_")]] = "other"
            candidate = None if case == "missing" else old
            current = self.wire[{"superseded": "correct", "withdrawn": "withdraw"}.get(case, "add")]
            usable = (
                candidate is not None
                and case != "inaccessible"
                and candidate["receipt_ref"] == source["instruction"]["selector"]
                and scope(source) == scope(candidate["proposal"]["request"])
                and current["proposal"]["request"]["instruction"]["kind"] != "withdraw_period"
                and current["proposal"]["period_id"] == candidate["proposal"]["period_id"]
                and current["period_revision"] == candidate["period_revision"]
            )
            self.assertFalse(usable, case)
        self.assertEqual(
            self.replies["refusal"],
            {
                "contract_version": "spine.trusted-agent-travel-reply.v1",
                "outcome": "unusable_reference",
                "message": "I can't use that reference. Please manage the travel period privately.",
            },
        )

    def test_new_origin_deadline_and_single_decision(self):
        for case, kind, answer, decision, choice, expected in self.cases["link_cases"]:
            self.assertIn(kind, ("answer", "amend"))
            if not 0 <= answer < WINDOW:
                outcome = "unlinked"
            elif decision is None:
                outcome = "pending"
            elif not 0 <= decision - answer < WINDOW:
                outcome = "expired"
            else:
                outcome = {"approve": "commit", "decline": "declined"}[choice]
            self.assertEqual(outcome, expected, case)
        for case, events, writes in self.cases["decisions"]:
            terminal = {"approve", "decline", "handoff_uncertain", "yes_but", "restart", "disable"}
            first = next((e for e in events if e in terminal), None)
            self.assertEqual(int(first == "approve"), writes, case)
        slots = self.cases["shared_slots"]
        self.assertEqual(
            sum(slots[k] for k in ("scheduling", "travel_pending", "closed")), CONTRACT["limits"]["max_source_messages_per_ledger"]
        )
        self.assertEqual(slots["recovery_watermark"], max(slots[k] for k in ("overflow_at", "rejected_source", "restart_at")))
        self.assertLessEqual(slots["rejected_source"], slots["recovery_watermark"])

    def test_precommit_gates_vs_protected_replay(self):
        blocked = {
            "grant_expired",
            "grant_revoked",
            "no_disclosure",
            "binding_changed",
            "wrong_lane",
            "changed_sender",
            "expired",
            "agent_role_changed",
        }
        fresh_only = {"membership_revision_changed", "aggregate_advanced", "period_replaced", "conversion_changed", "overlap"}
        for case, phase, changes, expected in self.cases["gates"]:
            facts = set(changes)
            self.assertFalse(facts - blocked - fresh_only - {"audience_unsafe", "intent_changed"})
            if "audience_unsafe" in facts:
                outcome = "withhold"
            elif facts & blocked or (phase == "commit" and facts & fresh_only):
                outcome = "denied"
            elif phase == "replay" and "intent_changed" in facts:
                outcome = "conflict"
            else:
                outcome = {"commit": "commit", "release": "receipt", "replay": "historical_receipt"}[phase]
            self.assertEqual(outcome, expected, case)

    def test_calendar_boundaries_and_new_conversions(self):
        dates = self.cases["dates"]
        trip = self.wire["add"]["proposal"]["interval"]
        zone = ZoneInfo(trip["timezone"])
        start, end = [datetime.fromisoformat(trip[k]["utc_instant"]) for k in ("start", "end")]
        for wall, expected in dates["conversions_after_add"]:
            instant = datetime.fromisoformat(expected)
            current = zone if start <= instant < end else ZoneInfo(dates["home"])
            self.assertEqual(instant.astimezone(current).replace(tzinfo=None), datetime.fromisoformat(wall))
        for home, adjacent, expected in dates["at_exclusive_end"]:
            self.assertEqual(adjacent or home, expected)
        for day, hours in dates["toronto_whole_days"]:
            midnight = datetime.fromisoformat(day).replace(tzinfo=zone)
            duration = (midnight + timedelta(days=1)).astimezone(UTC) - midnight.astimezone(UTC)
            self.assertEqual(duration, timedelta(hours=hours))
        for local in dates["toronto_clarify"]:
            wall = datetime.fromisoformat(local)
            instants = {wall.replace(tzinfo=zone, fold=fold).astimezone(UTC) for fold in (0, 1)}
            candidates = [i for i in instants if i.astimezone(zone).replace(tzinfo=None) == wall]
            self.assertNotEqual(len(candidates), 1)
