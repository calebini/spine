"""Time rules for opt-in lifecycle grace. Authority and durable history belong to the caller."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta

from spine.core.errors import SpineValidationError
from spine.core.schedule import parse_scheduled_fact
from spine.core.task_completion_opportunities import lifecycle_slots, utc_order

_SECOND = timedelta(seconds=1)
_MAX_RANGE = timedelta(days=366)


def _utc(value: datetime) -> str:
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass(frozen=True, slots=True)
class GraceSchedule:
    """Normalized cadence and the effective instant of its uninterrupted policy origin."""

    start_at_utc: str
    interval_seconds: int
    grace_seconds: int
    origin_effective_at_utc: str
    cutoff_at_utc: str | None = None

    def __post_init__(self) -> None:
        parse_scheduled_fact(self.start_at_utc, time_basis="instant_utc", field="start_at_utc")
        utc_order(self.origin_effective_at_utc)
        if self.cutoff_at_utc is not None:
            parse_scheduled_fact(self.cutoff_at_utc, time_basis="instant_utc", field="cutoff_at_utc")
            if self.cutoff_at_utc <= self.start_at_utc:
                raise SpineValidationError("invalid_request:cutoff_at_utc", "cutoff must follow start")
        if type(self.interval_seconds) is not int or not 60 <= self.interval_seconds <= 31_557_600:
            raise SpineValidationError("invalid_request:interval_seconds", "invalid lifecycle cadence")
        if type(self.grace_seconds) is not int or not 1 <= self.grace_seconds <= 31_557_600:
            raise SpineValidationError("invalid_request:grace_seconds", "invalid lifecycle grace")

    def due_slot(self, sample: str) -> str | None:
        """Find the latest due tick globally, before applying range, history or routing."""
        whole, fraction = utc_order(sample)
        if whole < self.start_at_utc or (self.cutoff_at_utc is not None and whole >= self.cutoff_at_utc):
            return None
        at = datetime.fromisoformat(whole)
        elapsed = (at - datetime.fromisoformat(self.start_at_utc)) // _SECOND
        age = elapsed % self.interval_seconds
        # A nonzero fraction matters exactly at the inclusive whole-second grace boundary.
        if age > self.grace_seconds or (age == self.grace_seconds and fraction):
            return None
        slot = _utc(at - timedelta(seconds=age))
        return slot if (slot, "") >= utc_order(self.origin_effective_at_utc) else None

    def planning_ranges(self, *, evaluated_at_utc: str, horizon_seconds: int) -> tuple[tuple[str, str], ...]:
        """Bound an automatic sweep. Split out recovery only if extending the horizon would exceed 366 days."""
        evaluation = parse_scheduled_fact(evaluated_at_utc, time_basis="instant_utc", field="evaluated_at_utc")
        assert isinstance(evaluation, datetime)
        if type(horizon_seconds) is not int or not 1 <= horizon_seconds <= _MAX_RANGE // _SECOND:
            raise SpineValidationError("invalid_materialization_horizon", "invalid horizon")
        try:
            end = evaluation + timedelta(seconds=horizon_seconds)
        except OverflowError as exc:
            raise SpineValidationError("invalid_materialization_horizon", "unrepresentable evaluation range") from exc
        start = self.due_slot(evaluated_at_utc) or evaluated_at_utc
        lower = datetime.fromisoformat(start)
        if end - lower > _MAX_RANGE:
            return (start, _utc(lower + _SECOND)), (evaluated_at_utc, _utc(end))
        return ((start, _utc(end)),)

    def slots(self, *, range_start_utc: str, range_end_utc: str, evaluated_at_utc: str, trusted_at_utc: str) -> Iterator[str]:
        """Yield at most one recovery followed by future slots. Reads supply evaluation as both clocks."""
        lo, hi = utc_order(range_start_utc), utc_order(range_end_utc)
        span = datetime.fromisoformat(hi[0]) - datetime.fromisoformat(lo[0])
        if lo >= hi or span > _MAX_RANGE or (span == _MAX_RANGE and hi[1] > lo[1]):
            raise SpineValidationError("invalid_request:range_end_utc", "expected a positive range of at most 366 days")
        evaluation = max(trusted_at_utc, evaluated_at_utc, key=utc_order)
        due = self.due_slot(trusted_at_utc)
        if due is not None and lo <= (due, "") < hi and self.due_slot(evaluation) == due:
            yield due
        floor = max(range_start_utc, evaluation, self.origin_effective_at_utc, key=utc_order)
        for slot in lifecycle_slots(
            start_at_utc=self.start_at_utc,
            interval_seconds=self.interval_seconds,
            cutoff_at_utc=self.cutoff_at_utc,
            range_start_utc=floor,
            range_end_utc=range_end_utc,
        ):
            if slot != due:  # A slot exactly at the sample already went through both clock checks.
                yield slot


def grace_retry_due(attempted_at_utc: str, delay_seconds: object) -> str | None:
    """Apply the delay to the recorded whole second of this admission, never to the refusal time."""
    if type(delay_seconds) is not int or delay_seconds <= 0:
        return None
    try:
        whole, _ = utc_order(attempted_at_utc)
        return _utc(datetime.fromisoformat(whole) + timedelta(seconds=delay_seconds))
    except (SpineValidationError, OverflowError):
        return None
