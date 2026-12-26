"""Private travel contracts and projections; no live grants, host state or zone lookups."""

import json
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any

from jsonschema import Draft202012Validator  # type: ignore[import-untyped]
from referencing import Registry, Resource

from spine.core.canonical_json import canonical_json_bytes
from spine.core.command_facts import derived_id, receipt_id
from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json
from spine.core.subject_timezone_contracts import AGENT_PINS, _schema, formats, wire_strings

Facts = dict[str, Any]
COMMAND = "subject_timezone.travel.change"
REPLY = "spine.trusted-agent-travel-reply.v1"
MAX_BYTES = 65536
_WINDOW = timedelta(seconds=900)
_PINS = {
    "request": "fc1a534adc8d730a4278eb54cd017e8cd0266f6f73258f9db4777b6e53396ebf",
    "proposal": "eadeab0e82facc45784e5699011ff329141505cb758d5910cab9a612425823ca",
    "decision": "31756a6d8fa8b58c8fc18c471fe785145ee648581b4239a842534cfc5e050f35",
    "evidence": "ef8346bfe533c184ef25d409ffd6d81dc925555dd5e782d2aa9114c752912575",
    "safe-response": "862317b7e675694a1079b1ebaef9e76d0a8abb39881b86f6ee0e8b974f18c741",
}


@lru_cache(maxsize=1)
def _validators() -> dict[str, Draft202012Validator]:
    """Only referenced subschemas are reachable. No web runtime or network resolver."""
    docs = {name: _schema(f"trusted-agent-travel-{name}.v1.schema.json", digest=digest) for name, digest in _PINS.items()}
    dependencies = (
        _schema("people/schemas/trusted-web-types.schema.json"),
        _schema("people/schemas/schedule-create-request-v3.schema.json"),
        _schema("subject-timezone-commands.v1.schema.json"),
        _schema("trusted-agent-timezone-admission.v1.schema.json", digest=AGENT_PINS["admission"]),
    )
    registry: Registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in (*dependencies, *docs.values()))
    refs = {name: doc["$id"] for name, doc in docs.items()}
    for name in ("admission", "instruction", "receiptRef"):
        refs[name] = refs["request"] + "#/$defs/" + name
    return {name: Draft202012Validator({"$ref": ref}, registry=registry, format_checker=formats) for name, ref in refs.items()}


def _require(valid: bool) -> None:
    if not valid:
        raise SpineValidationError("invalid_request", "Invalid private travel data.")


def _unique(entries: list[tuple[str, Any]]) -> Facts:
    result = dict(entries)
    _require(len(result) == len(entries) and all(wire_strings(key) for key in result))
    return result


def _reject_number(_: str) -> None:
    raise ValueError("JSON numbers are not supported")


def parse_choices(raw: bytes) -> Facts:
    """Decode unambiguous JSON before the §4 selector gate, not a normalized request.

    Numbers are never choices. Mark them invalid without converting attacker-sized
    digits; a supplied unusable selector still precedes structural diagnostics.
    """
    _require(isinstance(raw, bytes) and len(raw) <= MAX_BYTES)
    try:
        body: Facts = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_int=lambda _: object(),
            parse_float=lambda _: object(),
            parse_constant=_reject_number,
        )
        _require(isinstance(body, dict))
    except (ValueError, RecursionError, OverflowError):
        raise SpineValidationError("invalid_request", "Invalid private travel data.") from None
    return body


def check_choices(body: Facts) -> None:
    try:
        _require(wire_strings(body) and len(canonical_json_bytes(body)) <= MAX_BYTES)
    except (SpineValidationError, RecursionError, ValueError):
        raise SpineValidationError("invalid_request", "Invalid private travel data.") from None


def parse(raw: bytes) -> Facts:
    body = parse_choices(raw)
    check_choices(body)
    return body


def decode(kind: str, raw: bytes) -> Facts:
    body = parse(raw)
    validate(kind, body)
    return body


def origin_id(ledger_id: str, key: tuple[str, str, str]) -> str:
    return "tztravel_" + hash_canonical_json(["spine.trusted-agent-travel-command.v1", ledger_id, *key])


def command_id(admission: Facts) -> str:
    obs = admission["observation"]
    return origin_id(admission["binding"]["ledger_instance_id"], (obs["integration_ref"], obs["conversation_ref"], obs["message_ref"]))


def same_scope(request1: Facts, request2: Facts) -> bool:
    """Selection compares stable audience and target, not original requester or transient generations."""
    first, second = request1["admission"], request2["admission"]
    keys = (
        "ledger_instance_id",
        "realm_id",
        "binding_id",
        "agent_subject_id",
        "owner_group_id",
        "channel",
        "integration_ref",
        "conversation_ref",
        "reply_audience",
    )
    return (
        request1["target_subject_id"] == request2["target_subject_id"]
        and first["audience_ref"] == second["audience_ref"]
        and all(first["binding"][key] == second["binding"][key] for key in keys)
    )


def period_id(command_id: str) -> str:
    return "trip_" + hash_canonical_json(["spine.trusted-agent-travel-period.v1", command_id])


def semantic_facts(request: Facts) -> Facts:
    return {
        "contract_version": request["contract_version"],
        "actor_subject_id": request["admission"]["binding"]["agent_subject_id"],
        "subject_id": request["target_subject_id"],
        "instruction_sha256": hash_canonical_json(request["instruction"]),
    }


def _admission(admission: Facts) -> None:
    binding, requester, obs = admission["binding"], admission["requester"], admission["observation"]
    _require(
        obs["sender_ref"] == requester["sender_ref"]
        and obs["integration_ref"] == binding["integration_ref"]
        and obs["conversation_ref"] == binding["conversation_ref"]
        and requester["subject_id"] != binding["agent_subject_id"]
    )


def _request(request: Facts) -> None:
    _admission(request["admission"])
    _require(request["target_subject_id"] != request["admission"]["binding"]["agent_subject_id"])


def _input_boundary(boundary: Facts) -> Facts:
    """Recover the submitted endpoint without reinterpreting a historical wall time."""
    if boundary.get("kind") == "utc":
        return dict(boundary)
    return {"kind": "zoned_local", **{k: boundary[k] for k in ("local_date", "local_time", "timezone", "timezone_database_version")}}


def _instant(boundary: Facts) -> datetime:
    if boundary.get("kind") == "utc":
        return datetime.fromisoformat(boundary["instant"])
    utc = datetime.fromisoformat(boundary["utc_instant"])
    wall = datetime.fromisoformat(boundary["local_date"] + "T" + boundary["local_time"])
    offset = int(boundary["offset_seconds"])
    _require(abs(offset) < 86400 and utc.replace(tzinfo=None) + timedelta(seconds=offset) == wall)
    return utc


def _proposal(proposal: Facts) -> None:
    request, auth, interval = proposal["request"], proposal["authority"], proposal["interval"]
    _request(request)
    _require(proposal["command_id"] == command_id(request["admission"]))
    agent, target = auth["agent_membership"], auth["target_membership"]
    _require(agent["membership_id"] != target["membership_id"])
    _require(all(int(n) < 2**63 for n in (proposal["expected_revision"], auth["access_epoch"], agent["revision"], target["revision"])))
    instruction = request["instruction"]
    if instruction["kind"] == "add_period":
        _require(proposal["period_id"] == period_id(proposal["command_id"]))
    else:
        _require(int(proposal["selected_period_revision"]) <= int(proposal["expected_revision"]))
    _require(_instant(interval["start"]) < _instant(interval["end"]))
    if "period" in instruction:
        period = instruction["period"]
        _require(period["timezone"] == interval["timezone"])
        for side in ("start", "end"):
            _require(_input_boundary(interval[side]) == period[side])


def _decision(decision: Facts) -> None:
    _admission(decision["admission"])
    answer = decision["admission"]["observation"]["occurred_at_utc"]
    elapsed = datetime.fromisoformat(answer) - datetime.fromisoformat(decision["summary_handed_off_at_utc"])
    _require(timedelta(0) <= elapsed < _WINDOW)


def _correlate(proposal: Facts, decision: Facts) -> None:
    original = proposal["request"]["admission"]
    source, answer = original["observation"], decision["admission"]["observation"]
    _require(
        decision["admission"] == {**original, "observation": answer}
        and source["message_ref"] != answer["message_ref"]
        and decision["command_id"] == proposal["command_id"]
        and decision["proposal_sha256"] == hash_canonical_json(proposal)
        and source["occurred_at_utc"] <= decision["summary_handed_off_at_utc"]
        and datetime.fromisoformat(answer["occurred_at_utc"]) - datetime.fromisoformat(source["occurred_at_utc"]) < _WINDOW
    )


def check_decision(proposal: Facts, decision: Facts) -> None:
    """Also check the joins not expressible by either standalone schema."""
    validate("proposal", proposal)
    validate("decision", decision)
    _correlate(proposal, decision)


def _evidence(link: Facts) -> None:
    proposal, decision = link["proposal"], link["approval"]
    _proposal(proposal)
    _decision(decision)
    _correlate(proposal, decision)
    request, cid = proposal["request"], proposal["command_id"]
    facts = semantic_facts(request)
    start = request["admission"]["observation"]["occurred_at_utc"]
    action = link["action_timestamp_utc"]
    after = int(proposal["expected_revision"]) + int(link["changed"])
    _require(
        link["actor_subject_id"] == link["executor_subject_id"] == facts["actor_subject_id"]
        and link["command_receipt_id"] == receipt_id(COMMAND, cid)
        and link["audit_id"] == derived_id(COMMAND, cid, "audit", "/audit")
        and link["semantic_facts_hash"] == hash_canonical_json(facts)
        and decision["admission"]["observation"]["occurred_at_utc"] <= action
        and datetime.fromisoformat(action) - datetime.fromisoformat(start) < _WINDOW
        and after < 2**63
        and link["revision"] == str(after)
        and link["period_revision"] == (link["revision"] if link["changed"] else proposal["selected_period_revision"])
        and link["receipt_ref"] != request["instruction"].get("selector")
    )


def validate(kind: str, body: object) -> None:
    """Check closed shapes and immutable relationships, not current authority or ledger joins."""
    validators = _validators()
    try:
        _require(len(canonical_json_bytes(body)) <= MAX_BYTES and wire_strings(body) and validators[kind].is_valid(body))
        if isinstance(body, dict):
            check = {"admission": _admission, "request": _request, "proposal": _proposal, "decision": _decision, "evidence": _evidence}.get(
                kind
            )
            if check:
                check(body)
    except (SpineValidationError, ValueError, TypeError, KeyError, RecursionError, OverflowError):
        raise SpineValidationError("invalid_request", "Invalid private travel data.") from None


def _change(proposal: Facts) -> Facts:
    instruction = proposal["request"]["instruction"]
    interval = proposal["interval"]
    result = {"kind": instruction["kind"], "person": proposal["target_label"], "timezone": interval["timezone"]}
    if "selector" in instruction:
        result["selector"] = instruction["selector"]
    for side, field in (("start", "start_inclusive"), ("end", "end_exclusive")):
        boundary = _input_boundary(interval[side])
        boundary.pop("timezone_database_version", None)
        result[field] = boundary
    return result


def summary(proposal: Facts) -> Facts:
    validate("proposal", proposal)
    result = {"contract_version": REPLY, "outcome": "summary", "change": _change(proposal), "choices": ["approve", "decline"]}
    validate("safe-response", result)
    return result


def receipt(evidence: Facts, *, historical: bool) -> Facts:
    validate("evidence", evidence)
    result = {
        "contract_version": REPLY,
        "outcome": "historical_receipt" if historical else "receipt",
        "change": _change(evidence["proposal"]),
        "receipt_ref": evidence["receipt_ref"],
        "result": "changed" if evidence["changed"] else "unchanged",
    }
    validate("safe-response", result)
    return result
