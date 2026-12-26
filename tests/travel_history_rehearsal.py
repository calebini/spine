"""Fixed SPINE-114 history vectors for disposable storage tests, not a travel writer."""

from spine.commands.subject_timezones import _receipt as local_receipt
from spine.core.canonical_json import canonical_json_text
from spine.core.hashing import hash_canonical_json
from spine.ledger.command_evidence import command_receipt, insert_command_receipt
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.receipts import receipt_from_row
from spine.ledger.subject_timezone_mutations import append
from spine.ledger.subject_timezone_verification import _History
from tests.test_trusted_agent_travel_period_contracts import COMMITS, FIXTURES, key, read

WIRE = read(FIXTURES / "wire.json")
COMMAND = "subject_timezone.travel.change"
TARGET = "subject_lynn"
START = "2026-11-30T00:00:00Z"


def seed_people(db):
    db.executemany(
        "INSERT INTO subjects VALUES (?,'person',?,'active',?,?)",
        [("subject_" + name.lower(), name, START, START) for name in ("Lynn", "Caleb", "Jo")],
    )
    db.execute("INSERT INTO subject_memberships VALUES ('membership_lynn','group_family',?,'admin','active',?,NULL,2)", (TARGET, START))
    db.executemany(
        "INSERT INTO subject_membership_revisions VALUES ('membership_lynn',?,?,'active',?,NULL,NULL,NULL,NULL,NULL)",
        [(1, "member", START), (2, "admin", START)],
    )


def _people(db):
    from tests.travel_grant_rehearsal import seed_grant

    seed_grant(db)
    seed_people(db)
    db.execute(
        "INSERT INTO ledger_access_state VALUES (1,?,'fixture','multi_user','trusted_identity',10,1)", (read_ledger_instance_id(db),)
    )


def _home(db, before, zone, at):
    change = {"kind": "set_home", "timezone": zone}
    request = {
        "contract_version": "spine.subject-timezones.v1",
        "command_id": f"local-home-{before}",
        "subject_id": TARGET,
        "actor_subject_id": TARGET,
        "expected_revision": str(before),
        "change": change,
    }
    receipt = local_receipt(request, before + 1, at)
    insert_command_receipt(db, receipt)
    audit = receipt["result_identity_facts"]["audit_id"]
    db.execute(
        "INSERT INTO subject_timezone_audit VALUES (?,?,?,?,'self',?,?,?,?,NULL)",
        (audit, receipt["command_receipt_id"], TARGET, TARGET, at, before, before + 1, canonical_json_text(change)),
    )
    append(db, TARGET, before + 1, zone, audit, None, adding=False)


def _receipt(link):
    proposal = link["proposal"]
    request = proposal["request"]
    return command_receipt(
        command=COMMAND,
        command_id=proposal["command_id"],
        actor_subject_id=link["actor_subject_id"],
        action_timestamp_utc=link["action_timestamp_utc"],
        effect="subject_timezone_updated" if link["changed"] else "subject_timezone_unchanged",
        semantic_facts={
            "contract_version": request["contract_version"],
            "actor_subject_id": link["actor_subject_id"],
            "subject_id": TARGET,
            "instruction_sha256": hash_canonical_json(request["instruction"]),
        },
        result_identity_facts={
            "subject_id": TARGET,
            "revision": link["revision"],
            "changed": link["changed"],
            "audit_id": link["audit_id"],
        },
    )


def _change(proposal):
    instruction = proposal["request"]["instruction"]
    return {k: v for k, v in instruction.items() if k != "selector"} | {"period_id": proposal["period_id"]}


def seed_travel(db, *, only_add=False):
    """Caller owns the transaction. Store the frozen Toronto example, including two local home edits."""
    assert db.execute("PRAGMA database_list").fetchone()["file"] == ""
    _people(db)
    home = "Europe/Paris"
    _home(db, 0, home, "2026-12-31T12:00:00Z")
    for name in COMMITS:
        if name == "unchanged":
            home = "Europe/London"
            _home(db, 3, home, "2027-01-03T12:00:00Z")
        link = WIRE[name]
        proposal = link["proposal"]
        rid, audit = link["command_receipt_id"], link["audit_id"]
        change = _change(proposal)
        insert_command_receipt(db, _receipt(link))
        db.execute(
            "INSERT INTO subject_timezone_audit VALUES (?,?,?,?,'trusted_agent_travel',?,?,?,?,?)",
            (
                audit,
                rid,
                TARGET,
                link["actor_subject_id"],
                link["action_timestamp_utc"],
                proposal["expected_revision"],
                link["revision"],
                canonical_json_text(change),
                rid,
            ),
        )
        if link["changed"]:
            interval = proposal["interval"]
            period = WIRE["correct"]["proposal"]["request"]["instruction"]["period"] if name == "withdraw" else change["period"]
            delta = {
                "period_id": proposal["period_id"],
                "status": "withdrawn" if name == "withdraw" else "live",
                "period_json": canonical_json_text(period),
                "start_utc": interval["start"]["utc_instant"],
                "end_utc": interval["end"]["utc_instant"],
                "start_conversion_json": canonical_json_text(interval["start"]),
                "end_conversion_json": canonical_json_text(interval["end"]),
            }
            append(db, TARGET, int(link["revision"]), home, audit, delta, adding=name == "add")
        db.execute(
            "INSERT INTO trusted_agent_travel_links VALUES (?,?,?,?)",
            (rid, proposal["command_id"], link["receipt_ref"], canonical_json_text(link)),
        )
        if only_add:
            break


def _historical_authority(db, link):
    proposal = link["proposal"]
    auth = proposal["authority"]
    binding = proposal["request"]["admission"]["binding"]
    assert binding["ledger_instance_id"] == read_ledger_instance_id(db)
    group, actor = binding["owner_group_id"], binding["agent_subject_id"]
    at = link["action_timestamp_utc"]
    for pin, subject in ((auth["agent_membership"], actor), (auth["target_membership"], TARGET)):
        assert db.execute(
            """SELECT 1 FROM subject_memberships m JOIN subject_membership_revisions h USING(membership_id)
               WHERE m.membership_id=? AND m.group_id=? AND m.subject_id=? AND h.revision=? AND h.role=?
                 AND h.status='active' AND h.starts_at_utc<=? AND (h.ends_at_utc IS NULL OR h.ends_at_utc>?)""",
            (pin["membership_id"], group, subject, pin["revision"], pin["role"], at, at),
        ).fetchone()
    operations = db.execute(
        """SELECT operation FROM access_grant_revisions h JOIN access_grant_operations USING(grant_id,revision)
           WHERE h.grant_id=? AND h.revision=? AND resource_kind='subject_group_travel_periods'
             AND resource_id=? AND resource_owner_revision=1 AND grantee_kind='subject'
             AND grantee_subject_id=? AND grantee_group_id IS NULL AND status='active'
             AND changed_at_utc<=? AND starts_at_utc<=? AND (ends_at_utc IS NULL OR ends_at_utc>?)""",
        (auth["grant_id"], auth["grant_revision"], group, actor, at, at, at),
    )
    assert [op for (op,) in operations] == [auth["operation"]]


def verify_travel_history(db):
    """Compare every stored link with the ratified vectors and its historical joins, never current authority or zone data."""
    links = {row["command_receipt_id"]: row for row in db.execute("SELECT * FROM trusted_agent_travel_links")}
    for source in (
        f"command_receipts WHERE command='{COMMAND}'",
        "subject_timezone_audit WHERE authority='trusted_agent_travel' OR travel_link_receipt_id IS NOT NULL",
        "trusted_agent_timezone_messages WHERE travel_receipt_id IS NOT NULL",
    ):
        assert {rid for (rid,) in db.execute("SELECT command_receipt_id FROM " + source)} == links.keys()
    if not links:
        return
    expected = [WIRE[name] for name in COMMITS[: len(links)]]
    assert links.keys() == {link["command_receipt_id"] for link in expected}
    for link in expected:
        rid = link["command_receipt_id"]
        proposal = link["proposal"]
        cid = proposal["command_id"]
        # Exact byte comparison also rejects changed approval, intent, actor, selector or grant pins.
        assert tuple(links[rid]) == (rid, cid, link["receipt_ref"], canonical_json_text(link))
        _historical_authority(db, link)
        row = db.execute("SELECT * FROM command_receipts WHERE command_id=?", (cid,)).fetchone()
        assert row
        receipt = receipt_from_row(row)
        assert receipt == _receipt(link)
        for field in ("semantic_facts", "result_identity_facts"):
            assert row[field + "_json"] == canonical_json_text(receipt[field])
        assert receipt["command_receipt_id"] == rid and receipt["semantic_facts_hash"] == link["semantic_facts_hash"]
        for table in ("subject_timezone_resolutions", "trusted_agent_timezone_links", "web_receipt_links"):
            assert not db.execute(f"SELECT 1 FROM {table} WHERE command_receipt_id=?", (rid,)).fetchone()
        claims = db.execute("SELECT * FROM trusted_agent_timezone_messages WHERE command_receipt_id=?", (rid,))
        assert {tuple(row) for row in claims} == {
            (*key(proposal["request"]["admission"]["observation"]), rid, "origin", None, rid),
            (*key(link["approval"]["admission"]["observation"]), rid, "confirmation", None, rid),
        }
    _preference_history(db, expected)


def _preference_history(db, expected):
    history = _History()
    audits = db.execute(
        """SELECT a.*,c.command,c.command_id,c.effect,c.item_id,c.target_version,c.created_at_utc,c.semantic_facts_hash,
                  c.semantic_facts_json,c.result_identity_facts_json,c.actor_subject_id AS receipt_actor,
                  c.action_timestamp_utc AS receipt_time FROM subject_timezone_audit a
           JOIN command_receipts c USING(command_receipt_id) WHERE a.subject_id=?
           ORDER BY a.after_revision,a.before_revision,a.audit_id""",
        (TARGET,),
    )
    pending = {link["command_receipt_id"]: link for link in expected}
    for audit in audits:
        rid = audit["command_receipt_id"]
        if rid not in pending:
            assert audit["travel_link_receipt_id"] is None
            history.apply(db, audit)  # v1 local receipt, prior aggregate and carried home
            continue
        link = pending.pop(rid)
        proposal = link["proposal"]
        change = _change(proposal)
        before, after = int(proposal["expected_revision"]), int(link["revision"])
        assert before == history.revision
        assert audit[:10] == (
            link["audit_id"],
            rid,
            TARGET,
            link["actor_subject_id"],
            "trusted_agent_travel",
            link["action_timestamp_utc"],
            before,
            after,
            canonical_json_text(change),
            rid,
        )
        aggregate = db.execute("SELECT * FROM subject_timezone_revisions WHERE audit_id=?", (link["audit_id"],)).fetchone()
        period_id = proposal["period_id"]
        prior = history.periods.get(period_id)
        assert proposal["selected_period_revision"] == (str(prior["revision"]) if prior else None)
        if link["changed"]:
            assert aggregate and tuple(aggregate) == (TARGET, after, history.home, link["audit_id"])
            period = db.execute(
                "SELECT * FROM subject_timezone_period_revisions WHERE subject_id=? AND revision=?", (TARGET, after)
            ).fetchone()
            assert period and period["period_id"] == period_id
            history._apply_period(period, change)  # includes historical arithmetic, non-overlap and tombstone copy checks
            history.revision = after
        else:
            assert before == after and aggregate is None
            assert prior and prior["status"] == "live" and prior["period_json"] == canonical_json_text(change["period"])
        period = history.periods[period_id]
        assert str(period["revision"]) == link["period_revision"]
        for side in ("start", "end"):
            assert period[side + "_conversion_json"] == canonical_json_text(proposal["interval"][side])
    assert not pending
    history.check_projection(db, TARGET)
