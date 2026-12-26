"""SPINE-114 offline schema experiment. Only for disposable, synthetic schema-27 ledgers.

No successor number, registry entry, packaged SQL, writer or recovery mechanism.
"""

from unittest.mock import patch

from spine.ledger import connect, initialize_schema
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.migrate import verify_schema
from spine.ledger.preflight import verify_runtime_schema
from spine.ledger.subject_timezone_migration import verify_timezone_grants
from spine.ledger.subject_timezone_storage import verify_storage
from spine.ledger.task_completion_migration import install_restoration_candidate
from spine.ledger.trusted_agent_timezone_evidence import verify_deep
from spine.ledger.trusted_agent_timezone_migration import install_agent_timezone_candidate
from tests.test_task_completion_reminder_migration import objects
from tests.travel_grant_rehearsal import grant_tables, grant_triggers, verify_grants

AT = "2026-12-23T00:00:00Z"
AUDIT = "subject_timezone_audit"
MESSAGES = "trusted_agent_timezone_messages"
SCHEDULE = "trusted_agent_timezone_links"
TRAVEL = "trusted_agent_travel_links"
REBUILT = ("access_grants", "access_grant_operations", AUDIT, MESSAGES)


def fresh_db():
    db = connect()
    with patch("spine.ledger.identity.secrets.token_hex", return_value="a" * 64):
        initialize_schema(db)
    install_restoration_candidate(db, applied_at_utc=AT)
    install_agent_timezone_candidate(db, applied_at_utc=AT)
    db.execute("PRAGMA recursive_triggers=OFF")
    return db


def _check(valid, reason):
    if not valid:
        raise AssertionError(reason)


def _audit_table(previous):
    # Preserve the old rowid, keys, actor checks and order. The new, explicitly
    # non-null equality branch must not allow SQL NULL to satisfy the CHECK.
    return previous.replace("authority = 'trusted_operator'", "authority IN ('trusted_operator','trusted_agent_travel')").replace(
        "change_json TEXT NOT NULL",
        """change_json TEXT NOT NULL,
        travel_link_receipt_id TEXT REFERENCES trusted_agent_travel_links(command_receipt_id) DEFERRABLE INITIALLY DEFERRED,
        CHECK ((authority != 'trusted_agent_travel' AND travel_link_receipt_id IS NULL) OR
               (authority = 'trusted_agent_travel' AND travel_link_receipt_id IS NOT NULL
                AND travel_link_receipt_id = command_receipt_id AND json_valid(change_json)
                AND COALESCE(json_extract(change_json,'$.kind') IN ('add_period','correct_period','withdraw_period'),0)))""",
    )


_LINK_TABLE = """CREATE TABLE trusted_agent_travel_links (
    command_receipt_id TEXT NOT NULL PRIMARY KEY REFERENCES subject_timezone_audit(command_receipt_id),
    command_id TEXT NOT NULL UNIQUE REFERENCES command_receipts(command_id),
    receipt_ref TEXT NOT NULL UNIQUE CHECK (typeof(receipt_ref)='text'),
    evidence_json TEXT NOT NULL CHECK (typeof(evidence_json)='text' AND json_valid(evidence_json))
) WITHOUT ROWID"""

_MESSAGE_TABLE = """CREATE TABLE trusted_agent_timezone_messages (
    integration_ref TEXT NOT NULL,
    conversation_ref TEXT NOT NULL,
    message_ref TEXT NOT NULL,
    command_receipt_id TEXT NOT NULL REFERENCES command_receipts(command_receipt_id),
    role TEXT NOT NULL CHECK (role IN ('origin','confirmation')),
    schedule_receipt_id TEXT REFERENCES trusted_agent_timezone_links(command_receipt_id),
    travel_receipt_id TEXT REFERENCES trusted_agent_travel_links(command_receipt_id),
    PRIMARY KEY (integration_ref,conversation_ref,message_ref),
    UNIQUE (command_receipt_id,role),
    CHECK ((schedule_receipt_id IS command_receipt_id AND travel_receipt_id IS NULL)
        OR (travel_receipt_id IS command_receipt_id AND schedule_receipt_id IS NULL))
) WITHOUT ROWID"""


def _link_guards():
    yield """CREATE TRIGGER travel_audit_insert BEFORE INSERT ON subject_timezone_audit
    BEGIN
      SELECT RAISE(ABORT,'immutable audit rowid') WHERE EXISTS (SELECT 1 FROM subject_timezone_audit WHERE rowid=NEW.rowid);
      SELECT RAISE(ABORT,'invalid audit receipt') WHERE NOT EXISTS (
        SELECT 1 FROM command_receipts c WHERE c.command_receipt_id=NEW.command_receipt_id
          AND c.actor_subject_id=NEW.actor_subject_id AND c.action_timestamp_utc=NEW.action_timestamp_utc
          AND c.command=CASE WHEN NEW.authority='trusted_agent_travel'
                             THEN 'subject_timezone.travel.change' ELSE 'subject_timezone.update' END);
    END"""
    yield """CREATE TRIGGER travel_link_insert BEFORE INSERT ON trusted_agent_travel_links
    BEGIN
      SELECT RAISE(ABORT,'immutable travel link') WHERE EXISTS (
        SELECT 1 FROM trusted_agent_travel_links
        WHERE command_receipt_id=NEW.command_receipt_id OR command_id=NEW.command_id OR receipt_ref=NEW.receipt_ref);
      SELECT RAISE(ABORT,'invalid travel link') WHERE NOT EXISTS (
        SELECT 1 FROM subject_timezone_audit a JOIN command_receipts c USING(command_receipt_id)
        WHERE a.command_receipt_id=NEW.command_receipt_id AND a.travel_link_receipt_id=NEW.command_receipt_id
          AND c.command_id=NEW.command_id AND c.command='subject_timezone.travel.change'
          AND c.item_id IS NULL AND c.target_version IS NULL
          AND c.command_receipt_id=json_extract(NEW.evidence_json,'$.command_receipt_id')
          AND c.command_id=json_extract(NEW.evidence_json,'$.proposal.command_id')
          AND NEW.receipt_ref=json_extract(NEW.evidence_json,'$.receipt_ref')
          AND c.semantic_facts_hash=json_extract(NEW.evidence_json,'$.semantic_facts_hash')
          AND c.actor_subject_id=json_extract(NEW.evidence_json,'$.actor_subject_id')
          AND c.actor_subject_id=json_extract(NEW.evidence_json,'$.executor_subject_id')
          AND a.audit_id=json_extract(NEW.evidence_json,'$.audit_id')
          AND a.subject_id=json_extract(NEW.evidence_json,'$.proposal.request.target_subject_id')
          AND a.after_revision=json_extract(NEW.evidence_json,'$.revision')
          AND json_extract(a.change_json,'$.kind')=json_extract(NEW.evidence_json,'$.proposal.request.instruction.kind'))
        OR EXISTS (SELECT 1 FROM subject_timezone_resolutions WHERE command_receipt_id=NEW.command_receipt_id)
        OR EXISTS (SELECT 1 FROM web_receipt_links WHERE command_receipt_id=NEW.command_receipt_id OR command_id=NEW.command_id);
    END"""
    for action in ("UPDATE", "DELETE"):
        yield f"""CREATE TRIGGER travel_link_{action.lower()} BEFORE {action} ON trusted_agent_travel_links
            BEGIN SELECT RAISE(ABORT,'immutable travel link'); END"""
    for action in ("INSERT", "UPDATE"):
        yield f"""CREATE TRIGGER travel_web_{action.lower()} BEFORE {action} ON web_receipt_links
        WHEN EXISTS (SELECT 1 FROM trusted_agent_travel_links
                     WHERE command_receipt_id=NEW.command_receipt_id OR command_id=NEW.command_id)
        BEGIN SELECT RAISE(ABORT,'incompatible receipt lane'); END"""
    yield """CREATE TRIGGER travel_resolution_insert BEFORE INSERT ON subject_timezone_resolutions
        WHEN EXISTS (SELECT 1 FROM subject_timezone_audit WHERE travel_link_receipt_id=NEW.command_receipt_id)
        BEGIN SELECT RAISE(ABORT,'incompatible receipt lane'); END"""


def _claim_triggers():
    # Keep one shared key, not separate indexes. A collision on the second
    # observation must also abort insertion of the first observation and link.
    for table, facts, paths, markers in (
        (SCHEDULE, "attribution_json", ("initiator.origin", "confirmation.observation"), "NEW.command_receipt_id,NULL"),
        (
            TRAVEL,
            "evidence_json",
            ("proposal.request.admission.observation", "approval.admission.observation"),
            "NULL,NEW.command_receipt_id",
        ),
    ):
        claims = []
        for role, path in zip(("origin", "confirmation"), paths, strict=True):
            optional = (
                " WHERE json_type(NEW.attribution_json,'$.confirmation')='object'" if table == SCHEDULE and role == "confirmation" else ""
            )
            claims.append(f"""INSERT INTO {MESSAGES}
                SELECT json_extract(NEW.{facts},'$.{path}.integration_ref'),
                       json_extract(NEW.{facts},'$.{path}.conversation_ref'),
                       json_extract(NEW.{facts},'$.{path}.message_ref'),NEW.command_receipt_id,'{role}',{markers}{optional};""")
        name = "trusted_agent_timezone_claims" if table == SCHEDULE else "trusted_agent_travel_claims"
        yield f"CREATE TRIGGER {name} AFTER INSERT ON {table} BEGIN {' '.join(claims)} END"

    yield """CREATE TRIGGER trusted_agent_timezone_messages_insert BEFORE INSERT ON trusted_agent_timezone_messages
    BEGIN
      SELECT RAISE(ABORT,'immutable shared message') WHERE EXISTS (
        SELECT 1 FROM trusted_agent_timezone_messages
        WHERE (integration_ref,conversation_ref,message_ref)=(NEW.integration_ref,NEW.conversation_ref,NEW.message_ref)
           OR (command_receipt_id,role)=(NEW.command_receipt_id,NEW.role));
      SELECT RAISE(ABORT,'unexpected confirmation') WHERE NEW.role='confirmation' AND NEW.schedule_receipt_id IS NOT NULL
        AND NOT EXISTS (SELECT 1 FROM trusted_agent_timezone_links WHERE command_receipt_id=NEW.schedule_receipt_id
                        AND json_type(attribution_json,'$.confirmation')='object');
    END"""


def rows(db):
    """Compare even unrelated ledger rows, implicit keys and serialized evidence exactly."""
    return {
        name: sorted(map(tuple, db.execute(f'SELECT {"" if "WITHOUT ROWID" in ddl else "rowid,"}* FROM "{name}"')), key=repr)
        for kind, name, _, ddl in objects(db)
        if kind == "table" and not name.startswith("sqlite_")
    }


def _extend(db, checkpoint):
    before = rows(db)
    original = objects(db)
    previous = {name: sql for kind, name, _, sql in original if kind == "table"}
    tables = {**grant_tables(previous), AUDIT: _audit_table(previous[AUDIT]), TRAVEL: _LINK_TABLE, MESSAGES: _MESSAGE_TABLE}
    triggers = [*grant_triggers(), *_link_guards(), *_claim_triggers()]
    # Preserve attached objects in original order. Other tables' guards,
    # views and FKs must stay intact; never rename a referenced table.
    dependencies = db.execute(
        """SELECT name,sql FROM sqlite_schema WHERE tbl_name IN (?,?,?,?)
           AND type IN ('trigger','index') AND sql IS NOT NULL ORDER BY rowid""",
        REBUILT,
    ).fetchall()
    copied = 0

    def write(sql):
        cursor = db.execute(sql)
        checkpoint("write:" + " ".join(sql.split()[:3]))
        return cursor.rowcount

    # Rebuild only the manifest-checked input layouts. Stash explicit old columns and
    # copy named columns before restoring triggers (never replay historical inserts).
    write("DROP TRIGGER trusted_agent_timezone_claims")
    columns = {}
    for table in REBUILT:
        names = [r[1] for r in db.execute(f"PRAGMA table_info({table})")]
        columns[table] = ",".join(([] if table == MESSAGES else ["rowid"]) + names)
        write(f"CREATE TEMP TABLE old_{table} AS SELECT {columns[table]} FROM main.{table}")
    for table in reversed(REBUILT):
        write(f"DROP TABLE main.{table}")
    for ddl in tables.values():
        write(ddl)
    for table, projection in columns.items():
        target = projection + (",schedule_receipt_id" if table == MESSAGES else "")
        source = projection + (",command_receipt_id" if table == MESSAGES else "")
        copied += write(f"INSERT INTO main.{table}({target}) SELECT {source} FROM temp.old_{table}")
        write(f"DROP TABLE temp.old_{table}")
    for name, sql in dependencies:
        if name != "trusted_agent_timezone_messages_insert":
            write(sql)
    for sql in triggers:
        write(sql)

    # Catalog delta includes the two deliberately replaced scheduling triggers.
    # Compare every original object, including implicit indexes. Only new
    # implicit indexes on the new WITHOUT ROWID link table are additional.
    expected = {(kind, name): sql for kind, name, _, sql in original}
    expected.update({("table", name): sql for name, sql in tables.items()})
    expected.update({("trigger", sql.split()[2]): sql.removesuffix(";") for sql in triggers})
    actual = {(kind, name): sql for kind, name, owner, sql in objects(db) if not (owner == TRAVEL and sql is None)}
    _check(actual == expected, "successor objects changed")
    checkpoint("catalog")
    before[AUDIT] = [(*row, None) for row in before[AUDIT]]
    before[MESSAGES] = [(*row, row[3], None) for row in before[MESSAGES]]
    before[TRAVEL] = []
    _check(rows(db) == before, "row or evidence drift")
    checkpoint("parity")
    return copied


def upgrade(db, checkpoint=lambda _: None):
    """Exercise one transactional DDL step without registering a schema version."""
    _check(not db.in_transaction and db.execute("PRAGMA foreign_keys").fetchone()[0], "need idle FK-on ledger")
    verify_runtime_schema(db, expected_version=27)
    _check(read_ledger_instance_id(db) == "ledger_instance_" + "a" * 64, "synthetic fixture only")
    _check(not db.execute("SELECT 1 FROM sqlite_temp_schema WHERE tbl_name IN (?,?,?,?)", REBUILT).fetchone(), "temporary dependency")
    try:
        db.execute("PRAGMA foreign_keys=OFF")
        _check(not db.execute("PRAGMA foreign_keys").fetchone()[0], "FK toggle failed")
        db.execute("BEGIN EXCLUSIVE")
        verify_schema(db, expected_version=27)
        checkpoint("predecessor")
        changes = db.total_changes
        copied = _extend(db, checkpoint)
        _check(not db.execute("PRAGMA foreign_key_check").fetchall(), "broken foreign key")
        checkpoint("foreign keys")
        _check([r[0] for r in db.execute("PRAGMA integrity_check")] == ["ok"], "integrity")
        checkpoint("integrity")
        verify_timezone_grants(db)
        verify_grants(db)
        checkpoint("grants")
        # There cannot yet be travel records. Decode the old lanes with the
        # exact historical verifiers, not a modified or disabled preflight.
        verify_storage(db)
        checkpoint("audits")
        verify_deep(db)
        checkpoint("scheduling")
        _check(db.total_changes - changes == copied, "unexpected migration writes")
        checkpoint("before commit")
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.execute("PRAGMA foreign_keys=ON")
        _check(db.execute("PRAGMA foreign_keys").fetchone()[0], "foreign keys not restored")
