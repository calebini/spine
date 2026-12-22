"""Private host requirements, not a chat transport, account service or configuration loader."""

from collections.abc import Iterator, Mapping
from contextlib import AbstractContextManager, ExitStack, contextmanager
from dataclasses import dataclass, field
from typing import Any, Protocol

from spine.commands.subject_timezone_admission import denied
from spine.commands.subject_timezone_keys import TimezoneKeys
from spine.commands.trusted_agent_timezone_package import validate

type Facts = dict[str, Any]


@dataclass(frozen=True, repr=False)
class Turn:
    """Pinned by the host at ingress, independently of any proposed dispatch."""

    initiator: Facts
    confirmation: Facts | None = None
    clarifies: str | None = None

    @property
    def observation(self) -> Facts:
        return self.initiator["origin"] if self.confirmation is None else self.confirmation["observation"]


@dataclass(frozen=True, repr=False)
class Binding:
    """Exclusive active selection for this ledger/source and binding generation.

    The host authenticates the link from the target (including adapter account)
    to this exact conversation. An opaque conversation_ref is NOT a raw address.
    """

    binding: Facts
    mappings: tuple[Facts, ...]
    delivery_target_id: str
    adapter_name: str
    account_id: str | None
    target_ref: str
    defaults: Mapping[str, Any] = field(default_factory=dict)

    def check_route(self, row: Facts) -> None:
        if not self.target_ref or (row["delivery_target_id"], row["adapter_name"], row["account_id"], row["target_ref"]) != (
            self.delivery_target_id,
            self.adapter_name,
            self.account_id,
            self.target_ref,
        ):
            raise denied()


class PrivateHost(Protocol):
    """Synchronous enlistment only. No cached checks. A host must fail closed
    if not exclusive for this ledger, if the original source or reply path
    cannot be established, or if any generation cannot be fenced. No network
    call or model invocation may occur inside a ledger transaction.
    """

    def now(self) -> str: ...
    def keys(self) -> TimezoneKeys: ...

    def binding_fence(self, ledger_id: str, integration: str, conversation: str) -> AbstractContextManager[Binding]:
        """Hold unique enabled binding, sender map, defaults, keys and same-chat audience stable."""
        ...

    def account_fence(self, authority: str, binding: Facts, requester: Facts) -> AbstractContextManager[bool]:
        """Hold this authority's exact active identity, revision and joins to realm,
        source and person through the protected action. Unsupported means off.
        """
        ...

    def handoff(self, integration: str, conversation: str, response: Facts) -> None:
        """One synchronous private-to-audience handoff. No additional recipients or deferred fan-out."""
        ...


@contextmanager
def fence(host: PrivateHost, turn: Turn) -> Iterator[Binding]:
    """Independently reacquire for admission, commit and release; never synthesize an account."""
    source = turn.observation
    initiator = turn.initiator
    validate("admission", initiator)
    binding, requester = initiator["binding"], initiator["requester"]
    with ExitStack() as stack:
        selected = stack.enter_context(
            host.binding_fence(binding["ledger_instance_id"], source["integration_ref"], source["conversation_ref"])
        )
        if (
            selected.binding != binding
            or len(selected.mappings) > 256
            or source["integration_ref"] != binding["integration_ref"]
            or source["conversation_ref"] != binding["conversation_ref"]
            or source["sender_ref"] != requester["sender_ref"]
            or [m for m in selected.mappings if m["sender_ref"] == source["sender_ref"]] != [requester]
        ):
            raise denied()
        if binding["mapping_mode"] == "observed_account":
            for authority in ("account", "identifier", "binding", "registration"):
                if stack.enter_context(host.account_fence(authority, binding, requester)) is not True:
                    raise denied()
        yield selected
