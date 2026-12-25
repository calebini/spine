# Mandatory item ownership

Status: **Draft amendment · SPINE-112 · 2026-12-23.** Direction selected;
not ratified or implemented. This changes authoring, not just calendar
indexing. Released commands and existing ledgers retain their current
behavior until an explicit successor cutover.

## 1. One owner at creation

Every committed coordination item has exactly one **access owner**:
an existing subject or subject group, identified by kind and stable ID.
This applies to every item kind, including archived items, projects and
collections. No system owner, placeholder or ownerless intermediate commit.
An occurrence, version, reminder or relationship is not another item.

Use the existing [permissions model](permissions.md#3-resource-ownership)
and [owner header and history](permission-enforcement-and-web-admission.md#32-item-access-ownership).
The group can own an item; its designated owner and admins do not own
that item personally. Ownership determines the applicable access rules.
It does not assign work, add participants, confer membership, grant
delivery or approve disclosure. A task's `owner` role is not this owner.

### Supplying the scope

| Creation path | Single source of ownership |
|---|---|
| Ordinary trusted-local `event.create`, `task.create`, all `schedule.create` variants and `schedule.related_task.create` | Require an explicit typed scope on the successor create. The related task needs its own scope; a link is not inheritance. |
| Protected web creates | Retain the checked outer `create_owner_scope` and existing creator-entitlement rules. Do not duplicate it inside the frozen domain request. |
| [Recurring task generation and restoration](recurring-related-task-storage.md#331-explicit-generated-item-ownership) | The rule's explicit `task_owner`, not the rule owner or the source event. |
| [Bound agent timezone lane](trusted-agent-timezone-scheduling.md), if enabled | Only the explicitly configured group admitted by that contract. No caller override or new chat authority. |
| Imports, other composites and future kinds | Require a resolved scope for each new item before committing it. No alternate unowned writer. |

An adapter may apply an operator-configured default for a specific context
**before** submission. For example, a family chat can map to a shared
group and a private chat to a subject. An explicit choice can replace a
default only where that caller may choose the scope. Without a definite
choice, ask before submitting. Spine never guesses from chat labels,
requester, executor, assignee, catalog, destination or parent. Do not
silently substitute a default for a rejected choice.

Builders and previews do not create or reserve ownership. Carry the
chosen scope through review to the actual create. Reject missing,
duplicate, conflicting, malformed, nonexistent, inactive or unauthorized
choices; recheck eligibility and authority in the write transaction.
Each choice names exactly one active subject or active group by ID;
validate the matching reference, never a display label. Preserve stricter
group, roster and authorization checks where the admitting path requires them.
Preserve each surface's denial and non-disclosure rules. Trusted-local
authority still requires neither a web realm nor an account.

## 2. One commit and one replay identity

Before any effect requiring ownership, establish the actual owner in
the owning transaction. Require one matching `item_access_owners` row
and immutable revision 1 with the true outer actor, timestamp, command
and receipt evidence. No creator entitlement from a local actor or
observed sender. Preserve proven web creator rights. Check the newly
created IDs at outer finalization, including composed and standalone
writers; do not scan history or require the header before its item exists.

Owner, item, supporting facts, any work and derived indexes, audit and
receipt commit or roll back together. Use the existing [single epoch and
savepoint rules](local-ownership-bootstrap.md#8-machine-package-and-exact-representations):
one access advance per changing outer transaction, not per child or layer.
Dry runs, failed writes, reads and replays leave no ownership effects.
No account setup, group adoption or realm promotion is implicit.

Bind the exact owner to normalized create intent and receipt evidence at
the admitting boundary. Retrying with another owner cannot transfer the
item or replay as the same intent. A matching replay does not install a
second owner or reevaluate a default. Preserve existing replay authority,
access checks and historical evidence, including pre-cutover receipts;
never accept an old ownerless request as a fresh write. Ordinary edits,
completion, recurrence changes and later owner inactivity neither remove
nor replace the owner. This amendment introduces no transfer command.

Preserve [ordinary-only fresh local rendering](notification-rendering-integration.md#33-fresh-trusted-local-creation-and-explicit-adoption).
Omit the separate adoption step after cutover, not the subsequent
presentation and disclosure checks or scheduler-ordering safeguards.
There is no new permission to include details in a reminder.

## 3. One-time migration

Resolve existing unowned items once, offline, **before** building the
[Calendar v2 indexes](application-calendar-storage.md#5-ownership-cutover).
Use the [ordered migration boundary](STORAGE_ATOMICITY_SPEC.md#3-migration-and-operational-boundary),
not a daemon, background job, login hook or ongoing online adoption API.

1. **Inventory and approve.** A read-only inventory covers every item
   lacking a header, including archived, terminal, undated and linked
   items. Broken or conflicting owner history is corruption, not an
   invitation to adopt. Review an explicit mapping from each exact item ID
   and current version to one eligible typed owner. Show the visibility
   consequence, including access to permitted history for a group's
   members. No wildcard, environment default or inferred mapping. Keep
   the mapping private and outside the repository. Approval binds the
   exact mapping, physical ledger instance, predecessor schema and access
   state (including logical ledger ID and epoch, or explicit absence).
2. **Revalidate under lock.** Stop readers and writers, verify a restorable
   backup, and re-enumerate inside the exclusive cutover transaction.
   Require exact set equality, unique items, unchanged versions, valid
   actor and eligible owner references, unchanged access state and
   matching approval. Preserve configured group-admission checks. Reject
   stale, surplus, duplicate, already-owned or missing entries. Stop for
   a new plan rather than skipping a row or choosing a fallback. A
   mapping cannot transfer an existing item or provision a missing group.
3. **Record the decision.** For a nonempty set write the same header and
   revision 1 evidence as above, with null creator entitlement. Use a
   real, audited migration identity and receipt binding the approved
   mapping digest, operator and time; never reuse an old create receipt.
   Bootstrap or advance the existing access epoch once. Preserve logical
   ledger identity, realm posture and recovery epoch. Do not call web
   promotion just to add owners. An empty set needs no mapping and
   creates no owner, access state, access audit or epoch advance.
4. **Verify before commit.** Prove one matching header and revision
   history per item, exact approved assignments and unchanged existing
   ownership. Preserve item IDs and versions, history, relationships,
   task assignments, grants, routes, disclosure, policies, work, attempts
   and old receipts. No notifications or scheduling side effects. Build
   and verify the derived indexes before admitting readers or writers.
   Any failure rolls back the entire step. A completed step is not
   applied again; never use a rerun or rebuild to reassign an item.

After cutover, missing ownership is an invariant violation, not a way
to hide an item, create public access or invite online repair. Reject
affected writes and fail closed on detected inconsistency without leaking
protected IDs. Full coverage checks belong to migration and deep
verification, never routine startup. Existing provisioning for other
resources, group governance and historical receipt checks remain distinct.

## 4. Before activation

Specify versioned local create and builder changes where needed, owner
identity derivation, command/replay and error mappings, migration input
and receipt formats, writer coverage, manifests and fixtures before
implementation. Do not widen frozen schemas in place. Fence every old
writer at cutover. No permanent compatibility mode or schema number here.

Required cases:

- Personal and group creates where supported, with and without a web
  realm. An event's participant, a task's assignee and a reminder's
  recipient can differ from the item owner. Exercise
  missing, invalid, stale and conflicting scope, plus a changed default
  between attempts. No accidental creator rights or disclosure.
- Fault after each of item, owner, history, work and receipt writes;
  include savepoints, multi-child transactions, concurrent creates,
  epoch overflow, dry runs, exact replay and changed-owner conflicts.
  Prove an ownerless legacy replay cannot create or adopt anything.
- Empty, fully owned and mixed ledgers. Include a private item, archived
  container and an unowned series with already-owned children. Reject
  incomplete, cross-ledger or stale mappings, interrupted backfill and
  mismatched evidence. Verify visibility and denial for members,
  nonmembers and explicit grantees, invalidation of pre-cutover proofs,
  no change to dispatch and no new grants.
