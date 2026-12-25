# Application API: calendar range

Status: **Superseded before rollout** by [application calendar v2](application-calendar-scalability.md)
on 2026-12-20 (SPINE-112). Ratified v1.0.0 on 2026-12-12 (SPINE-111);
the [v1 routes](application-calendar-contracts.md) exist in the local
0.17.0/schema-25 backend. This document preserves the predecessor rules.
For new work use the [consolidated Calendar v2 draft](application-calendar-scalability.md#which-rules-govern-v2).
The rules and examples below describe v1 only.

## 1. What one query must answer

Given a selected operator and a local date range, **which authorized events
and due tasks occupy those days, and what can we safely say about them?**
After ordinary admission and capability discovery a client must be able to
render this view from one logical query and its continuations. It must not
list the item catalog, fetch schedules individually, expand a recurrence,
join independently timed reads or look behind the range to find ongoing events.
Opening a richer detail view is a separate user intent.

This is the first read under [Decision 0008](decisions/0008-application-api-boundary.md),
not a new calendar store or a Google Calendar export. It builds on
[independent reads](independent-activity-reads.md) and
[people and responsibility](people-and-responsibility.md). The deliberate
selection difference from [agenda](schedule-operations.md#42-selection-and-expansion)
is **interval overlap even when the primary event start is a point**. Existing
agenda responses cannot be relabeled as this view.

**Minimum first use:** place a class and its due preparation tasks, distinguish
deferred work, identify responsibility and show the authorized connections.
Request **people and responsibility** and **linked items** together. Placement,
title, status, identity, actionability and defer state come from the core;
neither section is needed to place a row. If people are unavailable, make no
assignment claim. If links are unavailable, present the activities independently,
without a relationship count. Neither case warrants a detail lookup. Location,
reminder evidence and operation eligibility remain separate opt-ins. This
defines the flow to prove, not a requirement for every client to request it.

## 2. Query and result

These are logical fields. The companion assigns the separate wire names.

- Use the [trusted web admission](trusted-multi-operator-web-api.md) selection,
  permissions and release checks. No request-body actor, subscription to a
  group or trusted-local fallback. Other consumers require their own admitted
  path. A selected account remains self-identified, not proof of identity.
- Request inclusive start date, exclusive end date (1–31 civil days), IANA
  view zone, concrete tzdb release, explicit terminal inclusion, optional
  sections, page size (default 50, maximum 100) and optional continuation.
  Bind one server evaluation instant on page one. Never take authority time
  from a client or freeze permission checks at the evaluation instant.
- Return the selected identity context, contract and snapshot identity,
  evaluation instant, normalized range and zone facts, ordered dated entries,
  unplaced items, temporal coverage and continuation. Each page stands alone:
  no reference requiring a previous page or another request to interpret a row.
- Each dated entry supplies item ID/type/version, effective title and lifecycle,
  actionability, anchor role, original and expressed time facts, canonical
  bounds and view-local bounds as applicable. Include the **occupied local
  date span clipped to the query** with exclusive end, separately from the
  unclipped original interval. A point occupies its containing date. The
  client may draw multiple cells but must not synthesize multiple activities.
- For a dated task return the effective agenda defer state (`not_deferred`,
  `deferred` or `defer_elapsed`) at the query evaluation instant. Include the
  resolved defer instant when applicable. A future defer makes the calendar
  entry non-actionable even if already due; it does not change the canonical
  occurrence lifecycle, occurrence actionability or edit rights.
- Preserve [recurrence identity](recurrence.md#5-identity-and-occurrence-keys).
  The item and `recurrence_set_id` identify the series; `occurrence_key`
  identifies the original selector. A move retaining that selector retains
  the key, **not** the revision-bound `occurrence_id`. Return the exact ID,
  key, `recurrence_revision_id`, current item and source versions. Validate
  the current target before reuse; never transfer an old action to a new
  revision or match by title, day or time. Singletons have no occurrence.

## 3. Placement, overlap and unknown time

### Candidate set before time filtering

Use the existing bounded web discovery model: enumerate and deduplicate
readable item IDs through subject/group ownership and current effective
grantee indexes. Admit the entire set before date selection, not just
items whose stored anchors fall in range. Never start from a relation graph.
Keep authorized endpoint discovery separate from range membership.
Select current non-archived events and tasks. Unless terminal inclusion
was requested, exclude cancelled events and done/cancelled tasks before
time resolution, then exclude terminal occurrences after overlays. A retained
terminal entry is not actionable.

This first profile deliberately does **not** support an arbitrarily large
readable catalog. Enforce §5 during discovery, including on out-of-range
items. A smaller page cannot make an over-limit candidate set admissible.
Resolve each eligible root's own time and required prerequisites before
discarding it as out of range; a stored due date cannot exclude a task
whose current time is unknown. A proven absence of a primary anchor is
different from an unavailable one.

### Placement

Use [canonical recurrence](recurrence.md), exception precedence and
[timezone compatibility](timezone-compatibility.md), not host defaults, the
operator's home zone or a browser library. Reject ambiguous, nonexistent or
invalid request boundaries. Resolve view midnights independently; a civil day
need not last 24 hours.

For the resulting half-open instant range `[A,B)`:

| Effective fact | Inclusion and placement |
|---|---|
| Timed event or task due window `[s,e)` with `s < e` | Include once iff `s < B && e > A`. Preserve the real bounds. An exclusive end at midnight does not occupy that next date. |
| Point task due, timed event without end, or timed event with equal start/end | Include iff `A <= s < B`. Distinguish absent end from explicit zero duration. Never invent a duration. |
| All-day event or date-only task due | Follow agenda's civil-date placement in the view calendar. Preserve the authored date and zone. Intersect the date span, using the exclusive event end date or one civil day if absent. Do not shift the date via UTC. |
| Task with only defer time or no due anchor | No dated entry. Deferral affects a dated task's state, never a second entry. This query is not an undated inventory. |

A local due **window** uses its resolved exclusive bounds, not the date-only
rule. A stored equal-bound UTC due window is legal in the ledger but cannot
meet the [read projection](independent-activity-read-contracts.md#2-closed-projection-and-temporal-mapping):
classify the task as unplaced, never as a point or an empty result.
For a matching civil span, derive its start and exclusive end at the actual
view midnights. If either required midnight is missing or ambiguous despite
valid query boundaries, the affected root is unplaced. Do not invent a
sort instant, shift the date, or reject unrelated rows.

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

### Unplaced cores and coverage

If a readable item's time itself is unavailable, follow the
[independent time rules](independent-activity-reads.md#42-closed-temporal-availability-union):
return one unplaced core for that item, not speculative occurrences. Do not
reveal a stale due date, hidden source, reason for lost access or claimed range
membership. Suppress all dated rows for that root, including otherwise
placeable occurrences, and any temporal actionability. Do not reconcile
on read. A required upstream source can affect this generic availability;
an inaccessible downstream follower cannot. Neither the response nor public
snapshot evidence may identify the protected dependency or explain its absence.

Temporal coverage concerns the authorized candidate set, not just this page.
It is incomplete if any candidate is unplaced. A complete result with more
pages is not exhausted; an exhausted incomplete result cannot establish an
empty schedule. Optional context availability is independent of both.

## 4. Context without client-side joins

Use fixed, opt-in, authorized-only sections. Omitted from the request means
`not_requested`; a safely disclosable computation failure means `unavailable`,
not empty. A complete authorized set is not a global inventory. Use explicit
field allowlists, not redaction of full receipts. Support these bounded facts:

| Section | Meaning and limit of the claim |
|---|---|
| Primary location | Existing authorized location projection, with its true item or occurrence scope. No inferred occurrence-specific venue. |
| People and responsibility | Use the complete managed role set for this version per people D-02. Disclose labels only with independent directory authority. For tasks, `assigned` means at least one active assignee; `unassigned` requires proof of zero from a complete set. Otherwise no conclusion. Never substitute owner, participant or notification recipient. |
| Reminder evidence | Reuse the [authorized item summaries](independent-activity-read-contracts.md) for policies, work and attempts separately. Identify the item scope even on a recurring row. No per-occurrence delivery inference from series history, and no new recipient, body or receipt disclosure. |
| Action eligibility | Identify the target, operation and snapshot version. Report only known root-level eligibility under the admitted command family, item type, lifecycle and authority. Not a guarantee about proposed inputs, linked items or eventual execution. |
| Linked items | One hop of active, authorized typed relationships and the endpoint summaries defined below. No nested tree or follow-up calls. |

### Action and attention facts

A positive entry names an [admitted operation](trusted-multi-operator-web-api.md#6-closed-first-command-surface-and-permissions),
target scope and version. It requires the caller's authority **and every
mandatory precondition decidable from the target alone**. For example,
`task.complete` can apply to an editable open standalone task, not by
implication to a single occurrence. [Schedule update](schedule-operations.md)
requires an active scheduled event or open task with a `local_instant`
start or due anchor even for a title change. An all-day event or window-due
task cannot qualify. An operation hint does not authorize every patch.

Root edit authority, agenda actionability and command eligibility are
different facts. Distinguish an unsupported operation, a known unmet target
condition and eligibility not established. Use the last when a required
check would expose unavailable time or another protected fact. Never probe
hidden dependents for a hint or reason. Execution still checks current
authority, target/version, proposed inputs and
[connected effects](independent-activity-reads.md#8-cross-resource-writes-stay-separately-protected).

Return predicates, not triage text. For example, an open task can have
`responsibility_state=unassigned` and `time.availability=unavailable` at
the same time. It cannot then be classified as overdue or on time. A hidden
label does not make an assigned task unassigned. Do not infer a delivery
failure from one failed attempt. This slice does not introduce a triage score,
an overdue-history query or a new definition of lateness.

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

Drive indexed endpoint probes from the authorized set, including readable
out-of-range context, not a scan of all followers. Apply both checks before
selecting endpoint summaries, charging section budgets or paging.
Use the [bare relationship index](STORAGE_ATOMICITY_SPEC.md#calendar-relationship-index-spine-111)
with no fallback to an unrestricted index. Reserve the cost of checking
authorized endpoint pairs even when SQLite could short-circuit an empty
index. Only visible relations add row-dependent charges. Keep the actual
SQL guard as well; neither private links nor an empty-index shortcut may
decide whether the section fits.
No inverse aliases, metadata, binding facts or new access grants. V1 and
write restrictions are unchanged.

A task pointing to a recurring class is linked to the item;
only separately authorized exact occurrence evidence may associate it with
a particular lesson. A `part_of` link alone proves neither time inheritance nor
responsibility. A client may draw a connector or count **visible** linked tasks,
not assume it knows all preparation work.

No hidden optional link or inaccessible downstream follower may change an
authorized result, hint, count, availability, capacity signal, cursor or diagnostic.
This does not override §3 for prerequisites of the root's own time.
An authorized empty set and only hidden links look the same. Apply the
[optional section rules](independent-activity-reads.md#5-optional-sections-and-disclosure-safe-completeness)
before counting or paging. Never expose a hidden-resource indicator. Where
the complete authorized section exceeds its own budget, return the generic
unavailable section, not a misleading subset. Do not mask an authorization
change or loss of core integrity as missing optional context.

### Page-independent optional facts

Determine availability before paging, per requested section and distinct
root/version (also the exact occurrence for occurrence-scoped facts).
Evaluate in canonical stream order, then section order above, once per
distinct scope per snapshot. Reserve the cost of the release check. Shared
optional work limits apply across scopes; an authorized computation that
cannot fit its optional allowance yields `availability=unavailable` with
`reason_code=context_unavailable`, never a partial set. Do not make that
decision using page neighbors. Hard request limits still apply.

For links, measure each root's complete authorized edge set with its own
endpoint summaries **before** page deduplication. Retain the membership of
each available root's set when sharing rows on the page. A root over 64 KiB
alone is unavailable even if another root supplies common endpoints. Do not
reconstruct an unavailable set from another root's links.

Return the **longest consecutive prefix** of the remaining entries that
fits the row limit and all byte ceilings. Measure each candidate up to that
limit with its deduplicated section maps and actual continuation state:
include a token exactly when entries would remain. A nonfinal prefix may
overflow while a longer final page fits. Stop early only if no longer prefix can fit.
Resume at the next entry with the same facts. Never skip an entry or downgrade
a section to make a page fit. If entries remain but no nonempty prefix fits,
fail `capacity_exceeded` rather than return an empty nonfinal page.

## 5. Consistency, cost and compatibility

- One query, one logical authorized snapshot. Reuse [independent read
  fences](independent-activity-reads.md#7-snapshot-epoch-version-and-pagination-guarantees)
  and people release rules. Before releasing each page recheck current
  selection, epoch, grants and time-based transitions. Repeat bounded
  discovery and selection in a fresh snapshot, not just version checks on
  returned IDs. Compare the entire authorized candidate membership, versions,
  temporal proofs, coverage, requested sections and supporting evidence with
  the initial snapshot, on first release and every continuation. A new match,
  newly unplaced item or changed authorized fact invalidates the chain
  (`access_changed`); loss of admission still denies. A coarse epoch change
  invalidates without revealing its cause. Never include inaccessible facts
  in public hashes or keep a transaction open between requests.
- Order dated entries by the [agenda ordering tuple](schedule-operations.md#43-entry-view-and-ordering)
  on the actual expressed start/due, not the clipped day. Follow with unplaced
  cores by item ID. One page limit counts both, not endpoint summaries.
  Bind the opaque continuation to contract, ledger/realm, selection and
  identity, authority, normalized query including page size and includes,
  evaluation instant, zone release, authorized snapshot, last stream/key
  and original expiry. Never renew it. Bound validity by the next relevant
  permission transition.
  Reject changed or invalid continuations; clients discard the chain and
  restart rather than merging old and new results. Compare different page
  sizes using independent queries at equivalent snapshots, never mid-chain.
- Use the stricter applicable [read bounds](../contracts/trusted-web-read-normalization.v1.json)
  and [people limits](../contracts/people-and-responsibility.v1.json). Charge
  candidate discovery, expansion, permission checks, optional work, release
  checks and serialization against one request budget. The 1,000 authorized
  candidate-row ceiling does not increase the 100 resolved-resource or 100
  access-proof-row ceilings; identity, grants and supporting proofs consume
  their applicable allowances too. Fetch at most ceiling plus one to detect
  overflow. Mandatory discovery or proof overflow fails `capacity_exceeded`
  with no partial result, even if only one activity would match.
  Enforce 75,000 core and 25,000 optional SQL VM steps, five seconds total,
  2 MiB reserved for core, 4 MiB response, 1 MiB optional total, 64 KiB per
  section, 100 rows per page and 900 seconds original cursor lifetime.
  Use bounded set reads; no hidden-row scans, budget reset per activity or
  second allowance at release.
- Reads cause no durable write, external call, work scheduling or cache fill in
  the ledger. Clients still validate contract, selection and query generation,
  reject late pages and clear stale displays. Unknown capability, invalid data
  or a failed page is not an empty calendar. No silent downgrade to a different
  membership rule.
- Require separate capability discovery and versioned request, result and
  cursor contracts before activation. Preserve v1 complete-or-deny reads and
  writes, independent v2 and people v3, local commands and workers as shipped.
  This design does not authorize writes, replace Kinflow's default view or
  claim parity for detail, undated or overdue flows.

## 6. Acceptance examples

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
| Editor of an all-day event or window-due task; separately, a qualifying local-instant target with a prohibited connected write | No positive `schedule.update` for the first two even for title edits. For the last, the same root hint with or without the private blocker; execution still denies the prohibited write atomically. |
| Between assembly and release or between pages: selection changes, grant expires, a new match appears or an out-of-range task becomes unplaced | Discard the stale result in every case, even if the current page would look identical. No merging, partial release or disclosure of the cause. |

### Placement and bounded work

| Case | Required result |
|---|---|
| Dec 12 query; one event runs Dec 11 23:30–Dec 12 01:00, another ends exactly at Dec 12 00:00 | First appears once with original times and Dec 12 occupied. Second is absent. A point at Dec 12 00:00 is included. |
| UTC due window `[12:00,12:00)` inside the range and a timed event with the same equal bounds | Event appears as a point, task appears once unplaced with no time values; coverage incomplete. |
| `Pacific/Apia` view `[2011-12-29, 2012-01-01)`, timed entries on Dec 29 and 31, Tokyo date-only task for Dec 30 | Valid outer boundaries. Both timed entries in date order, then one unplaced task, incomplete coverage. No synthetic sort instant for the skipped midnight. |
| New York daily at 02:30 from Mar 7, 2026, `COUNT=2`; exclude Mar 7, seek directly to Mar 9 | Mar 7 consumed one slot, Mar 8 gap consumed none, Mar 9 is the second and last. No enumeration from inception to determine rank. |
| A civil month crosses a DST shift, with multi-day all-day events and a local due window | Respect civil spans and exclusive ends, actual window instants and differing day lengths. No duplicated row at page boundaries. |
| 101 independently readable active items, only one in range; page sizes 1 and 100 | Both fail `capacity_exceeded` before releasing rows. Pagination cannot bypass the resource ceiling. |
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

### First-consumer trace

At a fixed evaluation instant, use 40 dated activities fitting all budgets,
including a class, an assigned deferred preparation task `part_of` the class,
and an unassigned due task. Put the preparation task and class at positions
10 and 11 in calendar order. Request both §1 sections at limits 50 and 10
in separate queries. After selection/discovery expect one call versus four,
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

### Delivery gates

The operator ratified the reviewed v0.3 semantics, including these selection
bounds and first-consumer cases. The ratified [machine contracts](application-calendar-contracts.md)
define the field allowlists, action/target and evidence predicates, numeric
work limits, cursor and error mappings, fixtures and negative privacy pairs. Before consumer
adoption, prove the last case with an actual consumer request and output trace
as well as backend query-cost tests. Schema conformance alone is insufficient.
