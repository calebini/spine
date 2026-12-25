"""Exhaustive SPINE-112 reference for synthetic UTC ledgers, outside measured requests.

Read only canonical tables. No proposed postings, eligibility SQL or pager helpers.
The caller is already admitted. The test calendar has at most one label target.
"""

from collections import defaultdict


def oracle(db, now, subject="owner", targets=("other",)):
    deadlines, members, grants = [], [], []
    groups, callers, shared = {}, set(), set()
    adopted = {r[0] for r in db.execute("SELECT group_id FROM adopted_access_groups")}
    active = {r[0] for r in db.execute("SELECT group_id FROM subject_groups WHERE status='active'")}
    revisions = {
        tuple(r)
        for r in db.execute("SELECT membership_id,revision,role,status,starts_at_utc,ends_at_utc FROM subject_membership_revisions")
    }
    memberships = []
    for row in db.execute(
        "SELECT group_id,subject_id,membership_id,current_revision,role,status,starts_at_utc,ends_at_utc FROM subject_memberships"
    ):
        group, person, mid, _, role, status, start, end = row
        if group not in active or status != "active" or end is not None or tuple(row[2:]) not in revisions:
            continue
        memberships.append((group, person, start))
        if person != subject:
            continue
        if start > now:
            if group in adopted or targets:
                deadlines.append(start)
        else:
            callers.add(group)
            if group in adopted:
                assert group not in groups
                groups[group] = role
                members.append(mid)

    # Directory proof uses all active shared groups, not just adopted ones.
    for group, person, start in memberships:
        if person in targets and group in callers:
            if start > now:
                deadlines.append(start)
            else:
                shared.add(group)

    owners = dict(db.execute("SELECT item_id,current_revision FROM item_access_owners"))
    operations = defaultdict(set)
    for gid, rev, op in db.execute("SELECT grant_id,revision,operation FROM access_grant_operations"):
        operations[gid, rev].add(op)
    fields = (
        "resource_kind,resource_id,resource_owner_revision,grantee_kind,grantee_subject_id,"
        "grantee_group_id,status,starts_at_utc,ends_at_utc,created_by_command_id,grantor_subject_id"
    )
    history = {tuple(r) for r in db.execute(f"SELECT grant_id,revision,{fields} FROM access_grant_revisions")}
    for row in db.execute(f"SELECT grant_id,current_revision,{fields} FROM access_grants"):
        gid, rev, kind, item, fence, grantee, person, group, status, start, end, _, _ = row
        if kind != "item" or status != "active" or owners.get(item) != fence or tuple(row) not in history:
            continue
        if not ((grantee == "subject" and person == subject) or (grantee == "subject_group" and group in groups)):
            continue
        ops = operations[gid, rev]
        if ops not in ({"item.read"}, {"item.read", "item.edit"}) or (end is not None and end <= now):
            continue
        if start > now:
            deadlines.append(start)
        else:
            grants.append((gid, rev, item, fence, tuple(sorted(ops))))
            if end is not None:
                deadlines.append(end)
    return {
        "groups": groups,
        "members": sorted(members),
        "grants": sorted(grants),
        "deadline": min(deadlines, default=None),
        "directory": sorted(shared),
    }
