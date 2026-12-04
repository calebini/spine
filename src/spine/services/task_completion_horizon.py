"""Bounded schema-22 planning for lifecycle reminders and their finite siblings."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

from spine.core.command_context import CommandContext
from spine.core.errors import SpineValidationError
from spine.services.scheduling_cycle import SchedulingCycleResult, scheduler_actor, utc, utc_text


@dataclass(frozen=True)
class _Page:
    item: str
    version: int
    end: str
    window_start: str
    continuing: bool
    slots_after: tuple[str, str] | None
    work_after: tuple[int, str, str] | None


def has_task_completion_catalog(db: sqlite3.Connection) -> bool:
    """Any authored stream has at least one immutable active policy revision.

    The historical check intentionally survives retirement; the schema-22
    active-stream partial index avoids scanning the frozen finite catalog.
    """
    return db.execute(
        "SELECT 1 FROM notification_policies WHERE target_anchor_role='task_lifecycle' AND status='active' LIMIT 1"
    ).fetchone() is not None


def _next_item(db: sqlite3.Connection, after: str, start: str, end: str) -> sqlite3.Row | None:
    # Seek the next key in each existing index; do not inventory every item
    # or reconstruct policy ancestry just to choose one planning candidate.
    return db.execute(
        """SELECT i.item_id,i.current_version FROM coordination_items i
           WHERE i.item_id=(
               SELECT item_id FROM (
                   SELECT * FROM (SELECT p.item_id FROM notification_policies p
                       JOIN coordination_items c ON c.item_id=p.item_id AND c.current_version=p.version
                       JOIN notification_schedules s ON s.policy_id=p.policy_id
                       JOIN task_details t ON t.item_id=c.item_id AND t.version=c.current_version
                       WHERE p.item_id>? AND p.target_anchor_role='task_lifecycle'
                         AND c.status='active' AND t.task_status='open' AND
                         ((p.status='active' AND s.start_at_utc<? AND (s.cutoff_at_utc IS NULL OR s.cutoff_at_utc>?))
                          OR EXISTS (SELECT 1 FROM notification_policies f
                              WHERE f.item_id=p.item_id AND f.version=p.version
                                AND f.status='active' AND f.target_anchor_role!='task_lifecycle'))
                       ORDER BY p.item_id LIMIT 1)
                   UNION ALL
                   SELECT * FROM (SELECT w.item_id FROM work_instances w
                       WHERE w.item_id>? AND w.work_kind='notification_reminder'
                         AND (w.work_origin_policy_id IS NOT NULL OR EXISTS (
                             SELECT 1 FROM coordination_items i JOIN notification_policies p
                             ON p.item_id=i.item_id AND p.version=i.current_version
                             WHERE i.item_id=w.item_id AND p.target_anchor_role='task_lifecycle'))
                         AND w.status='eligible' AND w.attempt_count=0 AND NOT EXISTS
                         (SELECT 1 FROM side_effect_attempts a WHERE a.work_instance_id=w.work_instance_id)
                       ORDER BY w.item_id LIMIT 1)
               ) ORDER BY item_id LIMIT 1)""",
        (after, end, start, after),
    ).fetchone()


class TaskCompletionHorizon:
    """Keep only one unfinished page in memory; losing it never authorizes a send."""

    def __init__(self) -> None:
        self._after_item = ""
        self._page: _Page | None = None

    def reconcile(
        self,
        db: sqlite3.Connection,
        *,
        evaluated_at_utc: str,
        horizon_seconds: int,
        max_items: int,
        now: Callable[[], str],
        page_size: int = 1000,
        actor_subject_id: str | None = None,
        activation_at_utc: str | None = None,
    ) -> SchedulingCycleResult:
        from spine.services.task_completion_materialization import materialize

        if not 1 <= horizon_seconds <= 31_622_400 or max_items < 1 or not 1 <= page_size <= 1000:
            raise SpineValidationError("invalid_materialization_horizon", "invalid horizon or page budget")
        try:
            end = utc_text(utc(evaluated_at_utc) + timedelta(seconds=horizon_seconds))
        except (OverflowError, ValueError) as exc:
            raise SpineValidationError("invalid_materialization_horizon", "unrepresentable evaluation range") from exc
        actor = actor_subject_id or scheduler_actor(db)
        if actor is None:
            return SchedulingCycleResult(0, 0, ({"reason_code": "scheduler_actor_unavailable"},))
        context = CommandContext(ledger=db, transport_metadata={"automatic_scheduler": True})
        scanned = repaired = 0
        failures: list[dict[str, object]] = []
        while scanned < max_items:
            page = self._page
            if page is not None:
                # The cursor is a traversal hint, never a proof of current
                # item version, timing, route, coverage or absence of attempts.
                current = db.execute("SELECT current_version FROM coordination_items WHERE item_id=?", (page.item,)).fetchone()
                if current is None or current[0] != page.version or evaluated_at_utc >= page.end:
                    self._after_item, self._page = page.item, None
                    continue
                item, version = page.item, page.version
            else:
                row = _next_item(db, self._after_item, evaluated_at_utc, end)
                if row is None:
                    self._after_item = ""
                    # Restart a new sweep immediately only if this call hasn't
                    # visited anything (avoid processing small catalogs twice).
                    if scanned or (row := _next_item(db, "", evaluated_at_utc, end)) is None:
                        break
                item, version = row
            # Finish a bounded sweep instead of chasing a receding horizon.
            # A subsequent sweep will inspect the new tail at its original phase.
            sweep_end = end if page is None else min(end, page.end)
            # Only finite siblings use grace. Lifecycle work still applies the
            # later trusted creation floor inside the writer transaction.
            grace = db.execute(
                """SELECT coalesce(max(late_grace_seconds),0) FROM notification_policies
                   WHERE item_id=? AND version=? AND status='active'
                     AND target_anchor_role!='task_lifecycle' AND late_handling_kind='deliver_within'""",
                (item, version),
            ).fetchone()[0]
            try:
                start = page.window_start if page is not None else utc_text(utc(evaluated_at_utc) - timedelta(seconds=grace))
                # A full-year lookahead plus a finite sibling's lookback can
                # exceed the single-range contract. Page the time range too.
                window = min(utc(sweep_end) - utc(start), timedelta(days=366))
                page_end = utc_text(utc(start) + window)
            except (ValueError, OverflowError):
                failures.append({"item_id": item, "operation": "materialize", "error": {"code": "invalid_materialization_horizon"}})
                self._after_item, self._page = item, None
                scanned += 1
                continue
            result = materialize(
                context,
                {
                    "contract_version": "spine.notification-work-materialize.v2",
                    "item_id": item,
                    "target_version": str(version),
                    "command_id": f"tc-plan-{uuid4().hex}",
                    "actor_subject_id": actor,
                    "materialized_at_utc": evaluated_at_utc,
                    "range_start_utc": start,
                    "range_end_utc": page_end,
                    "limit": str(page_size),
                },
                now=now,
                automatic=True,
                activation_at_utc=activation_at_utc,
                automatic_after=page.slots_after if page else None,
                cleanup_after=page.work_after if page else None,
                skip_opportunities=page is not None and page.continuing and page.slots_after is None,
                skip_cleanup=page is not None and page.continuing and page.work_after is None,
            )
            scanned += 1
            if result["ok"]:
                repaired += int(result["changed"])
                if result["_next_after"] is not None or result["_cleanup_after"] is not None:
                    self._page = _Page(item, version, sweep_end, start, True, result["_next_after"], result["_cleanup_after"])
                    break
                if page_end < sweep_end:
                    self._page = _Page(item, version, sweep_end, page_end, False, None, None)
                    break
            else:
                failures.append({"item_id": item, "operation": "materialize", "error": result["error"]})
            self._after_item, self._page = item, None
        return SchedulingCycleResult(scanned, repaired, tuple(failures))
