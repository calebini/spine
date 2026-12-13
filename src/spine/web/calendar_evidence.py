"""Batch the v2 agenda's authorized evidence over current calendar parents."""

from __future__ import annotations

from collections import Counter

from spine.web.errors import WebError
from spine.web.read_sections import APPLICATION_PROOF, PROJECTION, TYPES, discloses_application, proves_inline_location

SUMMARIES = ("policies", "work", "attempts")


def _locations(snapshot, roots):
    # A primary edge alone does not grant disclosure of a shared location.
    # Join receipts only for current edges and check the same inline authoring
    # proof as v2, including locations retained through a version change.
    rule = snapshot.contracts.artifacts[PROJECTION]["sections"]["primary_location"]
    result = dict.fromkeys(roots, (None, 0))
    marks = ",".join("?" for _ in roots)
    rows = snapshot.db.execute(
        f"""SELECT il.item_id,il.item_location_id,il.role,l.location_id,l.label,l.kind,l.address_text,
                   cr.command,cr.command_id,cr.semantic_facts_json,cr.result_identity_facts_json
            FROM coordination_items i
            CROSS JOIN item_locations il ON il.item_id=i.item_id AND il.version=i.current_version AND il.role='primary'
            CROSS JOIN locations l ON l.location_id=il.location_id
            CROSS JOIN command_receipts cr INDEXED BY independent_read_creation_receipt_idx
              ON cr.item_id=il.item_id AND cr.command IN ('schedule.create','schedule.update')
            WHERE i.item_id IN ({marks})""",
        tuple(roots),
    )
    for row in rows:
        snapshot.budget.check()
        item = row["item_id"]
        if result[item] != (None, 0) or not proves_inline_location(row, item, row["location_id"]):
            continue
        value = {k: row[k] for k in rule["fields"] if row[k] is not None}
        try:
            snapshot.contracts.validate(TYPES, value, definition=rule["definition"])
        except WebError as exc:
            if exc.code != "invalid_request":
                raise
            result[item] = None
        else:
            result[item] = value, 1
    return result


def _policies(snapshot, roots, history):
    """Probe only self/group recipient indexes, never scan a hidden recipient set.

    Historical work is bound directly to the original policy and intent: do
    not infer it from today's policies or walk a chain of copied versions.
    """
    p = snapshot.permissions
    marks = ",".join("?" for _ in roots)
    versions = "coordination_item_versions v" if history else "coordination_items v"
    version = "v.version" if history else "v.current_version"
    routes, applications = {}, {}
    for kind, field, index, recipients in (
        ("subject", "recipient_subject_id", "notification_policies_subject_unique", [p.subject]),
        ("subject_group", "recipient_group_id", "notification_policies_group_unique", sorted(p.groups)),
    ):
        if not recipients:
            continue
        allowed = ",".join("?" for _ in recipients)
        rows = snapshot.db.execute(
            f"""SELECT n.item_id,n.version,n.policy_id,n.delivery_target_id,n.status,
                     d.owner_kind,d.owner_group_id,d.owner_subject_id,
                     (SELECT pp.notification_profile_application_id FROM notification_profile_application_policies pp
                      WHERE pp.notification_policy_id=n.policy_id) AS origin
                FROM {versions}
                CROSS JOIN notification_policies n INDEXED BY {index}
                  ON n.item_id=v.item_id AND n.version={version}
                CROSS JOIN delivery_targets d ON d.delivery_target_id=n.delivery_target_id
                WHERE v.item_id IN ({marks}) AND n.recipient_kind='{kind}' AND n.{field} IN ({allowed})""",
            (*roots, *recipients),
        )
        for row in rows:
            snapshot.budget.check()
            route = row["delivery_target_id"]
            if route not in routes:
                # The read-only route predicate is ownership, not authority to
                # send. Never load the address or resolve an undisclosed route.
                routes[route] = p.scope(dict(row))
                if routes[route]:
                    p.touch("route", route, "read")
                    p.checked.add(("route", route, "read"))
            if not routes[route]:
                continue
            if row["origin"] is None:
                yield row
            else:
                applications.setdefault(row["origin"], []).append(row)

    # Many roots can pin the same profile or archetype. Check every
    # application, but probe each catalog resource only once per snapshot.
    catalog = {}
    for marks, batch in _batches(list(applications)):
        sql = APPLICATION_PROOF + f" WHERE a.notification_profile_application_id IN ({marks})"
        for application in snapshot.db.execute(sql, batch):
            snapshot.budget.check()
            if discloses_application(p, application, catalog_cache=catalog):
                for row in applications[application["notification_profile_application_id"]]:
                    if row["item_id"] == application["item_id"]:
                        yield row


def _batches(ids):
    # Stay below SQLite's historical bind ceiling even on dense calendars.
    for i in range(0, len(ids), 500):
        batch = ids[i : i + 500]
        yield ",".join("?" for _ in batch), batch


def _work(snapshot, policy_ids):
    for marks, batch in _batches(policy_ids):
        yield from snapshot.db.execute(
            f"""SELECT w.item_id,w.work_instance_id,w.status
                FROM notification_policies n
                CROSS JOIN work_instances w INDEXED BY independent_read_work_policy_idx
                  ON w.notification_policy_id=n.policy_id AND w.item_id=n.item_id AND w.delivery_target_id=n.delivery_target_id
                WHERE n.policy_id IN ({marks}) AND w.notification_intent_id=n.notification_intent_id
                  AND w.notification_policy_item_version=n.version AND w.purpose_detail_ref IS NULL""",
            batch,
        )


def _attempts(snapshot, work):
    for marks, batch in _batches(list(work)):
        for row in snapshot.db.execute(
            f"""SELECT item_id,work_instance_id,attempt_status FROM side_effect_attempts INDEXED BY side_effect_attempts_work_instance_idx
                WHERE work_instance_id IN ({marks}) AND candidate_action_id IS NULL AND projection_id IS NULL""",
            batch,
        ):
            item = work[row["work_instance_id"]]
            if row["item_id"] in (None, item):
                yield item, row["attempt_status"]


def _summaries(snapshot, name, counters):
    definition = snapshot.contracts.artifacts[PROJECTION]["sections"][name]["definition"]
    field = "attempt_status" if name == "attempts" else "status"
    statuses = snapshot.contracts.schemas[TYPES]["$defs"][definition]["properties"][field]["enum"]
    result = {}
    for item, counts in counters.items():
        total = sum(counts.values())
        if counts.keys() - set(statuses):
            result[item] = None
        else:
            result[item] = {"count": str(total), "status_counts": {s: str(counts[s]) for s in statuses}}, total
    return result


def load_evidence(snapshot, roots, include):
    """Return (value, authorized row count) by section and item, inside the caller's optional meter."""
    if not roots:
        return {}
    result = {}
    if "primary_location" in include:
        result["primary_location"] = _locations(snapshot, roots)
    counters = {name: {item: Counter() for item in roots} for name in SUMMARIES if name in include}
    if not counters:
        return result

    history = "work" in counters or "attempts" in counters
    policy_ids = []
    for row in _policies(snapshot, roots, history):
        item = row["item_id"]
        if "policies" in counters and row["version"] == int(roots[item]["current_version"]):
            counters["policies"][item][row["status"]] += 1
        if history:
            policy_ids.append(row["policy_id"])
    work = {}
    for row in _work(snapshot, policy_ids):
        snapshot.budget.check()
        if "work" in counters:
            counters["work"][row["item_id"]][row["status"]] += 1
        if "attempts" in counters:
            work[row["work_instance_id"]] = row["item_id"]
    for item, status in _attempts(snapshot, work):
        snapshot.budget.check()
        counters["attempts"][item][status] += 1
    result.update({name: _summaries(snapshot, name, counts) for name, counts in counters.items()})
    return result
