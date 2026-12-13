"""Subject timezone history, current interval projection and private resolution evidence."""

import sqlite3

_TABLES = (
    """CREATE TABLE subject_timezone_audit (
        audit_id TEXT NOT NULL PRIMARY KEY,
        command_receipt_id TEXT NOT NULL UNIQUE REFERENCES command_receipts(command_receipt_id),
        subject_id TEXT NOT NULL REFERENCES subjects(subject_id),
        actor_subject_id TEXT NOT NULL REFERENCES subjects(subject_id),
        authority TEXT NOT NULL CHECK (authority = 'trusted_operator' OR
            (authority = 'self' AND actor_subject_id = subject_id)),
        action_timestamp_utc TEXT NOT NULL,
        before_revision INTEGER NOT NULL CHECK (typeof(before_revision) = 'integer' AND before_revision >= 0),
        after_revision INTEGER NOT NULL CHECK (typeof(after_revision) = 'integer'
            AND after_revision IN (before_revision, before_revision + 1)),
        change_json TEXT NOT NULL
    )""",
    """CREATE INDEX subject_timezone_audit_subject ON subject_timezone_audit(subject_id,after_revision,audit_id)""",
    """CREATE TABLE subject_timezone_revisions (
        subject_id TEXT NOT NULL REFERENCES subjects(subject_id),
        revision INTEGER NOT NULL CHECK (typeof(revision) = 'integer' AND revision > 0),
        home_timezone TEXT,
        audit_id TEXT NOT NULL UNIQUE REFERENCES subject_timezone_audit(audit_id),
        PRIMARY KEY (subject_id,revision)
    )""",
    """CREATE TABLE subject_timezone_period_revisions (
        subject_id TEXT NOT NULL,
        period_id TEXT NOT NULL,
        revision INTEGER NOT NULL CHECK (typeof(revision) = 'integer' AND revision > 0),
        status TEXT NOT NULL CHECK (status IN ('live','withdrawn')),
        period_json TEXT NOT NULL,
        start_utc TEXT NOT NULL,
        end_utc TEXT NOT NULL,
        start_conversion_json TEXT,
        end_conversion_json TEXT,
        CHECK (start_utc < end_utc),
        PRIMARY KEY (subject_id,period_id,revision),
        UNIQUE (subject_id,revision),
        FOREIGN KEY (subject_id,revision) REFERENCES subject_timezone_revisions(subject_id,revision)
    )""",
    """CREATE TABLE subject_timezone_periods (
        subject_id TEXT NOT NULL,
        period_id TEXT NOT NULL,
        revision INTEGER NOT NULL CHECK (typeof(revision) = 'integer' AND revision > 0),
        status TEXT NOT NULL CHECK (status IN ('live','withdrawn')),
        start_utc TEXT NOT NULL,
        end_utc TEXT NOT NULL,
        CHECK (start_utc < end_utc),
        PRIMARY KEY (subject_id,period_id),
        FOREIGN KEY (subject_id,period_id,revision) REFERENCES subject_timezone_period_revisions(subject_id,period_id,revision)
    )""",
    """CREATE UNIQUE INDEX subject_timezone_live_start ON subject_timezone_periods(subject_id,start_utc) WHERE status='live'""",
    """CREATE TABLE subject_timezone_resolutions (
        command_receipt_id TEXT NOT NULL PRIMARY KEY REFERENCES command_receipts(command_receipt_id),
        item_id TEXT NOT NULL,
        item_version INTEGER NOT NULL CHECK (typeof(item_version) = 'integer' AND item_version > 0),
        subject_id TEXT NOT NULL,
        preference_revision INTEGER NOT NULL CHECK (typeof(preference_revision) = 'integer' AND preference_revision > 0),
        target_period_id TEXT,
        target_period_revision INTEGER,
        reference_period_id TEXT,
        reference_period_revision INTEGER,
        evidence_json TEXT NOT NULL,
        UNIQUE (item_id,item_version),
        FOREIGN KEY (item_id,item_version) REFERENCES coordination_item_versions(item_id,version),
        FOREIGN KEY (subject_id,preference_revision) REFERENCES subject_timezone_revisions(subject_id,revision),
        FOREIGN KEY (subject_id,target_period_id,target_period_revision)
            REFERENCES subject_timezone_period_revisions(subject_id,period_id,revision),
        FOREIGN KEY (subject_id,reference_period_id,reference_period_revision)
            REFERENCES subject_timezone_period_revisions(subject_id,period_id,revision),
        CHECK ((target_period_id IS NULL AND target_period_revision IS NULL) OR
            (target_period_id IS NOT NULL AND typeof(target_period_revision) = 'integer'
             AND target_period_revision BETWEEN 1 AND preference_revision)),
        CHECK ((reference_period_id IS NULL AND reference_period_revision IS NULL) OR
            (reference_period_id IS NOT NULL AND typeof(reference_period_revision) = 'integer'
             AND reference_period_revision BETWEEN 1 AND preference_revision))
    )""",
    """CREATE INDEX subject_timezone_resolution_source ON subject_timezone_resolutions(subject_id,preference_revision)""",
)

# Do not rely on recursive_triggers to fire DELETE guards on INSERT OR REPLACE.
_IMMUTABLE_KEYS = {
    "subject_timezone_audit": "audit_id=NEW.audit_id OR command_receipt_id=NEW.command_receipt_id",
    "subject_timezone_revisions": "(subject_id=NEW.subject_id AND revision=NEW.revision) OR audit_id=NEW.audit_id",
    "subject_timezone_period_revisions": "subject_id=NEW.subject_id AND revision=NEW.revision",
    "subject_timezone_resolutions": "command_receipt_id=NEW.command_receipt_id OR (item_id=NEW.item_id AND item_version=NEW.item_version)",
}

_REVISION_INSERT = """CREATE TRIGGER subject_timezone_revision_sequence BEFORE INSERT ON subject_timezone_revisions
    WHEN NEW.revision != 1 + COALESCE((SELECT MAX(revision) FROM subject_timezone_revisions WHERE subject_id=NEW.subject_id),0)
        OR NOT EXISTS (SELECT 1 FROM subject_timezone_audit
            WHERE audit_id=NEW.audit_id AND subject_id=NEW.subject_id AND after_revision=NEW.revision AND before_revision=NEW.revision-1)
    BEGIN SELECT RAISE(ABORT,'invalid subject timezone revision'); END"""

_PROJECTION_GUARDS = {
    "insert": """NEW.status != 'live' OR EXISTS (
        SELECT 1 FROM subject_timezone_periods WHERE subject_id=NEW.subject_id AND period_id=NEW.period_id)""",
    "update": """OLD.subject_id != NEW.subject_id OR OLD.period_id != NEW.period_id OR
        OLD.status != 'live' OR OLD.revision >= NEW.revision""",
}


def _projection_guard(operation: str, invalid: str) -> str:
    # Two neighbors on each side suffice, including the outgoing row of a correction.
    # Exclude that row *after* limiting the seek; it is superseded by NEW in this write.
    return f"""CREATE TRIGGER subject_timezone_periods_{operation} BEFORE {operation} ON subject_timezone_periods
    BEGIN
        SELECT RAISE(ABORT,'invalid subject timezone projection') WHERE {invalid} OR NOT EXISTS (
            SELECT 1 FROM subject_timezone_period_revisions
            WHERE subject_id=NEW.subject_id AND period_id=NEW.period_id AND revision=NEW.revision
              AND status=NEW.status AND start_utc=NEW.start_utc AND end_utc=NEW.end_utc
              AND revision=(SELECT MAX(revision) FROM subject_timezone_period_revisions
                            WHERE subject_id=NEW.subject_id AND period_id=NEW.period_id));
        SELECT RAISE(ABORT,'invalid subject timezone neighbor') WHERE NEW.status='live' AND EXISTS (
            SELECT 1 FROM (
                SELECT * FROM (SELECT * FROM subject_timezone_periods
                    WHERE subject_id=NEW.subject_id AND status='live' AND start_utc < NEW.start_utc ORDER BY start_utc DESC LIMIT 2)
                UNION ALL
                SELECT * FROM (SELECT * FROM subject_timezone_periods
                    WHERE subject_id=NEW.subject_id AND status='live' AND start_utc >= NEW.start_utc ORDER BY start_utc LIMIT 2)
            ) AS p WHERE p.period_id != NEW.period_id AND (
                (p.start_utc < NEW.end_utc AND p.end_utc > NEW.start_utc) OR NOT EXISTS (
                    SELECT 1 FROM subject_timezone_period_revisions AS h
                    WHERE h.subject_id=p.subject_id AND h.period_id=p.period_id AND h.revision=p.revision
                      AND h.status=p.status AND h.start_utc=p.start_utc AND h.end_utc=p.end_utc
                      AND h.revision=(SELECT MAX(revision) FROM subject_timezone_period_revisions
                                      WHERE subject_id=p.subject_id AND period_id=p.period_id))));
    END"""


def install_tables(connection: sqlite3.Connection) -> None:
    """Install inside the caller-owned atomic schema step, without implicit commits."""
    for sql in _TABLES:
        connection.execute(sql)
    for table, keys in _IMMUTABLE_KEYS.items():
        for action in ("insert", "update", "delete"):
            when = f"WHEN EXISTS (SELECT 1 FROM {table} WHERE {keys})" if action == "insert" else ""
            connection.execute(
                f"CREATE TRIGGER {table}_{action} BEFORE {action} ON {table} {when} "
                "BEGIN SELECT RAISE(ABORT,'immutable subject timezone history'); END"
            )
    connection.execute(_REVISION_INSERT)
    connection.execute("""CREATE TRIGGER subject_timezone_periods_delete BEFORE DELETE ON subject_timezone_periods
        BEGIN SELECT RAISE(ABORT,'subject timezone projection must be retained'); END""")
    for operation, invalid in _PROJECTION_GUARDS.items():
        connection.execute(_projection_guard(operation, invalid))


def verify_storage(connection: sqlite3.Connection) -> None:
    """Verify one snapshot. The caller retains any existing migration transaction."""
    from spine.ledger.subject_timezone_verification import verify_history

    owns_read = not connection.in_transaction
    if owns_read:
        connection.execute("BEGIN")
    try:
        verify_history(connection)
    finally:
        if owns_read:
            connection.rollback()
