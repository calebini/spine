"""Subject-local previews and v6 create. The ledger, not the preview, owns admission."""

import hmac
from dataclasses import asdict, replace
from typing import Any

from spine.commands import core, people_candidate
from spine.commands.context import CommandContext
from spine.commands.facet_runtime import install_budget
from spine.commands.people_runtime import PeopleBudget
from spine.commands.subject_timezone_access import now_utc, selected_permissions
from spine.commands.subject_timezone_admission import Admission, denied
from spine.commands.subject_timezone_keys import preview_guard
from spine.commands.subject_timezone_package import check_public, validate
from spine.commands.subject_timezone_resolution import authorize_scope
from spine.core.canonical_json import canonical_json_bytes
from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json
from spine.ledger import subject_timezone_resolutions as evidence
from spine.ledger import trusted_agent_timezone_evidence as links
from spine.ledger.people import read_people_snapshot
from spine.ledger.subject_timezone_reads import inconsistent, preference
from spine.ledger.transactions import LedgerConnection
from spine.services.people_authoring import PeopleAuthoring
from spine.services.primary_locations import normalize_primary_location
from spine.services.rendering_authoring import RenderingAuthoring
from spine.services.subject_timezone_resolution import Resolution, resolve_basis

_CREATE = "schedule.create"
_API = "spine.subject-timezones.v1"
_VERSION = "spine.schedule-create.v6"


def _intent(request: dict[str, Any]) -> dict[str, Any]:
    facts = core._schedule_semantic_request(
        request["command_id"], request["actor_subject_id"], request["created_at_utc"], request, set(request)
    )
    if "primary_location" in request["item"]:
        facts["item"]["primary_location"] = dict(
            normalize_primary_location(request["item"]["primary_location"], field="item.primary_location")
        )
    return facts


def _conflict() -> SpineValidationError:
    return SpineValidationError("command_id_conflict", "Command identity conflict.")


def _stale() -> SpineValidationError:
    return SpineValidationError("stale_preview", "Resolve again before continuing.")


def _identity(db: LedgerConnection, caller: Admission, at: str) -> dict[str, Any]:
    permission = selected_permissions(db, caller.access, caller.account_id, at)
    identity: dict[str, Any] = {"subject_id": caller.access.actor_subject_id}
    if permission is not None:
        identity.update({k: str(permission.identity[k]) for k in ("account_id", "binding_id", "binding_revision")})
        identity["create_owner"] = caller.create_owner
    return identity


def _authorize(db: LedgerConnection, caller: Admission, request: dict[str, Any], budget: PeopleBudget, at: str) -> Any:
    subjects = tuple(next(iter(request["people"].values())))
    authorize_scope(
        db, request["scheduled_time"]["subject_id"], caller.access, caller.account_id, caller.create_owner, subjects, budget, at
    )
    if caller.account_id is None:
        return None

    # Use the same prospective owner, route and catalog rules as a protected
    # create. This does not register v6 with the web transport.
    from spine.web.people_schedule_service import PeopleSchedulePermissions
    from spine.web.service import WebService

    scope = caller.create_owner
    if not scope:
        raise denied()
    selected = PeopleSchedulePermissions(db, caller.account_id, at, budget)
    selected.prospective = {
        **scope,
        "owner_subject_id": scope.get("owner_subject_id"),
        "owner_group_id": scope.get("owner_group_id"),
        "item_id": core._derived_id(_CREATE, request["command_id"], "item", "/item"),
        "creator_entitlement_subject_id": selected.subject,
        "current_revision": 1,
    }
    WebService.request_references(selected, request, scope)
    return selected


def _link(db: LedgerConnection, caller: Admission, principal: dict[str, Any], receipt: dict[str, Any], selected: Any) -> None:
    if selected is None:
        return
    scope = principal["create_owner"]
    db.execute(
        """INSERT INTO web_receipt_links(
           command_receipt_id,command_id,account_id,subject_id,binding_id,binding_revision,
           identity_basis,access_epoch,api_version,registry_version,owner_kind,owner_subject_id,
           owner_group_id,semantic_envelope_hash) VALUES(?,?,?,?,?,?,'self_selected',?,?,?,?,?,?,?)""",
        (
            receipt["command_receipt_id"],
            receipt["command_id"],
            caller.account_id,
            principal["subject_id"],
            principal["binding_id"],
            principal["binding_revision"],
            selected.identity["access_epoch"],
            _API,
            _VERSION,
            scope["owner_kind"],
            scope.get("owner_subject_id"),
            scope.get("owner_group_id"),
            hash_canonical_json({"principal": principal, "intent": receipt["semantic_facts_hash"]}),
        ),
    )


def _prior(db: LedgerConnection, caller: Admission, command_id: str, principal: dict[str, Any], at: str) -> dict[str, Any] | None:
    """No compatibility test or new-use check until the original result is disclosable."""
    if links.is_agent_receipt(db, command_id):
        raise denied()
    row = db.execute(
        "SELECT command,command_receipt_id,actor_subject_id,item_id FROM command_receipts WHERE command_id=?", (command_id,)
    ).fetchone()
    if row is None:
        return None
    if row["actor_subject_id"] != caller.access.actor_subject_id:
        raise denied()
    if row["command"] != _CREATE:
        check = caller.access.disclose_other
        if check is None or check(db, command_id, row["actor_subject_id"]) is not True:
            raise denied()
        raise _conflict()
    link = db.execute("SELECT * FROM web_receipt_links WHERE command_id=?", (command_id,)).fetchone()
    selected = selected_permissions(db, caller.access, caller.account_id, at)
    if selected is None:
        if link is not None:
            raise denied()
    else:
        if (
            link is None
            or link["api_version"] != _API
            or link["registry_version"] != _VERSION
            or link["command_receipt_id"] != row["command_receipt_id"]
            or any(str(link[k]) != principal[k] for k in ("account_id", "subject_id", "binding_id", "binding_revision"))
        ):
            raise denied()
        selected.item(row["item_id"])
    prior = people_candidate._stored_receipt(db, command_id)
    if prior is None:
        raise denied()
    if selected is not None:
        selected.references(prior["result_identity_facts"])
        if link["semantic_envelope_hash"] != hash_canonical_json({"principal": principal, "intent": prior["semantic_facts_hash"]}):
            raise denied()
    if prior["semantic_facts"].get("contract_version") != _VERSION:
        raise _conflict()
    return prior


def _verify(db: LedgerConnection, receipt: dict[str, Any]) -> None:
    facts = receipt["result_identity_facts"]
    check_public(facts)
    if hash_canonical_json(receipt["semantic_facts"]) != receipt["semantic_facts_hash"] or not core._schedule_create_evidence_matches(
        db, receipt
    ):
        raise inconsistent()
    snapshot = read_people_snapshot(db, item_id=facts["item_id"], version=1)
    if facts["people"] != [asdict(row) for row in snapshot.associations]:
        raise inconsistent()
    evidence.verify(db, receipt)


def _guard(caller: Admission, principal: dict[str, Any], intent: dict[str, Any], answer: Resolution) -> str:
    return preview_guard(caller.current_keys(), ledger_id=caller.ledger_id, initiator=principal, intent=intent, resolution=answer)


def _check_guard(guard: str | None, caller: Admission, principal: dict[str, Any], intent: dict[str, Any], answer: Resolution) -> None:
    if guard is not None and not hmac.compare_digest(guard.encode(), _guard(caller, principal, intent, answer).encode()):
        raise _stale()


def _preview(
    db: LedgerConnection, caller: Admission, request: dict[str, Any], intent: dict[str, Any], budget: PeopleBudget
) -> dict[str, Any]:
    subject = request["scheduled_time"]["subject_id"]
    command_id = request["command_id"]
    with db.atomic_command(write=False):
        at = now_utc()
        principal = _identity(db, caller, at)
        if _prior(db, caller, command_id, principal, at) is not None:
            raise _conflict()
        _authorize(db, caller, request, budget, at)
        revision = preference(db, subject)[0]
        failure = None
        try:
            answer = resolve_basis(db, request["scheduled_time"])
        except SpineValidationError as exc:
            failure = exc

    with db.atomic_command(write=False):
        at = now_utc()
        if _identity(db, caller, at) != principal:
            raise denied()
        if _prior(db, caller, command_id, principal, at) is not None:
            raise _conflict()
        _authorize(db, caller, request, budget, at)
        if preference(db, subject)[0] != revision:
            raise _stale()
        if failure is not None:
            raise failure
        result = {
            "ok": True,
            "command": "subject_timezone.resolve",
            "response_contract": _API,
            "resolved": answer.resolved,
            "preview_guard": _guard(caller, principal, intent, answer),
        }
        validate("resolveResponse", result)
        budget.check()
        return result


def _create(
    db: LedgerConnection,
    caller: Admission,
    context: CommandContext,
    request: dict[str, Any],
    principal: dict[str, Any],
    budget: PeopleBudget,
    selected: Any,
    answer: Resolution,
    at: str,
) -> dict[str, Any]:
    rendering: RenderingAuthoring
    if selected is not None:
        from spine.web.people_schedule_service import ProtectedScheduleRendering

        rendering = ProtectedScheduleRendering(db, _CREATE, request, selected, budget, create_scope=caller.create_owner)
    else:
        rendering = RenderingAuthoring(db, _CREATE, request, None, budget)
    result, receipt = persist_schedule(
        db, context, request, answer, at, budget, rendering,
        acting_subject=selected.subject if selected else None, owner_scope=caller.create_owner,
    )
    _link(db, caller, principal, receipt, selected)
    evidence.persist(db, receipt, answer)
    return result


def persist_schedule(
    db: LedgerConnection,
    context: CommandContext,
    request: dict[str, Any],
    answer: Resolution,
    at: str,
    budget: PeopleBudget,
    rendering: RenderingAuthoring,
    *,
    acting_subject: str | None,
    owner_scope: dict[str, str] | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Share the v6 writer, not the caller's authority or evidence linkage."""
    from spine.services.people_directory import PeopleDirectory

    directory = PeopleDirectory(db, budget, observed_at_utc=at, subject=acting_subject)
    people = PeopleAuthoring(db, _CREATE, request, lambda ids: directory.admit(ids, owner=owner_scope))
    bound = replace(context, people_authoring=people, rendering_authoring=rendering)
    result = core._handle_schedule_create(request, bound, subject_local_seed=answer.resolved)
    if not result.get("ok"):
        raise inconsistent()
    people.verify_successor(result["item_id"], 1)
    rendering.verify_successor(result["item_id"], 1)
    receipt = people_candidate._stored_receipt(db, request["command_id"])
    if receipt is None or receipt["semantic_facts"] != _intent(request):
        raise inconsistent()
    check_public(receipt["result_identity_facts"])
    return result, receipt


class _DryRun(Exception):
    """Rollback the real write path, including projections, links, receipts and evidence."""

    def __init__(self, result: dict[str, Any]) -> None:
        self.result = result


def _write(
    db: LedgerConnection,
    caller: Admission,
    context: CommandContext,
    request: dict[str, Any],
    intent: dict[str, Any],
    guard: str | None,
    budget: PeopleBudget,
) -> dict[str, Any]:
    with db.atomic_command():
        at = now_utc()
        principal = _identity(db, caller, at)
        prior = _prior(db, caller, request["command_id"], principal, at)
        if prior is not None:
            _verify(db, prior)
            if prior["semantic_facts"] != intent:
                raise _conflict()
            result = core._schedule_create_response(prior, response_effect="schedule_create_replay")
        else:
            selected = _authorize(db, caller, request, budget, at)
            try:
                answer = resolve_basis(db, request["scheduled_time"])
            except SpineValidationError as exc:
                _authorize(db, caller, request, budget, now_utc())
                if guard is not None and exc.code in {"time_unresolved", "date_required"}:
                    raise _stale() from None
                raise
            _check_guard(guard, caller, principal, intent, answer)
            result = _create(db, caller, context, request, principal, budget, selected, answer, at)
            if context.dry_run:
                db._finalize_pending()
                result["dry_run"] = True

        validate("createResponse", result)
        if len(canonical_json_bytes(result)) > 4194304:
            raise SpineValidationError("resource_limit", "Response limit exceeded.")
        release = now_utc()
        if _identity(db, caller, release) != principal:
            raise denied()
        if prior is not None:
            if _prior(db, caller, request["command_id"], principal, release) != prior:
                raise denied()
        else:
            fresh = _authorize(db, caller, request, budget, release)
            if fresh is not None and caller.account_id is not None:
                from spine.web.people_schedule_service import _recheck

                _recheck(db, selected, caller.account_id, release, budget)
                fresh.references(result, release_owner=caller.create_owner)
            if preference(db, request["scheduled_time"]["subject_id"])[0] != answer.revision:
                raise _stale()
            _check_guard(guard, caller, principal, intent, answer)
        budget.check()
        if context.dry_run and prior is None:
            raise _DryRun(result)
        return result


def execute(db: LedgerConnection, command: str, raw: dict[str, Any], context: CommandContext, caller: Admission) -> dict[str, Any]:
    preview = command == "subject_timezone.resolve"
    validate("resolveRequest" if preview else "createRequest", raw)
    request = people_candidate.normalize_request(_CREATE, raw["proposed_create"] if preview else raw, subject_local=True)
    if request["actor_subject_id"] != caller.access.actor_subject_id:
        raise denied()
    guard = request.pop("preview_guard", None)
    intent = _intent(request)
    budget = PeopleBudget()
    previous_timeout = install_budget(db, budget)
    try:
        if preview:
            return _preview(db, caller, request, intent, budget)
        return _write(db, caller, context, request, intent, guard, budget)
    except _DryRun as rollback:
        return rollback.result
    finally:
        db.set_progress_handler(None, 0)
        db.execute(f"PRAGMA busy_timeout={previous_timeout}")
