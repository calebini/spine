"""Restricted evidence for one admitted v6 creation. No caller authorization here."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any

from spine.core.canonical_json import canonical_json_text
from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json
from spine.core.subject_timezone_contracts import validate_agent_attribution
from spine.ledger import subject_timezone_resolutions
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.preflight import current_schema_version
from spine.ledger.receipts import get_command_receipt, receipt_from_row
from spine.ledger.subject_timezone_reads import inconsistent
from spine.ledger.subject_timezone_verification import _object
from spine.ledger.trusted_agent_timezone_migration import AGENT_TIMEZONE_CANDIDATE

type Facts = dict[str, Any]
type MessageKey = tuple[str, str, str]
_INVALID = (KeyError, TypeError, IndexError, ValueError, OverflowError, RecursionError, sqlite3.Error, SpineValidationError)


@contextmanager
def _snapshot(db: sqlite3.Connection) -> Iterator[None]:
    owns_read = not db.in_transaction
    try:
        if owns_read:
            db.execute("BEGIN")
        yield
    except _INVALID:
        raise inconsistent() from None
    finally:
        if owns_read and db.in_transaction:
            db.rollback()


def is_agent_receipt(db: sqlite3.Connection, command_id: str) -> bool:
    """Block other lanes on *any* marker, link or claim, even with partial corruption."""
    if current_schema_version(db) < AGENT_TIMEZONE_CANDIDATE:
        return False
    from spine.ledger.trusted_agent_travel_evidence import is_travel_receipt

    if is_travel_receipt(db, command_id):
        return True
    return bool(db.execute(
        """SELECT EXISTS (SELECT 1 FROM trusted_agent_timezone_links WHERE command_id=?1)
           OR EXISTS (
               SELECT 1 FROM command_receipts c WHERE c.command_id=?1 AND (
                 EXISTS (SELECT 1 FROM subject_timezone_resolutions r
                         WHERE r.command_receipt_id=c.command_receipt_id AND r.agent_link_receipt_id IS NOT NULL)
                 OR EXISTS (SELECT 1 FROM trusted_agent_timezone_links l WHERE l.command_receipt_id=c.command_receipt_id)
                 OR EXISTS (SELECT 1 FROM trusted_agent_timezone_messages m WHERE m.command_receipt_id=c.command_receipt_id)))""",
        (command_id,),
    ).fetchone()[0])


def _key(observation: Facts) -> MessageKey:
    return observation["integration_ref"], observation["conversation_ref"], observation["message_ref"]


def check_unclaimed_origin(db: sqlite3.Connection, key: MessageKey) -> None:
    """A missing origin can still be found by command ID. Approvals rely on deep checks."""
    from spine.core.trusted_agent_travel_contracts import origin_id
    from spine.ledger.trusted_agent_travel_evidence import is_travel_receipt

    ledger = read_ledger_instance_id(db)
    scheduled = "tzchat_" + hash_canonical_json(["spine.trusted-agent-timezone-command.v1", ledger, *key])
    if is_agent_receipt(db, scheduled) or is_travel_receipt(db, origin_id(ledger, key)):
        raise inconsistent()


def _claims(db: sqlite3.Connection, link: Facts, receipt: Facts) -> dict[str, MessageKey]:
    """Check immutable host joins, not today's configuration, use grant, or timezone."""
    validate_agent_attribution(link)
    initiator, confirmation = link["initiator"], link["confirmation"]
    binding, origin, requester = initiator["binding"], initiator["origin"], initiator["requester"]
    ledger = read_ledger_instance_id(db)
    command = "tzchat_" + hash_canonical_json(["spine.trusted-agent-timezone-command.v1", ledger, *_key(origin)])
    intent = receipt["semantic_facts"]
    expression, delivery = intent["scheduled_time"]["expression"], intent["delivery"]
    if not (
        binding["ledger_instance_id"] == ledger
        and _key(origin)[:2] == (binding["integration_ref"], binding["conversation_ref"])
        and origin["sender_ref"] == requester["sender_ref"]
        and link["command_receipt_id"] == receipt["command_receipt_id"]
        and link["semantic_facts_hash"] == receipt["semantic_facts_hash"]
        and link["command_id"] == receipt["command_id"] == intent["command_id"] == command
        and link["actor_subject_id"] == link["executor_subject_id"] == binding["agent_subject_id"]
        == receipt["actor_subject_id"] == intent["actor_subject_id"]
        and intent["command"] == receipt["command"] == "schedule.create"
        and intent["created_at_utc"] == intent["action_timestamp_utc"] == origin["occurred_at_utc"]
        and receipt["created_at_utc"] == receipt["action_timestamp_utc"] == origin["occurred_at_utc"]
        and (expression["kind"] != "relative_day" or expression["reference_utc"] == origin["occurred_at_utc"])
        and delivery["recipient_kind"] == "subject_group" and delivery["channel"] == "whatsapp"
        and delivery["recipient_group_id"] == binding["owner_group_id"]
    ):
        raise inconsistent()
    claims = {"origin": _key(origin)}
    if confirmation is not None:
        observation = confirmation["observation"]
        elapsed = datetime.fromisoformat(observation["occurred_at_utc"]) - datetime.fromisoformat(origin["occurred_at_utc"])
        if not (
            confirmation["confirms_command_id"] == command
            and confirmation["requester"] == requester
            and confirmation["binding_id"] == binding["binding_id"]
            and confirmation["binding_generation"] == binding["generation"]
            and observation["sender_ref"] == origin["sender_ref"]
            and _key(observation)[:2] == _key(origin)[:2]
            and observation["message_ref"] != origin["message_ref"]
            and timedelta(0) <= elapsed < timedelta(seconds=900)
        ):
            raise inconsistent()
        claims["confirmation"] = _key(observation)
    return claims


def _lookup(db: sqlite3.Connection, command_id: str) -> Facts | None:
    from spine.ledger.trusted_agent_travel_evidence import is_travel_receipt

    if is_travel_receipt(db, command_id):
        raise inconsistent()
    # Current owner authority is checked by admission. Only immutable revision
    # one establishes which scope created this item, even after a transfer.
    # Never decode a non-agent receipt before rejecting a cross-lane collision.
    row = db.execute(
        """SELECT c.*, l.attribution_json, h.owner_group_id
           FROM trusted_agent_timezone_links l
           JOIN command_receipts c USING(command_receipt_id,command_id)
           JOIN subject_timezone_resolutions r USING(command_receipt_id)
           JOIN item_access_owners a ON a.item_id=r.item_id
           JOIN item_access_owner_revisions h ON h.item_access_owner_id=a.item_access_owner_id AND h.revision=1
           WHERE l.command_id=?1 AND r.agent_link_receipt_id=l.command_receipt_id
             AND length(CAST(l.attribution_json AS BLOB))<=65536
             AND length(CAST(c.semantic_facts_json AS BLOB))<=4194304
             AND length(CAST(c.result_identity_facts_json AS BLOB))<=4194304
             AND h.item_id=r.item_id AND h.created_by_command_id=?1 AND h.command_receipt_id=l.command_receipt_id
             AND h.changed_by_subject_id=c.actor_subject_id AND h.changed_at_utc=c.action_timestamp_utc AND h.owner_kind='subject_group'
             AND h.owner_subject_id IS NULL AND h.creator_entitlement_subject_id IS NULL
             AND (a.current_revision<>1 OR (a.owner_kind=h.owner_kind AND a.owner_group_id=h.owner_group_id
                  AND a.creator_entitlement_subject_id IS NULL AND a.created_by_command_id=?1))
             AND NOT EXISTS (SELECT 1 FROM web_receipt_links WHERE command_id=?1 OR command_receipt_id=l.command_receipt_id)""",
        (command_id,),
    ).fetchone()
    if row is None:
        if db.execute(
            """SELECT 1 FROM command_receipts WHERE command_id=?1
               UNION ALL SELECT 1 FROM trusted_agent_timezone_links WHERE command_id=?1
               UNION ALL SELECT 1 FROM web_receipt_links WHERE command_id=?1 LIMIT 1""", (command_id,),
        ).fetchone():
            raise inconsistent()
        return None
    receipt = receipt_from_row(row)
    link = _object(row["attribution_json"])
    claims = _claims(db, link, receipt)
    if row["owner_group_id"] != link["initiator"]["binding"]["owner_group_id"]:
        raise inconsistent()
    actual = db.execute("SELECT * FROM trusted_agent_timezone_messages WHERE command_receipt_id=?", (row["command_receipt_id"],))
    found = {}
    for row_claim in actual:
        claim = dict(row_claim)
        if "schedule_receipt_id" in claim and (
            claim["schedule_receipt_id"] != row["command_receipt_id"] or claim["travel_receipt_id"] is not None
        ):
            raise inconsistent()
        found[claim["role"]] = (claim["integration_ref"], claim["conversation_ref"], claim["message_ref"])
    if claims != found:
        raise inconsistent()
    subject_timezone_resolutions.verify(db, receipt)
    return link


def lookup(db: sqlite3.Connection, command_id: str) -> Facts | None:
    """None means no prior command. Another lane's receipt is never a miss."""
    with _snapshot(db):
        return _lookup(db, command_id)


def by_message(db: sqlite3.Connection, key: MessageKey) -> Facts | None:
    """Resolve either observation, never treating a broken claim as fresh."""
    with _snapshot(db):
        row = db.execute(
            """SELECT m.command_receipt_id,l.command_id
               FROM trusted_agent_timezone_messages m LEFT JOIN trusted_agent_timezone_links l USING(command_receipt_id)
               WHERE (integration_ref,conversation_ref,message_ref)=(?,?,?)""", key,
        ).fetchone()
        if row is None:
            check_unclaimed_origin(db, key)
            return None
        link = _lookup(db, row["command_id"])
        if link is None or link["command_receipt_id"] != row["command_receipt_id"]:
            raise inconsistent()
        return link


def persist(db: sqlite3.Connection, receipt: Facts, initiator: Facts, confirmation: Facts | None) -> None:
    """Caller owns rollback. The link's insertion trigger claims both messages atomically."""
    try:
        if not db.in_transaction or get_command_receipt(db, receipt["command_id"]) != receipt:
            raise inconsistent()
        if not db.execute("SELECT 1 FROM item_access_owners WHERE item_id=? AND current_revision=1", (receipt["item_id"],)).fetchone():
            raise inconsistent()
        link = {
            "contract_version": "spine.trusted-agent-timezone-attribution.v1",
            "command_receipt_id": receipt["command_receipt_id"],
            "command_id": receipt["command_id"],
            "actor_subject_id": receipt["actor_subject_id"],
            "executor_subject_id": initiator["binding"]["agent_subject_id"],
            "initiator": initiator,
            "confirmation": confirmation,
            "semantic_facts_hash": receipt["semantic_facts_hash"],
        }
        _claims(db, link, receipt)
        db.execute(
            "INSERT INTO trusted_agent_timezone_links VALUES (?,?,?)",
            (receipt["command_receipt_id"], receipt["command_id"], canonical_json_text(link)),
        )
        if _lookup(db, receipt["command_id"]) != link:
            raise inconsistent()
    except sqlite3.IntegrityError:
        # The outer write gate must roll back and may re-read a committed winner.
        raise sqlite3.IntegrityError("Agent evidence constraint failed.") from None
    except _INVALID:
        raise inconsistent() from None


def verify_deep(db: sqlite3.Connection) -> None:
    """Operator-only scan of both directions; normal admission never walks history."""
    from spine.ledger import trusted_agent_travel_evidence as travel

    with _snapshot(db):
        mixed = travel.has_travel_links(db)
        if mixed:
            if db.execute("""SELECT 1 FROM trusted_agent_timezone_messages m
                    WHERE m.travel_receipt_id IS NOT NULL AND NOT EXISTS (
                       SELECT 1 FROM trusted_agent_travel_links l WHERE l.command_receipt_id=m.command_receipt_id)
                    LIMIT 1""").fetchone():
                raise inconsistent()
            for (command_id,) in db.execute("SELECT command_id FROM trusted_agent_travel_links"):
                if travel.lookup(db, command_id) is None:
                    raise inconsistent()
        for table, marker in (
            ("subject_timezone_resolutions", "s.agent_link_receipt_id IS NOT NULL AND"),
            ("trusted_agent_timezone_messages", "s.travel_receipt_id IS NULL AND" if mixed else ""),
        ):
            if db.execute(
                f"""SELECT 1 FROM {table} s WHERE {marker} NOT EXISTS (
                    SELECT 1 FROM trusted_agent_timezone_links l WHERE l.command_receipt_id=s.command_receipt_id)
                    LIMIT 1"""
            ).fetchone():
                raise inconsistent()
        for (command_id,) in db.execute("SELECT command_id FROM trusted_agent_timezone_links"):
            if _lookup(db, command_id) is None:
                raise inconsistent()
