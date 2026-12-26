"""Confirmed travel changes on the private SPINE-114 layout, with no registered transport.

Only a trusted host may supply the observation, interpretation callback and
handoff proof. False means no confirmed handoff, never proof of rollback.
"""

from __future__ import annotations

import secrets
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from copy import deepcopy
from dataclasses import dataclass
from typing import Protocol

from spine.commands import trusted_agent_travel_access as access
from spine.commands.facet_runtime import install_budget
from spine.commands.people_runtime import PeopleBudget
from spine.commands.subject_timezone_admission import denied
from spine.core import trusted_agent_travel_contracts as contract
from spine.core.hashing import hash_canonical_json
from spine.core.request_values import require_utc_z
from spine.ledger import trusted_agent_travel_evidence as links
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.transactions import LedgerConnection
from spine.ledger.trusted_agent_travel_storage import verify_private_storage
from spine.services.trusted_agent_timezone_messages import Facts, MessageOwner, TravelClaim, TravelTurn, message_key

type Route = tuple[str, str, str]  # integration, conversation, approved audience
type Prepare = Callable[[Facts | None], bytes]


@dataclass(frozen=True, repr=False)
class TravelBinding:
    binding: Facts
    audience_ref: str
    mappings: tuple[Facts, ...]


@dataclass(frozen=True, repr=False)
class Handoff:
    """Positive synchronous observation of the exact handoff, never a queue acknowledgement."""

    route: Route
    response: Facts
    at: str


class TravelHost(Protocol):
    def now(self) -> str: ...

    def travel_fence(self, ledger_id: str, integration: str, conversation: str) -> AbstractContextManager[TravelBinding]:
        """Hold an independently enabled, exclusive binding, audience and mapping generation stable."""
        ...

    def handoff(self, route: Route, response: Facts) -> Handoff | None:
        """Only the model-safe response goes to this exact audience. No other transport."""
        ...


def _simple(outcome: str) -> Facts:
    return {"contract_version": contract.REPLY, "outcome": outcome}


class PrivateTravelAdapter:
    """An explicitly constructed adapter sharing scheduling's ledger-wide admission owner."""

    def __init__(self, db: LedgerConnection, host: TravelHost, owner: MessageOwner):
        if not isinstance(db, LedgerConnection) or db.in_transaction or not db.execute("PRAGMA foreign_keys").fetchone()[0]:
            raise denied()
        with db.atomic_command(write=False):
            if read_ledger_instance_id(db) != owner.ledger_id:
                raise denied()
            self.schema = verify_private_storage(db)
        self.db = db
        self.host = host
        self.owner = owner

    @contextmanager
    def fence(self, admission: Facts) -> Iterator[Route]:
        obs = admission["observation"]
        route = (obs["integration_ref"], obs["conversation_ref"], admission["audience_ref"])
        with self.host.travel_fence(self.owner.ledger_id, route[0], route[1]) as selected:
            if (
                selected.binding != admission["binding"]
                or selected.audience_ref != route[2]
                or len(selected.mappings) > 256
                or [p for p in selected.mappings if p["sender_ref"] == obs["sender_ref"]] != [admission["requester"]]
            ):
                raise denied()
            yield route

    def dispatch(self, source: TravelTurn, prepare: Prepare | None = None, *, preview_grant_id: str | None = None) -> bool:
        """Reserve the protected message before interpretation. No public dispatch, retry or fallback."""
        try:
            turn = deepcopy(source)
            contract.validate("admission", turn.admission)
        except Exception:
            try:
                self.owner.reject(source.admission["observation"], now=self.host.now)
            except Exception:
                self.owner.disable()
            return False
        try:
            with self.owner.admit_travel(turn, now=self.host.now, lookup=lambda key: links.by_message(self.db, key)) as claim:
                if self.db.in_transaction:
                    return False
                budget = PeopleBudget()
                timeout = install_budget(self.db, budget)
                try:
                    return _Operation(self, claim, budget).run(prepare, preview_grant_id)
                finally:
                    self.db.set_progress_handler(None, 0)
                    self.db.execute(f"PRAGMA busy_timeout={timeout}")
        except Exception:
            # Lost route, correlation or handoff. Never export private errors.
            return False


@dataclass(repr=False)
class _Operation:
    adapter: PrivateTravelAdapter
    claim: TravelClaim
    budget: PeopleBudget
    request: Facts | None = None
    proposed: Facts | None = None
    committed: Facts | None = None

    @property
    def db(self) -> LedgerConnection:
        return self.adapter.db

    @property
    def admission(self) -> Facts:
        return self.claim.turn.admission

    def now(self) -> str:
        self.budget.check()
        return self.adapter.owner.travel_time(self.claim, self.adapter.host.now)

    def verify_source(self, pinned: Facts | None = None) -> str:
        if (
            not self.db.execute("PRAGMA foreign_keys").fetchone()[0]
            or self.db.execute("PRAGMA main.schema_version").fetchone()[0] != self.adapter.schema
        ):
            raise denied()
        at = self.now()
        access.authorize(self.db, self.admission, at, pinned=pinned["authority"] if pinned else None)
        return at

    def run(self, prepare: Prepare | None, preview_grant_id: str | None) -> bool:
        try:
            with self.adapter.fence(self.admission), self.db.atomic_command(write=False):
                self.verify_source(self.claim.proposal)
            if prepare is not None:
                if self.claim.turn.kind in ("approve", "decline"):
                    raise denied()
                # Only explicit prior choices can be offered to the private
                # interpreter. No old authority, result, version or approval.
                request = contract.parse_choices(prepare(deepcopy(self.claim.choices)))
                if request.get("admission") != self.admission:
                    raise denied()
                self.request = request
            if self.claim.prior:
                result = _simple("replay")
            elif self.claim.proposal:
                result = self.decide(self.claim.proposal)
            else:
                if not self.request:
                    raise denied()
                with self.adapter.fence(self.admission), self.db.atomic_command(write=False):
                    self.verify_source()
                    if links.lookup(self.db, contract.command_id(self.admission)) is not None:
                        raise denied()
                    self.proposed, _, _ = access.proposal(self.db, self.request, self.now(), preview_grant_id=preview_grant_id)
                result = contract.summary(self.proposed)
        except access.TravelRefusal as exc:
            result = exc.response
        except Exception:
            result = _simple("denied")
        return self.release(result)

    def decide(self, proposal: Facts) -> Facts:
        decision = {
            "contract_version": "spine.trusted-agent-travel-decision.v1",
            "admission": self.admission,
            "command_id": proposal["command_id"],
            "proposal_sha256": hash_canonical_json(proposal),
            "summary_handed_off_at_utc": self.claim.handed_off,
            "decision": self.claim.turn.kind,
        }
        contract.check_decision(proposal, decision)
        if decision["decision"] == "decline":
            return _simple("declined")
        try:
            with self.adapter.fence(self.admission), self.db.atomic_command():
                self.verify_source(proposal)
                previous = links.lookup(self.db, proposal["command_id"])
                if previous is not None:
                    return self.winner(previous, proposal, decision)
                request = proposal["request"]
                for source in (request["admission"], self.admission):
                    if links.by_message(self.db, message_key(source["observation"])) is not None:
                        raise denied()
                _, home, delta = access.proposal(self.db, request, self.now(), pinned=proposal)
                inserted = links.persist(
                    self.db,
                    proposal,
                    decision,
                    action_timestamp_utc=self.now(),
                    receipt_ref="T-" + secrets.token_hex(16),
                    home=home,
                    delta=delta,
                )
                self.db._finalize_pending()
                if links.lookup(self.db, proposal["command_id"]) != inserted:
                    raise denied()
                # The write itself changed the selected version. Recheck the
                # exact authority, not the now-superseded selector or aggregate.
                for _ in range(2):
                    at = self.now()
                    self.disclosure(proposal, at, pinned=True)
                    if self.now() == at:
                        break
                else:
                    raise denied()
            self.committed = inserted
            return _simple("receipt")
        except sqlite3.IntegrityError:
            # A label collision, incomplete marker or unrelated command is
            # never a success. No retry of the transaction on uncertain commit.
            return self.winner(links.lookup(self.db, proposal["command_id"]), proposal, decision)

    def winner(self, link: Facts | None, proposal: Facts, decision: Facts) -> Facts:
        if not link or link["approval"] != decision or link["proposal"] != proposal:
            raise denied()
        self.claim.prior = link
        return _simple("replay")

    def disclosure(self, proposal: Facts, at: str, *, pinned: bool = False) -> None:
        access.authorize(
            self.db,
            self.admission,
            at,
            target=proposal["request"]["target_subject_id"],
            label=proposal["target_label"],
            pinned=proposal["authority"] if pinned else None,
        )

    def historical(self, link: Facts, at: str) -> Facts:
        obs = self.admission["observation"]
        if links.by_message(self.db, message_key(obs)) != link or at < link["action_timestamp_utc"]:
            raise denied()
        proposal, turn = link["proposal"], self.claim.turn
        original = proposal["request"]
        if turn.kind == "approve":
            if self.admission != link["approval"]["admission"] or (
                turn.reply_to is not None and turn.reply_to != message_key(original["admission"]["observation"])
            ):
                raise denied()
        elif turn.kind not in ("request", "answer", "amend") or self.admission != original["admission"]:
            raise denied()
        self.disclosure(proposal, at)
        if self.request is not None:
            contract.validate("request", self.request)
            if self.request != original:
                return _simple("conflict")
        return contract.receipt(link, historical=self.committed is None)

    def project(self, result: Facts) -> Facts:
        with self.db.atomic_command(write=False):
            at = self.verify_source(self.proposed if result["outcome"] == "summary" else None)
            if result["outcome"] in ("receipt", "replay"):
                link = self.committed or self.claim.prior
                if link is None:
                    raise denied()
                return self.historical(link, at)
            if self.request and result["outcome"] in ("summary", "clarify"):
                if links.lookup(self.db, contract.command_id(self.admission)) is not None:
                    raise denied()
                try:
                    proposal, _, _ = access.proposal(self.db, self.request, at, pinned=self.proposed)
                except access.TravelRefusal as exc:
                    if exc.response != result and exc.response["outcome"] == "clarify":
                        raise denied() from None
                    return exc.response
                if self.proposed is None or proposal != self.proposed:
                    raise denied()
                return contract.summary(proposal)
            return result

    def release(self, result: Facts) -> bool:
        with self.adapter.fence(self.admission) as route:
            try:
                for _ in range(2):
                    before = self.now()
                    version = self.db.execute("PRAGMA data_version").fetchone()[0]
                    reply = self.project(result)
                    contract.validate("safe-response", reply)
                    if version != self.db.execute("PRAGMA data_version").fetchone()[0]:
                        raise denied()
                    if self.now() == before:
                        break
                else:
                    raise denied()
            except Exception:
                reply = _simple("denied")
                contract.validate("safe-response", reply)
                before = self.now()
            if self.db.in_transaction:
                raise denied()
            ack = self.adapter.host.handoff(route, deepcopy(reply))
            if (
                not isinstance(ack, Handoff)
                or ack.route != route
                or ack.response != reply
                or not before <= require_utc_z("handoff", ack.at) <= self.now()
            ):
                return False
            if self.request and reply["outcome"] in ("summary", "clarify"):
                choices = {k: self.request[k] for k in ("instruction", "target_subject_id") if k in self.request}
                link: Facts = {"at": ack.at, "choices": choices}
                if reply["outcome"] == "summary":
                    link["proposal"] = self.proposed
                self.claim.next_link = link
            return True
