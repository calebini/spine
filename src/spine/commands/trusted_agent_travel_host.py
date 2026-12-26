"""Private SPINE-114 ingress. No transport registration, plugin or command-line entry.

The host must intercept one original message *before* session batching, pin
its opaque handles and supply a synchronous, exclusive TravelHost. This code
cannot establish that a given gateway supplies those guarantees. Neither the
event nor the callback is an externally selectable tool argument.
"""

import json
import sqlite3
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass

from spine.commands import trusted_agent_travel_access as access
from spine.commands.people_runtime import PeopleBudget
from spine.commands.subject_timezone_admission import denied
from spine.commands.trusted_agent_travel import PrivateTravelAdapter
from spine.core.errors import SpineValidationError
from spine.ledger.trusted_agent_travel_storage import effective_member
from spine.services.people_directory import PeopleDirectory
from spine.services.trusted_agent_timezone_messages import Facts, MessageKey, TravelTurn


@dataclass(frozen=True, slots=True, repr=False)
class TravelEvent:
    """Trusted, singular runtime observation. Never populated from a prompt.

    The host selects the travel lane, attests explicit decisions (not
    changed terms) and proves causal order even within one UTC second.
    reply_to, when supplied, refers to the original *inbound* message.
    """

    integration_ref: str
    conversation_ref: str
    audience_ref: str
    sender_ref: str
    message_ref: str
    occurred_at_utc: str
    form: str
    kind: str
    follows_handoff: bool
    reply_to: MessageKey | None = None


@dataclass(frozen=True, slots=True, repr=False)
class TravelChoices:
    """Explicit choices only. No person ID, binding, actor, decision or reply address."""

    person: str | None
    instruction: Facts
    keep_person: bool = False


def _observe(adapter: PrivateTravelAdapter, event: TravelEvent, observation: Facts) -> TravelTurn:
    if event.form != "original" or event.kind not in ("request", "answer", "amend", "approve", "decline"):
        raise denied()
    if event.follows_handoff is not (event.kind != "request"):
        raise denied()
    if event.reply_to is not None and (event.kind == "request" or event.reply_to[:2] != (event.integration_ref, event.conversation_ref)):
        raise denied()
    with adapter.host.travel_fence(adapter.owner.ledger_id, event.integration_ref, event.conversation_ref) as current:
        if current.audience_ref != event.audience_ref or len(current.mappings) > 256:
            raise denied()
        matches = [m for m in current.mappings if m["sender_ref"] == event.sender_ref]
        if len(matches) != 1:
            raise denied()
        admission = {
            "binding": deepcopy(current.binding),
            "audience_ref": current.audience_ref,
            "requester": deepcopy(matches[0]),
            "observation": observation,
        }
        return TravelTurn(admission, event.kind, event.reply_to)


def _select(adapter: PrivateTravelAdapter, admission: Facts, name: str) -> str | None:
    """Exact active group names only. A non-unique match supplies no target."""
    if not isinstance(name, str) or not 1 <= len(name) <= 256:
        raise denied()
    db, binding = adapter.db, admission["binding"]
    group = binding["owner_group_id"]
    with adapter.fence(admission), db.atomic_command(write=False):
        at = adapter.host.now()
        access.authorize(db, admission, at)
        people = PeopleDirectory(db, PeopleBudget(), observed_at_utc=at, subject=binding["agent_subject_id"])
        members, _ = people.roster({"owner_kind": "subject_group", "owner_group_id": group}, kind="person")
        matches = [
            str(row["subject_id"])
            for row in members
            if row["display_name"] == name and effective_member(db, group, row["subject_id"], "person", at)
        ]
        return matches[0] if len(matches) == 1 else None


def consume(
    adapter: PrivateTravelAdapter,
    event: TravelEvent,
    choices: Callable[[], TravelChoices] | None = None,
) -> None:
    """Terminal hook for already intercepted travel traffic. No pass-through.

    The host owns the original-event-to-callback association. Run it only
    after the shared claim and source checks, outside any DB transaction.
    Recovered deliveries can omit choices. All output goes through the
    adapter's fenced handoff; even a missing handoff may follow a commit.
    """
    observation = None
    try:
        observation = {
            "integration_ref": event.integration_ref,
            "conversation_ref": event.conversation_ref,
            "sender_ref": event.sender_ref,
            "message_ref": event.message_ref,
            "occurred_at_utc": event.occurred_at_utc,
        }
        turn = _observe(adapter, event, observation)
        if choices is not None and event.kind in ("approve", "decline"):
            raise denied()
    except Exception:
        try:
            adapter.owner.reject(observation, now=adapter.host.now)
        except Exception:
            adapter.owner.disable()
        return

    dispatch_choices(adapter, turn, choices)


def dispatch_choices(
    adapter: PrivateTravelAdapter,
    turn: TravelTurn,
    choices: Callable[[], TravelChoices] | None = None,
    *,
    preview_grant_id: str | None = None,
) -> bool:
    """Share exact-name resolution and the private writer, not transport admission."""

    def prepare(previous: Facts | None) -> bytes:
        if choices is None:
            raise denied()
        explicit = choices()
        if not isinstance(explicit, TravelChoices):
            raise denied()
        request: Facts = {
            "contract_version": "spine.trusted-agent-travel-request.v1",
            "admission": turn.admission,
            "instruction": explicit.instruction,
        }
        # The trusted host supplies the complete instruction even on an
        # amendment. Only a proven link can carry an unchanged person.
        if explicit.keep_person:
            if explicit.keep_person is not True or explicit.person is not None or not previous or "target_subject_id" not in previous:
                raise denied()
            target = previous["target_subject_id"]
        else:
            try:
                target = _select(adapter, turn.admission, explicit.person) if explicit.person is not None else None
            except (SpineValidationError, sqlite3.Error):
                # Preserve §4: an unprovable target with a supplied edit
                # selector gets the same refusal as a missing receipt.
                if explicit.instruction.get("kind") not in ("correct_period", "withdraw_period") or "selector" not in explicit.instruction:
                    raise
                target = None
        if target is not None:
            request["target_subject_id"] = target
        # Not a normalized command yet. Pass even a malformed numeric
        # selector to the adapter's privacy gate before canonicalization.
        return json.dumps(request, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")

    return adapter.dispatch(turn, prepare if choices is not None else None, preview_grant_id=preview_grant_id)
