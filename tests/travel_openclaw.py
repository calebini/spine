"""One synthetic OpenClaw room. Test-only; no gateway, model, credentials or delivery."""

import json
import re
import subprocess
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from secrets import token_hex
from select import select

from spine.commands.trusted_agent_travel import PrivateTravelAdapter
from spine.commands.trusted_agent_travel_host import TravelChoices, TravelEvent, consume
from spine.core.errors import SpineValidationError
from spine.core.request_values import require_utc_z
from spine.services.trusted_agent_timezone_messages import MessageOwner
from tests.travel_host import Host, start


def interpret(text):
    """Small stand-in for Anchor: one explicit, inclusive, same-month Toronto trip."""
    match = re.fullmatch(
        r"([A-Za-z]+) will be in Toronto ([A-Za-z]+) ([0-9]{1,2}) through ([0-9]{1,2}), ([0-9]{4})\. "
        r"Update (?:her|his|their) timezone\.",
        text,
    )
    if not match:
        raise ValueError("outside the synthetic grammar")
    person, month, first, last, year = match.groups()
    zone = "America/Toronto"
    month_number = datetime.strptime(f"{month} {year}", "%B %Y").month

    def boundary(day, *, exclusive=False):
        local = date(int(year), month_number, int(day)) + timedelta(days=int(exclusive))
        return {
            "kind": "zoned_local",
            "local_date": local.isoformat(),
            "local_time": "00:00:00",
            "timezone": zone,
            "timezone_database_version": "2026e",
        }

    period = {"timezone": zone, "start": boundary(first), "end": boundary(last, exclusive=True)}
    return TravelChoices(person, {"kind": "add_period", "period": period})


def render(reply):
    """Render only the fenced reply, never the incoming text or private evidence."""
    outcome = reply["outcome"]
    if outcome == "clarify":
        return f"Please clarify: {reply['field']}."
    if outcome == "unusable_reference":
        return reply["message"]
    if outcome not in ("summary", "receipt", "historical_receipt"):
        return outcome
    change = reply["change"]
    zone = change["timezone"]
    action, past = {
        "add_period": ("Add", "Added"),
        "correct_period": ("Correct", "Corrected"),
        "withdraw_period": ("Withdraw", "Withdrawn"),
    }[change["kind"]]

    def boundary(side):
        point = change[side]
        if point["timezone"] != zone or point["local_time"] != "00:00:00":
            raise ValueError("outside the synthetic midnight flow")
        return point["local_date"] + " 00:00"

    interval = f"{boundary('start_inclusive')} inclusive until {boundary('end_exclusive')} exclusive"
    selector = f" ({change['selector']})" if "selector" in change else ""
    details = f"{change['person']}{selector}: {zone}, {interval}."
    if outcome == "summary":
        return f"{action} temporary timezone for {details} Approve or decline?"
    label = "Historical receipt" if outcome == "historical_receipt" else "Receipt"
    return f"{label} {reply['receipt_ref']} ({reply['result']}). {past} for {details}"


class Room(Host):
    """Serial synthetic host with an affirmative recording transport and one admission owner."""

    def __init__(self, db, admission):
        super().__init__(admission)
        # A cold, unproven host may test interception, never create even
        # a transient owner using the initial synthetic fixture watermark.
        self.owner, self.adapter = start(db, self) if db is not None else (None, None)
        self.sent = []
        self.transcript = []
        self.pending = {}
        # Bounded, volatile metadata in the surviving *host*. No request
        # text, proposal, authorization or pending link is handed to a new owner.
        self.observed = {}
        self.retired = set()
        self.handles = {}
        self.enabled = db is not None
        self.routing_lost = db is None
        self.interpreter = None

    def replace_owner(self, *, through, routing_intact=True, db=None):
        """Serial test handover. The independent bound must cover even rejected sources."""
        if self.owner is None:
            return
        self.owner.disable()
        self.retired.update(self.pending)
        self.pending.clear()
        self.enabled = False
        if self.routing_lost or not routing_intact:
            # A later clock or new watermark alone cannot prove which
            # conversations an empty host cache used to represent.
            self.routing_lost = True
            self.observed.clear()
            self.retired.clear()
            self.handles.clear()
            return
        try:
            require_utc_z("through", through)
        except SpineValidationError:
            return
        # Never lower the old floor; now alone isn't a bound on lost events.
        upper = max(self.owner.watermark, through, *(event.occurred_at_utc for _, event in self.observed.values()))
        self.owner = MessageOwner(self.owner.ledger_id, now=self.now, recovered_through=upper)
        self.adapter = PrivateTravelAdapter(self.adapter.db if db is None else db, self, self.owner)
        self.enabled = True

    def _expire(self):
        cutoff = (datetime.fromisoformat(self.at) - timedelta(seconds=900)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for key, (_, event) in list(self.observed.items()):
            if event.occurred_at_utc <= cutoff:
                del self.observed[key]
                self.pending.pop(key, None)
                self.retired.discard(key)
        self.handles = {handle: key for handle, key in self.handles.items() if key in self.observed}

    def handoff(self, route, response):
        # The existing host checks the full pinned route under its fence.
        text = render(response)
        ack = super().handoff(route, response)
        self.transcript.append(text)
        self.sent.append(ack)
        return ack

    def receive(self, turn):
        """Return interception, never the private result. No side door to the writer."""
        message = turn.get("message")
        key = (turn["account"], turn["group"], message if isinstance(message, str) else None)
        sender = turn.get("sender")
        kind = turn["kind"]
        request = kind == "request"
        self._expire()
        handle = turn.get("replyHandle")
        linked = self.handles.get(handle)

        def same(candidate):
            return candidate[:2] == key[:2] and self.observed[candidate][1].sender_ref == sender

        prompts = [k for k in self.pending if same(k)]
        retired = any(same(k) for k in self.retired)
        # Only the protected host can positively identify a different workflow.
        # A known source or travel handle must never escape on a changed retry.
        # A direct Approve/Decline during a group prompt still needs terminal
        # rejection for the wrong sender. Do not claim everyone's everyday yes/no.
        group_decision = self.pending and turn["body"].strip().lower() in ("approve", "decline")
        unrelated = turn.get("otherPrompt") or (self.enabled and not prompts and not retired and not group_decision and handle is None)
        if not request and key not in self.observed and linked is None and unrelated:
            return False
        if not self.enabled:
            return True
        ms = turn.get("timestamp")
        if type(ms) is not int or ms % 1000 or not 0 <= ms < 253402300800000:
            self.owner.disable()
            self.enabled = False
            return True
        source = datetime.fromtimestamp(ms // 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if not turn["eligible"] or not sender or not key[2]:
            self.owner.reject({"occurred_at_utc": source}, now=self.now)
            return True

        # Route an exact redelivery to Spine's committed-claim lookup only.
        # This is not a recreated proposal. Changed observations never get
        # reclassified as new replies to a different prompt.
        mappings = [m for m in self.selected.mappings if m["sender_ref"] == sender]
        scope = (self.selected.binding, self.selected.audience_ref, mappings)
        fingerprint = sha256(json.dumps((turn, scope), sort_keys=True).encode()).digest()
        if key in self.observed:
            prior, original = self.observed[key]
            if prior == fingerprint:
                consume(self.adapter, original)
            else:
                self.owner.reject({"occurred_at_utc": source}, now=self.now)
            return True

        if len(self.observed) >= 256:
            self.owner.reject({"occurred_at_utc": source}, now=self.now)
            return True
        # Never reinterpret a stale or unknown reply handle as a bare yes.
        # A retired question can prevent guessing, but cannot supply choices.
        target = None
        if not request and turn["uncontested"] and not turn.get("otherPrompt"):
            if handle is not None:
                target = linked if linked in prompts else None
            elif len(prompts) == 1 and not retired:
                target = prompts[0]
        at, prompt = self.pending.get(target, (None, None))
        expected = "clarify" if kind == "answer" else "summary"
        follows = prompt == expected and at is not None and at < source <= self.at
        # Bare replies must still pass Spine's cross-lane ambiguity check.
        event = TravelEvent(*key[:2], self.selected.audience_ref, sender, key[2], source, "original", kind, follows, linked)
        self.observed[key] = (fingerprint, event)
        before = len(self.sent)

        # An amendment consumes the old proposal, but a delta cannot be
        # interpreted as a full new trip by the limited grammar.
        def interpret_body():
            body = turn["body"].strip()
            return (self.interpreter or interpret)(body.removeprefix("/travel").strip() if request else body)

        choices = interpret_body if kind in ("request", "amend", "answer") else None
        consume(self.adapter, event, choices)
        if follows:
            self.pending.pop(target, None)
        if (request or (follows and choices is not None)) and len(self.sent) == before and source > self.owner.watermark:
            # Possible lost handoff: a veto only. A replay behind the recovery
            # fence cannot have generated a new question or a new candidate.
            self.retired.add(key)
        elif len(self.sent) == before + 1 and self.sent[-1].response["outcome"] in ("summary", "clarify"):
            self.pending[key] = (self.sent[-1].at, self.sent[-1].response["outcome"])
            # Synthetic outbound ID minted by the recording host only after
            # positive same-room acceptance. Never supplied by the interpreter.
            self.handles[self.reply_handle()] = key
        return True

    def reply_handle(self):
        return "ref_reply_" + token_hex(12)


@contextmanager
def synthetic_gateway(node, room):
    """Run the JS callbacks against a fake SDK over local test pipes, one turn at a time."""
    hook = Path(__file__).with_name("openclaw_travel.mjs")
    with subprocess.Popen([node, str(hook)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env={}) as proc:

        def write(value):
            print(json.dumps(value), file=proc.stdin, flush=True)

        def read():
            if not select([proc.stdout], [], [], 5)[0]:
                raise TimeoutError("synthetic hook stalled")
            return json.loads(proc.stdout.readline())

        def dispatch(event):
            write(event)
            result = read()
            if "turn" in result:
                write(room.receive(result["turn"]))
                result = read()
            return result["handled"]

        binding = room.selected.binding
        try:
            write({"account": binding["integration_ref"], "group": binding["conversation_ref"]})
            yield dispatch
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                raise
            if proc.returncode:
                raise RuntimeError("synthetic hook failed")
