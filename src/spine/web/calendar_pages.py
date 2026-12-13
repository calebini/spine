"""Private calendar pagination and release fence. Not an HTTP handler."""

from __future__ import annotations

import time
from dataclasses import replace
from datetime import timedelta

from spine.web.calendar_cursor import CURSOR, MAX_SECONDS, CalendarCursorCodec
from spine.web.calendar_packing import pack_page, source_snapshot_hash
from spine.web.calendar_placement import CalendarSchemas
from spine.web.calendar_proof import CalendarProof, finish_authority
from spine.web.calendar_read import CalendarBudget, assemble_cores
from spine.web.people_read_service import PeopleReadPermissions
from spine.web.read_authorization import authorization_identity
from spine.web.read_context import read_snapshot
from spine.web.read_contracts import read_error
from spine.web.read_cursor import cursor_identity, service_time
from spine.web.read_pages import ReadPager, _family
from spine.web.read_release import _selected


def _initial_family(view, identity, issued, proof):
    try:
        expires = (service_time(issued) + timedelta(seconds=MAX_SECONDS)).isoformat().replace("+00:00", "Z")
    except OverflowError as exc:
        raise read_error("admission_unavailable") from exc
    return {
        "contract_version": CURSOR,
        "route": "calendar.range",
        **identity,
        "query_hash": view.query_hash,
        "source_snapshot_hash": proof.source_snapshot_hash,
        "evaluated_at_utc": issued,
        "issued_at_utc": issued,
        "expires_at_utc": expires,
        "authorization_evaluated_at_utc": issued,
        "authorization_valid_until_utc": proof.valid_until,
    }


class CalendarPager:
    """One service-owned codec; proof storage and quotas belong to the existing pager."""

    def __init__(self, pager: ReadPager, schemas: CalendarSchemas, *, cursor_key=None):
        self.pager, self.schemas = pager, schemas
        self.codec = CalendarCursorCodec(schemas, key=cursor_key)
        # One busy allowance across the two independent read transactions.
        self.config = replace(pager.config, busy_milliseconds=pager.config.busy_milliseconds // 2)

    def _snapshot(self, budget, selected, at, *, body=None, release=None):
        account, selection_id = selected
        budget.begin_proof()
        with read_snapshot(
            self.config,
            self.pager.contracts,
            account,
            evaluated_at_utc=at,
            budget=budget,
            permissions_factory=lambda db, account, at: PeopleReadPermissions(db, account, at, budget),
        ) as snapshot:
            authority = authorization_identity(snapshot, selection_id)
            identity = cursor_identity(authority)
            budget.witness("identity", authority)
            previous = family = original = None
            if release is None:
                # Admit the selected account before inspecting any cursor. Bind
                # the original guard before comparing it with the live epoch.
                view, previous = self.schemas.bind_query(body, codec=self.codec)
                if previous is not None:
                    family = _family(previous)
            else:
                view, family, original = release
            if family is not None:
                self.codec.check_time(family, at)
                if any(family[k] != value for k, value in identity.items()):
                    raise read_error("access_changed")
                if original is None:
                    original = self.pager._recall(family, at)
            evaluated = at if family is None else family["evaluated_at_utc"]
            cores = assemble_cores(snapshot, self.schemas, view, selection_id, evaluated)
            deadline = finish_authority(snapshot)
        proof = CalendarProof(budget.finish_proof(), source_snapshot_hash(cores), deadline)
        budget.check()
        if family is not None and (
            proof != original
            or proof.source_snapshot_hash != family["source_snapshot_hash"]
            or deadline != family["authorization_valid_until_utc"]
        ):
            raise read_error("access_changed")
        return cores, identity, proof, previous

    def read(self, body, *, selection, now, clock=time.monotonic, before_release=None, encode=None):
        budget = CalendarBudget(self.pager.contracts, config=self.config, clock=clock)
        selected = _selected(selection)
        issued = now()
        cores, identity, proof, previous = self._snapshot(budget, selected, issued, body=body)
        family = _family(previous) if previous is not None else _initial_family(cores.view, identity, issued, proof)

        def token(stream, last):
            return self.codec.encode({**family, "stream": stream, "last_key": last})

        page = pack_page(cores, previous=previous, token=token, budget=budget, identity=identity, snapshot_hash=proof.source_snapshot_hash)
        if not self.schemas.response.is_valid(page):
            raise read_error("admission_unavailable")
        budget.check_response(page)
        retain = page["result"]["has_more"]
        if encode is not None:
            page = encode(page)
            if not isinstance(page, bytes) or len(page) > budget.bounds["response_bytes"]:
                raise read_error("capacity_exceeded")
        budget.check()

        # The buffer cannot escape until a second, independent read admits
        # the same caller and proves the *entire* logical result unchanged.
        if before_release is not None:
            before_release()
        self._snapshot(budget, _selected(selection), now(), release=(cores.view, family, proof))
        if _selected(selection) != selected:
            raise read_error("access_changed")
        at = now()
        self.codec.check_time(family, at)
        budget.check()
        if previous is not None:
            # A continuation may not recreate a lost proof during release.
            if self.pager._recall(family, at) != proof:
                raise read_error("access_changed")
        elif retain:
            self.pager._remember(family, proof, at)
        # Do not let time waiting for the shared proof lock extend a page.
        budget.check()
        self.codec.check_time(family, now())
        return page
