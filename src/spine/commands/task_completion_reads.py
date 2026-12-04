"""Private successor read path. No selector registration or transport entrypoint."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from spine.commands.context import CommandContext
from spine.core.errors import SpineValidationError


@contextmanager
def schedule_read_snapshot(db: sqlite3.Connection) -> Iterator[None]:
    """Keep the representability check, item version, totals and pages consistent."""
    if db.in_transaction:
        yield  # Never finish a caller's write or read transaction.
        return
    db.execute("BEGIN")
    try:
        yield
    finally:
        db.rollback()


def show(context: CommandContext, request: Mapping[str, Any]) -> dict[str, Any]:
    from spine.commands.core import _handle_schedule_show, _validation_error

    try:
        with schedule_read_snapshot(context.ledger):
            return _handle_schedule_show(request, context, lifecycle_reader=True)
    except SpineValidationError as exc:
        return _validation_error("schedule.show", exc)
