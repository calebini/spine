# Application calendar v2: storage and indexing

> **Superseded by [ADR 0009](decisions/0009-calendar-range-plain-sqlite.md) (2027-01-01).**
> For active Calendar v2 storage and query rules, use
> [application-calendar.md](application-calendar.md). The core four-table index layout
> (`calendar_item`, `calendar_zone_set`, `calendar_cover`, `calendar_neighbor`) is
> retained in Schema 26; §7.2 VM-step reservations, `sqlite_stat1` pinning, native
> SQLite ABI checks, and host-custody rules are retired (archived at
> `archive/spine-112-native-v2`).

Status: **Superseded · historical SPINE-112 storage design.** The decision to
[supersede unreleased calendar v1](application-calendar-scalability.md)
is approved. This physical design requires [owned items at cutover](#5-ownership-cutover)
as a prerequisite. No schema number, executable migration, API
registration or rollout is authorized.

**Pending clarification with successor contracts:** caller seeks, status-only
roster drivers and negative pin rechecks below refine the ratified baseline
(`0a0f7f2`); no new access right, schema allocation or live allowance.

## 1. Authority and choice

[Calendar v2](application-calendar-scalability.md) owns selection, disclosure,
freshness, limits and failure precedence. [Storage and atomicity](STORAGE_ATOMICITY_SPEC.md)
owns the ledger, outer transaction and migration rules. This leaf defines
the successor SQLite access paths and their verification. Canonical item,
time, relation and access rows remain authoritative. No occurrence cache,
per-reader visibility materialization, persistent cursor store or second
calendar. None of these indexes grants access.

**Design scope:** five calendar tables plus the proposed eligibility
indexes and writer safeguards must fit one managed persistent inventory.
Use the [readiness assessment](../docs/design-notes/calendar-read-scalability.md#ratification-readiness)
for the current evidence and open decisions. Earlier trials are controls,
not additive requirements or alternative permission policies.
The [owner-seek recheck](../docs/design-notes/calendar-read-scalability.md#owned-neighbor-recheck)
covers the earlier four-column seek and isolated summary programs.
See the [combined-direction trial](../docs/design-notes/calendar-read-scalability.md#combined-direction-household-trial)
for the three-column seek. The
[whole-request proof gate](#72-remaining-proof-gate) separates design
feasibility from qualification of the eventual implementation.

The [fixed-month measurements](../docs/design-notes/calendar-read-scalability.md)
rule out both paying for every accessible item and checking every possible
neighbor. A start index alone misses long carry-ins; adding an end filter
can still visit all earlier starts. Copying one row per day makes an
ordinary long span expensive to write. A general incident-edge index still
visits private neighbors. Instead use:

- Current owner-partitioned search rows, bounded integer span covers and
  an explicit lane for items which cannot safely be excluded by date.
- One bounded assembly per request. Recheck disclosure in a fresh
  transaction. Compare the whole authorized result on continuation,
  not the inventory of every owner.
- Two directions of bare adjacency partitioned by the **opposite** owner;
  exact canonical pair seeks for individually shared exceptions only.

The cost target is bounded **rows visited**, not constant wall time or
constant B-tree depth. More relevant series, grants, pin sets, unresolved
items or authorized edges can still exhaust the existing limits.

## 2. Physical contract

Proposed DDL, not a migration. Use SQLite binary text ordering, exact
canonical IDs, foreign keys on and no cascades. All numeric columns below
must have integer storage class; reject overflow before arithmetic. Use
the project's manifest discipline for the final DDL. SQL constraints
protect local shape; the cross-row equalities below are mandatory writer
and deep-verification invariants, not assertions that SQLite CHECKs can
prove index completeness.

### Readiness and owner keys

```sql
CREATE TABLE calendar_projection (
  singleton INTEGER PRIMARY KEY CHECK(singleton=1),
  format INTEGER NOT NULL CHECK(format=1),
  incarnation TEXT NOT NULL CHECK(length(incarnation)=32 AND incarnation NOT GLOB '*[^0-9a-f]*')
);
```

Exactly one verified projection row identifies the layout. It is not
sufficient for admission without the [managed gate](#before-opening-a-managed-ledger).
Format 1 is an
internal layout version, not a wire version. A fresh random 128-bit
incarnation fences offline replacements. The owner key is `item_access_owners.owner_kind`
plus exactly its applicable subject or group ID, not the owner-row ID.
Keep canonical ownership revisions and access epochs. Do not maintain a
calendar generation per owner or substitute a database-wide write counter.

### Item, time and evidence partitions

```sql
CREATE TABLE calendar_item (
  item_id TEXT PRIMARY KEY NOT NULL REFERENCES item_access_owners(item_id)
    DEFERRABLE INITIALLY DEFERRED,
  item_version INTEGER NOT NULL CHECK(item_version>=1),
  owner_kind TEXT NOT NULL CHECK(owner_kind IN ('subject','subject_group')),
  owner_id TEXT NOT NULL,
  owner_revision INTEGER NOT NULL CHECK(owner_revision>=1),
  lane TEXT NOT NULL CHECK(lane IN ('live','terminal','excluded')),
  class TEXT NOT NULL CHECK(class IN ('excluded','undated','evaluate','stable')),
  pin_key TEXT NOT NULL,
  basis TEXT,
  lo INTEGER,
  hi INTEGER,
  FOREIGN KEY(item_id,item_version) REFERENCES coordination_item_versions(item_id,version)
    DEFERRABLE INITIALLY DEFERRED,
  CHECK((lane='excluded')=(class='excluded')),
  CHECK(pin_key='' OR (length(pin_key)=64 AND pin_key NOT GLOB '*[^0-9a-f]*')),
  CHECK((class!='stable' AND pin_key='' AND basis IS NULL AND lo IS NULL AND hi IS NULL)
     OR (class='stable' AND basis IS NOT NULL AND lo IS NOT NULL AND hi IS NOT NULL
         AND lo>=0 AND hi>=lo AND
         ((basis='utc' AND hi<315537897600)
          OR (basis='civil' AND pin_key!='' AND lo<hi AND hi<3652059))))
) WITHOUT ROWID;

CREATE INDEX calendar_start ON calendar_item
  (owner_kind,owner_id,lane,pin_key,basis,lo,item_id,hi) WHERE class='stable';
CREATE INDEX calendar_evaluate ON calendar_item
  (owner_kind,owner_id,lane,item_id) WHERE class='evaluate';

CREATE TABLE calendar_zone_set (
  owner_kind TEXT NOT NULL CHECK(owner_kind IN ('subject','subject_group')),
  owner_id TEXT NOT NULL,
  lane TEXT NOT NULL CHECK(lane IN ('live','terminal')),
  pin_key TEXT NOT NULL CHECK(length(pin_key)=64 AND pin_key NOT GLOB '*[^0-9a-f]*'),
  pins BLOB NOT NULL CHECK(length(pins) BETWEEN 1 AND 4096),
  uses INTEGER NOT NULL CHECK(uses>=1),
  PRIMARY KEY(owner_kind,owner_id,lane,pin_key)
) WITHOUT ROWID;

CREATE TABLE calendar_cover (
  owner_kind TEXT NOT NULL,
  owner_id TEXT NOT NULL,
  lane TEXT NOT NULL CHECK(lane IN ('live','terminal')),
  pin_key TEXT NOT NULL,
  basis TEXT NOT NULL CHECK(basis IN ('utc','civil')),
  level INTEGER NOT NULL CHECK(level BETWEEN 0 AND 38),
  block INTEGER NOT NULL CHECK(block>=0),
  item_id TEXT NOT NULL REFERENCES calendar_item(item_id) DEFERRABLE INITIALLY DEFERRED,
  PRIMARY KEY(owner_kind,owner_id,lane,pin_key,basis,level,block,item_id),
  CHECK(block<(CASE basis WHEN 'utc' THEN 315537897600 ELSE 3652059 END >> level)),
  CHECK(basis!='civil' OR level<=21)
) WITHOUT ROWID;
CREATE INDEX calendar_cover_item ON calendar_cover(item_id);
```

One item row per coordination item, **including** excluded kinds,
archived items and terminal rows. Match the
canonical item ID, current version, typed owner and current owner revision.
Projects and collections use `lane='excluded'`, `class='excluded'`:
retain the item row and owner revision, with no time postings or zone
directory contribution. An excluded row needs no temporal facts.
Other lanes reflect detail status:
scheduled/open are live; cancelled/done are terminal. Reject broken required
headers or details as structural failures, not ordinary unknown time.

A stable row with no local dependencies uses `pin_key=''` and no directory
row. Otherwise `pins` is canonical JSON bytes of a sorted, duplicate-free
array of one or two tuples
`[timezone, authored_release, tzif_sha256, byte_length_decimal]` in that
order, sorted by canonical tuple bytes. Use lowercase hex and unpadded
decimal text. `pin_key` is lowercase SHA-256 of those exact bytes. Compare
bytes on reuse; conflicting bytes for a key fail closed. Include **all**
required pins (primary and end or defer), even for a civil date or a
local zone named UTC. Use only evidence captured by
[timezone compatibility](timezone-compatibility.md); no ledger copy of zone
files or substitution policy. If a valid certificate cannot be formed
within this bound, use `evaluate`. Per owner/lane, `uses` counts exactly
stable items with this nonempty key, across bases, not blocks. Delete the
directory row at zero. Every block repeats its item's exact partition.

### Bare neighbors and seed access

```sql
CREATE TABLE calendar_neighbor (
  root_id TEXT NOT NULL,
  owner_kind TEXT NOT NULL CHECK(owner_kind IN ('subject','subject_group')),
  owner_id TEXT NOT NULL,
  side TEXT NOT NULL CHECK(side IN ('out','in')),
  opposite_id TEXT NOT NULL,
  owner_revision INTEGER NOT NULL CHECK(owner_revision>=1),
  relation_id TEXT NOT NULL REFERENCES coordination_item_relations(relation_id)
    DEFERRABLE INITIALLY DEFERRED,
  PRIMARY KEY(root_id,owner_kind,owner_id,side,opposite_id,relation_id),
  UNIQUE(relation_id,side)
) WITHOUT ROWID;

CREATE INDEX calendar_seed_source ON recurrence_sets
  (source_item_id,seed_anchor_id,recurrence_set_id);
CREATE INDEX calendar_event_seed ON event_details(item_id,start_anchor_id);
CREATE INDEX calendar_task_seed ON task_details(item_id,due_anchor_id);
```

Retain the [schema-25 forward index](STORAGE_ATOMICITY_SPEC.md#calendar-relationship-index-spine-111)
and canonical active uniqueness. For each eligible relation `s → t`,
store exactly two entries: `out` at s under t's owner, `in` at t under
s's owner. Both endpoints must be owned. Here `root_id` is the lookup
key, not evidence of calendar placement.
Maintain directions independently of the time lane, including for
projects, collections and archived endpoints.
Opposite ID and revision match that exact current owner row. Preserve
both types and both sides of self-links; deduplicate by relation ID on
read. Store only structurally eligible bare edges: active `part_of` or
`depends_on`, SQL NULL or byte-exact `{}` metadata, no separate restriction.
The [two independent disclosure tests](application-calendar-scalability.md#edge-scope-and-disclosure)
apply at read time. A posting cannot authorize either endpoint.
No title, binding, endpoint summary, audience or grant copy. If separate
restrictions are introduced, amend **both** owner and grant seek paths
before enabling them; a post-filter on private rows is not sufficient.

### Item-grant expiry seeks

Retain the existing grantee indexes for their current callers. Their
resource-ID suffix cannot skip expired item grants. The earlier trial
used two ordinary partial indexes on canonical `access_grants`, one
per grantee type. Restrict each to `status='active'`, `resource_kind='item'`
and the matching literal `grantee_kind`. Lead with `grantee_subject_id`
or `grantee_group_id`, respectively, then `coalesce(ends_at_utc,'~')`
under binary ordering. The index-only sentinel sorts after every canonical
UTC timestamp; it is not a stored date or a clock-dependent predicate.
No new permission rows, grant lifecycle or expiry job. Include these
indexes in manifest, cold-open and write-cost checks **if retained**.
The experimental inventory still charges both. This candidate
access path skips expired grants but still walks future grants. It is
a control, **not** a qualified temporal lookup plan (§§6–7).

### Eligibility keys under evaluation

The candidate uses a **derived index of source facts**, not a
cache of answers. No item-by-reader expansion, inherited roles, clock
job or independent permission store. Under the managed writer and
recovery fences (§§4, 8), maintain separate typed namespaces:

- For valid item-grant heads with matching owner revision and applicable
  operations, key by grantee kind/ID, level, slot and grant ID. Cover the
  **whole** UTC interval [start,end), not the activity carry-in interval
  in §3. Use exclusive end of year 9999 for no end. At most two aligned
  blocks per level, 39 levels, plus a separate ordered start key.
  At a supplied instant seek each level once per grantee; a present
  contributor matches exactly one block. Seek the first strictly later
  start independently. Preserve ties when they become current.
- For open active membership heads in active groups, key by lane,
  subject, UTC start and membership ID. The adopted lane supplies
  candidates for authority; directory context also sees the disjoint
  non-adopted lane. Keep future starts. An ended membership or inactive
  group supplies neither lane. A bad canonical head is a verification
  failure, not a way to make the item disappear.
- Maintain a reverse lookup by source namespace and ID for replacement.
  Resolve the current account and recheck all current contributors and
  owner revisions in each transaction. Only verified completeness makes
  an empty seek or indexed next start meaningful. Preserve the existing
  proof charges, earliest transition and independent directory evidence.
  No new uniqueness requirement on historical non-adopted groups.

For the **caller**, independently in both transactions on every page,
use the adopted lane for authority and both lanes for required directory
context. Reuse an already validated lane in the same transaction. For
each applicable (lane, subject) seek the started prefix through permission
time, at most remaining membership proof room plus one overflow witness;
stop on overflow, verify every current head and charge its proof.
Seek separately strictly beyond that time by the full start prefix,
returning at most the first timestamp or absence, never traversing ties.
Charge both seeks including misses. Bind the caller's current contributors,
the aggregate authority deadline and D-02's earliest caller start across
its eligible lanes (or absence), not individual future IDs, lane winners
or multiplicities. Preserve the directory transition even under an earlier
aggregate deadline. At equality all tied starts are current; re-prove
them on refresh or fail the phase, never truncate.

For directory targets, test an indexed prefix on
`subject_memberships(group_id,status,subject_id,starts_at_utc)`.
For each exact eligible caller-group/target pair, seek at most two
started rows including canonical row fetches (a duplicate fails closed)
and the first strictly future start separately by index. Keep the
existing directory proof, including the
caller's own next start and the set of pair transitions, even under an
earlier overall deadline. Resolve label metadata only after authority.
Account for **both** logical checks including misses for the full driver
product in each phase. Test preparing the fixed programs once per directory
pass with complete reset, rebinding, fresh execution and finalization
inside that transaction. Charge compilation, reprepare, every execution
and unwind; reuse no data or authority. Do not count unrelated or tied
future hits as current proofs or use a cumulative raw hit limit in
place of this bound. Apply
all §7 proof, source, resource and byte ceilings independently.
Finalize physical names, DDL and supported program fingerprints in the
successor package. Use the trial inventory for design evidence only.

**Plan constraint.** An index name is not a seek guarantee. The
[pinned cost trial](../docs/design-notes/calendar-read-scalability.md#fixed-inventory-cost-trial)
found a scan and a skip-scan with sorting under skewed statistics.
Use the [ordered point probe](../docs/design-notes/calendar-read-scalability.md#distributed-starts-and-the-cost-of-a-proof)
on the full active pair. One ordered program may serve both logical
seeks where active heads are open-ended: inspect at most a current
head and its successor, reject a second current head, stop at the
first future witness. Revalidate the current row. Do not traverse
ties or substitute this for general intervals. Retain the two-range
variant as a comparison. Require matching non-null binary keys and canonical
timestamps, full lower-key seek, upper-key termination, no residual
walk, sort or traversal of equal-time predecessors. Verify actual
programs for the supported statistics envelope, not just EXPLAIN
names or a returned-row limit. This candidate does not change D-02.

## 3. Producing a safe time index

Classify final canonical state in this order:

1. Apply kind/archive exclusion and compute the lane. Do not bake a
   request's terminal choice into storage.
2. Detect a recurrence set by source, including seeds on **historical**
   event starts/task dues. Use the source index and exact role/seed
   existence probes, not a walk through every version. Seek the newest
   eligible revision by `recurrence_revisions_current_idx` at or before
   current version. Two source rows suffice to rule out the single-set
   fast path; never assume an arbitrary first set. Route series and
   ambiguity to bounded canonical evaluation. Check active task-due
   `follow_source` via the active target key **before** testing for no
   due date. Such tasks always require evaluation, never a write-time
   traversal of the protected source. Snapshot tasks use their own facts.
3. Only a proven singleton task with no due anchor is `undated`, including
   defer-only. Where an anchor is required but its time cannot be trusted,
   use `evaluate`. Apply existing canonical validation and resolution to
   every required anchor, including the end and defer, before proving a
   negative. Never index an unpinned `system_current` interpretation.
4. For a stable singleton use exact authored civil ordinals for
   `local_date` (exclusive end or one-day default); integer UTC seconds
   for `instant_utc`, resolved `local_instant`, `utc_window` and resolved
   `local_window`. Resolve a local window's two authored midnights
   independently. Validate a date-only defer at its **authored** midnight;
   it is not another entry. Placement of a civil hit separately needs the
   **view** midnights. Missing or equal instant event end and point dues
   map to `hi=lo`; only canonical readback distinguishes absent/equal.
   Equal task-window bounds are **not** a point: evaluate as unplaced.
   Invalid bounds, failed prerequisites, unsupported precision, inability
   to compute a required boundary or checked arithmetic failure cannot
   justify exclusion. Use `evaluate` and retain the logical error rules.

Use the proleptic Gregorian calendar, zero at 0001-01-01 or that date
00:00:00Z, through 9999-12-31 inclusive. No float, host-local conversion
or rounding. For a nonempty span decompose **[lo + 1, hi)**, not the
entire span. At each leftmost uncovered integer x emit the largest
aligned power-of-two block starting there that ends at or before hi:
`(level=l, block=x >> l)` represents
`[block × 2^l, (block+1) × 2^l)`. Advance x to that end. No rows for
points or unit spans. This is the unique maximal disjoint cover; at most
two blocks per level (two adjacent aligned siblings would coalesce),
so at most 78 UTC or 44 civil rows per item, independent of duration.

For example, [8,17) emits [9,10), [10,12), [12,16), [16,17).
An A of 8 is handled by the start index, 12 by exactly one carry-in
block, 17 by neither. This works even for a span starting years before
the requested range.

## 4. Transaction and writer coverage

Maintain a dedicated transaction-local touched set for item IDs, former
owner keys, intrinsic changes and changed relation IDs with old/new
endpoints. Capture successful changes at the canonical mutation sites,
not by mining drained propagation state or parsing command JSON. Join the
[closed finalization and savepoint protocol](internal-application-operations.md):
restore both SQL and obligations on rollback to a savepoint, discard both
on interrupted outer rollback, and reset on reuse. Finalize after composed
canonical writes, before commit, preserving the existing finalizer order
and trailing invariants. Include standalone ledger helpers and trial
transactions; a trial rolls back. No independent commit from a helper.

| Canonical change | Required consequence in the same commit |
|---|---|
| [Creation, CAS, details and archive](../src/spine/ledger/items.py), including task lifecycle, generated children, title-only and same-pointer changes | Touch the root even when the indexed time is identical. Recompute final classification, version and lane. Include archived, excluded and off-range items. |
| [Anchor](../src/spine/ledger/common.py) role insertion, replacement or removal, including end/defer | Reclassify the affected item. An orphan insert alone touches no owner. No in-place shared-anchor rewrite on an ordinary path. |
| [Recurrence](../src/spine/ledger/recurrence.py) seed, effective revision, segments, rules, additions, exclusions, overrides or referenced selector facts | Touch the affected source, including a change leaving the current item pointer equal. A shared selector inserted solely for a follower is not a change to the source series. |
| [Binding](../src/spine/ledger/temporal_bindings.py) target/mode/status changes | Reclassify the old/new **target**. Recheck authorized dependency state on read. No projected inherited instant. |
| [Relation](../src/spine/ledger/relations.py) insert, retirement, endpoint/type/status/metadata change or removal | Delete by old relation ID and side. From final state install both directions for an eligible edge, neither otherwise. |
| [Owner insertion](../src/spine/ledger/owner_mutations.py) on every new item | Require the matching header and revision before commit. Index the new item and use the final endpoint owners for relations touched in the same unit, regardless of insertion order. No scan of prior links. |
| Membership, group status/adoption, grant, grantee, grant operations or authority-head changes | Maintain the [eligibility keys](#eligibility-keys-under-evaluation) and reverse entries synchronously; no fan-out to item time rows. Verify old and final state for each affected source. |
| Selection, label, notification or other context-only changes | No calendar fan-out for those facts alone. Preserve canonical epochs, deadline checks, actual version changes and authorized context proofs. |

Coalesce touches by item or relation ID. An ignored insert, equal no-op,
rejected operation, replay, failed finalizer or rollback leaves projections
unchanged. Obligation checks may run twice but must not double-apply.
Remove old covers by item, adjust old/new
nonempty pin counts by net delta and install exactly the final row and
blocks. At most one old and one new cover per changed item; at most two
old and two new directions per changed relation. Check cardinality and
expected prior facts; inconsistency aborts the unit, not a repair. Access
epoch, history, audit, receipt and command-specific replay remain with the
owning transaction. No calendar receipt, background refresh or per-tick work.

All supported CLI, web, worker, import and maintenance writers must either
participate or run under the offline verification/rebuild fence (§8).
Uninstrumented direct SQL is not an online writer. Include a writer
inventory and bypass tests before activation; a supported same-version
edit cannot rely on bumping the item version. Ownership transfer/removal
is out of scope. A future transition needs separate bounds and atomic
replacement of the affected partitions and adjacency, not an item edit.

### Durable participation

Require persistent guards on canonical changes affecting projections,
permission postings or readiness, plus protection of the derived and
control rows themselves. The participating connection must be admitted
for this build, file and incarnation at execution, including cached SQL.
Refuse missing/stale participation, disabled invariants and incompatible
writers **before publication**, even when an access epoch would not move.
TEMP tracking or an epoch comparison alone is insufficient. Constrain
replacement conflict handling (implicit deletes too), nested statements,
FK modes, mutation of immutable inputs, direct DDL, control writes and
all independent commit paths. This assumes exclusive control of writing
processes and maintenance, not protection against a hostile file owner.

One candidate: persistent triggers enqueue coalesced obligations inside
the writer transaction, retaining original edge state and new-item facts.
A deferred constraint forbids unfinished publication; a versioned,
connection-bound execution check also rejects unregistered writers, even
without FK enforcement. Only the checked finalizer may write projections
and clear obligations after validating them. At both admissions require
the clean publication marker, no dirt and matching incarnation. Reject
an already dirty file rather than consuming another transaction's work.
Independent offline reconstruction is still necessary: an empty queue
cannot establish that every source was guarded.

### Group changes and preflight

The [group-key-only design](../docs/design-notes/calendar-read-scalability.md#managed-schema-and-writer-experiment)
is a **failed control**: filtering inactive groups while reading can
exhaust a request at unchanged rights. Do not mix that writer with
precomputed eligibility. The [replacement trial](../docs/design-notes/calendar-read-scalability.md#precomputed-membership-eligibility)
changes one membership's postings per direct edit; a status or adoption
change that switches lanes must reconcile the old active roster and
all direct changes, including creates, ends and future starts. Verify
prior and final lane, head and slot multiplicity. Replace each changed
key once. No item or canonical roster rewrite for an eligibility change.
No new global invalidation counter. Preserve canonical epoch, audit,
replay, revision and complete publication in the **same commit**.

Separate three questions:

1. **Can this batch be authorized and validated?** Preserve existing
   admission, last owner, uniqueness, final-state, reference and retry
   rules. [Planner correction](../docs/design-notes/calendar-read-scalability.md#provisioning-boundary-and-automatic-work-decision)
   selected 2026-12-24: for a new change at plan and again under lock
   on apply, reject a projected final active set above today's validation
   capacity of 100 heads in **any affected group**. Include pending starts.
   Use the net batch, not intermediate size, grant count or sum across
   groups. Allow otherwise valid same-size swaps in either order. Do not
   bypass preimage checks or reapply an already committed receipt.
   Count first adoption even if the submitted role is unchanged.
   Defer larger online rosters. Existing excess requires separate offline
   review under explicit authority, never automatic trimming, revocation
   or repair. This design guard changes future planner admission, not
   current runtime, a general product quota or a maintenance threshold.
2. **Which operation is requested?** First-release decision (2026-12-24):
   classify the entire authorized request at plan and again under lock
   before applying. A single membership add, role change, end or revoke
   stays synchronous, including while inactive where supported. Include
   an otherwise valid same-group one-out/one-in swap or paired owner
   handoff as one atomic edit. No group posting walk. True no-ops and
   committed retries do not become new edits.
   Activation, deactivation, first adoption (even an unchanged role),
   roster imports, other bulk and multi-group edits require controlled
   maintenance regardless of size. These take precedence over individual
   edits in the same change. Refuse the whole online change with the
   [notice](#spine-112-group-maintenance-notice); never split, queue or
   silently extract a revoke. Existing access remains in force. A separate
   authorized individual revoke does not cancel independent grants.
3. **Is the chosen path safe?** Bound setup and indexed planner
   projections before materializing rows, including for refusals. Recheck
   plan, authority, references, receipt and epoch and recompute the
   whole-command structural checks under lock. Include the overflow witness,
   validation, pre/post images, triggers, audit, receipt, memory, journal,
   cumulative lock time, commit or failure and cleanup. Apply
   [§7.2](#72-remaining-proof-gate) to ordinary edits too. No live
   allowance selected. Insufficient
   evidence, invalid plans, access denial, contention, resource exhaustion
   or uncertain outcomes are not maintenance classifications. No automatic
   work threshold. Actual maintenance requires separately authorized
   exclusion, fresh validation, atomic publication, independent canonical
   and posting checks, failure recovery and safe readmission (§8). No
   new privileges, permission lag or online workaround.

### Writer safety and recovery

Apply [resource assurance](operational-resilience.md#resource-assurance)
to the **whole command**, not one allowance per helper. The
[disposable trial](../docs/design-notes/calendar-read-scalability.md#writer-safety-and-recovery-trial)
exercises the following design on membership-only provisioning, item
and link writes. Its fault cuts are not deployment settings.

1. **Enter and plan.** Retain managed exclusion through physical close.
   Bound input, normalized expansion and reference counts before walks.
   Check receipt identity and authority in the command's existing order.
   Bound M membership group references and H other group references
   (including status and adoption) from the normalized inputs, counting
   both old and new targets if different. G is the size of their distinct
   affected-group union, G ≤ M + H. Even a status-only request has a
   driver. Allow at most G indexed active-prefix width passes of 101
   heads each and G projections of at most 100 (subject, role) pairs.
   Stop on the overflow witness. Reuse each roster only in that snapshot.
   An indexed seek must skip ended history. Preserve full canonical hashes
   for separately referenced rows. Charge **each** reference, miss and
   re-read, even when the proof deduplicates IDs. Guard type and encoded
   width before fetching variable fields, not just before returning them.
   Pool bytes across groups. Classification itself, including refusal,
   must fit. Do not fetch an unrestricted roster to decide maintenance.
2. **Replan under lock.** Start over for apply. Reserve helper re-reads
   and all outputs before domain writes. A direct edit touches at most
   two membership IDs (swap or handoff), not two per group. Check old
   and new heads, group state, exact posting or absence and reverse key;
   at most one old deletion and one new insertion per ID for the current
   membership lanes. No status, adoption or mixed bulk bypass. No-op
   audit and receipt writes still cost space. Charge other command
   families from their own bounded request and propagation sets plus
   the §4 deltas, never from total history or relation degree.
3. **Protect resolution and unwind.** Include encoded receipt, response,
   audit, validation and trigger work. Ensure a fresh authorized retry
   can admit the largest receipt this path can commit, including lookup
   and decoding. Respect existing replay checks and prior receipt formats.
   Reserve independent cleanup time and disk margin before taking the
   writer lock; recheck under it. Count all waits, retries and finalization
   against one deadline. No repeated full busy allowance. Protect spill,
   checkpoint and rollback separately from logical row charges. If guards
   cannot be met, stop before mutation or roll back the entire unit.
   Never interrupt required cleanup to satisfy an exhausted work budget.
   Drain or isolate an unresolved connection; retain exclusion until safe.
4. **Report only known outcomes.** A lost reply, failed commit/close or
   unreadable receipt is not evidence of rollback. Preserve original
   command identity and semantic input. Resolve uncertain completion on
   a clean, authorized connection to the verified ledger and generation
   by supported readback or exact replay. A stale plan, changed authority,
   mismatched identity or capacity refusal cannot establish non-application
   of the earlier attempt. No fresh-ID retry, maintenance notice or second
   effect on that basis. If the file lineage cannot be established, require
   operator reconciliation. Journal growth alone proves neither outcome.

#### Ordinary command bounds

Use one finite work account for the outer command, including nested
helpers, retries within it and savepoint rollbacks. Returning a slot
to the final touched set does **not** refund work. Reserve a bounded
number of input keys, indexed visits, materialized and encoded bytes,
publication deltas and failure work before expansion. Debit attempted
operations as well as distinct outputs. The admission profile belongs to
the writer family, not to calendar reads. No new public quota.

| Driver | Design bound and enforcement point |
|---|---|
| Membership request | The two roster passes above per affected group, plus fixed keyed probes per submitted operation (explicit ID or open pair, group, subject, role and prior values as applicable). Count CAS re-reads again. Check group adoption on the original facts. Bound operator validation **before** joins: seek the raw eligible prefix, witness 33 against the existing post-apply 32-row invariant, then keyed account, active binding and subject checks. Do not lose the last-operator or owner checks. |
| Touched source | One old and one final classification per item; per image at most 78 range blocks and one pin contribution. Per relation image at most two sides. Per item-grant image at most 78 validity blocks and a start, per membership image one lane entry. Include reverse entries, old-key verification, net pin validation, uniqueness, FK, audit and trigger costs. Use keyed replacements; even a title edit on a highly connected item does not enumerate its neighbors. |
| Propagation | Count source changes when enqueued, including indirect consumers, old keys, drains and follow-up invalidations. Reserve space for finalizers before accepting another key. For each fan-out seek by source with at most remaining visits plus one witness, inspect widths first and stop the whole transaction on overflow. Charge the seek even when empty. Repeated paths share the residual allowance. In particular replace the predecessor's unrestricted [source-rule fetch](../src/spine/ledger/recurring_task_invalidation.py) on this path; preserve all applicable states. No filtering after an unbounded load, hidden cascade or truncation. |
| Resolution | Bound canonical UTF-8 bytes from the validated normalized request and response shape. Count every escaped occurrence, generated ID and path, longest effect, boolean and numeric encoding, hashes, stored columns, envelope and independent audit/response buffers. Bound replay before decoding; reserve the larger replay variant where applicable. For membership v4 use one result per operation, 19 decimal digits for positive SQLite integers and the longer applicable literal at each branch. Verify the actual sizes before publication. A tighter profile must still resolve earlier accepted receipts under the same authorization checks. |

Profile preparation must enumerate every statement family and finite
driver, including index coverage for FK checks. Refuse an unpriced
expansion; a path required for ordinary service cannot ship on that
basis. The [design checks](../docs/design-notes/calendar-read-scalability.md#design-closure-trial)
exercise representative boundaries, not all implementations.

Start the monotonic deadline before exclusion and open. Use non-waiting
acquisition or clip each wait to the lesser of remaining busy time and
elapsed time left after protecting cleanup. Include backoff, replan and
commit; no spin or timeout reset. Recheck reserved storage under lock
against the managed volume, including retained WAL, potential spill,
temporary files and independent recovery space. Don't rely on a checkpoint
succeeding or a free-space observation granting exclusive capacity.
Protect recovery space from other writers. On exhaustion or I/O error
stop new work, disarm cancellation for mandatory drain, verify transaction
state and close. Quarantine uncertain state under exclusion. A timer
cannot guarantee a deadline on a blocked filesystem; never report
successful completion or readmit on timer expiry alone.

### SPINE-112 group maintenance notice

The operation rule above requires a private actionable notice. Its
encoding and activation remain open. The [78 inactive groups observation](../docs/design-notes/calendar-read-scalability.md#managed-schema-and-writer-experiment)
was a **read regression**, not a maintenance trigger.

- **Interactive:** immediately return a distinct machine-readable
  maintenance-required outcome to the authorized operator or calling
  agent at planning or safe apply refusal. Identify the operation, a
  permitted target reference, why it cannot proceed online, that no
  requested change was applied and the next step. Distinguish a plan
  from a refused apply. The agent should relay this plainly, for example:
  “The group is still active. Deactivation needs a maintenance window
  to update calendar access safely. Nothing changed. Ask the operator
  to schedule that window.” Do not imply work was queued.
- **Apply:** recheck authorization, current state and safe online work
  before mutation, even after a successful plan. Only report refusal
  when non-application is certain. If the commit outcome is unknown,
  report uncertainty and reconcile the original operation by authorized
  readback or supported same-ID replay before retrying. Do not infer a
  maintenance block from a timeout, access denial or calendar failure.
- **Unattended:** an actual maintenance refusal must leave a durable,
  private operator-visible signal usable by Pulse, even if the change
  transaction rolls back. Preserve the actionable facts above and a
  correlation reference, not rosters, calendar content or hidden counts.
  Restrict delivery and lookup to authorized operators. Retries of the
  same blocked operation must not create duplicate notices. The block
  must remain discoverable across restart or failed delivery; sending a
  message is not the record. No alert for a plan or a calendar read.

## 5. Ownership cutover

Require [mandatory item ownership](mandatory-item-ownership.md). The only
first assignment for an item that already has committed relationships is
the [one-time offline migration](mandatory-item-ownership.md#3-one-time-migration).
It runs in §8's exclusive transaction before deriving any calendar rows.
Verify complete ownership even if no mapping is needed. A rebuild requires
that invariant already to hold; it never reapplies the mapping.

For example, if an unowned series has 13 already-owned pickup tasks,
assign only the series according to the approved mapping. Build both
directions of each eligible link from the final owners. Leave the 13
child owners, rule, bindings, work and grants alone. The same backfill
works for two previously unowned endpoints and a high-degree container.

After cutover a new item has no pre-existing committed edges. Only the
bounded set of relations written in its own transaction can require
postings at creation. There is no online adoption, degree threshold,
reverse scan for prior links, staging table, publication watermark or
maintenance coordinator. Do not retain an unowned import path. Missing
ownership blocks cutover or, if detected later, fails the affected
operation closed; never expose a partial graph.


## 6. Required read plans

### Before opening a managed ledger

Apply the [operational catalog boundary](STORAGE_ATOMICITY_SPEC.md#managed-operational-schema-spine-112-successor-only).
SQLite can load schema and statistics during the first prepare. A count
or manifest obtained from that connection **cannot** bound its own cost.

1. Offline under exclusion, verify the release inventory, engine profile,
   actual statistics, integrity and reconstructed indexes. Bind readiness
   to this physical file, ledger, fresh incarnation, package/layout and
   engine profile. Publish only after commit; a gap or crash between
   commit and publication remains closed. A copied in-file marker, inode
   alone or remembered successful query is not a trusted attestation.
2. Maintain that invariant between checks: restrict file, directory and
   DDL access, prevent online statistics writes and implicit refresh,
   require cooperating writers and shared use versus exclusive maintenance
   across processes. Revoke admission **before** restore, replacement,
   import, rebuild or maintenance. On unclean handoff or inability to
   exclude replacement (including ABA), require offline verification.
   The gate is not a new account/permission cache or domain-row scan.
3. Before any request opens, start the meter, acquire that protected
   lifetime and use the **release profile**, never observed occupancy:
   bound catalog rows and SQL bytes, statistics rows and widths and
   allowed reloads. Qualify setup, both admissions, interruption and
   cleanup on that build; reject an unsupported envelope. Hold through close.
   Bind the actual opened handle to the certified file before trusting
   its first snapshot; compare again at release. Verify exact inventory
   and publication in both transactions. Count all cost under §7; no
   permissions inferred from readiness. A missing admission prerequisite
   is `admission_unavailable`; retain existing capacity/denial precedence.

### Request lifetime

For a Calendar v2 range request only, use **one request-private SQLite
connection and two independent read transactions**. Open the database
once, admit the caller twice, assemble the calendar once. No pooling,
shared handles, cross-request statement cache or change to independent
reads. On every continuation run the same protocol again.

1. Start the request meter before opening the configured ledger read-only
   (`mode=ro`, query-only, foreign keys enabled). Begin from idle. In
   transaction one verify the runtime, exact inventory, ledger, realm, mode,
   layout and incarnation, then admit the caller and assemble the complete
   logical result and private dependency evidence under the [snapshot
   plan](#snapshot-plan). On continuation use the original evaluation
   instant and fresh permission time. Compare against the original
   logical result and private guards, not the last page alone.
2. Finish all statements and cursors and end the transaction. Require an
   idle handle with no pinned snapshot while packing and validating the
   proposed page. Retain the buffer and comparison inputs, not authority
   to serve them.
3. Begin a new transaction on the same idle handle for the [release
   plan](#release-plan), not a second range assembly. End the transaction
   and close the handle. Preserve the final selection, proof-store and
   expiry fences, including time spent waiting on locks. Never publish
   on the first admission alone, renew a deadline or leave a continuation
   proof for a denied page.

Drain readers before offline replacement or restore. Verify the opened
file still corresponds to the configured path at admission and release;
IDs read twice from a detached handle cannot prove this, even if a copy
has identical IDs. Unverifiable storage or a changed backing file is
`admission_unavailable`; differing valid authority or comparison evidence
retains `access_changed` under [v2 denial precedence](application-calendar-scalability.md#failure-and-denial-precedence).
On every exit, including interruption, finalize statements, unwind any
transaction and close. No retry on another handle with a reset budget.

The proposed admission holds a shared generation lease from before
open through close; changes to catalog, statistics or file generation
require an exclusive drain. Ordinary authorized data writes must still
be observable at release. Test a schema-cookie comparison inside both
snapshots **before** catalog SQL as an additional tripwire, never as
the lease, a file identity check or a substitute for either inventory
check. Include that probe's own prepare/reload risk. A cookie may
repeat and statistics or a replacement file may not change it.

**Cooperating process candidate (not a deployment policy).** Use one
non-replaceable local lock object per managed slot, outside the database
and its replaceable sidecars. Require every opener, including writers,
to take a shared lease before resolving the file. Check a bounded
external readiness record under that lease. Bind the actual SQLite
handle, file and release profile to it; recheck in both snapshots.
Keep the lease between snapshots, through unwind, actual native close
and the final proof/publication decision. End the SQLite transaction
between phases; the lease is not a data lock. Fail without publishing
if closure cannot be confirmed. A failed close with a live handle must
not permit maintenance: retain exclusion until drained or isolated.

Refresh, restore and replacement need exclusive admission, durable
withdrawal **before** mutation and positive verification before atomic
republication. Treat an absent/stale record or interrupted handoff as
closed. Invalidate old handles, tickets and continuation families at
replacement, including when a copy repeats ledger identifiers. Retiring
proofs alone is insufficient if an identical family can be reissued.
Do not introduce a browse generation that changes with ordinary writes
or expose file identifiers. The lease assumes protected directories,
lock identity, process participation, restricted schema and statistics
writes and supported local locking. It cannot fence a nonparticipant.
See the [generation trial](../docs/design-notes/calendar-read-scalability.md#generation-integrity-trial)
for the narrower evidence and remaining limits.

### Bounded item grants

Treat explicit sharing as a small exception set, not a second inventory.
In **each** transaction:

1. Bound membership discovery and its transitions separately. Determine
   the selected subject and distinct currently eligible direct groups
   under the existing adoption, status, role and validity rules. A future
   membership fences release; it does not admit that group's grants now.
2. **Authority now.** Seek current item grants by typed grantee, grant
   status and live permission time. The interval is start-inclusive, end-exclusive
   with null end unbounded. Recheck the interval
   against canonical values, current owner revision and the grant's
   current operation set using exact keys. Apply the
   [existing grant rules](permission-enforcement-and-web-admission.md#34-explicit-grants);
   stale-owner or inapplicable operations supply neither rights nor a
   deadline. Preserve every valid current contributor, including overlapping
   subject/group grants and redundant edit rights. Deduplicate only the
   resulting item IDs. Reuse this complete item-grant evidence within the
   snapshot; a support lookup must not restart a scan or bypass the bound.
3. **Next transition.** Compute one private earliest deadline across
   **all** applicable typed grantees, even if G is empty. Include finite
   expiries of current contributors and the earliest eligible future
   start, plus membership, directory and other applicable deadlines.
   Null requires proof of no timed transition. Future rows confer no
   current access. Tied starts do not create multiple rights or deadlines
   now. Recompute at release and on continuation; never move the original
   deadline later. An epoch alone cannot detect time passing.
4. Account separately for all work behind both answers. Never scan other
   grantees, revoked grants or unrelated resource kinds. Require bounded
   probes, including misses, rejected rows and prefetch. A scalar deadline
   is not a license to visit unlimited rows or waive a canonical owner
   check. The [expiry seek](#item-grant-expiry-seeks) alone and one
   validated future winner per grantee both [fail the controls](../docs/design-notes/calendar-read-scalability.md#the-grant-cutoff-and-proof-counter-are-different-failures).
   Use the [eligible interval and start indexes](#eligibility-keys-under-evaluation)
   instead; apply the [two cost gates](#72-remaining-proof-gate).

### Snapshot plan

Perform the following **once in transaction one** under
[v2 §§2–5](application-calendar-scalability.md). Use bounded batches of
driving keys, leading equalities and index ranges. No global sort, scan
of a populated calendar table, automatic index, DISTINCT over history,
or per-item SQL loop over a partition. Sorting a bounded, already
authorized result in memory is permitted.

1. Verify installed layout/incarnation, selection and live permissions.
   Apply the [bounded item-grant plan](#bounded-item-grants) before time
   selection. For admitted typed keys K seek only requested lane prefixes
   in the pin directory. Exact-fetch grant-only IDs G, including off-range,
   and independently prove any required support. Never consult another
   owner's directory on the strength of a single grant.
2. Resolve and witness the view zone and both boundaries afresh. For
   each nonempty pin key validate canonical bytes, digest and every pin
   against current compatibility evidence, once per distinct pin per
   snapshot. Compare the observed permitted version, evidence, complete
   TZif digest and length; a release label alone is insufficient. A
   valid substitution with identical bytes can retain the bounds.
   Absent/changed zone evidence means seek **all** rows for just that
   owner/lane/key via the stable index prefix and evaluate canonically.
   This is a bounded candidate source, not a global scan or a promise of
   successful resolution. Preserve query-zone errors. A malformed
   directory or inconsistent posting is infrastructure failure.
3. For each admitted owner/lane probe `calendar_evaluate` exactly once,
   plus the unpinned UTC partition and the valid nonempty partitions.
   For each applicable basis seek `calendar_start` with the full equality
   prefix through basis, `class='stable'` and `lo>=A AND lo<B`. Also
   equality-seek `calendar_cover` at each `(l,A >> l)` for that prefix:
   39 levels for UTC, 22 for civil. A nonempty pin partition may contain
   **both** bases. Fixed probe sets, batched; no hidden occupancy hint.
   By §3 these two arms are disjoint and complete. Retrieve an invalid
   pin partition only once, without the start/cover split.
4. Merge IDs with G and charge before filtering. Batch-check each hit
   against canonical authority, version, lane, class and time evidence,
   then run exact placement including both recurrence paths and unplaced
   coverage. Apply §3's source-first rule here too, not just at write
   time. Bound the raw source-set lookup at two **before** historical
   role checks. A details-first correlated lookup can walk every old
   version even when no series applies. Resolve a required upstream item only after independent
   access, not by walking followers or assuming the source is dated.
   Keep protected identities out of witnesses. Unknown time is not an
   index error. A demonstrably inconsistent certified bound is.
5. Assemble only requested `primary_location`, `people` and `linked_items`
   context in that order. Reject unsupported includes before assembly;
   no reminder evidence or action-eligibility lookups. Preserve core
   defer and actionability facts. For links, form distinct R across both
   whole streams.
   Drive exact `(root_id,owner_kind,owner_id)` prefix seeks on the
   existing neighbor primary key. All three are equality terms, never
   a filter after a root-only walk. Read both side values contiguously;
   keep side in storage and in canonical validation. No visibility
   predicate may reject rows inside that range. Stop at its upper
   fence even if the next owner has many neighbors. For G
   drive both exact ordered pairs through the forward bare index with
   its literal partial predicate. Never enumerate neighbors before the
   authority predicates. Validate the canonical bare relation, owner
   revision, both endpoint permissions and field disclosure before
   summarizing. Deduplicate by relation ID, reuse root proofs, fetch
   only actual missing endpoint summaries. Both owner and grant-only
   paths use the same [endpoint kinds](application-calendar-scalability.md#linked-endpoint-kinds).
   Resolve a container by its canonical shell and current common version.
   Read the two non-null status columns separately through private left
   joins on exact ID/version. Require (event status, NULL) for events,
   (NULL, task status) for tasks and (NULL, NULL) for projects/collections.
   Validate kind and legal values **before** deriving the single public
   `detail_status`. A CASE on kind alone masks stray detail. Reject a
   mismatch on an admitted hit as `admission_unavailable`; no extra
   status fields on the wire. Preserve memberships per root and the exact
   per-page map. No second hop or root promotion.
6. Bind the entire ordered dated and unplaced streams, coverage, requested
   context and full authorized link union **before** page splitting.
   Separately bind selection, query, incarnation, authority, permission
   deadlines, applicable time evidence and the disclosure dependencies of
   that result under [v2 §4](application-calendar-scalability.md#4-snapshot-consistency-and-current-disclosure).
   Compare both on continuation along with the exact resume key. Include
   changes off-page and dependencies outside the range, not unrelated
   items, directory inventory, generations or rejected candidates. Neither
   private edges nor index or directory internals enter public data.
   Do not keep a read transaction or cache response bodies between pages.

### Release plan

Transaction two must authorize the buffered result, **not** establish that
the schedule has stood still. Recheck the runtime, schema and storage
fences, selection, realm, mode, epochs, current memberships, grants and
deadlines on fresh permission time. Revalidate required view and
result-dependent zone evidence. Include a request-local witness for
**every indexed negative** relying on pin evidence (§6 assembly step 2),
even with zero matching items. Reserve both checks before using the
negative. Keep exact directory keys and verified pin evidence through
release; recheck the original keys and compatibility evidence by point
lookup, not by listing the directory again. Charge each distinct consulted
nonempty directory row in each phase, plus all seeks, misses, bytes and
validation work. A row removed by an ordinary edit is not itself a fence: validate the saved pins independently. Prove the same bounds under equivalent bytes; a changed
or no-longer-supported pin invalidating a negative is `access_changed`,
an uncheckable provider or broken structure `admission_unavailable`.
No second assembly. Drop miss-only witnesses after this request; never
add them to a cursor comparison. Rebuild them on each new assembly.
Batch exact-key checks from the private
dependencies of the **whole** logical result, including off-page facts
represented by the snapshot digest:

- Prove current authority for each root, authorized prerequisite and
  linked endpoint, including owner revision, applicable field access
  and permission for the version being shown. A newer title alone need
  not prevent release of an authorized snapshot. If disclosure depends
  on current source state, recheck that state, including restrictions on
  derived time. Never name an inaccessible source to explain unavailable
  time.
- Recheck actual location scope, role disclosure, directory label
  permissions and their applicable source fences. An association does
  not grant access to a label. Recheck each disclosed relation by ID,
  active status, type, direction, exact endpoints, bare metadata and
  restrictions. Readable endpoints alone cannot authorize an edge.
- Omit range searches, recurrence expansion, placement, new neighbor
  discovery and content reassembly. Don't add newly discovered data,
  strip a field, or downgrade a section at release. On continuation the
  next complete assembly catches new matches, changed versions, links,
  context or unplaced entries. An unrelated change alone is immaterial;
  an independent access epoch change (including on owner creation)
  remains binding.

Apply [v2 denial precedence](application-calendar-scalability.md#failure-and-denial-precedence).
Fresh denial takes precedence over stale success. Reject
changed authority, invalidated disclosure or conflicting continuation
evidence as `access_changed`; missing required structures, invalid
readiness or detected drift are `admission_unavailable`. Never release
unproved facts. No seek alone proves absence of corruption: §8 verification
and complete write coverage remain essential.

**Plan constraints.** Batch at most 100 driving tuples per statement in
the [reference probes](../docs/design-notes/calendar-read-scalability-2026-12-23/plans.py).
Bind data, preserve canonical comparison types, keep the constant driver
outermost, and require the complete leading seek predicates (including
the upper time bound for start ranges). Constrain canonical joins to exact
unique keys; a forced index name alone does not prove a seek. Use
an internally generated positive integer LIMIT from remaining room
including the witness (1–1,001), never interpolated client data. Do not
perform a seek at zero room without accounting for the witness. Revalidate
other shapes: statistics can change compilation, bound LIMITs can trigger
recompilation, and unpinned joins can scan small tables.

## 7. Cost contract and proof gate

Apply [calendar v2 §7](application-calendar-scalability.md#7-charge-work-not-inventory)
including its successor-only proof split. Charge distinct evaluation
candidates (1,000) before filtering in assembly; no candidate enumeration
at release. Allocate **100 access-proof rows per transaction**, two
non-transferable counters with a cumulative ceiling of 200 per request.
No retry, continuation within the request or optional scope gets a new
allowance. Debit a batch before materializing its evidence; size overflow
lookups from the current phase's remaining room plus a witness, never
from the combined sum or a negative LIMIT. Count resolved resources
(100) by union. In each transaction charge identity, active memberships,
every contributing grant, each distinct canonical owner row consulted
(including support and individual shares), each zone directory row
consulted and other required proofs, including people. No charge for
the empty pin sentinel. Neither unplaced rows nor invalid-pin fallbacks
are free. Identical proof rows may be reused within one transaction only.

For D-02 debit each distinct current caller membership (including
directory-only groups) and each distinct current target membership used
to establish sharing. **Also** debit each distinct required non-self
directory proof, including a nondisclosed result. Do not substitute a
label for the membership rows behind it, or double-count an adopted
caller row already proved in this phase. Repeat independently at release.
Future candidates used only for the transition set cost SQL work but
are not current membership proofs. This two-phase rule is independent
of §4's per-group provisioning check.

The aggregate time fence is a deadline, not another grant or an owner
proof per future row or per grantee winner. Charge **all** SQL visits;
any plan that validates individual owners to find that deadline still
charges their distinct owner proofs. Returning a minimum cannot erase
those costs or justify a private-data-dependent cutoff.
Limit each stream to remaining room plus one overflow witness, allowing
for already bounded duplicates; never truncate then claim completeness.

In assembly, for L admitted owner/lane pairs, V valid nonempty directory
rows and F invalid ones, the fixed time lookup bound is
`L × (1 + 1 + 39) + V × (2 + 39 + 22) + F` index ranges, plus
directory, authorization, hit and canonical work. Per-day
expansion and one lookup per excluded item are forbidden. For links,
let r, k, g be distinct counts of R, K, G. Reserve for
`P = rk + 2rg` physical probes even on an empty index. Enforce
[the product bound](application-calendar-scalability.md#neighbor-lookups)
before materialization. Count each returned
direction/pair match M before deduplication, each unique canonical
relation D and each non-root summary E. Thus 30 roots, two keys and no
G require 60 probes; a single link between two of those roots costs
two matches, one verification and no new summary. Release adds targeted
verification of that edge and its endpoint authority, not 60 more probes.

### 7.1 Statement reservations

**Historical comparator, not the admission algorithm.** Use these
candidate terms only for the earlier checked SQLite 3.53.2 programs:
[original shapes](../docs/design-notes/calendar-read-scalability-2026-12-23/plans.py)
except for the [four-key owner seek](../docs/design-notes/calendar-read-scalability-2026-12-23/owned_neighbors.py)
and [strict summary](../docs/design-notes/calendar-read-scalability-2026-12-23/container_cost.py).
For n issued tuples, m rows emitted **before** deduplication, b nonempty
batches, define `T = b × (A + F) + n × K + m × H`. Here K is cost per
tuple, not the owner set. Use the actual batch count (ceil(n/100) only
when packed); no free partial batch. Zero drivers issue no statement.

| Shape | F fixed | K per tuple | H per row | A prepare allowance |
|---|---:|---:|---:|---:|
| Directory | 10 | 12 | 10 | 128 |
| Evaluate | 10 | 12 | 5 | 128 |
| Invalid pin fallback | 10 | 14 | 5 | 128 |
| Start | 10 | 23 | 5 | 256 |
| Cover | 10 | 20 | 5 | 128 |
| Candidate owner/version check | 15 | 40 | 0 | 128 |
| Owner direction | 10 | 14 | 9 | 128 |
| Grant pair | 11 | 10 | 10 | 128 |
| Canonical relation and two owners | 19 | 41 | 0 | 128 |
| Non-root summary (separate private statuses) | 18 | 61 | 0 | 128 |

F, K and H bound executed instructions for those programs, not elapsed
time, B-tree pages or SQLite in general. F includes coroutine setup,
termination and final driver test. K includes loading/yielding a tuple,
the entire non-repeating consumer path, failed seeks, end fence and loop
back. Unique joins include hit and null-extension paths in K. H covers
each repetition from the range fence through result, limit and advance.
This requires no rejecting filter inside a repeating range. Check
EXPLAIN control flow as well as plan names; a filtered walk cannot be
costed by returned rows. A is a **trial debit**, not an established
upper bound. Schema/statistics loading is additional core work.

For the [rechecked owner program](../docs/design-notes/calendar-read-scalability.md#owned-neighbor-recheck),
charge five producer instructions per key, seven consumer instructions
through SeekGE, a final IdxGT and loop-back. Only the nine-instruction
output loop repeats. The strict summary has no result loop; count both
null-extension paths, including both repeated flag checks. Different
plans must justify their own bounds.

For the original four-column comparison only, with owner and grant
matches Mo and Mg (H is the per-row term):

```text
seek  = T_owner(2rk, [rk>0]) + T_pair(2rg, [rg>0])
total = seek + H_owner × Mo + H_pair × Mg + T_verify(D,0) + T_summary(E,0)
```

Brackets reserve **one extra match per nonempty stream**. Before either
stream reserve the entire seek term. Before execute, cap hits at what
fits plus that witness; carry remaining room across batches, including
driver prefetch. Stop the entire optional scope on the witness, never
use a truncated prefix. Reserve D and E before those batches. For 30
group roots with one internal link and k=2, g=0, the trial reservation
is seek 1,965, two hits 18, verification 188, total 2,171 for assembly.
For 40 it is 2,731. Neither example requires a non-root summary.
Neither includes release.

**Combined directions, successor.** In that formula replace
`T_owner(2rk, [rk>0])` with `T_owner(rk, [rk>0])`. Keep both ordered
grant pairs, both side values, every emitted hit before deduplication
and both overflow witnesses. Do not divide match or verification work
by two. Qualify the actual program independently: require a seek and
end fence on all three authority terms, no rejected-row loop, and a
bounded producer, miss path and output loop for the supported batches.
Exercise incoming-only rows, a root with both directions, repeated
occurrences, self-links, grant-only neighbors, opaque rows, and true
exhaustion. The [lab coefficients](../docs/design-notes/calendar-read-scalability.md#combined-direction-household-trial)
are not universal bounds.

Separately protect the disclosure checks in
transaction two for every retained scope, including the relation and
both endpoint authorities. No uncharged rechecks. Require prior optional
charges plus reservation strictly below the interrupt threshold in each
transaction before admitting optional facts in assembly. Charge
the greater of reserved and actually metered work for the same operations,
not their sum; never refund short circuits or unused private probes to
admit more context. Keep the actual SQL interrupt and deadline guards.
Prior sections count against the same optional allowance. Respect
12,500 optional VM steps per transaction at most, 25,000 optional, 75,000 core,
100,000 total, 5 s including at most 2 s busy. Mandatory overflow means
`capacity_exceeded`; optional exhaustion in assembly alone means complete
scopes or `context_unavailable`. Never leak a partial map. Once assembled,
failure to complete disclosure checks withholds the page, not just the
section. Lost snapshots, hard limits and fresh denials take precedence.

### 7.2 Remaining proof gate

The §7.1 table is not an end-to-end bound. See the [current disposition](../docs/design-notes/calendar-read-scalability.md#ratification-readiness)
and the [one-assembly control](../docs/design-notes/calendar-read-scalability.md#snapshot-and-disclosure-recheck).
Apply [resource assurance](operational-resilience.md#resource-assurance)
to one explicit build and combined inventory (including SQLite objects,
statistics, writer guards and permission indexes). Never combine costs
from different layouts as one execution. **Revised assurance (2026-12-24):**
replace universal numerical certification of compiler paths and WAL
frames with structural arguments, enforced guards and targeted evidence.
This accepts residual engine variability, not a budget increase.

- **Before design ratification:** document structural bounds and an
  executable check for each path below. Identify drivers, maximum visits,
  widths, misses, overflow, admission, independent release and unwind
  obligations. Demonstrate feasible headroom and safe refusal on the
  combined prototype for the [household target](application-calendar-scalability.md#household-acceptance-target).
  Bound preflight and ordinary writes structurally; define exclusion,
  recovery and writer participation. No known private-data admission
  split, unbounded scan or unsupported safety assumption on that path.
  Identify blind spots and the guard or targeted proof for each.
- **Before activation:** qualify the exact package on its supported
  configuration. Verify indexed paths and driver limits, instrument
  consumption end to end, test the household matrix, adverse cases and
  first/continuation pairs at the actual admission edges. Block on
  unbounded work, failed containment, hidden-only differences or missed
  success targets. Repeat affected checks on build, plan or layout change.

Separate **admission** from **containment**. Allocate from public shape
and already authorized drivers only; validate products and widths before
expansion. Include misses, full batches and overflow witnesses. Protect
release and unwind before spending; use fixed headroom per supported
profile where work is not visible to a meter. Justify it with adverse
measurements, explicit margins, guard granularity and failure tests;
never select it from the current file's contents. Keep cumulative runtime
stops. If a data-dependent path can cross a stop at fixed authority and
disclosure, require a targeted bound or change the path. Measurements
alone cannot justify that path. No assumption of equal timings.

**Candidate admission method.** Use a fixed build/layout profile
with independent allowances for cold load and prepare, assembly,
release and failure tail. Partition core work **before** opening;
charge each phase's directory probes within it. Keep optional work
separate. No slack from a miss, early success or fewer statistics rows
may change a later admission. Protect release against the whole result,
not the page. A changed authority must still take precedence over a
stale proof; do not extend an existing deadline. Do not retry an
expired program or an interrupted read.

For the checked full-prefix directory program let P be the product
of current distinct caller groups and distinct required non-self targets.
Use all such pairs, never just known successes. Let C count proofs
already charged in this transaction **before** the first target probe.
Reserve `20P + 25 × (100 − C + 2)` execution steps when P is positive:
each seek includes a miss or the first future witness, each current
hit adds at most nine plus sixteen for canonical detail. Stop at
the first future record. Include a possible final duplicate pair.
This assumes disjoint keys, current targets newly charged once and
stopping on first error or overflow. If a target is already charged,
reuse its validated evidence or price that execution separately.
Don't use C to discount for hidden hits, prefetch beyond the stopping
pair, or forget the separate non-self proof. No targets means no pair
program. Recompute independently in release. This formula is specific
to the checked program, not a portable SQLite bound.

Include both exact catalog comparisons and charge bounded statements
and binds even on refusal. Require generation exclusion, no implicit
statistics refresh, fixed plans independent of values, and no permitted
in-step schema reload. Check cancellation after prepare **before** step.
Any allowed recompile must have separate prior headroom; otherwise
prevent it, don't just count it afterwards. Verify each permitted
program family offline, including empty and refreshed states. A
statistics-dependent scan disqualifies that program, not a particular
household. Never freeze statistics, select by private cardinality or
degrade disclosure to fit. See the [design closure trial](../docs/design-notes/calendar-read-scalability.md#design-closure-trial)
for the measured partition and limits of the demonstration. Its
numbers are not new product caps.

Obligations at both stages, at the respective level of proof:

- Retain the §7.1 owner controls (empty, miss, last prefix, large private
  partitions, multiple hits, overflow, self-links and both statistics
  states). Verify the integrated owner, grant-only and summary paths
  against the final manifest. The tested pager used fixture-specific
  selection, not the complete successor.
- **Connection.** Protect cold-open headroom for the full
  successor manifest and supported SQLite builds/statistics states, not
  the observed cost of the current file. Include setup and cleanup once,
  admission, prepare/reprepare and any metadata reload in **both** transactions,
  prior optional scopes and final release. Meter actual work throughout;
  charge the greater of reserved and actual work for the same term, not
  both. Keep a single elapsed and cumulative busy allowance. Prove file
  identity, snapshot independence and cleanup under §6. Reject plans
  whose private occupancy can change availability at the core boundary.
  The [parallel cost trials](../docs/design-notes/calendar-read-scalability.md#parallel-cost-gates)
  narrow this to specific candidate programs, not a certificate. Include
  failed-open handle ownership before registration, a stop check between
  preparation and step, and any in-step reload; a final counter is too late.
  Test preparation, prohibited reloads, early and late stops, busy
  close and residual work after cancellation. A counter read only after
  exceeding a contractual limit is not enforcement. Never abandon cleanup.
  Replay the 30-root, nine-key case with 200 pending memberships fixed:
  after ANALYZE, adding private or opaque edges alone must not change
  admission of either the initial request or an existing continuation.
- **Release.** Bound the second transaction independently by exact
  dependency keys: live admission and authority, time evidence, roots
  and sources, fields and relationships. Include all distinct supporting
  owners, grants, labels and transitions behind the full authorized digest,
  even on a small page. Prove missing keys, changed restrictions and
  denied reads cannot bypass the final check. No assumption that targeted
  checks cost a fixed fraction of the former second assembly.
- **Grants.** Derive work bounds for current authority and the next
  transition separately in both transactions, reserving them before
  optional work. Include batch/prepare costs, every grantee prefix seek
  (including misses), all header visits and owner, revision and operation
  probes, prefetch, end tests and overflow witnesses. Bound membership
  work separately, including future and rejected rows. Neither the size
  of G, the 100 proof rows per phase nor an output LIMIT bounds this work. For a
  raw allowance `B` include `B+1` visits and up to `B` full validations;
  justify the bound from the supported plan and authorized request shape,
  independent of hidden occupancy, page size and early exits. No refund
  for fewer visits; no new grant-write quota or arbitrary numeric cap.
- **Group intersection.** Preserve D-02's own caller-start evidence even
  under an earlier aggregate deadline. With unchanged authority, epoch,
  directory facts and deadlines, compare first/continuation at 0, 77,
  78 and 1,000 inactive groups retaining active membership heads, plus
  rejected current and future rows in the wrong lane. Repeat at the
  candidate's actual boundary and with refreshed statistics. Also test
  activation, adoption, rollback and revocation while disabled. Do not
  let a membership return limit hide rejected-row work. At identical
  caller, current targets, transition **set** and labels, compare 100
  and 101 raw directory rows solely from future ties. Require identical
  assembly and release evidence and continued paging, including under
  concentrated future starts on a non-adopted pair. Reject ambiguous
  current evidence. Also distribute the same witnessed future date
  across distinct person/group pairs at identical current rights and
  proof demand. Price one potential future witness **per pair** and
  both heads of a stopping duplicate. A successful concentrated
  tie test does not cover this shape. Compare both pages on each
  side of the projected work boundary. Check actual proof overflow
  separately with §7's additive membership and directory charges;
  cover 99, 100 and an attempted 101 in each transaction. Deny overflow
  even with unused room in the other phase, with no new cursor proof.
  Retain fresh access denial precedence. Older label-only trial totals
  cannot establish capacity.
- **Failure and privacy.** A mandatory work overflow, including the
  witness, means `capacity_exceeded`, no page or new proof. This guard
  alone is not a privacy proof: if only undisclosed rows can tip the
  decision at fixed authority and deadlines, the plan is **not eligible
  for ratification**. Establish the supported envelope independently of
  private request data and test its boundaries. An active-only prefix
  fails this test with `B` versus `B+1` expired grants. The expiry seek
  removes that case, **not** future or stale rows. In particular, compare
  one versus `B+1` future grants with identical first start and no current
  rights. A raw cutoff alone would still distinguish them. Repeat the
  [five/six future-owner and one/two grantee controls](../docs/design-notes/calendar-read-scalability.md#the-grant-cutoff-and-proof-counter-are-different-failures)
  and the revised 40-root seven/eight and 46-root one/two pairs. Push
  each to the actual new boundary. Count rejected starts on
  the future arm and future rows on the current arm. Also check the
  primary location read with 1,536 vs 1,537 private items. Seek only
  authorized IDs; do not rely on SQLite choosing a sparse order.
  Refine a failing plan before adoption. No runtime fallback, weaker
  privacy or silent provisioning constraint.
- Exercise the strict project/collection summary with both details
  absent through actual authorization, assembly and release; the isolated
  statement test is insufficient. Charge matches, verification and distinct missing
  summaries, including endpoint proofs and standalone section bytes.
  Never probe a container's other links to construct its summary.

**Writer counterpart (§4).** Bound preflight, validation, mutations,
receipt, refusal and unwind by operation, affected keys, fan-out and
logical bytes. Limit roster projections before loading wide rows; test
ended history, overflow and stale plans. Recheck under lock. Require
cumulative busy/deadline guards and reserved disk space for safe failure.
Qualify actual lock exposure and storage pressure under contention,
wide keys, splits, spill, checkpoint, interruption and rollback, including
nonzero journal growth without commit. Show safe stopping and recovery;
do not infer physical frames from row counts or VM steps. Distinguish
known rollback from ambiguous completion. Show how
unsupported writers and file replacement are excluded and how recovery detects bad
canonical facts independently of the postings. Do not copy a read VM
limit into write policy. Later process, crash, migration and packaging
tests verify those mechanisms; they cannot supply a missing design bound.
Use the [writer protocol](#writer-safety-and-recovery) for design review.
Exercise an exhausted reference allowance before roster fetch, an exact
retry after response loss, blocked replay of a committed request, peer
visibility on both sides of publication and a capacity failure during
finalization. Trace every remaining width and fan-out driver before
claiming a complete ordinary-write bound.

Require plan, visit, byte, VM and timing evidence, including empty
tables, nonmatching partitions, duplicate sides, canonical validation,
limit checks and the 40-root control with and without people. Investigate
missed margins; an unsafe estimate cannot govern admission. Empty, private-only,
and opaque-only variants must agree at the budget
boundary on availability, capacity, cursor acceptance and public facts.
The statement evidence does not discharge the integrated proof gate.

## 8. Migration, verification and recovery

Schema 25 is the design baseline, not a reserved predecessor. Allocate
the next free version at implementation and reconcile intervening
migrations, writer coverage, manifests and package pins first. Preserve
the [existing migration chain](STORAGE_ATOMICITY_SPEC.md#3-migration-and-operational-boundary).

1. Revoke [managed admission](#before-opening-a-managed-ledger), drain
   holders, inventory predecessors and review unexpected additions under
   the successor rule without modifying predecessor semantics. With
   writers and serving readers stopped, verify a consistent,
   restorable predecessor backup and space for new indexes, temporary
   work and rollback. Validate exact predecessor schema and canonical
   invariants. Require an idle FK-enabled connection, then one exclusive
   ordered migration transaction. Refuse conflicting objects; no blind
   `IF NOT EXISTS`, ad hoc upgrades or implicit commits.
2. Apply the [one-time ownership migration](#5-ownership-cutover) in that
   transaction. Verify completeness against **all** coordination items,
   not an inner join limited to existing owners. No independent commit.
3. Install exact tables/indexes. Backfill deterministically from canonical
   rows in bounded keyset batches **within** that transaction, never from
   v1 pages. Classify every item, build pin counts/covers
   and both directions for every eligible
   relation. Unknown time takes the evaluation lane. The derived backfill
   itself must not change ownership, item, grant, relation, reminder,
   timezone, history, epoch, receipt or attempt facts.
4. Independently enumerate expected rows and check **both directions**:
   missing and extra items, owners, stable certificates, block coverage,
   counts, lanes, endpoint revisions/directions and status/metadata.
   Verify exclusions and absent directions too. If today's provider
   cannot reproduce an old certificate, retain the guarded evaluation
   fallback; validate structure, authored dependencies and cover against
   stored bounds, report unverified bounds, and require matching evidence
   or offline reclassification before certifying them. Never bless a
   negative from different zone bytes. Independently validate canonical
   heads **before** deriving expected postings. Check head/revision
   agreement and lineage, status/interval/role, grants and operations,
   owner references and applicable adoption, unique-subject and
   one-owner invariants. A damaged head and its missing posting can
   otherwise look like a correct exclusion. Report excess separately;
   never repair canonical membership as part of rebuilding indexes.
   Verify all permission and group postings by independent reconstruction,
   barriers and empty obligations. A failed rebuild stays withdrawn;
   stale handles must not publish after recovery. Keep withdrawal effective
   **outside** the rebuild transaction. A rollback after verification must
   not re-admit the old, damaged projections. Reconstruct placement,
   directions, eligibility and group keys as one publication, not
   separately served repairs. Validate the committed generation from a
   fresh connection before reopening. A valid-looking change to canonical
   rights cannot be authenticated by rebuilding indexes; on suspected
   canonical tampering stop for trusted recovery evidence, not reindexing.
   Check indexed plans. Install the
   fresh incarnation, record version, run exact manifest, integrity,
   FK and deep checks and commit only on success. Fresh ledgers must
   converge on the same layout with empty partitions.
5. On failure roll back the whole step, including ownership, epoch and
   migration evidence. After commit, binary rollback
   requires the verified predecessor backup **and** matching code, with
   explicit accounting for post-backup writes. No dropping indexes or
   editing version markers. Older writers fail closed. Offline rebuild
   fences old readers/proof families, verifies canonical ownership,
   regenerates projections from truth with a fresh incarnation and
   re-verifies before reopening. Never rebuild on a calendar request.

Routine readiness checks only the protected registration, bounded
inventory, format, clean publication and package compatibility.
Explicit deep verification checks current canonical
ownership and history coverage, pin counters, and missing or excess
postings. No full integrity or history scan at startup.

## 9. Required evidence before delivery

Extend the [v2 exit checks](application-calendar-scalability.md#8-contract-transition-and-release-evidence);
use disposable ledgers and compare small cases to exhaustive canonical
evaluation, not to the new indexes themselves.

| Area | Required assertions |
|---|---|
| Range | Exhaust all small intervals/points and boundary A values; domain extremes, carry-in over years, equal event end versus equal due window, day defaults, DST, defer-only, missing midnights. Compare ordered placed **and** unplaced streams. |
| Classification | Archive, terminal toggle, historical seed after version changes, distant exceptions, stale follow-source with off-range due, unavailable source, pin loss/substitution/recovery and counts shared across bases. No missed roots, history walk or protected proof. |
| Linked containers | Verify excluded rows and canonical owner revisions, both directions, both bare relation types and both owner/grant paths. At fixed roots, keys and grants, unrelated children of a shared container add no neighbor probes. A displayed endpoint rename changes the next assembly; making a link opaque must stop release even with both endpoints readable. Distinguish private neighbors from admitted rows with missing or inconsistent evidence. |
| Atomicity | Every writer in §4; owner/edge ordering both ways, failed CAS, ignored insert, replay, trial, nested rollback, SQLite interruption, failed finalizer, connection reuse. Compare all derived rows, not just public output. |
| Ownership | [Creation and migration cases](mandatory-item-ownership.md#4-before-activation), both endpoints mapped or only one, self-links, opposite owners, both types and opaque/inactive exclusions. A legacy container with 1,000 links uses the same offline step. Fail after mapping and during index build; verify no partial visibility. An ordinary new edge on a high-degree item touches only that edge's two directions. |
| Query and release | Personal/group fixed 30 and separate 40-root controls through 1,000 accessible items; 101 with one hit; real overflow; supported plans, visited rows, reservations versus VM steps, memory/bytes and timings at every page size in the parent matrix. Assert one assembly, two admissions and no second placement or neighbor discovery. Test G-only, redundant grants, time transitions, inaccessible history and the privacy pairs in §7. |
| Connection lifetime | One cold handle per request, two distinct transactions; no reader held while packing. Test with and without statistics, private-only changes near the core limit, a committed revocation between transactions, same-ID file replacement, interruption, lock contention and cleanup. No unauthorized page, leaked handle or reset budget. |
| Grant work | Compare against exhaustive authority and earliest deadlines. Test subject and group prefixes together at B−1/B/B+1, an empty prefix, an eligible last row, all expired, future-only, open end, exact start/end, stale owner, revocation and overlapping grants. Include the 1,000 ineffective-header controls and a future membership. Verify expired history adds no header visits. Test genuine overflow and private-only equivalence separately; no partial authority. |
| Release races | A title-only edit with unchanged disclosure can release the original value. Independently test permission loss on root, protected upstream time, role, label, location, edge or endpoint; test selection, pin and expiry changes through final release. Never mix snapshots or release after denial. |
| Negative pin | Lose the only off-range partition's pin after an empty assembly: no publication. Add an unrelated valid pin between pages at fixed authority and result: fresh checks, no chain invalidation solely for the addition. |
| Caller starts | Compare 1 versus 101 future heads tied at the same time across eligible groups, separately per lane, with earlier aggregate expiry. Require identical pre-transition first and continuation pages, D-02, deadlines and bounded witness work in both phases. Expire the original family by the earliest deadline. |
| Status only | A valid deactivation with M=0, H=1 checks one group at plan and locked apply; within capacity refuse for maintenance. Witness 101 existing active heads instead: stop for offline review, never issue a routine maintenance determination or mutate. |
| Continuations | At unchanged authority and time fences, unrelated off-range edits (including same-pointer changes) and private-only rows must not invalidate. A move into range, off-page version change, newly unplaced item or changed context must invalidate. Check access epoch changes even after reversal. |
| Scope | Prove complete and unavailable people, links and location independently. Reject deferred includes rather than returning an empty section or issuing policy, work, attempt or action queries. |
| Recovery | Fresh/populated equivalence, interrupted migration, mismatched manifest, missing/extra postings, bad counts, disallowed old writer, restore/rebuild and invalidation of pre-rebuild cursors. No read-side writes or background fill. |
| Managed admission | Exact main/engine inventories; additional views, triggers, indexes, tables, stale/oversize statistics and TEMP shadowing; reject before ordinary open without removal. Verify maintenance exclusion, failed publication, same-ID replacement and stale handles. |
| Write barriers | Registered and unregistered connections including precompiled statements, separate web writers, preview clones, worker and standalone helpers. Test implicit replacements, forgotten finalization, altered settings, stale publication and epoch bypass. Include FK work on receipts as well as projection deltas. |
| [Group maintenance notice](#spine-112-group-maintenance-notice) | Test small and large status changes, unchanged-role adoption and mixed batches. A blocked plan gives guidance without alerting. Reclassify under lock; stale plans are not maintenance. On safe maintenance refusal no domain changes; lost commit response instead reports unknown. |
| Online classification | 99/100/101 including pending, swaps in either order, last owner, inactive revoke, replay and pre-existing excess. Verify valid individual changes immediately and atomically; failure leaves no partial change. |
| Unattended block | Refuse an actual apply, roll back, retry and restart with Pulse delivery failing: one actionable block remains visible to authorized operators only. |
| Normal operation | An eligible online change succeeds normally. Neither it nor a calendar read (including a capacity refusal) emits a maintenance alert. |
