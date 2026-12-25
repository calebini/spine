# 0008 — Put application queries and commands in Spine, presentation in clients

Status: Accepted — application API boundary v1.0.0, ratified 2026-12-12 (SPINE-111).
This decision governs queries and commands. The first accepted use case is a
read; ratifying the architecture does not activate a route or authorize writes.

> **Applicability (2026-12-24):** The boundary remains accepted. The
> calendar example below records the original v1 design. For new calendar
> work use the [Calendar v2 draft](../application-calendar-scalability.md).
> SPINE-112 supersedes that example, not this decision.

## Context

Kinflow's original Plan view enumerates items, loads schedules individually and
joins them to agenda pages. Every client repeating this work must decide which
versions agree, how recurrence affects placement and what missing data means.
Even one request can have a different problem: the old complete-or-deny read
could hide a readable Science class because a pickup task was inaccessible.

[Independent activity reads](../independent-activity-reads.md) addressed that
authorization problem. The [people successor](../people-and-responsibility.md)
added scoped role facts. Reuse those guarantees. Neither the number of HTTP
requests nor the strength of sign-in determines what a caller may see.

## Decision

**Spine determines what is true, what is permitted and how things are related.
Clients decide how to present those facts and collect intent.**

Add a client-neutral application boundary **inside the existing Spine backend**.
It supports use-case queries and, where useful, mutations. Start with the
[calendar range query](../application-calendar-view.md). This is not a new
process, datastore, identity system, generic query language or replacement CLI.
The same contract should make sense to a browser, mobile client or agent with
equivalent admission. It must not depend on Kinflow's screens or navigation.

- **Queries** return enough authorized facts to complete the stated use case in
  one logical request, allowing bounded continuation. Spine owns selection,
  joins, domain calculations, consistency and explicit limits. Reuse internal
  operations within one bounded read snapshot; do not loop over HTTP endpoints,
  shell out, or substitute one unbounded server query per row for client fan-out.
- **Writes** reuse the existing admitted command when it already expresses the
  intent. Add a composite only for a demonstrable orchestration gap. It must
  have explicit intent, omission/clear semantics, version and authority checks,
  idempotency, protected replay and one atomic outcome under the
  [existing transaction boundary](../STORAGE_ATOMICITY_SPEC.md). Never chain
  independent commits or treat a returned view as a write request. A refreshed
  view is separately authorized; failure to refresh cannot undo a commit or
  justify repeating it under a new command ID.
- **Clients** validate the negotiated contract, preserve command IDs on retry,
  reject stale selections/pages, and own formatting, interaction, accessibility
  and navigation. They may group or draw returned records. They must not infer
  permissions, reconstruct missing domain facts or repair incomplete results
  with weaker reads.

## Three invariants

1. **Capabilities are scoped facts.** An `allowed_actions` entry names the
   operation, target (item, series or exact occurrence), applicable version
   and what the check establishes for this caller. A root-level eligibility
   hint is not proof that a particular edit, assignee or connected effect
   will be admitted. Unknown is not denied. Never return button flags, expose
   private blockers through a hint, or accept a hint as authority. Every write
   rechecks the full operation at execution.
2. **Attention is derived from evidence, not prose.** Return typed facts with
   scope, availability and an evaluation instant when time-dependent. A complete
   current assignee set with no active assignee can establish `unassigned`;
   an empty self-only view cannot. Unavailable time cannot establish overdue.
   One failed attempt does not establish final delivery failure. Spine does
   not choose copy, icon, urgency colour, card type or display rank.
3. **Relationships are directed facts, not layout.** Release only authorized
   edges and endpoints. Supply the facts needed to present each edge in the
   same result. A task `part_of` an event need not follow its time; a series
   link does not identify a particular occurrence. No UI tree, transitive
   grant, invented inverse row or implied completeness beyond the stated scope.

## Alternatives and costs

Keeping all composition in clients saves a backend contract but duplicates
domain logic and forces cross-request reconciliation. A Kinflow-only proxy
adds another deployment and still cannot establish a ledger snapshot from
independent calls. Changing existing responses in place breaks pinned clients.

The chosen boundary costs Spine another contract to test and maintain. Add a
projection only where it removes real client work; prefer an existing response
when sufficient. Publish new semantics separately, with bounded cost, privacy
and compatibility tests. Do not silently widen existing web routes, grant
trusted-local privileges to a client, or move the worker behind this API.
