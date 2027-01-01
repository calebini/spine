# Application calendar v2: calendar range

> **Superseded by [ADR 0009](decisions/0009-calendar-range-plain-sqlite.md) (2027-01-01).**
> For active Calendar v2 rules, use [application-calendar.md](application-calendar.md).
> The §7.2 VM-step proof gate, two-phase release recheck, server-side proof families,
> native SQLite ABI pin, and Stage Ops custody model described below are retired and
> preserved for historical reference at Git tag `archive/spine-112-native-v2`.

Status: **Superseded · historical SPINE-112 design.** Supersession
approved 2026-12-20; design only, not activated. This is the only
calendar range target for new work. The local 0.17.0/schema-25 backend,
registry, schemas, fixtures and routes still implement calendar v1.
Rollout and client adoption remain blocked.

**Pending clarification with successor contracts:** negative pin witnesses,
optional-scope proof charges and release precedence below refine the
ratified baseline (`0a0f7f2`); the rights and ceilings are unchanged.

[Query](#query-and-result) · [Authority](#2-establish-authority-before-seeking-time) ·
[Placement](#exact-placement) · [Context](#launch-context) ·
[Links](#edge-scope-and-disclosure) · [Paging](#page-packing) ·
[Wire](#successor-wire-boundary) · [Release gates](#gates-before-activation)

### Which rules govern v2?

Start here for `calendar.range`. This document defines the query, selection,
returned facts, disclosure, paging, limits and successor wire requirements.
No application-calendar v1 rule applies by default. The
[predecessor design](application-calendar-view.md) and
[wire companion](application-calendar-contracts.md) document what the old
backend did, not additional requirements for v2.

- [Decision 0008](decisions/0008-application-api-boundary.md) governs the
  application boundary. Spine returns authorized facts. A client such as
  Kinflow chooses presentation and when to refresh, not who may see what.
- [Storage and indexing](application-calendar-storage.md) owns the physical
  plan and [resource qualification](application-calendar-storage.md#72-remaining-proof-gate). [Mandatory ownership](mandatory-item-ownership.md)
  owns the successor writer changes and offline cutover. Neither design
  authorizes migration. See [current readiness and historical controls](../docs/design-notes/calendar-read-scalability.md#ratification-readiness)
  for what is reproduced, narrowed or still open under [§7](#7-charge-work-not-inventory).
- [Successor wire requirements](#successor-wire-boundary) describe a future
  package. No implementation, machine contract or activation follows from
  this consolidation. The [independent reads API](independent-activity-reads.md)
  has its own v2; it is not this calendar.

Under the [architectural doctrine](architecture.md#who-owns-each-guarantee),
a browse result describes one coherent read snapshot. Spine rechecks
disclosure before release, not whether every title is still the latest.
A later edit must pass its own current checks. There is no client-selectable
consistency mode.

## 1. The failure and the intended change

In the [fixed-month experiment](../docs/design-notes/calendar-read-scalability.md),
30 group activities, one assignment and one link fit. Adding 16 unrelated
older events made links unavailable alongside people. Adding 19 instead
made even the basic month fail. Discovery proved the whole readable catalog
twice; link lookup reserved every possible pair involving a result item.
Smaller pages change neither cost. Raising the limits postpones both failures.

**Prove the requested result, not an unchanged catalog.** For
ordinary subject- and group-owned history, make work depend on the selected
owner scopes, possible overlaps, unresolved time, actual support and visible
edges. Unrelated, provably disjoint history must not consume per-item proof
rows, resolved-resource slots or link probes. Keep existing ceilings
except for the [Calendar-specific proof split](#7-charge-work-not-inventory).
The same month on an unchanged ledger must have the same authorized facts,
whether fetched in one page or many.

This is a calendar-specific access path under [Decision 0008](decisions/0008-application-api-boundary.md),
not a client join, new ACL, service, persistent response cache or second
calendar. A month full of genuinely relevant items, many complex series,
unavailable times or a large explicit grant set can still exceed capacity.
1,000 catalog items is a regression case, not a promise of 1,000 simultaneous
activities, grants or independently unresolvable schedules.

### Query and result

For a selected operator, return the authorized events and due tasks that
**occupy** the requested local dates, plus any authorized roots whose
time cannot be established. Unlike [agenda](schedule-operations.md#42-selection-and-expansion),
include an event in progress even when its start precedes the range.
One logical request and its continuations must suffice: no client-side
catalog walk, recurrence expansion or follow-up joins. Detail, overdue
history, undated inventory and writes are separate operations.

The closed [range request](#successor-wire-boundary) contains `contract_version`,
`request` and optionally the outer equality guard `expected_access_epoch`.
The inner object is closed:

| Field | Rule |
|---|---|
| `start_date`, `end_date_exclusive` | Required Gregorian dates, inclusive start and exclusive end, spanning 1–31 civil days. |
| `timezone`, `timezone_database_version` | Required IANA view zone and concrete tzdb release. No `system_current`, user preference or host default. |
| `include_terminal` | Required boolean. Applies to roots and occurrences, not linked summaries. |
| `include` | Optional duplicate-free set of [launch keys](#launch-context); default `[]`. Sort by Unicode code point for normalization, not for evaluation. |
| `limit` | Optional decimal string `"1"`…`"100"`; default `"50"`. Counts both streams together. |
| `cursor` | Optional continuation from the preceding page. Omit on the first request. |

Omit absent inputs; explicit null is invalid. Resolve both local midnights
independently under [timezone compatibility](timezone-compatibility.md).
Require unique and increasing UTC bounds. A civil day need not last 24
hours. Distinguish invalid query bounds, an unavailable requested tzdb
release and an individual item's unavailable time (§§3, 8).

Every range success returns the selected identity and the following result:

- `query` (normalized inner request including defaults, without cursor),
  `range_start_utc`, `range_end_utc`, first-page `evaluated_at_utc`,
  `query_hash` and `source_snapshot_hash`.
- `entries` then `unplaced_items` in [canonical order](#stream-order-and-resume),
  temporal `coverage`, and the page's [link_map](#edge-scope-and-disclosure).
  Every page stands alone, even when it contains only unplaced items.
- `has_more` and `next_cursor`. A nonfinal page has a token, a final
  page has null. Only a genuinely empty result can have an empty page;
  it is complete and final. No result or section claims anything about
  inaccessible records.

## 2. Establish authority before seeking time

For the assembly transaction of **each request**, including continuations:

1. Re-admit the selected account, subject, binding, realm, access epoch
   and effective memberships at live permission time. Derive a sorted
   set of owner keys: the subject and only the groups whose current
   membership confers item read. Keys are typed; never equate a subject
   and a group by spelling. Every item must be owned (§6). Participation,
   assignment, delivery and a relation never grant read or edit.
2. Use the admitted owner keys as **leading equality predicates**, not a
   filter after a global time scan. Never enumerate all items in those partitions.
3. Use a [bounded item-grant lookup](application-calendar-storage.md#bounded-item-grants)
   for the selected subject and every effective direct group grantee,
   even when no owned item matches the range. Match the current owner
   revision, grant revision and operations, status and start-inclusive,
   end-exclusive validity at **permission** time. Retain
   each contributing grant and its transitions, including redundant edit
   authority. Deduplicate item IDs, not proof costs. Fetch by exact ID
   those whose owner key was not admitted; call this set **G**. Evaluate
   these individually shared items even when out of range. Keep current
   authority evidence, not their unrelated content, in the private proof.
   Do not expand a grant to the owner's other items.
4. Merge the owner-key time candidates (§3) with G. Batch-check canonical
   ownership, version, lifecycle, eligibility and temporal prerequisites
   before projection. A posting cannot confer authority. Use the same
   independent exact-ID authorization for required upstream sources and
   optional supporting records, **not** membership in the date results.
   Read access is not edit eligibility. Never discover
   a root by walking its followers.

Re-admit current authority at release under §4 without repeating temporal
selection. Separately compute the earliest relevant permission transition.
A future share does not confer access or add a calendar candidate. Retain
one private clock boundary (or evidence of none), not a calendar proof per
future share or per grantee's earliest start. Still charge every owner row
actually consulted and all work establishing the boundary (§7).

Ordinary group ownership needs no grant per item. Treat explicit shares
as exceptions: bound the work of finding **both** current authority and
its next change, including examined rows that grant nothing. The 100
access-proof rows per phase are not a grant lookup budget or a sharing quota.
Never truncate a grantee's permissions or assume a missing deadline
because the lookup ran out of room.

Keep authorization in Spine. The [eligibility index proposal](application-calendar-storage.md#eligibility-keys-under-evaluation)
precomputes which canonical facts to examine, never a person's effective
rights, audience, role or display label. Re-evaluate authority at both
snapshots; a posting is not a permission. Defer materialized per-reader permissions,
cross-request permission caches, propagation jobs, relationship-based
inheritance and a separate authorization service. Revisit only if real
sharing workloads outgrow the bounded approach or policy needs change.

## 3. Prove a miss or evaluate the item

Only non-archived events and tasks can enter `entries` or `unplaced_items`.
Projects and collections are excluded by kind, even with `include_terminal`
or a direct grant. They do not affect temporal coverage. This exclusion
does not remove §2 grant evidence or prevent [linked context](#linked-endpoint-kinds).

Before resolving time, exclude cancelled events and done/cancelled tasks
unless `include_terminal` is true. Apply the same choice to completed or
cancelled occurrences **after** overlays. Exclusions are not terminal
occurrences. A retained terminal item is never actionable.

### Candidate selection

Maintain a derived current-item search projection in the ledger (§6).
For every item account for its owner key, owner revision, item ID,
current version, lifecycle and the evidence determining **one** class:

| Class | Safe treatment |
|---|---|
| Excluded by item state or kind | Apply the current archive/type rules and requested terminal policy. Keep terminal rows findable when requested. |
| Proven undated | No dated result for a task with no due anchor, including defer-only. Never confuse missing or untrustworthy evidence with a proven absence. |
| Stable time | Seek points and nonempty spans in the correct basis, as below. Recheck exact canonical placement for every hit. |
| Requires evaluation | Seek separately by admitted owner key, irrespective of stored date. Apply the placement and unplaced rules below. Never drop these rows as an optimization. |

**Stable time.** Use integer UTC seconds for exact instants/windows and
day ordinals for civil dates. Resolve the two view midnights independently.
For each basis use a bounded start seek in `[A,B)` plus a carry-in seek
for spans with `start < A < end`. Exclude an exclusive end at A and a
start at B. Preserve absent versus equal event ends, point due times,
one-day defaults and the equal-bound due-window **unplaced** rule.
Civil dates never shift through UTC. Recheck required view midnights for
matching civil spans. Defer is a state, not another entry.

The proposed carry-in index decomposes the discrete interior
`[start + 1, end)` into maximal aligned power-of-two blocks. Probe only
the block containing A at each level, by owner, basis, level and block
number. A span covering A contributes exactly once; points need no blocks.
Use checked arithmetic over the supported domain (at most 64 levels and
128 blocks per span); batch seeks. Never scan all earlier starts, assume
a maximum event length or generate a row per occupied day. A different
physical plan must demonstrate the same completeness and bounded visits.

An indexed negative is valid only while **all** facts needed to establish
time remain valid. For local times, windows, civil dates and defer facts,
partition by the exact set of required zone/release evidence. Keep a
bounded directory of nonempty evidence sets per owner and lifecycle
partition; validate each distinct pin against [timezone compatibility](timezone-compatibility.md)
at assembly and retain the evidence needed to guard the result at release.
Only use derived bounds under matching evidence. On
unavailable or changed evidence, route that partition to canonical
evaluation, not a stale range seek. Never reject the whole request for
an item's unknown zone; [query errors](#failure-and-denial-precedence)
apply to the requested view itself.
If a safe indexed negative cannot be maintained, classify for evaluation.

**Requires evaluation.** Start conservatively with every current recurring
series, active follow-source task, uncertain/invalid time and any item
whose completeness depends on evidence not covered above. A stale due
date outside the month cannot suppress an unplaced task. Check source
access before binding evidence; preserve the generic unavailable result
without exposing a protected prerequisite. No repair on read.

For a series use both expansion paths below. Do not prune by seed,
last regular start or stored end alone. This design does not promise
history-independent cost for accumulated series or follow-source tasks.
Pruning those later requires a separate completeness proof.

### Exact placement

Recheck each candidate against the actual query. Use the canonical
[time and anchor projections](independent-activity-read-contracts.md#2-closed-projection-and-temporal-mapping)
and [recurrence rules](recurrence.md), never the browser clock or zone.
Let `[A,B)` be the resolved query instants and `[a,b)` the requested dates.

| Effective fact | Inclusion and placement |
|---|---|
| Timed event or task due window `[s,e)`, `s < e` | Include once iff `s < B && e > A`. An exclusive end at midnight does not occupy that next date. Local windows also use their resolved instants. |
| Point due time, timed event without end or with equal bounds | Include iff `A <= s < B`. Distinguish an absent end from explicit zero duration. |
| Equal-bound UTC task due window | Unplaced, not a point or an empty result. |
| All-day event or date-only task | Intersect its civil span with `[a,b)` without shifting dates via UTC. Use the exclusive event end date or one day when absent. Preserve authored dates and zones. |
| Proven absence of a task due anchor, including defer-only | Neither dated nor unplaced. Deferral never generates a row. |

For a matching civil span resolve its expressed start and exclusive end
at their actual view midnights, including an implicit next day. If either
is ambiguous or missing, the root is unplaced. Never invent a sort
instant. Validate original dates in their authored basis; a skipped
original date in the view zone does not invalidate a move to a placeable
span.

### Effective occurrence bounds

Use the canonical virtual occurrence detail, not a duration inferred by the
client. For an inherited end, subtract the item's seed start from its seed
end and add that difference to the occurrence start **in the series basis**:
calendar days for `local_date`, wall-clock arithmetic before resolution for
`local_instant`, elapsed seconds for `instant_utc`. Use the original start for
the unmodified interval and the expressed start after a move for the effective
one. No seed end means none to inherit. An explicit `end_scheduled_fact`
replaces the effective end absolutely; explicit null clears it. Apply the
one-day or point rule to absent ends, without fabricating an authored end.
Keep original and effective bounds distinct. Resolve with the authored pins
and canonical gap/fold rules, never by carrying a UTC offset across a move.

### Bounded selection of recurring overlaps

Use two candidate sources per authorized current series, under one budget:

1. **Regular starts.** Seek by segment and active rule into a conservative
   window of original starts. For UTC use `[A − d, B)`, where `d` is the
   inherited duration (zero for a point). For a civil query `[a,b)` and
   span of `n` days use `[a − (n − 1) days, b)`. For local instants use
   `[A + minOffset − d, B + maxOffset)` as wall-clock labels, with wall
   duration `d` and proven lower/upper offsets covering **all** possible
   ends/starts under the pinned zone, not just the two boundary offsets.
   These bounds include earlier starts that can still be active. Apply the
   exact placement predicate after resolution. A recurring task uses its
   due point or date, not its defer time.
2. **Exceptions.** Independently select the bounded active additions,
   exclusions and overrides for the revision, including original selectors
   outside that window. In particular inspect distant moves and end-only
   extensions. Use the [selector-local proof](recurrence.md#7-mutation-revision-lineage-and-occurrence-lifecycle)
   at each exceptional original as needed, not an expansion spanning the
   distance to it. Merge rule and addition sources before deriving keys,
   apply exclusions, moves, patches and lifecycle in canonical order, and
   test the effective bounds. A moved-out original cannot survive in the
   regular stream. Emit each surviving occurrence once by canonical identity.

For both sources, [rule-local rank](recurrence.md#6-expansion-semantics)
must be exact. Seek using calendar-period arithmetic: count valid selectors
after position, segment and rule bounds using interval arithmetic or
repeating Gregorian cycles plus partial periods. Subtract qualifying slots
in bounded gap intervals from the pinned zone. A fold counts once. Apply
`COUNT` before exclusions, overrides or cross-source collapse. Never scan
from inception, count only the query window or infer exhaustion from a page.

Charge the seek, prefix proof, exception selection and expansion together.
If the required regular window exceeds the canonical 3,660-day limit in
its basis, the exception set exceeds the work bound or completeness cannot
be proven within budget, fail the query with `capacity_exceeded`. Do not
truncate, reset the budget by splitting ranges, or present a resource
failure as unknown time. The existing start-based expansion API is unchanged.

### Root and occurrence facts

Both streams carry the current authorized `item_id`, `item_type`,
`current_version`, `status=active`, root `detail_status`, `title` and
[sections](#launch-context). Event detail is `scheduled` or `cancelled`;
task detail is `open`, `done` or `cancelled`. Use the effective title on
an occurrence and the current root title otherwise. An entry has one
`placement`:

- `anchor_role` is `event_start` or `task_due`. `original` and `expressed`
  each contain `primary` and `end` anchors before and after exception
  handling, identical for singletons. An absent event end is null;
  an explicit equal end stays present. A task's `end` is null; due windows
  carry both bounds in `primary` and are not recurring selectors.
- `all_day` denotes a date basis. `sort_at_utc`, `view_local_date` and
  `view_local_time` describe the **unclipped** effective start (midnight
  for dates). `end_at_utc` and `view_end_local` describe the unclipped
  effective end, including window and implicit civil ends, or null for a
  point without end. Only `occupied_start_date` and
  `occupied_end_date_exclusive` clip the occupied dates to the query.
  A point occupies its containing date. One multi-day occurrence is one
  entry, not one row per day.
- `occurrence` is null for a singleton. Otherwise preserve
  [canonical occurrence identity](recurrence.md#5-identity-and-occurrence-keys):
  `recurrence_set_id`, original `occurrence_key`, revision-bound
  `occurrence_id`, `recurrence_revision_id`, `source_item_version`,
  `lifecycle` and occurrence `actionable`. An active occurrence is
  actionable; a cancelled one or completed task occurrence is not.
  A move retaining the selector keeps the key, not the revision-bound
  ID. Revalidate the exact target and current revision before reuse.
  Never retarget by title, date or time.
- `defer` is null for events. For tasks report `state` and `until_utc`:
  absent → `not_deferred` and null; later than the fixed evaluation
  instant → `deferred`; equal or earlier → `defer_elapsed`. Include
  the resolved instant when present. Placement `actionable` is true
  only for a scheduled/open root with no future defer and an actionable
  occurrence if present; those conditions together suffice. Do not
  rewrite occurrence lifecycle or grant edit authority.

### Unplaced cores and coverage

If a required item time is unavailable under the
[independent time rules](independent-activity-reads.md#42-closed-temporal-availability-union),
suppress **all** dated entries for that root, including otherwise placeable
occurrences. Emit one `unplaced_items` core with the recurrence header
or null (`recurrence`), `time.availability=unavailable` and
`time.reason_code=temporal_facts_unavailable`. No placement, guessed
occurrence, stale due time, defer, actionability, overdue inference,
range-membership claim or protected reason. A required upstream source
can affect this state; an inaccessible downstream follower cannot.
Work exhaustion is a request failure, not unavailable time.

`coverage` is `incomplete` iff the full result contains any unplaced root,
even when the current page has none. Otherwise it is `complete`.
Neither `has_more` nor optional section availability determines temporal
coverage. An exhausted incomplete result cannot establish an empty calendar.

### Stream order and resume

In ascending order, compare the following tuples lexicographically
(strings by Unicode code point). Resolve ties by the entire tuple:

1. `resolved` (`entries`): `view_local_date`, `"0"` for all-day or
   `"1"` for timed, `sort_at_utc`, `anchor_role` (event start before
   task due), `item_id`, then the canonical `occurrence_key` or `""`
   for a singleton. Never sort by the clipped date.
2. `unplaced` (`unplaced_items`): `item_id` alone.

No duplicate singleton, selector within a root or unplaced ID. Use the
final emitted core's stream and complete tuple, not a summary, offset or
truncated key. Resume strictly after that key, crossing into unplaced at
most once. A missing position or a continuation past the final position
invalidates the chain. Compare different page sizes as independent
queries at equivalent snapshots.

## 4. Snapshot consistency and current disclosure

These checks apply only to the calendar. They do not relax the independent
read or people APIs' own freshness or disclosure requirements.

### One assembly per request

Use [one private read-only connection](application-calendar-storage.md#request-lifetime)
and two independent transactions. In the first, admit and evaluate §§2–3
and requested context once. Read the **entire bounded logical result** from
one snapshot, before splitting pages. Freeze the evaluation instant on page
one for time-dependent facts (for example defer state); it is not permission
time or a historical database selector. Finish all statements and end the
transaction before packing. Buffer privately; do not hold a transaction
between requests or persist a response cache.

### Launch context

Every core, including an unplaced item, has exactly three `sections` keys:
`primary_location`, `people`, `linked_items`. Process parent items in first
appearance order across both full streams. Within each, evaluate requested
sections in the order above, not request order. Compute once per distinct
parent ID and current version before paging. Repeat identically for all
occurrences and pages. These are item facts, not occurrence overrides.

Each section has `scope=authorized_only` and one `availability`:

| State | Other fields |
|---|---|
| `not_requested` | None. The key was omitted from `include`. |
| `available` | `coverage=complete` and `value` for the entire authorized set. |
| `unavailable` | `coverage=incomplete`, `reason_code=context_unavailable`, no value. |

Filter before counting or measuring. A withheld fact supplies no hint, count
or resource signal. Optional failure can never disguise loss of authority,
a broken core or failure of a mandatory check. Section coverage and temporal
coverage are independent.

- **Primary location:** use the canonical current primary under the
  [location projection](../contracts/trusted-web-read-projection.v1.json).
  Prove disclosure of both item-location edge and location, including
  applicable inline authorship evidence. Return the authorized singleton
  (`location_id`, `item_location_id`, `role`, `label`, `kind`, `address_text`
  as applicable) or null for no disclosable primary. No secondary lookup.
- **People:** `value.projection` is the complete [managed role projection](../contracts/schemas/people/types.schema.json)
  for this parent ID, version and type under [people D-02](people-and-responsibility.md).
  Order by role then subject ID. Require unique role IDs, one association
  per subject for the managed role, and exactly the referenced subjects
  ordered by ID. Authorize labels separately. A withheld label does not
  remove the association. `value.responsibility_state` is null for an event;
  a task is `assigned` with any active assignee, `unassigned` only with
  proven zero. Unavailable is not unassigned. Neither owner nor recipient
  substitutes for an assignee.
- **Linked items:** return the complete incident set under §5.

Reject `policies`, `work`, `attempts`, `actions` and any other unsupported
include as `invalid_request`. No placeholders for these. Core status,
actionability and defer facts do not authorize a write.

### Targeted release check

In the second transaction re-admit at fresh permission time. Before releasing
**any** page (even an empty or terminal one), verify:

- The same selection, ledger/file, incarnation, ready layout, mode, realm,
  recovery and access epochs, account/subject/binding and live memberships.
  Recheck applicable grants, owner revisions, operations and the earliest
  relevant transition, including group, directory and clock-only changes.
- A bounded, private record of the dependencies of the **whole result**,
  including its digest, coverage and available context, not only the packed
  rows. Check current readability of roots, authorized time prerequisites
  and linked endpoints; check disclosure of each edge itself (identity,
  direction, kind, status and bare metadata), projected locations, managed
  roles and independently visible labels. Preserve D-02's source and
  directory checks. Confirm applicable timezone evidence and conditions for
  protected derived facts. Also guard [indexed misses](application-calendar-storage.md#release-plan)
  even on an empty page. Losing a pin that justified a negative withholds
  the page. That request-only evidence is not a family dependency.
  An inaccessible source supplies only the existing
  generic state, never a protected identifier or a reason in the proof.
- Use exact authorized lookups, not range discovery, expansion, placement
  or a second search for neighbors. Compare the authority and disclosure
  facts, not every item version. A title or time edit after assembly may
  leave the buffered view valid. If a changed version prevents proving that
  a buffered fact may still be released, reject it. A relationship becoming
  opaque blocks release even when both endpoint permissions are unchanged.
  Never let a change to an undisclosed label or hidden edge alone invalidate
  a redacted view.

The final authority check governs release, not perpetual validity of a
display. Preserve final selection, original expiry and proof-store checks
after waits, denial precedence, generic errors and no partial page.
Changed valid evidence invalidates (`access_changed`); unavailable admission
evidence fails closed. Never serve a prior buffer on failure. Every later
write independently checks current authority, target and applicable
version preconditions in its own transaction.

### Result-scoped continuation

Bind the original query (including page size and includes), identity,
evaluation instant, authorized result hash, resume position and private
authority, disclosure and temporal dependencies. Use a
[non-renewable cursor](#query-identity-and-continuation-proof): at most
900 seconds and never past the
earliest relevant authorization transition. No hidden or inventory facts
in public tokens, hashes, errors or counts. No private proof for an unrelated
title, rejected candidate or invisible neighbor.

On continuation, validate the original binding and live authority. Assemble
once from a new snapshot at the original evaluation instant. Compare the
**full** ordered dated and unplaced streams, versions, coverage, requested
sections (including availability), link union and required private evidence
against the original before continuing from the exact last key. Apply the
same fresh release check. A new overlap, moved-out occurrence, newly
unplaced item or changed included assignment anywhere in the result requires
discarding the chain and restarting, even when the previous page is identical.
Do not merge snapshots, refresh the deadline or retry via weaker reads.

No calendar-wide or owner-wide generation. An unrelated old rename or
out-of-range insertion **by itself** cannot interrupt paging. An off-range
item that supplies a returned summary or is a necessary source is not
unrelated. Independent fences still win: [creating an owner](mandatory-item-ownership.md#2-one-commit-and-one-replay-identity)
can advance the existing access epoch even for an off-range creation; then
the prior chain must restart. Do not waive that epoch or expose its cause.

## 5. Find authorized neighbors, not every possible pair

### Edge scope and disclosure

When requested and available, provide flat, directed `part_of` and
`depends_on` edges incident to the page's roots, with a page-local map
of the authorized endpoints
(ID, version, type, title and lifecycle). Include incoming and outgoing edges
once per canonical relation identity per page. Repeated context on another
page must agree. Non-root endpoints are context only: never count or place
them as range results. Do not walk beyond the first hop or issue nested cursors.
For example, a preparation task due yesterday can still be named beside
today's class without being moved to today.

Use the [stored direction](ontology.md#45-coordination_item_relations) and
the independent [relation projection](../contracts/trusted-web-read-projection.v1.json).
In **either** incident direction include a row in the authorized set if and
only if both checks pass:

1. **Disclose the relation.** The affirmative mapping for a bare edge covers
   an active stored `part_of` or `depends_on` row with SQL NULL or exactly
   `{}` as stored metadata and no separate restriction on the relation itself.
   This rule supplies `disclose relation` for the projection's relation ID,
   source and target IDs, type and status only. Omit opaque, separately
   protected or unmapped rows; never strip metadata to qualify.
2. **Read the endpoints.** Require independent current item-read authority
   for both endpoints and permission for every returned field. Different
   owners are allowed. Reading both items cannot substitute for check 1.

A [temporal binding](ontology.md#46-relative_temporal_bindings-and-revisions)
referencing the row does not itself protect or authorize the edge. Return the
same qualifying bare edge whether binding detail is disclosable or not.
Do not consult binding detail to decide edge visibility or reveal that a
binding exists. Section 3 still governs proof of the task's own time.

`linked_items.value.relation_ids` is the sorted unique complete authorized
set for this root. `link_map.relations` is exactly the union for available
roots on this page (`relation_id`, `source_item_id`, `target_item_id`,
`relation_type`, `relation_status`). `link_map.endpoints` contains exactly
both ends, including participating roots. Sort each array by its own ID,
once per ID, in code-point order. Return both arrays even when empty.
An edge supplied by another root never completes an unavailable section.

### Neighbor lookups

Let R be the distinct result item IDs across **both full streams**, K the
admitted owner keys and G the grant-only IDs from §2. For requested links:

1. For each eligible bare relation maintain two directed lookup entries:
   one keyed by source ID and the target's current owner key, the other by
   target ID and the source's current owner key. Include stored direction,
   opposite ID, owner revision and relation ID; do not copy titles, roles,
   membership lists or binding details. Both owners are required. A
   detected missing owner is not a private neighbor or an empty result.
   Only active, affirmatively disclosable `part_of` and
   `depends_on` rows with SQL NULL or **exactly** `{}` metadata qualify.
   No trimming, metadata stripping or inference from a binding.
2. Batch exact R × K owner prefixes. Both directions are required;
   read them together within that authorized prefix, preserving the
   stored side of every match. For G **only**,
   use exact endpoint pairs R × G and G × R through the existing
   [bare index](STORAGE_ATOMICITY_SPEC.md#calendar-relationship-index-spine-111).
   No hidden or opaque row may be visited to decide whether an eligible
   neighbor exists. No join on all incident rows followed by permission
   filtering, even with a limit. If a new restriction cannot be honored
   before probing, that lookup plan is not admissible.
3. Deduplicate by canonical relation ID. Recheck relation disclosure,
   both current endpoint permissions and returned fields before reading
   summaries. Fetch only participating endpoints in batches, including
   authorized out-of-range ones. Preserve stored direction, membership
   for each root, standalone section size before page deduplication and
   the complete page-local map. Never follow a second edge or add a
   context-only endpoint to the calendar.

The assembly seek bound is `|R| × (|K| + 2 × |G|)` plus qualifying row
and summary work, not a function of unrelated owned items. For 30 roots,
one group and the operator's personal key, no grant-only items: at most
60 seeks whether there are 0 or 970 earlier owned events. This is a
design bound, **not** a measured VM count. Grant-only catalogs can still
have a pair term; bound both key sets and the product **before** building
tuples. With r roots, k keys and g grant-only items, assembly pays at
least r distinct owner, k identity/membership and g grant proofs.
Thus `r+k+g ≤ 100` and `r(k+2g) ≤ 2r(100−r) ≤ 5,000` tuples.
This does not bound matches, bytes or work per seek. Never
silently omit G if it is expensive.

Protect the fresh release checks on disclosed dependencies. Admit work
from authorized probe counts before executing, then bound authorized
matches, deduplication and endpoint work. Keep actual VM metering.
Empty-index shortcuts must not buy extra availability. Validate
headroom and enforcement against supported SQLite plans
before activation, including near exhaustion. Hidden-only and empty
variants must agree on facts, availability, capacity, cursor acceptance
and public evidence, not merely the final relation list.

### Linked endpoint kinds

When `linked_items` is requested, a project or collection can appear
**only as one-hop context**: its ID on a disclosed edge incident to
a result root and its summary in `link_map.endpoints`.
Apply the [two independent tests](#edge-scope-and-disclosure)
in either direction: disclose the bare relation and independently
authorize both items and every returned field. A readable container does
not reveal its children. No stub, count or reason for a withheld edge.

Each endpoint has exactly `item_id`, `current_version`, `item_type`,
`title`, `status` and `detail_status` from the current canonical item,
never an occurrence overlay. IDs contain 1–256 characters, `current_version`
is a positive decimal string and titles contain 1–4,096 characters.
Shell `status` is `active` or `archived`; an archived endpoint
remains eligible on a still-active authorized edge. Root eligibility and
`include_terminal` do not filter context.

| `item_type` | Required `detail_status` |
|---|---|
| `event` | `scheduled` or `cancelled` |
| `task` | `open`, `done` or `cancelled` |
| `project`, `collection` | JSON `null` (no type-specific detail) |

Null is not a fallback for missing, hidden or unrecognized data. On
an admitted hit, an unknown kind, missing required canonical evidence
or inconsistent type/detail facts fail closed as `admission_unavailable`
under [v2 denial precedence](#failure-and-denial-precedence). Do not silently drop such a hit.

Keep complete incident sets per available root and return only their
page-local union, with each relation and endpoint once per page. Recheck
summary disclosure and edges under §4 even across page splits. Never
expand a container, infer a hierarchy, return inverse `contains` rows or
inherit time, responsibility, ownership, permissions or routing. This
adds no container filters, actions, authoring or lifecycle operations.

## 6. Write and recovery boundary

The [storage and indexing design](application-calendar-storage.md) specifies
the proposed physical layout, write coverage, query plans, reservation
model and migration checks. These are derived indexes and readiness
metadata under [Spine storage rules](STORAGE_ATOMICITY_SPEC.md), not a new domain model.
Plan a coordinated migration after the schema-25 baseline; no number is
reserved here. Retain the canonical bare index. Require:

- A [Spine-managed operational schema](STORAGE_ATOMICITY_SPEC.md#managed-operational-schema-spine-112-successor-only)
  and [bounded pre-open admission](application-calendar-storage.md#before-opening-a-managed-ledger).
  Count the complete persistent catalog, engine metadata, statistics
  and writer guards. This replaces tolerance of arbitrary non-colliding
  additions only on the proposed successor, not on predecessors.

- [Mandatory item ownership](mandatory-item-ownership.md) on every
  creation path. Resolve all previously unowned items by an approved
  [offline mapping](application-calendar-storage.md#5-ownership-cutover)
  before indexing, in the same migration transaction. Missing or
  ambiguous mappings block cutover; no inferred ownership or partial
  publication. Never assign owners on a read.
- One current classification per item, bounded span postings,
  reference-counted zone evidence sets and
  exactly two adjacency entries per qualifying relation. No per-reader
  duplication, recurrence materialization or wall-clock maintenance job.
- Synchronous maintenance in the canonical write transaction across CLI,
  web, worker and administrative paths. Rollback restores both truth and
  indexes; failed writes and receipt replay do not alter them.
  Relation creation, status, endpoint or metadata changes replace only
  affected entries. New owners and same-transaction links commit with the
  item. No transfer or removal operation is introduced; any future
  owner change must re-key the old and new partitions. Membership or grant
  changes do not fan out to items. Require durable writer participation
  across connections. The group-key-only read filter failed at unchanged
  rights. Keep [individual edits incremental](application-calendar-storage.md#group-changes-and-preflight);
  require controlled maintenance for activation, deactivation, first
  group adoption and bulk roster changes. These can require replacing derived
  postings, not rewriting the canonical roster. Never publish partially,
  weaken rights or D-02, or move rejected-row work back onto readers.
- No exceptional first-ownership job, relationship-degree cutoff or
  deferred index repair. A group maintenance refusal leaves the whole
  change unapplied, not just the index half of a commit. Follow
  [writer safety and recovery](application-calendar-storage.md#writer-safety-and-recovery):
  reserve for resolution of a lost response. An unavailable replay
  cannot convert an uncertain prior outcome into a safe refusal.
  Online creation never needs to scan old links.
  Use the [combined-direction seek](../docs/design-notes/calendar-read-scalability.md#combined-direction-household-trial)
  and its own plan checks, not the older four-key coefficients.
  Follow the [two cost gates](application-calendar-storage.md#72-remaining-proof-gate).
- Backfill from canonical facts with writers stopped. Verify both
  directions for omissions and extras, incarnation initialization, supported
  query plans and schema manifests before marking ready. Test fresh and
  populated upgrade, interrupted rollback and predecessor restore with
  matching code. Rebuild only offline with old proof families invalidated.
  Remain withdrawn across failed attempts; re-admit the complete verified
  generation, never a mixture of repaired and stale indexes.
- No request-time rebuild, durable cache fill, repair or unrestricted
  fallback. Guard readiness, projection version and required index identity.
  Missing, drifted or inconsistent infrastructure fails closed as
  `admission_unavailable`, not empty success or optional degradation.
  A seek cannot detect an omitted posting by itself: atomic maintenance,
  verified backfill and explicit deep verification are required.

## 7. Charge work, not inventory

Apply [resource assurance](operational-resilience.md#resource-assurance).
The following ceilings remain binding. Structural limits govern the work
Spine requests; SQL, elapsed and busy guards contain execution. No new
right, configuration switch or limit change follows from a benchmark.

Apply the [shared read](../contracts/trusted-web-read-normalization.v1.json)
and [people](../contracts/people-and-responsibility.v1.json) ceilings
with one **successor-only** exception for access proofs. One request pays
for admission, assembly, release and serialization. Allocate both proof
allowances at the start; never reset counters, borrow between phases or
borrow between core and optional budgets. Protect the fresh check before
optional work.

| Meter | Charge |
|---|---|
| 1,000 candidate rows | Once per distinct authorized item admitted to assembly (none at release), including G, uncertain time and false positives, **before** exact filtering. Index rows visited still consume SQL. Do not fetch a catalog to count exclusions. |
| 100 access-proof rows in assembly **and** 100 in release | Count admission in its respective phase. Charge identity, each active membership, each consulted zone evidence set directory row, every contributing grant, each distinct canonical owner row consulted and other required support/people proofs. Reuse an identical fact within one transaction only. |
| 100 resolved resources | Union of distinct resources actually resolved across both transactions, including required support, people and authorized endpoint summaries. |
| SQL and elapsed time | Meter actual seeks, directory reads, transitions, proofs and optional work. Retain 75,000 core / 25,000 optional VM steps, 100,000 total, 5 seconds including at most 2 seconds busy wait. Reserve 12,500 optional steps for each transaction. |
| Recurrence | Apply the 3,660-day maximum separately to each required unsplit regular window in its own basis. Bound selected definition rows (segments, rules, additions, exclusions and overrides) at 1,000 cumulatively. Limit recurrence work to 100,000 units; charge each visited period or arithmetic rank block, examined selector, offset transition or gap/fold proof, and exception application, including repeats, rejected and merged candidates. No scan from inception. |
| Logical result | At most 1,000 resolved plus unplaced cores **together** before splitting. Count once per snapshot; rechecking them consumes computation, not a second result. The definition-row, work-unit and logical-result maxima are calendar limits, not measured throughput or changes to canonical expansion. |
| Context | At most 100 total role rows per item/version, including unmanaged rows. At most 1,000 authorized source rows per requested section. A root has at most 1,000 relation IDs; the page map at most 1,000 relations and 100 endpoints. |
| Bytes | Body at most 1 MiB. Canonical core objects without sections at most 2 MiB. Requested optional scope values across the request at most 1 MiB including recheck reservations. Full response at most 4 MiB including envelope, wrappers, map and actual token. |

Include cold connection setup, schema/statistics work and all grant and
membership probes in the [core budget](application-calendar-storage.md#72-remaining-proof-gate).
Admit independently of hidden occupancy. A cheaper open or fewer
rejected rows cannot buy more context or decide whether a page fits.
An incomplete mandatory lookup is a whole-request failure, not a way
to omit a grant-only item or downgrade a requested section.

**Calendar-specific split selected 2026-12-25.** Track both counters
and their sum (at most 200; **not** a pooled allowance). For example,
99 + 101 cannot pass. Prove the full range on each page request, not
just the page's items. Re-establish disclosure independently before
release, even if the proofs look identical. In either phase, mandatory
proof overflow withholds the entire page and issues no new cursor proof;
never drop a permission, endpoint or section to stay under the cap.
Keep independent bounds on lookup work, bytes and resolved resources.
This is unrelated to the 100-head provisioning check.

Before implementation explicitly version the exception in successor
read and [people agreements](people-and-responsibility.md#134-cursor-snapshot-and-resource-contract)
and their budget vectors. Current contracts still enforce 100 **total**;
do not combine those contracts with the split or change other operations.

For example, a UTC group case with one caller membership, 30 matching
owner rows and one non-self directory proof with no shared target
membership in each transaction costs `2 × (1 + 1 + 30 + 1) = 66` proof
rows, assuming no other support or zone evidence. One current target
membership establishing sharing raises this to 68; do not charge the
same caller membership twice within a phase. A future transition alone
is not another active membership. The link connects two already checked roots. Adding 970 unrelated
UTC point events under that group must not change this count on a new
request. This is not a bound for denser calendars or other proof shapes.

Bound every intermediate set before materializing it. Fetch at most
remaining room plus one for overflow detection.
Real mandatory overflow still yields `capacity_exceeded` with no page.
For a requested optional scope, first test the independent optional work
reservations for **both** phases under the [storage rules](application-calendar-storage.md#71-statement-reservations).
Once evaluation requires a proof, that proof is mandatory from its
first lookup, not just on retaining the section. Do not use proof room
as a reason to skip a lookup or choose optional unavailability. A required
non-self directory proof (even redacted) or authorized endpoint owner at
row 101 fails the request in either phase. Do not refund charges on a
later optional refusal. Insufficient optional SQL reservation at the
preflight refuses the scope before starting that work. Standalone byte
admission, by contrast, comes **after** the required authority and
disclosure checks for a scope passing the work and source-row gates.
Even conclusive byte lower bounds do not short-circuit those checks.
Count bytes with bounded storage (saturate at 65,537; never buffer
oversized values). Do not fetch label text for a withheld label.
Never downgrade a retained scope at release.

For example, 65 authorized assignee IDs each of 256 four-byte scalars
already need 66,560 bytes. With both reservations and source rows fitting
but 100 proofs spent, the first required new label proof still yields
`capacity_exceeded`, just as for one short ID. With enough proofs and
other limits met, the oversized scope instead yields `context_unavailable`.
Optional exhaustion during assembly yields complete sets or generic
`context_unavailable`, never an invented empty set. Failure to complete
a required release check withholds the page; do not strip a field or
downgrade a section. Hard limits and fresh denial take precedence.
No section decision may depend on page size.

### Page packing

Charge canonical section object bytes including wrappers. Measure a single
root's link section with **its own** complete map before sharing. An optional
computation exceeding its allowance, 1,000 authorized source rows per section
or 64 KiB standalone yields generic unavailable for that scope. Opaque or
unauthorized links cannot exhaust an optional budget. A mandatory discovery,
proof or hard request failure yields no page.

For each page, sum emitted section object sizes by name, including repeated
memberships and status wrappers. Add the page's deduplicated map once to
`linked_items`. Enforce 64 KiB per name and 1 MiB combined. Count the
actual complete response bytes separately. These sizing checks do not
perform further source reads. Among all consecutive prefixes up to the
row limit, return the longest fitting **all** ceilings using the actual
token when nonfinal, null when final. A longer final page can fit after a
shorter prefix overflows. Do not skip, truncate, downgrade or force a
nonfinal empty page. If no nonempty prefix fits with rows pending, fail
`capacity_exceeded`.

A token exceeding the [codec limit](#query-identity-and-continuation-proof)
disqualifies that prefix, not every longer one. Packing never changes the
full-result coverage flag or which sections were available.

### Unresolved cost and privacy checks

The [storage proof gate](application-calendar-storage.md#72-remaining-proof-gate)
separates [design feasibility](../docs/design-notes/calendar-read-scalability.md#ratification-readiness)
from **still required** packaged qualification. Use the same admission
profile across equivalent requests. Conservative refusal may cost
availability outside the success tests, never a partial permission
set or a less thorough release check. At fixed visible facts and authority:

1. Private or opaque rows must not change admission through connection,
   statistics or statement setup costs.
2. Undisclosed grant history must not change admission through scan cutoffs
   or proof charges, including when the next permission deadline is identical.
3. Keep the complete D-02 evidence fixed when comparing hidden occupancy.
   Additional future ties on an existing pair must not break paging.
   A changed directory transition set, even under the same earlier aggregate
   deadline, is not that control: preserve the existing invalidation fences.
4. Bound drivers and protect setup, release and unwind headroom before
   spending. Measure and interrupt actual work; test cancellation, refusal
   and cleanup. An overrun is not compliant just because no data escaped.
   Require independent writer and recovery guarantees before depending
   on an eligibility miss.

Test both initial requests and continuations. Neither a fast typical plan
nor a generic error makes a distinguishable boundary acceptable.

## 8. Contract transition and release evidence

This is **not** a transparent SQL substitution. V1 explicitly requires
catalog-first admission, pair reservation and an overflow for 101 readable
items with one match. See [the v1 examples](application-calendar-view.md#placement-and-bounded-work),
[registry](../contracts/application-calendar.v1.json),
[cursor rules](../contracts/application-calendar-cursor.v1.json),
[budget vectors](../tests/fixtures/application_calendar/budgets/vectors.json) and
[catalog regression](../tests/test_application_calendar_read.py).

### One replacement, not two supported implementations

Retire the calendar v1 discovery and range pair together when v2 is
activated. No dual registration, redirect, cursor conversion or automatic
retry against agenda, independent reads or the old catalog path. This
decision concerns only the application calendar. Independent reads v2
and existing protected owner envelopes are unchanged. Separately, the
[ownership prerequisite](mandatory-item-ownership.md) requires successor
authoring contracts for writers that can currently omit ownership. Do
not mistake a calendar API upgrade for permission to keep those writers.

The local Kinflow web checkout inspected on 2026-12-20 (HEAD `35aebd0`)
uses independent agenda, schedule and occurrence reads for its v2
preview. That name does **not** mean it uses application calendar v2.
No application calendar v1 dependency was found there. This is not a
claim about all deployments. If a previously unknown v1 dependency
surfaces, stop the cutover for a migration decision; do not add a shim.

### Successor wire boundary

The logical route is `calendar.range`. Limit discovery, include and
section schemas to the [three launch keys](#launch-context). Widen the [endpoint value
domain](#linked-endpoint-kinds) in the successor link map, not in root
schemas or the v1 artifacts. Replace inventory proofs with §4's scoped checks.
Version the entire calendar family together. The following identifiers
specify the next machine package; none are currently advertised:

| Purpose | Successor identity |
|---|---|
| Outer request, success and error envelopes; query hash tag | `spine.application-calendar-api.v2` |
| Discovery result and registry | `spine.application-calendar-registry.v2` |
| Range result | `spine.application-calendar-range.v2` |
| Snapshot hash tag | `spine.application-calendar-snapshot.v2` |
| Cursor payload and MAC domain | `spine.application-calendar-cursor.v2`, prefix `cal2` |

Successor transport: `GET /api/application/calendar/v2/capabilities` and
`POST /api/application/calendar/v2/range`. Version within the calendar
namespace: the [independent read registry](independent-activity-read-contracts.md#1-transport-and-exact-registration)
already owns the closed `/api/v2/` route set. Do not widen that set.
### Admission and discovery

Use the [trusted web](trusted-multi-operator-web-api.md) selected-identity
adapter and [permissions](permissions.md). `self_selected` describes honest
identification, not authentication. A new adapter must establish equivalent
admission independently. Both operations are read-only: no ledger write,
receipt, durable cache, reconciliation or external call.

- Require the exact configured Host, one valid `X-Spine-Account-ID` and
  `X-Spine-Selection-ID` each. Reject foreign Origin. POST requires the
  configured Origin and `Content-Type: application/json`. GET has no body.
  No query string, forwarded identity, other `X-Spine-*` headers, command ID,
  body actor, owner override, item selector, client clock, trusted-local
  fallback, implicit methods, aliases or redirects.
- Always return `Cache-Control: no-store`. Success is HTTP 200 with exactly
  `contract_version` (API tag), `ok=true`, `identity_basis=self_selected`,
  `account_id`, `subject_id`, exact `selection_id`, `account_revision`,
  opaque `subject_revision`, `account_subject_binding_revision`,
  `access_epoch`, `result_contract` (registry or range tag) and `result`.
  Use the shared [identity encoding](../contracts/trusted-web-read-cursor.v2.json).
  Recheck identity at admission and release.
- Discovery performs no graph lookup. Its `result` is identical for all
  admitted identities: only `route=calendar.range`, range `method` and
  `path`, `result_contract` (range), `cursor_contract`, `optional_guards`
  ([`expected_access_epoch`]), `sections` ([`linked_items`, `people`,
  `primary_location`] in that order), `max_civil_days="31"`,
  `limit_default="50"` and `limit_max="100"`. Never advertise a partial
  capability or serve the registry source file as the result.

Use UTF-8 JSON, reject duplicate keys, invalid Unicode and noncanonical
scalar encodings. Validate Draft 2020-12 with **local** references and the
mandatory Gregorian `date`, `date-time` and `spine-local-date-time`
assertions. Reject control characters in IDs and trailing line breaks in
pattern-constrained tokens, including shared types. Dates are exactly
`YYYY-MM-DD`, UTC instants exactly second precision with `Z`. Decimal
strings have no sign, leading zero or whitespace (zero only where allowed).
No Unicode normalization. Hash preimages and workload byte measurements use
`spine.canonical-json.v1`. Registry numeric ceilings and test parameters
are metadata, not wire numbers.

### Query identity and continuation proof

- `query_hash` = lowercase SHA-256 of canonical
  `{contract_version,route,request,expected_access_epoch}` using the API tag,
  literal `calendar.range`, normalized inner query and null only in this
  preimage for an absent guard.
- `source_snapshot_hash` uses the same algorithm over exactly
  `{contract_version,route,query_hash,evaluated_at_utc,coverage,entries,unplaced_items,link_map}`
  with `spine.application-calendar-snapshot.v2`, the full ordered streams
  **before** splitting and their sorted deduplicated union map. Hash
  incrementally if needed. No pagination fields, authority proofs, hidden
  follower, protected source, or out-of-range inventory. A different page
  size changes the query hash, not the underlying facts at equal snapshots.

Send the original request with `request.cursor` set to `next_cursor`;
equivalent normalized inputs are allowed. A continuation is authenticated,
not encrypted. Treat it as opaque on the client. Never include private
proofs, protected identifiers or hashes of inaccessible facts.

The closed payload contains the cursor `contract_version`, `route`
(`calendar.range`), `ledger_id`, `realm_id`, `recovery_epoch`, the seven
identity, selection, revision and epoch fields from `account_id` through
`access_epoch` above, both hashes, `evaluated_at_utc`,
`authorization_evaluated_at_utc`, `issued_at_utc`, `expires_at_utc`,
`authorization_valid_until_utc`, `stream` and [`last_key`](#stream-order-and-resume).

- Encode `cal2.<payload>.<mac>` in ASCII, maximum 8,192 bytes. Both parts
  use canonical unpadded base64url. Authenticate the ASCII cursor domain
  above, one NUL byte and exact canonical UTF-8 payload bytes together
  with HMAC-SHA256. Require a 32-byte MAC; compare in constant time before
  interpreting payload. Reject noncanonical bytes. Use a service-owned
  random key of at least 32 bytes, never a fixture or client key.
  Rotation invalidates old signatures.
- Both server evaluations must be at or before issue. Require
  `issued_at_utc <= now < expires_at_utc <= issued_at_utc + 900 seconds`
  and `now` strictly before `authorization_valid_until_utc`. That deadline
  is the earliest relevant activation or expiry after the original
  permission check, including gained visibility; null only if none is
  known. Recheck after waits and at release. Never renew.
- Key the [private proof](#result-scoped-continuation) by lowercase hex
  SHA-256 of the canonical payload omitting **only** `stream` and
  `last_key`. Keep every other field fixed. Share the service-wide volatile
  independent-read allowance of 128 families and 8 MiB serialized in total
  (deployments can lower both). No new family on a terminal page. Prune
  at the earlier deadline. Never evict live families for space, overwrite
  conflicting proofs, reuse predecessor families or proceed on hashes alone.

### Failure and denial precedence

Return only the API `contract_version`, `ok=false`, server-generated
`correlation_id`, valid `selection_id` echo or null, and `error` with
`code` below and `message="Read unavailable."`. No result, existence
signal, internal reason or per-item diagnostic.

| Code | HTTP | Condition |
|---|---|---|
| `invalid_request` | 400 | Malformed selection headers, shape, tag, query bounds, token, signature, route binding, timestamp order or normalized query mismatch. Host/Origin violations use 403 and oversized bodies 413. |
| `identity_unavailable` | 403 | No admitted identity. |
| `operation_unavailable` | 404 | Unknown or unavailable operation. |
| `access_changed` | 409 | Different admitted selection, stale live guard, changed authority or disclosure, authenticated token outside validity, missing/conflicting private proof, changed continuation result or invalidated resume position. |
| `domain_failure` | 422 | Unsatisfied query-domain requirement, e.g. unavailable requested timezone release, not an individual unknown time. |
| `capacity_exceeded` | 503 | Hard resource failure, no proof capacity or no fitting prefix. |
| `admission_unavailable` | 503 | Required admission, readiness, integrity or disclosure evidence cannot be established. |

After transport checks, recheck selection first. A v1 tag or `cal1` token
is invalid on the successor route. Validate continuation query binding
**before** testing the guard against the live epoch. Adding, removing
or changing the bound guard is `invalid_request`. A supplied valid guard
unequal to the live epoch at admission or release is `access_changed`,
including on page one. Fresh denial always beats stale success. Reject
mixed versions. Clients validate contract, selection and query generation;
discard failed chains, reject late responses and clear views and tokens
on a selection switch. Never splice in a fresh query. Unknown capabilities,
invalid responses and failed pages do not establish an empty calendar.

At release, first establish a safe ready snapshot and fresh selected
identity (unavailable infrastructure: `admission_unavailable`; no admitted
identity: `identity_unavailable`). Compare the admitted identity, selection,
ledger, posture, epochs, any supplied guard and known validity fences
**before** expanding memberships or grants. Stop at an established denial.
A changed epoch already observed wins (`access_changed`) even if reading
the new rights would need 101 proofs. If a hard limit prevents establishing
the change, or the epoch matches but required proof 101 is reached first,
return `capacity_exceeded`. Do not perform extra work to look for a more
specific denial. Always reserve safe unwind and withhold the entire page.

### Household acceptance target

First release (scope selected 2026-12-24): one managed SQLite WAL build
with participating writers. This is a **success test**, not a family
mode, a permission rule or a new maximum. Use the same admission and
disclosure rules outside the fixture. No success guarantee for every
combination of independent maxima or larger sharing networks. Revisit
when normal months regularly fail, rosters grow or bulk edits become routine.

Use the [synthetic household](../docs/design-notes/calendar-read-scalability.md#a-household-month-to-pass):
four people with overlapping household, extended-family and team access.
Six weekly series × four dates plus ten one-offs and ten due tasks give
44 dated entries from 26 roots. A tournament adds two games and two tasks:
48 from 30. Include one carry-in, assigned, unassigned and deferred tasks,
an individually shared event, a location and authorized one-hop project
and collection context. Add 0, 1,200 and 2,400 disjoint readable records in the same
partitions (five and ten years at 20/month). Compare to canonical truth
for the caller, second adult and team-only member, not the union of rights.

Require full requested context and correct coverage for both months,
including on continuations. Test day/week/month, limits 1/10/50/100,
both overlapping grants but one entry for the shared event, isolated
private links and equal-transition future starts. Keep authorized counts,
candidate and probe counts stable under added proven misses. Do not
prune a relevant old series, grant, source or unresolved item by age.
Retain the separate 40-root regression and §7 limits. Outside the
success tests genuine excess follows normal failure precedence, never
a smaller permission set, hidden-data-dependent refusal or partial page.

**Dense month engineering check (not a general capacity promise).**
At ten years extend the tournament fixture to 80 distinct roots with
25 additional one-offs and 25 due tasks. For the selected adult require
all 98 entries and complete people, primary location and one-hop links
at limit 24, including continuations. Compare private/opaque neighbors
and equal-deadline pending memberships at fixed disclosure. Keep
separate 99/100/101 proof cases per phase, including changed authority
and no publication on refusal.

### Gates before activation

Use the checks below for the successor. Historical fixtures describe
v1; do not treat them as the expected output for v2.

1. **Design gate (ratified 2026-12-26):** complete ownership, offline cutover, storage,
   exclusion and recovery designs. Meet the [§7.2 design gate](application-calendar-storage.md#72-remaining-proof-gate):
   structural bounds, safe refusal, feasible household headroom on one
   combined candidate and executable acceptance checks. No unresolved
   privacy counterexample on the selected path. This does not ratify the machine package.
2. Before implementation, define a distinct source registry, schemas,
   cursor rules and computed vectors, budget and privacy fixtures, and
   package pins. Encode §§2–7 in the resolver, private comparison and
   meter definitions. Preserve v1 evidence; do not relabel old fixtures.
3. Before activation, qualify [§7.2](application-calendar-storage.md#72-remaining-proof-gate)
   on the exact packaged inventory and build, including failure paths;
   run the household matrix and exit checks through the real HTTP path.
   Before release, verify migration, runtime declarations, packaged
   artifacts and both routes together. Reject incomplete or mixed
   packages. Test rejection of v1 envelopes, cursors and aliases, and
   prove independent read registration and defaults unchanged.

**Exit checks for the correction:**

1. Re-run the [archived cases](../docs/design-notes/calendar-read-scalability.md#reproduction-and-evidence)
   and add permanent HTTP regressions. Personal and group, 30 fixed roots,
   one assignment and one link; exercise 40, 45–51, 100, 101, 300, 500
   and 1,000 readable items. Check basic, links and people plus links,
   single day and month, limits 1/10/50/100 with complete reassembly.
   Assert actual role and edge facts, not just status. Retain the separate
   40-visible-activity case. Add local-time and civil history under shared pins.
2. Replace the successor's 101-item/one-hit failure expectation with
   success for proven misses. Pair it with an over-limit set of real
   candidates, grants or required proofs that must still fail at every
   limit. Measure assembly and release separately: rows, probes, VM steps, bytes
   and elapsed time. Require stable candidate/proof/probe counts under
   additional disjoint history in existing partitions; show indexed plans,
   not a scan hidden behind a small result. Record before/after evidence.
3. Check long carry-ins, exact boundaries, DST, civil days, defer-only,
   terminal inclusion, lost pins, moved-in/out and extended occurrences,
   and a stale out-of-range binding. Compare against exhaustive canonical
   evaluation on small disposable ledgers, including unplaced coverage.
4. Repeat empty versus hidden-only and opaque-edge controls at budget
   boundaries, inaccessible history through 970 items, authorized incoming
   and outgoing links, off-range summaries, overlapping grants and membership,
   newly owned creations and shared endpoints. Preserve the
   [privacy regressions](../tests/test_calendar_context.py).
5. Race assembly/release and continuations against edits, revocation,
   activation/expiry, membership changes, ABA and pin loss. Reverse the
   [v1 unrelated rename expectation](../tests/test_calendar_pages.py):
   resume at unchanged authority. Separate an unchanged-result edit from
   an access-epoch advance. Accept a coherent buffered title after a benign
   edit; reject changed result pages on continuation, including an off-page
   move into range. Never release a newly protected edge, source, role,
   label or location. Verify no hidden-edge invalidation, no read-side
   writes and one assembly per request. Reject every deferred include.
   Exercise rollback, owner coverage, drift and rebuild under §6.
6. With links requested, link a practice series, game and equipment task
   to a Season collection, the game also to a Tournament project, and
   Tournament to Season (all `part_of`). With three readable in-range
   roots and all links disclosable, expect four incident edges and two
   extra endpoints with explicit null detail across the result, never
   the container-to-container edge. Compare limits 1 and 100, repeated
   practices and links off. Neither container becomes a root or changes
   coverage. Repeat with an archived endpoint, a hidden project and an
   opaque edge; compare withheld context to no such link at fixed authority.
   Reject missing `detail_status`, null activity detail, non-null container
   detail, unknown kinds and container roots in successor wire fixtures.

The [release blocker](../docs/BACKLOG.md#spine-112--calendar-reads-fail-as-accessible-history-grows)
remains open until the correction passes. Kinflow adoption is a separate
decision.

### Placement and bounded work

| Case | Required result |
|---|---|
| Dec 12 query; one event runs Dec 11 23:30–Dec 12 01:00, another ends exactly at Dec 12 00:00 | First appears once with original times and Dec 12 occupied. Second is absent. A point at Dec 12 00:00 is included. |
| UTC due window `[12:00,12:00)` inside the range and a timed event with the same equal bounds | Event appears as a point, task appears once unplaced with no time values; coverage incomplete. |
| `Pacific/Apia` view `[2011-12-29, 2012-01-01)`, timed entries on Dec 29 and 31, Tokyo date-only task for Dec 30 | Valid outer boundaries. Both timed entries in date order, then one unplaced task, incomplete coverage. No synthetic sort instant for the skipped midnight. |
| New York daily at 02:30 from Mar 7, 2026, `COUNT=2`; exclude Mar 7, seek directly to Mar 9 | Mar 7 consumed one slot, Mar 8 gap consumed none, Mar 9 is the second and last. No enumeration from inception to determine rank. |
| A civil month crosses a DST shift, with multi-day all-day events and a local due window | Respect civil spans and exclusive ends, actual window instants and differing day lengths. No duplicated row at page boundaries. |
| Required UTC expansion of 3,661 days, or more active exception proofs than the core budget permits | Each fails `capacity_exceeded`, not incomplete coverage, a partial result or a successful empty range. |

**Distant exceptions.** Query Dec 12–14 inclusive in UTC for a daily
10:00–11:00Z event starting Nov 1. Extend just Nov 1's end to Dec 12
01:00Z, move Nov 2 to Dec 12 09:00Z, move Dec 12 out to Dec 16 09:00Z,
include a duplicate rule start via an active addition on Dec 13, and
exclude Dec 14. Expect exactly three entries in order: Nov 1 extended,
Nov 2 moved, Dec 13 merged. For the move retaining its selector, compare
against the prior revision: same key, new occurrence ID, no old target reuse.

**Moved end across DST.** Move a weekly New York event from Mar 7, 2026,
01:30–03:30 (06:30–08:30Z) to Mar 8 at 01:30. Query Mar 8 in Los Angeles
(`[Mar 8 08:00Z, Mar 9 07:00Z)`). With no end patch, the inherited New York
end is 03:30 (07:30Z), so the occurrence starting 06:30Z is outside. With
replacement end 04:30 (08:30Z) include it once, retaining the original
interval. With an explicit clear it is a point at 06:30Z, outside. Do not
add two elapsed hours to the moved start.

### Authority and page independence

| Case | Required result |
|---|---|
| An authorized class, and a private pickup following it | Class and occurrence facts match the no-pickup case. No extra lookup, hidden count, changed hint or explanation. |
| Readable pickup with an inaccessible or stale required class, stored due outside the range, plus one in-range appointment; page sizes 1 and 100 | Appointment first, one unplaced pickup last. Both queries report incomplete coverage from page one. No due value, source evidence, invented occurrence or overdue claim. |
| Active group member reads the group's class and has a current direct read grant on another owner's pickup. Active pickup → class `part_of`, stored `{}`, no relation restriction. Repeat with a binding using this row whose detail cannot be disclosed; keep core time proofs valid. | From either end return the same directed edge and endpoint summaries once per page. No binding indicator, ID or timing rule. |
| Same readable items and core facts, but the row stores `{"private":true}` or the relation itself is separately protected outside the bare mapping. | Both variants match no edge: no summary contributed by that row, no change to section availability, counts, hints or page boundaries. Independently selected items remain visible. |
| One task is part of a series, another depends on it; endpoints cross pages | Each page's links are usable alone. Direction survives; no guessed occurrence, extra calendar member or inferred binding. |
| Two disjoint root link sets measuring 40 KiB each, repeat one root on another occurrence; compare limits 1 and 50 | Never combine the disjoint sets in a 64 KiB section. Close the page early; both sets remain available, repeated membership agrees. One 65 KiB set alone is unavailable at both limits; core order and coverage are unchanged. |
| Page-packing size fixture: two entries remain, limit 2, all section limits met. One entry with its continuation measures one byte over the response ceiling; both together without a token measure exactly the ceiling. | Return both in order on one final page, no continuation and no capacity failure. |
| No active assignees; active assignee without label access; unavailable role section | Respectively unassigned, assigned without a name, and no determination. No directory lookup by the consumer. |

### Separate client adoption check

At a fixed evaluation instant, use 40 dated activities fitting all budgets,
including a class, an assigned deferred preparation task `part_of` the class,
and an unassigned due task. Put the preparation task and class at positions
10 and 11 in calendar order. Request `people` and `linked_items` at limits 50
and 10 in separate queries. After selection/discovery expect one call versus four,
with identical ordered identities, occupied dates, lifecycle, defer and
responsibility facts, and identical per-root authorized edges.

At **both** page sizes assert the consumer's rendered or render-ready result,
not just its responses or request count. No particular layout or wording is
required. Preserve placement and the preparation task's deferred state in
every run:

| Available context | Required consumer result |
|---|---|
| Both sections | Identify the preparation task as assigned, the other task as unassigned, and the preparation task as `part_of` the class even across the page split. |
| People unavailable | Make neither assignment claim. Preserve the task-to-class connection. |
| Links unavailable | Keep both assignment states. Present the items independently, with no connection or relationship count. |

In every case expect zero catalog, schedule, occurrence, directory or
relationship follow-ups beyond page requests.
