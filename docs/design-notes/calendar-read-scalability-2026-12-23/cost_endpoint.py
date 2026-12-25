"""Private lab: container summaries and grant-only context; no endpoint installed."""

from copy import deepcopy
from unittest.mock import patch

import container_cost as cc
import measurement
from cost_gate import execute, ob, start, w

from spine.web.calendar_placement import CalendarSchemas


def seed(x):
    for item, key in [("project", ob.GROUP), ("collection", ob.PRIVATE)]:
        with x.db:
            x.db.execute("INSERT INTO coordination_items VALUES(?,?,1,'active',?,?,NULL)", (item, item, ob.AT, ob.AT))
            cc._insert_item_version(
                x.db,
                producer="item_create",
                item_id=item,
                version=1,
                title=item,
                summary=None,
                source_ref=None,
                created_at_utc=ob.AT,
                created_by_subject_id="owner",
            )
            cc.insert_snapshot(x.db, item, 1, [])
        x.provision(item_adoptions=[dict(operation="create", item_id=item, expected_item_version="1", owner_scope=w.scope(key))])
        with x.db:
            x.db.execute("INSERT INTO calendar_item VALUES(?,1,?,?,1,'excluded','excluded','',NULL,NULL,NULL)", (item, *key))
    w.bare(x, x.ids[0], "project", "proj")
    w.bare(x, "collection", x.ids[0], "coll", "depends_on")
    w.bare(x, "project", x.extra[0], "second")
    with ob.tx(x.db, True):
        ob.batch(x.db, [("permit", "collection", ob.SELF, ob.AT, None, "read")])


def context_schemas(x):
    # Private in-memory type adapter exclusively for synthetic results.
    # Keep all ordinary endpoint validation, rejecting mixed detail fields.
    registry = x.calendar.pager.schemas.sections._registry
    docs = [deepcopy(registry[k].contents) for k in registry if k.startswith("https://cortext.local/")]
    (sections,) = [d for d in docs if d["$id"].endswith("/sections.schema.json")]
    original = sections["$defs"]["endpoint"]
    more = deepcopy(original)
    for k in ("if", "then", "else"):
        del more[k]
    more["properties"].update(item_type={"enum": ["project", "collection"]}, detail_status={"type": "null"})
    sections["$defs"]["endpoint"] = {"oneOf": [original, more]}
    return CalendarSchemas.from_documents(docs)


def run():
    discover = w.discover
    authority = w.authority
    query = measurement.Meter.query

    def select(s, b, editable):
        # Exclude only canonically verified nonroot types from root discovery;
        # restore exact grant access for the link probes in the same snapshot.
        def roots(s):
            authority(s)
            for item in list(b.shared):
                (kind,) = s.db.execute("SELECT item_type FROM coordination_items WHERE item_id=?", (item,)).fetchone()
                assert kind in ("task", "event", "collection", "project")
                if kind in ("project", "collection"):
                    removed[item] = b.shared.pop(item)

        removed = {}
        with patch.object(w, "authority", roots):
            result = discover(s, b, editable)
        b.shared.update(removed)
        return result

    def summaries(b, db, name, tuples, limit=1001):
        rows = query(b, db, name, tuples, limit)
        if name != "summary":
            return rows
        assert len(rows) == len(tuples)
        result = []
        for row in rows:
            endpoint = dict(row)
            event = endpoint.pop("event_status")
            task = endpoint.pop("task_status")
            kind = endpoint["item_type"]
            assert (event is not None, task is not None) == (kind == "event", kind == "task")
            endpoint["detail_status"] = event or task
            result.append(endpoint)
        return result

    with ob.fixture(5) as x:
        seed(x)
        start(x)
        original = x.calendar.pager.schemas
        adapter = context_schemas(x)
        x.schemas = adapter
        with (
            patch.object(w, "discover", select),
            patch.dict(cc.plans.SQL, summary=(cc.COLUMNS, cc.STRICT)),
            patch.object(measurement.Meter, "query", summaries),
            patch.object(x.calendar.pager, "schemas", adapter),
            patch.object(x.calendar.contracts, "schemas", adapter),
        ):
            cache = {}
            for stats in (0, 1):
                if stats:
                    w.old.analyze(x)
                for case, limit in (("all", 100), ("first", 1), ("next", 1)):
                    page, b, _ = execute(
                        x,
                        f"endpoint/{stats}/{case}",
                        mode="links",
                        limit=limit,
                        cursor=cache["first"]["next_cursor"] if case == "next" else None,
                    )
                    assert cache.setdefault(case, page) == page
                    assert b.candidates == 5 and all(e["item_id"] in x.ids for e in page["entries"])
                    assert x.extra[0] not in str(page)
                    if case == "all":
                        graph = page["link_map"]
                        assert {r["relation_id"] for r in graph["relations"]} == {"edge", "proj", "coll"}
                        assert {e["item_id"] for e in graph["endpoints"] if e["detail_status"] is None} == {"project", "collection"}
                        assert not original.link_map.is_valid(graph) and adapter.link_map.is_valid(graph)
                        print(
                            "CONTAINER",
                            stats,
                            "optional bytes incl standalone",
                            b.bytes["optional"],
                            "match/verified/missing",
                            *[b.passes[0][key] for key in ("matches", "verify_rows", "summary_rows")],
                        )

            def opaque():
                with ob.tx(x.db):
                    x.db.execute("""UPDATE coordination_item_relations SET metadata_json='{"opaque":true}' WHERE relation_id='proj'""")

            execute(x, "endpoint/edge-lost", mode="links", race=opaque, expect="access_changed")
            with ob.tx(x.db):
                x.db.execute("UPDATE coordination_item_relations SET metadata_json='{}' WHERE relation_id='proj'")

            def hide():
                with ob.tx(x.db, True):
                    ob.revoke(x.db, "permit")

            execute(x, "endpoint/revoke", mode="links", race=hide, expect="access_changed")
            execute(x, "endpoint/stale", mode="links", cursor=cache["first"]["next_cursor"], expect="access_changed")
            page, _, _ = execute(x, "endpoint/refresh", mode="links", limit=100)
            assert {r["relation_id"] for r in page["link_map"]["relations"]} == {"edge", "proj"}
            assert "collection" not in str(page["link_map"])
