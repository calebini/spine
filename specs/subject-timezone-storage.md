# Subject timezone storage and atomicity

Status: **Ratified storage design v1.0.0**, 2026-12-12 · SPINE-110 / TZ1.
Implemented in schema 24. Command admission is separate from migration.

## 1. Scope and authority

[Subject timezones](subject-timezones.md) owns policy; the [ratified wire
contracts](subject-timezone-contracts.md) own requests, outcomes and disclosure.
This leaf defines their SQLite representation under [Spine storage and
atomicity](STORAGE_ATOMICITY_SPEC.md). The [descriptor](../contracts/subject-timezones.v1.json)
and [slice plan](../docs/IMPLEMENTATION_PLAN.md#subject-timezones-spine-110)
remain unchanged in authority.

TZ1 installs storage for all three slices and implements **internal** preference
update/show only. TZ2 supplies operator provisioning and authorized conversions;
TZ3 connects schedule creation, restricted evidence and public activation.
Storage availability is not permission to execute any of those later paths.

Use immutable relational revisions plus a small current-period index. A JSON
itinerary would rewrite every trip on every edit and force scans. An interval
history alone would require filtering arbitrarily many superseded rows to find
one current trip. Store only the changed period, carry forward one nullable
home name and index one current row per period ID. Keep the bounded, versioned
conversion objects as canonical JSON; never index or search inside them.

## 2. Physical records

Names below are physical. Columns are SQLite TEXT, NOT NULL, binary comparison
unless marked INTEGER or nullable (`?`). Explicitly require non-null keys.
Use the [command definitions](../contracts/schemas/subject-timezones/commands.v1.schema.json)
for IDs, zone names, dates, offsets and UTC seconds (`YYYY-MM-DDTHH:MM:SSZ`).
Validate real instants, not just string shapes. Keep identifiers and admitted zone
spellings exact. Revisions are nonnegative SQLite integers (positive except
where zero is specified); check integer type and range, encode as canonical
decimal strings on the wire and in JSON. Compare oversized expected revisions
without truncation; never wrap or promote to REAL. Exhaustion on an increment
fails with `resource_limit`. Use Spine canonical JSON and SHA-256, with no
extra fields, for the named payloads below. Foreign keys never cascade.

### 2.1 Preference history and audit

| Table | Columns | Keys and checks |
|---|---|---|
| `subject_timezone_audit` | `audit_id`, `command_receipt_id`, `subject_id`, `actor_subject_id`, `authority`, `action_timestamp_utc`, `before_revision INTEGER`, `after_revision INTEGER`, `change_json` | PK `audit_id`; unique receipt FK to `command_receipts(command_receipt_id)`; both subject IDs reference `subjects(subject_id)`; authority `self` (actor = subject) or `trusted_operator`; before ≥ 0, after equal to before or before + 1. |
| `subject_timezone_revisions` | `subject_id`, `revision INTEGER`, `home_timezone?`, `audit_id` | PK `(subject_id,revision)`; subject FK; unique audit FK to `subject_timezone_audit(audit_id)`; contiguous from 1. |
| `subject_timezone_period_revisions` | `subject_id`, `period_id`, `revision INTEGER`, `status`, `period_json`, `start_utc`, `end_utc`, `start_conversion_json?`, `end_conversion_json?` | PK `(subject_id,period_id,revision)`; unique `(subject_id,revision)` also FK to `subject_timezone_revisions(subject_id,revision)`; status `live` or `withdrawn`; start < end. |

Each audit records the validated `change` object, not free text. Bind the
receipt actor to the admitted initiator, retaining any stronger initiating
identity link required by the existing admission path. Use an audit
index on `(subject_id,after_revision,audit_id)`. There is one audit per fresh
successful update, including no-change, and exactly one aggregate row per
**effective** change. Its subject and revision match that audit's subject and
after revision. Read the latest row by reverse primary-key seek for one subject.
No row means revision zero, null home and no periods. Clearing the last setting
never rolls the revision back to zero. A period mutation copies the previous home
(null if absent); a home mutation writes no period history. No account, owner
row, access realm or worker is needed to store a preference.

`period_json` is the complete `periodInput`, not a delta. Keep both submitted
endpoint forms. For a UTC endpoint the matching boundary is that instant and
conversion is null. For a zoned endpoint require its own explicit zone and
concrete release, validate the unique mapping under [timezone compatibility](timezone-compatibility.md),
and store the matching `instant` object (including wall time, zone, release,
signed offset and UTC). Reject gaps, folds and unavailable required data.
Do not use the proposed trip to interpret its boundaries. Once admitted, the
stored UTC interval is authoritative; never recompute it on read or tzdb change.
Home and travel zone names are preferences, not permanent ruleset pins.

### 2.2 Current-period projection

`subject_timezone_periods(subject_id, period_id, revision INTEGER, status,
start_utc, end_utc)` has PK `(subject_id,period_id)`, a composite FK on
`(subject_id,period_id,revision)` to period history, and the same status and
interval checks. Its revision is the **latest change to that period**, not
necessarily the latest aggregate revision. Create a partial unique index
`subject_timezone_live_start` on `(subject_id,start_utc) WHERE status='live'`.
`live` means not withdrawn, including past and future periods.

For add, insert the first version and projection; reject any existing ID for
that subject. Correct replaces the complete live period. Withdraw appends a
withdrawn version retaining the last interval, payload and conversion facts,
and advances the projection to that terminal version. Neither correction nor
withdrawal accepts an absent or withdrawn ID. No physical deletion or reuse.

Use aborting triggers for update/delete of immutable records (including §5),
non-contiguous aggregate inserts and deletion of a projection. Guard projection
inserts/updates against changed key, stale/non-advancing pointer, resurrection,
or status/boundaries differing from the latest matching history. Enforce
non-overlap on live projection writes using §4, excluding the same ID on
correction. Do not use replace-on-conflict. The owning writer additionally
validates wire objects, authorized state transitions, audit and row parity
before commit. Deep verification independently reconstructs these relationships;
an index is never authority for repairing missing history.

## 3. Management transaction

1. Validate the envelope. In one outer writer transaction acquire the write
   lock **before** reading the command ID or current revision. Check the
   admitted initiator, active person target and management authority (self or
   trusted operator). A body actor is not authentication. Deny inaccessible
   targets without disclosing preferences. A use grant never permits management.
   Admission must not infer the operator from an agent acting for another user.
2. Look up the global `command_receipts.command_id` without invoking
   `compatible_replay` first: it can signal a command mismatch before
   disclosure is checked. For any hit, verify the original initiator first.
   Authority over the requested subject is not authority over the old receipt.
   - For `subject_timezone.update`, use the unique audit by receipt ID to
     identify the **original** subject and check current management and
     receipt disclosure rights there. Only then compare the complete canonical
     intent (§3 step 4). Different intent yields `command_id_conflict`; an
     exact match returns the original permitted `updateResponse` without
     revalidating current revision, period state or tzdb availability.
   - For another command, use its existing protected disclosure check on the
     original resource and receipt. Only a positive result permits
     `command_id_conflict`. Never replay its body or require a timezone audit
     for it.
   - A different or unprovable initiator, missing required evidence, denied
     access or no applicable disclosure check yields the same generic
     `access_denied`, without identifying the prior command or resource.
     No hit can fall through to a fresh write or produce another audit.
3. For a fresh command compare `expected_revision` to the latest aggregate,
   including for a prospective no-op. Mismatch: `version_conflict`. Validate
   supplied named zones with the admitted provider, endpoint evidence and
   ordering. A withdrawal or home clear needs no fresh conversion of historical
   facts. Reject invalid input; ID/state collisions and overlaps are
   `period_conflict`. Equal home names, clearing an absent home and identical
   corrections are no-change. Compare canonical period input **and** resolved
   endpoint facts, not just UTC bounds; changing an authored basis matters.
4. Sample one server UTC action instant for fresh success. Use existing
   [receipt construction](../src/spine/ledger/command_evidence.py) and
   command-derived IDs (`subject_timezone.update`, usual receipt role and
   path; audit prefix/role `audit`, path `/audit`). Store null item/version,
   effect `subject_timezone_updated` or `subject_timezone_unchanged`, and
   result identity facts `{subject_id,revision,changed,audit_id}`. Semantic
   facts are `{contract_version,actor_subject_id,subject_id,expected_revision,
   change_sha256}` with the canonical change digest. Check the actual audit
   change as well as that commitment on replay. The clock and computed results
   are not intent. Never return the raw receipt row.
5. Insert receipt, audit, then (only on change) aggregate and any affected
   period history and projection. Verify agreement, recheck authority and
   commit together. No-change at revision zero creates no preference row.
   The dedicated audit avoids a fictitious item in `audit_log` or a fictitious
   provisioning plan in `access_audit_log`. Do not change the access epoch.
   Any failure including commit failure rolls back the entire command. On
   bounded contention retry restart admission and all reads, never reuse a
   stale check. Two writers at the same revision cannot both change it.

No update, transition at a clock boundary, or subject upsert may rewrite
schedule, people, recurrence, binding, opportunity, work or attempt facts.
Keep preference history on subject status/kind changes. While the target is
inactive or not a person, do not allow management, new use or converted
disclosure. Test these attributes directly, not just an access-epoch cache.

## 4. Bounded reads and conflict detection

Read home, revision, projections and history under one snapshot. Scope every
seek by subject. Use the partial index with its literal live predicate. For
**each consulted projection row**, reverse-seek the period-history PK for its
`(subject_id,period_id)` prefix, highest revision first, limit one. Require
that newest row to match the pointer, status and both UTC boundaries. Use
that row for hydration; an exact FK hit alone can name superseded history.
Check before returning, counting or discarding a candidate, including a
lookahead and an expired predecessor before home fallback. Missing or
inconsistent history fails the operation closed: no partial answer,
fallback, repair or write.

On correction or withdrawal, validate the old projection **before** appending
history, under the same writer lock. After the append, the projection trigger
checks the incoming row against the new latest revision, excluding the
outgoing row of that ID from neighbor checks (§2.2). Do not test that
outgoing pointer against the just-appended history.

These bounded checks cannot detect a projection absent from the search.
The writer checks parity for each affected ID before commit (including a
withdrawn tombstone); explicit deep verification checks completeness in
both directions across all history (§7). Never scan history on a routine
read to prove absence.

- **Point:** greatest start ≤ instant, at most one row. Use it iff end >
  instant; else use home or unknown. Adjacent intervals are valid.
- **Overlap:** for proposed `[a,b)` check the nearest start < a for end > a,
  and the nearest start ≥ a for start < b. On correction take up to two
  neighbors on each side so the old row can be skipped. With non-overlapping
  live history this also catches containment and identical starts.
- **Intersection:** for `[a,b)` first fetch the nearest start strictly
  before a, validate it, then include it only if its end exceeds a. Seek
  starts in `[a,b)`. Count only an intersecting predecessor against the
  result cap. Stop at the requested cap plus one,
  not a count over the range. No OFFSET, unbounded historical filtering or
  sort of all matches.
- **Show:** require 0 < range ≤ 366 elapsed days, limit 1–100. Order by
  `(start_utc,period_id)`; live starts are unique per subject. Resume strictly
  after the last returned key without repeating the predecessor, retaining
  the original lower bound. Only a lookahead row implies a next cursor.
  Bind ledger, admitted caller, subject, range, limit, revision and last key
  in an opaque integrity-protected cursor; never expose trip facts in clear
  text. Check management before access and again at release. Reject stale or
  mismatched continuations with `stale_cursor`, never silently restart.
  Cursor key provisioning/rotation follows the [local contract](subject-timezone-contracts.md#trusted-local-admission).
- **TZ2 resolver interface:** for nominal wall datetime as UTC ±24 hours,
  stop at the 101st intersecting period with `resource_limit` **before**
  deduplicating zones. At most 100 periods and 101 distinct candidate zones.
  Include home as fallback only for uncovered time; contiguous full coverage
  needs no separate home conversion. Never accept a truncated answer. The
  [resolution rules](subject-timezones.md#3-resolving-a-new-request) still
  govern missing data, reference instant, folds and gaps.

Recheck release authority against fresh state, not the original read snapshot.
Reads, rejected requests and cursor validation never write audit or cache rows.

## 5. Restricted resolution evidence (empty until TZ3)

Reserve one immutable `subject_timezone_resolutions` row per committed v6
subject-local create:

| Columns | Constraint |
|---|---|
| `command_receipt_id` | PK and FK to `command_receipts(command_receipt_id)`. |
| `item_id, item_version INTEGER` | Unique pair, FK to `coordination_item_versions(item_id,version)`. Use the created version, not a moving current pointer. |
| `subject_id, preference_revision INTEGER` | FK to the exact aggregate revision. Index this pair. No successful conversion at revision zero. |
| `target_period_id?, target_period_revision INTEGER?` | Both null for home; otherwise composite FK with subject to period history. |
| `reference_period_id?, reference_period_revision INTEGER?` | Same rule for the relative reference leg; both null for a definite date. |
| `evidence_json` | Exact canonical [restricted object](../contracts/schemas/subject-timezones/resolution-evidence.v1.schema.json), not an extended wire record. |

Both period FKs use `(subject_id,period_id,revision)` of the selected period.
Require each non-null version to be the latest for that ID **as of** the
aggregate revision, live and covering the corresponding instant. It may
predate that revision. Home requires the matching snapshot name and no
covering live period. A null reference conversion means no reference leg;
otherwise record its own source, which can differ from the target. Cross-check
command ID, original item/version, subject, basis, revision, selected source,
common release and both conversions against the receipt and scheduling facts.
Decode history without consulting current preferences or today's tzdb.

In TZ3 insert after the item version and receipt inside the same scheduling
transaction, with authority and snapshot rechecked before commit. No evidence
for an ordinary create, resolve, display, dry run, replay or subsequent item
version. Preserve the [v6 original-intent hash and protected replay order](subject-timezone-contracts.md#preview-create-and-retry).
Keep raw semantic facts, private basis and source links restricted. Do not
merge evidence into result identity facts, nested open objects, item history
responses, notifications or diagnostics. Public projections must allowlist
permitted facts; a generic receipt decoder is not a disclosure filter.

## 6. Extend grants in place

The deployed schema family imposes two closed vocabularies. Extend both,
without introducing a new ACL or changing existing grant rows:

- `access_grants`: add `subject_timezone_preferences` to the resource CHECK.
  Keep item, item archetype, notification profile, facet schema **and**
  notification rendering definition, including the latter two's revision-one
  rule. For the new kind require owner revision 1, subject grantee, non-null
  grantee subject and null group. Resource ID is an exact person subject ID,
  even without preference history. This revision is **not** a preference or
  grant revision.
- `access_grant_operations`: allow the additional operation
  `subject_timezone.use`. Guard operation inserts and updates against the
  owning grant: this operation iff the new kind. No other operations for this
  kind, including manage. Preserve the operation PK and deferred revision FK.
  Prevent a root update from switching into or out of this kind or retargeting
  a timezone grant. Reject updates or deletes of timezone operations,
  including attempts to move a row to or from another grant or revision.
- Validate the resource subject and named grantee on creation; enforce an
  existing active person resource and active subject grantee. Keep the
  grantee FK. For the polymorphic resource, abort both deletion of the
  subject and any update changing `subjects.subject_id` while a timezone
  grant names the old ID. Seek by resource kind and ID without filtering
  status, interval or preference history. Revoked grants retain the key too.
  These guards do not freeze subject status or kind. Preserve history and
  allow revocation after deactivation or loss of person kind. At use check
  current subject eligibility, grant status, effective interval, current
  revision and exact operation; never use the appointment instant as the
  authority clock.

TZ1 installs the following aborting triggers for timezone grants. TZ2 uses
the existing [provisioning sequence](../src/spine/web/provisioning.py) and
[history writer](../src/spine/web/history.py) under deferred revision keys:

1. On creation insert the active root, then its use operation. Permit an
   operation insert only for the root's current active revision and only
   while no `access_grant_revisions` row exists for that grant/revision.
2. Before inserting the immutable revision require agreement with the current
   root and check the complete operation set for **that revision**: exactly
   one `subject_timezone.use` if active, none if revoked. Insertion seals the
   set, including an empty one. Reject any later insert for the sealed pair.
3. To revoke, advance the root to revoked and record its new revision without
   inserting operations. Keep the previous revision and its operation intact.
   Verify root/revision parity before commit; never require the operation to
   exist at root insertion.

Only trusted operator provisioning may issue or revoke; v4 binds references to
subject records, not trips. Retain plan hash, epoch, receipt and access audit
rules. No new operation in v3, group grants for this kind, chat administration,
implicit authority or change to other resource kinds.

## 7. Migration and recovery

Schema 23 is the design baseline. Allocate the next free version at
implementation; if the predecessor changes, recheck its actual DDL, grants
and manifest before using this plan. Both [fresh initialization](../src/spine/ledger/sqlite.py)
and [ordered upgrades](../src/spine/ledger/migrate.py) must reach the same
verified schema through the same TZ1 step. Do not edit historical migrations.

Package one uniquely numbered `NNNN_subject_timezone_storage.sql` entry in
`spine.ledger.migrations` for the allocated successor. It must be discoverable
by `_available_migrations()` in the installed package. Dispatch that version
explicitly in `_apply_migration` to the same atomic installer called by
`initialize_schema` after the predecessor. Return without running the generic
SQL path or recording the version twice. The installer owns the transaction
and mandatory verification below on both paths.

1. Stop writers and verify a restorable consistent backup. Archive the packaged
   predecessor manifest under its versioned name (currently
   `schema_object_manifest.schema23.json`). Generate and package the successor
   `schema_object_manifest.v1.json` with exact object types, names and DDL hashes,
   including guard triggers and partial indexes. Update version declarations
   only with the implementation.
2. On an idle migration-only connection with FK enforcement on, verify the
   exact predecessor. Follow
   the [grant rebuild precedent](../src/spine/ledger/facet_access_migration.py):
   if required, disable FK enforcement **only outside** the transaction, then
   take the SQLite writer lock. Recheck predecessor identity, manifest, integrity
   and foreign keys under lock. Never let a command share this connection.
3. Inventory dependencies on **both** grant tables. Rebuild them with explicit
   column mappings, unchanged column order (positional writers), PKs, checks
   except §6, and deferred FK relationships. Preserve existing grant revisions
   unchanged. The baseline includes [0013](../src/spine/ledger/migrations/0013_trusted_web_access.sql),
   [0017](../src/spine/ledger/migrations/0017_facet_access_grants.sql) and the
   [rendering migration](../src/spine/ledger/rendering_migration.py); 0017 alone
   is insufficient. Preserve the subject/group/resource indexes, attached
   insert/update triggers and resource-deletion guards on **other** tables.
   Restore affected views, triggers and indexes exactly; if an extension cannot
   be safely preserved, abort. Do not run implicit-commit scripts.
4. Install §§2, 5 and 6. Start the new tables empty: no inferred home, trip,
   grant, use operation, epoch initialization or schedule backfill. Verify
   exact keyed row parity in both rebuilt tables, unchanged historical links,
   preserved dependencies, ledger ID and no unrelated writes. Record the
   successor in `ledger_schema` inside this transaction. Before commit require
   successor manifest, integrity, FK and deep invariant checks; optional skipping
   of a separate post-upgrade check cannot disable this gate.
5. On any failure through commit roll back this step. Restore and verify FK
   enforcement before reuse, including on failure; discard an unsafe connection.
   Earlier committed migration steps do not roll back. After commit, never
   downgrade by dropping tables, relabeling the schema or starting an older
   writer. Stop writers and fix forward, or restore the verified pre-upgrade
   backup with its matching binary after explicitly accepting loss of later writes.

Keep [routine preflight](../src/spine/ledger/preflight.py) metadata-only.
Only migration and explicit deep verification walk history. Gate new checks
on the installed schema version. Reconstruct per-subject revision chains and
home carry-forward, replay period changes in revision order, verify the live
set is disjoint at each step, and compare the latest states to every projection
including tombstones. Check no-op audits against their recorded revision,
receipt identities and digests, grant/operation history and restricted source
links against their historical snapshot. Validate stored conversion arithmetic
without requiring an obsolete ruleset to be installed. Report mismatches;
never infer a missing historical fact from current state.

## 8. Required verification (future implementation)

Use disposable ledgers and the [ratified cases](../tests/fixtures/subject_timezones/transitions.json).
These are exit tests, not evidence that they have run.

- **Upgrade:** from the installed package exercise `initialize_schema` on
  an empty ledger and `migrate_schema` on populated schema 23. Require
  discovery and application of the numbered successor exactly once on
  upgrade, and matching verified schema objects on both paths. Also inject
  failure in the installer's successor check after version recording via
  `migrate_schema(..., verify=False)`. Reopen and verify schema 23, ledger ID,
  grant roots, operations and revision history unchanged, no successor
  objects or version row. Direct installer tests alone are insufficient.
  Compare fresh and populated predecessor upgrades, including
  local-only and provisioned ledgers, all five existing resource kinds, group
  and subject grantees, revoked history, extra dependent objects and existing
  schedules. Confirm preflight rejects a missing/drifted trigger or index and
  the old writer rejects the successor. Inject failures during copy, dependency
  restoration, parity, version recording, verification and commit. Check old
  data/objects, FK enforcement and backup restoration independently.
- **CRUD and audit:** first clear at zero; set, duplicate, clear, add with mixed
  endpoint forms, adjacent intervals, correction across neighbors, withdrawal,
  forbidden reuse and same ID for another subject. Test endpoint folds/gaps,
  stale and oversized revisions, exact retry after later changes, conflict and
  denial before disclosure. Inject failure after each write. Race separate
  connections for overlapping writes and same-ID retry; verify one effect.
- **Global receipt collision:** an initiator of `schedule.create` loses read
  access to the original item but can manage subject B. An update for B
  reusing that ID returns generic `access_denied`, as for a different
  initiator or unsupported disclosure check. With original disclosure
  established, expect `command_id_conflict`. Neither path writes. A matching
  authorized timezone retry still succeeds after withdrawal and loss of
  the endpoint's original tzdb release.
- **Read cost and privacy:** assert indexed query plans and bounded visited
  rows with many expired, superseded, withdrawn and unrelated periods. Include
  a trip spanning the whole range, one-row pages, a final exact-limit page,
  366-day boundary, changed caller/scope, stale and tampered cursors, and
  use-only denial. Check the 100/101-period input boundary for TZ2.
- **Stale projection:** on one UTC date, correct P from `[10:00,12:00)` at
  revision 2 to `[20:00,22:00)` at revision 3. In an inconsistent fixture
  leave the live projection pointing to 2 with matching old bounds and a
  valid FK. Both a show covering the old interval and a point lookup at
  21:00 must fail closed, even with a home configured. Verify the bounded
  latest-row seek. Also include a valid live period at `[08:00,09:00)`
  and request `[08:00,13:00)` with limit 1. P is solely the lookahead.
  Require a bounded latest-history seek for P and failure of the first call
  without returning the valid row, a page or a cursor.
  Separately omit a required projection: test writer
  rollback for the affected ID and deep detection of a persisted omission.
- **Grant sealing and retention:** use synthetic rows with a resource person
  distinct from grantor and grantee, no preference history and no other FK
  retaining that person. Accept root → use → active revision 1, then revoked
  root → empty revision 2. Reject sealing active without use or revoked
  with use, late insertion of use at 2, and mutation/removal of use at 1.
  Reject deletion and ID change of the resource both before and after
  revocation. In separate cases deactivate or change the resource to a
  non-person: retain history, deny use and still allow revocation.
- **Seams:** reject mismatched grant/operation pairs and malformed source
  links. Verify a trip at revision 2 still selected at aggregate 4, with a
  different reference source; a later withdrawal must not invalidate historical
  decoding. Use synthetic storage fixtures only in TZ1. TZ2 owns live grant and
  resolver tests; TZ3 owns atomic create, replay and nested disclosure tests.
  Across changes compare existing item versions, bindings, recurrence, work
  (including leases), attempts and rendering history for exact preservation.
