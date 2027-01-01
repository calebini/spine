"""Effective TZif transition and offset-bound helpers for Calendar v2."""

from __future__ import annotations

import io
from bisect import bisect_right
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from importlib import import_module
from typing import Any

from spine.web.read_contracts import read_error

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
FIRST = (datetime.min.replace(tzinfo=UTC) - EPOCH).days * 86400
STOP = FIRST + datetime.max.toordinal() * 86400


@lru_cache(maxsize=64)
def _rules(data: bytes) -> Any:
    try:
        return import_module("zoneinfo._zoneinfo").ZoneInfo.from_file(io.BytesIO(data))
    except (ImportError, AttributeError, ValueError, OverflowError):
        raise read_error("capacity_exceeded") from None


def _tail(rules: Any, start: int, stop: int, *, extrema: bool) -> set[int]:
    tail = rules._tz_after
    if start >= stop or not hasattr(tail, "transitions"):
        return set()
    first_year = (EPOCH + timedelta(seconds=start)).year
    last_year = (EPOCH + timedelta(seconds=stop - 1)).year
    if extrema:
        last_year = min(first_year + 400, last_year)
    points: set[int] = set()
    for year in range(first_year, last_year + 1):
        jan = (datetime(year, 1, 1, tzinfo=UTC) - EPOCH).days * 86400
        begin, end = tail.transitions(year)
        for t in (jan, begin - int(tail.std.utcoff.total_seconds()), end - int(tail.dst.utcoff.total_seconds())):
            if start <= t < stop:
                points.add(t)
    return points


def transitions(data: bytes, start: datetime, stop: datetime) -> list[datetime]:
    """Potential UTC offset transitions strictly inside (start, stop)."""
    rules = _rules(data)
    lo, hi = int((start - EPOCH).total_seconds()) + 1, int((stop - EPOCH).total_seconds())
    times = rules._trans_utc
    points = set(times[bisect_right(times, lo - 1) : bisect_right(times, hi - 1)])
    future = times[-1] + 1 if times else FIRST
    if lo <= future < hi:
        points.add(future)
    points.update(_tail(rules, max(lo, future), hi, extrema=False))
    return [EPOCH + timedelta(seconds=t) for t in sorted(points)]


@lru_cache(maxsize=64)
def offset_bounds(data: bytes) -> tuple[int, int]:
    """Minimum and maximum UTC offset in seconds across all effective TZif regimes."""
    rules = _rules(data)
    times = rules._trans_utc
    values = set()
    if times and times[0] > FIRST:
        values.add(rules._tti_before.utcoff)
    for i, t in enumerate(times):
        end = times[i + 1] if i + 1 < len(times) else t + 1
        if max(t, FIRST) < min(end, STOP):
            values.add(rules._ttinfos[i].utcoff)
    start = max(FIRST, times[-1] + 1) if times else FIRST
    if start < STOP:
        tail = rules._tz_after
        if hasattr(tail, "transitions"):
            for t in {start} | _tail(rules, start, STOP, extrema=True):
                year = (EPOCH + timedelta(seconds=t)).year
                info, _ = tail.get_trans_info_fromutc(t, year)
                values.add(info.utcoff)
        else:
            values.add(tail.utcoff)
    offsets = {int(value.total_seconds()) for value in values}
    if not offsets or min(offsets) <= -86400 or max(offsets) >= 86400:
        raise read_error("capacity_exceeded")
    return min(offsets), max(offsets)
