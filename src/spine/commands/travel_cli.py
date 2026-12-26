"""Private trusted-Anchor travel CLI, not an authenticated WhatsApp gateway.

Only Anchor observes the sender, summary delivery and explicit reply. Never
use the caller's JSON as a grant, an operator identity or a frozen proposal.
"""

import hmac
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import date, timedelta
from pathlib import Path

from spine.commands.subject_timezone_admission import denied
from spine.commands.travel_cli_session import Session, locked_session
from spine.commands.trusted_agent_travel import Handoff, PrivateTravelAdapter, Route, TravelBinding
from spine.commands.trusted_agent_travel_host import TravelChoices, dispatch_choices
from spine.core import trusted_agent_travel_contracts as contract
from spine.core.errors import SpineValidationError
from spine.core.request_values import require_utc_z
from spine.core.subject_timezone_contracts import wire_strings
from spine.ledger import trusted_agent_travel_evidence as links
from spine.ledger.transactions import LedgerConnection
from spine.services.trusted_agent_timezone_messages import Facts, MessageKey, MessageOwner, TravelTurn, message_key
from spine.timezones import capture_zone

VERSION = "spine.travel-cli.v1"
_COMMON = {"contract_version", "conversation_ref", "sender_ref", "message_ref", "occurred_at_utc"}
_DECISION = _COMMON | {"original", "confirmation_token", "summary_handed_off_at_utc", "decision"}
_RANGE = {"person", "timezone", "start_date", "end_date_inclusive"}


def _choices(body: Facts) -> TravelChoices:
    if "instruction" in body:
        return TravelChoices(body["person"], body["instruction"])
    zone = body["timezone"]
    start, last = (date.fromisoformat(body[key]) for key in ("start_date", "end_date_inclusive"))
    if start.isoformat() != body["start_date"] or last.isoformat() != body["end_date_inclusive"] or last < start:
        raise denied()
    version = capture_zone(zone).version

    def midnight(day: date) -> Facts:
        return {
            "kind": "zoned_local",
            "local_date": day.isoformat(),
            "local_time": "00:00:00",
            "timezone": zone,
            "timezone_database_version": version,
        }

    period = {"timezone": zone, "start": midnight(start), "end": midnight(last + timedelta(days=1))}
    return TravelChoices(body["person"], {"kind": "add_period", "period": period})


class _Owner(MessageOwner):
    """Only inspect a fresh in-process preview. No imported proposals or persisted slots."""

    def preview(self, key: MessageKey) -> Facts:
        link = self._slots[key].pending
        if not link:
            raise denied()
        return link


class _Anchor:
    def __init__(self, session: Session):
        self.session = session
        self.selected = session.selected
        binding = self.selected.binding
        self.ledger_id: str = binding["ledger_instance_id"]
        self.route: Route = binding["integration_ref"], binding["conversation_ref"], self.selected.audience_ref
        self.reply: Facts | None = None

    def now(self) -> str:
        return self.session.clock()

    @contextmanager
    def travel_fence(self, ledger_id: str, integration: str, conversation: str) -> Iterator[TravelBinding]:
        if (integration, conversation) != self.route[:2] or ledger_id != self.ledger_id:
            raise denied()
        self.session.check()
        yield self.selected

    def handoff(self, route: Route, response: Facts) -> Handoff:
        # Private release to this invocation only. Never use its timestamp
        # as proof of the chat handoff; decide supplies a distinct assertion.
        if route != self.route or self.reply is not None:
            raise denied()
        self.reply = response
        return Handoff(route, response, self.now())

    def turn(self, body: Facts, origin: MessageKey | None = None) -> TravelTurn:
        if body["contract_version"] != VERSION or body["conversation_ref"] != self.route[1]:
            raise denied()
        if origin is None:
            if body.keys() - _COMMON not in ({"person", "instruction"}, _RANGE):
                raise denied()
        elif body.keys() != _DECISION or body["decision"] not in ("approve", "decline"):
            raise denied()
        (requester,) = (r for r in self.selected.mappings if r["sender_ref"] == body["sender_ref"])
        obs = {k: body[k] for k in _COMMON - {"contract_version"}}
        obs["integration_ref"] = self.route[0]
        admission = {"binding": self.selected.binding, "audience_ref": self.route[2], "requester": requester, "observation": obs}
        contract.validate("admission", admission)
        return TravelTurn(admission, body["decision"] if origin else "request", origin)

    def send(self, adapter: PrivateTravelAdapter, turn: TravelTurn, body: Facts | None = None, *, pin: str | None = None) -> Facts:
        self.reply = None
        choices = None if body is None else lambda: _choices(body)
        if not dispatch_choices(adapter, turn, choices, preview_grant_id=pin) or self.reply is None:
            raise denied()
        return self.reply


def _token(owner: Session, row: Facts, preview: Facts) -> str:
    # Includes the full authority snapshot, normalized choices and conversions,
    # even those deliberately absent from the model-safe summary.
    return owner.sign("confirm", row["input"], row["issued"], preview["proposal"], contract.summary(preview["proposal"]))


def _propose(
    session: Session,
    host: _Anchor,
    adapter: PrivateTravelAdapter,
    owner: _Owner,
    turn: TravelTurn,
    body: Facts,
) -> Facts:
    key = message_key(turn.admission["observation"])
    row, first = session.reserve(body)
    if first:
        # A new request by this sender supersedes even an interrupted preview.
        for other in session.rows.values():
            if other["sender"] == row["sender"]:
                other.pop("pending", None)
        session.save()
    elif "pending" not in row:
        raise denied()
    reply = host.send(adapter, turn, body, pin=None if first else row["grant_id"])
    if reply["outcome"] != "summary":
        row.pop("pending", None)
        return {"reply": reply}
    link = owner.preview(key)
    if first:
        row["issued"] = link["at"]
        row["grant_id"] = link["proposal"]["authority"]["grant_id"]
    token = _token(session, row, link)
    fingerprint = session.sign("token", token)
    if not first and not hmac.compare_digest(row["pending"], fingerprint):
        row.pop("pending", None)
        return {"reply": {"contract_version": contract.REPLY, "outcome": "denied"}}
    row["pending"] = fingerprint
    return {"reply": reply, "confirmation_token": token, "issued_at_utc": row["issued"], "expires_at_utc": row["expires"]}


def _decide(
    session: Session,
    host: _Anchor,
    adapter: PrivateTravelAdapter,
    owner: _Owner,
    body: Facts,
) -> Facts:
    original = body["original"]
    request = host.turn(original)
    key = message_key(request.admission["observation"])
    decision = host.turn(body, key)
    row, first = session.reserve(body)
    if body["sender_ref"] != original["sender_ref"] or key[2] == body["message_ref"]:
        raise denied()
    source = session.rows[session.sign("message", key[2])]
    if source["input"] != session.sign("input", original) or session.clock() >= source["expires"]:
        raise denied()
    if not first:
        # An interrupted attempt is lookup-only. No commit means no retry
        # of the writer, even with an otherwise valid confirmation.
        if not row.get("spent") or decision.kind != "approve":
            raise denied()
        prior = links.by_message(adapter.db, message_key(decision.admission["observation"]))
        if prior is None or prior["approval"]["summary_handed_off_at_utc"] != body["summary_handed_off_at_utc"]:
            raise denied()
        return {"reply": host.send(adapter, decision)}
    token = body["confirmation_token"]
    handed = require_utc_z("handoff", body["summary_handed_off_at_utc"])
    if (
        not isinstance(token, str)
        or not hmac.compare_digest(source["pending"], session.sign("token", token))
        or not source["issued"] <= handed <= body["occurred_at_utc"]
    ):
        raise denied()
    # Fence both identities before entering the writer. A crash can lose a
    # pending change, never re-arm a declined or uncertain one.
    del source["pending"]
    row["spent"] = True
    session.save()
    reply = host.send(adapter, request, original, pin=source["grant_id"])
    if reply["outcome"] == "unusable_reference":
        return {"reply": reply}
    if reply["outcome"] != "summary":
        raise denied()
    preview = owner.preview(key)
    if not hmac.compare_digest(token, _token(session, source, preview)):
        raise denied()
    preview["at"] = handed
    return {"reply": host.send(adapter, decision)}


def _decode(command: str, raw: bytes) -> Facts:
    body = contract.parse_choices(raw)
    try:
        contract.check_choices(body)
    except SpineValidationError:
        # A supplied edit reference retains §4 privacy precedence even
        # with numbers or invalid strings. Preserve the fault, never repair
        # malformed input into a proposal, and still require source admission.
        edit = body.get("instruction")
        if (
            command != "subject_timezone.travel.propose"
            or not isinstance(edit, dict)
            or edit.get("kind") not in ("correct_period", "withdraw_period")
            or "selector" not in edit
        ):
            raise
        selector = edit["selector"]
        body["instruction"] = {
            "kind": edit["kind"],
            "invalid": True,
            "selector": selector if isinstance(selector, str) and wire_strings(selector) else None,
        }
        if not isinstance(body.get("person"), str) or not wire_strings(body["person"]):
            body["person"] = None
        contract.check_choices(body)
    return body


def run(command: str, database: str, config: str, raw: bytes) -> Facts:
    body = _decode(command, raw)
    path = Path(database)
    if not path.is_absolute() or not path.is_file() or path.is_symlink():
        raise denied()
    with locked_session(config) as session, closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, factory=LedgerConnection)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        host = _Anchor(session)
        # One serialized CLI session, not a new takeover on each call.
        owner = _Owner(host.ledger_id, now=session.start, recovered_through=session.start)
        try:
            adapter = PrivateTravelAdapter(db, host, owner)
            db.enable_renderings()
            db.enable_recurring_tasks()
            if command == "subject_timezone.travel.propose":
                result = _propose(session, host, adapter, owner, host.turn(body), body)
            elif command == "subject_timezone.travel.decide":
                result = _decide(session, host, adapter, owner, body)
            else:
                raise denied()
            return {"ok": True, "command": command, "response_contract": VERSION, **result}
        finally:
            owner.disable()
