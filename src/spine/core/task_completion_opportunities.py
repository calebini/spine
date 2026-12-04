"""Pure bounded arithmetic for task-lifecycle reminders. Nothing here authorizes a send."""

import re
from collections.abc import Iterator, Mapping
from datetime import datetime, timedelta

from spine.core.errors import SpineValidationError
from spine.core.schedule import parse_scheduled_fact

_SECOND = timedelta(seconds=1)
_PRECISE = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]+))?Z")


def utc_order(value: str) -> tuple[str, str]:
    """Order clockTime by exact instant; never truncate sub-microsecond fractions."""
    m = _PRECISE.fullmatch(value) if isinstance(value, str) else None
    if m is None:
        raise SpineValidationError("invalid_request:clock", "expected a UTC instant")
    whole = m[1] + "Z"
    parse_scheduled_fact(whole, time_basis="instant_utc", field="clock")
    return whole, (m[2] or "").rstrip("0")


def opportunity_order(row: Mapping[str, object]) -> tuple[str, str]:
    return str(row["eligible_at_utc"]), str(row["notification_opportunity_id"])


def lifecycle_slots(
    *,
    start_at_utc: str,
    interval_seconds: str | int,
    cutoff_at_utc: str | None,
    range_start_utc: str,
    range_end_utc: str,
) -> Iterator[str]:
    """Seek S+nI directly. Partial seconds at either endpoint remain significant."""
    start = parse_scheduled_fact(start_at_utc, time_basis="instant_utc", field="start_at_utc")
    assert isinstance(start, datetime)
    if not re.fullmatch(r"[1-9][0-9]{0,7}", str(interval_seconds)) or not 60 <= int(interval_seconds) <= 31_557_600:
        raise SpineValidationError("invalid_request:interval_seconds", "invalid lifecycle cadence")
    interval = int(interval_seconds)

    def ceil_offset(bound: tuple[str, str]) -> int:
        dt = datetime.fromisoformat(bound[0])
        return (dt - start) // _SECOND + bool(bound[1])

    lo = max(0, ceil_offset(utc_order(range_start_utc)))
    hi = utc_order(range_end_utc)
    if cutoff_at_utc is not None:
        hi = min(hi, utc_order(cutoff_at_utc))
    # Never construct an out-of-domain datetime to test the loop condition.
    for offset in range(((lo + interval - 1) // interval) * interval, ceil_offset(hi), interval):
        yield (start + timedelta(seconds=offset)).isoformat(timespec="seconds").replace("+00:00", "Z")
