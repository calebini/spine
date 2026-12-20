"""Lifecycle materialization for explicit commands and automatic planning; never sends."""

from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from spine.core.command_context import CommandContext
from spine.core.command_errors import validation_error
from spine.core.command_facts import derived_id, receipt_id, semantic_request
from spine.core.errors import SpineValidationError
from spine.core.notification_cursor import notification_limit
from spine.core.request_values import check_fields, required_str, timestamp
from spine.core.task_completion_opportunities import opportunity_order, utc_order
from spine.ledger.command_evidence import command_receipt, compatible_replay, insert_audit, insert_command_receipt, write_identity
from spine.ledger.common import require_utc_z
from spine.ledger.item_reads import hydrated_item
from spine.ledger.notification_targets import current_notification_target_snapshots
from spine.ledger.notifications import NotificationPolicyResolver, load_current_notification_policies, notification_work_stale_reason
from spine.ledger.recurrence import load_current_recurrence_set
from spine.ledger.task_completion_history import SlotHistory
from spine.ledger.transactions import LedgerConnection
from spine.services.task_completion_opportunities import read_opportunities
from spine.services.task_completion_work import cancel, lifecycle_work_stale_reason, select_work

COMMAND = "notification_work.materialize"
SELECTOR = "spine.notification-work-materialize.v2"
_FIELDS = {
    "command_id",
    "actor_subject_id",
    "item_id",
    "target_version",
    "materialized_at_utc",
    "contract_version",
    "notification_intent_id",
    "notification_opportunity_ids",
    "range_start_utc",
    "range_end_utc",
    "limit",
}


def trusted_clock() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _cleanup(db, item, policies, resolver, start, end, *, limit, automatic, after, at, sampled, activation):
    history = SlotHistory(resolver)
    finite = [p for p in policies if p["target"]["anchor_role"] != "task_lifecycle"]
    finite_targets = None
    cancelled = []
    next_key = None
    if automatic:
        # A page may contain terminal or protected rows: charge for examining
        # them too. Resume by the complete ordering of the item-first index.
        rows = db.execute(
            """SELECT * FROM work_instances INDEXED BY work_instances_item_version_status_idx
               WHERE item_id=? AND (item_version,status,work_instance_id)>(?,?,?)
               ORDER BY item_version,status,work_instance_id LIMIT ?""",
            (item["item_id"], *(after or (0, "", "")), limit + 1),
        ).fetchall()
        if len(rows) > limit:
            rows.pop()
            next_key = rows[-1]["item_version"], rows[-1]["status"], rows[-1]["work_instance_id"]
    else:
        rows = db.execute(
            """SELECT * FROM work_instances WHERE item_id=? AND work_kind='notification_reminder'
               AND status='eligible' AND attempt_count=0 AND eligible_at_utc>=? AND eligible_at_utc<?
               ORDER BY work_instance_id""",
            (item["item_id"], start, end),
        )
    for row in rows:
        if (
            row["status"] != "eligible"
            or row["attempt_count"]
            or not row["notification_policy_id"]
            or db.execute("SELECT 1 FROM side_effect_attempts WHERE work_instance_id=? LIMIT 1", (row["work_instance_id"],)).fetchone()
        ):
            continue
        policy = resolver.resolve(row["notification_policy_id"])
        if row["target_anchor_role"] == "task_lifecycle":
            reason = lifecycle_work_stale_reason(
                db, item=item, work=row, policy=policy, history=history, sampled_at_utc=sampled, activation_at_utc=activation
            )
        elif start <= row["eligible_at_utc"] < end:
            if finite_targets is None:
                finite_targets = current_notification_target_snapshots(
                    db,
                    item=item,
                    policies=finite,
                    recurrence=load_current_recurrence_set(db, item_id=item["item_id"]),
                    range_start_utc=start,
                    range_end_utc=end,
                )
            reason = notification_work_stale_reason(db, item=item, work=row, policy=policy, valid_targets=finite_targets)
        else:
            continue
        if reason is not None:
            cancel(db, row["work_instance_id"], reason=reason, at=at)
            cancelled.append(row["work_instance_id"])
    return cancelled, next_key


def apply_materialization(
    db: LedgerConnection,
    *,
    item_id: str,
    evaluated_at_utc: str,
    range_start_utc: str,
    range_end_utc: str,
    limit: int,
    now: Callable[[], str],
    automatic: bool = False,
    require_complete: bool = True,
    notification_intent_id: str | None = None,
    explicit_ids: list[str] | None = None,
    automatic_after: tuple[str, str] | None = None,
    cleanup_after: tuple[int, str, str] | None = None,
    skip_opportunities: bool = False,
    skip_cleanup: bool = False,
    activation_at_utc: str | None = None,
) -> dict[str, Any]:
    """Apply the bounded selection in the outer writer's transaction. No nested audit/receipt."""
    if not isinstance(db, LedgerConnection) or not db.in_transaction or not db._command_write:
        raise SpineValidationError("environment_failure:creation_clock", "materialization requires an owned serialized write")
    if not automatic and any((automatic_after, cleanup_after, skip_opportunities, skip_cleanup, activation_at_utc)):
        raise SpineValidationError("environment_failure:materialization", "automatic traversal state is not a request option")
    if not 1 <= limit <= 1000:
        raise SpineValidationError("invalid_request:materialization.limit", "limit must be in 1..1000")
    for value in (evaluated_at_utc, range_start_utc, range_end_utc):
        require_utc_z("request timestamp", value)
    span = datetime.fromisoformat(range_end_utc) - datetime.fromisoformat(range_start_utc)
    if not timedelta() < span <= timedelta(days=366):
        raise SpineValidationError("invalid_request:range_end_utc", "bounded range required")
    item = hydrated_item(db, item_id)
    if item["item_type"] != "task":
        raise SpineValidationError("wrong_item_type:item_id", "task required")
    if item["status"] != "active" and not automatic:
        raise SpineValidationError("archived_item", "archived items are immutable")
    try:
        sampled = now()
        utc_order(sampled)
    except Exception as exc:
        raise SpineValidationError("environment_failure:creation_clock", "trusted UTC sample unavailable") from exc
    floor = max((range_start_utc, evaluated_at_utc, sampled), key=utc_order)
    selected = []
    next_after = None
    if not skip_opportunities:
        page = read_opportunities(
            CommandContext(ledger=db),
            {
                "contract_version": "spine.notification-opportunities.v2",
                "item_id": item_id,
                "evaluated_at_utc": evaluated_at_utc,
                "range_start_utc": range_start_utc,
                "range_end_utc": range_end_utc,
                "limit": str(limit),
                **({"notification_intent_id": notification_intent_id} if notification_intent_id is not None else {}),
            },
            lifecycle_floor_utc=floor,
            actionable_only=True,
            after=automatic_after,
        )
        if not page["ok"]:
            err = page["error"]
            raise SpineValidationError(err["code"] + (":" + err["field"] if err.get("field") else ""), err["message"])
        selected = page["opportunities"]
        if page["has_more"]:
            if require_complete and not automatic:
                raise SpineValidationError("invalid_request:materialization.limit", "Complete selected set exceeds limit")
            next_after = opportunity_order(selected[-1])
        if explicit_ids is not None:
            wanted = set(explicit_ids)
            selected = [op for op in selected if op["notification_opportunity_id"] in wanted]
            if len(selected) != len(wanted):
                raise SpineValidationError(
                    "semantic_conflict:notification_opportunity_ids", "requested opportunity is not actionable on this page"
                )
    policies = load_current_notification_policies(db, item_id=item_id)
    resolver = NotificationPolicyResolver(db, policies)
    cancelled, next_cleanup = (
        ([], None)
        if skip_cleanup
        else _cleanup(
            db,
            item,
            policies,
            resolver,
            range_start_utc,
            range_end_utc,
            limit=limit,
            automatic=automatic,
            after=cleanup_after,
            at=evaluated_at_utc,
            sampled=sampled,
            activation=activation_at_utc,
        )
    )
    created: list[str] = []
    retained: list[str] = []
    protected = []
    mappings = []
    for op in selected:
        work_id, predecessor = select_work(
            db,
            item=item,
            opportunity=op,
            resolver=resolver,
            at=evaluated_at_utc,
            sampled=sampled,
            cancelled=cancelled,
            created=created,
            retained=retained,
        )
        if predecessor is not None:
            protected.append(
                {"notification_opportunity_id": op["notification_opportunity_id"], "predecessor_work_instance_id": predecessor}
            )
        else:
            mappings.append(
                {
                    **{
                        k: op[k]
                        for k in ("notification_policy_id", "notification_intent_id", "notification_opportunity_id", "eligible_at_utc")
                    },
                    "work_instance_id": work_id,
                }
            )
    ids = [op["notification_opportunity_id"] for op in selected]
    if cancelled:
        effect = "notification_work_reconciled" if created or retained else "notification_work_cancelled_only"
    elif created:
        effect = "notification_work_created"
    elif protected:
        effect = "notification_work_selection_protected"
    elif retained:
        effect = "notification_work_all_retained"
    else:
        effect = "notification_work_zero_selected"
    return {
        "selected_opportunity_ids": ids,
        "opportunity_work": mappings,
        "creation_clock": {
            "supplied_at_utc": evaluated_at_utc,
            "trusted_at_utc": sampled,
            "effective_floor_utc": floor,
            "selected_notification_opportunity_ids": ids,
            "protected_slots": protected,
        },
        "created_work_instance_ids": sorted(created),
        "retained_work_instance_ids": sorted(retained),
        "cancelled_work_instance_ids": sorted(cancelled),
        "effect": effect,
        "changed": bool(created or cancelled),
        "_next_after": next_after,
        "_cleanup_after": next_cleanup,
    }


class _Preview(Exception):
    def __init__(self, response: dict[str, Any]):
        self.response = response


def materialize(
    context: CommandContext,
    request: Mapping[str, Any],
    *,
    now: Callable[[], str] = trusted_clock,
    automatic: bool = False,
    automatic_after: tuple[str, str] | None = None,
    cleanup_after: tuple[int, str, str] | None = None,
    skip_opportunities: bool = False,
    skip_cleanup: bool = False,
    activation_at_utc: str | None = None,
) -> dict[str, Any]:
    """Private direct/automatic owner. A hypothetical fresh command rolls back its entire unit."""
    db = context.ledger
    try:
        if not isinstance(db, LedgerConnection) or db.in_transaction:
            raise SpineValidationError("environment_failure:materialization", "idle ledger required")
        check_fields(COMMAND, request, _FIELDS)
        if request.get("contract_version") != SELECTOR:
            raise SpineValidationError("unsupported_contract_version:contract_version", "materialization v2 required")
        with db.atomic_command():
            cmd, actor, at = write_identity(db, COMMAND, request, "materialized_at_utc")
            item_id = required_str(request, "item_id")
            version = request.get("target_version")
            if not isinstance(version, str) or not version.isascii() or not version.isdecimal() or version.startswith("0"):
                raise SpineValidationError("invalid_request:target_version", "canonical positive version required")
            intent = required_str(request, "notification_intent_id") if "notification_intent_id" in request else None
            limit_value = request.get("limit")
            if not isinstance(limit_value, str) or not limit_value.isascii() or not limit_value.isdecimal() or len(limit_value) > 4:
                raise SpineValidationError("invalid_request:limit", "decimal string limit required")
            limit = notification_limit(limit_value)
            start = timestamp(request, "range_start_utc")
            end = timestamp(request, "range_end_utc")
            explicit = request.get("notification_opportunity_ids")
            if "notification_opportunity_ids" in request and (
                not isinstance(explicit, list)
                or not 1 <= len(explicit) <= limit
                or not all(isinstance(s, str) and s for s in explicit)
                or len(set(explicit)) != len(explicit)
            ):
                raise SpineValidationError("invalid_request:notification_opportunity_ids", "bounded unique opportunity IDs required")
            semantic = {"request": semantic_request(COMMAND, cmd, actor, at, request, _FIELDS)}
            replay = compatible_replay(db, COMMAND, cmd, semantic)
            if replay is not None:
                return {
                    "ok": True,
                    "command": COMMAND,
                    **replay["result_identity_facts"],
                    **({"_next_after": None, "_cleanup_after": None} if automatic else {}),
                }
            current = db.execute("SELECT current_version FROM coordination_items WHERE item_id=?", (item_id,)).fetchone()
            if current is None:
                raise SpineValidationError("item_not_found", "task not found")
            if str(current[0]) != version:
                raise SpineValidationError("stale_version:target_version", "target version is not current")
            result = apply_materialization(
                db,
                item_id=item_id,
                evaluated_at_utc=at,
                range_start_utc=start,
                range_end_utc=end,
                limit=limit,
                now=now,
                automatic=automatic,
                require_complete=False,
                notification_intent_id=intent,
                explicit_ids=explicit,
                automatic_after=automatic_after,
                cleanup_after=cleanup_after,
                skip_opportunities=skip_opportunities,
                skip_cleanup=skip_cleanup,
                activation_at_utc=activation_at_utc,
            )
            facts = {
                "command_receipt_id": receipt_id(COMMAND, cmd),
                "response_contract": SELECTOR,
                "item_type": "task",
                "item_id": item_id,
                "target_version": version,
                "current_version": version,
                "materialized_at_utc": at,
                "range_start_utc": start,
                "range_end_utc": end,
                "limit": str(limit),
                **({"notification_intent_id": intent} if intent else {}),
                "selected_notification_opportunity_ids": result["selected_opportunity_ids"],
                **{
                    k: result[k]
                    for k in (
                        "created_work_instance_ids",
                        "retained_work_instance_ids",
                        "cancelled_work_instance_ids",
                        "changed",
                        "effect",
                        "creation_clock",
                    )
                },
            }
            if result["changed"]:
                facts["audit_id"] = derived_id(COMMAND, cmd, "audit", "/")
                insert_audit(db, facts["audit_id"], item_id, COMMAND, actor, at, facts)
            if result["changed"] or not automatic:
                receipt = command_receipt(
                    command=COMMAND,
                    command_id=cmd,
                    actor_subject_id=actor,
                    action_timestamp_utc=at,
                    effect=result["effect"],
                    item_id=item_id,
                    target_version=version,
                    semantic_facts=semantic,
                    result_identity_facts=facts,
                )
                insert_command_receipt(db, receipt)
            response = {"ok": True, "command": COMMAND, **facts}
            if automatic:
                response.update({k: result[k] for k in ("_next_after", "_cleanup_after")})
                if not result["changed"]:
                    response.pop("command_receipt_id")
            if context.dry_run:
                raise _Preview(response)
            return response
    except _Preview as preview:
        return preview.response
    except SpineValidationError as exc:
        return validation_error(COMMAND, exc)
