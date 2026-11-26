"""Offline contract checks. No Spine imports, database, clock, worker or transport."""

import hashlib
import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
FORMATS = FormatChecker()


@FORMATS.checks("date-time", raises=ValueError)
def valid_datetime(value):
    # jsonschema's RFC 3339 checker is an optional dependency. For these
    # UTC-only fields the schema checks the lexical form; check the calendar too.
    return not isinstance(value, str) or datetime.fromisoformat(value).tzinfo is not None


def load(path):
    return json.loads(path.read_text())


class TaskCompletionContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = load(ROOT / "contracts/task-completion-reminder-fixture-manifest.json")
        cls.schemas = ROOT / cls.manifest["schema_root"]
        cls.fixtures = ROOT / cls.manifest["fixture_root"]
        cls.vectors = load(cls.fixtures / cls.manifest["behavior_vectors"])
        resources = [load(p) for p in (ROOT / "contracts/schemas").rglob("*.schema.json")]
        cls.registry = Registry().with_resources((r["$id"], Resource.from_contents(r)) for r in resources if "$id" in r)

    def validator(self, relative):
        name, _, fragment = relative.partition("#")
        uri = load(self.schemas / name)["$id"]
        return Draft202012Validator(
            {"$ref": uri + ("#" + fragment if fragment else "")},
            registry=self.registry,
            format_checker=FORMATS,
        )

    def test_manifest_and_wire(self):
        for path in self.schemas.glob("*.schema.json"):
            Draft202012Validator.check_schema(load(path))
        entries = self.manifest["wire_fixtures"]
        named = [e["file"] for e in entries] + [self.manifest[k] for k in ("behavior_vectors", "identity_vectors", "domain_vectors")]
        self.assertCountEqual(named, [p.name for p in self.fixtures.glob("*.json")])
        exercised = set()
        for entry in entries:
            with self.subTest(file=entry["file"]):
                body = load(self.fixtures / entry["file"])
                validator = self.validator(entry["schema"])
                if not entry["valid"]:
                    self.assertFalse(validator.is_valid(body))
                    continue
                validator.validate(body)
                if body.get("ok") is False:
                    self.validator(self.manifest["failure"]).validate(body)
                    continue
                direction = "request" if "request" in body else "response"
                selected = self.manifest["commands"][body["command"]][direction]
                self.validator(selected).validate(body.get("request", body))
                exercised.add((body["command"], direction))
        self.assertEqual(exercised, {(c, d) for c in self.manifest["commands"] for d in ("request", "response")})

    def test_closed_policy_and_frozen_reader(self):
        v = self.validator("policy.schema.json")
        policy = load(self.fixtures / "direct_create.json")["request"]["notification"]
        for n in ["60", "99", "600", "31557599", "31557600"]:
            v.validate({**policy, "schedule": {**policy["schedule"], "interval_seconds": n}})
        for patch in [{"interval_seconds": n} for n in ("59", "060", 600, "31557601", "60\n")] + [
            {"cutoff_at_utc": None},
            {"start_at_utc": "2030-02-31T00:00:00Z"},
            {"stop_inclusive": True},
        ]:
            self.assertFalse(v.is_valid({**policy, "schedule": {**policy["schedule"], **patch}}), patch)
        self.assertFalse(v.is_valid({**policy, "target": {"anchor_role": "task_due", "application_scope": "item"}}))
        self.assertFalse(v.is_valid({**policy, "late_handling": {"kind": "deliver_within", "grace_seconds": "60"}}))
        frozen = load(self.schemas.parent / "notification-authoring-v2.schema.json")
        self.assertFalse(
            Draft202012Validator(frozen, registry=self.registry).is_valid(
                {**policy, "authoring_contract": "spine.notification-schedule-authoring.v2"}
            )
        )
        old = load(self.schemas.parent / "schedule-show-response-v2.schema.json")
        body = load(self.fixtures / "readback.json") | {"response_contract": "spine.schedule-show.v2"}
        self.assertFalse(Draft202012Validator(old, registry=self.registry).is_valid(body))

    def test_ids_and_restoration(self):
        records = load(self.fixtures / self.manifest["identity_vectors"])
        ids = {}
        for row in records:
            raw = row["preimage"]
            self.assertEqual(raw, json.dumps(json.loads(raw), sort_keys=True, separators=(",", ":")))
            digest = hashlib.sha256(raw.encode()).hexdigest()
            self.assertEqual(digest, row["sha256"])
            self.assertTrue(row["result"] == digest or row["result"].endswith("_" + digest))
            ids[row["name"]] = row["result"]
        for row in records:
            fields = json.loads(row["preimage"])
            name = row["name"]
            if name.startswith("opportunity_"):
                step = name.split("_")[-1]
                self.assertEqual(fields["normalized_notification_schedule_hash"], ids["schedule_" + step])
                self.assertEqual(fields["notification_schedule_slot_key"], ids["slot_" + step])
            elif "work_origin_policy_id" in fields:
                self.assertEqual(fields["notification_opportunity_id"], ids["opportunity_900" if name == "edited" else "opportunity_600"])
        self.assertEqual(ids["restored"], ids["copy_forward"])
        for path in self.vectors["lineage"]:
            a, b, restored = path["materializations"]
            self.assertEqual(len({a, b, restored}), 3)
            self.assertTrue({a, b, restored} <= set(ids.values()))
            self.assertEqual(path["expected_cancelled"], [a, b])
            self.assertEqual(path["expected_runnable"], [restored])
            self.assertEqual((path["replay_new_rows"], path["if_prior_attempt_new_rows"]), (0, 0))

    def test_rolling_window_and_admission_vectors(self):
        vectors = self.vectors

        def at(time):
            return datetime.fromisoformat(vectors["day"] + "T" + time + "+00:00")

        start = at(vectors["start"])
        step = timedelta(seconds=int(vectors["interval_seconds"]))
        for window in vectors["windows"]:
            floor = max(at(window["range"][0]), at(window["sample"]))
            end = min(at(window["range"][1]), at(window.get("cutoff", window["range"][1])))
            quotient, remainder = divmod(floor - start, step)
            candidate = start + max(0, quotient + bool(remainder)) * step
            slots = []
            while candidate < end:
                slots.append(candidate.strftime("%H:%M:%S"))
                candidate += step
            self.assertEqual(slots, window["slots"])
        for row in vectors["admission"]:
            slot, sample = at(row["slot"]), at(row["sample"])
            end = slot + timedelta(seconds=60)
            if row["cutoff"]:
                end = min(end, at(row["cutoff"]))
            allowed = bool(
                row["activation"]
                and row["selected_interval"]
                and row["selected_interval"] == row["current_interval"]
                and at(row["activation"]) <= slot <= sample < end
            )
            self.assertEqual(allowed, row["allow"], row)

    def test_limit_one_and_cancel_only(self):
        for row in self.vectors["mixed_limit"]:
            selected = [row["finite"]]
            if row["lifecycle"] >= max(row["sample"], row["evaluated"]):
                selected.append(row["lifecycle"])
            self.assertEqual(sorted(selected), row["selected"])
            self.assertEqual(len(selected) <= int(row["limit"]), row["commit"])
        receipt = load(self.fixtures / "created_mixed.json")
        self.assertEqual([r["policy_key"] for r in receipt["materialization"]["opportunity_work"]], ["due"])
        self.assertEqual(
            receipt["receipt"]["creation_clock"]["selected_notification_opportunity_ids"],
            [r["notification_opportunity_id"] for r in receipt["materialization"]["opportunity_work"]],
        )
        cleanup = load(self.fixtures / "cancelled_only.json")
        self.assertEqual(cleanup["effect"], self.vectors["cleanup"]["effect"])
        self.assertFalse(self.validator("responses.schema.json").is_valid({**cleanup, "cancelled_work_instance_ids": []}))

    def test_state_dependent_authoring_cases(self):
        vectors = load(self.fixtures / self.manifest["domain_vectors"])
        policy = load(self.fixtures / vectors["base_request"])["request"]["notification"]
        for row in vectors["cases"]:
            task = vectors["base_task"] | row["task"]
            schedule = policy["schedule"] | row["schedule"]
            # Each case is valid on the wire, even those rejected on task or temporal facts.
            self.validator("policy.schema.json").validate(policy | {"schedule": schedule})
            cutoff = schedule.get("cutoff_at_utc")
            admit = (
                task["type"] == "task"
                and task["shell"] == "active"
                and task["status"] == "open"
                and not task["recurring"]
                and not task["generated"]
                and task["other_active_streams"] == 0
                and (cutoff is None or datetime.fromisoformat(cutoff) > datetime.fromisoformat(schedule["start_at_utc"]))
            )
            self.assertEqual(admit, row["admit"], row["name"])

    def test_covered_prefix_and_stop_evidence(self):
        row = self.vectors["covered_prefix"]
        begin, end = [datetime.fromisoformat(self.vectors["day"] + "T" + t) for t in row["range"]]
        slots = []
        while begin < end:
            slots.append(begin.time().isoformat())
            begin += timedelta(seconds=int(self.vectors["interval_seconds"]))
        pages = [slots[i : i + row["page_size"]] for i in range(0, len(slots), row["page_size"])]
        self.assertFalse(set(pages[0]).difference(row["covered"]))
        uncovered = [s for page in pages for s in page if s not in row["covered"]]
        self.assertEqual(uncovered, row["expected_new"])
        self.assertEqual(len(set(slots).difference(row["covered"] + uncovered)), row["covered_rescan_writes"])
        for command, stop in self.vectors["stops"].items():
            self.assertEqual(
                stop["unstarted_cleanup"], "owning_transaction" if command in {"schedule.update", "schedule.cancel"} else "scheduler"
            )
            self.assertFalse(stop["new_stale_attempt_after_commit"])
            self.assertTrue(stop["prior_attempt_preserved"])

    def test_every_reference_resolves_offline(self):
        def refs(node):
            if isinstance(node, dict):
                if "$ref" in node:
                    yield node["$ref"]
                for child in node.values():
                    yield from refs(child)
            elif isinstance(node, list):
                for child in node:
                    yield from refs(child)

        for path in self.schemas.glob("*.schema.json"):
            schema = load(path)
            resolver = self.registry.resolver(schema["$id"])
            for ref in refs(schema):
                resolver.lookup(ref)
