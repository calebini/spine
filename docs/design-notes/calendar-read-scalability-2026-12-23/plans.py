"""SPINE-112 offline statement shapes. Only used on disposable test fixtures."""

import re
from pathlib import Path

BATCH = 100
# All driving tuples are non-null. No LIMIT after a permissions post-filter.
RANGE = "c.owner_kind IS q.k AND c.owner_id IS q.o AND c.lane IS q.l"
PART = RANGE + " AND c.pin_key IS q.p"
BASIS = PART + " AND c.basis IS q.b"
SQL = {
    "stamp": (
        "k,o",
        """SELECT q.k,q.o,c.generation FROM q LEFT JOIN calendar_owner_stamp c
        ON c.owner_kind IS q.k AND c.owner_id IS q.o""",
    ),
    "directory": ("k,o,l", f"SELECT c.* FROM q CROSS JOIN calendar_zone_set c WHERE {RANGE}"),
    "evaluate": (
        "k,o,l",
        f"""SELECT c.item_id FROM q CROSS JOIN calendar_item c INDEXED BY calendar_evaluate
        WHERE {RANGE} AND c.class='evaluate'""",
    ),
    "fallback": (
        "k,o,l,p",
        f"""SELECT c.item_id FROM q CROSS JOIN calendar_item c INDEXED BY calendar_start
        WHERE {PART} AND c.class='stable'""",
    ),
    "start": (
        "k,o,l,p,b,a,z",
        f"""SELECT c.item_id FROM q CROSS JOIN calendar_item c INDEXED BY calendar_start
        WHERE {BASIS} AND c.class='stable' AND c.lo>=q.a AND c.lo<q.z""",
    ),
    "cover": (
        "k,o,l,p,b,d,j",
        f"""SELECT c.item_id FROM q CROSS JOIN calendar_cover c
        WHERE {BASIS} AND c.level IS q.d AND c.block IS q.j""",
    ),
    "check": (
        "id",
        """SELECT a.item_id,a.owner_kind,coalesce(a.owner_subject_id,a.owner_group_id),a.current_revision,
        c.item_version,c.owner_kind,c.owner_id,c.owner_revision,c.lane,c.class,c.pin_key,c.basis,c.lo,c.hi,i.current_version
        FROM q CROSS JOIN item_access_owners a INDEXED BY sqlite_autoindex_item_access_owners_1
        CROSS JOIN calendar_item c INDEXED BY sqlite_autoindex_calendar_item_1
        CROSS JOIN coordination_items i INDEXED BY sqlite_autoindex_coordination_items_1
        WHERE a.item_id=q.id AND c.item_id=q.id AND i.item_id=q.id""",
    ),
    "owner": (
        "id,k,o,s",
        """SELECT n.relation_id,n.root_id,n.opposite_id,n.side,n.owner_revision
        FROM q CROSS JOIN calendar_neighbor n
        WHERE n.root_id IS q.id AND n.owner_kind IS q.k AND n.owner_id IS q.o AND n.side IS q.s
        AND n.publication<=CAST(? AS INTEGER)""",
    ),
    "pair": (
        "s,t",
        """SELECT r.relation_id,r.source_item_id,r.target_item_id,'out',NULL
        FROM q CROSS JOIN coordination_item_relations r INDEXED BY calendar_bare_relation_endpoints_idx
        WHERE r.source_item_id IS q.s AND r.target_item_id IS q.t
        AND r.relation_status='active' AND (r.metadata_json IS NULL OR r.metadata_json='{}')""",
    ),
    "verify": (
        "id",
        """SELECT r.relation_id,r.source_item_id,r.target_item_id,r.relation_type,r.relation_status,
        s.owner_kind,coalesce(s.owner_subject_id,s.owner_group_id),s.current_revision,
        t.owner_kind,coalesce(t.owner_subject_id,t.owner_group_id),t.current_revision
        FROM q CROSS JOIN coordination_item_relations r INDEXED BY sqlite_autoindex_coordination_item_relations_1
        CROSS JOIN item_access_owners s INDEXED BY sqlite_autoindex_item_access_owners_1
        CROSS JOIN item_access_owners t INDEXED BY sqlite_autoindex_item_access_owners_1
        WHERE r.relation_id=q.id AND s.item_id=r.source_item_id AND t.item_id=r.target_item_id
        AND r.relation_status='active' AND (r.metadata_json IS NULL OR r.metadata_json='{}')""",
    ),
    "summary": (
        "id",
        """SELECT i.item_id,i.item_type,i.status,CAST(i.current_version AS TEXT) AS current_version,v.title,
        CASE i.item_type WHEN 'event' THEN e.event_status WHEN 'task' THEN t.task_status END AS detail_status
        FROM q CROSS JOIN coordination_items i INDEXED BY sqlite_autoindex_coordination_items_1
        CROSS JOIN coordination_item_versions v INDEXED BY sqlite_autoindex_coordination_item_versions_1
        LEFT JOIN event_details e INDEXED BY sqlite_autoindex_event_details_1 ON e.item_id=i.item_id AND e.version=i.current_version
        LEFT JOIN task_details t INDEXED BY sqlite_autoindex_task_details_1 ON t.item_id=i.item_id AND t.version=i.current_version
        WHERE i.item_id=q.id AND v.item_id=i.item_id AND v.version=i.current_version""",
    ),
}


def statement(name, count, limit=1001):
    assert 1 <= count <= BATCH
    assert type(limit) is int and 1 <= limit <= 1001
    names, query = SQL[name]
    shape = "(" + ",".join("?" for _ in names.split(",")) + ")"
    return f"WITH q({names}) AS (VALUES {','.join([shape] * count)}) {query} LIMIT {limit}"


def install(db):
    spec = Path("specs/application-calendar-storage.md").read_text()
    blocks = re.findall(r"`{3}sql\n(.*?)\n`{3}", spec, re.S)
    assert len(blocks) == 4
    with db:
        for block in blocks:
            for ddl in block.strip().rstrip(";").split(";"):
                db.execute(ddl)
        db.execute("INSERT INTO calendar_projection VALUES(1,1,?,0)", ("a" * 32,))


def explain(db, name, count, limit=1001, *, full=False):
    sql = statement(name, count, limit)
    args = [1] * sql.count("?")
    eqp = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + sql, args)]
    code = [tuple(r) for r in db.execute("EXPLAIN " + sql, args)]
    if full:
        print(name, count, eqp)
        for row in code:
            print(*row[:7])
    return eqp, code


# (fixed, driving tuple incl terminal check, extra per emitted match).
# Derived from EXPLAIN below; not a fit to measured sample costs.
VM = {
    "stamp": (10, 21, 0),
    "directory": (10, 12, 10),
    "evaluate": (10, 12, 5),
    "fallback": (10, 14, 5),
    "start": (10, 23, 5),
    "cover": (10, 20, 5),
    "check": (15, 40, 0),
    "owner": (10, 18, 9),
    "pair": (11, 10, 10),
    "verify": (19, 41, 0),
    "summary": (20, 67, 0),
}


def prepare_allowance(name):
    # Experimental charges, not portable SQLite guarantees. STAT4 changes
    # compilation cost even with an identical range-seek program.
    return 256 if name == "start" else 128


def reserve(name, keys, emits=0):
    base, key, match = VM[name]
    return (base + prepare_allowance(name)) * ((keys + BATCH - 1) // BATCH) + key * keys + match * emits


def prove(db, name, n, limit):
    """Check the specific 3.53.2 VALUES-coroutine plan. Reject unrecognized loops."""
    eqp, code = explain(db, name, n, limit)
    assert all(
        "AUTOMATIC" not in p
        and "TEMP" not in p
        and (not p.startswith("SCAN ") or p in {"SCAN q", "SCAN CONSTANT ROW"} or re.fullmatch(r"SCAN \d+ CONSTANT ROWS?", p))
        for p in eqp
    ), eqp
    searches = [p for p in eqp if p.startswith("SEARCH ")]
    # EQP field count includes the upper fence as well as equality fields.
    prefix = {
        "stamp": [2],
        "directory": [3],
        "evaluate": [3],
        "fallback": [4],
        "start": [7],
        "cover": [7],
        "check": [1, 1, 1],
        "owner": [3] if SQL["owner"][0] == "id,k,o" else [5],
        "pair": [2],
        "verify": [1, 1, 1],
        "summary": [1, 2, 2, 2],
    }
    assert [p.count("?") for p in searches] == prefix[name], eqp
    op = [row[1] for row in code]
    w = len(SQL[name][0].split(","))
    end = op.index("EndCoroutine")
    assert op[:end] == ["Init", "InitCoroutine"] + (["Variable"] * w + ["Yield"]) * n
    driver = op.index("Yield", end)
    halt = op.index("Halt")
    assert op[halt - 1] == "Goto" and code[halt - 1][3] == driver
    assert code[driver][3] == halt and op.count("ResultRow") == 1
    assert op.count("Next") <= 1
    extra = 0
    if "Next" in op:
        nxt = op.index("Next")
        upper = code[nxt][3]
        assert op[upper] in {"IdxGT", "IdxGE"}
        assert set(op[upper + 1 : nxt]) <= {"DeferredSeek", "Column", "String8", "Null", "ResultRow", "DecrJumpZero"}
        assert upper < op.index("ResultRow") < nxt
        extra = nxt + 1 - upper
    # In a LEFT JOIN the jump back to set the match flag can run once:
    # after synthetic null extension, the repeated IfPos must jump forward.
    flags = 0
    for pc, opcode, _reg, target, *_ in code[driver : halt - 1]:
        if opcode in {"SeekGE", "IdxGT", "IdxGE", "IfPos", "Ne", "IsNull", "NotNull", "DecrJumpZero"}:
            assert target > pc, (name, pc, opcode, target)
        if opcode == "Goto" and target < pc:
            assert op[target] == "Integer" and code[target][2] == 1
            guard = code[target][3]
            assert any(r[1] == "IfPos" and r[2] == guard and r[3] > pc for r in code[target:pc])
            flags += 1
        assert opcode in {
            "Copy",
            "Affinity",
            "IsNull",
            "NotNull",
            "SeekGE",
            "IdxGT",
            "IdxGE",
            "IfPos",
            "Integer",
            "Ne",
            "Yield",
            "NullRow",
            "Next",
            "Goto",
            "Null",
            "Cast",
            "String8",
            "Variable",
            "DeferredSeek",
            "Column",
            "ResultRow",
            "DecrJumpZero",
        }, (name, opcode)
    # Count one final consumer Yield, one full worst-case exit (including
    # the upper fence) per key, plus the whole result loop for each hit.
    terms = (len(op) - (end - 2) - (halt - driver) + 1, w + 1 + halt - driver - max(0, extra - 1) + flags, extra)
    assert all(v <= ceiling for v, ceiling in zip(terms, VM[name], strict=True)), (name, n, limit, terms)
    return eqp
