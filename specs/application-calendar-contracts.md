# Calendar range: wire contracts and acceptance vectors

Status: **Superseded before rollout** on 2026-12-20 (SPINE-112).
Ratified machine contracts v1.0.0 · 2026-12-12 · SPINE-111 · implemented
in the local Spine 0.17.0/schema-25 backend. This is the v1 reference,
not the integration target. See the [v2 wire boundary](application-calendar-scalability.md#successor-wire-boundary).
The v1 schemas, pins and fixtures stay intact as predecessor evidence.

[Decision 0008](decisions/0008-application-api-boundary.md) and the
[calendar range design](application-calendar-view.md) are ratified at v1.0.0.
The design owns membership, semantics, disclosure and acceptance. This
companion defines the first wire family. The [registry](../contracts/application-calendar.v1.json)
owns operation names, paths, versions, budgets and status mapping. Its
`capability` object is the **only** discovery result, not the whole source
registry. The [trusted web backend](../src/spine/web/http.py) implements both
routes as a separate family without changing the trusted web v1, independent
read v2, people v3, CLI or worker contracts.

## 1. Admission and discovery

Use the [trusted web](trusted-multi-operator-web-api.md) selected-identity
adapter, [permissions](permissions.md) and [independent read fences](independent-activity-reads.md).
The application contract has its own version; it is **not** a command
inserted into the v1 command registry. A future adapter must prove equivalent
admission, not borrow this adapter's trust.

| Operation | Exact transport | Success |
|---|---|---|
| Discover | `GET /api/v1/application/calendar/capabilities`, no body | [capabilities](../contracts/schemas/application-calendar/capabilities.schema.json), result tag `spine.application-calendar-registry.v1` |
| `calendar.range` | `POST /api/v1/application/calendar/range`, [request](../contracts/schemas/application-calendar/request.schema.json) | [page](../contracts/schemas/application-calendar/response.schema.json), result tag `spine.application-calendar-range.v1` |

Both require exact configured Host, `X-Spine-Account-ID` and
`X-Spine-Selection-ID`. Reject foreign Origin; POST additionally requires
Origin and `Content-Type: application/json`. No query string, forwarded
identity, cross-origin credential, command ID, trusted-local fallback, body
actor, owner override, item selector or client clock. No receipt, ledger
write, durable cache, reconciliation or external call. Use
`Cache-Control: no-store` on success and failure. Return 200 on success.

The envelope version is `spine.application-calendar-api.v1`. Recheck the
selected identity at admission and release; echo the exact selection.
Resolve account, subject, binding revision, opaque subject content revision
and access epoch as in [v2](independent-activity-read-contracts.md). Never
interpret `self_selected` as authentication. Discovery performs no graph
lookup and returns the same capability for all admitted identities.
Reject unknown versions, route aliases and partial capabilities. On a
selection switch discard old views, tokens and late responses. No automatic
substitution of agenda, catalog or another membership rule.

Use UTF-8 JSON, reject duplicate keys, invalid Unicode and noncanonical
scalar encodings. Validate Draft 2020-12 with **local** references and the
v2 mandatory Gregorian `date`, `date-time` and `spine-local-date-time`
assertions. Reject control characters in IDs and trailing line breaks in
pattern-constrained tokens, including inherited types. Dates are exactly
`YYYY-MM-DD`, UTC instants exactly second precision with `Z`. Decimal
strings have no sign, leading zero or whitespace (zero only where allowed).
No Unicode normalization. Hash preimages and workload byte measurements use
`spine.canonical-json.v1`. Registry numeric ceilings and test parameters
are metadata, not wire numbers.

## 2. One range, two streams

`request` requires `start_date`, `end_date_exclusive`, `timezone`,
`timezone_database_version` and `include_terminal`. Resolve **both**
midnights independently under the concrete requested IANA release using
[timezone compatibility](timezone-compatibility.md); require 1–31 civil
days and increasing unique bounds. Never infer the zone, release or an
ambiguous midnight. An invalid query boundary fails the request; unknown
item time follows the unplaced rule instead.

Optional `include` is a duplicate-free set, default `[]`; sort by Unicode
code point. Optional `limit` defaults to `"50"`, maximum `"100"`. Optional
`expected_access_epoch` is an outer equality guard, not a grant. Omit
absent inputs, never send null. Return the fully normalized inner `query`
without cursor, both UTC boundaries, the first server evaluation instant,
query and snapshot hashes, temporal coverage and both arrays on **every**
page. Send the original request with `request.cursor` set to the last
`next_cursor` to continue. Equivalent normalized requests are allowed.

[Selection and overlap](application-calendar-view.md#3-placement-overlap-and-unknown-time)
are mandatory before projection. Enumerate readable roots before temporal
filtering. Exclude archived roots, then apply terminal choice at the root
and after overlays. Each core has current authorized `item_id`, `item_type`,
`current_version`, `status=active`, root `detail_status` and title.
Use effective title on an occurrence, current root title otherwise. Neither
title nor placement is identity. Resolve the whole series or emit a single
unplaced root; never mix both for one item.

- `entries`: one [placement](../contracts/schemas/application-calendar/placement.schema.json)
  per singleton or surviving occurrence. `occurrence=null` for singletons;
  otherwise copy the exact set, original selector key, revision-bound ID,
  recurrence revision, source version, lifecycle and occurrence actionability.
  A move changes expressed facts, not the original selector. Check current
  root and occurrence proof before reuse.
- `original` and `expressed` are closed pairs of v2 primary/end anchors
  before and after exception handling (equal on singletons). An absent end
  is null, an explicit zero-duration event retains the end, a due window
  carries both bounds in its primary. `all_day` means a date basis, not
  a timed window. Validate original dates in their authored civil basis.
  Require actual view-zone midnights only for the expressed date span,
  including the implicit exclusive next day. A skipped original date in
  the view zone does not invalidate a move to a placeable span.
  `sort_at_utc`, `end_at_utc`, local date/time and `view_end_local` refer
  to unclipped effective bounds; point without end has null end coordinates.
  Clip only `occupied_start_date` and `occupied_end_date_exclusive`.
- Events have null defer. For tasks resolve the effective defer at the
  fixed evaluation instant: absent → `not_deferred` with null instant;
  later → `deferred`; equal or earlier → `defer_elapsed`. Calendar
  actionability is true iff the root is open/scheduled, the occurrence
  (if present) is actionable and there is no future defer. A terminal
  parent does not rewrite the occurrence flag. Neither flag is edit authority.
- `unplaced_items`: include only core, recurrence header or null, generic
  unavailable time and sections. No due value, guessed occurrence, stale
  selector, protected reason, defer or temporal actionability. A task
  proven to lack a due anchor is absent, not unplaced.
- `coverage=incomplete` iff the **entire authorized result** contains an
  unplaced root. `has_more` describes only pagination. Order resolved rows
  by the [cursor tuple](../contracts/application-calendar-cursor.v1.json)
  using actual start, then unplaced by item ID, code-point order. No
  duplicate singleton, occurrence selector within its root, or unplaced ID.
  The combined limit excludes endpoint summaries. Only a genuinely empty
  result may have an empty page; that page is complete and final.

## 3. Authorized item context

All seven [sections](../contracts/schemas/application-calendar/sections.schema.json)
are present on every core. The **parent item and current version** identify
the context and its reuse key, including on recurring rows; they do not
impose a version filter on every source row. This profile does not claim an
occurrence-specific venue, delivery, role, link or write target. Compute
each requested scope once per snapshot and repeat it identically. Process
first appearances in stream order, then `primary_location`, `people`,
`policies`, `work`, `attempts`, `actions`, `linked_items` (not request order).

Omitted sections are exactly `not_requested`; requested sections are
`available` with complete authorized value, or `unavailable` with incomplete
coverage and `context_unavailable`, never a partial set. The scope is
`authorized_only`. Filter before counting, measuring or paging. Unreadable
optional rows contribute no evidence, costs or signals. Do not mask loss
of authority or a broken core as an optional failure.

1. Reuse the [v2 agenda section projections](../contracts/trusted-web-read-projection.v1.json)
   for primary location and separate policy, work and attempt summaries.
   Count fully authorized current-version policies only. Count fully
   authorized item-linked notification work and attempts across versions,
   including earlier-version work. Require disclosure of the referenced
   policy, intent and target evidence, and of the work for each attempt.
   The count equals the sum of disclosed status buckets in each summary.
   No route, body, receipt, recipient or inference of delivery success.
2. Use the complete [people projection](../contracts/schemas/people/types.schema.json)
   matching parent ID, version and type. Follow managed-role disclosure and
   order (role, then subject ID; labels by subject ID), one association
   per subject for the managed role, unique role IDs,
   exactly the referenced subjects, and separate label authorization. A task
   is assigned iff any active assignee exists; only a complete projection may
   establish zero. An unavailable projection makes no claim; event
   responsibility is null. A hidden label is not an absent association.
3. `actions.value` repeats the parent ID, version and scope (`item` for
   singleton, `series` for recurring). It names three target-only predicates:
   `schedule.cancel` for events/tasks, `schedule.update` for events/tasks
   with a `local_instant` primary, `task.complete` for tasks only. No
   per-occurrence operation. In order: unsupported type → `unsupported`;
   missing edit authority, terminal root or another known failed mandatory
   target precondition → `unmet`; a required fact that cannot safely be
   established → `not_established`; otherwise → `eligible`. A hidden time
   prevents a positive update hint, not an unrelated completion hint.
   Check the current root, never a private dependent. A resolved occurrence
   does not establish the root's primary anchor. The eventual command rechecks
   all proposed inputs, version, authority and connected effects.
4. `linked_items.value.relation_ids` is the sorted, unique, complete
   authorized incident set for this root, under the design's
   [two independent tests](application-calendar-view.md#edge-scope-and-disclosure).
   Only bare active `part_of` / `depends_on`, in stored direction, with
   independent endpoint and field access; no temporal-binding inference.
   `link_map.relations` is exactly the union for available roots on this
   page; `link_map.endpoints` exactly both ends of those rows, including
   participating roots. Sort each by its own ID, once per ID. Always use
   current canonical endpoint facts, not an occurrence title overlay.
   Include both arrays even when empty. Repeated facts must agree; a
   connection supplied by another root never completes an unavailable set.
   No second hop or change to range membership.

## 4. Query identity, proofs and errors

[Cursor rules](../contracts/application-calendar-cursor.v1.json) and the
[closed payload](../contracts/schemas/application-calendar/cursor.schema.json)
define the separate `cal1` codec, identity fields, deadlines, continuation
keys and private family limits. Never accept cursors from another route.
MAC authenticates bytes; it does not conceal them. The fixture key is public
and forbidden in operation.

- `query_hash` = lowercase SHA-256 of canonical
  `{contract_version,route,request,expected_access_epoch}` using the API tag,
  literal `calendar.range`, normalized inner query and null only in this
  preimage for an absent guard.
- `source_snapshot_hash` uses the same algorithm over exactly
  `{contract_version,route,query_hash,evaluated_at_utc,coverage,entries,unplaced_items,link_map}`
  with `spine.application-calendar-snapshot.v1`, the full ordered streams
  **before** splitting and their sorted deduplicated union map. Hash
  incrementally if needed. No pagination fields, authority proofs, hidden
  follower, protected source, or out-of-range inventory. A different page
  size changes the query hash, not the underlying facts at equal snapshots.
- Keep a separate bounded private comparison for the entire authorized
  discovery set including off-page/out-of-range candidates, current versions,
  time proofs, membership, requested contexts and supporting rows (even if
  counts are unchanged), selection, grants and relevant transitions.
  Never bind an inaccessible follower as support. A required upstream fact
  contributes only as authorized by the independent time rules. Private
  evidence is not returned and cannot be replaced by public hash equality.
- On first page and each continuation, repeat the bounded read in a fresh
  snapshot and compare before release. On continuation also require the
  original family proof and exact last position. Keep evaluation time
  fixed, not permission time. Never hold a transaction between requests,
  renew a deadline, evict live proofs to admit others, cache full responses
  or write a proof to the ledger. A terminal response needs no new family.
  A conflict with an existing proof fails closed, never overwrites it.
- Recheck selection first. No admitted identity → `identity_unavailable`;
  switching to another valid selection (even between pages), changed
  epoch/authority, missing proof,
  absent resume key, changed authorized evidence or expired authenticated
  cursor → `access_changed`. Malformed or wrongly signed tokens, changed
  normalized query, invalid request shape or bounds → `invalid_request`.
  On continuation, validate the original query binding before comparing
  the guard to the live epoch: changing, adding or removing the bound guard
  is `invalid_request`. A well-formed supplied `expected_access_epoch`
  unequal to the live epoch at admission or fresh release is
  `access_changed`, including on the initial request.
  Unavailable operation → `operation_unavailable`; unavailable admission
  infrastructure → `admission_unavailable`; unsatisfied domain requirement
  such as unavailable requested release → `domain_failure`. Hard resource
  failures → `capacity_exceeded`. A required current release denial beats
  stale-page success. No existence-bearing error per item.
- Use only the [error envelope](../contracts/schemas/application-calendar/error.schema.json)
  and registry HTTP table (including 403 Host/Origin and 413 body overrides).
  Server-generated correlation ID and valid selection echo or null, no
  partial data or internal diagnostic. Discard failed chains; never splice
  a fresh query onto old rows.

## 5. Bounded work and page measurement

The registry applies the stricter relevant [read](../contracts/trusted-web-read-normalization.v1.json)
and [people](../contracts/people-and-responsibility.v1.json) ceilings. One
request budget covers admission, assembly, fresh release and serialization,
not one budget per root, pass or exception. Reserve the release work before
spending optional allowances. Use the same bounded plan and counters for
the repeated proof; a different outcome invalidates the page, not permission
to drop context. Sum additive work across both reads. Check each regular
window and each logical snapshot separately; count the union of resolved
resource IDs. Staying within capacity does not excuse a changed proof.

| Meter | Unit and failure rule |
|---|---|
| Discovery | Count authorized candidate rows before date filtering, max 1,000. Independently bound distinct resolved resources at 100, including authorized support and endpoints, and access-proof rows at 100. Include identity and grant evidence. Re-reading consumes row work, not new distinct resource IDs. Probe at most one over a ceiling to detect overflow. |
| Recurrence | Apply the 3,660-day maximum separately to each required unsplit regular window in its own basis. Bound selected definition rows (segments, rules, additions, exclusions and overrides) at 1,000 cumulatively. Limit recurrence work to 100,000 units; charge each visited period or arithmetic rank block, examined selector, offset transition or gap/fold proof, and exception application, including repeats, rejected and merged candidates. No scan from inception. |
| Logical result | At most 1,000 resolved plus unplaced cores **together** before splitting. Count once per snapshot; rechecking them consumes computation, not a second result. The definition-row, work-unit and logical-result maxima are calendar limits, not measured throughput or changes to canonical expansion. |
| SQL and elapsed time | 75,000 core plus 25,000 optional VM steps; 100,000 total, 5,000 ms total including at most 2,000 ms busy wait. No borrowing between phases or doubling for release. Apply inherited role, optional-row and policy-lineage bounds as well. |
| Bytes | Request body at most 1 MiB. Bound projected core work separately at 2 MiB (canonical core objects without sections); charge requested optional scope values across the request at most 1 MiB, reserving rechecks. Page response at most 4 MiB including envelope, wrappers, map and actual token. |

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

## 6. Evidence and release boundary

The [fixture inventory](../contracts/application-calendar-fixture-manifest.json)
distinguishes wire bodies, schema fragments and derived acceptance cases.
The [first request](../tests/fixtures/application_calendar/wire/request.json)
selects people and links. The [first page](../tests/fixtures/application_calendar/wire/page_1.json)
contains a deferred assigned task; the [next](../tests/fixtures/application_calendar/wire/page_2.json)
contains its class. Both independently establish the same authorized edge.
The [final page](../tests/fixtures/application_calendar/wire/page_3.json)
has no dated rows and one unplaced item. Coverage was incomplete throughout.

The offline checks exercise exact hashes, signatures, field allowlists,
format validation and semantic examples. Synthetic codec vectors are not
ledger snapshots. Zone arithmetic examples do not qualify installed tzdb
data. The 40-row fixture prescribes render-ready facts and request counts;
it is **not** an observed client trace. Symbolic byte increments test the
prefix algorithm in isolation, not the feasibility of a particular dataset.

The [package loader](../src/spine/web/calendar_contracts.py) must verify the
[complete family and transitive pins](../src/spine/contracts/web/application-calendar-pins.v1.json)
before admitting either route. Both require the [schema 25 index](STORAGE_ATOMICITY_SPEC.md#calendar-relationship-index-spine-111).
Release checks must prove the [acceptance cases](application-calendar-view.md#6-acceptance-examples)
against actual permissions, SQL plans, recurrence, deadlines, release races,
full transport and negative privacy pairs. Backend implementation does not
establish deployment or adoption. Before consumer adoption require a measured
request **and output** trace with no follow-up reads. Preserve predecessor
route pins and defaults.
