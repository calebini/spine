"""Disabled-by-default private adapter. No registry entry or environment binding.

Only a qualified host may supply the independent Turn, exact binding fences and
exclusive MessageOwner. Neither the host nor the private proposal callback is
a model-facing interface. A false result means no confirmed handoff, *not*
that creation failed. Recover only by redelivering the original observation.
"""

from collections.abc import Callable
from copy import deepcopy

from spine.commands import trusted_agent_timezone_access as access
from spine.commands import trusted_agent_timezone_package as package
from spine.commands.facet_runtime import install_budget
from spine.commands.people_runtime import PeopleBudget
from spine.commands.subject_timezone_admission import denied
from spine.commands.trusted_agent_timezone_host import PrivateHost, Turn, fence
from spine.commands.trusted_agent_timezone_schedule import Operation, projection, proposal
from spine.ledger import trusted_agent_timezone_evidence as links
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.preflight import verify_runtime_schema
from spine.ledger.transactions import LedgerConnection
from spine.ledger.trusted_agent_timezone_migration import AGENT_TIMEZONE_CANDIDATE
from spine.services.trusted_agent_timezone_messages import MessageOwner


class PrivateAdapter:
    def __init__(self, db: LedgerConnection, host: PrivateHost, owner: MessageOwner):
        if not isinstance(db, LedgerConnection) or db.in_transaction or not db.execute("PRAGMA foreign_keys").fetchone()[0]:
            raise denied()
        if db.execute("SELECT 1 FROM sqlite_schema WHERE name='trusted_agent_travel_links'").fetchone():
            from spine.ledger.trusted_agent_travel_storage import verify_private_storage

            with db.atomic_command(write=False):
                verify_private_storage(db)
        else:
            verify_runtime_schema(db, expected_version=AGENT_TIMEZONE_CANDIDATE)
        if read_ledger_instance_id(db) != owner.ledger_id:
            raise denied()
        db.enable_renderings()
        db.enable_recurring_tasks()
        self.db = db
        self.host = host
        self.owner = owner

    def _run(self, op: Operation, prepare: Callable[[str], bytes] | None) -> bool:
        db, turn, claim = self.db, op.turn, op.claim
        request = preview = None
        with fence(self.host, turn), db.atomic_command(write=False):
            access.check_binding(db, turn.initiator, op.now())
        try:
            if prepare is not None:
                request, guard = proposal(turn, claim, prepare(claim.command_id))
                outcome, preview = op.perform(request, guard)
            elif claim.prior is not None:
                outcome = "replayed"
            elif claim.pending is not None:
                # A matching confirmation needs no re-authored request or exported guard.
                request = claim.pending["request"]
                outcome, preview = op.perform(request, None)
            else:
                raise denied()
        except Exception:
            # No exception, traceback, private body or receipt crosses this adapter.
            outcome = "denied"

        with fence(self.host, turn) as selected:
            try:
                reply = projection("denied") if outcome == "denied" else op.release(selected, request, outcome, preview)
            except Exception:
                reply = projection("denied")
            if db.in_transaction:
                raise denied()
            source = turn.observation
            self.host.handoff(source["integration_ref"], source["conversation_ref"], reply)
            return True

    def dispatch(self, source: Turn, prepare: Callable[[str], bytes] | None = None) -> bool:
        """Claim before invoking the trusted envelope builder. Only host.handoff gets the safe reply."""
        try:
            turn = deepcopy(source)
            package.validate("admission", turn.initiator)
            if turn.confirmation is not None:
                package.validate("confirmation", turn.confirmation)
        except Exception:
            try:
                self.owner.reject(source.observation, now=self.host.now)
            except Exception:
                self.owner.disable()
            return False
        try:
            with self.owner.admit(
                turn.initiator,
                turn.confirmation,
                now=self.host.now,
                clarifies=turn.clarifies,
                lookup=lambda key: links.by_message(self.db, key),
            ) as claim:
                if self.db.in_transaction or not self.db.execute("PRAGMA foreign_keys").fetchone()[0]:
                    return False
                budget = PeopleBudget()
                old_timeout = install_budget(self.db, budget)
                try:
                    return self._run(Operation(self.db, self.host, turn, claim, budget), prepare)
                finally:
                    self.db.set_progress_handler(None, 0)
                    self.db.execute(f"PRAGMA busy_timeout={old_timeout}")
        except Exception:
            # Untrusted audience, failed isolation, lost handoff or unavailable
            # authority. Never attempt a second transport or infer rollback.
            return False
