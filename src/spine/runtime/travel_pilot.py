"""Private, synthetic-only /travel pilot. One child, one volatile ledger, no network.

Only the OpenClaw service owns the pipes. There is deliberately no command to
select a database, provide authority, change an existing trip or resume a run.
"""

import json
import re
import sys
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime, timedelta

from spine.commands.trusted_agent_travel import Handoff, PrivateTravelAdapter, Route, TravelBinding
from spine.commands.trusted_agent_travel_host import TravelChoices, TravelEvent, consume
from spine.runtime.travel_pilot_fixture import create_fixture
from spine.services.trusted_agent_timezone_messages import Facts, MessageOwner
from spine.timezones import capture_zone

PROTOCOL = "spine.travel-pilot.v1"
ZONE = "America/Toronto"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
REQUEST = re.compile(
    r"/travel (Lynn|Caleb) will be in Toronto ([A-Za-z]+) ([0-9]{1,2}) through ([0-9]{1,2}), ([0-9]{4})\. "
    r"Update (?:her|his|their) timezone\."
)
REF = re.compile(r"ref_[a-f0-9]{64}")


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def choices(text: str) -> TravelChoices:
    match = REQUEST.fullmatch(text)
    if not match:
        raise ValueError("outside pilot grammar")
    person, month, first, last, year = match.groups()
    start = date(int(year), MONTHS.index(month) + 1, int(first))
    end = start.replace(day=int(last)) + timedelta(days=1)
    if end <= start:
        raise ValueError("invalid interval")
    version = capture_zone(ZONE).version

    def midnight(day: date) -> Facts:
        return {
            "kind": "zoned_local",
            "local_date": day.isoformat(),
            "local_time": "00:00:00",
            "timezone": ZONE,
            "timezone_database_version": version,
        }

    period = {"timezone": ZONE, "start": midnight(start), "end": midnight(end)}
    return TravelChoices(person, {"kind": "add_period", "period": period})


def render(reply: Facts) -> str:
    """Only the currently authorized projection, not the incoming body or private evidence."""
    outcome = reply["outcome"]
    if outcome == "declined":
        return "Travel pilot: declined. Nothing changed."
    if outcome not in ("summary", "receipt", "historical_receipt"):
        return "Travel pilot: unable to confirm this request. Check privately before retrying."
    change = reply["change"]
    start, end = change["start_inclusive"], change["end_exclusive"]
    if change["kind"] != "add_period" or any(p["timezone"] != ZONE or p["local_time"] != "00:00:00" for p in (start, end)):
        raise ValueError("unexpected projection")
    detail = f"{change['person']}: {ZONE}, {start['local_date']} 00:00 inclusive until {end['local_date']} 00:00 exclusive."
    if outcome == "summary":
        return f"Travel pilot: add a temporary timezone for {detail} Reply to this summary with /travel approve or /travel decline."
    label = "Historical receipt" if outcome == "historical_receipt" else "Receipt"
    return f"Travel pilot: {label} {reply['receipt_ref']} ({reply['result']}). Added for {detail}"


def emit(value: Facts) -> None:
    print(json.dumps(value, separators=(",", ":"), allow_nan=False), flush=True)


def read_frame() -> Facts:
    line = sys.stdin.buffer.readline(4097)
    if not line.endswith(b"\n") or len(line) > 4096:
        raise ValueError("closed or oversized")
    frame = json.loads(line)
    if not isinstance(frame, dict):
        raise ValueError("invalid frame")
    return frame


def offer(value: Facts) -> bool:
    emit(value)
    ack = read_frame()
    return set(ack) == {"accepted"} and ack["accepted"] is True


class PilotHost:
    """Exclusive synchronous owner. No other writers, scheduling, tools or prompt channels."""

    def __init__(self, selected: TravelBinding, clock: Callable[[], str], deliver: Callable[[Facts], bool]):
        self.selected = selected
        self.now = clock
        self.deliver = deliver
        self.failed = False
        self.locked = False
        binding = selected.binding
        self.route = (binding["integration_ref"], binding["conversation_ref"], selected.audience_ref)

    @contextmanager
    def travel_fence(self, ledger_id: str, integration: str, conversation: str) -> Iterator[TravelBinding]:
        if (
            self.failed
            or self.locked
            or ledger_id != self.selected.binding["ledger_instance_id"]
            or (integration, conversation) != self.route[:2]
        ):
            raise ValueError("unavailable binding")
        self.locked = True
        try:
            yield self.selected
        finally:
            self.locked = False

    def handoff(self, route: Route, response: Facts) -> Handoff | None:
        if not self.locked or self.failed or route != self.route:
            raise ValueError("wrong route")
        self.failed = True
        if not self.deliver({"offer": response["outcome"], "text": render(response)}):
            return None
        accepted = Handoff(route, response, self.now())
        self.failed = False
        return accepted


def handle(adapter: PrivateTravelAdapter, host: PilotHost, frame: Facts) -> None:
    """The plugin substitutes slots and per-run opaque message references before IPC."""
    timestamp = frame["timestamp"]
    if type(timestamp) is not int or timestamp % 1000 or not 0 < timestamp < 253402300800000:
        raise ValueError("unusable observation")
    at = datetime.fromtimestamp(timestamp // 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    if set(frame) == {"timestamp"}:
        adapter.owner.reject({"occurred_at_utc": at}, now=host.now)
        return
    if set(frame) != {"timestamp", "slot", "message", "body", "origin"}:
        raise ValueError("invalid turn")
    index, ref, body, origin = frame["slot"], frame["message"], frame["body"], frame["origin"]
    if type(index) is not int or index not in (0, 1) or not REF.fullmatch(ref):
        raise ValueError("invalid source")
    sender = host.selected.mappings[index]["sender_ref"]
    decision = {"/travel approve": "approve", "/travel decline": "decline"}.get(body)
    if decision:
        if not REF.fullmatch(origin) or ref == origin:
            raise ValueError("invalid decision")
    elif origin is not None or not REQUEST.fullmatch(body):
        adapter.owner.reject({"occurred_at_utc": at}, now=host.now)
        return
    # 'original' identifies the current participant's own *turn*. For the
    # isolated pilot an initial proposal may reuse forwarded text. Only a
    # distinct explicit direct decision can consume an acknowledged summary.
    event = TravelEvent(
        *host.route,
        sender,
        ref,
        at,
        "original",
        decision or "request",
        bool(decision),
        (*host.route[:2], origin) if decision else None,
    )
    consume(adapter, event, None if decision else lambda: choices(body))
    if host.failed:
        raise ValueError("uncertain handoff")


def counts(adapter: PrivateTravelAdapter) -> Facts:
    # Private operator verification only. No chat identifiers, text, dates or handles.
    row = adapter.db.execute(
        """SELECT (SELECT count(*) FROM subject_timezone_periods),
                  (SELECT count(*) FROM subject_timezone_audit),
                  (SELECT count(*) FROM trusted_agent_timezone_messages),
                  (SELECT count(*) FROM trusted_agent_travel_links)"""
    ).fetchone()
    return dict(zip(("periods", "audits", "claims", "receipts"), row, strict=True))


def run() -> None:
    # Refuse an incompatible provider at startup, not during the first
    # conversation. Never truncate a vendor-specific version to an IANA tag.
    if not re.fullmatch(r"[0-9]{4}[a-z]+", capture_zone(ZONE).version):
        raise ValueError("pilot requires versioned IANA data")
    db, selected = create_fixture(now())
    with closing(db):
        # A receipt is offered *after* commit. Preserve the aggregate
        # evidence for the operator even if transport acceptance is lost.
        def deliver(value: Facts) -> bool:
            return offer({**value, "counts": counts(adapter)})

        host = PilotHost(selected, now, deliver)
        start = now()
        owner = MessageOwner(selected.binding["ledger_instance_id"], now=start, recovered_through=start)
        try:
            adapter = PrivateTravelAdapter(db, host, owner)
            emit({"ready": PROTOCOL, "counts": counts(adapter)})
            while True:
                handle(adapter, host, read_frame())
                emit({"done": True, "counts": counts(adapter)})
        finally:
            owner.disable()


if __name__ == "__main__":
    try:
        run()
    except Exception:
        # Never echo an input or a private traceback over the plugin boundary.
        sys.exit(1)
