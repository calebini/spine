"""Source-only contract checks. No Spine imports, ledger, or worker."""

import hashlib
import json
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "contracts/schemas"
FIXTURES = ROOT / "tests/fixtures/subject_timezones"


def load(path):
    return json.loads(path.read_text())


def utc(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def wall_oracle(case, limits):
    """Enumerate both folds and round-trip. Never guess missing candidate data."""
    periods = [(utc(p["start"]), utc(p["end"]), p["zone"]) for p in case["periods"]]

    def effective(at):
        return next((z for a, b, z in periods if a <= at < b), case["home"])

    expression = case["expression"]
    if expression["kind"] == "relative_day":
        ref = utc(expression["reference_utc"])
        z = effective(ref)
        if not z or z in case["unavailable"]:
            return "date_required"
        day = ref.astimezone(ZoneInfo(z)).date()
        if expression["day"] == "tomorrow":
            day += timedelta(days=1)
        day = day.isoformat()
    else:
        day = expression["local_date"]
    wall = datetime.fromisoformat(day + "T" + expression["local_time"])
    nominal = wall.replace(tzinfo=UTC)
    span = timedelta(days=1)
    start, end = nominal - span, nominal + span
    intersecting = sorted((a, b, z) for a, b, z in periods if a < end and b > start)
    if len(intersecting) > limits["max_candidate_periods"]:
        return "resource_limit"
    zones = {z for _, _, z in intersecting}
    covered_to = start
    for a, b, _ in intersecting:
        if a > covered_to:
            break
        covered_to = max(covered_to, b)
    if case["home"] and covered_to < end:
        zones.add(case["home"])
    if len(zones) > limits["max_candidate_zones"]:
        return "resource_limit"
    pairs = set()
    for z in zones:
        if z in case["unavailable"]:
            return "time_unresolved"
        zone = ZoneInfo(z)
        candidates = {wall.replace(tzinfo=zone, fold=f).astimezone(UTC) for f in (0, 1)}
        valid = {t for t in candidates if t.astimezone(zone).replace(tzinfo=None) == wall}
        applicable = {t for t in valid if effective(t) == z}
        if len(valid) > 1 and applicable:
            return "time_unresolved"
        pairs.update((z, t) for t in applicable)
    if len(pairs) != 1:
        return "time_unresolved"
    z, instant = pairs.pop()
    return {"timezone": z, "utc_instant": instant.strftime("%Y-%m-%dT%H:%M:%SZ")}


class SubjectTimezoneContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract = load(ROOT / "contracts/subject-timezones.v1.json")
        # Ignore non-schema JSON and do not resolve references over the network.
        docs = [load(p) for p in SCHEMAS.rglob("*.schema.json")]
        cls.registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in docs if "$id" in s and "$schema" in s)
        cls.wire = load(FIXTURES / "wire.json")

    def validator(self, row):
        name = row["command"]
        link = self.contract["timezone_failure"] if row["side"] == "failure" else self.contract["commands"][name][row["side"]]
        path, _, fragment = link.partition("#")
        schema = load(ROOT / self.contract["schema_directory"] / path)
        envelope_body = {"$ref": schema["$id"] + ("#" + fragment if fragment else "")}
        if row["side"] in {"success", "failure"}:
            envelope_body["properties"] = {"command": {"const": name}}
            envelope_body["required"] = ["command"]
        return Draft202012Validator(
            envelope_body,
            registry=self.registry,
            format_checker=FormatChecker(),
        )

    def test_ratified_schemas_and_all_wire_surfaces(self):
        manifest = load(ROOT / "contracts/subject-timezones-fixture-manifest.json")
        for declaration in (self.contract, manifest):
            self.assertEqual(declaration["status"], "implemented_trusted_local")
            self.assertEqual(declaration["ratified"], "2026-12-11")
            self.assertIs(declaration["runtime_verified"], True)
        for path in (ROOT / self.contract["schema_directory"]).glob("*.schema.json"):
            Draft202012Validator.check_schema(load(path))
        covered = set()
        for name, row in self.wire.items():
            with self.subTest(name=name):
                self.validator(row).validate(row["body"])
                covered.add((row["command"], row["side"]))
        for name in self.contract["commands"]:
            self.assertTrue({(name, "request"), (name, "success")} <= covered)

    def test_rejected_wire_mutations(self):
        for name, row in load(FIXTURES / "invalid-wire.json").items():
            with self.subTest(name=name):
                self.assertFalse(self.validator(row).is_valid(row["body"]))

    def test_plan_and_apply_bind_identical_normalized_grant(self):
        plan = self.wire["planned"]["body"]
        fields = load(ROOT / "contracts/local-ownership-bootstrap.v1.json")["plan_hash_fields"]
        normalized = {k: plan[k] for k in fields}
        data = json.dumps(normalized, separators=(",", ":"), sort_keys=True).encode()
        self.assertEqual(plan["plan_hash"], hashlib.sha256(data).hexdigest())
        self.assertEqual(self.wire["apply"]["body"]["plan"], plan)
        self.assertEqual(self.wire["applied"]["body"]["plan_hash"], plan["plan_hash"])
        self.assertEqual(plan["normalized_plan"]["grants"], self.wire["grant_plan"]["body"]["grants"])
        self.assertEqual({r["id"] for r in plan["references"]}, {"subject_caleb", "subject_lynn"})

    def test_resolution_vectors(self):
        for case in load(FIXTURES / "resolution.json"):
            with self.subTest(case=case["id"]):
                self.assertEqual(wall_oracle(case, self.contract["limits"]), case["expected"])

    def test_adjacent_coverage_does_not_hide_a_gap_or_an_applicable_unavailable_zone(self):
        case = next(c for c in load(FIXTURES / "resolution.json") if c["id"] == "unavailable_home_fully_covered")
        (period,) = case["periods"]
        split = "2026-12-15T00:00:00Z"
        left, right = {**period, "end": split}, {**period, "start": split}
        for periods, expected in (
            ([right, left], case["expected"]),
            ([left, {**right, "start": "2026-12-15T00:00:01Z"}], "time_unresolved"),
            ([left, {**right, "zone": case["home"]}], "time_unresolved"),
        ):
            with self.subTest(periods=periods):
                self.assertEqual(wall_oracle({**case, "periods": periods}, self.contract["limits"]), expected)

    def test_period_limit_counts_intersections_not_distinct_zones(self):
        base = utc("2026-12-15T00:00:00Z")

        def period(minute):
            def stamp(m):
                return (base + timedelta(minutes=m)).strftime("%Y-%m-%dT%H:%M:%SZ")

            return {"zone": "Etc/UTC", "start": stamp(minute), "end": stamp(minute + 1)}

        hundred = [period(i) for i in range(100)]
        case = {
            "expression": {"kind": "date", "local_date": "2026-12-15", "local_time": "09:00:00"},
            "home": "Europe/Paris",
            "unavailable": [],
        }
        home = {"timezone": "Europe/Paris", "utc_instant": "2026-12-15T08:00:00Z"}
        for periods, expected in ((hundred + [period(-1440)], home), (hundred + [period(540)], "resource_limit")):
            self.assertEqual(wall_oracle({**case, "periods": periods}, self.contract["limits"]), expected)

    def test_fresh_dry_run_release_vectors(self):
        case = next(c for c in load(FIXTURES / "transitions.json") if c["id"] == "fresh_create_dry_run")
        self.assertEqual(
            {tuple(row[k] for k in ("use", "scope", "people")) for row in case["release_cases"]},
            {(True, True, True), (False, True, True), (True, False, True), (True, True, False)},
        )
        for release in case["release_cases"]:
            with self.subTest(release=release):
                example = self.wire[release["response"]]
                body = {**example["body"], **release["body_patch"]}
                validator = self.validator({**example, "command": "schedule.create"})
                validator.validate(body)
                self.assertEqual(body["ok"], all(release[k] for k in ("use", "scope", "people")))
                self.assertFalse(validator.is_valid({**body, "preview_guard": "must-not-issue"}))
                if body["ok"]:
                    self.assertIs(body["dry_run"], True)
                    self.assertEqual(body["effect"], "schedule_created")
                    self.assertEqual(body["receipt"]["effect"], "schedule_created")
                else:
                    self.assertEqual(set(body), {"ok", "command", "error"})
                    self.assertEqual(body["error"]["code"], "access_denied")

    def test_public_projection_and_pin_separation(self):
        body = self.wire["converted"]["body"]
        canonical = body["canonical"]["value"]
        display = body["display"]
        self.assertEqual(canonical["utc_instant"], display["utc_instant"])
        self.assertNotEqual(canonical["timezone_database_version"], display["timezone_database_version"])
        for instant in [canonical, display]:
            wall = utc(instant["utc_instant"]).astimezone(ZoneInfo(instant["timezone"]))
            self.assertEqual(wall.time().isoformat(), instant["local_time"])
            self.assertEqual(int(wall.utcoffset().total_seconds()), int(instant["offset_seconds"]))
        fallback = self.wire["canonical_only"]["body"]
        self.assertEqual(fallback["canonical"], body["canonical"])
        self.assertIsNone(fallback["display"])

    def test_display_uses_selected_release_data_not_just_its_label(self):
        case = next(c for c in load(FIXTURES / "transitions.json") if c["id"] == "display_release_offsets")
        offsets = case["offset_seconds_by_release"]
        converted = self.wire["converted"]["body"]
        canonical = converted["canonical"]["value"]
        current = "2026e"
        self.assertEqual((canonical["utc_instant"], canonical["timezone_database_version"]), ("2026-12-15T08:00:00Z", "2026a"))
        self.assertNotEqual(offsets[canonical["timezone_database_version"]], offsets[current])
        for available, name in ((offsets, "converted"), ({"2026a": offsets["2026a"]}, "canonical_only")):
            body = self.wire[name]["body"]
            self.assertEqual(body["canonical"], converted["canonical"])
            if current not in available:
                self.assertIsNone(body["display"])
                continue
            display = body["display"]
            wall = utc(canonical["utc_instant"]) + timedelta(seconds=available[current])
            self.assertEqual(display["timezone_database_version"], current)
            self.assertEqual(display["utc_instant"], canonical["utc_instant"])
            self.assertEqual(display["offset_seconds"], str(available[current]))
            self.assertEqual((display["local_date"], display["local_time"]), (wall.date().isoformat(), wall.time().isoformat()))

    def test_inventory_and_private_evidence_boundary(self):
        manifest = load(ROOT / "contracts/subject-timezones-fixture-manifest.json")
        self.assertEqual(set(manifest["fixtures"].values()), {p.name for p in FIXTURES.glob("*.json")})
        schema = load(ROOT / self.contract["schema_directory"] / manifest["restricted_evidence_schema"])
        private = load(FIXTURES / manifest["fixtures"]["restricted_evidence"])
        validator = Draft202012Validator(schema, registry=self.registry, format_checker=FormatChecker())
        validator.validate(private)
        self.assertFalse(validator.is_valid({**private, "reference_conversion": None}))
        self.assertEqual(private["requested_basis"]["expression"]["reference_utc"], private["reference_conversion"]["utc_instant"])
        for name in ("resolved", "public_receipt_example", "converted", "denied"):
            row = self.wire[name]
            self.assertFalse(self.validator(row).is_valid({**row["body"], "resolution_evidence": private}))
        scenarios = load(FIXTURES / manifest["fixtures"]["runtime_acceptance_scenarios"])
        self.assertEqual(len(scenarios), len({case["id"] for case in scenarios}))
        self.assertTrue(all(case["outcome"] and case["unchanged"] for case in scenarios))

    def test_private_evidence_in_an_open_subobject_is_not_a_public_projection(self):
        private = load(FIXTURES / "restricted-evidence.json")

        def embeds_evidence(value):
            if isinstance(value, dict):
                return value.get("evidence_contract") == private["evidence_contract"] or any(embeds_evidence(v) for v in value.values())
            return isinstance(value, list) and any(embeds_evidence(v) for v in value)

        for row in self.wire.values():
            if row["side"] != "request":
                self.assertFalse(embeds_evidence(row["body"]))
        row = self.wire["public_receipt_example"]
        leak = {**row["body"], "archetype": {"resolution_evidence": private}}
        self.validator(row).validate(leak)  # Shape is intentionally inherited, not a disclosure gate.
        self.assertTrue(embeds_evidence(leak))

    def test_preview_guard_only_on_commit_and_compatible_grant_revoke(self):
        create = self.wire["create"]
        guarded = {**create["body"], "preview_guard": "unchanged-guard"}
        self.validator(create).validate(guarded)
        preview = self.wire["relative_preview"]
        self.assertFalse(self.validator(preview).is_valid({**preview["body"], "proposed_create": guarded}))
        grant = self.wire["grant_plan"]
        revoke = self.wire["revoke"]
        self.validator(grant).validate({**grant["body"], "grants": grant["body"]["grants"] + revoke["body"]["grants"]})

    def test_predecessors_remain_closed(self):
        for name, path, version in (
            ("grant_plan", "local-ownership-bootstrap/provisioning-plan-request.v3.schema.json", "spine.trusted-web-provisioning.v3"),
            ("create", "people/schedule-create-request-v4.schema.json", "spine.schedule-create.v4"),
        ):
            previous = load(SCHEMAS / path)
            validator = Draft202012Validator(previous, registry=self.registry)
            self.assertFalse(validator.is_valid({**self.wire[name]["body"], "contract_version": version}))
