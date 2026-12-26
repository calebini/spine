# Calendar range v2 — wire and verification companion

Status: **Candidate · SPINE-112 · 2026-12-26.** Source only. [Ratified
design](application-calendar-scalability.md) and [storage](application-calendar-storage.md)
govern. No runtime declaration, public activation, v1 modification or
change to independent reads. The candidate must be ratified separately.

## Admission

The [registry](../contracts/application-calendar.v2.json) is a closed pair,
not a wildcard or extension of /api/v2/. Use its two literal paths and
methods only. Validate [transport and errors](application-calendar-scalability.md#admission-and-discovery)
before domain evaluation. Discovery returns only the capability inside
the selected-identity success wrapper, never source configuration.
Apply the [shared identity encoding](../contracts/trusted-web-read-cursor.v2.json).
Foreign Host/Origin or oversized requests override the HTTP status for
invalid_request, not the generic error body. The cursor's authenticated
request binding precedes comparing the live guard.

Validate the registry-selected [schemas](../contracts/schemas/application-calendar-v2/request.schema.json)
as Draft 2020-12 with local URI resolution only. Reject duplicate keys,
invalid Unicode, noncanonical scalar encodings, control characters in
IDs and suffix newlines in constrained tokens. Assert Gregorian date,
second-resolution UTC date-time and zone-free spine-local-date-time.
The local types document specializes the reached shared read definitions
with absolute pattern endings, not new timezone or anchor semantics.
Reuse the managed [people projection](../contracts/schemas/people/types.schema.json)
without widening its authority. A successful schema match is necessary,
not sufficient: check dates, concrete release and both unique midnights,
1–31 civil days, page size across both arrays and every semantic invariant
below. No normalization before rejecting duplicates.

## Result invariants

Apply [§3](application-calendar-scalability.md#root-and-occurrence-facts)
including exact overlap, parent lifecycle, effective occurrence facts,
defer and original-vs-expressed bounds. A due window must have positive
duration; JSON shape alone cannot compare instants. Use the complete
ordered range, **not** page membership, for coverage, uniqueness,
context computation, proofs, digest and resume validation. Never expose a
guessed placement for a root with missing required time. Preserve
non-disclosable sources as the generic state only.
Enforce singleton identity and per-root occurrence selector uniqueness
independently of complete sort-key uniqueness. Compare entire sections
for every repetition of the same (item_id, current_version) across pages.

The normalized include array is a sorted set. All cores have exactly
the three section keys. Check role projection ID/type/version against
the parent; sort and check unique associations and exact subject union.
Do not infer responsibility from missing context. Evaluate requested
sections in the governance order. For every available linked section
compute the exact incident set with [independent edge and endpoint checks](application-calendar-scalability.md#edge-scope-and-disclosure).
A binding neither grants nor suppresses its bare edge. Sort and deduplicate
the page union, include exactly its endpoints, and preserve the original
direction. Repeated facts agree, except that a root occurrence title
can differ from its current parent summary. Projects and collections
occur only as summaries with explicit null detail, never dated or
unplaced roots. Omit inaccessible facts; a structurally invalid authorized
hit is an admission failure, not a null-detail fallback.

## Continuations and private proofs

[Cursor rules](../contracts/application-calendar-cursor.v2.json) and
[§8](application-calendar-scalability.md#query-identity-and-continuation-proof)
bind one query, full snapshot and proof family. Use the exact API and
snapshot tags; an absent guard becomes null only in the preimage. Bind
the requested limit. Verify canonical encoded bytes, MAC and closed
payload, times, selection, guard and family before resuming after the
exact **nonfinal** complete last key. A missing or final position gives
`access_changed`. An impossible timestamp order (including a non-null
deadline at or before authorization evaluation) is `invalid_request`
before checking current validity. No clock renewal. Check deadlines after waits.
No family on an initial terminal result. Never log or send private proof
evidence. The public test key cannot be a deployment key.

One assembly per request; one independent fresh targeted disclosure
check before **every** release. No second placement or neighbor discovery
at release. An intervening ordinary edit does not alone forbid a safe
buffer. On the next request reassemble at the original evaluation time
and compare full authorized result plus private dependencies. A hidden-only
change or unrelated rename alone is not a fence; an epoch change is.
Never compare only the current page or reuse old proofs after replacement.

## Resource contract

[Governance v2](../contracts/application-calendar-governance.v2.json)
is a versioned **Calendar-only** composition over the shared read and
people ceilings. It supersedes the shared aggregate proof rule only for
this result tag; existing consumers retain it. Count distinct proven
facts within a phase, current directory memberships in addition to
non-self label proofs (even redacted), repeated executions as SQL work,
and resolved IDs by request union. Never borrow or reinitialize budgets.
Apply [§7](application-calendar-scalability.md#7-charge-work-not-inventory)
and the [physical gates](application-calendar-storage.md#72-remaining-proof-gate)
before spending. Test cumulative optional costs plus reservations for
both phases strictly below their interrupt thresholds during assembly.
If either fails, refuse that optional scope. Once admitted to evaluation,
charge required proofs before standalone byte refusal, even if an ID
byte lower bound already exceeds the ceiling. Proof overflow or a failed
required release check withholds the page. Pack the longest fitting prefix:
measure standalone scope with its full map first, then page sections
with deduplicated map and actual token. Do not assume monotone size.

## Evidence and handoff

The [manifest](../contracts/application-calendar-fixture-manifest.v2.json)
enumerates complete bodies, placement fragments and computed vectors.
The [offline checks](../tests/test_application_calendar_v2_contracts.py)
verify a four-page chain, a separate single-page query and empty default,
including full graph, stream crossing and independent hashes. The chain
and single-page examples share the populated state. The minimal request
uses an independent empty synthetic ledger state; toggling includes or
omitting a guard cannot remove roots. Other cases:

- Release changes are [field, replacement, fresh release, continuation].
  A changed result alone models an ordinary edit with proof retained.
  Guards are [original, echoed, live, outcome]; deadlines use the signed
  examples. Release races give the first established fact, potential
  proof demand and exact denial. Compare known epochs before expanding
  rights. Negative pin loss here changes fresh placement to unplaced on
  continuation; the result changes, **not** a persisted miss-only guard.
  These are decision witnesses, not a permission engine.
- Proof cases are [assembly, release, resource union, outcome]; links
  [roots, owner keys, grant-only IDs, seeks]. Meter cases are prospective
  [core, optional assembly, optional release, outcome] at assembly
  preflight (cumulative totals including the proposal). Consumption
  cases use the same columns for inclusive hard-ceiling arithmetic
  only, not admission, actual samples or permission to interrupt.
  Scope checks give prior proofs, distinct non-self IDs, four-byte
  scalars per ID and outcome; other checks fit, no extra memberships.
  Pages isolate the byte ceiling; privacy pairs are paired activation
  scenarios, not simulated SQLite measurements.
- The [pins](../contracts/application-calendar-pins.v2.json) identify
  exact source inputs, not an installed package or qualification. Before
  activation require parity with packaged bytes, exact declarations,
  all discovery, selection and rejection cases and the [release matrix](application-calendar-scalability.md#gates-before-activation).
  No fallback or dual registration. The ownership prerequisite is a
  separate writer boundary, never an owner parameter on these reads.
