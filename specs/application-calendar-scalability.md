# Application calendar v2: bounded reads as history grows

Status: **SPINE-112 · supersession approved 2026-12-20.** Calendar v2
replaces unreleased calendar v1 as the sole target for rollout and client
adoption. The detailed v2 design is still under review. The schema-25
implementation and machine-readable artifacts describe v1 only. They are
not a v2 implementation or a release candidate for adoption.

### Which rules govern v2?

Inherit the [calendar range design](application-calendar-view.md) and
[wire companion](application-calendar-contracts.md) except for the following
replacements. This document takes precedence for v2. Retain v1 as the
historical reference for reproducing the failure, not a compatibility mode.

| Superseded v1 requirement | Calendar v2 requirement |
|---|---|
| Range §3: enumerate the entire readable catalog before selecting dates | §§2–3: establish authority first, then evaluate possible overlaps and every item without a safe exclusion proof. |
| Range §4: reserve all authorized item pairs | §5: seek authorized neighbors in both directions; reserve exact pairs only for grant-only endpoints. |
| Range §5 and wire §4: reread the entire candidate inventory for private comparison | §4: owner change stamps plus exact grant, candidate and support evidence on both reads. Keep out-of-range invalidation. |
| Range §5, wire §5 and the 101-item case in range §6 | §§7–8: charge actual candidates and proofs, not unrelated inventory. Apply the same numeric ceilings. |
| Wire §§1, 4 and 6: v1 registration, hashes, cursors and activation | §8: one successor family, version-bound discovery and paging, no v1 fallback. |

Unchanged rules include the selected-identity trust boundary, both streams,
exact overlap and recurrence semantics, unplaced coverage, independent
disclosure checks, action scope, page packing, denial precedence and
read-only behavior. The concrete index layouts below are design proposals,
not authority to migrate, deploy or change clients.

## 1. The failure and the intended change

In the [fixed-month experiment](../docs/design-notes/calendar-read-scalability.md),
30 group activities, one assignment and one link fit. Adding 16 unrelated
older events made links unavailable alongside people. Adding 19 instead
made even the basic month fail. Discovery proved the whole readable catalog
twice; link lookup reserved every possible pair involving a result item.
Smaller pages change neither cost. Raising the limits postpones both failures.

**Keep catalog-wide change detection without loading the catalog.** For
ordinary subject- and group-owned history, make work depend on the selected
owner scopes, possible overlaps, unresolved time, actual support and visible
edges. Unrelated, provably disjoint history must not consume per-item proof
rows, resolved-resource slots or link probes. Keep all existing ceilings.
The same month on an unchanged ledger must have the same authorized facts,
whether fetched in one page or many.

This is a calendar-specific access path under [Decision 0008](decisions/0008-application-api-boundary.md),
not a client join, new ACL, service, persistent response cache or second
calendar. A month full of genuinely relevant items, many complex series,
unavailable times or a large explicit grant set can still exceed capacity.
1,000 catalog items is a regression case, not a promise of 1,000 simultaneous
activities, grants or independently unresolvable schedules.

## 2. Establish authority before seeking time

For **each** read snapshot, including the fresh release check:

1. Re-admit the selected account, subject, binding, realm, access epoch
   and effective memberships at live permission time. Derive a sorted
   set of owner keys: the subject and only the groups whose current
   membership confers item read. Keys are typed; never equate a subject
   and a group by spelling. Unadopted items are not public. Participation,
   assignment, delivery and a relation never grant read or edit.
2. Read one private change stamp per admitted owner key (§4). Use these
   keys as **leading equality predicates**, not a filter after a global
   time scan. Never enumerate all items in those partitions.
3. Independently enumerate the existing bounded effective subject and
   group grants for item read/edit. Match the current owner revision,
   operations, status and start-inclusive/end-exclusive validity. Retain
   each contributing grant and its transitions, including redundant edit
   authority. Deduplicate item IDs, not proof costs. Fetch by exact ID
   those whose owner key was not admitted; call this set **G**. Resolve
   these individually shared items even when out of range; keep their
   private evidence. Do not expand a grant to the owner's other items.
4. Merge the owner-key time candidates (§3) with G. Batch-check canonical
   ownership, version, lifecycle, eligibility and temporal prerequisites
   before projection. A posting cannot confer authority. Use the same
   independent exact-ID authorization for required upstream sources and
   optional supporting records, **not** membership in the date results.
   Keep creator/role and edit checks distinct from read. Never discover
   a root by walking its followers.

The grant path deliberately remains bounded by the existing proof limit.
This avoids materializing a per-user copy of the calendar or updating
every neighbor when a grant starts, ends or is revoked. Scope and grant
lookups, including next-transition queries, still consume real SQL work.

## 3. Prove a miss or evaluate the item

Maintain a derived current-item search projection in the ledger (§6).
For every adopted item account for its owner key, owner revision, item ID,
current version, lifecycle and the evidence determining **one** class:

| Class | Safe treatment |
|---|---|
| Excluded by item state or kind | Apply the current archive/type rules and requested terminal policy. Keep terminal rows findable when requested. Preserve the owner stamp even for excluded items. |
| Proven undated | No dated result for a task with no due anchor, including defer-only. Never confuse missing or untrustworthy evidence with a proven absence. |
| Stable time | Seek points and nonempty spans in the correct basis, as below. Recheck exact canonical placement for every hit. |
| Requires evaluation | Seek separately by admitted owner key, irrespective of stored date. Resolve under the existing rules, including the unplaced stream. Never drop these rows as an optimization. |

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
on both passes. Only use derived bounds under matching evidence. On
unavailable or changed evidence, route that partition to canonical
evaluation, not a stale range seek. Never reject the whole request for
an item's unknown zone; unavailable *query* boundaries retain v1 errors.
If a safe indexed negative cannot be maintained, classify for evaluation.

**Requires evaluation.** Start conservatively with every current recurring
series, active follow-source task, uncertain/invalid time and any item
whose completeness depends on evidence not covered above. A stale due
date outside the month cannot suppress an unplaced task. Check source
access before binding evidence; preserve the generic unavailable result
without exposing a protected prerequisite. No repair on read.

For series retain [both bounded expansion paths](application-calendar-view.md#bounded-selection-of-recurring-overlaps):
regular overlap windows in the authored basis and independent exceptions,
including distant moves, additions, exclusions and end-only extensions.
Preserve original occurrence identity, effective bounds, fold/gap and
COUNT rules, terminal overlays and whole-root unplaced behavior. Do not
prune by seed, last regular start or stored end alone. This first design
does not promise history-independent cost for accumulated series or
follow-source tasks. Pruning those later requires a separate completeness
proof, not an earlier cutoff.

## 4. Preserve private freshness without full enumeration

Keep the two independent snapshots, fixed evaluation instant, live
authorization, page-independent assembly, expiry and volatile proof
store. Before first release and every continuation repeat **all** discovery,
placement, requested context and supporting checks. Compare with the
first pass and, on continuation, the original family and resume key.

For owner partitions replace the per-item inventory witness with a
transactional, monotonic generation per typed owner key plus the exact
proofs of rows consulted. A missing never-used key has a deterministic
initial generation. Retain the generation after the last item leaves;
never reset, reuse or wrap it. Advance both old and new partitions on
transfer. A change followed by reversal may conservatively invalidate.

Advance on adoption, removal, item/version/header or detail changes
(including title-only edits), lifecycle, anchor/defer changes, recurrence
revision or exception changes and other intrinsic inputs previously
covered by the candidate proof. Include excluded and out-of-range items.
Capture changes even when an ID or current-version pointer stays equal.
No item-count, maximum timestamp or global database change counter suffices.

Do **not** bump a readable root's partition just because a private follower,
opaque edge or undisclosed optional fact changed. Keep authorization-sensitive
dependencies, binding state, requested sections and eligible links under
their own exact authorized proofs. An authorized change to a prerequisite
can affect placement or generic availability. Do not put protected source
identity in a proof. Preserve existing independent access-epoch fences;
do not introduce a blanket calendar epoch for unrelated writes.

Compare admitted keys and stamps, effective grants and G evidence, required
timezone evidence, evaluated candidates, time proofs, coverage, ordered
streams and supporting facts. Recompute the earliest permission transition,
including future memberships/grants and directory deadlines. Never extend
the original deadline. A rename outside the month, a new overlap, loss
of a pin, or a newly unplaced item must invalidate a stale chain even
when page one would be byte-identical. Preserve v1 denial/error precedence,
including `access_changed` for conflicting evidence and no partial page.

Keep private witnesses out of public hashes, tokens, diagnostics and
responses. The public digest still covers exactly the authorized logical
streams and union map, not the inventory. No transaction spans requests.

## 5. Find authorized neighbors, not every possible pair

Let R be the distinct result item IDs across **both full streams**, K the
admitted owner keys and G the grant-only IDs from §2. For requested links:

1. For each eligible bare relation maintain two directed lookup entries:
   one keyed by source ID and the target's current owner key, the other by
   target ID and the source's current owner key. Include stored direction,
   opposite ID, owner revision and relation ID; do not copy titles, roles,
   membership lists or binding details. Omit an entry with no adopted
   opposite owner. Only active, affirmatively disclosable `part_of` and
   `depends_on` rows with SQL NULL or **exactly** `{}` metadata qualify.
   No trimming, metadata stripping or inference from a binding.
2. Batch equality seeks for R × K in both directions. For G **only**,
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

The seek bound per pass is `2 × |R| × (|K| + |G|)` plus qualifying row
and summary work, not a function of unrelated owned items. For 30 roots,
one group and the operator's personal key, no grant-only items: at most
120 seeks whether there are 0 or 970 earlier owned events. This is a
design bound, **not** a measured VM count. Grant-only catalogs can still
have a pair term; the mandatory grant proof ceiling bounds it. Do not
silently omit G if it is expensive.

Reserve a conservative deterministic cost from authorized probe counts
before executing, plus authorized matches, deduplication and endpoint
work. Keep actual VM metering. Empty-index shortcuts must not buy extra
availability. Validate the reservation against supported SQLite plans
before activation, including near exhaustion. Hidden-only and empty
variants must agree on facts, availability, capacity, cursor acceptance
and public evidence, not merely the final relation list.

## 6. Write and recovery boundary

These are derived indexes and private freshness metadata under
[Spine storage rules](STORAGE_ATOMICITY_SPEC.md), not a new domain model.
Plan a coordinated migration after the schema-25 baseline; no number is
reserved here. Retain the canonical bare index. Require:

- One current classification per adopted item, bounded span postings,
  reference-counted zone evidence sets, persistent owner generations and
  at most two adjacency entries per qualifying relation. No per-reader
  duplication, recurrence materialization or wall-clock maintenance job.
- Synchronous maintenance in the canonical write transaction across CLI,
  web, worker and administrative paths. Rollback restores both truth and
  indexes; failed writes and receipt replay do not advance stamps.
  Relation creation, status, endpoint or metadata changes replace only
  affected entries. Adoption and owner changes must also re-key existing
  incident entries. Membership or grant changes do not fan out to items.
- Before ratification specify the write coverage matrix, exact DDL,
  indexed reverse lookup and worst-case cost of re-keying a high-degree
  endpoint. Do not make a read optimization silently impose an unbounded
  writer lock or a new rejection rule on ownership operations. If this
  cannot be bounded under existing write guarantees, revise the design.
- Backfill from canonical facts with writers stopped. Verify both
  directions for omissions and extras, generation initialization, supported
  query plans and schema manifests before marking ready. Test fresh and
  populated upgrade, interrupted rollback and predecessor restore with
  matching code. Rebuild only offline with old proof families invalidated.
- No request-time rebuild, durable cache fill, repair or unrestricted
  fallback. Guard readiness, projection version and required index identity.
  Missing, drifted or inconsistent infrastructure fails closed as
  `admission_unavailable`, not empty success or optional degradation.
  A seek cannot detect an omitted posting by itself: atomic maintenance,
  verified backfill and explicit deep verification are required.

## 7. Charge work, not inventory

Retain the [wire limits and failure rules](application-calendar-contracts.md#5-bounded-work-and-page-measurement),
with these proposed accounting units. One request pays for admission,
assembly, release and serialization; no per-scope, per-page-entry or
second-snapshot reset. Reserve the fresh check before optional work.

| Meter | Charge |
|---|---|
| 1,000 candidate rows | Once per distinct authorized item admitted to evaluation in each pass, including G, uncertain time and false positives, **before** exact filtering. Index rows visited still consume SQL. Do not fetch a catalog to count exclusions. |
| 100 access-proof rows | Charge identity, each active membership, each owner stamp (including initial), each zone evidence set directory row, every contributing grant, each distinct canonical owner row consulted and other required support/people proofs. Sum both passes. Reuse an identical fact within one pass only. |
| 100 resolved resources | Union of distinct resources actually resolved across both passes, including required support, people and authorized endpoint summaries. A partition stamp is not permission to load its entire inventory. |
| SQL and elapsed time | Meter actual seeks, directory reads, transitions, proofs and optional work. Retain 75,000 core / 25,000 optional VM steps, 100,000 total, 5 seconds including at most 2 seconds busy wait. Keep the optional half-reservation per pass. |

For example, the UTC group case with one membership, two owner keys,
30 matching owner rows and one additional people proof would cost
`2 × (1 + 1 + 2 + 30 + 1) = 70` proof rows, assuming no additional
support or zone evidence. The link connects two already checked roots.
Adding 970 unrelated UTC point events under that same group changes
the stamp, not the proof count on a new request. An in-flight query
still detects the change. Verify this estimate; it is not a benchmark.

Bound every intermediate set before materializing it. Fetch at most
remaining room plus one for overflow detection. Preserve recurrence,
logical-stream, optional row, role, byte, page and proof-store limits.
Real mandatory overflow still yields `capacity_exceeded` with no page.
Optional exhaustion alone yields complete sets or generic
`context_unavailable`, never an invented empty set. Hard limits and
fresh denial take precedence. No section decision may depend on page size.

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
decision concerns only the application calendar. Independent reads v2,
trusted web v1 commands, people v3, CLI, writes and workers are unchanged.
An existing non-calendar client can continue using its own contracts.

The local Kinflow web checkout inspected on 2026-12-20 (HEAD `35aebd0`)
uses independent agenda, schedule and occurrence reads for its v2
preview. That name does **not** mean it uses application calendar v2.
No application calendar v1 dependency was found there. This is not a
claim about all deployments. If a previously unknown v1 dependency
surfaces, stop the cutover for a migration decision; do not add a shim.

### Successor wire boundary

Preserve the logical route `calendar.range`, the same request choices,
result fields, sort order and error meanings. Version the entire calendar
family together. The following identifiers specify the next machine
package; none are currently advertised:

| Purpose | Successor identity |
|---|---|
| Outer request, success and error envelopes; query hash tag | `spine.application-calendar-api.v2` |
| Discovery result and registry | `spine.application-calendar-registry.v2` |
| Range result | `spine.application-calendar-range.v2` |
| Snapshot hash tag | `spine.application-calendar-snapshot.v2` |
| Cursor payload and MAC domain | `spine.application-calendar-cursor.v2`, prefix `cal2` |

Proposed transport: `GET /api/application/calendar/v2/capabilities` and
`POST /api/application/calendar/v2/range`. Version within the calendar
namespace: the [independent read registry](independent-activity-read-contracts.md#1-transport-and-exact-registration)
already owns the closed `/api/v2/` route set. Do not widen that set.
Carry over the exact method, Host, Origin, selection, body and no-store
protections. Discovery returns only the exact successor capability, with
the range path, method, result and cursor contracts updated together.
It must not inspect the calendar to decide what to advertise.

Keep the v1 canonical query and public snapshot preimage **fields** but
use the v2 tags above. Include the new query hash in the snapshot.
Use the v2 cursor domain with the existing canonical encoding, expiry,
identity binding and proof quotas. Never reuse a v1 proof family.
After normal admission, a v1 request tag or `cal1` token on the v2
range route is `invalid_request`, not a continuation or a fresh request.
A valid v2 continuation with stale authority or missing private evidence
is still `access_changed`. Clients reject mixed versions and discard
stale chains; never append a v2 page to predecessor results.

### Gates before activation

1. Complete storage and indexing design, bounded write maintenance and
   the reservation proof. Ratify the detailed design separately.
2. Before implementation, define a distinct source registry, schemas,
   cursor rules and computed vectors, budget and privacy fixtures, and
   package pins. Encode §§2–7 in the resolver, private comparison and
   meter definitions. Preserve v1 evidence; do not relabel old fixtures.
3. Before release, verify migration, runtime declarations, packaged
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
   limit. Measure both snapshots, visited rows, probes, VM steps, bytes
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
   ownership changes and shared endpoints. Preserve the
   [privacy regressions](../tests/test_calendar_context.py).
5. Race assembly/release and continuations against external edits, grant
   activation/expiry, membership changes, ABA, clock transitions and
   [out-of-range renames](../tests/test_calendar_pages.py). Verify no
   stale success, no hidden-edge invalidation and no read-side writes.
   Exercise rollback, re-key cost, drift and rebuild under §6.

The [release blocker](../docs/BACKLOG.md#spine-112--calendar-reads-fail-as-accessible-history-grows)
remains open until the correction passes. Kinflow adoption is a separate
decision.
