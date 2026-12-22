"""Use is not management, item access, or roster membership."""

import sqlite3
from datetime import UTC, datetime

from spine.commands.subject_timezones import ManagementAccess
from spine.core.errors import SpineValidationError
from spine.core.request_values import require_utc_z
from spine.web.errors import WebError
from spine.web.permissions import Permissions


def now_utc() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def selected_permissions(db: sqlite3.Connection, access: ManagementAccess, account_id: str | None, at: str) -> Permissions | None:
    """Only the independently admitted local operator has unrestricted ledger scope."""
    require_utc_z("authority clock", at)
    if access.trusted_operator:
        if (
            account_id is None
            and db.execute("SELECT 1 FROM subjects WHERE subject_id=? AND status='active'", (access.actor_subject_id,)).fetchone()
        ):
            return None
    elif account_id:
        try:
            current = Permissions(db, account_id, at)
            if current.subject == access.actor_subject_id:
                return current
        except WebError:
            pass
    raise SpineValidationError("access_denied", "Subject timezone access denied.")


def can_use(db: sqlite3.Connection, access: ManagementAccess, subject_id: str, at_utc: str) -> bool:
    """Evaluate the current authority clock in the caller's admission or release snapshot."""
    require_utc_z("authority clock", at_utc)
    if not access.eligible(db, subject_id):
        return False
    if access.trusted_operator or access.actor_subject_id == subject_id:
        return True
    return has_use_grant(db, access.actor_subject_id, subject_id, at_utc)


def has_use_grant(db: sqlite3.Connection, actor: str, subject_id: str, at_utc: str) -> bool:
    """Direct subject grant only. Each admission lane checks its own actor and target."""
    return (
        db.execute(
            """SELECT 1 FROM access_grants g
           JOIN access_grant_operations o ON o.grant_id=g.grant_id AND o.revision=g.current_revision
           WHERE g.grantee_kind='subject' AND g.grantee_subject_id=? AND g.status='active'
             AND g.resource_kind='subject_timezone_preferences' AND g.resource_id=?
             AND g.resource_owner_revision=1 AND o.operation='subject_timezone.use'
             AND g.starts_at_utc<=? AND (g.ends_at_utc IS NULL OR g.ends_at_utc>?)
           LIMIT 1""",
            (actor, subject_id, at_utc, at_utc),
        ).fetchone()
        is not None
    )
