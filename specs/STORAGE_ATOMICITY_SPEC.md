# Spine Storage and Atomicity

Status: Draft v0.1 — authority consolidation; no runtime or schema change
Date: 2026-09-24
Scope: Spine-wide persistence ownership and delegation to feature storage leaves

## 1. Authority

This document is the Spine-wide persistence/atomicity owner. It consolidates the
existing boundaries in [architecture](architecture.md), [ontology](ontology.md),
and the [command contract](agent-command-contract.md); it does not replace their
domain semantics, replay identities, error precedence or feature-specific rules.
It was introduced with the facet-storage draft because no document at this path
previously existed. It is not a claim that a new storage engine has been implemented.

Feature leaves specify their physical tables, constraints, indexes, migration and
verification requirements. [Archetype facet storage](archetype-facet-storage.md)
owns those details for facets; [archetype facets](archetype-facets.md) retains logical
authority. In a conflict, do not implement a leaf as an implicit change to its parent
or logical owner: reconcile the owning contract explicitly first.

The draft [rendering integration leaf](notification-rendering-integration.md) proposes
catalog/disclosure and policy-presentation persistence plus a versioned extension to
the existing notification-rendering table. The accepted rendering-definition document
retains logical authority; this delegation does not ratify the leaf or activate DDL.

The draft [recurring-related-task storage leaf](recurring-related-task-storage.md)
owns that family's proposed tables, constraints, canonical identity/proof records,
indexes and migration requirements. [Recurring related tasks](recurring-related-tasks.md)
retains lifecycle/generation authority. This is delegation only: no runtime family,
schema number or migration is activated by adding the leaf.

The accepted [trusted-local ownership bootstrap leaf](local-ownership-bootstrap.md)
owns the existing access-state table's proposed local posture, single epoch/rollback
primitive and explicit promotion seam. Its source-only migration contract does not
activate DDL, change this document's transaction authority or allocate a schema.

The accepted [internal application operations leaf](internal-application-operations.md)
owns composition and in-memory mutation-state requirements for the selected
refactor. This document retains outer transaction, persistence and migration authority.
The leaf preserves existing allocator/finalizer obligations and feature-owned evidence;
it proposes no new tables, durable witness, public contract or migration.

The ratified [subject timezone storage leaf](subject-timezone-storage.md) defines
preference history, bounded interval reads, grant constraint changes, restricted
resolution evidence and migration checks. [Subject timezones](subject-timezones.md)
retains policy authority. This delegation neither reserves a schema nor activates
preference or scheduling behavior.

The ratified [calendar v2 storage leaf](application-calendar-storage.md)
defines the current-item, span, timezone-evidence, eligibility and
authorized-neighbor indexes, write coverage and migration checks for
[SPINE-112](application-calendar-scalability.md). It requires the
[mandatory ownership amendment](mandatory-item-ownership.md): resolve
all missing owners in the same offline migration transaction before
building the indexes. Thereafter every writer commits new items with
their owner headers and history. No online first-adoption preparation,
schema reservation or replacement of the existing schema-25 index.

## 2. Shared persistence boundary

- One canonical SQLite ledger owns coordination truth. Derived indexes and external
  projections are not alternative authorities.
- Writers enable foreign-key enforcement. A command's canonical rows, supporting
  sets, derived indexes, audit and receipt commit atomically or roll back together.
  Required side-effect attempt persistence remains owned by the notification/adapter
  contracts; database atomicity cannot roll back an external send.
- One outer command transaction owns commit/rollback. Nested helpers must not commit,
  open an independent writer, or execute scripts that implicitly end the transaction.
  See the existing [transaction boundary](../src/spine/ledger/transactions.py).
- Recheck current versions, replay identity and required authority inside the write
  transaction. Serialization alone does not excuse an omitted stale-version check.
  The owning command defines successful no-op/replay behavior and validation ordering.
- Immutable history is not rewritten by current catalog changes or index repair.
  A derived index is changed in the same commit as the canonical facts it represents.
  Missing/corrupt canonical history must not be repaired by guessing from that index.
- Routine preflight remains bounded schema/contract admission, not a full integrity,
  foreign-key or historical-invariant scan. Deep verification is the explicit
  operator/migration path defined by the command contract. Feature reads and failed
  preflight do not write durable records or perform opportunistic repairs.

## 3. Migration and operational boundary

Migrations use the existing ordered migration machinery and exact schema-object
manifest discipline. Feature implementation must publish matching schema-version,
packaged-manifest and migration tests before activation. A draft does not reserve the
next global schema number. Older writers must reject a newer unsupported schema.

### Managed operational schema (SPINE-112, successor only)

**Ratified amendment v1.0.0 · 2026-12-26.** This section only; no runtime or migration authorization.

For existing formats the [current preflight rule](agent-command-contract.md)
continues to permit non-colliding additions. The selected direction for
the **next explicitly managed format** is different: Spine owns the
entire persistent application catalog of the operational ledger, not
only the names its commands use. Apply this across command, worker,
web, verification and maintenance paths, not as a Calendar-only ban.
This is a breaking storage boundary requiring a versioned migration,
packaged inventory and operator precheck; neither a retroactive change
to old manifests nor authority to modify any deployment.

- Extend the existing release-generated inventory and ordered migrations,
  not a second schema registry learned from the file being checked.
  Compare the exact set of main tables, explicit indexes, triggers and
  views, including type, binary name, owning object and stored-definition
  fingerprint, against canonical fresh **and** upgraded layouts. Include
  derived tables and their guards. Absence, change and unexpected presence
  are distinct diagnostics. Unused views, auxiliary indexes and triggers
  count even if no Spine query names them. No extension namespace.
- Classify SQLite-generated objects separately. Match implicit uniqueness
  and primary-key indexes by canonical parent and expected name/shape,
  including null SQL and WITHOUT ROWID exceptions. Permit only enumerated
  engine artifacts for a qualified layout/build (e.g. sequence metadata
  only if required). Never exempt an entire prefix. No arbitrary virtual
  tables, shadow objects or attached application stores. Connection-local
  approved TEMP hooks/work tables are not part of main. Inventory and
  control these per connection, forbid shadowing and attachment, qualify
  their own setup costs. Migration scratch objects must not survive commit.
- Permit absent statistics or an explicitly qualified SQLite-maintained
  statistics profile. For the proposed non-STAT4 reader, bound stat1
  independently of row volumes: at most one standard entry per approved
  index and one per eligible table, with canonical targets, unique keys,
  layout, storage classes, field lengths and numeric grammar bounded by
  the build and index widths. Verify these offline, including stale but
  valid statistics. Count the statistics table itself. No manual planner
  rows, unknown stat tables or implicit STAT4 allowance. Other builds
  require their own envelopes, not silent substitution. Controlled ANALYZE
  or optimize capable of changing statistics requires requalification of
  the file under maintenance exclusion; no request-side refresh. Qualify
  empty, populated and refreshed states, not one frozen plan.
- Before upgrading, inventory the source under its own version and
  separately report obstacles to the destination. On unexpected objects
  stop the upgrade, import or return to service, retain the original and
  report bounded identifiers/categories for operator review. Never drop,
  rename, copy through or adopt extras automatically. Keep an existing
  predecessor on its matched code until resolved. Move independent
  reporting storage outside main or review an explicit migration. A
  backup of a once-compatible file is not proof of eligibility today.
- Drain **all** holders and exclude new opens during catalog maintenance,
  replacement or restore, including WAL sidecars. Use consistent verified
  backups, matched binaries, fresh identity/incarnation and independent
  reconstruction before republishing; no separate copying of a changing
  main file. Fail closed on interruption or uncertain publication. See
  [calendar admission and cutover](application-calendar-storage.md#8-migration-verification-and-recovery)
  for the proposed pre-open and writer obligations. No full scans on requests.

An operator-approved migration may do ledger-size-dependent work while writers are
stopped; ordinary startup must not inherit that work. Verify a consistent backup and
restore path before a destructive or incompatible migration. Never describe an old
binary's ability to open a file as permission to write its newer schema. Rollback
instructions must distinguish transaction rollback, binary rollback and restoring
data from a pre-migration backup, including loss of subsequent writes.

The [operational-resilience specification](operational-resilience.md) retains its
resource and failure-containment authority and existing implementation/deferment
status. This consolidation does not reopen the deferred storage-retention or general
qualification initiatives. Feature-local budgets and verification still apply.

### Calendar relationship index (SPINE-111)

The [v1 disclosure checks](application-calendar-view.md#edge-scope-and-disclosure)
require a bounded access path, not a scan of all active relations. The
[Calendar v2 draft](application-calendar-scalability.md#edge-scope-and-disclosure)
keeps both checks and reuses this index for grant-only pairs. The
[partial index](../src/spine/ledger/migrations/0025_calendar_bare_links.sql)
`calendar_bare_relation_endpoints_idx` keys stored source, target, relation
ID and type, in that order. Include only active rows with SQL NULL or
exactly `{}` metadata. This non-unique index neither replaces the existing
active uniqueness constraint nor grants access. SQLite maintains it with
the canonical row. Never rewrite a relation to make it qualify.

Spine 0.17.0 installs this index in fresh schema 25 ledgers and through
the [ordered migration](../src/spine/ledger/calendar_index_migration.py)
from schema 24, after [subject timezone storage](subject-timezone-storage.md).
With writers stopped, verify the predecessor, install or verify the exact
index, record schema 25 and run deep verification in one exclusive transaction.
Reject conflicting definitions and roll back the step on failure. No domain
row changes. The [runtime manifest](../src/spine/ledger/schema_object_manifest.v1.json)
requires the exact index even when links are not requested. Readers never
install or repair it. To revert after commit, restore the verified predecessor
backup with matching code; do not drop the index or edit the version marker.
