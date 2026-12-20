"""Offline contract checks. No Spine imports, database, clock, worker or transport."""

import hashlib
import json
import unittest
from copy import deepcopy
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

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


def utc_instant(value):
    """Order wire UTC instants without truncating clockTime's optional fraction."""
    whole, _, fraction = value.removesuffix("Z").partition(".")
    return datetime.fromisoformat(whole + "Z"), Decimal("0." + fraction)


def comparable_clock(clock):
    """Compare timestamp instants without changing any ordered receipt evidence."""
    return clock | {key: utc_instant(clock[key]) for key in ("supplied_at_utc", "trusted_at_utc", "effective_floor_utc")}


def whole_second_ceiling(instant):
    # Lifecycle slots have whole-second precision. For them [floor, end) is
    # equivalent to [ceil(floor), ceil(end)), even for sub-microsecond clocks.
    whole, fraction = instant
    return whole + timedelta(seconds=int(bool(fraction)))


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

    def fixture(self, name):
        return load(self.fixtures / (name + ".json"))

    def assert_selection(self, result):
        """Response-only invariants: opaque IDs cannot be joined by JSON Schema."""
        clock = result.get("receipt", result)["creation_clock"]
        selected = clock["selected_notification_opportunity_ids"]
        protected = [p["notification_opportunity_id"] for p in clock["protected_slots"]]
        witnesses = [p["predecessor_work_instance_id"] for p in clock["protected_slots"]]
        self.assertEqual(len(selected), len(set(selected)))
        protected_ids = set(protected)
        self.assertEqual(protected, [x for x in selected if x in protected_ids])
        self.assertEqual(len(witnesses), len(set(witnesses)))
        facts = result.get("materialization", result)
        self.assertLessEqual(len(selected), int(facts["limit"]))
        classes = result.get("work_reconciliation", result)
        current = classes.get("created_work_instance_ids", []) + classes.get("retained_work_instance_ids", [])
        classified = current + classes.get("cancelled_work_instance_ids", []) + classes.get("protected_stale_work_instance_ids", [])
        self.assertEqual(len(classified), len(set(classified)))
        self.assertTrue(set(witnesses).isdisjoint(current + classes.get("cancelled_work_instance_ids", [])))
        if "materialization" not in result:
            self.assertEqual(result["selected_notification_opportunity_ids"], selected)
            self.assertEqual(len(selected), len(protected) + len(current))
            return
        rows = facts["opportunity_work"]
        mapped = [r["notification_opportunity_id"] for r in rows]
        work = [r["work_instance_id"] for r in rows]
        self.assertCountEqual(mapped, [x for x in selected if x not in protected_ids])
        self.assertEqual(len(work), len(set(work)))
        self.assertCountEqual(work, facts["work_instance_ids"])
        self.assertTrue(set(witnesses).isdisjoint(work))
        self.assertEqual(int(facts["opportunity_count"]), len(selected))
        self.assertEqual(int(facts["work_instance_count"]), len(work))
        if "work_reconciliation" in result:
            self.assertLessEqual(set(witnesses), set(classes["protected_stale_work_instance_ids"]))
            self.assertLessEqual(set(work), set(current))

    def assert_range(self, request, result):
        """Normalize these local-range fixtures independently of the response."""
        facts, spec = result["materialization"], request["materialization"]
        # Reminder-only edit retains the predecessor's scheduled timezone.
        timing = (
            request.get("scheduled_time")
            or request.get("patch", {}).get("scheduled_time")
            or self.fixture("created_mixed")["scheduled_time"]
        )
        zone = ZoneInfo(timing["timezone"])
        self.assertEqual(spec["range"]["kind"], "local_range")
        for edge in ("start", "end"):
            local = datetime.fromisoformat(spec["range"][f"range_{edge}_local"]).replace(tzinfo=zone)
            self.assertEqual(local, datetime.fromisoformat(facts[f"range_{edge}_utc"]))
        self.assertEqual(spec["limit"], facts["limit"])
        clock = result["receipt"]["creation_clock"]
        self.assertEqual(spec["evaluated_at_utc"], facts["evaluated_at_utc"])
        self.assertEqual(spec["evaluated_at_utc"], clock["supplied_at_utc"])
        floor = utc_instant(clock["effective_floor_utc"])
        self.assertEqual(floor, max(map(utc_instant, (clock["supplied_at_utc"], clock["trusted_at_utc"], facts["range_start_utc"]))))
        return whole_second_ceiling(floor), whole_second_ceiling(utc_instant(facts["range_end_utc"]))

    def assert_nominal(self, schedule, slot):
        start = datetime.fromisoformat(schedule["start_at_utc"])
        self.assertEqual(schedule["kind"], "repeat_while_open")
        self.assertGreaterEqual(slot, start)
        self.assertEqual((slot - start) % timedelta(seconds=int(schedule["interval_seconds"])), timedelta(0))
        if "cutoff_at_utc" in schedule:
            self.assertLess(slot, datetime.fromisoformat(schedule["cutoff_at_utc"]))

    def assert_shared_slot(self, case, request, result):
        floor, end = self.assert_range(request, result)
        old = case["predecessor"]
        self.assertEqual(request["command_id"], result["command_id"])
        edit = request["patch"]["notification_plan"]["custom_additions"][0]
        new = result["policies"][0]
        self.assertEqual(request["item_id"], old["item_id"])
        self.assertEqual(request["item_id"], result["item_id"])
        self.assertEqual(request["target_version"], old["source_item_version"])
        self.assertEqual(request["target_version"], result["target_version"])
        self.assertEqual(edit["notification_policy_id"], old["policy_id"])
        self.assertNotEqual(old["policy_id"], new["notification_policy_id"])
        self.assertEqual(edit["notification_intent_id"], old["notification_intent_id"])
        self.assertEqual(edit["notification_intent_id"], new["notification_intent_id"])
        self.assertEqual(edit["schedule"], new["notification"]["schedule"])
        self.assertEqual(old["nominal_at_utc"], case["slot"])
        slot = datetime.fromisoformat(case["slot"])
        self.assertEqual(floor, slot)  # deliberate boundary case
        self.assertLess(slot, end)
        for schedule in (old["schedule"], edit["schedule"]):
            self.assert_nominal(schedule, slot)
        self.assertIn(
            {"notification_opportunity_id": case["selected_opportunity_id"], "predecessor_work_instance_id": old["work_instance_id"]},
            result["receipt"]["creation_clock"]["protected_slots"],
        )
        for mapping in result["materialization"]["opportunity_work"]:
            self.assertEqual(mapping["notification_policy_id"], new["notification_policy_id"])
            instant = datetime.fromisoformat(mapping["eligible_at_utc"])
            self.assertLessEqual(floor, instant)
            self.assertLess(instant, end)
            self.assertNotEqual(instant, slot)
            self.assert_nominal(edit["schedule"], instant)

    def assert_direct_pair(self, request, direct, update):
        case = self.vectors["protected_selection"]
        self.assert_shared_slot(case, request, update)
        self.assertEqual(direct["item_id"], update["item_id"])
        for key in ("current_version", "target_version"):
            self.assertEqual(direct[key], update["current_version"])
        facts = update["materialization"]
        self.assertEqual(comparable_clock(direct["creation_clock"]), comparable_clock(update["receipt"]["creation_clock"]))
        self.assertEqual(direct["materialized_at_utc"], facts["evaluated_at_utc"])
        self.assertEqual(direct["limit"], facts["limit"])
        for key in ("range_start_utc", "range_end_utc"):
            self.assertEqual(utc_instant(direct[key]), utc_instant(facts[key]))
        self.assert_selection(direct)
        self.assert_selection(update)
        self.assertCountEqual(direct["created_work_instance_ids"] + direct["retained_work_instance_ids"], facts["work_instance_ids"])
        for value in [case["slot"], *(row["eligible_at_utc"] for row in facts["opportunity_work"])]:
            self.assertLessEqual(utc_instant(direct["creation_clock"]["effective_floor_utc"]), utc_instant(value))
            self.assertLess(utc_instant(value), utc_instant(direct["range_end_utc"]))

    def test_protected_direct_pairs(self):
        for suffix in ("protected", "mixed_protected"):
            request = self.fixture("update_" + suffix)["request"]
            direct = self.fixture("materialized_" + suffix)
            update = self.fixture("updated_" + suffix)
            self.assert_direct_pair(request, direct, update)
            for key, value in (("target_version", "1"), ("current_version", "1"), ("item_id", "unrelated")):
                with self.subTest(suffix=suffix, key=key), self.assertRaises(AssertionError):
                    self.assert_direct_pair(request, direct | {key: value}, update)
            if suffix == "mixed_protected":
                with self.assertRaises(AssertionError):
                    self.assert_direct_pair(request, direct | {"range_end_utc": "2030-06-15T19:00:00Z"}, update)

    def test_paired_clocks_accept_equivalent_fractional_spellings(self):
        request = self.fixture("update_mixed_protected")["request"]
        update = self.fixture("updated_mixed_protected")
        for key in ("trusted_at_utc", "effective_floor_utc"):
            with self.subTest(key=key):
                direct = self.fixture("materialized_mixed_protected")
                direct["creation_clock"][key] = "2030-06-15T18:40:00.000000000Z"
                self.validator("responses.schema.json").validate(direct)
                self.assert_direct_pair(request, direct, update)
                direct["creation_clock"][key] = "2030-06-15T18:40:00.000000001Z"
                with self.assertRaises(AssertionError):
                    self.assert_direct_pair(request, direct, update)

    def test_protected_fractional_trusted_sample(self):
        for fraction in ("500", "000000001"):
            request = self.fixture("update_mixed_protected")["request"]
            direct = self.fixture("materialized_mixed_protected")
            update = self.fixture("updated_mixed_protected")
            sample = f"2030-06-15T18:40:00.{fraction}Z"
            for clock in (direct["creation_clock"], update["receipt"]["creation_clock"]):
                clock["trusted_at_utc"] = sample
            with self.subTest(fraction=fraction, floor="stale"), self.assertRaises(AssertionError):
                self.assert_direct_pair(request, direct, update)
            for clock in (direct["creation_clock"], update["receipt"]["creation_clock"]):
                clock["effective_floor_utc"] = sample
            with self.subTest(fraction=fraction, floor="correct but slot missed"), self.assertRaises(AssertionError):
                self.assert_direct_pair(request, direct, update)

    def test_mixed_protection_partitions_and_edit_phase(self):
        for name in (
            "materialized_protected",
            "materialized_mixed_protected",
            "updated_protected",
            "updated_mixed_protected",
            "replayed_protected",
        ):
            with self.subTest(name=name):
                result = self.fixture(name)
                self.assert_selection(result)
                if "receipt" in result:
                    request = self.fixture("update_mixed_protected" if "mixed" in name else "update_protected")["request"]
                    case = deepcopy(self.vectors["protected_selection"])
                    self.assert_shared_slot(case, request, result)
                    for field in ("notification_intent_id", "notification_policy_id"):
                        bad = deepcopy(request)
                        bad["patch"]["notification_plan"]["custom_additions"][0][field] = "unrelated"
                        with self.assertRaises(AssertionError):
                            self.assert_shared_slot(case, bad, result)
                    shifted = "2030-06-15T18:20:01Z"
                    request["patch"]["notification_plan"]["custom_additions"][0]["schedule"]["start_at_utc"] = shifted
                    result["policies"][0]["notification"]["schedule"]["start_at_utc"] = shifted
                    with self.assertRaises(AssertionError):
                        self.assert_shared_slot(case, request, result)
        case = deepcopy(self.vectors["protected_selection"])
        case["predecessor"]["schedule"]["start_at_utc"] = "2030-06-15T18:20:01Z"
        with self.assertRaises(AssertionError):
            self.assert_shared_slot(case, self.fixture("update_protected")["request"], self.fixture("updated_protected"))

    def test_contradictory_protected_receipts(self):
        direct = self.fixture("materialized_mixed_protected")
        update = self.fixture("updated_mixed_protected")
        old = direct["creation_clock"]["protected_slots"][0]["predecessor_work_instance_id"]
        for name, base, edit in (
            ("protected reported current", direct, lambda r: r.update(created_work_instance_ids=[old])),
            ("protected reported retained", self.fixture("materialized_protected"), lambda r: r.update(retained_work_instance_ids=[old])),
            (
                "two witnesses",
                direct,
                lambda r: r["creation_clock"]["protected_slots"].append(
                    {"notification_opportunity_id": "opp_current", "predecessor_work_instance_id": "work_other"}
                ),
            ),
            ("outer selection", direct, lambda r: r["selected_notification_opportunity_ids"].reverse()),
            ("wrong count", update, lambda r: r["materialization"].update(opportunity_count="3")),
            ("wrong work count", update, lambda r: r["materialization"].update(work_instance_count="2")),
            (
                "mapped protected",
                update,
                lambda r: r["materialization"]["opportunity_work"][0].update(notification_opportunity_id="opp_current"),
            ),
            ("phantom work", update, lambda r: r["materialization"].update(work_instance_ids=["other"])),
            ("unclassified protected", update, lambda r: r["work_reconciliation"].update(protected_stale_work_instance_ids=[])),
        ):
            with self.subTest(name=name):
                bad = deepcopy(base)
                edit(bad)
                with self.assertRaises(AssertionError):
                    self.assert_selection(bad)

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
                if "creation_clock" in body.get("receipt", body):
                    self.assert_selection(body)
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
            family = row["name"].split("_")[0]
            prefix, tag = {
                "schedule": ("", "normalized-notification-schedule-hash"),
                "slot": ("notification_schedule_slot_", "notification-schedule-slot-key"),
                "opportunity": ("notification_opportunity_", "notification-opportunity-id"),
            }.get(family, ("work_instance_", "notification-work-instance-id"))
            self.assertEqual(row["result"], prefix + digest)
            version = 3 if row["name"] in ("target_restored", "target_restored_again") else 2
            self.assertEqual(json.loads(raw)["derivation_version"], f"spine.{tag}.v{version}")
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
        facts = {r["name"]: json.loads(r["preimage"]) for r in records}
        for step in ("600", "900"):
            schedule, slot, opp = (facts[f"{kind}_{step}"] for kind in ("schedule", "slot", "opportunity"))
            self.assertEqual(schedule["schedule"]["interval_seconds"], step)
            self.assertEqual(slot["interval_seconds"], step)
            self.assertEqual(slot["start_at_utc"], schedule["schedule"]["start_at_utc"])
            self.assertEqual(slot["start_at_utc"], "2030-06-15T18:00:00Z")
            self.assertEqual(slot["eligible_at_utc"], opp["eligible_at_utc"])
            self.assertEqual(
                (opp["item_id"], opp["notification_intent_id"], opp["eligible_at_utc"]),
                ("task_books", "intent_books", "2030-06-15T18:30:00Z"),
            )
        candidate = self.manifest["review_candidate"]
        self.assertEqual(candidate["identity_cases"], ["target_restored", "target_restored_again"])
        self.assertEqual(candidate["source"], "source_work_instance_id")
        previous = "original"
        for name in candidate["identity_cases"]:
            self.assertEqual(facts[name], facts["original"] | {
                "derivation_version": candidate["derivation"], candidate["source"]: ids[previous],
            })
            previous = name
        self.assertEqual(len({ids["original"], ids["target_restored"], ids["target_restored_again"]}), 3)
        expected_paths = {"cadence": ("original", "edited", "restored"), "route": ("original", "rerouted", "route_restored")}
        self.assertCountEqual(expected_paths, [p["transition"] for p in self.vectors["lineage"]])
        self.assertEqual(ids["restored"], ids["copy_forward"])
        for path in self.vectors["lineage"]:
            a, b, restored = path["materializations"]
            self.assertEqual(len({a, b, restored}), 3)
            names = expected_paths[path["transition"]]
            self.assertEqual([a, b, restored], [ids[n] for n in names])
            first, middle, last = [facts[n] for n in names]
            self.assertEqual(len({f["work_origin_policy_id"] for f in (first, middle, last)}), 3)
            self.assertEqual(first | {"work_origin_policy_id": last["work_origin_policy_id"]}, last)
            self.assertEqual(first["delivery_target_id"] == middle["delivery_target_id"], path["transition"] == "cadence")
            self.assertEqual(first["notification_opportunity_id"] == middle["notification_opportunity_id"], path["transition"] == "route")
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
            start, end = row["range"]
            # Both examples use finite skip. Finite admission uses the supplied
            # evaluation; only lifecycle admission also applies the trusted sample.
            selected = [
                slot
                for slot, floor in ((row["finite"], row["evaluated"]), (row["lifecycle"], max(row["evaluated"], row["sample"])))
                if max(start, floor) <= slot < end
            ]
            self.assertEqual(sorted(selected), row["selected"])
            self.assertEqual(len(selected) <= int(row["limit"]), row["commit"])
        for i, case in ((0, "mixed"), (2, "finite_before_sample")):
            row = self.vectors["mixed_limit"][i]
            request = self.fixture("create_" + case)["request"]
            result = self.fixture("created_" + case)
            self.assert_mixed_timing(row, request, result)
            day = self.vectors["day"] + "T"
            self.assertEqual(request["command_id"], result["command_id"])
            self.assertEqual(request["materialization"]["evaluated_at_utc"], day + row["evaluated"] + "Z")
            self.assertEqual(
                [request["materialization"]["range"][k] for k in ("range_start_local", "range_end_local")], [day + x for x in row["range"]]
            )
            self.assertEqual(
                result["receipt"]["creation_clock"],
                {
                    "supplied_at_utc": day + row["evaluated"] + "Z",
                    "trusted_at_utc": day + row["sample"] + "Z",
                    "effective_floor_utc": day + max(row["evaluated"], row["sample"], row["range"][0]) + "Z",
                    "selected_notification_opportunity_ids": ["opp_finite"],
                    "protected_slots": [],
                },
            )
            self.assertEqual(
                [
                    (r["policy_key"], r["notification_opportunity_id"], r["eligible_at_utc"])
                    for r in result["materialization"]["opportunity_work"]
                ],
                [("due", "opp_finite", day + row["finite"] + "Z")],
            )
        control = self.vectors["mixed_limit"][2]
        self.assertLess(control["evaluated"], control["finite"])
        self.assertLess(control["finite"], control["sample"])
        cleanup = load(self.fixtures / "cancelled_only.json")
        self.assertEqual(cleanup["effect"], self.vectors["cleanup"]["effect"])
        self.assertFalse(self.validator("responses.schema.json").is_valid({**cleanup, "cancelled_work_instance_ids": []}))

    def assert_mixed_timing(self, row, request, result):
        floor, end = self.assert_range(request, result)
        facts = result["materialization"]
        day = self.vectors["day"] + "T"

        def at(value):
            return datetime.fromisoformat(day + value + "Z")

        start = datetime.fromisoformat(facts["range_start_utc"])
        self.assertEqual((start, end), tuple(at(v) for v in row["range"]))
        self.assertEqual(facts["limit"], row["limit"])
        self.assertEqual(datetime.fromisoformat(facts["evaluated_at_utc"]), at(row["evaluated"]))
        self.assertEqual(datetime.fromisoformat(result["receipt"]["creation_clock"]["trusted_at_utc"]), at(row["sample"]))
        policies = {p["policy_key"]: p for p in request["notification_plan"]["custom_additions"]}
        returned = [p["notification"] for p in result["policies"] if p["policy_key"] == "while_open"]
        self.assertEqual(len(returned), 1)
        for field in ("schedule", "late_handling"):
            self.assertEqual(returned[0][field], policies["while_open"][field])
        due = request["scheduled_time"]
        due_instant = datetime.fromisoformat(due["local_date"] + "T" + due["local_time"]).replace(tzinfo=ZoneInfo(due["timezone"]))
        self.assertEqual(policies["due"]["schedule"]["kind"], "once")
        offset = policies["due"]["schedule"]["at"]
        self.assertEqual((offset["kind"], offset["offset_basis"]), ("target_offset", "elapsed"))
        finite = due_instant.astimezone(ZoneInfo("UTC")) + timedelta(seconds=int(offset["offset_seconds"]))
        self.assertEqual(finite, at(row["finite"]))
        repeat = policies["while_open"]["schedule"]
        phase = datetime.fromisoformat(repeat["start_at_utc"])
        step = timedelta(seconds=int(repeat["interval_seconds"]))
        nominal = phase + max(0, -((phase - start) // step)) * step
        self.assertEqual(nominal, at(row["lifecycle"]))
        self.assert_nominal(repeat, nominal)
        self.assertGreaterEqual(nominal + step, end)  # exactly one lifecycle candidate in these ranges
        self.assertEqual([policies[k]["late_handling"] for k in ("due", "while_open")], [{"kind": "skip"}] * 2)
        selected = sorted(
            (slot, key)
            for slot, key, threshold in ((finite, "due", max(start, at(row["evaluated"]))), (nominal, "while_open", floor))
            if threshold <= slot < end
        )
        self.assertEqual([slot for slot, _ in selected], [at(v) for v in row["selected"]])
        self.assertEqual(selected, [(datetime.fromisoformat(w["eligible_at_utc"]), w["policy_key"]) for w in facts["opportunity_work"]])

    def test_mixed_timing_rejects_drift(self):
        row = self.vectors["mixed_limit"][2]
        for label in ("offset", "phase", "request-limit", "response-limit", "both-limits", "request-start", "response-end"):
            request = self.fixture("create_finite_before_sample")["request"]
            result = self.fixture("created_finite_before_sample")
            policies = request["notification_plan"]["custom_additions"]
            if label == "offset":
                policies[1]["schedule"]["at"]["offset_seconds"] = "10"
            if label == "phase":
                policies[0]["schedule"]["start_at_utc"] = "2030-06-15T18:20:01Z"
            if label in ("request-limit", "both-limits"):
                request["materialization"]["limit"] = "2"
            if label in ("response-limit", "both-limits"):
                result["materialization"]["limit"] = "2"
            if label == "request-start":
                request["materialization"]["range"]["range_start_local"] = "2030-06-15T18:39:59"
            if label == "response-end":
                result["materialization"]["range_end_utc"] = "2030-06-15T18:41:59Z"
            with self.subTest(label=label), self.assertRaises(AssertionError):
                self.assert_mixed_timing(row, request, result)

        request = self.fixture("create_finite_before_sample")["request"]
        result = self.fixture("created_finite_before_sample")
        returned = next(p["notification"] for p in result["policies"] if p["policy_key"] == "while_open")
        returned["schedule"]["start_at_utc"] = "2030-06-15T18:40:45Z"
        with self.assertRaises(AssertionError):
            self.assert_mixed_timing(row, request, result)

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
        self.assertEqual(row["pages_per_cycle"], 1)
        covered = set(row["initially_covered"])
        resume = None

        def dt(time):
            return datetime.fromisoformat(self.vectors["day"] + "T" + time)

        for cycle in row["cycles"]:
            self.assertEqual(resume, cycle["resume_after"])
            begin, end = cycle["range"]
            instant = dt(self.vectors["start"])
            candidates = []
            while instant < dt(end):
                t = instant.time().isoformat()
                if begin <= t and (resume is None or t > resume):
                    candidates.append(t)
                instant += timedelta(seconds=int(self.vectors["interval_seconds"]))
            page = candidates[: row["page_size"]]
            created = [t for t in page if t not in covered]
            self.assertEqual(page, cycle["page"])
            self.assertEqual(created, cycle["created"])
            self.assertEqual(bool(created), cycle["writes"])
            covered.update(created)
            resume = page[-1] if len(candidates) > len(page) else None
        for command, stop in self.vectors["stops"].items():
            self.assertEqual(
                stop["unstarted_cleanup"], "owning_transaction" if command in {"schedule.update", "schedule.cancel"} else "scheduler"
            )
            self.assertFalse(stop["new_stale_attempt_after_commit"])
            self.assertTrue(stop["prior_attempt_preserved"])

    def test_readback_constraints_and_predecessor_compatibility(self):
        show = self.fixture("readback_completed_limited")
        v = self.validator("responses.schema.json")
        for prefix in ("notification_policies", "work_instances", "side_effect_attempts"):
            for key in (prefix, prefix + "_count", prefix + "_limit", prefix + "_truncated"):
                with self.subTest(key=key):
                    self.assertFalse(v.is_valid({k: x for k, x in show.items() if k != key}))
        row = show["work_instances"][0]
        self.assertEqual(row["reason_code"], "parent_lifecycle_terminal")
        for reason in (None, "notification_occurrence_stale", "notification_temporal_binding_stale", "unknown"):
            changed = deepcopy(show)
            if reason is None:
                del changed["work_instances"][0]["reason_code"]
            else:
                changed["work_instances"][0]["reason_code"] = reason
            self.assertFalse(v.is_valid(changed))
        self.assertEqual(self.fixture("readback_missed_slot")["work_instances"][0]["reason_code"], "notification_slot_missed")
        op = self.fixture("expanded")
        for state in ("completed", "cancelled", "archived"):
            sample = deepcopy(op)
            result = sample["opportunities"][0]
            result["lifecycle"] = state
            self.assertFalse(v.is_valid(sample))
            result.update(actionable=False, reason_code="notification_policy_disabled")
            v.validate(sample)  # prior failed predicate is not overwritten by terminal state
        err = self.fixture("frozen_read_failure")
        for command in ("schedule.show", "item.show"):
            for field in (None, "item_id", "contract_version"):
                candidate = deepcopy(err)
                candidate["command"] = command
                if field is None:
                    del candidate["error"]["field"]
                else:
                    candidate["error"]["field"] = field
                self.assertEqual(v.is_valid(candidate), field == "contract_version")
        bad = self.fixture("invalid_lifecycle_definition")
        finite = self.fixture("updated_due_bounded")
        for key in ("presentation", "presentation_hash"):
            finite["policies"][1][key] = bad["policies"][0][key]
        v.validate(finite)
        self.assertFalse(v.is_valid(bad))

    def test_protected_selection_and_replay(self):
        case = self.vectors["protected_selection"]
        direct, update, replay = [load(self.fixtures / case[k]) for k in ("direct_result", "composite_result", "replay_result")]
        request = self.fixture("update_protected")["request"]
        old = case["predecessor"]
        self.assertGreater(int(old["attempt_count"]), 0)
        self.assertEqual(old["attempt_started_at_utc"], old["nominal_at_utc"])
        self.assertEqual(old["nominal_at_utc"], case["slot"])
        self.assertEqual(utc_instant(case["slot"]), utc_instant(direct["creation_clock"]["effective_floor_utc"]))
        self.assertEqual(case["serialization_order"], ["predecessor_attempt_admitted", "cadence_edit_and_materialization"])
        self.assertEqual(case["item_id"], update["item_id"])
        self.assertEqual(case["continuing_intent_id"], update["policies"][0]["notification_intent_id"])
        self.assertNotEqual(old["policy_id"], update["policies"][0]["notification_policy_id"])
        self.assertEqual(request["command_id"], update["command_id"])
        self.assertEqual(
            request["patch"]["notification_plan"]["custom_additions"][0]["schedule"], update["policies"][0]["notification"]["schedule"]
        )
        selection = direct["selected_notification_opportunity_ids"]
        witness = direct["creation_clock"]["protected_slots"]
        self.assertEqual(selection, [case["selected_opportunity_id"]])
        self.assertEqual(direct["creation_clock"]["selected_notification_opportunity_ids"], selection)
        self.assertEqual(witness, [{"notification_opportunity_id": selection[0], "predecessor_work_instance_id": old["work_instance_id"]}])
        self.assertFalse(direct["changed"])
        self.assertNotIn("audit_id", direct)
        self.assertEqual(comparable_clock(update["receipt"]["creation_clock"]), comparable_clock(direct["creation_clock"]))
        self.assertEqual(update["work_reconciliation"]["protected_stale_work_instance_ids"], [witness[0]["predecessor_work_instance_id"]])
        self.assertEqual(update["materialization"]["opportunity_count"], "1")
        self.assertEqual(update["materialization"]["work_instance_count"], "0")
        self.assertEqual(update["materialization"]["opportunity_work"], [])
        self.assertEqual(update["phases"]["delivery"], "not_attempted")
        self.assertEqual(replay, update | {"effect": "schedule_update_replay"})
        self.assertEqual(replay["receipt"]["effect"], "schedule_updated")
        v = self.validator("responses.schema.json")
        for effect in ("notification_work_zero_selected", "notification_work_all_retained"):
            self.assertFalse(v.is_valid(direct | {"effect": effect}))
        self.assertFalse(v.is_valid(direct | {"audit_id": "invented"}))
        for result in (direct, update):
            changed = deepcopy(result)
            clock = changed.get("receipt", changed)["creation_clock"]
            clock["protected_slots"] = []
            self.assertFalse(v.is_valid(changed))
        changed = deepcopy(update)
        changed["materialization"]["state"] = "materialized"
        self.assertFalse(v.is_valid(changed))
        changed["materialization"]["state"] = "completed_zero_selected"
        self.assertFalse(v.is_valid(changed))

        # Protection need not be the only outcome in the command.
        cancelled = direct | {
            "changed": True,
            "audit_id": "audit_cleanup",
            "effect": "notification_work_cancelled_only",
            "cancelled_work_instance_ids": ["expired_other"],
        }
        v.validate(cancelled)
        mixed = deepcopy(direct)
        mixed["selected_notification_opportunity_ids"].append("op_other")
        mixed["creation_clock"]["selected_notification_opportunity_ids"].append("op_other")
        mixed["retained_work_instance_ids"] = ["work_other"]
        mixed["limit"] = "2"
        v.validate(mixed)
        self.assertFalse(v.is_valid(mixed | {"effect": "notification_work_all_retained"}))

    def test_bounded_expansion_and_dry_run_not_replay(self):
        v = self.validator("responses.schema.json")
        for name in ("updated_due_bounded", "updated_mixed_protected", "updated_protected"):
            result = self.fixture(name)
            result["phases"]["opportunities"] = "not_requested"
            self.assertFalse(v.is_valid(result), name)
        dry = self.fixture("dry_run_create_mixed")
        self.assertEqual(dry, self.fixture("created_mixed") | {"dry_run": True})
        v.validate(dry)
        for result in (self.fixture("replayed_protected"), self.fixture("created_mixed") | {"effect": "schedule_create_replay"}):
            v.validate(result)
            self.assertFalse(v.is_valid(result | {"dry_run": True}))

    def test_zero_limit_readback(self):
        v = self.validator("responses.schema.json")
        show = self.fixture("readback_completed_limited")
        details = {
            "notification_policies": self.fixture("readback")["notification_policies"][0],
            "work_instances": show["work_instances"][0],
            "side_effect_attempts": {
                "attempt_id": "attempt_1",
                "work_instance_id": "work_1",
                "item_id": "task_books",
                "adapter_name": "test",
                "idempotency_key": "key",
                "attempt_status": "started",
                "request_payload_hash": "a" * 64,
                "request_hash": "b" * 64,
                "attempted_at_utc": "2030-06-15T18:40:00Z",
            },
        }
        for prefix, detail in details.items():
            for count in ("0", "1"):
                truncated = count != "0"
                sample = show | {prefix: [], prefix + "_limit": "0", prefix + "_count": count, prefix + "_truncated": truncated}
                with self.subTest(prefix=prefix, count=count):
                    v.validate(sample)
                    self.assertFalse(v.is_valid(sample | {prefix + "_truncated": not truncated}))
                    self.assertFalse(v.is_valid(sample | {prefix: [detail]}))
                    v.validate(sample | {prefix: [detail], prefix + "_limit": "1", prefix + "_count": "1", prefix + "_truncated": False})

    def test_terminal_first_predicate(self):
        v = self.validator("responses.schema.json")
        op = self.fixture("expanded")
        reasons = (
            "notification_policy_disabled",
            "item_inactive",
            "task_not_open",
            "event_not_scheduled",
            "occurrence_non_actionable",
            "delivery_target_unavailable",
            "notification_schedule_conflict",
        )
        for state in ("archived", "completed", "cancelled"):
            for reason in reasons:
                row = op["opportunities"][0] | {"lifecycle": state, "reason_code": reason, "actionable": False}
                allowed = ("notification_policy_disabled", "item_inactive" if state == "archived" else "task_not_open")
                with self.subTest(state=state, reason=reason):
                    self.assertEqual(v.is_valid(op | {"opportunities": [row]}), reason in allowed)

    def test_standalone_exclusion_is_not_an_invalid_recurrence_example(self):
        bad = self.fixture("invalid_recurring_lifecycle")
        timed = bad["request"]["scheduled_time"]
        self.validator("../schedule-create-request.schema.json#/$defs/scheduledTime").validate(timed)
        self.assertFalse(self.validator("requests.schema.json").is_valid(bad))
        del timed["recurrence"]
        self.assertEqual(bad, self.fixture("create_mixed"))

    def test_due_move_preserves_phase_in_bounded_update(self):
        before = self.fixture("created_mixed")
        request = self.fixture("update_due_bounded")["request"]
        result = self.fixture("updated_due_bounded")
        self.assertEqual(request["command_id"], result["command_id"])
        self.assertEqual(request["target_version"], before["current_version"])
        self.assertEqual(before["scheduled_time"]["local_time"], "18:41:00")
        self.assertEqual(request["patch"]["scheduled_time"]["local_time"], result["scheduled_time"]["local_time"])
        self.assertEqual(result["scheduled_time"]["utc_instant"], "2030-06-15T19:10:00Z")
        self.assertEqual(result["changed_dimensions"], ["scheduled_time"])
        old, new = before["policies"][0], result["policies"][0]
        self.assertEqual((old["notification"], old["notification_intent_id"]), (new["notification"], new["notification_intent_id"]))
        clock = result["receipt"]["creation_clock"]
        facts = result["materialization"]
        self.assertEqual(clock["supplied_at_utc"], request["materialization"]["evaluated_at_utc"])
        self.assertEqual(clock["trusted_at_utc"], "2030-06-15T18:48:01Z")
        slot = facts["opportunity_work"][0]
        self.assertEqual(clock["selected_notification_opportunity_ids"], [slot["notification_opportunity_id"]])
        self.assertEqual(slot["eligible_at_utc"], "2030-06-15T18:50:00Z")
        self.assertEqual(slot["notification_policy_id"], new["notification_policy_id"])
        self.assertEqual(result["work_reconciliation"]["cancelled_work_instance_ids"], before["materialization"]["work_instance_ids"])
        self.assert_due_move_range(request, result)
        result["materialization"]["range_end_utc"] = slot["eligible_at_utc"]
        with self.assertRaises(AssertionError):  # inconsistent endpoints
            self.assert_due_move_range(request, result)
        request["materialization"]["range"]["range_end_local"] = slot["eligible_at_utc"][:-1]
        with self.assertRaises(AssertionError):  # matching endpoints, but selected instant is now excluded
            self.assert_due_move_range(request, result)
        request["materialization"]["range"]["range_end_local"] = "2030-06-15T19:01:00"
        result["materialization"]["range_end_utc"] = "2030-06-15T19:01:00Z"
        with self.assertRaises(AssertionError):  # 18:50 and 19:00 exceed limit one
            self.assert_due_move_range(request, result)
        request["materialization"]["limit"] = result["materialization"]["limit"] = "2"
        with self.assertRaises(AssertionError):  # both fit, but 19:00 is missing
            self.assert_due_move_range(request, result)

    def assert_due_move_range(self, request, result):
        floor, end = self.assert_range(request, result)
        self.assert_selection(result)
        policy = next(p for p in result["policies"] if p["policy_key"] == "while_open")
        schedule = policy["notification"]["schedule"]
        phase = datetime.fromisoformat(schedule["start_at_utc"])
        step = timedelta(seconds=int(schedule["interval_seconds"]))
        if "cutoff_at_utc" in schedule:
            end = min(end, datetime.fromisoformat(schedule["cutoff_at_utc"]))
        first = phase + max(0, -((phase - floor) // step)) * step
        count = max(0, -((first - end) // step))
        self.assertLessEqual(count, int(request["materialization"]["limit"]))
        mapped = [
            datetime.fromisoformat(row["eligible_at_utc"])
            for row in result["materialization"]["opportunity_work"]
            if row["notification_policy_id"] == policy["notification_policy_id"]
        ]
        self.assertCountEqual(mapped, [first + n * step for n in range(count)])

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
