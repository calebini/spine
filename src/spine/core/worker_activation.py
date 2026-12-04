"""Transient evidence for skip-on-recovery delivery; never persisted or caller-supplied."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import RLock
from typing import NoReturn
from uuid import uuid4

from spine.core.errors import SpineValidationError
from spine.core.task_completion_opportunities import utc_order


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _deny() -> NoReturn:
    raise SpineValidationError("stale_work_instance", "lifecycle dispatch is not active for this selection")


@dataclass(frozen=True, eq=False)
class ActiveInterval:
    identity: str
    activated_at_utc: str
    _owner: WorkerActivation = field(repr=False)

    def sample(self) -> str:
        with self.hold():
            return self._owner._sample()

    @contextmanager
    def hold(self) -> Iterator[None]:
        """Serialize interval invalidation against the final check, INSERT, and COMMIT."""
        with self._owner._lock:
            if self._owner._current is not self:
                _deny()
            yield


_selection: ContextVar[tuple[ActiveInterval, str] | None] = ContextVar("spine_lifecycle_selection", default=None)


class WorkerActivation:
    def __init__(self, now: Callable[[], str] = _now):
        self._now = now
        self._lock = RLock()
        self._current: ActiveInterval | None = None

    def _sample(self) -> str:
        try:
            value = self._now()
            sample = utc_order(value)
            if self._current is not None and sample < utc_order(self._current.activated_at_utc):
                raise ValueError("clock predates observed activation")
            return value
        except Exception as exc:
            # An observed period without a trusted clock ends this interval.
            # A later healthy observation must establish a new identity.
            self._current = None
            raise SpineValidationError("stale_work_instance", "trusted lifecycle worker clock unavailable") from exc

    @property
    def current(self) -> ActiveInterval | None:
        with self._lock:
            return self._current

    def activate(self) -> ActiveInterval:
        with self._lock:
            self._current = None  # A failed new observation must never revive the old interval.
            self._current = ActiveInterval(uuid4().hex, self._sample(), self)
            return self._current

    def ensure_active(self) -> ActiveInterval:
        with self._lock:
            return self._current or self.activate()

    def deactivate(self) -> None:
        with self._lock:
            self._current = None

    @contextmanager
    def bind(self, identity: object, activated_at_utc: object, work_instance_id: str) -> Iterator[None]:
        current = self.current
        if current is None or (current.identity, current.activated_at_utc) != (identity, activated_at_utc):
            _deny()
        token = _selection.set((current, work_instance_id))
        try:
            yield
        finally:
            _selection.reset(token)


def selected_interval(work_instance_id: str) -> ActiveInterval:
    selected = _selection.get()
    if selected is None or selected[1] != work_instance_id:
        _deny()
    return selected[0]
