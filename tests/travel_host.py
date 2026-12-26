"""Synthetic SPINE-114 host with explicit fences and synchronous handoffs, no transport."""

from contextlib import contextmanager
from copy import deepcopy

from spine.commands.trusted_agent_travel import Handoff, PrivateTravelAdapter, TravelBinding
from spine.core.canonical_json import canonical_json_bytes
from spine.services.trusted_agent_timezone_messages import MessageOwner, TravelTurn, message_key
from tests.travel_history_rehearsal import _home, _people
from tests.travel_storage_rehearsal import fresh_db, upgrade


def setup_db():
    db = fresh_db()
    upgrade(db)
    with db:
        _people(db)
        _home(db, 0, "Europe/Paris", "2026-12-31T12:00:00Z")
    return db


class Host:
    def __init__(self, admission):
        self.select(admission)
        self.at = "2027-01-01T15:59:59Z"
        self.replies = []
        self.after = None
        self.locked = False

    def select(self, admission):
        self.selected = TravelBinding(deepcopy(admission["binding"]), admission["audience_ref"], (deepcopy(admission["requester"]),))

    def now(self):
        return self.at

    @contextmanager
    def travel_fence(self, ledger_id, integration, conversation):
        binding = self.selected.binding
        assert not self.locked
        expected = (binding["ledger_instance_id"], binding["integration_ref"], binding["conversation_ref"])
        assert (ledger_id, integration, conversation) == expected
        self.locked = True
        try:
            yield self.selected
        finally:
            self.locked = False
            if self.after:
                self.after()

    def handoff(self, route, response):
        assert self.locked
        binding = self.selected.binding
        assert route == (binding["integration_ref"], binding["conversation_ref"], self.selected.audience_ref)
        self.replies.append(deepcopy(response))
        return Handoff(route, response, self.at)


def start(db, host, *, at="2027-01-01T15:59:59Z"):
    owner = MessageOwner(host.selected.binding["ledger_instance_id"], now=at, recovered_through=at)
    return owner, PrivateTravelAdapter(db, host, owner)


def send(adapter, link, decision=None):
    req = link["proposal"]["request"]
    if decision is None:
        adapter.host.at = max(adapter.host.at, link["approval"]["summary_handed_off_at_utc"])
        return adapter.dispatch(TravelTurn(req["admission"]), lambda _: canonical_json_bytes(req))
    adapter.host.at = max(adapter.host.at, link["action_timestamp_utc"])
    return adapter.dispatch(TravelTurn(link["approval"]["admission"], decision, message_key(req["admission"]["observation"])))
