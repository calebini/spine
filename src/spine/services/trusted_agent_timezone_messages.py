"""Serialized, private message correlation for the trusted-agent timezone adapter.

The host must own the ledger's ingress exclusively (also across processes), supply
stable observations, and fence prior callbacks on takeover. This module adds a
process-local ownership check. No pending state or failed observation goes to SQL.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta
from threading import Lock, RLock
from typing import Any
from weakref import WeakValueDictionary

from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json
from spine.core.request_values import require_utc_z

type Facts = dict[str, Any]
type MessageKey = tuple[str, str, str]
type Lookup = Callable[[MessageKey], Facts | None]
type Clock = str | Callable[[], str]
_LIMIT = 256
_WINDOW = timedelta(seconds=900)
_owners: WeakValueDictionary[str, MessageOwner] = WeakValueDictionary()
_ownership = Lock()


def _denied() -> SpineValidationError:
    return SpineValidationError("access_denied", "Message admission denied.")


def _utc(value: str) -> datetime:
    try:
        return datetime.fromisoformat(require_utc_z("time", value))
    except (ValueError, SpineValidationError):
        raise _denied() from None


def message_key(observation: Facts) -> MessageKey:
    return observation["integration_ref"], observation["conversation_ref"], observation["message_ref"]


def command_id(ledger_id: str, observation: Facts) -> str:
    """Derive only from an already claimed origin; a different sender cannot mint another ID."""
    preimage = ["spine.trusted-agent-timezone-command.v1", ledger_id, *message_key(observation)]
    return "tzchat_" + hash_canonical_json(preimage)


@dataclass(slots=True, repr=False)
class _Slot:
    source: datetime
    initiator: Facts
    confirmation: Facts | None
    pending: Facts | None = None
    question: Facts | None = None
    travel: bool = False


@dataclass(frozen=True, slots=True, repr=False)
class TravelTurn:
    """Protected host observation, not a model argument. No inferred approvals.

    The host attests an original instruction, linked answer/amendment or
    explicit decision. Quotes, forwards, edits and uncertain associations
    are rejected at ingress. An explicit link identifies the original
    inbound message, not a command ID or a receipt label.
    """

    admission: Facts
    kind: str = "request"
    reply_to: MessageKey | None = None


@dataclass(slots=True, repr=False)
class TravelClaim:
    turn: TravelTurn
    generation: int
    prior: Facts | None = None
    choices: Facts | None = None
    proposal: Facts | None = None
    handed_off: str | None = None
    next_link: Facts | None = None

    def origin(self) -> Facts:
        origin: Facts
        if self.prior:
            origin = self.prior["proposal"]["request"]["admission"]["observation"]
        elif self.proposal:
            origin = self.proposal["request"]["admission"]["observation"]
        else:
            origin = self.turn.admission["observation"]
        return origin


class MessageClaim:
    """Valid only inside one admission. Only a released preview/question may remain pending."""

    def __init__(
        self,
        owner: MessageOwner,
        initiator: Facts,
        confirmation: Facts | None,
        *,
        prior: Facts | None = None,
        pending: Facts | None = None,
        question: Facts | None = None,
    ):
        self._owner = owner
        self._generation = owner._generation
        self._current = (initiator, confirmation)
        self._snapshot = deepcopy(self._current)
        self.command_id = command_id(owner.ledger_id, initiator["origin"])
        self.prior = deepcopy(prior)
        self._pending = deepcopy(pending)
        self.question = deepcopy(question)
        self._next_preview: Facts | None = None
        self._next_question: Facts | None = None
        self._closed = False

    @property
    def pending(self) -> Facts | None:
        return deepcopy(self._pending)

    def _active(self) -> None:
        if self._closed or self._generation != self._owner._generation or self._current != self._snapshot:
            raise _denied()

    def check(self, now: Clock) -> None:
        """Repeat immediately before commit and each release, in addition to fresh authority checks."""
        self._active()
        observed = self._owner._clock(now)
        origin = _utc(self._snapshot[0]["origin"]["occurred_at_utc"])
        if observed - origin >= _WINDOW or origin > observed:
            raise _denied()

    def remember(self, preview: Facts) -> None:
        self._active()
        initiator, confirmation = self._snapshot
        if confirmation is not None or self.prior is not None or initiator["instruction"] != "preview_only":
            raise _denied()
        if self._next_question is not None or self._next_preview is not None:
            raise _denied()
        if self._pending is not None and preview != self._pending:
            raise _denied()
        self._next_preview = deepcopy(preview)

    def ask(self, proposal: Facts) -> None:
        self._active()
        if self.prior is not None or self._pending is not None or self._snapshot[1] is not None:
            raise _denied()
        if self._next_preview is not None or self._next_question is not None:
            raise _denied()
        self._next_question = deepcopy(proposal)

    def invalidate(self) -> None:
        self._next_preview = self._next_question = None
        self._closed = True


class MessageOwner:
    """One per ledger. The owner lock covers claim, callback, commit and release.

    `recovered_through` is a host-proven inclusive UTC upper bound for the old
    watermark AND every possibly lost observation (even future-dated rejects).
    On first boot it covers all pre-ownership traffic. A clock sample or an
    empty cache is not proof; without this bound never construct/recover an
    owner. On restart a committed message can still be identified by lookup.
    """

    def __init__(self, ledger_id: str, *, now: Clock, recovered_through: str):
        self.ledger_id = ledger_id
        self._lock = RLock()
        self._slots: dict[MessageKey, _Slot] = {}
        self._generation = 0
        self._enabled = False
        self._busy = False
        self._last = self._floor = _utc(recovered_through)
        self.recover(now=now, recovered_through=recovered_through)

    @property
    def watermark(self) -> str:
        with self._lock:
            return self._floor.isoformat().replace("+00:00", "Z")

    def disable(self) -> None:
        with self._lock:
            self._generation += 1
            self._enabled = False
            self._floor = max(self._floor, self._last)
            self._slots.clear()
            with _ownership:
                if _owners.get(self.ledger_id) is self:
                    del _owners[self.ledger_id]

    def recover(self, *, now: Clock, recovered_through: str) -> None:
        with self._lock:
            self.disable()
            self._last = _utc(now() if callable(now) else now)
            self._floor = max(self._floor, self._last, _utc(recovered_through))
            with _ownership:
                if self.ledger_id in _owners:
                    raise _denied()
                _owners[self.ledger_id] = self
                self._enabled = True

    def _clock(self, now: Clock) -> datetime:
        if not self._enabled:
            raise _denied()
        try:
            at = _utc(now() if callable(now) else now)
        except Exception:
            self.disable()
            raise _denied() from None
        if at < self._last:
            self.disable()
            raise _denied()
        self._last = at
        return at

    def reject(self, observation: Facts | None, *, now: Clock, upper_bound: str | None = None) -> None:
        """Fence any rejection outside admit(). Pass None if the source clock is untrustworthy."""
        with self._lock:
            at = self._clock(now)
            self._fence(observation, at, upper_bound)

    def _fence(self, observation: Facts | None, at: datetime, upper_bound: str | None = None) -> None:
        try:
            source = _utc(observation["occurred_at_utc"]) if observation else _utc(upper_bound or "")
            if upper_bound is not None:
                source = max(source, _utc(upper_bound))
        except (TypeError, KeyError, SpineValidationError):
            self.disable()
            raise _denied() from None
        self._floor = max(self._floor, at, source)

    def _reserve(self, key: MessageKey, slot: _Slot) -> None:
        if slot.source <= self._floor or len(self._slots) >= _LIMIT:
            raise _denied()
        self._slots[key] = slot

    def _question(self, clarifies: str, current: _Slot) -> Facts:
        # The map is ledger-wide and capped at 256 entries. Never select by session or recency.
        matches = [
            s
            for s in self._slots.values()
            if not s.travel
            and (s.question is not None or s.pending is not None)
            and command_id(self.ledger_id, s.initiator["origin"]) == clarifies
        ]
        if len(matches) != 1:
            raise _denied()
        previous = matches[0]
        if previous.source > current.source or any(previous.initiator[k] != current.initiator[k] for k in ("requester", "binding")):
            raise _denied()
        if previous.pending is not None:
            # A change linked to a completed preview (including a target switch)
            # invalidates it. Only an unresolved question can supply choices.
            previous.pending = None
            raise _denied()
        proposal, previous.question = previous.question, None
        assert proposal is not None
        return proposal

    def _claim(
        self,
        initiator: Facts,
        confirmation: Facts | None,
        at: datetime,
        lookup: Lookup,
        clarifies: str | None,
    ) -> MessageClaim:
        origin = initiator["origin"]
        incoming = origin if confirmation is None else confirmation["observation"]
        key, original = message_key(incoming), message_key(origin)
        when, first = _utc(incoming["occurred_at_utc"]), _utc(origin["occurred_at_utc"])
        binding, person = initiator["binding"], initiator["requester"]
        if (
            binding["ledger_instance_id"] != self.ledger_id
            or original[:2] != (binding["integration_ref"], binding["conversation_ref"])
            or key[:2] != original[:2]
            or origin["sender_ref"] != person["sender_ref"]
            or incoming["sender_ref"] != person["sender_ref"]
            or not first <= when <= at
            or at - first >= _WINDOW
        ):
            raise _denied()
        if confirmation is not None and (
            clarifies is not None
            or key == original
            or initiator["instruction"] != "preview_only"
            or confirmation["requester"] != person
            or confirmation["binding_id"] != binding["binding_id"]
            or confirmation["binding_generation"] != binding["generation"]
            or confirmation["confirms_command_id"] != command_id(self.ledger_id, origin)
        ):
            raise _denied()

        slot = self._slots.get(key)
        prior = lookup(key)
        if slot is not None and (slot.travel or slot.initiator != initiator or slot.confirmation != confirmation):
            raise _denied()
        if prior is not None:
            if prior["initiator"] != initiator or prior["command_id"] != command_id(self.ledger_id, origin):
                raise _denied()
            if confirmation is not None and prior["confirmation"] != confirmation:
                raise _denied()
            return MessageClaim(self, initiator, confirmation, prior=prior)

        if slot is None:
            slot = _Slot(when, deepcopy(initiator), deepcopy(confirmation))
            self._reserve(key, slot)
            if confirmation is None:
                question = self._question(clarifies, slot) if clarifies is not None else None
                return MessageClaim(self, initiator, None, question=question)
            if lookup(original) is not None:
                raise _denied()
            pending = self._slots.get(original)
            if pending is None or pending.travel or pending.initiator != initiator or pending.confirmation is not None:
                raise _denied()
            slot = pending
        elif confirmation is not None:
            raise _denied()

        if slot.pending is None:
            raise _denied()
        preview, slot.pending = slot.pending, None
        return MessageClaim(self, initiator, confirmation, pending=preview)

    @contextmanager
    def _exclusive(self, observation: Facts | None, now: Clock) -> Iterator[datetime]:
        """One lock, capacity, expiry and rejection fence across both private operations."""
        with self._lock:
            at = self._clock(now)
            if self._busy:
                self._fence(observation, at)
                raise _denied()
            self._busy = True
            try:
                self._slots = {key: slot for key, slot in self._slots.items() if at - slot.source < _WINDOW}
                yield at
            except Exception:
                try:
                    marked = observation is not None and message_key(observation) in self._slots
                except (KeyError, TypeError):
                    marked = False
                if not marked:
                    self._fence(observation, at)
                raise
            finally:
                self._busy = False

    @contextmanager
    def admit(
        self,
        initiator: Facts,
        confirmation: Facts | None = None,
        *,
        now: Clock,
        lookup: Lookup,
        clarifies: str | None = None,
    ) -> Iterator[MessageClaim]:
        """Inputs are schema-validated host snapshots. The lookup must verify durable attribution."""
        snapshot = deepcopy((initiator, confirmation))
        observation = snapshot[0].get("origin") if snapshot[1] is None else snapshot[1].get("observation")
        with self._exclusive(observation, now) as at:
            generation = self._generation
            try:
                claim = self._claim(initiator, confirmation, at, lookup, clarifies)
                if generation != self._generation or (initiator, confirmation) != snapshot:
                    raise _denied()
            except Exception:
                raise _denied() from None
            try:
                yield claim
                if not claim._closed and claim.prior is None and confirmation is None:
                    claim._active()
                    source = self._slots[message_key(initiator["origin"])]
                    source.pending, source.question = claim._next_preview, claim._next_question
            finally:
                claim.invalidate()

    def _consume_link(self, turn: TravelTurn, at: datetime) -> Facts:
        """Only this exact sender in this exact audience can consume a handed-off link."""
        incoming = turn.admission
        decision = turn.kind in ("approve", "decline")
        route = message_key(incoming["observation"])[:2]
        candidates = []
        for key, slot in self._slots.items():
            if turn.reply_to is not None and key != turn.reply_to:
                continue
            if key[:2] != route or slot.initiator["requester"]["sender_ref"] != incoming["requester"]["sender_ref"]:
                continue
            # Count ambiguity before filtering by capability or binding.
            # A bare yes must not select travel over a scheduling preview.
            if slot.pending is not None or (not decision and slot.question is not None):
                candidates.append(slot)
        if len(candidates) != 1:
            raise _denied()
        previous = candidates[0]
        if not previous.travel or any(previous.initiator[k] != incoming[k] for k in ("requester", "binding", "audience_ref")):
            raise _denied()
        link = previous.question if turn.kind == "answer" else previous.pending
        if link is None or not previous.source <= _utc(link["at"]) <= at:
            raise _denied()
        previous.pending = previous.question = None
        return link

    @contextmanager
    def admit_travel(self, source: TravelTurn, *, now: Clock, lookup: Lookup) -> Iterator[TravelClaim]:
        """Claim before interpretation. Only the exact handoff can publish a single-use link."""
        turn = deepcopy(source)
        admission = turn.admission
        observation = admission["observation"]
        with self._exclusive(observation, now) as at:
            generation = self._generation
            key, when = message_key(observation), _utc(observation["occurred_at_utc"])
            if admission["binding"]["ledger_instance_id"] != self.ledger_id or when > at or at - when >= _WINDOW:
                raise _denied()
            prior = lookup(key)
            if prior is not None:
                # The adapter verifies the recorded message role and the original approval before release.
                claim = TravelClaim(turn, generation, prior=prior)
            else:
                if key in self._slots:
                    raise _denied()
                self._reserve(key, _Slot(when, admission, None, travel=True))
                claim = TravelClaim(turn, generation)
                if turn.kind == "request":
                    if turn.reply_to is not None:
                        raise _denied()
                elif turn.kind in ("approve", "decline", "answer", "amend"):
                    link = self._consume_link(turn, when)
                    if turn.kind in ("approve", "decline"):
                        claim.proposal, claim.handed_off = link["proposal"], link["at"]
                    else:
                        claim.choices = link["choices"]
                else:
                    raise _denied()
            if self._generation != generation:
                raise _denied()
            yield claim
            if self._generation != generation:
                raise _denied()
            if claim.next_link is not None:
                if prior or claim.proposal or turn.kind not in ("request", "answer", "amend"):
                    raise _denied()
                if "proposal" in claim.next_link:
                    self._slots[key].pending = deepcopy(claim.next_link)
                else:
                    self._slots[key].question = deepcopy(claim.next_link)

    def travel_time(self, claim: TravelClaim, now: Clock) -> str:
        """Check the original proposal deadline, not just the incoming reply."""
        observed = self._clock(now)
        first = _utc(claim.origin()["occurred_at_utc"])
        current = _utc(claim.turn.admission["observation"]["occurred_at_utc"])
        if self._generation != claim.generation or not first <= current <= observed or observed - first >= _WINDOW:
            raise _denied()
        return observed.isoformat().replace("+00:00", "Z")
