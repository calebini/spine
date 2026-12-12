# Application API: calendar range

Status: Draft v0.1 · 2026-12-12 · SPINE-111. Proposed semantics only.
No new route, registry entry, schema version or client migration is active.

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

## 2. Query and result

The following are logical fields, not wire names to implement against.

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
- For recurrence include the canonical occurrence ID/key, recurrence revision
  and source version. Keep item, series and occurrence scopes explicit. Match
  by identity, never title, displayed day or time. Singleton entries have no
  fabricated occurrence. A moved occurrence retains its canonical identity.

## 3. Placement, overlap and unknown time

Authorize root candidates before expansion, ordering, counts or diagnostics.
Exclude archived items. Apply terminal selection to effective lifecycle,
including occurrence overrides; retained terminal entries are not actionable.
Use [canonical recurrence](recurrence.md), exception precedence and
[timezone compatibility](timezone-compatibility.md), not host defaults, the
operator's home zone or a browser library. Reject ambiguous, nonexistent or
invalid request boundaries. Resolve view midnights independently; a civil day
need not last 24 hours.

For the resulting half-open instant range `[A,B)`:

| Effective fact | Inclusion and placement |
|---|---|
| Timed event with positive duration or task due window `[s,e)` | Include once iff `s < B && e > A`. Preserve the real bounds. An exclusive end at midnight does not occupy that next date. |
| Point task due, event without end, or explicit equal start/end | Include iff `A <= s < B`. Distinguish absent end from explicit zero duration. Never invent a duration. |
| All-day event or date-only task due | Follow agenda's civil-date placement in the view calendar. Preserve the authored date and zone. Intersect the date span, using the exclusive event end date or one civil day if absent. Do not shift the date via UTC. |
| Task with only defer time or no due anchor | No dated entry. Deferral affects a dated task's state, never a second entry. This query is not an undated inventory. |

A local due **window** uses its resolved exclusive bounds, not the date-only
rule. Preserve canonical gap/fold decisions and authored pins. Apply moves,
additions, exclusions, duration/end overrides and lifecycle overlays before
final selection. Never assume a shared series duration covers every instance.
An event starting outside the range and ending inside it is a required result,
including when only an override creates the overlap.

The implementation must prove bounded candidate selection for both ordinary
and exceptional spans. A range query over expressed starts alone, a fixed
lookback or a scan from series inception is insufficient. A possible strategy
is a proven bound for regular spans plus separate bounded selection of all
relevant exceptions, followed by canonical expansion and identity deduplication.
An unprovable search within the core budget fails with `capacity_exceeded`;
it is not a successful empty or truncated calendar.

If a readable item's time itself is unavailable, follow the
[independent time rules](independent-activity-reads.md#42-closed-temporal-availability-union):
return one unplaced core for that item, not speculative occurrences. Do not
reveal a stale due date, hidden source, reason for lost access or claimed range
membership. Do not reconcile on read. A genuinely unscheduled task is different.
An inaccessible task following a readable class does not affect that class.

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

For example, an open standalone task may offer `complete` as a candidate if
the caller can edit it. This says nothing about assigning a particular person.
Series edit rights never imply an occurrence edit. Distinguish unsupported
operations from eligibility not established; neither is an instruction to show
or hide a control. Do not traverse hidden dependents to produce a hint, a
denial reason or an enabled/disabled difference. The actual write may still
fail its [connected-effect checks](independent-activity-reads.md#8-cross-resource-writes-stay-separately-protected).

Return predicates, not triage text. For example, an open task can have
`responsibility_state=unassigned` and `time.availability=unavailable` at
the same time. It cannot then be classified as overdue or on time. A hidden
label does not make an assigned task unassigned. Do not infer a delivery
failure from one failed attempt. This slice does not introduce a triage score,
an overdue-history query or a new definition of lateness.

### Edge scope and disclosure

For each page provide flat, directed `part_of` and `depends_on` edges incident
to its returned roots, with a page-local map of the authorized endpoints
(ID, version, type, title and lifecycle). Include incoming and outgoing edges
once per canonical relation identity per page. Repeated context on another
page must agree. Non-root endpoints are context only: never count or place
them as range results. Do not walk beyond the first hop or issue nested cursors.
For example, a preparation task due yesterday can still be named beside
today's class without being moved to today.

Use the [stored direction](ontology.md) and disclose an edge only when the
edge, both endpoints and all returned facts are authorized. Do not duplicate
inverse aliases. A task pointing to a recurring class is linked to the item;
only separately authorized exact occurrence evidence may associate it with
a particular lesson. A `part_of` link alone proves neither time inheritance nor
responsibility. A client may draw a connector or count **visible** linked tasks,
not assume it knows all preparation work.

No hidden-only link may change an authorized result, hint, count, availability,
capacity signal, cursor or diagnostic. An authorized empty set and only hidden
links look the same. Apply the [optional section rules](independent-activity-reads.md#5-optional-sections-and-disclosure-safe-completeness)
before counting or paging. Never expose a hidden-resource indicator. Where
the complete authorized section exceeds its own budget, return the generic
unavailable section, not a misleading subset. Do not mask an authorization
change or loss of core integrity as missing optional context.

## 5. Consistency, cost and compatibility

- One query, one logical authorized snapshot. Reuse [independent read
  fences](independent-activity-reads.md#7-snapshot-epoch-version-and-pagination-guarantees)
  and people release rules. Before releasing each page recheck current
  selection, epoch, grants and time-based transitions, plus all contributing
  versions, membership, edges and supporting facts. A coarse epoch change
  still invalidates without revealing its cause. Discard changed results;
  never keep a database transaction open between requests.
- Order dated entries by the [agenda ordering tuple](schedule-operations.md#43-entry-view-and-ordering)
  on the actual expressed start/due, not the clipped day. Follow with unplaced
  cores by item ID. One page limit counts both, not endpoint summaries.
  Bind the opaque continuation to contract, ledger/realm, selection and
  identity, authority, normalized query, includes, evaluation instant, zone
  release, authorized snapshot, last stream/key and original expiry. Never
  renew it. Reject changed or invalid continuations; clients discard the chain
  and restart rather than merging old and new results.
- Use the stricter applicable [read bounds](../contracts/trusted-web-read-normalization.v1.json)
  and [people limits](../contracts/people-and-responsibility.v1.json). Charge
  candidate discovery, expansion, permission checks, optional work, release
  checks and serialization against one request budget. Reserve core capacity.
  Max 100 rows per page, 4 MiB response, 1 MiB optional total, 64 KiB per
  section, five seconds per request and 900 seconds original cursor lifetime.
  No budget reset per activity. Use bounded set reads; no hidden-row scans.
- Reads cause no durable write, external call, work scheduling or cache fill in
  the ledger. Clients still validate contract, selection and query generation,
  reject late pages and clear stale displays. Unknown capability, invalid data
  or a failed page is not an empty calendar. No silent downgrade to a different
  membership rule.
- Require separate capability discovery and versioned request, result and
  cursor contracts before activation. Preserve v1 complete-or-deny reads and
  writes, independent v2 and people v3, local commands and workers as shipped.
  This draft does not choose a route number, authorize writes, replace Kinflow's
  default view or claim parity for detail, undated or overdue flows.

## 6. Acceptance examples

| Case | Required result |
|---|---|
| An authorized class, and a private pickup following it | Class and occurrence facts match the no-pickup case. No extra lookup, hidden count, changed hint or explanation. |
| An authorized pickup whose required source is inaccessible or stale | One unplaced task, incomplete time coverage, no stale time, invented occurrence or overdue claim. |
| Dec 12 query; one event runs Dec 11 23:30–Dec 12 01:00, another ends exactly at Dec 12 00:00 | First appears once with original times and Dec 12 occupied. Second is absent. A point at Dec 12 00:00 is included. |
| An earlier recurring start overlaps only because its end was overridden; another instance moves in, a third is excluded | Include the first two exactly once with correct identities and effective facts. No fixed lookback or client-side expansion. |
| A civil month crosses a DST shift, with multi-day all-day events and a local due window | Respect civil spans and exclusive ends, actual window instants and differing day lengths. No duplicated row at page boundaries. |
| No active assignees; active assignee without label access; unavailable role section | Respectively unassigned, assigned without a name, and no determination. No directory lookup by the consumer. |
| One task is part of a series, another depends on it; endpoints cross pages | Each page's links are usable alone. Direction survives; no guessed occurrence, extra calendar member or inferred binding. |
| A root edit hint is positive, but a connected write is inadmissible | The hint discloses no private blocker. The existing command still denies without partial effects. |
| First page has only dated rows, last has an unplaced core; selection changes, grant expires or a relevant appointment moves between pages | Without a change, coverage is incomplete from page one. With a change, reject the stale chain, never assemble mixed results. |
| Optional section overflow versus unprovable core overlap | First preserves the dated result with safe section unavailability. Second fails, never claims complete coverage. |
| 40 independent dated activities fitting one page and budgets; then the same query at a smaller limit | After selection/discovery: one calendar call, then only page calls in the smaller-limit case. Same facts and order. Zero catalog, per-item, per-occurrence or relationship follow-ups. |

Before ratification settle the bounded overlap proof for each supported time
shape and the minimum optional context for the first consumer. Before coding,
publish field allowlists, action/target and evidence predicates, numeric work
limits, cursor and error mappings, machine fixtures and negative privacy pairs.
Prove the last case with a consumer request trace as well as backend query-cost
tests. A conforming schema alone cannot show that the view became simpler.
