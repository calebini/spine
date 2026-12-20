# Task reminders that repeat until completion

**SPINE-105 status.** The operator [ratified the logical successor](../docs/IMPLEMENTATION_PLAN.md#spine-105-focused-final-review)
and authorized implementation. It comprises the [shared rules](#successor-rules-for-both-lifecycle-policies)
and restoration in §4, case 18 and §§7–8. The successor covers lifecycle
`skip` and [opt-in grace](#7-delivery-grace). Schema 26 remains provisional.
The successor machine contracts, retry ontology, storage and migration
require separate decisions.

The remaining provisions in §§1–6 describe the trusted-local v1.0.0
baseline ratified on 2026-11-27 and implemented on schemas 23–25.

Authority: This leaf defines successor behavior for the schedule and target unions in
[notification scheduling](notifications.md). It does not change the executable v1
contracts. Deployment and migration of any operator ledger are separate decisions.

## 1. Intent and scope

“Start reminding me in 20 minutes, then remind me every 10 minutes until I mark
this task complete” authors **one notification intent on one task**. It neither
repeats the task nor creates a recurrence set. The task must be standalone and
non-recurring in the first slice; events, recurrence occurrences, recurring-task
rule templates and governed generated tasks are out of scope. This is direct
authoring, not a new reusable [notification profile](notification-profiles.md)
template shape. Recipient, delivery target, assignment, and task ownership keep
their existing independent meanings and authorization checks.

Completion is the normal stop condition. Cancellation, archive, and explicit
policy disable also stop the stream. An optional, explicit time cutoff stops it
even if the task is still open; omitting the cutoff creates no implicit deadline.
A task that remains open may otherwise keep producing reminders. Authoring and
readback MUST make that fact visible. Pause/resume, snooze, quiet hours, wall-clock
cadence, escalation and automatic restart after a future task reopening are not
part of this design. The explicit disable action stops an
unneeded stream without completing the task.

## 2. Policy and target

The closed schedule shape is:

```json
{
  "kind": "repeat_while_open",
  "start_at_utc": "2030-06-15T18:20:00Z",
  "interval_seconds": "600",
  "cutoff_at_utc": "2030-06-15T21:00:00Z"
}
```

- `start_at_utc` is the required canonical, whole-second UTC instant at which the
  first slot is nominally due. Relative prose is resolved once by the calling
  surface, not reinterpreted at replay or after a restart.
- `interval_seconds` is the required positive canonical decimal-string elapsed
  cadence. The first-slice range is `60..31557600` seconds, including the
  existing cadence ceiling; there is no implicit cadence. At most one active
  `repeat_while_open` intent per task is permitted. Other
  finite reminders remain legal under their existing limits. An expired cutoff
  does not implicitly disable an intent; explicitly disable or replace it when
  authoring a new stream under this guardrail.
- `cutoff_at_utc` is optional and exclusive, must be later than `start_at_utc`, and
  when supplied is a canonical whole-second UTC instant. Omission, not `null`,
  means there is no time cutoff. A cutoff is not a synthetic completion event.
- The ratified selectors require `late_handling` on the containing policy
  to be `{"kind":"skip"}`. They reject lifecycle `deliver_within`. Only the
  proposed selectors in §7 may opt into delivery grace.

The normalized target is
`{"anchor_role":"task_lifecycle","application_scope":"item"}`, binding the exact
task, with no recurrence or temporal-anchor reference. Only this target can use
`repeat_while_open`, and it cannot use the existing schedule kinds. A task does
not need a due date: the due anchor is never an input to its phase or first slot.
Section 5 distinguishes supported due-date replacement from deferred addition/removal. The successor
opportunity and readback shapes use the exact task identity instead of inventing
a target UTC instant or populating task-due/occurrence fields. Adding recurrence
to the task while this policy is active MUST be rejected unless the same supported
atomic edit disables the policy. Do not silently translate it to `repeat_window`.

## 3. Rolling expansion, missed slots, and dispatch

Given start `S` and positive interval `I`, the nominal UTC slots are `S + n × I`
for integers `n >= 0`. If a cutoff exists, a slot must be strictly earlier than
it. Candidate ordering, range/page limits, opportunity/work deduplication and
bounded fair traversal reuse [notification scheduling](notifications.md#6-late-handling-density-and-bounded-evaluation).
Seek directly to the first index at or after the lower range boundary using
integer arithmetic. Never scan from the original start to find the nth slot.
Arithmetic overflow or inability to establish bounded coverage fails closed;
neither means the policy is exhausted.

On each scheduler cycle, use the existing bounded rolling materialization window
`[evaluated_at_utc, evaluated_at_utc + horizon)`, without a late grace lookback for
this kind. Explicit materialization also MUST NOT create work for an opportunity
nominally before its effective evaluation time. Historical inspection is not
permission to materialize or send. An empty slice, capacity-limited page, or
already-covered slice does not end the policy; retry normal planning on later
cycles without rephasing it. A cutoff can end expansion permanently without
mutating the policy or task. Preserve [automatic no-op suppression](notifications.md#91-automated-scheduler-planning-and-durable-no-op-suppression).

For this kind only, a fresh materializing write (automatic, direct, or inside a
composite) admits new rows only at or after the **latest** of range start, the
supplied evaluation instant, and trusted current UTC. Both the original range end
and any cutoff remain exclusive. The supplied instant is the direct command's `materialized_at_utc` or
the composite/planner's `evaluated_at_utc`. Sample trusted time after obtaining
write serialization; never round down to admit a past slot. Fail closed if the
sample is unavailable. This floor governs **creation**, not cancellation or the
dispatch of already-queued work. Record the supplied instant, trusted sample,
effective floor and selected IDs in the owning receipt. A dry run uses and
reports its own sample but writes nothing and reserves no slots. When the
caller omits explicit opportunity IDs, a later fresh commit can select fewer
slots. Compatible replay returns the stored result without sampling again.
The server sample is never a caller replay input.
Historical opportunity reads remain side-effect free. Frozen v1 clock rules do
not change, including for ordinary reminders in a mixed request.

**Explicit opportunity IDs.** For a fresh direct `notification_work.materialize`
v2 request, form the first page of actionable opportunities within the
requested range and optional intent, applying the lifecycle creation floor,
finite reminder rules and `limit` before matching `notification_opportunity_ids`.
Every explicitly requested ID MUST appear on that page. A lifecycle slot
below the floor, an ID on a later page and a well-formed unknown ID all fail this
check. If any ID is missing, reject the whole request with `semantic_conflict`
on `notification_opportunity_ids` before cleanup. Return no selection or
success effect and persist no work changes, audit or receipt. If all IDs
match, select exactly those opportunities in page order and apply the usual
reconciliation and receipt rules.

For bounded successor `schedule.create` and `schedule.update`, decide completeness
inside the write transaction using that serialized sample. First exclude
`repeat_while_open` slots below the creation floor; they consume none of
`materialization.limit`. Select finite-policy opportunities using their existing
evaluation rules, then compare the combined actionable set with the limit. This
is a limit on opportunities, not on newly inserted rows. If the set exceeds
the limit, fail the whole command without writing a prefix; an earlier estimate
or dry run is not the commit decision. This ordering does not relax scan budgets
or narrow mandatory cancellation of stale work.

Fair traversal past covered work is a first-slice requirement, not an assumed
property of today's worker. Under the existing per-cycle page and mutation
budgets, resume beyond a covered prefix (or seek past it equivalently); a moving
window must not reset every scan to that prefix. Revalidate uncovered slots
before writing. A partial scan is not proof of exhaustion. Progress must not
require a ledger write for a covered page or an idle cycle.

**Skip applies to work queued before an interruption, too.** Each nominal slot
`T` has a dispatch interval `[T, E)` where `E` is the earlier of `T + 60 seconds`
(ordinary worker tolerance) and the cutoff, if any. This does not grant
permission to materialize an overdue slot. The minimum cadence means two slots
of the same policy never have overlapping dispatch intervals. At or after `E`, no
new delivery attempt may start for that slot, whether it was materialized early,
leased, or previously attempted. `E` or a derived equivalent must be enforced in
both worker selection and the authoritative attempt-start gate.

**One delivery owner per ledger.** All delivery workers for a ledger, including
manual runs and replacements, MUST share one stable Tickerd singleton lock.
For the file backend use the same persistent `--state-dir` and `tickerd.lock`.
This is a deployment precondition. Independent locks for the same ledger are
unsupported and the ledger does not detect them. [Tickerd owns the lock](architecture.md#4-runtime-relationship-to-tickerd).
Only its current owner, after safety admission in active delivery mode, may
establish the interval used for selection, recovery cleanup and attempt start.
A contender waiting for or denied ownership cannot establish a recovery miss,
run cleanup or dispatch. On release or ownership loss the former interval
ceases to authorize work. A new owner takes its own activation sample after
acquisition, even if it started waiting before the slot.

A newly active delivery worker tracks its trusted UTC activation
time as a lower bound for admission of these slots. This is runtime evidence,
not item or policy state; merely activating does not write canonical ledger rows.
Startup, restart, and an observed transition from unavailable/inactive to active
establish a new interval identity and bound, even when the UTC bounds compare equal.
Any slot nominally before the current activation time is missed, even if it
still falls in the ordinary 60-second window. A worker unable to prove its
current active interval or current dispatch time MUST NOT admit work of this
kind. Selection carries that interval's identity and bound. At the serialized
decision to persist the attempt, verify that the selected interval is still the
current active one and sample trusted worker UTC **after** acquiring admission
serialization. Require `activation <= T <= sample < E`. Interval invalidation
and admission must be ordered: an old selection cannot pass after reactivation.
Missing or stale evidence means no new attempt or adapter invocation.
The worker must not rebase `S` on recovery. Unobserved processing delays within a
continuously active interval are ordinary scheduling latency, bounded by `E`.
For example, at recovery at `18:40:10Z`, a queued `18:40:00Z` slot is skipped;
the next nominal slot remains `18:50:00Z`.

## 4. Lifecycle, reconciliation, and history

While the current task is `open`, its shell is `active`, its policy has an
active current descendant, and its binding and route remain valid, future slots
can materialize. Recheck current task state, policy lineage, route and slot timing
inside attempt-start admission. Completing or cancelling the task, archiving it,
or disabling the policy makes all subsequent starts ineligible as soon as the
mutation commits; a stale scheduler plan or an old work lease cannot authorize a
start. A cutoff applies to both slot creation and attempt admission, even if the
task remains open. An attempt already durably admitted before the stop may still
resolve under the existing attempt boundary; do not promise to retract a send.

Cleanup ownership follows the invoked command:

- `schedule.cancel` cancels **all** unstarted item-linked notification work in
  its terminal transaction. `schedule.update` reconciles against successor truth
  in its transaction, preserving its existing range and classification rules;
  it cannot defer cancellation owed by that update to the worker.
- `task.complete`, `task.cancel`, `item.archive`, and `reminder.disable` commit
  the lifecycle or policy change under their own contracts. The bounded scheduler
  owns cleanup of any remaining stale unstarted rows. Discover these by work as
  well as active policies, including after archive, disable or final cutoff.
  No direct lifecycle receipt is evidence that asynchronous cleanup has run.

In both cases “unstarted” means eligible, zero attempts and no attempt row
([notification scheduling §10](notifications.md#10-reconciliation-and-lifecycle)).
After the stop commits, denial of new attempts does not wait for cleanup. Expired or
recovery-missed unstarted rows must not sit in the runnable queue indefinitely.
For expiry, every cleanup owner MUST compare §3's exclusive end `E` with
trusted current UTC sampled under write serialization. Expiry holds exactly
when that sample is at or after `E`. The caller's `materialized_at_utc` or
`evaluated_at_utc`, the creation floor, range end and receipt timestamp
cannot advance expiry. Fail the write if the sample is unavailable. Only
the current delivery owner's verified activation strictly after `T` establishes
a recovery miss. Direct and composite callers cannot supply that evidence.
Without it, cleanup must not infer a restart from a delay or another process.
Earlier semantic, routing and lifecycle reasons still take precedence.

A successor contract must register a missed-slot cancellation
reason, `notification_slot_missed`, used after existing semantic/route/lifecycle
reasons; do not reinterpret a frozen reason code. Protected retry, in-progress, and terminal rows retain their
history under the existing ownership rules, and must not be selected for a new
attempt after expiry or recovery invalidation. No replacement slot is minted for a
missed reminder, failure, or retry. No audit/work/receipt row is created merely to
account for an elapsed slot that never materialized. The sole delivery evidence
remains `side_effect_attempts`.

An admitted lifecycle slot uses [ordinary title-only rendering](notification-rendering.md#task-lifecycle-branch-schema-23).
It never displays the nominal time as the task's due date, even on a task
which independently has one. This changes neither finite reminders nor
the attempt, retry and delivery boundaries above.

The successor materialization service owns stale-work cleanup. Its scheduler
path may cancel proven stale unstarted work on a terminal or archived task;
this grants no authority to change the item, create work on it or bypass the
direct command's archived-item guard. For successor
`notification_work.materialize` and its scheduler path, cancellation with no created
or retained work has its own effect, `notification_work_cancelled_only`. Return
empty created/retained arrays and the ordered, nonempty cancelled IDs; persist
cancellations with their reasons, one audit and one command receipt atomically.
Compatible replay returns the same IDs without another write. Composite
reconciliation records these IDs in its own audit/receipt, not a child receipt.
An automatic cycle finding nothing left to cancel or create dispatches no
mutation. Explicit v1 materialization retains its four existing effects.

Uninterrupted equivalent policy copies preserve intent and overlapping
slot/work identity. Derive slot identity from the normalized cadence and nominal
instant under the successor schedule family; opportunity/work use existing
identity ownership with the logical task target, exact intent/policy continuity,
and existing route binding. Neither horizon, replay, activation time, task due
time, nor retry attempt changes identity. Start/cadence/cutoff edits create a
successor policy using normal version and replay rules; reconcile invalidated
work without causing duplicate delivery or reopening historical slots. For this
family, a shared nominal instant on the same task and continuing intent is **one
delivery slot** across edits, even if the new schedule hash or route changes its
work ID. Prove exact policy ancestry; equal timestamps alone do not link intents.
Apply the following at materialization and authoritative attempt admission:

- If only obsolete unstarted work exists, cancel it before, or atomically with,
  creation of at most one fresh successor row for the still-eligible instant.
  Equivalent current work is retained; a cancelled, never-attempted predecessor
  is history, not proof of delivery. Never replace a missed slot.
- **Policy edits.** Retention and attempt admission require the same
  `work_origin_policy_id` through exact policy ancestry. A semantic edit
  starts a new origin, including a cutoff-only change. Reversing it starts
  another origin even if no reconciliation ran between edits. An unstarted
  row from the first origin is obsolete immediately. When the original
  timing and target match again but the origin differs, reconcile that row
  as `notification_schedule_superseded`. Never revive a cancelled row.
  For a new policy origin, materializing a still-eligible shared slot with no
  protected predecessor MUST yield exactly one runnable row for the current
  revision. When replacement
  is necessary, give it a work ID distinct from every cancelled predecessor, even
  if the restored schedule and route match a predecessor exactly. Repeated
  materialization retains that replacement. All replacements represent the same
  logical delivery slot; a new work ID is not a second entitlement to send.
- **Same policy, restored target.** Deactivating and reactivating a target
  preserves policy origin. If the same binding becomes actionable again
  before cancellation, retain the equivalent work. After a committed
  `notification_routing_changed` cancellation, keep that row as history.
  The following outcomes apply only to a fresh selection of the same
  opportunity, target and origin under the applicable creation rule
  (§3 for `skip`, §7 for grace) with no protected predecessor.
  Compatible replay always returns its original result.
  - **Schemas 23–25.** The stored tuple remains unique across cancelled rows.
    Explicit materialization fails with `environment_failure` on
    `work_instance_id`. Roll back the owning write, including a bounded
    composite that encounters this conflict. The automatic scheduler reports
    an item materialization failure and reconciliation reports `ok=false`.
    No replacement, success receipt or attempt results. A later fresh
    selection can encounter the same failure while the slot remains in range.
  - **Successor only.** Create exactly one runnable replacement
    linked to the most recent cancelled row in that chain. Keep the same
    policy origin. A further cancellation and restoration extends the chain.
    Repeated selection retains its current row. A toggle alone creates no row.
    Retain this rule even for repeated outages. The restored slot may
    be the only remaining reminder before cutoff. Each link requires
    another committed routing cancellation and a fresh eligible selection.
    For [automatic discovery](notifications.md#91-automated-scheduler-planning-and-durable-no-op-suppression),
    an otherwise actionable slot whose last row qualifies for replacement
    counts as **missing work** even if it is the only slot in the horizon.
    Recheck eligibility and the chain under serialization. An existing
    successor, protected predecessor or expired slot supplies no reason
    to replace work. Unprovable lineage is a
    [materialization failure](task-completion-reminder-contracts.md#same-policy-route-restoration-proposed-amendment).
- In-progress work, any durable attempt, or a positive attempt count in that
  slot's lineage bars fresh successor work and a new delivery identity. Do not
  reset retry state. Only an otherwise-authorized retry on the original work
  can start, subject to the same freshness and time gates. A change of origin
  makes the old retry stale even if its nominal instant remains valid or an
  edit restores the earlier values. The slot stays protected. A distinct new nominal
  instant is evaluated normally. Serialize this check against competing writes
  and attempt starts; it is not merely a planner filter.

The [machine-contract companion](task-completion-reminder-contracts.md) defines
the ratified successor preimages, proposed restoration derivation and
computed vectors. Existing v1 identities remain frozen.

<a id="proposed-successor-rules-for-both-lifecycle-policies"></a>

### Successor rules for both lifecycle policies

On schema 26 the following rules cover `skip` and `deliver_within` on
`repeat_while_open` tasks, including work carried forward at upgrade.
They preserve each policy's own dispatch window and activation rule.
Finite reminders and replay of prior command receipts are unchanged.

**Worker clock failure.** A missing or invalid worker UTC sample, including
one earlier than the interval's activation, invalidates that interval
immediately. Discard its selections. Require a new activation, fresh
selection and valid time before resuming. For worker materialization,
cleanup and attempt admission, verify ownership through commit and sample
under serialization. Abort the affected write on clock failure. No new
work, cancellation, miss, receipt or attempt may result. Direct and
composite callers retain their independent expiry checks.

An admitted attempt still needs an outcome. Record it even if the worker
clock fails. For a proven temporary refusal under grace apply §7's
terminal rule in that same transaction. Recovery cannot reopen that work.

Emit the [worker clock diagnostic](task-completion-reminder-contracts.md#worker-clock-diagnostic)
even if discovery changed nothing or only queued work was inspected.
Identify the phase, distinguish unavailable UTC from UTC before activation
and report that reactivation is required. An empty selection alone cannot
report a clock failure. Preserve Tickerd's ownership of health and the
independence of finite work.

**Committed misses and later successes.** For the same task and proven
continuing intent, a committed `notification_slot_missed` cancellation
excludes that nominal instant. A committed successful attempt excludes
all **earlier** nominal instants. The delivered slot itself retains its
existing same-slot protection. Apply both exclusions across origins,
routes, restarts and changes between `skip` and `deliver_within` in
either direction, even after an edit reversal or backwards UTC correction.
A miss cannot be the source of a restored row.

Exclude such slots from fresh direct, automatic and composite selection
before merging, actionable paging, limits and explicit-ID matching.
An explicit request containing one fails atomically under §3. It cannot
count as retained or protected work. Continue to later slots and finite
siblings. Exclusion alone triggers no automatic write. Historical opportunity
reads may still show the nominal tick. Recheck both exclusions when scheduling
a retry, selecting work, leasing and admitting an attempt. Clean up surviving
excluded unstarted rows as missed after higher-priority reasons.
Never cancel attempted work or send from an excluded row.

**A claim is provisional until attempt start.** For a first send or retry,
selection and lease leave the committed work eligible, with the original
attempt count and retry time. Under one serialized transaction, verify
the current interval, trusted time, stops, exact lineage, history, route
and applicable retry gates. Start work, increment the count once, clear
the retry time and persist the `started` attempt and its rendering together.
Only that commit authorizes the external call. Release database locks
before calling the transport.

Order interval invalidation against commit. If admission fails, the
interval ends first or the transaction rolls back, the claim consumes
nothing. Discard the selection. A fresh owner must select again using
the unchanged retry evidence and its own activation. A prior stop or
competing commit still wins. After commit, preserve in-progress work and
unresolved starts. Handoff never authorizes reclaiming them.

## 5. Authoring, readback, and activation boundary

The trusted-local entry points reuse the existing owners:

- Successors to `reminder.create`/`reminder.edit`/`reminder.disable` author or
  stop one direct intent on an existing task. As today, authoring alone does not
  imply materialization or delivery.
- **Creation without a due date:** successor `schedule.create` accepts omitted
  `scheduled_time` on a standalone task with only lifecycle-targeted reminders
  and `materialization.mode=none`. Atomically persist the task and policy with
  normal route validation, audit and receipt; create no due anchor, perform no
  expansion and queue no work. The receipt reports committed authoring, no normalized
  range, opportunities and work `not_requested`, no work IDs, and delivery
  `not_attempted`. The rolling scheduler queues eligible work later. A bounded
  create request without a due date fails before any writes; do not substitute a
  timezone, a fake due date or a range derived from the reminder start.
- **Creation or editing with a due date:** the normal due anchor remains required
  for due-targeted siblings. A timed create can use the existing bounded range
  forms. For an eligible timed task, successor `schedule.update` may replace an
  existing local-instant due date; due-targeted siblings reconcile normally,
  while a lifecycle policy's phase stays fixed. Adding a due date to an
  anchorless task, clearing a due date, and composite edits on anchorless tasks
  are not introduced here. Use the direct reminder commands above to change an
  anchorless task's reminder. Do not broaden `task.update` or bypass the
  primary-anchor precondition on `schedule.update`.
- **Verification:** a trusted-local `schedule.show` successor is required. Return
  task ID, version, shell/detail state, actual due anchor or its absence, and for
  each included policy its intent, version-scoped policy ID, status, recipient,
  channel, delivery target, actual target, schedule and late handling. Only a
  `task_lifecycle` reminder carries `repeat_while_open`, its UTC start,
  elapsed cadence, mandatory `skip` and optional exclusive cutoff. Preserve
  each finite sibling's own representation, including valid `deliver_within`
  and its grace period. For lifecycle reminders distinguish “while open,
  no time cutoff” from “ends at X”. Distinguish active policy
  from an open task or deliverable work. Keep expansion evidence, nominal slot
  times on work, work IDs/status/cancellation reasons, and actual linked attempt
  IDs/times/outcomes separate. A bounded opportunity/materialization result
  reports its evaluated range; item readback does not predict unbounded work.
  Counts cover the entire authorized collection; detail limits/truncation do
  not change those counts or turn missing evidence into a successful delivery.
- On a successor-capable runtime, a frozen `item.show` or `schedule.show`
  contract that cannot represent a policy in the inspected version MUST return
  `unsupported_contract_version` (field `contract_version`) identifying the required
  successor read, even if the policy would be hidden by a detail limit or
  include filter. Return no partial success, totals or truncation flags. Do not
  inject the new union member, drop a policy, or report a fake zero. Unaffected
  versions remain readable under their existing contracts.

The [machine package](../contracts/task-completion-reminder-fixture-manifest.json)
defines the wire contracts and fixture oracles ratified on 2026-12-01.
Its eight trusted-local command selectors share the same scheduler, attempt
ledger and worker as finite notifications. Existing clients and stored v1
policies keep their meanings. No new adapter, scheduler service, task status, or
attempt ledger is proposed. No automatic adoption of the new kind by old clients,
profiles, bundles, web/UI or agents.

## 6. Acceptance cases

Cases 1–19 use lifecycle `skip`. Case 17 describes the legacy limitation
and case 18 tests its replacement.

1. A 10-minute schedule with no cutoff rolls through two adjacent/overlapping
   horizons on the same task. No duplicate work, drift, second task, or false
   exhaustion at a horizon edge. The same policy works on a task without a due
   date; an independent due-date edit does not change phase.
2. Start at `18:20Z`, cadence ten minutes, cutoff `19:00Z`: the nominal slots are
   `18:20Z`, `18:30Z`, `18:40Z`, `18:50Z`. A cutoff between slots shortens the
   preceding dispatch window only if it falls inside its 60-second tolerance.
   For `18:50Z`, a cutoff of `18:50:30Z` allows `18:50:29Z` and excludes
   `18:50:30Z`. A cutoff of `18:55Z` allows `18:50:59Z` and excludes
   `18:51Z`. Neither admits a slot at or beyond the cutoff.
3. During downtime several slots pass, both materialized and unmaterialized.
   Restart ten seconds after a nominal tick: no old slot starts, including that
   tick. The next original-phase slot is still eligible, with no catch-up burst.
   Compare a healthy cycle ten seconds after a previously queued slot, which may
   dispatch it under the bounded tolerance.
4. Exercise every mutation named in §4 against previously queued and previously
   attempted work. Check the affected rows at commit for synchronous paths and
   after bounded cleanup for the direct paths. A stop or invalidating edit
   committed first blocks stale attempt admission immediately. An attempt
   admitted first retains its history; route and permission checks still apply.
5. Reject events, recurrence-bound targets, cutoff at/before start, invalid
   cadence, a second active policy in this family, and catch-up late handling.
   Existing finite reminders, including their valid `deliver_within` branch,
   retain their behavior and replay identities.
6. Select a queued slot, deactivate/reactivate before admission, then try the
   old selection inside its dispatch window: no attempt. Repeat without a
   restart but with the admission lock held until exactly `E`: no attempt.
7. Preview the `18:40Z` and `18:50Z` slots at `18:39Z`. Keep that evaluation
   time and serialize each fresh write at `18:40:30Z` from the same initial
   state. A direct range request without IDs and a timed
   composite select only `18:50Z`. In separate direct requests, explicitly
   name both IDs, only the `18:40Z` ID, or an unknown ID. Each must fail
   with the §3 conflict and leave no receipt or changes. Naming only the
   `18:50Z` ID succeeds. A compatible replay hours later returns the
   original selection and clock evidence.
8. With zero opportunities after cutoff and one expired unstarted row, cleanup
   produces only the cancellation ID and its audit/receipt. Replay adds nothing;
   the next unchanged automatic cycle makes zero ledger writes.
9. Extend only the cutoff, then separately change a cadence from ten to fifteen
   minutes from the same start. Test a future shared slot with unstarted work,
   a shared slot with an in-progress/attempted predecessor, and a new slot on
   the fifteen-minute cadence. Assert the §4 work IDs/classifications and no
   second delivery identity at a shared instant, including during an edit race.
   For a failed attempt eligible for retry inside the window, an unchanged
   policy permits the otherwise valid retry on the same work. Extending or
   shortening only the cutoff while keeping that window open, or changing the
   cadence at a shared instant, blocks both replacement and the old retry.
10. Create without a due date: exactly one task and policy, no due anchor or
    work; replay is unchanged. An eligible later scheduler cycle queues the first
    slot once. Bounded creation instead fails atomically. A direct reminder edit
    succeeds without a due date; a composite edit cannot add or clear the anchor.
11. Inspect cutoff-free and cutoff-bearing policies alongside a finite sibling,
    including a due-targeted `once` with `deliver_within` and 60 seconds of
    grace. Verify both original shapes, then inspect at detail limit zero and
    after completion. The successor distinguishes
    all policy, work and attempt evidence; frozen reads fail as in §5 even if
    the unrepresentable policy falls beyond the first page.
12. With a one-page scan budget, two already-covered head slots and an uncovered
    future tail slot in overlapping windows, allow enough cycles before the tail
    is due. The head must not starve the tail: materialize it once, within budget,
    while still eligible. A fully covered window causes zero automatic ledger writes.
13. **Restore a future slot (F04).** From an `18:00Z` start, materialize the
    `18:30Z` slot at a ten-minute cadence (A). Before that slot, switch to
    fifteen minutes (B), then back to ten (A), materializing the shared slot at
    each edit with no intervening attempts. For that slot the original A and B
    rows remain cancelled; exactly one distinct restored-A row is runnable.
    Compatible replay and an overlapping materialization return no additional
    row. Only the restored row may start delivery at `18:30Z`; neither cancelled
    ID may start. Repeat with a route change and reversal instead of a cadence edit.
    Also reverse the two direct edits before any reconciliation. The original
    row cannot start after the edits. Reconciliation cancels it and queues one
    new A row. There is no B work. Repeating the selection retains the new ID.
14. **Mixed-policy limit (F10).** A valid timed-task create evaluated at
    `18:39Z` has `limit="1"` and a range containing only an `18:40Z` lifecycle
    slot and an `18:41Z` finite reminder. With a serialized sample of `18:40:30Z`,
    the command commits the task and both policies, queues only the finite
    reminder, and records only that selection in its receipt; it starts no attempt.
    As a control, run the same scenario as a fresh create with a sample of
    `18:39:30Z`: both opportunities count, so the command fails on
    `materialization.limit` with no task, policies, work, audit or receipt.
15. **Two deliveries, then completion.** Keep one worker continuously active
    from `18:19Z`. Queue `18:20Z`, `18:30Z` and `18:40Z` for one open task
    and intent. Dispatch ten seconds into each of the first two windows.
    Require two distinct successful attempts linked to their respective work
    and opportunities and exactly two fake sends. Complete the task before
    the third slot. Even before cleanup no third attempt may start. Reconcile
    and verify cancellation of only the third row and unchanged attempt history.
16. **Expiry authority.** Queue `18:40Z` with no cutoff. Materialize over
    that slot with supplied `18:41:30Z`. With trusted `18:39Z` and again at
    `18:40:59Z` the row remains eligible despite exclusion from new selection.
    At trusted `18:41Z` a fresh write cancels it as `notification_slot_missed`.
17. **Target outage on schemas 23–25.** Queue `18:40Z`, deactivate the target,
    reconcile and reactivate before the slot without editing the policy.
    Fresh direct and automatic selections fail as in §4. Only the cancelled
    row remains, with no attempt. Replaying the original queue request returns
    its historical ID. As a control, restore the binding before reconciliation
    and retain the original eligible ID.
18. **Successor only.** Repeat case 17 with restoration storage.
    After cancellation, expect one distinct runnable successor for the same
    opportunity and origin. Replay and overlap add nothing. Repeat the outage
    to prove a single chain. Without intervening cancellation retain the first
    ID. An in-progress predecessor or any attempt evidence bars replacement.
    Repeat with only the cancelled `18:40Z` slot in the automatic horizon.
    Repair it once, then require zero writes on an unchanged cycle. In
    separate runs break a work link or the policy ancestry. Verify the
    error field, atomic rollback of direct and composite writes including
    finite siblings, and unsuccessful automatic reconciliation. No send.
19. **Contending workers.** A owns the shared lock before `18:40Z`. B tries
    to acquire it at `18:40:10Z` while A still holds it. B cannot cancel the
    queued slot or start an attempt. A can still deliver once. In a separate
    run A releases without attempting delivery. B acquires and activates at
    `18:40:10Z`. The unstarted slot is now missed and cleanup cancels it.

<a id="7-proposed-delivery-grace"></a>

## 7. Delivery grace

For a standalone task using `repeat_while_open`, the
caller can explicitly choose this policy field under the
[proposed contracts](task-completion-reminder-contracts.md#proposed-grace-contract):

```json
{"late_handling":{"kind":"deliver_within","grace_seconds":"21600"}}
```

Six hours is an example. The caller supplies the duration. Grace bounds
the start of a first send after downtime, a restored send and each retry
from the **original scheduled instant**. A failure, restart or edit never
restarts the clock. The adapter supplies the delay for each retry.

For this branch only, the rules below replace the past-slot exclusion,
60-second tolerance, activation-time exclusion and corresponding cleanup
in §§2–4. Section 5 reports the actual late-handling branch and duration.
Section 4's uninterrupted-origin rule applies to every retry. All other
stops, permissions, history, atomicity and bounds remain in force.
Grace does not change `skip` timing, finite policies, profiles or recurring
tasks. Section 4 states the separate safeguards shared by both branches.

### One time rule

Use the same decision for recovery, creation of due work, cleanup, worker
selection, lease and serialized attempt start. For start `S`, cadence `I`,
grace `G` in elapsed seconds and trusted UTC `U`, there is no due slot
before `S` or at or after the optional cutoff. Otherwise compute directly

```text
T = S + floor((U - S) / I) × I
eligible in time iff T <= U and U - T <= G and U < T + I
                     and (no cutoff or U < cutoff)
```

Grace includes its exact endpoint, as in notification §6. The next slot
and cutoff are exclusive, even at a tie. Preserve fractional precision.
At the next tick the new slot wins. Choose `T` for the whole intent
**before** applying ranges, pages, explicit IDs, routing or work history.
If it cannot run, never fall back to an older slot. A confirmed delivery
of `T` also suppresses all earlier slots. The next regular tick can follow
a late send closely. Never shift the cadence or generate catch-up work
for every missed tick.

Record a trusted, serialized effective time for each new grace policy
origin. Exclude **every** nominal instant before that origin from opportunity
projections and fresh selection, even a future instant relative to a historical
evaluation. Apply this bound before merging, ordering, limits and cursors.
Equivalent copies and temporary target outages preserve the origin.
A timing edit after a slot falls due supersedes unattempted work for
that slot without backfilling it. Historical work, attempts and replay
evidence remain readable.

**If UTC moves backwards**, recompute from the fresh trusted sample.
Section 4's exclusions apply even to slots now in the future. Merely observing
a tick or expiry, queueing future work or receiving a caller timestamp
does not advance a durable clock. Never write a row just for an observation.
Historical reads remain projections and compatible replay remains unchanged.

### Planning and dispatch

- Discover the latest due slot even with no queued row, including when
  the worker first starts after `T`. Seek directly by cadence. The automatic
  window includes that slot and the usual bounded future horizon. Recheck
  it independently of any continuation for future work. Never enumerate
  the downtime. Preserve future slots and fair progress past covered work.
- If the due tick changes while waiting for serialization, retain the
  original half-open range and supplied `evaluated_at_utc`. Recompute
  the due tick with fresh trusted UTC. A formerly due tick now in the
  future must meet §3's creation floor using that original evaluation.
  If the new tick falls outside that range, defer it to the next fresh
  automatic sweep, subject to eligibility then. Preserve independent
  in-range work and cleanup. Deferral neither proves exhaustion nor
  creates an idle receipt. Direct and composite callers keep their
  requested ranges and ordinary ID and completeness checks.
- For a fresh write use the serialized trusted sample. Apply the same
  time rule also at the later of that sample and the supplied evaluation
  for due selection, including when `T` equals the sample. Both must
  identify the same eligible `T`. A future caller instant may narrow
  selection but cannot authorize a future send, expire a row or select
  an older slot. Keep §3's creation floor for
  **future** work. A requested range still bounds the nominal instant.
  Merge with finite siblings, deduplicate and apply normal ordering,
  explicit-ID atomicity and limits. Count a selected due slot once.
  Dry runs reserve nothing. Compatible replay returns the original evidence.
- Materialize or retain the eligible slot under §4 and case 18, including
  restoration of an unattempted routing cancellation inside grace. Check
  the current task, route and exact ancestry. Never revive a cancelled ID.
  Retaining already delivered work grants no new attempt. A protected
  slot cannot block a different eligible tick. Already queued work can
  run without being selected again.
- Keep the shared Tickerd lock, current active interval identity and fresh
  UTC sample after admission serialization. A new owner may attempt `T`
  with a fresh selection even when its activation followed `T`. A previous
  owner's selection is invalid. Recheck after waiting for a lock. Apply
  §4's worker clock rule before any expiry decision as well as dispatch.
- Use trusted time alone for expiry. Once grace has elapsed, a newer tick
  is due or cutoff is reached, block new starts immediately. Cancel stale
  unstarted work as `notification_slot_missed` within the normal bounded
  cleanup path after higher-priority §4 reasons. A future row cannot
  expire by time alone. Preserve attempted and in-progress history. Completion,
  cancellation, archive, disable or an invalid route blocks every new
  start, including retries. An admitted send may finish after a stop.

### Attempts and edits

One logical slot can have multiple attempts on the **same work**. Keep
its original opportunity, nominal time, destination and provider key.
Record a distinct attempt and rendering before every external write.
Serialize admission against other attempts and stops. A success anywhere
in that slot's lineage forbids another send. Never lease over an unresolved
start, in-progress work or an operation still executing. Terminal work
never reopens.

**Current attempt limit.** Use the active worker's validated total limit
for the same delivery binding at refusal commit, selection, lease and
admission. Count every committed start on this work, including the first.
Require `attempt_count < limit` for another attempt. A lower limit may
block a pending retry. A later increase may allow a fresh selection
while the slot is still eligible. Neither change resets the count,
changes a stored due time, transfers work or reopens terminal work.
Missing or invalid limits cannot authorize even a first start. When a
limit blocks otherwise ready work, keep it untouched and explain the
denial in the existing worker log under the [retry contract](task-completion-reminder-contracts.md#retry-evidence-and-authority).

- **Schedule after a proven temporary refusal.** At outcome commit require
  that every attempt on this work, including the latest, proved transient
  non-acceptance. Verify remaining budget, active task and policy, exact
  ancestry, uninterrupted origin, route and durable exclusions. Add the
  binding's positive whole-second delay in force at outcome commit to
  the persisted `attempted_at_utc` of the attempt that just failed. For
  grace, truncate the trusted serialized admission sample to a whole UTC
  second for that stored start. Never use the earlier cycle timestamp.
  Measuring from that recorded second can shorten the actual wait by
  less than a second. Keep all eligibility samples at full precision.
  Both the trusted sample at outcome commit and the calculated retry
  time must fall inside the original slot's window. When all scheduling
  checks pass, persist the calculated time unchanged even if already due.
  Require fresh selection. Whenever the verified limit is spent at refusal
  commit, fail the work permanently with `notification_retry_exhausted`.
  Record the decision with the refusal under the
  [retry contract](task-completion-reminder-contracts.md#retry-evidence-and-authority).
  A later slot's committed success bars scheduling this retry.
- **Clock failure during a temporary refusal.** If the sample is
  unavailable, invalid or earlier than the activation of the admitting
  interval, invalidate that interval and emit the diagnostic for `outcome_commit`.
  Keep the proven refusal on the attempt. Finish the work as `failed`
  with no retry time. Use `notification_retry_exhausted` if a verified
  limit is already spent, otherwise `notification_retry_unavailable`.
  A later clock correction cannot revive this slot. A distinct later
  slot remains eligible under its own checks.
- **Start only when due.** At worker selection and again at serialized
  admission require `U >= next_attempt_at_utc` using fresh trusted UTC.
  Recheck refusal evidence, remaining budget, continuity and the same
  slot, task, ownership and route checks as a first send. A later
  slot's success after scheduling blocks the earlier retry. If time moves
  back before the due instant, discard the selection without consuming
  the retry. Clear the stored time only at §4's atomic attempt start.
- **No automatic resend after uncertainty.** Only a complete, authoritative
  reply for this binding and exact request that explicitly confirms
  temporary rejection before acceptance proves a retryable refusal.
  A shared provider key or transient label alone proves nothing about
  acceptance. For a timeout, lost response or conflicting evidence,
  record uncertainty and stop retries for that slot. An unresolved start
  grants no permission to send. This version has no exception for
  provider keys or assurances about duplicate handling. A lost
  acknowledgement may mean a missed reminder. Preserve the evidence
  for inspection and continue with the next eligible tick.
- **No retry across a timing edit.** A change to start, cadence, cutoff
  or grace ends the old retry authority at commit, even if a pending
  retry was already selected, both windows remain open or a later edit
  restores the prior values. An already admitted send may finish. Its
  result cannot authorize a further start under a new origin. Preserve
  the attempted work and forbid replacement at the shared instant.
  Later distinct slots follow the current policy.
- **Renaming a task** with an equivalent policy copy preserves the
  origin. Render the current title for every newly admitted attempt.
  Replaying an existing attempt uses its immutable stored rendering
  and grants no new send. The provider key stays the same across
  attempts, even if the body changes.

For `schedule.show`, extend §5's version check to authorized work and
linked attempts across all item versions before applying filters or limits.
A current lifecycle grace policy or any lifecycle grace work in that
history requires `spine.schedule-show.v4`, even after editing back to
`skip`. Identify work by its original policy, including when it has no
attempts. Older selectors return only `unsupported_contract_version` on
`contract_version` directing the caller to v4. A finite policy's own
`deliver_within` does not trigger this rule.

For [readback](task-completion-reminder-contracts.md#grace-work-readback),
distinguish unresolved starts, uncertain exchanges and proven temporary
refusals on **each visible grace work row**, even with no attempt details.
A start without an outcome cannot establish whether the sender is still
running. Show the recorded retry time and whether the ledger proves the
original policy still applies. Never consult a worker, live configuration,
clock or provider to assess a retry. A stored retry time makes no promise
of a send. Only the worker decides whether it may start.

<a id="8-proposed-successor-acceptance-cases"></a>

## 8. Successor acceptance cases

Use disposable ledgers, controlled UTC and fake transport. Exercise both
planning and final attempt admission. Use grace except where a case
explicitly calls for `skip`. Unless varied by a case, assume a verified
binding with three total attempts and a five-minute delay. These are
test inputs only.

20. Daily at `09:00Z` with six hours of grace, active since the previous
    day. Recover at `12:00Z` with and without queued work. Deliver once
    for `09:00Z`. Independently admit exactly `15:00Z`, deny one nanosecond
    later and deny exactly at a `12:00Z` cutoff. Repeat case 19 with grace.
    Only the new owner's fresh selection may recover after handoff.
21. Every ten minutes from `09:00Z`, same grace. At `12:03Z` only `12:00Z`
    may start. Ignore older queued and never-queued slots. With that slot
    already delivered or protected without a permitted retry, deliver
    nothing. A range excluding the slot selects no due opportunity and
    cannot invalidate an independent queued delivery.
    Reject explicit IDs mixing it with `11:50Z` atomically. At `12:10Z`
    deny a waiting `12:00Z` attempt and allow the new tick.
22. Commit a proven transient rejection of the daily send at `09:00Z`.
    At that commit require eligible work with a retry due at `09:05Z`.
    With activation at `09:00Z`, deny selection at `09:04:59Z`.
    In separate runs admit at exactly `09:05Z` or select then and
    move UTC back to `09:04:59Z` before admission. In the latter run
    preserve the retry and count. Admit once on fresh selection when due.
    In a separate outage run admit at
    `12:00Z` with the original work and provider key, two attempt IDs,
    and one success. Deny a further retry. Repeat with completion, cancel,
    archive or disable committed before admission, or a pre-existing
    cutoff **reached** by admission. No second send. A cutoff set at
    authoring that is still in the future permits the otherwise valid retry.
23. Repeat with a timeout. Record uncertainty, never automatically
    resend that slot, even after restart, replay or a title change.
    A stranded start also admits nothing. Both leave the next tick
    independent. On one task let two slots fail, one by timeout and
    one by proven transient refusal with its budget exhausted. Swap
    the outcomes. At zero attempt detail with both work rows included,
    the item totals match but the counts on the two work IDs must swap.
    With fake transport, accept case 22's temporary refusal only for
    the exact binding and request. Repeat with a reply for another
    attempt sharing its provider key, incomplete or conflicting evidence,
    a generic failure and rate-limit text alone. Each is uncertain.
    A proven permanent refusal is terminal without an uncertainty count.
24. Repeat case 22's outage with a cutoff-only extension at `10:00Z` from `13:00Z`
    to `14:00Z`. The timing edit ends the pending retry despite both
    windows being open at noon. No second or third start, replacement,
    pre-origin opportunity or recovery entry. An explicit request for
    that ID fails atomically. Reverting the edit does not revive it.
    As a control, leave the policy unchanged. With three attempts allowed,
    a second transient refusal at noon permits the third at `12:05Z`.
    A timing edit between those two attempts must block the third.
25. Restore a target at noon after cancelling unstarted daily work.
    Verify one case-18 successor and no extra work on replay. A stale
    caller clock cannot recover yesterday's slot. A future caller clock
    cannot expire today's queue. A newly authored backdated policy at noon
    cannot recover `09:00Z`. Include a finite sibling with its own grace,
    exercise the combined limit and rollback, then verify both late
    handling values and the original selection clock on replay.
26. Evaluate the daily policy effective at noon with a backdated
    `09:00Z` start. At historical `08:00Z` and `10:00Z`, today's slot
    is absent. With a one-result page spanning three days, return
    tomorrow's slot first and the following day's slot on continuation.
    An origin exactly at today's slot admits it, one nanosecond later
    excludes it.
27. For ten-minute slots observe `12:10Z`, restart and sample `12:09Z`
    in a new interval activated at or before that sample.
    A committed `12:10Z` success prevents creating or attempting `12:00Z`.
    Repeat at `11:59Z` when `12:00Z` looks future. A recorded miss at
    `12:00Z` also excludes that slot. With only a prior observation or
    future queued work, the fresh sample controls. Recheck a stale
    selection after a later success commits. At `11:59Z` after the
    correction, switch the continuing intent from grace to `skip`.
    Repeat with success under `skip` and an edit to grace. In both
    runs exclude noon from selection, clean up unstarted noon work
    under §4 and deny admission at noon even with valid activation.
    Preserve attempted work, the next `12:20Z` tick and finite siblings.
28. In case 22's outage rename the task between attempts. The second rendering
    uses the new title with the original provider key. Replaying the
    first attempt preserves the old title. In separate runs hold the
    first retry pending. Read it with no attempt details before its
    retry time, at that time, after grace and with no worker or clock.
    With unchanged ledger state, return identical retry evidence,
    including `09:05Z` and `retry_policy=same_origin`. A title-only
    edit preserves that origin. A timing edit changes the field to
    `invalidated` even after reversal. Retain the stored retry time
    and deny a new attempt. If the edit commits
    while the first attempt is in flight, a later transient refusal
    finishes the work without scheduling a retry.
29. **Final missed slot.** On the successor, queue `18:40Z` with `skip`.
    Commit expiry at `18:41Z`, then correct UTC to `18:39Z`. In separate
    runs keep the policy, edit the route and reverse the edit. Preserve
    the miss in each run. A direct page of size one can still select
    `18:50Z`. Explicitly requesting the missed slot with or without a
    valid sibling fails before writes. A bounded update with only the
    missed slot and a finite `18:41:30Z` sibling fits limit one. The
    automatic planner writes nothing for the miss alone. No attempt at
    `18:40Z`. Replay returns the original queue receipt. Repeat with
    grace after committing a miss at the next tick.
30. **Handoff before admission.** In case 22 let A select the due retry
    at `09:05Z`. Before commit, an independent reader still sees eligible
    work, one failed attempt, the original retry time and `same_origin`.
    In separate runs invalidate A's interval before admission or force
    rollback after inserting the attempt. Neither consumes the retry.
    B activates at `09:06Z`, selects afresh and admits the second attempt
    once. After commit no owner may start it again. With no outcome yet
    and zero attempt details, verify one start, zero uncertain exchanges
    and no retry time or `retry_policy`. For `skip`, use a first attempt
    at `18:40:00Z` and a retry due ten seconds later. If A loses its
    interval before the retry starts, B activating at `18:40:11Z`
    cannot recover that slot, even inside the 60-second tolerance.
31. **Refusal ordering.** Use controlled outcome transactions for
    ten-minute slots. Start the `12:00Z` attempt at `12:04Z` under
    an interval active since noon. Record a `12:10Z` success before
    committing the earlier refusal. After a clock correction to
    `12:08Z` a five-minute delay gives `12:09Z`. With budget left, require
    failed work and `notification_retry_unavailable`. With exhausted
    budget require `notification_retry_exhausted`. In the opposite
    commit order, a valid pending retry stays protected but blocked
    after the later success. Never start it after clock reversal.
32. **Range boundary.** Use case 21's ten-minute cadence. Plan at
    `12:09:00Z` with a 30-second horizon.
    Serialize at `12:10:00Z`. The new tick is outside the planned
    range. No catch-up for `12:00Z` and no work or receipt solely for
    the new tick. The next fresh sweep can recover `12:10Z` once if
    still eligible. Repeat with a range ending exactly at `12:10Z`,
    then one ending a second later. Only the latter includes the tick.
    In another run plan at `12:11Z` for `[12:10Z, 12:21Z)` and recheck
    at `12:09Z` with valid activation. Defer noon and create only
    `12:20Z`. With an original evaluation of `12:10Z` and the same
    range, both future ticks qualify. Preserve independent queued work.
33. **Cancellation order.** Cancel several unstarted rows whose work
    IDs sort differently from their nominal times, including rows outside
    the selection page. Check ascending lexical work IDs in each direct,
    automatic and composite cancellation list and in compatible replay.
    Preserve the separate opportunity ordering for selected IDs and pairs.
34. **Invalid cleanup clock.** Queue the `12:00Z` slot of case 21.
    Activate at `12:20Z` and sample `12:10Z` under the cleanup lock.
    Invalidate the interval and abort without a miss or receipt. Correct
    UTC again to `12:09Z`. The old interval still has no authority.
    Reactivate there and take a fresh sample. The original slot may
    start once. In another run reactivate and sample at `12:10Z`
    instead. Only then may cleanup commit the miss for `12:00Z`.
35. **Historical delivery evidence.** After a timeout under grace,
    edit the policy to `skip`. Repeat with a pending retry instead.
    Request `schedule.show` v3 with full detail, with policies alone
    and with zero detail limits. Each returns only the §7 version error.
    V4 returns the current `skip` policy and, when included, the original
    grace work with its uncertainty or `retry_policy=invalidated`. The
    item uncertainty count survives omitted details. As a control, v3 still reads a
    `skip` task with finite grace siblings and no lifecycle grace history.
36. **Delayed refusal.** Start at `09:00Z` with a five-minute delay and
    a `09:07Z` cutoff. Commit the refusal at `09:04Z`, then repeat at
    `09:06Z` in a separate run. Both store `09:05Z`. In the second run
    fresh admission at `09:06Z` may start once. Deny a start at `09:07Z`.
    Without the cutoff, a second attempt at noon with a two-minute
    delay and refusal at `12:01Z` produces `12:02Z`. Grace still ends at
    `15:00Z` for the daily slot in case 20.
    Separately admit at `09:00:00.900Z`, record `09:00:00Z` and commit
    a refusal at `09:00:00.950Z` with a one-second delay. A `09:00:02Z`
    cutoff permits `09:00:01Z`, 100 ms after admission. A `09:00:01Z`
    cutoff precludes that retry. Never admit even a nanosecond early.
37. **Changing limits.** Schedule a retry with one start and a limit
    of two. At its due time lower the limit to one, including a run
    where the change follows selection. Deny the start. Repeat with
    a missing or invalid limit, including on an otherwise ready first
    send. For each binding verify one warning per cycle identifying the
    phase and cause. Preserve the time, count and readback. Restore a
    limit of three and allow one freshly selected, otherwise eligible
    attempt. In a separate run lower the limit to one before the first
    refusal commits. Require terminal exhaustion even after a later increase.
38. **Invalid outcome time.** On case 22's noon recovery activate at
    noon, admit the second attempt and receive a proven temporary refusal.
    In separate runs sample unavailable UTC and `11:59:59Z` at commit.
    Both preserve the refusal, report the respective clock failure and
    leave failed work without a retry time. For each clock fault require
    `notification_retry_unavailable` with a total limit of three and
    `notification_retry_exhausted` with a total limit of two.
    After reactivation, only a distinct eligible tick may proceed.
39. **Worker visibility.** With already queued work, inject each clock
    fault at selection and again in a separate run at attempt admission.
    Exercise both lifecycle branches. Verify one diagnostic with the
    correct phase and cause, no call, unchanged work, count, retry time
    and attempt history. A healthy empty queue or stale claim after
    ordinary handoff produces no clock diagnostic.
