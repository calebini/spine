"""SPINE-105 grace contract and pure timing checks. No real clocks, ledger or sender."""

import hashlib
import json
import unittest
from copy import deepcopy
from datetime import timedelta

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from spine.core.task_completion_grace import GraceSchedule
from tests.test_task_completion_reminder_contracts import FORMATS, ROOT, load, utc_instant


def merge_patch(target, patch):
    """RFC 7396, applied only to in-memory copies of digest-checked schemas."""
    if not isinstance(patch, dict):
        return deepcopy(patch)
    result = dict(target) if isinstance(target, dict) else {}
    for key, value in patch.items():
        if value is None:
            result.pop(key, None)
        else:
            result[key] = merge_patch(result.get(key), value)
    return result


class GraceContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        draft = load(ROOT / "contracts/task-completion-grace.draft.json")
        base = load(ROOT / draft["base_manifest"])
        cls.fixtures = ROOT / base["fixture_root"]
        cls.cases = load(ROOT / draft["fixtures"])
        cls.retry_readback = load(ROOT / draft["retry_readback"])
        cls.policy = cls.cases["policy"]
        cls.schemas = {}
        root = ROOT / "contracts/schemas"
        resources = [load(p) for p in root.rglob("*.schema.json")]
        for name, patch in draft["patches"].items():
            data = (ROOT / base["schema_root"] / name).read_bytes()
            if hashlib.sha256(data).hexdigest() != draft["sha256"][name]:
                raise ValueError(f"review the changed grace contract dependency {name}")
            original = json.loads(data)
            changed = merge_patch(original, patch)
            Draft202012Validator.check_schema(changed)
            resources.append(changed)
            cls.schemas[name.split(".")[0]] = (original["$id"], changed["$id"])
        cls.registry = Registry().with_resources((r["$id"], Resource.from_contents(r)) for r in resources if "$id" in r)

    def validator(self, name, frozen=False):
        file, _, fragment = name.partition("#")
        uri = self.schemas[file][0 if frozen else 1]
        return Draft202012Validator({"$ref": uri + "#" + fragment}, registry=self.registry, format_checker=FORMATS)

    def fixture(self, name):
        return load(self.fixtures / (name + ".json"))

    def test_grace_is_explicit_and_versioned(self):
        validator = self.validator("policy")
        validator.validate(self.policy)
        validator.validate(self.policy | {"late_handling": {"kind": "skip"}})
        legacy = self.policy | {"authoring_contract": "spine.notification-schedule-authoring.v3"}
        self.assertFalse(self.validator("policy", frozen=True).is_valid(legacy))
        for seconds in ("1", "60", "21600", "31557599", "31557600"):
            validator.validate(self.policy | {"late_handling": {"kind": "deliver_within", "grace_seconds": seconds}})
        for seconds in (None, 60, "00", "0", "01", "-1", "1.5", "31557601", "31557600\n"):
            with self.subTest(seconds=seconds):
                late = {"kind": "deliver_within", "grace_seconds": seconds}
                self.assertFalse(validator.is_valid(self.policy | {"late_handling": late}))
        for invalid in ({"kind": "deliver_within"}, {"kind": "skip", "grace_seconds": "60"}):
            self.assertFalse(validator.is_valid(self.policy | {"late_handling": invalid}))

    def test_all_selectors_keep_the_grace_branch_out_of_frozen_contracts(self):
        # Structural examples only. Request and response fixtures are independent.
        cases = [
            ("direct_create", "direct_create_success", "notification-schedule-authoring", 4),
            ("direct_edit", "direct_edit_success", "notification-schedule-authoring", 4),
            ("direct_disable", "direct_disable_success", "notification-schedule-authoring", 4),
            ("opportunities", "expanded", "notification-opportunities", 3),
            ("materialize", "materialized_protected", "notification-work-materialize", 3),
            ("create_mixed", "created_mixed", "schedule-create", 7),
            ("update", "updated", "schedule-update", 6),
            ("show", "readback", "schedule-show", 4),
        ]
        for req, res, family, version in cases:
            with self.subTest(command=family, fixture=req):
                request, response = self.fixture(req), self.fixture(res)
                self.validator("requests", frozen=True).validate(request)
                self.validator("responses", frozen=True).validate(response)
                payload = request["request"]
                prior_version = payload["contract_version"]
                payload["contract_version"] = f"spine.{family}.v{version}"
                suffix = "-response" if "receipt" in response or req.startswith("direct_") else ""
                response["response_contract"] = f"spine.{family}{suffix}.v{version}"
                if req.startswith("direct_"):
                    if req != "direct_disable":
                        authoring = payload.get("patch", payload)["notification"]
                        authoring["late_handling"] = self.policy["late_handling"]
                        legacy = deepcopy(request)
                        legacy["request"]["contract_version"] = prior_version
                        self.assertFalse(self.validator("requests", frozen=True).is_valid(legacy))
                        authoring["authoring_contract"] = self.policy["authoring_contract"]
                    response["notification"] = self.policy
                elif req in ("create_mixed", "update"):
                    addition = payload.get("patch", payload)["notification_plan"]["custom_additions"][0]
                    addition["late_handling"] = self.policy["late_handling"]
                    legacy = deepcopy(request)
                    legacy["request"]["contract_version"] = prior_version
                    self.assertFalse(self.validator("requests", frozen=True).is_valid(legacy))
                    response["policies"][0]["notification"] = self.policy | {"schedule": addition["schedule"]}
                    response["receipt"]["receipt_contract"] = f"spine.{family}-receipt.v{version}"
                elif req == "show":
                    policy = response["notification_policies"][0]
                    self.assertFalse(self.validator("responses").is_valid(response))
                    response["uncertain_attempt_count"] = "0"
                    self.assertFalse(self.validator("responses").is_valid(response))
                    response["grace_work"] = []
                    self.validator("responses").validate(response)
                    policy.update(late_handling=self.policy["late_handling"], schedule=self.policy["schedule"])
                    legacy = response | {"response_contract": "spine.schedule-show.v3"}
                    del legacy["uncertain_attempt_count"]
                    del legacy["grace_work"]
                    self.assertFalse(self.validator("responses", frozen=True).is_valid(legacy))
                    self.assertFalse(self.validator("responses").is_valid(response))
                    policy.update(
                        contract_version="spine.notification-schedule.contract.v3",
                        normalization_version="spine.notification-schedule.normalization.v3",
                    )
                    self.assertFalse(self.validator("responses").is_valid(response))
                    policy.update(
                        origin_effective_at_utc=self.cases["origin_effective_at_utc"],
                        normalized_notification_schedule_hash=self.cases["normalized_notification_schedule_hash"],
                    )
                for name, doc in (("requests", request), ("responses", response)):
                    self.validator(name).validate(doc)
                    self.assertFalse(self.validator(name, frozen=True).is_valid(doc))

    def test_policy_version_and_grace_are_bound_to_the_hash(self):
        fields = {k: self.policy[k] for k in ("target", "schedule", "late_handling")}
        fields.update(
            derivation_version="spine.normalized-notification-schedule-hash.v3",
            contract_version="spine.notification-schedule.contract.v3",
            normalization_version="spine.notification-schedule.normalization.v3",
            canonical_json_version="spine.canonical-json.v1",
        )
        encoded = json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(hashlib.sha256(encoded).hexdigest(), self.cases["normalized_notification_schedule_hash"])

    def test_latest_slot_examples_by_independent_bounded_enumeration(self):
        def stamp(time):
            return "2030-06-15T" + time + "Z"

        def at(time):
            return utc_instant(stamp(time))

        start = utc_instant(self.policy["schedule"]["start_at_utc"])[0]
        for case in self.cases["due"]:
            with self.subTest(case=case):
                sample = at(case["sample"])
                evaluation = max(sample, at(case.get("supplied", case["sample"])))
                cadence = int(case.get("interval", self.policy["schedule"]["interval_seconds"]))
                grace = int(case.get("grace", self.policy["late_handling"]["grace_seconds"]))
                effective = at(case["effective"]) if "effective" in case else utc_instant(self.cases["origin_effective_at_utc"])
                slots = [start + timedelta(seconds=n) for n in range(0, 86400, cadence)]
                latest = max((t for t in slots if t <= sample[0]), default=None)
                selected = None
                if latest is not None:
                    time = latest.strftime("%H:%M:%S")
                    if (
                        effective <= at(time)
                        and evaluation <= (latest + timedelta(seconds=grace), 0)
                        and evaluation < (latest + timedelta(seconds=cadence), 0)
                        and ("cutoff" not in case or evaluation < at(case["cutoff"]))
                        and ("range_end" not in case or at(time) < at(case["range_end"]))
                    ):
                        selected = time
                self.assertEqual(selected, case["expected"])
                timing = GraceSchedule(
                    start_at_utc=self.policy["schedule"]["start_at_utc"],
                    interval_seconds=cadence,
                    grace_seconds=grace,
                    origin_effective_at_utc=stamp(case["effective"]) if "effective" in case else self.cases["origin_effective_at_utc"],
                    cutoff_at_utc=stamp(case["cutoff"]) if "cutoff" in case else None,
                )
                planned = timing.slots(
                    range_start_utc=stamp("00:00:00"),
                    range_end_utc=stamp(case.get("range_end", "23:59:59")),
                    evaluated_at_utc=stamp(case.get("supplied", case["sample"])),
                    trusted_at_utc=stamp(case["sample"]),
                )
                due = [t for t in planned if utc_instant(t) <= sample]
                self.assertEqual(due, [stamp(selected)] if selected is not None else [])
                if "recovery" in case:
                    self.assertEqual(bool(due) and utc_instant(due[0]) < evaluation, case["recovery"])

    def test_retry_decisions_for_the_daily_slot(self):
        # Abstract histories on one open task, unchanged destination and known lineage.
        # Assume a five-minute delay per attempt and a three-attempt binding unless specified.
        retry = self.cases["retry"]
        nominal = utc_instant(retry["eligible_at_utc"])[0]
        delay = utc_instant(retry["next_attempt_at_utc"])[0] - nominal
        deadline = nominal + timedelta(seconds=int(self.policy["late_handling"]["grace_seconds"]))
        for case in self.cases["retry_decisions"]:
            with self.subTest(case=case):
                history = case["history"]
                now = utc_instant("2030-06-15T" + case["now"] + "Z")[0]
                last_start = utc_instant("2030-06-15T" + case.get("last_start", "09:00:00") + "Z")[0]
                confirmed = bool(history) and all(outcome == "temporary_refusal" for outcome in history)
                eligible = (
                    len(history) < case.get("max_attempts", 3)
                    and last_start + delay <= now <= deadline
                    and ("cutoff" not in case or case["now"] < case["cutoff"])
                    and len(set(case.get("origins", ["A"]))) == 1
                    and confirmed
                )
                self.assertEqual(eligible, case["allow"])

    def test_recovery_receipt_and_distinct_retry_attempts(self):
        response = self.cases["recovery"]
        self.validator("responses").validate(response)
        clock = response["creation_clock"]
        evidence = clock["recovery"]
        selected = [evidence["notification_opportunity_id"]]
        self.assertEqual(clock["selected_notification_opportunity_ids"], selected)
        self.assertEqual(response["selected_notification_opportunity_ids"], selected)
        self.assertLess(utc_instant(evidence["eligible_at_utc"]), utc_instant(clock["effective_floor_utc"]))
        self.assertFalse(self.validator("policy#/$defs/clock", frozen=True).is_valid(clock))
        self.assertFalse(self.validator("policy#/$defs/clock").is_valid(clock | {"selected_notification_opportunity_ids": []}))
        retry = self.cases["retry"]
        # Independent scenario with an on-time first attempt for the same nominal slot.
        self.assertEqual(retry["eligible_at_utc"], evidence["eligible_at_utc"])
        first, second = retry["attempts"]
        self.assertEqual(first["reason_code"], "notification_retryable_nonacceptance")
        self.assertEqual((first["attempt_status"], second["attempt_status"]), ("failed", "succeeded"))
        self.assertLess(first["attempted_at_utc"], retry["next_attempt_at_utc"])
        self.assertLessEqual(retry["next_attempt_at_utc"], second["attempted_at_utc"])
        work = retry["work_instance_id"]
        for n, attempt in enumerate(retry["attempts"], 1):
            self.assertEqual(attempt["attempt_id"], f"openclaw-attempt-{work}-{n}")
            self.assertEqual(attempt["idempotency_key"], f"openclaw:{work}:{n}")
            self.assertEqual(attempt["provider_idempotency_key"], f"openclaw-delivery:{work}")

    def test_retry_readback_joins_attempts_to_renderings_and_original_work(self):
        response = deepcopy(self.retry_readback)
        validate = self.validator("responses").validate
        validate(response)
        retry = self.cases["retry"]
        (work,) = response["work_instances"]
        self.assertEqual(response["lifecycle"]["opportunities"], {"state": "expanded", "count": "1"})
        self.assertEqual(response["uncertain_attempt_count"], "0")
        self.assertEqual(work["work_instance_id"], retry["work_instance_id"])
        self.assertEqual(work["status"], "succeeded")
        for attempt, expected in zip(response["side_effect_attempts"], retry["attempts"], strict=True):
            source = attempt["notification_rendering"]["source_input"]
            for key in ("attempt_id", "attempted_at_utc"):
                self.assertEqual(source[key], expected[key])
                self.assertEqual(attempt[key], expected[key])
            for key in ("work_instance_id", "notification_opportunity_id", "eligible_at_utc"):
                self.assertEqual(source[key], work[key])
            self.assertEqual(attempt["work_instance_id"], work["work_instance_id"])
            self.assertEqual(attempt["attempt_status"], expected["attempt_status"])
            self.assertNotIn("provider_idempotency_key", attempt)

        first, second = [a["notification_rendering"] for a in response["side_effect_attempts"]]
        self.assertEqual(first["source_input"]["rendered_item_version"], "1")
        self.assertEqual(first["body_text"], "Reminder: Unpack the books")
        self.assertEqual(second["source_input"]["rendered_item_version"], response["item"]["current_version"])
        self.assertEqual(second["body_text"], "Reminder: " + response["item"]["current_common"]["title"])
        self.assertNotEqual(first["body_text"], second["body_text"])
        self.assertEqual(
            response["grace_work"],
            [
                {
                    "work_instance_id": work["work_instance_id"],
                    "started_attempt_count": "0",
                    "uncertain_attempt_count": "0",
                    "transient_refusal_count": "1",
                }
            ],
        )

    def test_unresolved_start_remains_visible_with_zero_attempt_details(self):
        response = deepcopy(self.retry_readback)
        validator = self.validator("responses")
        # A persisted start without a recorded outcome says nothing about whether the sender is still running.
        first, _ = response["side_effect_attempts"]
        first.update(attempt_status="started")
        del first["reason_code"], first["completed_at_utc"]
        response.update(side_effect_attempts=[first], side_effect_attempts_count="1")
        (work,) = response["work_instances"]
        work.update(status="in_progress", attempt_count="1", updated_at_utc=first["attempted_at_utc"])
        del work["reason_code"]
        response["lifecycle"]["work"]["status_counts"].update(in_progress="1", succeeded="0")
        delivery = response["lifecycle"]["delivery"]
        delivery.update(attempt_count="1", outcome_state="pending")
        delivery["status_counts"].update(started="1", succeeded="0", failed="0")
        (summary,) = response["grace_work"]
        summary.update(started_attempt_count="1", transient_refusal_count="0")
        self.assertEqual(summary["work_instance_id"], first["work_instance_id"])
        validator.validate(response)

        response.update(side_effect_attempts=[], side_effect_attempts_limit="0", side_effect_attempts_truncated=True)
        validator.validate(response)
        self.assertEqual(summary["started_attempt_count"], delivery["status_counts"]["started"])
        self.assertEqual(summary["uncertain_attempt_count"], "0")
        self.assertEqual(response["uncertain_attempt_count"], "0")
        self.assertNotIn("retry_policy", summary)
        del summary["started_attempt_count"]
        self.assertFalse(validator.is_valid(response))
        for invalid in (None, 1, "01", "-1"):
            summary["started_attempt_count"] = invalid
            self.assertFalse(validator.is_valid(response))

    def _pending_retry_readback(self):
        response = deepcopy(self.retry_readback)
        retry = self.cases["retry"]
        (work,) = response["work_instances"]
        # An independent run with no rename or second attempt.
        response["item"].update(current_version="1", updated_at_utc=response["item"]["created_at_utc"])
        response["item"]["current_common"]["title"] = "Unpack the books"
        response["lifecycle"]["authored"]["item_version"] = "1"
        response["side_effect_attempts"].pop()
        response["side_effect_attempts_count"] = "1"
        (first,) = response["side_effect_attempts"]
        self.assertEqual(first["reason_code"], "notification_retryable_nonacceptance")
        work.update(
            status="eligible",
            attempt_count="1",
            updated_at_utc=first["completed_at_utc"],
            next_attempt_at_utc=retry["next_attempt_at_utc"],
            reason_code=first["reason_code"],
        )
        response["lifecycle"]["work"]["status_counts"].update(eligible="1", succeeded="0")
        delivery = response["lifecycle"]["delivery"]
        delivery.update(attempt_count="1", outcome_state="failed")
        delivery["status_counts"]["succeeded"] = "0"
        response["grace_work"] = [deepcopy(self.cases["pending_readback"])]
        return response

    def test_pending_retry_reports_stored_evidence_without_live_admission_state(self):
        response = self._pending_retry_readback()
        validator = self.validator("responses")
        (work,) = response["work_instances"]
        (summary,) = response["grace_work"]
        self.assertEqual(summary["work_instance_id"], work["work_instance_id"])
        self.assertEqual(summary["retry_policy"], "same_origin")
        self.assertEqual(work["next_attempt_at_utc"], "2030-06-15T09:05:00Z")
        self.assertEqual(summary["transient_refusal_count"], work["attempt_count"])
        validator.validate(response)
        response.update(side_effect_attempts=[], side_effect_attempts_limit="0", side_effect_attempts_truncated=True)
        validator.validate(response)
        self.assertEqual(response["notification_policies"], [])
        for policy in ("invalidated", "unknown"):
            validator.validate(response | {"grace_work": [summary | {"retry_policy": policy}]})
        legacy = {"state": "due", "reason": "admission_required", "as_of_utc": work["next_attempt_at_utc"]}
        for bad in ({"retry": legacy}, {"as_of_utc": legacy["as_of_utc"]}, {"retry_policy": "due"}, {"retry_policy": None}):
            with self.subTest(bad=bad):
                self.assertFalse(validator.is_valid(response | {"grace_work": [summary | bad]}))

    def test_retry_uses_the_current_binding_limit_without_resetting_work(self):
        # Same binding and slot throughout. Only the total start limit changes.
        response = self._pending_retry_readback()
        (work,) = response["work_instances"]
        (summary,) = response["grace_work"]
        (first,) = response["side_effect_attempts"]
        validate = self.validator("responses").validate
        due = work["next_attempt_at_utc"]
        deadline = (utc_instant(work["eligible_at_utc"])[0] + timedelta(hours=6), 0)
        before = deepcopy(response)

        def remaining(limit):
            if type(limit) is not int or limit <= 0:
                return None
            return max(0, limit - int(work["attempt_count"]))

        def permits_start(limit, sample):
            return (
                work["status"] == "eligible"
                and bool(remaining(limit))
                and utc_instant(work["next_attempt_at_utc"]) <= utc_instant(sample) <= deadline
            )

        # The first refusal left one start at commit. A provisional selection consumes nothing.
        self.assertEqual(remaining(2), 1)
        self.assertEqual(work["attempt_count"], response["side_effect_attempts_count"])
        self.assertLess(utc_instant(first["completed_at_utc"]), utc_instant(due))
        for limit, left in ((2, 1), (1, 0), (None, None), (0, None), (3, 2)):
            with self.subTest(limit=limit):
                self.assertEqual(remaining(limit), left)
                self.assertEqual(permits_start(limit, due), bool(left))
                # The worker's new limit can block a start without changing the ledger projection.
                validate(response)
                self.assertEqual(response, before)

        # Both selection and admission must pass. Raising the limit requires a fresh selection if the old one failed.
        for selection, admission, allowed in ((2, 1, False), (1, 3, False), (2, None, False), (0, 3, False), (3, 3, True)):
            self.assertEqual(permits_start(selection, due) and permits_start(admission, due), allowed)
        self.assertEqual(remaining(3), 2)
        self.assertFalse(permits_start(3, "2030-06-15T09:04:59Z"))
        self.assertFalse(permits_start(3, "2030-06-15T15:00:00.000000001Z"))
        self.assertEqual(response, before)

        # Lowering the limit before the refusal commits instead leaves terminal failure, with no pending retry to resume.
        self.assertEqual(remaining(1), 0)
        work.update(status="failed", reason_code="notification_retry_exhausted")
        del work["next_attempt_at_utc"], summary["retry_policy"]
        response["lifecycle"]["work"]["status_counts"].update(eligible="0", failed="1")
        validate(response)
        self.assertEqual(first["reason_code"], "notification_retryable_nonacceptance")
        self.assertEqual(remaining(3), 2)
        self.assertFalse(permits_start(3, due))
        self.assertNotIn("retry_policy", summary)

    def test_historical_grace_requires_v4_after_switch_to_skip(self):
        # Case 35. This is a semantic precondition on the full history, invisible in a filtered wire response.
        original = self._pending_retry_readback()
        (work,) = original["work_instances"]
        current = self.fixture("readback")["notification_policies"][0]
        current.update(
            item_version="2",
            notification_policy_id="policy_2",
            notification_schedule_id="schedule_2",
            source_notification_policy_id=work["notification_policy_id"],
            created_by_command_id="edit-to-skip",
            created_at_utc="2030-06-15T10:00:00Z",
            schedule=self.policy["schedule"],
        )
        self.assertEqual(current["late_handling"], {"kind": "skip"})
        self.assertEqual(current["notification_intent_id"], work["notification_intent_id"])
        original["item"].update(current_version="2", updated_at_utc=current["created_at_utc"])
        original["lifecycle"]["authored"]["item_version"] = "2"
        original.update(notification_policies=[current], notification_policies_limit="10", notification_policies_truncated=False)
        failure = self.fixture("frozen_read_failure")
        failure["error"]["message"] = f"Use {original['response_contract']} for this version"
        self.assertEqual(failure["error"]["code"], "unsupported_contract_version")
        self.assertEqual(failure["error"]["field"], "contract_version")
        self.assertIn("spine.schedule-show.v4", failure["error"]["message"])
        frozen_error = self.validator("responses#/$defs/failure", frozen=True)
        frozen_error.validate(failure)
        self.validator("responses").validate(failure)
        self.assertFalse(frozen_error.is_valid(failure | {"uncertain_attempt_count": "1"}))
        full = self.fixture("show")["request"]
        zero = dict.fromkeys(("notification_policies_limit", "work_instances_limit", "side_effect_attempts_limit"), "0")
        # The default v1 request omits the selector. V2 and v3 select it explicitly.
        for suffix, selector in (("", {}), ("-v2", {"contract_version": "spine.schedule-show.v2"})):
            schema = load(ROOT / f"contracts/schemas/schedule-show-request{suffix}.schema.json")
            request = {"item_id": full["item_id"], "include": []} | zero | selector
            Draft202012Validator(schema, registry=self.registry).validate(request)
        limited_v3 = {}
        for outcome in ("timeout", "exhausted", "pending"):
            with self.subTest(outcome=outcome):
                result = deepcopy(original)
                (summary,) = result["grace_work"]
                (attempt,) = result["side_effect_attempts"]
                self.assertEqual(summary["work_instance_id"], attempt["work_instance_id"])
                timeout = outcome == "timeout"
                if outcome != "pending":
                    (failed,) = result["work_instances"]
                    del failed["next_attempt_at_utc"], summary["retry_policy"]
                    if timeout:
                        attempt["reason_code"] = "notification_delivery_uncertain"
                        result["uncertain_attempt_count"] = "1"
                        summary.update(uncertain_attempt_count="1", transient_refusal_count="0")
                    failed.update(status="failed", reason_code=attempt["reason_code"] if timeout else "notification_retry_exhausted")
                    result["lifecycle"]["work"]["status_counts"].update(eligible="0", failed="1")
                else:
                    summary["retry_policy"] = "invalidated"
                    self.assertEqual(result["work_instances"][0]["next_attempt_at_utc"], self.cases["retry"]["next_attempt_at_utc"])
                policies = {k: v for k, v in result.items() if not k.startswith(("work_instances", "side_effect_attempts", "grace_work"))}
                policies["included"] = ["policies"]
                limited = result | zero | {"grace_work": []}
                for section in ("notification_policies", "work_instances", "side_effect_attempts"):
                    limited[section] = []
                    limited[section + "_truncated"] = True
                for options, view in (({}, result), ({"include": ["policies"]}, policies), (zero, limited)):
                    request = full | options
                    self.assertEqual(request["item_id"], view["item"]["item_id"])
                    self.assertEqual(request["include"], view["included"])
                    self.assertIn(view["response_contract"], failure["error"]["message"])
                    self.validator("requests#/$defs/show", frozen=True).validate(request)
                    self.validator("requests#/$defs/show").validate(request | {"contract_version": "spine.schedule-show.v4"})
                    self.validator("responses").validate(view)
                    self.assertEqual(view["uncertain_attempt_count"], str(int(timeout)))
                    # A v3 shape alone would let every projection silently drop historical evidence.
                    lossy = {k: v for k, v in view.items() if k not in ("grace_work", "uncertain_attempt_count")}
                    lossy["response_contract"] = request["contract_version"]
                    self.validator("responses", frozen=True).validate(lossy)
                    self.assertFalse(frozen_error.is_valid(lossy))
                    if view is limited:
                        limited_v3[outcome] = lossy
        # Both histories have one failed work row and attempt. Only the timeout has uncertain delivery.
        self.assertEqual(limited_v3["timeout"], limited_v3["exhausted"])

    def test_skip_with_finite_grace_remains_representable_in_v3(self):
        response = self.fixture("readback")
        (skip,) = response["notification_policies"]
        finite = self.fixture("created_mixed")["policies"][1]
        del finite["policy_key"]
        response["notification_policies"].append(
            skip
            | finite
            | {
                "contract_version": "spine.notification-schedule.contract.v1",
                "normalization_version": "spine.notification-schedule.normalization.v1",
                "target": {"anchor_role": "task_due", "application_scope": "item"},
                "schedule": self.fixture("create_mixed")["request"]["notification_plan"]["custom_additions"][1]["schedule"],
                "late_handling": {"kind": "deliver_within", "grace_seconds": "60"},
                "intent_created_by_command_id": "fixture-create:due",
            }
        )
        response["scheduled_times"] = [
            {
                "anchor_role": "task_due",
                "anchor_id": "due",
                "anchor_kind": "instant_utc",
                "created_at_utc": response["item"]["created_at_utc"],
                "utc_instant": "2030-06-15T18:41:00Z",
                "resolution_state": "resolved",
                "resolution_source": "stored_anchor",
            }
        ]
        response["notification_policies_count"] = response["lifecycle"]["authored"]["policy_count"] = "2"
        self.validator("responses#/$defs/show", frozen=True).validate(response)

    def test_swapped_failures_remain_distinguishable_with_no_attempt_details(self):
        response = deepcopy(self.retry_readback)
        validate = self.validator("responses").validate
        response["uncertain_attempt_count"] = "1"
        response.update(side_effect_attempts=[], side_effect_attempts_limit="0", side_effect_attempts_truncated=True)
        lifecycle = response["lifecycle"]
        lifecycle["delivery"].update(outcome_state="failed")
        lifecycle["delivery"]["status_counts"].update(succeeded="0", failed="2")
        lifecycle["opportunities"]["count"] = lifecycle["work"]["count"] = response["work_instances_count"] = "2"
        lifecycle["work"]["status_counts"].update(succeeded="0", failed="2")
        (first,) = response["work_instances"]
        first.update(status="failed", attempt_count="1", updated_at_utc=first["eligible_at_utc"])
        second = first | {
            "work_instance_id": "work_day_2",
            "notification_opportunity_id": "opp_day_2",
            "eligible_at_utc": "2030-06-16T09:00:00Z",
            "created_at_utc": "2030-06-16T08:30:00Z",
            "updated_at_utc": "2030-06-16T09:00:00Z",
        }
        response["work_instances"].append(second)
        summary = response["grace_work"]
        summary.append(summary[0] | {"work_instance_id": second["work_instance_id"]})
        totals = deepcopy(lifecycle["delivery"])
        for timeout_index in (0, 1):
            with self.subTest(timeout_index=timeout_index):
                for i, (work, facts) in enumerate(zip(response["work_instances"], summary, strict=True)):
                    timeout = i == timeout_index
                    work["reason_code"] = "notification_delivery_uncertain" if timeout else "notification_retry_exhausted"
                    facts.update(uncertain_attempt_count=str(int(timeout)), transient_refusal_count=str(int(not timeout)))
                validate(response)
                self.assertEqual(lifecycle["delivery"], totals)
                self.assertEqual(sum(int(row["uncertain_attempt_count"]) for row in summary), int(response["uncertain_attempt_count"]))
                uncertain = [row["work_instance_id"] for row in summary if row["uncertain_attempt_count"] == "1"]
                self.assertEqual(uncertain, [response["work_instances"][timeout_index]["work_instance_id"]])
                self.assertEqual(summary[1 - timeout_index]["transient_refusal_count"], "1")

        # Omitting attempts still reports each visible row. Work filters cannot leak hidden entries.
        for key in list(response):
            if key.startswith("side_effect_attempts"):
                del response[key]
        response["included"].remove("attempts")
        validate(response)
        is_valid = self.validator("responses").is_valid
        for count in (None, -1, "01", "-1"):
            self.assertFalse(is_valid(response | {"uncertain_attempt_count": count}))
            self.assertFalse(is_valid(response | {"grace_work": [summary[0] | {"transient_refusal_count": count}]}))
        self.assertFalse(is_valid(response | {"grace_work": [summary[0], summary[0]]}))
        response.update(work_instances=[first], work_instances_limit="1", work_instances_truncated=True, grace_work=[summary[0]])
        validate(response)
        self.assertEqual(response["uncertain_attempt_count"], "1")
        self.assertEqual(response["grace_work"][0]["uncertain_attempt_count"], "0")
        response.update(work_instances=[], work_instances_limit="0", work_instances_truncated=True)
        self.assertFalse(is_valid(response))
        response["grace_work"] = []
        validate(response)
        for key in list(response):
            if key.startswith("work_instances"):
                del response[key]
        response["included"].remove("work")
        self.assertFalse(is_valid(response))
        del response["grace_work"]
        validate(response)
