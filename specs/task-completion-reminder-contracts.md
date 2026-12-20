# Task-completion reminders: machine contracts

Status: Ratified package `spine.task-completion-reminders.v1`
(SPINE-105), 2026-12-01, for the [v1.0.0 logical design](task-completion-reminders.md).
The schemas, fixtures and offline checks reviewed through Spine commit `853a2f3`
are the implementation baseline. Schema 23 implements the explicitly selected
trusted-local successors; the web and notification-profile surfaces are unchanged.
The [manifest](../contracts/task-completion-reminder-fixture-manifest.json) maps
each command to its exact JSON Schema Draft 2020-12 request and success-response schema.
The request fixture envelope selects the command; only its `request` object
is the CLI input. Response fixtures are whole command outputs.

**Draft machine amendment.** The operator ratified the [logical design](task-completion-reminders.md).
The proposed restoration and admission contracts and the
[grace contract](#proposed-grace-contract) still require separate ratification. The selectors and rules below describe the ratified baseline
unless marked proposed. Its schemas, preimages and receipts remain frozen.

## Trusted-local selectors

| Command | Request | Success response |
| --- | --- | --- |
| `reminder.create/edit/disable` | `spine.notification-schedule-authoring.v3` | `spine.notification-schedule-authoring-response.v3` |
| `notification.opportunities` | `spine.notification-opportunities.v2` | Same |
| `notification_work.materialize` | `spine.notification-work-materialize.v2` | Same |
| `schedule.create` | `spine.schedule-create.v5` | `spine.schedule-create-response.v5`, receipt v5 |
| `schedule.update` | `spine.schedule-update.v5` | `spine.schedule-update-response.v5`, receipt v5 |
| `schedule.show` | `spine.schedule-show.v3` | Same |

These selectors cover the task-lifecycle use case, not an upgrade mandate for
finite-only callers. Parent field references retain their published shapes.
Finite siblings use their own frozen normalizers. The new kind is **not** added
to profiles, public web registries, recurring-task templates or older unions.
Direct creation and edits that replace timing carry the full nested v3
`notification`; omission of the cutoff in a timing replacement removes it.
The returned policy shows the effective timing; disable does not erase it.
Only authoring is implied by the direct receipt. A bounded composite owns its
own selection, work, audit and receipt; it does not execute child commands.

## Validation and evidence

In addition to structural checks, compare UTC instants as instants, require
cutoff strictly after start, and validate active standalone/open task, route,
current version and intent ancestry against authoritative state. Count active
lifecycle intents on the **resulting** task, not just the request array.
Timed create rejects recurrence even when specified inside `scheduled_time`.
Lifecycle reminders use ordinary presentation only. On attempt, the [title-only
renderer](notification-rendering.md#task-lifecycle-branch-schema-23) applies to
timed and undated tasks alike. The successor schedule read accepts its distinct
rendering evidence as well as existing timed evidence; the older response
schemas are unchanged. Resolve each update
presentation selection against its exact policy ID; reject a definition for
a lifecycle policy atomically. Finite siblings retain their presentation rules.
An expired but active intent still counts. Authoring two policies and choosing
one later is not a successful partial outcome. A time-free task may be created
with its policy but no bounded materialization. No artificial due instant appears
in the result. Honor existing command-specific replay, conflict and validation
precedence. Composite replay returns the original selection, clock, classifications,
and receipt, without evaluating again. Only the outer effect becomes
`schedule_create_replay` or `schedule_update_replay`; never store that
discriminator as the receipt effect. A failed fresh mutation persists nothing.
The optional `dry_run` marker belongs only to a hypothetical fresh result:
a replay of a persisted receipt cannot carry it.

The materializing clock fact reports the supplied instant, trusted sample
taken under write serialization, effective floor, and selected opportunity IDs
in selection order. The floor applies to **new lifecycle work only**. A finite
sibling retains its own evaluation rules. Cleanup compares the serialized
trusted UTC sample to the exclusive dispatch end, independently of selection
and the caller's evaluation time. Compare the combined selection to
the composite limit before any writes. Returned work IDs are unique; created,
retained and cancelled sets are disjoint. A cancellation-only result needs
nonempty cancellation evidence and no new or retained work. An explicit receipt
and an idle automatic cycle are not interchangeable; the latter writes nothing.
Dry runs describe the hypothetical result without storing a receipt or reserving
work. A later commit samples independently.

For direct and automatic materialization and composite reconciliation,
order each created, retained, cancelled and protected-stale work-ID
array lexicographically by the full work ID, including cancellations
outside the selected page and across versions. Persist that order in
the owning receipt. Compatible replay returns the stored arrays.
Selected opportunity IDs, protected-slot witnesses and opportunity/work
pairs keep their existing opportunity order.

**Direct materialization v2.** An explicit `notification_opportunity_ids`
array must contain one to `limit` distinct, nonempty IDs. Invalid arrays
fail with `invalid_request` on that field. For a fresh request, match the
IDs against the first bounded actionable page as specified in
[design §3](task-completion-reminders.md#3-rolling-expansion-missed-slots-and-dispatch).
If any or all are absent, return `semantic_conflict` on the same field.
This error has no `selected_notification_opportunity_ids`, `creation_clock`,
`effect` or `command_receipt_id`. It cannot produce a partial success or
`notification_work_zero_selected`. On success, both selected-ID lists
contain exactly the requested IDs in page order. Compatible replay uses
the stored selection without rechecking page membership.

**Protected selections.** After applying the applicable selection rules and
opportunity limit, a successful result classifies each selection exactly once.
Map it to created or retained work, or report a protected obsolete predecessor at the
same logical slot. The latter still counts toward the opportunity limit, not
the work count. Never report its predecessor as retained or as newly delivered.
The required clock array `protected_slots` records such selections in selection
order, once per opportunity, as `{notification_opportunity_id, predecessor_work_instance_id}`.
The predecessor identifies existing in-progress work or work with attempt
evidence; if several qualify, report the lexicographically first qualifying
work ID as the witness. It does not authorize retry or assert a successful send.
The clock's selected IDs include both classes. Persist both lists with the owning
receipt for replay. Dry-run evidence is hypothetical.

- **Direct materialization:** the outer selected IDs equal the clock's list.
  With no created or cancelled rows and any protection, the effect is
  `notification_work_selection_protected`, changed=false (no audit); unaffected
  retained rows may coexist. Creation and reconciliation keep their existing
  effects when work changes. With only cancellations and no created/retained
  rows, use `notification_work_cancelled_only` even when every selected slot
  is protected. Zero-selected and all-retained cannot hide protected slots.
  A fully covered or protected automatic scan is not a reason to write an idle receipt.
- **Composite:** `materialization.opportunity_work` contains only real current
  work mappings; those IDs and the protected opportunity IDs partition the
  receipt's selection. Counts describe the full selection and actual mapped
  work respectively. Bounded update with every selected slot protected reports
  `completed_all_protected`, positive opportunity count, zero work count, empty
  work arrays and opportunities expanded; its work phase reports reconciliation
  or none, never materialization. If some slots do map to work, use the usual
  materialized state and report the protected remainder in the clock. Update
  reconciliation reports obsolete protected work under its existing classification.
  A fresh task create has no predecessor and its protected list is empty.
  All bounded update states report opportunities expanded, even when none
  were selected. Reconciliation may cover work outside the requested range;
  do not use the size of its work lists as the bounded work count.

Opportunity paging retains the [notification cursor bindings](notifications.md#6-late-handling-density-and-bounded-evaluation),
including item/version, selected policy IDs and hashes, explicit evaluation,
range, filter and last ordering tuple. Bind the successor selector and each
family's versions. Do not use a moving wall clock as read-cursor input.
A stale cursor fails, rather than silently restarting or returning a partial page.
Frozen item/schedule reads must check representability **before** include filters
and detail limits; when incompatible return only the version error, directing
the caller to the successor read. An ordinary finite-only version remains readable.
Requested policy, work and attempt sections each require their array, total,
limit and truncation flag even when the limit is zero. At zero limit, return
no detail rows; the truncation flag is true exactly when the total is positive.
In mixed readback preserve each policy's target, schedule and late-handling
branch. Only lifecycle policies require `repeat_while_open` and `skip`.
A finite `once` may retain `deliver_within` with its `grace_seconds`.
Cancelled lifecycle work shows its persisted applicable notification cancellation
reason. Do not infer this reason from the task's current state. Occurrence/due-binding reasons do not apply.
Terminal lifecycle opportunities cannot be actionable; preserve the owning
notification contract's first-failed-predicate reason ordering. A disabled
policy takes precedence. Otherwise an archived shell reports `item_inactive`,
and an active shell with a completed or cancelled task reports `task_not_open`.
These constraints do not change finite reminders.

## Identity and replay

Use [canonical JSON and notification derivations](notifications.md#3-canonical-notification-policy).
For new lifecycle intent, version-scoped schedule and version-scoped policy IDs,
retain the field lists, creation-token mapping and prefixes in notification §3;
use the corresponding `.v2` derivation tag, contract and normalization v2,
and canonical JSON v1. An existing continuing intent keeps its original ID
and creation facts. The command receipt always belongs to the real command.

The [computed vectors](../tests/fixtures/task_completion_reminders/contracts/identity_vectors.json)
give exact canonical UTF-8 preimages, SHA-256 digests and result strings for
the schedule hash, slot, opportunity and work. Hash target/schedule/skip but not
route or due time. A slot identifies its cadence and nominal instant; an
opportunity also identifies its task, continuing intent, target and schedule hash.
For work, bind the opportunity, delivery target and `work_origin_policy_id`:
the first policy row in the uninterrupted chain of equivalent active timing,
recipient, channel and route for that intent. Prove the chain by exact ancestry.
An unchanged version copy keeps the origin. A semantic edit starts a new
origin; a subsequent reversal starts another. Neither restart, horizon nor
replay creates a new origin. The equivalence also requires the same resolved
route binding under existing notification freshness rules.

Retention and retry require that uninterrupted origin, even across direct
edits with no intervening materialization. At a shared instant, a cutoff
change or a change and reversal makes work from an earlier origin stale.
Reconcile unstarted work under §4 of the design. Keep attempted or
in-progress work from earlier origins protected and omit it from current mappings.
An authorized retry under unchanged semantics uses its original work ID.

A work ID is not a second entitlement to send. The logical slot is the same
task, proven continuing intent and nominal instant. Serialize the decision
across all revisions: preserve cancelled history; allow at most one runnable
replacement for an eligible instant with no protected predecessor. Any durable
attempt, positive attempt count or in-progress predecessor bars new work for that
slot. Revalidate at attempt start, not just during planning. No change to v1 IDs.

### Same-policy route restoration

The v2 work preimage identifies the root of each exact (opportunity, target,
policy origin) chain. Policy equivalence here concerns the policy binding.
Temporary loss of target actionability does not end policy ancestry. An
explicit change of binding still starts another v2 root, even on reversal.

**Schemas 23–25.** With no intervening cancellation, retain equivalent work.
After a committed unstarted routing cancellation, a fresh selection requiring
a replacement in the same chain cannot be stored. Fail the owning command
atomically with `environment_failure` on `work_instance_id`. The scheduler
records a materialization failure in the cycle result and the worker reports
unsuccessful reconciliation. Do not classify this as retained or protected
work, issue a success receipt or consume the cancelled row. The failure does
not invalidate earlier receipts. These rules apply to the conflict in design
case 17, after checking the creation floor, actionability and protected slots.

### Proposed successor selection and admission

These schema 26 rules apply to both lifecycle branches in
[design §4](task-completion-reminders.md#proposed-successor-rules-for-both-lifecycle-policies),
including existing selectors for `skip`. Before automatic discovery or
fresh actionable selection, exclude a nominal instant if the same task
and proven continuing intent have a committed `notification_slot_missed`
at that instant or a succeeded attempt linked to a strictly later slot.
Compare nominal `eligible_at_utc`, independent of attempt or commit order.
Match across schedule hashes, routes, origins and both late-handling
branches. Recheck under serialization at creation, cleanup, retry scheduling
and attempt start, and at selection and lease. Preserve attempted history.
Exclusions consume no opportunity limit or protection entry.
The v2 explicit-ID conflict and atomicity rules apply
equally to v3. If all slots are excluded, use the normal empty selection
or cancellation-only effect as applicable. Preserve mandatory cleanup,
no-op suppression, virtual reads and replay.

For automatic lifecycle materialization and cleanup, verify the current
worker interval through commit. Sample trusted UTC under serialization
before deciding expiry or a recovery miss. An unavailable sample or one
before activation invalidates the interval and fails the affected write
with `environment_failure` on `creation_clock`. Roll back the transaction
including any cancellations and receipt. Discard its selections. Require
reactivation and a fresh sample before resuming. Apply the same invalidation
at selection and attempt admission and deny the claim. A caller's evaluation
time cannot replace a missing sample. Direct and composite writes keep their own
serialized clock checks and cannot establish worker recovery misses.

A worker claim is provisional and binds the interval, work ID, prior
attempt count and stored retry time, including absence for a first send.
It grants no external authority. Leave committed work and readback
unchanged. At admission under serialization verify the same interval
through commit, require the row still eligible with those exact facts,
sample trusted UTC and recheck all applicable gates. Atomically transition
to `in_progress`, increment once, clear `next_attempt_at_utc` and insert
the distinct `started` attempt and immutable rendering. Never commit a
lease-only transition for this path. On failure roll back the entire
claim. Only a fresh selection can use a surviving eligible row. Existing
in-progress or unresolved rows, including those from before upgrade, are
never reset. This does not authorize recovery after a committed start.

### Worker clock diagnostic

**Proposed for both lifecycle branches.** On failure to activate for
lack of trusted UTC, or clock invalidation of an active interval, emit
the following closed facts to the worker's bounded operational log.
The [draft package](../contracts/task-completion-grace.draft.json)
defines the `worker_clock_diagnostic` schema separately from the command
patches. For example, a clock correction during selection produces

```json
{"event":"notification_worker_clock_invalid","phase":"selection","cause":"before_activation","reactivation_required":true}
```

Use the phase that sampled the clock. Allowed values are `activation`,
`materialization`, `cleanup`, `selection`, `attempt_admission` and
`outcome_commit`. A shared sample for materialization and cleanup uses
`materialization`. Use `clock_unavailable` for missing, unreadable or
invalid UTC and `before_activation` for valid UTC earlier than the
interval's activation. Initial activation has no earlier bound.

Report the first failure per phase per worker cycle, even with no
materialization write, no returned work or a rolled-back claim. Emit
outside the ledger transaction. If the operational log is unavailable,
try stderr once. Never create ledger evidence or retry a send to report
the failure. An ordinary handoff, stale selection or healthy empty queue
creates no such event. Retain the existing command failure and worker
reconciliation result where applicable. Tickerd still owns health.

### Same-policy route restoration (proposed amendment)

**Successor capability only, design case 18.** This amendment replaces the
same-chain storage failure above. It is inactive on schemas 23–25.
For automatic planning, a replaceable cancelled tip leaves the slot
uncovered under notification §9.1. Use the same rule for direct and
composite selection and automatic revalidation.

Under the serialized write, resolve the exact current descendant and check
the logical slot across all origins. If the chain has a current row, retain
its ID subject to normal freshness and retry rules. Only a tip cancelled for
`notification_routing_changed` with zero attempts and no attempt row can
source a replacement. Recheck actionability, the applicable §3 or §7
creation rule and protection.
Use the same canonical v2 work fields and values, replacing only
`derivation_version` with `spine.notification-work-instance-id.v3` and adding
`source_work_instance_id` equal to the cancelled tip's ID. Retain the
`work_instance_` prefix and SHA-256. Persist that FK with generation kind
`work_instance`, no separate source ref and the current exact policy ID.
Never choose by timestamps or row order. A subsequent outage links to the
last replacement. Reject missing, conflicting or unproved lineage. At
selection and attempt admission verify identity, source and slot protection
again, excluding the current work from its own predecessor check. A compatible
receipt replay returns its historical IDs even after further cancellations.

**Invalid lineage.** Fail with `environment_failure` on
`notification_policy_id` if exact policy descent cannot be proved.
With valid policy ancestry, a broken source link, fork, cycle or wrong
derived work ID fails on `work_instance_id`. An empty chain permits an
initial root. Valid attempted work is protected. Neither is damage.
Roll back the entire fresh command, including sibling changes, with no
success receipt or audit. Automatic planning reports the affected
`item_id`, operation `materialize` and the same error. Reconciliation
reports `ok=false`. Never treat the damaged chain as covered or start an
attempt from it.

**Storage boundary.** Schemas 23–25 make the whole tuple unique even for
cancelled rows. Changing the digest alone cannot work. A separately versioned
successor must retain uniqueness for roots, enforce one child per cancelled
source, keep the existing runnable-slot constraint and protected-history
trigger, and reject mismatched or attempted sources. Preserve all predecessor
rows and receipts. Verify the old catalog and reject unexpected lifecycle
source links before changing indexes. Verify the successor catalog and ledger
inside the same exclusive transaction. Roll back fully on failure. The offline
candidate starts from schema 25 and uses 26 provisionally, pending review and
allocation. Earlier ledgers must follow the ordered migrations through 25.
Schema 25 and older writers must reject the successor. Before an operator migration stop
writers and verify backup and restore. After commit, binary rollback alone is
unsafe. Restoring a pre-migration backup loses subsequent writes and requires
reconciliation of any external sends before resumption.

## Proposed grace contract

**Source-only draft** `spine.task-completion-reminders.v2` for
[design §§7–8](task-completion-reminders.md#7-proposed-delivery-grace).
The [draft package](../contracts/task-completion-grace.draft.json)
includes the [worker clock diagnostic](#worker-clock-diagnostic) and
RFC 7396 JSON Merge Patches on the three named, digest-pinned resources
of the ratified package. Apply each to a copy, resolve relative references
within the draft namespace and reuse the unchanged title-rendering schema.
The [offline checks](../tests/test_task_completion_grace_contract.py)
assemble and validate these copies. No live command accepts these selectors.

| Trusted-local command | Proposed request | Proposed success and receipt |
| --- | --- | --- |
| `reminder.create/edit/disable` | `spine.notification-schedule-authoring.v4` | `spine.notification-schedule-authoring-response.v4` |
| `notification.opportunities` | `spine.notification-opportunities.v3` | Same |
| `notification_work.materialize` | `spine.notification-work-materialize.v3` | Same |
| `schedule.create` | `spine.schedule-create.v7` | `spine.schedule-create-response.v7`, receipt v7 |
| `schedule.update` | `spine.schedule-update.v6` | `spine.schedule-update-response.v6`, receipt v6 |
| `schedule.show` | `spine.schedule-show.v4` | Same |

These are proposed identifiers. Create v7 extends the task-completion v5
branch. Subject-timezone v6 remains independent. Preserve the baseline
request and response fields except as specified here. An old selector
that cannot represent the inspected policy or perform a fresh mutation
against it fails with `unsupported_contract_version` on `contract_version`
before filtering or writing. Older selectors still reject newly supplied
unsupported shapes. A compatible prior receipt replays under its original
contract before current-state checks. Stale cursors cannot cross selectors.

For `schedule.show`, check the inspected policies **and** all authorized
item-linked work across versions and its attempts in the same snapshot,
before include filters, detail limits or truncation. Require
`spine.schedule-show.v4` for a current lifecycle grace policy or any
work originally bound to lifecycle grace, including unattempted work and
all its delivery history. This holds even after a change to `skip`.
Under an older selector return only
`unsupported_contract_version` on `contract_version` identifying v4.
Use a ledger existence check without fetching extra details. Preserve
older reads when the current policies and delivery history are
representable. Finite `deliver_within` alone never requires v4.

### Grace policy and identity

Direct authoring, full timing replacement and composite lifecycle additions
require an explicit late-handling choice. Accept unchanged `skip` or
`{"kind":"deliver_within","grace_seconds":"21600"}`. For lifecycle grace
only, require canonical positive decimal seconds through `31557600`, the
maximum cadence. Longer values cannot extend any slot. No implicit default,
number, fraction, sign, leading zero, null or extra field. Preserve the
existing finite union including zero grace. Show each actual branch,
including on disabled policies. Opportunity and policy reads never authorize
an attempt.

For grace use `spine.notification-schedule.contract.v3` and
`spine.notification-schedule.normalization.v3`. Use the baseline fields and
prefixes with these version constants and `.v3` derivations for new intent,
schedule hash, schedule ID, policy ID and opportunity ID. Hash the entire
normalized late-handling value. Changing grace changes the policy hash
and opportunity ID. Sending late or retrying under a given policy never
changes either. Preserve the cadence-only slot key and
the v2 work-root and v3 restoration-child preimages **including their
existing version constants**. The opportunity already binds the new hash.
Retain canonical JSON v1. A continuing intent keeps its original identity.
Grace changes start a new origin. Equivalent copies keep the origin and
its trusted `origin_effective_at_utc`, sampled once during serialized
authoring, returned on the stored grace policy and excluded from caller
input and identity. A dry run reserves no effective time. Finite and
lifecycle skip keep their v1 and v2 normalization respectively, even
through the new selectors.

### Bounded selection and clock evidence

For opportunity reads use the explicit evaluation instant in place of
trusted time for the §7 projection. Include the latest due grace slot
only within its window, together with future slots in range. Require
`eligible_at_utc >= origin_effective_at_utc` for both sets before merging,
ordering, limiting or resuming a page. An earlier evaluation never rolls
the current policy back. Retain the normal actionability and cursor rules.
Fresh materialization also excludes slots barred by §4's durable success
or missed-slot evidence before forming the actionable page. Apply the
same exclusions to explicit IDs and automatic discovery. A read cursor
is never evidence that work is still admissible.
For fresh writes sample after acquiring serialization. Use the same
sample for new-origin time and bounded creation in a composite. If the
clock is unavailable fail the write with `environment_failure` on
`creation_clock`. Apply the ordinary creation floor to slots strictly
after trusted UTC. For the automatic planner, extend the lower bound to
the due slot. If that would exceed 366 days, select the due slot alone
over `[T, T + 1 second)` for that intent and resume the normal horizon
within the budget. Keep finite siblings on their own evaluation windows.
Count recovery against existing budgets. A covered due slot cannot
monopolize a page or generate repeated no-op receipts.
When the due tick changes, discard stale recovery hints and recompute
before persisting. Keep both the planned range and the supplied planner
`evaluated_at_utc` fixed, including for a separate one-second recovery
page. Reclassify a former due tick later than the new trusted sample as
future work. Apply the original supplied instant in the creation floor
below. A changed due tick outside that page waits for
the next fresh automatic sweep. Never advance the recovery cursor past
it, enlarge an in-flight range or issue an idle receipt. Preserve in-range
finite selections and independent cleanup. Capacity limits and deferral
never establish exhaustion.

Direct v3 explicit IDs must all occur on the resulting first actionable
page, including any due recovery. Preserve the v2 error and atomicity
rules. Combined composite completeness includes the eligible recovery.
The materializing `creation_clock.effective_floor_utc` stays the maximum
of range start, supplied instant and trusted sample. It bounds future
creation and ordinary skip work. For a selected grace opportunity below
that floor (`T < effective_floor_utc`) require exactly one `creation_clock.recovery`
object with `notification_opportunity_id` and nominal `eligible_at_utc`.
Omit it otherwise. Its ID occurs once in the ordered selection, even if
retained or protected. This includes an on-time slot when only the
supplied instant puts it below the floor. Never synthesize this evidence
for an existing retry outside the page. Store and replay it unchanged. Recovery
adds no command, effect, delivery assertion or independent receipt.

### Retry evidence and authority

Use the [attempt ledger](ontology.md#93-side_effect_attempts) and
[existing provider key](compatibility.md#11-openclaw-delivery-idempotency).
The outcome facts below are proposed meanings for the grace branch's
attempt `reason_code`. They preserve the closed work and attempt statuses.
Persist the outcome under the existing attempt ID and expose it on
`schedule.show` with the linked work, retry time when scheduled, attempt
count and rendering when included. Never infer provider acceptance from
work status.

| Prior evidence | Authority for another start on the same work |
| --- | --- |
| Any succeeded attempt | None |
| In progress, unresolved start or missing outcome | None pending reconciliation |
| Failed with `notification_retryable_nonacceptance` | Only a scheduled retry that passes the due-time and admission checks below |
| Failed with `notification_delivery_uncertain` | None, even with a provider key or after a restart |
| Rejected attempt, permanent failure, unknown reason or terminal work | None |

**Adapter evidence.** For a completed grace exchange, require a complete,
authoritative response on the original binding. Match it to the specific
attempt through a request ID, an attempt ID or an unambiguous request/reply
exchange. A provider key shared across retries cannot identify an attempt.
Classify the result once before persisting it.

| Evidence for that attempt | Recorded outcome |
| --- | --- |
| Confirmed success under the binding's existing success contract | Succeeded |
| Explicit refusal before acceptance, explicitly temporary | Failed with `notification_retryable_nonacceptance` |
| Explicit refusal before acceptance, permanent or without a proven temporary classification | Terminal failure, no retry |
| Missing, incomplete, uncorrelated or contradictory acceptance evidence | Failed with `notification_delivery_uncertain` |

Treat conflicting acceptance evidence as uncertain. A
timeout, lost reply, generic transport error, rate-limit text or
`openclaw_gateway_transient` alone supplies no proof of non-acceptance.
An adapter without a qualifying refusal signal cannot grant an automatic
retry. Persist the classification on the attempt without storing raw
provider exchanges. For uncertainty keep the reason on the failed attempt
and failed work. Never schedule an automatic repeat after uncertainty.
A stranded `started` remains unresolved. No automatic crash recovery,
provider qualification or reconciliation authority is implied. This
encoding requires explicit [ontology approval](ontology.md#91-work_instances)
before use and preserves the
[ambiguity safeguards](operational-resilience.md#73-ambiguous-external-outcomes).

**Configuration and budget.** Use the validated configuration currently
in force for the original delivery binding. A pending configuration
change takes effect when the active worker adopts it, including on restart.
Use that worker's loaded binding for delivery. Without a verified view
of that binding, including when there is no active owner, the limit is
unknown. Take one consistent configuration snapshot per refusal commit,
selection, lease or serialized admission. Order configuration changes
against the decision, including through a write's commit. A selection
cannot reserve the previous configuration for admission. A change to
delay or limit alone preserves the route and policy origin.

The total limit is a finite positive integer. Require the committed
`attempt_count` on this work, including its first start and the attempt
being resolved, to be strictly below that limit for another start.
Never reset the count. At refusal commit, a spent limit is terminal.
Once a retry is scheduled, lowering the limit to or below the count
blocks selection and admission without changing the pending work.
Raising it may allow a fresh selection if all other conditions still
hold. No increase can reopen terminal work. A missing or invalid limit
cannot prove either remaining budget or exhaustion. Deny a new start
and apply the unavailable rules below. A missing limit does not by itself
prove that a route changed.

If the limit alone prevents an otherwise ready first send or pending
retry, log the first denial per binding per cycle within existing worker
log bounds. Identify the phase and an opaque binding or work ID, and
distinguish a missing limit, an invalid limit and a spent budget.
Omit recipients and message content. This warning consumes no attempt
and changes no work or receipt. After repair require fresh selection and
admission within the original window. A refusal already committed as
terminal remains terminal.

**Scheduling at outcome commit.** For a proven temporary refusal use
the binding's positive whole-second delay in force at outcome commit.
Compute the next retry from the just-failed attempt.

```text
next_attempt_at_utc = refused_attempt.attempted_at_utc + delay
```

For each grace attempt, check eligibility with the full-precision UTC
sample taken under admission serialization. Discard its fractional part
for the persisted `attempted_at_utc` and use that same value in the
rendering and outbound request. Never substitute cycle or refusal time.
The delay is an offset from that recorded second, with no minimum elapsed
interval beyond reaching the computed instant. Compare trusted samples
at full precision, including at the cutoff. A missing, invalid or
unrepresentable delay or result fails the scheduling check.
Verify that every earlier attempt also proved transient refusal. Require
an open, active task, enabled policy, uninterrupted origin, valid route
and remaining budget. Both the computed instant and the serialized
trusted sample must fall inside the original dispatch window. On success
persist the computed instant even if it is already due. Later changes to
delay never move a stored retry time. Scheduling alone never authorizes a send.

**Outcome clock.** Retain the admitting interval's activation bound for
the in-flight call. At outcome commit check fresh trusted UTC against
that bound even after handoff. Only a fresh selection by a current
owner can act on the resulting work. A missing or invalid sample, including
UTC earlier than that activation, invalidates that interval and fails the
scheduling check even inside the slot window. Emit the worker diagnostic
for `outcome_commit`. Never invalidate a different owner's interval based
on the old claim. Retain the actual exchange outcome. Keep the existing
adapter convention for required terminal timestamps, including on clock
failure. The adapter records the attempt start in `completed_at_utc` and
the work's `updated_at_utc`. Neither field measures exchange latency or
substitutes for the fresh eligibility sample. Replaying a recorded outcome
does not consult new time or configuration or schedule another retry.

**Commit the result.** Record the failed attempt with reason
`notification_retryable_nonacceptance` for a proven transient refusal
and update its work in the same transaction, including on clock failure.
Serialize the retry decision against success and missed-slot commits.
Apply the same durable exclusions as at admission, including a committed
success at a later tick of that intent. Never schedule an already barred
retry. Only when all checks pass, persist `in_progress → eligible`
with `notification_retryable_nonacceptance` and `next_attempt_at_utc`.
Otherwise finish the work as `failed` without `next_attempt_at_utc`.
Use `notification_retry_exhausted` whenever the verified limit is spent,
even on clock failure. Otherwise use `notification_retry_unavailable`,
including for an invalid clock, unverified limit, timing edit or
later-slot success committed while the send was in flight.
If an exclusion commits after the retry is scheduled, retain the protected
row and block the next start. A crash grants no extra permission.

**Selection and admission.** Require trusted UTC at or after the stored
`next_attempt_at_utc` when selecting a retry and again under attempt-start
serialization. Recheck the slot window, worker ownership, task, policy,
prior refusals, budget and durable exclusions at both points. An early
sample cannot consume the retry, clear the stored time or increment the
attempt count.
Use the [provisional claim](#proposed-successor-selection-and-admission)
for every retry. Missing proof denies a send.

At scheduling, selection, lease and serialized attempt start require §4's
uninterrupted origin and the original recipient, channel, adapter, account
and destination. Prove exact policy ancestry and route. A timing edit makes
any pending retry stale, including one selected before commit. No
exception transfers it to a new policy. An eligible retry that loses
authority stays protected from cleanup. A stale attempt cannot block
a later tick.

A fresh attempt uses the [current title](notification-rendering.md#task-lifecycle-branch-schema-23)
and the same provider key. Same-attempt replay uses the stored rendering.
V4 readback extends the existing v3 title-only projection to this selector
without changing rendering preimages or the frozen v3 response.

### Grace work readback

In v4 `schedule.show`, always return `uncertain_attempt_count` for the
item. Count failed attempts marked `notification_delivery_uncertain`
across the authorized item history before filters and limits.
With `work` included, also return
`grace_work` in visible work order. Include exactly one entry per visible
grace work ID, including old revisions. Identify grace from the **original**
policy, even if the current policy differs or policies are hidden.
Return an empty array at zero work limit. Omit the field without `work`.
This array is part of the bounded work detail. The limit, total and
truncation flag continue to describe all work. The subset has no
independent paging. Never add entries for finite or `skip` work.

Each entry names its `work_instance_id` and counts failed exchanges with
`notification_delivery_uncertain` and `notification_retryable_nonacceptance`
as `uncertain_attempt_count` and `transient_refusal_count`, respectively.
Also require `started_attempt_count` for attempts still in status
`started` on that work. The item already reports all starts awaiting
outcome under `lifecycle.delivery.status_counts.started`. Neither count
asserts sender liveness, acceptance or abandonment. A pending start is
never counted as a completed uncertain exchange.
Aggregate over complete linked attempt history in the ledger, even after
success, with zero or omitted attempt details. Do not fetch extra attempt
detail rows. Counts are canonical nonnegative decimal strings. The
existing work and delivery status totals remain unchanged. Missing proof
does not count as a refusal. A read never authorizes or schedules delivery.

Return the stored `status`, `attempt_count`, `reason_code` and
`next_attempt_at_utc` where present on the work row, including during
a provisional claim. For each visible grace row stored as `eligible`
with a positive count and a recorded retry time, require `retry_policy`
on its `grace_work` entry. Omit it otherwise. Use only the same authorized
ledger snapshot, even when policy or attempt details are hidden.

- `same_origin` means the exact current descendant is active and retains
  the work's `work_origin_policy_id`. An equivalent title edit preserves it.
- `invalidated` means the ledger proves the policy ended, was disabled
  or changed origin. Reversing a timing edit cannot restore continuity.
- `unknown` means the available evidence establishes neither. Preserve
  existing invalid-ledger errors. Never infer continuity from an intent ID
  or equal schedule values alone.

This field describes policy history only. An unchanged origin can coexist
with a completed task, expired slot, inactive route or exhausted budget.
Do not sample UTC, query a worker or provider, load delivery configuration
or run admission checks for this projection. A retry time can remain on
protected work after authority to send has ended. Reads preserve that
evidence and create no lease, audit or receipt. JSON Schema checks the
closed shapes. Linkage, order, counts, field presence and continuity are
semantic checks.

### Storage and release boundary

The offline schema-26 restoration indexes alone cannot store grace.
The combined proposal also needs a verified rebuild of the lifecycle
policy constraint, retaining the existing late-handling columns and
requiring a trusted effective instant only on grace origins and their
copies. Infer the normalization family from target and late handling.
No cross-edit retry record or timeout allowance is required. Preserve
the protected-history trigger and single runnable logical slot.
Verify populated 25 → 26 upgrade, fresh catalog
equivalence, rollback and old-writer refusal before promotion. Migration
must neither synthesize grace nor queue, retry or deliver any work.
Storage and retry authority, contract review and operator ratification
remain pending. The [draft cases](../tests/fixtures/task_completion_reminders/grace/cases.json)
and [retry readback](../tests/fixtures/task_completion_reminders/grace/retry_readback.json)
use synthetic IDs. The receipt and retry are independent scenarios.
Opaque request hashes illustrate shape. The provider key stays in the
adapter evidence. The readback ties each rendering to its own attempt.
The [projection checks](../tests/test_task_completion_grace_projection.py)
cover the effective origin and a backwards UTC correction. The
`delayed_retry` examples separate refusal commit, selection and admission.
Their `refusal_at` is the trusted sample for the decision, independent of
the terminal timestamp. Null exercises an unavailable sample.
The `retry_decisions` cases vary evidence for that daily slot on an
open task. Only `temporary_refusal` represents an attempt classified as
`notification_retryable_nonacceptance`. A generic `transient` does not.
The cases assume five minutes of retry delay, three total attempts
unless specified and unchanged routing. `origins` lists the origin IDs
across successive revisions. A changed origin is irreversible for that
work, even if a later edit restores the earlier values.
The examples prescribe neither a production retry budget nor a default
delay.

## What the fixtures prove

Wire fixtures use illustrative IDs to isolate structural branches; computed
identity vectors, not those placeholders, are byte-level identity oracles.
The [behavior vectors](../tests/fixtures/task_completion_reminders/contracts/behavior_vectors.json)
express rolling windows, missed slots, cutoff and restart races, fair paging,
cleanup ownership, edit and route reversals, and mixed-policy limits. The
[offline checks](../tests/test_task_completion_reminder_contracts.py) do not
execute a Spine command or simulate durable transactions. Storage constraints,
worker interval evidence, serialized slot admission and actual no-op suppression
are exercised separately by the worker, migration and public CLI integration tests.

The schema checks locally decidable shapes. For relationships across arrays or
across a request and its result, the offline checks join the IDs, verify counts,
and normalize both range endpoints. The protected-slot examples prove that the
predecessor and successor cadences both produce 18:40Z for the same task and
continuing intent. Extending the range admits one new 19:00Z slot without
creating or retaining work for the protected one.
