"""Pure retry rules for lifecycle grace. No adapter, worker, or ledger authority."""

from dataclasses import dataclass
from typing import Final, Literal

from spine.core.errors import SpineValidationError
from spine.core.task_completion_grace import GraceSchedule, grace_retry_due
from spine.core.task_completion_opportunities import utc_order

_REFUSAL: Final = "notification_retryable_nonacceptance"
_UNCERTAIN: Final = "notification_delivery_uncertain"
type ClockFault = Literal["clock_unavailable", "before_activation"]
type LimitDenial = Literal["missing", "invalid", "spent"]


@dataclass(frozen=True, slots=True, kw_only=True)
class GraceExchange:
    """Normalized evidence from the original adapter, never a caller or raw provider payload.

    The adapter must correlate one exchange to one attempt and independently verify
    its success contract. A provider key or a suggested delay supplies neither fact.
    """

    binding: str | None
    attempt_id: str | None
    complete: bool
    authoritative: bool
    accepted: bool | None
    confirmed_success: bool
    rejection: str | None

    def classify(
        self, *, binding: str, attempt_id: str
    ) -> Literal["succeeded", "terminal", "notification_delivery_uncertain", "notification_retryable_nonacceptance"]:
        if not binding or not attempt_id or self.binding != binding or self.attempt_id != attempt_id:
            return _UNCERTAIN
        if self.complete is not True or self.authoritative is not True:
            return _UNCERTAIN
        if self.accepted is True and self.confirmed_success is True and self.rejection is None:
            return "succeeded"
        if self.accepted is not False or self.confirmed_success is not False:
            return _UNCERTAIN
        return _REFUSAL if self.rejection == "temporary" else "terminal"


@dataclass(frozen=True, slots=True)
class RefusalDecision:
    """Work disposition only. The just-failed attempt retains its proven refusal."""

    status: Literal["failed", "eligible"]
    reason_code: Literal["notification_retry_exhausted", "notification_retry_unavailable", "notification_retryable_nonacceptance"]
    next_attempt_at_utc: str | None
    clock_fault: ClockFault | None


@dataclass(frozen=True, slots=True, kw_only=True)
class GraceAttemptCheck:
    """One fresh snapshot for selection, lease, serialized admission or refusal commit.

    The caller verifies the task, uninterrupted policy origin, route, durable exclusions
    and (for starts) current ownership and provisional claim. Supply the entire work's
    (status, reason) history, including the refusal being committed. At commit retain
    the admitting interval's activation bound even after handoff.
    """

    schedule: GraceSchedule
    eligible_at_utc: str
    status: str
    attempt_count: int
    attempt_outcomes: tuple[tuple[str, str | None], ...]
    authority_verified: bool
    limit: object
    activated_at_utc: str
    sampled_at_utc: str | None

    def _clock_fault(self) -> ClockFault | None:
        if self.sampled_at_utc is None:
            return "clock_unavailable"
        try:
            if utc_order(self.sampled_at_utc) < utc_order(self.activated_at_utc):
                return "before_activation"
        except SpineValidationError:
            return "clock_unavailable"
        return None

    def _limit_denial(self) -> LimitDenial | None:
        if self.limit is None:
            return "missing"
        if type(self.limit) is not int or self.limit < 1:
            return "invalid"
        return "spent" if self.attempt_count >= self.limit else None

    def _eligible(self) -> bool:
        return (
            self.authority_verified is True
            and type(self.attempt_count) is int
            and self.attempt_count == len(self.attempt_outcomes)
            and all(row == ("failed", _REFUSAL) for row in self.attempt_outcomes)
            and self.sampled_at_utc is not None
            and self.schedule.due_slot(self.sampled_at_utc) == self.eligible_at_utc
        )

    def after_refusal(self, *, attempted_at_utc: str, delay_seconds: object) -> RefusalDecision:
        """Resolve a newly proven refusal once. Scheduling never requires a retry to be due."""
        if self.status != "in_progress" or type(self.attempt_count) is not int or self.attempt_count < 1:
            raise SpineValidationError("stale_work_instance", "expected an in-progress grace attempt")
        fault = self._clock_fault()
        denial = self._limit_denial()
        if denial == "spent":
            return RefusalDecision("failed", "notification_retry_exhausted", None, fault)
        if fault is None and denial is None and self._eligible():
            due = grace_retry_due(attempted_at_utc, delay_seconds)
            if (
                due is not None
                and self.schedule.due_slot(attempted_at_utc) == self.eligible_at_utc
                and self.schedule.due_slot(due) == self.eligible_at_utc
            ):
                return RefusalDecision("eligible", _REFUSAL, due, None)
        return RefusalDecision("failed", "notification_retry_unavailable", None, fault)

    def start_denial(self, *, next_attempt_at_utc: str | None) -> ClockFault | LimitDenial | Literal["ineligible", "early"] | None:
        """Check first start or stored retry. Report a limit only on otherwise ready work."""
        if fault := self._clock_fault():
            return fault
        if self.status != "eligible" or not self._eligible() or self.sampled_at_utc is None:
            return "ineligible"
        if (next_attempt_at_utc is None) != (self.attempt_count == 0):
            return "ineligible"
        if next_attempt_at_utc is not None:
            try:
                # The stored retry is always a whole second. Only the trusted sample may be fractional.
                whole, _ = utc_order(next_attempt_at_utc)
                if whole != next_attempt_at_utc or self.schedule.due_slot(whole) != self.eligible_at_utc:
                    return "ineligible"
                if utc_order(self.sampled_at_utc) < (whole, ""):
                    return "early"
            except SpineValidationError:
                return "ineligible"
        return self._limit_denial()
