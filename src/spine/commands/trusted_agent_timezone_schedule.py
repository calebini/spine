"""One private v6 operation. Admission, ledger transactions and audience release are distinct gates."""

from __future__ import annotations

import hmac
import sqlite3
from dataclasses import dataclass

from spine.commands import core, people_candidate
from spine.commands import subject_timezone_schedule as schedule
from spine.commands import trusted_agent_timezone_access as access
from spine.commands import trusted_agent_timezone_package as package
from spine.commands.context import CommandContext
from spine.commands.people_runtime import PeopleBudget
from spine.commands.subject_timezone_admission import denied
from spine.commands.subject_timezone_keys import preview_guard
from spine.commands.subject_timezone_package import validate
from spine.commands.trusted_agent_timezone_host import Binding, Facts, PrivateHost, Turn, fence
from spine.core.canonical_json import canonical_json_bytes
from spine.core.errors import SpineValidationError
from spine.ledger import subject_timezone_resolutions as evidence
from spine.ledger import trusted_agent_timezone_evidence as links
from spine.ledger.transactions import LedgerConnection
from spine.services.subject_timezone_resolution import Resolution, resolve_basis
from spine.services.trusted_agent_timezone_messages import MessageClaim

_QUESTIONS = {"date_required", "time_unresolved"}
_RESPONSE = "spine.trusted-agent-timezone-response.v1"


def projection(outcome: str, item_type: str | None = None, wall: Facts | None = None) -> Facts:
    value: Facts = {"response_contract": _RESPONSE, "ok": wall is not None, "outcome": outcome}
    if wall is not None:
        value.update(
            item_type=item_type, time_basis="requested_subject_local", local_date=wall["local_date"], local_time=wall["local_time"]
        )
    package.validate("safe-response", value)
    return value


def _clarified(question: Facts, request: Facts) -> None:
    old = question["request"]
    previous, current = old["scheduled_time"]["expression"], request["scheduled_time"]["expression"]
    if current["kind"] != "date" or (question["reason"] == "date_required" and previous["local_time"] != current["local_time"]):
        raise denied()
    allowed = {
        **old,
        "command_id": request["command_id"],
        "created_at_utc": request["created_at_utc"],
        "scheduled_time": {**old["scheduled_time"], "expression": current},
    }
    if allowed != request:
        raise denied()


def proposal(turn: Turn, claim: MessageClaim, raw: bytes) -> tuple[Facts, str | None]:
    body = package.decode(raw)
    if body["initiator"] != turn.initiator or body["confirmation"] != turn.confirmation:
        raise denied()
    preview = body["command"] == "subject_timezone.resolve"
    validate("resolveRequest" if preview else "createRequest", body["request"])
    data = body["request"]["proposed_create"] if preview else body["request"]
    request = people_candidate.normalize_request("schedule.create", data, subject_local=True)
    guard = request.pop("preview_guard", None)
    initiator = turn.initiator
    origin = initiator["origin"]["occurred_at_utc"]
    expression = request["scheduled_time"]["expression"]
    if (
        request["actor_subject_id"] != initiator["binding"]["agent_subject_id"]
        or request["command_id"] != claim.command_id
        or request["created_at_utc"] != origin
        or (expression["kind"] == "relative_day" and expression["reference_utc"] != origin)
    ):
        raise denied()
    if claim.question is not None:
        _clarified(claim.question, request)
    if claim.pending is not None and claim.pending["request"] != request:
        raise denied()
    return request, guard


@dataclass(repr=False)
class Operation:
    db: LedgerConnection
    host: PrivateHost
    turn: Turn
    claim: MessageClaim
    budget: PeopleBudget

    def now(self) -> str:
        self.budget.check()
        at = self.host.now()
        self.claim.check(at)
        return at

    def prior(self) -> Facts | None:
        link = links.lookup(self.db, self.claim.command_id)
        if link is not None:
            package.validate("attribution", link)
            if link["initiator"] != self.turn.initiator or (
                self.turn.confirmation != link["confirmation"] and not (self.turn.confirmation is None and self.claim.prior == link)
            ):
                raise denied()
        if self.claim.prior is not None and self.claim.prior != link:
            raise denied()
        return link

    def guard(self, request: Facts, answer: Resolution) -> str:
        return preview_guard(
            self.host.keys(),
            ledger_id=self.turn.initiator["binding"]["ledger_instance_id"],
            initiator=self.turn.initiator,
            intent=schedule._intent(request),
            resolution=answer,
        )

    def authorize(self, selection: Binding, request: Facts) -> access.AgentPermissions:
        permission = access.authorize(self.db, self.turn.initiator, request, self.budget, self.now(), defaults=selection.defaults)
        selection.check_route(permission.delivery_target)
        return permission

    def preview(self, selection: Binding, request: Facts) -> Facts:
        self.authorize(selection, request)
        try:
            answer = resolve_basis(self.db, request["scheduled_time"])
        except SpineValidationError as exc:
            if exc.code in _QUESTIONS:
                return {"reason": exc.code}
            raise
        response = {
            "ok": True,
            "command": "subject_timezone.resolve",
            "response_contract": "spine.subject-timezones.v1",
            "resolved": answer.resolved,
            "preview_guard": self.guard(request, answer),
        }
        validate("resolveResponse", response)
        return response

    def _checked_answer(self, request: Facts, guard: str) -> Resolution:
        try:
            answer = resolve_basis(self.db, request["scheduled_time"])
        except SpineValidationError as exc:
            if exc.code in _QUESTIONS:
                raise schedule._stale() from None
            raise
        if not hmac.compare_digest(self.guard(request, answer), guard):
            raise schedule._stale()
        return answer

    def _insert(self, selection: Binding, request: Facts, guard: str) -> None:
        db, turn = self.db, self.turn
        permission = self.authorize(selection, request)
        answer = self._checked_answer(request, guard)
        context = CommandContext(
            ledger=db,
            subject_timezone_admission=package.PRIVATE_WRITER,
            delivery_target_defaults=selection.defaults,
        )
        rendering = access.agent_rendering(db, request, permission, self.budget, permission.owner_scope)
        result, receipt = schedule.persist_schedule(
            db,
            context,
            request,
            answer,
            self.now(),
            self.budget,
            rendering,
            acting_subject=permission.subject,
            owner_scope=permission.owner_scope,
        )
        validate("createResponse", result)
        if len(canonical_json_bytes(result)) > 4194304:
            raise denied()
        evidence.persist(db, receipt, answer, agent=True)
        links.persist(db, receipt, turn.initiator, turn.confirmation)
        db._finalize_pending()
        if self.prior() is None:
            raise denied()
        schedule._verify(db, receipt)
        self._checked_answer(request, guard)
        # A writer lock excludes concurrent ledger changes, not clock-based expiry.
        # Refresh once across a second boundary; never loop on an unstable clock.
        for _ in range(2):
            at = self.now()
            fresh = access.recheck(
                db,
                turn.initiator,
                request,
                permission,
                self.budget,
                at,
                result,
                defaults=selection.defaults,
            )
            selection.check_route(fresh.delivery_target)
            if self.now() == at:
                return
        raise denied()

    def commit(self, request: Facts, guard: str) -> str:
        # Even immediate instructions cross the exact private create boundary.
        package.validate(
            "dispatch",
            {
                "contract_version": "spine.trusted-agent-timezone-dispatch.v1",
                "initiator": self.turn.initiator,
                "confirmation": self.turn.confirmation,
                "command": "schedule.create",
                "request": {**request, "preview_guard": guard},
            },
        )
        try:
            with fence(self.host, self.turn) as selection, self.db.atomic_command():
                if self.prior() is not None:
                    return "replayed"
                self._insert(selection, request, guard)
        except sqlite3.IntegrityError:
            # Never rerun a failed write. A durable winner is still subject to full disclosure.
            if self.prior() is None:
                raise
            return "replayed"
        return "created"

    def historical(self, selection: Binding, request: Facts | None, outcome: str) -> Facts:
        receipt = people_candidate._stored_receipt(self.db, self.claim.command_id)
        if receipt is None:
            raise denied()
        permission = access.authorize_replay(self.db, self.turn.initiator, receipt, self.budget, self.now())
        selection.check_route(permission.delivery_target)
        schedule._verify(self.db, receipt)
        if request is not None and receipt["semantic_facts"] != schedule._intent(request):
            return projection("conflict")
        original = core._schedule_create_response(receipt, response_effect="schedule_create_replay")
        validate("createResponse", original)
        return projection(outcome, original["item_type"], original["scheduled_time"])

    def perform(self, request: Facts, supplied: str | None) -> tuple[str, Facts | None]:
        with fence(self.host, self.turn) as selection, self.db.atomic_command(write=False):
            if self.prior() is not None:
                return "replayed", None
            pending = self.claim.pending
            preview = pending["response"] if pending is not None else self.preview(selection, request)
        if "reason" in preview:
            return ("stale_preview" if supplied else preview["reason"]), preview
        guard = preview["preview_guard"]
        if supplied is not None and not hmac.compare_digest(guard, supplied):
            return "stale_preview", preview
        if self.turn.initiator["instruction"] == "preview_only" and self.turn.confirmation is None:
            return "preview", preview
        if self.turn.confirmation is not None and self.claim.pending is None:
            raise denied()
        try:
            return self.commit(request, guard), None
        except SpineValidationError as exc:
            if exc.code == "stale_preview":
                return "stale_preview", preview
            raise

    def release(self, selection: Binding, request: Facts | None, outcome: str, preview: Facts | None) -> Facts:
        """Check disclosure once more. Caller holds the host fence until actual handoff."""
        for _ in range(2):
            before = self.now()
            version = self.db.execute("PRAGMA data_version").fetchone()[0]
            reply = self._project(selection, request, outcome, preview)
            if version != self.db.execute("PRAGMA data_version").fetchone()[0]:
                raise denied()
            if self.now() == before:
                if reply["outcome"] == "preview":
                    self.claim.remember({"request": request, "response": preview})
                elif reply["outcome"] in _QUESTIONS:
                    self.claim.ask({"request": request, "reason": reply["outcome"]})
                return reply
        raise denied()

    def _project(self, selection: Binding, request: Facts | None, outcome: str, preview: Facts | None) -> Facts:
        with self.db.atomic_command(write=False):
            if self.prior() is not None:
                return self.historical(selection, request, "created" if outcome == "created" else "replayed")
            if request is None or preview is None:
                raise denied()
            if outcome == "stale_preview":
                self.authorize(selection, request)
                return projection("stale_preview")
            fresh = self.preview(selection, request)
            if "reason" in preview:
                if preview != fresh:
                    raise denied()
                return projection(outcome)
            if not hmac.compare_digest(fresh.get("preview_guard", ""), preview["preview_guard"]):
                return projection("stale_preview")
            return projection("preview", request["item"]["item_type"], fresh["resolved"])
