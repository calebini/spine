"""Selected-identity calendar discovery and range reads over the shared web ledger."""

from __future__ import annotations

import time

from spine.core.canonical_json import canonical_json_bytes
from spine.web.calendar_contracts import API, REGISTRY, CalendarContracts
from spine.web.calendar_pages import CalendarPager
from spine.web.calendar_read import CalendarBudget
from spine.web.permissions import SelectedIdentity
from spine.web.read_authorization import authorization_identity
from spine.web.read_context import read_snapshot
from spine.web.read_contracts import read_error
from spine.web.read_cursor import cursor_identity, service_time
from spine.web.read_pages import ReadPager
from spine.web.read_release import _selected
from spine.web.service import _now


class CalendarService:
    def __init__(self, shared_pager: ReadPager):
        self.reads = shared_pager.contracts
        self.contracts = CalendarContracts.packaged(self.reads)
        self.pager = CalendarPager(shared_pager, self.contracts.schemas)
        self.now, self.clock = _now, time.monotonic
        self.before_release = None

    def range(self, body, *, selection):
        # Send exactly the bytes measured by the packer, with no second
        # serialization after the release check or transport-specific escaping.
        return self.pager.read(
            body,
            selection=selection,
            now=self.now,
            clock=self.clock,
            before_release=self.before_release,
            encode=canonical_json_bytes,
        )

    def _identity(self, selection, budget, at):
        account, selected = _selected(selection)
        with read_snapshot(
            self.pager.config,
            self.reads,
            account,
            evaluated_at_utc=at,
            budget=budget,
            permissions_factory=SelectedIdentity,
        ) as snapshot:
            return authorization_identity(snapshot, selected)

    def capabilities(self, *, selection):
        budget = CalendarBudget(self.reads, config=self.pager.config, clock=self.clock)
        evaluated = self.now()
        identity = self._identity(selection, budget, evaluated)
        public = cursor_identity(identity)
        response = {
            "contract_version": API,
            "ok": True,
            "identity_basis": "self_selected",
            **{k: v for k, v in public.items() if k not in {"ledger_id", "realm_id", "recovery_epoch"}},
            "result_contract": REGISTRY,
            "result": self.contracts.capability,
        }
        self.contracts.validate_capabilities(response)
        encoded = canonical_json_bytes(response)
        if len(encoded) > budget.bounds["response_bytes"]:
            raise read_error("capacity_exceeded")
        if self.before_release is not None:
            self.before_release()
        fresh = self._identity(selection, budget, self.now())
        if fresh != identity or _selected(selection) != (identity["account_id"], identity["selection_id"]):
            raise read_error("access_changed")
        if service_time(self.now()) < service_time(evaluated):
            raise read_error("access_changed")
        budget.check()
        return encoded
