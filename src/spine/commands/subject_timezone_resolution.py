"""Shared admission and release checks for subject-local scheduling."""

from collections.abc import Callable
from typing import Any

from spine.commands.people_runtime import PeopleBudget
from spine.commands.subject_timezone_access import can_use, now_utc, selected_permissions
from spine.commands.subject_timezones import ManagementAccess
from spine.core.errors import SpineValidationError
from spine.core.subject_timezone_contracts import validate
from spine.ledger.subject_timezone_reads import preference
from spine.ledger.transactions import LedgerConnection
from spine.services.people_directory import PeopleDirectory
from spine.services.subject_timezone_resolution import resolve_basis


def _denied() -> SpineValidationError:
    return SpineValidationError("access_denied", "Subject timezone access denied.")


def authorize_scope(
    db: LedgerConnection,
    subject: str,
    access: ManagementAccess,
    account_id: str | None,
    owner: dict[str, str] | None,
    associated_subjects: tuple[str, ...],
    budget: PeopleBudget,
    at: str,
) -> None:
    selected = selected_permissions(db, access, account_id, at)
    if selected is not None and (not owner or not selected.scope(owner)):
        raise _denied()
    if not can_use(db, access, subject, at):
        raise _denied()
    # The subject chosen as time basis need not be, or become, a participant.
    directory = PeopleDirectory(db, budget, observed_at_utc=at, subject=selected.subject if selected else None)
    try:
        if owner is not None and selected is None:
            directory.scope(owner)
        directory.admit(associated_subjects, owner=owner)
    except SpineValidationError:
        raise _denied() from None


def resolve_for_scope(
    db: LedgerConnection,
    basis: dict[str, Any],
    *,
    access: ManagementAccess,
    account_id: str | None,
    owner: dict[str, str] | None,
    associated_subjects: tuple[str, ...],
    now: Callable[[], str] = now_utc,
) -> dict[str, str]:
    """Release only a conversion. Owner and requested roles come from the admitting schedule lane."""
    validate("basis", basis)
    subject = basis["subject_id"]
    budget = PeopleBudget()

    def authorize() -> None:
        authorize_scope(db, subject, access, account_id, owner, associated_subjects, budget, now())

    with db.atomic_command(write=False):
        authorize()
        revision, _ = preference(db, subject)
        failure = None
        try:
            answer = resolve_basis(db, basis)
        except SpineValidationError as exc:
            # Even a clarification can disclose that a preference is missing.
            failure = exc

    with db.atomic_command(write=False):
        authorize()
        if preference(db, subject)[0] != revision:
            raise SpineValidationError("stale_preview", "Resolve again before continuing.")
        if failure is not None:
            raise failure
        return answer.resolved
