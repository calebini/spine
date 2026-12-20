# Task reminders that repeat until completion

Status: Ratified design v1.0.0 (SPINE-105), 2026-11-27; implemented for trusted-local use on schema 23.

**Review candidate, 2026-12-13.** Sections 4–6 clarify v1.0.0 and extend
its acceptance cases. The same-policy route restoration rule specifies how
to meet the existing one-runnable-row guarantee. Its new work derivation
and physical storage change are proposed for review and operator ratification.
Schema 23 cannot store that replacement. No selector or deployment changes.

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
- `late_handling` on the containing policy MUST be `{"kind":"skip"}`. Reject
  `deliver_within`; there is no caller-selectable catch-up mode for this schedule.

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
reports its own sample but writes nothing and reserves no slots: a later fresh
commit can select fewer slots. Compatible replay returns the stored result
without sampling again; the server sample is not a caller replay input.
Historical opportunity reads remain side-effect free. Frozen v1 clock rules do
not change, including for ordinary reminders in a mixed request.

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

In addition, a newly active delivery worker tracks its trusted UTC activation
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
cannot advance expiry. Fail the write if the sample is unavailable. A verified
worker activation strictly after `T` independently establishes a recovery miss.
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

Identical schedules copied through item revisions preserve intent and overlapping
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
- Restoring an earlier cadence or route on the same intent does not restore a
  cancelled row. If the shared slot is still eligible, selected for materialization,
  and has no in-progress work or attempt evidence anywhere in its lineage, the
  result MUST be exactly one runnable row for the current revision. When replacement
  is necessary, give it a work ID distinct from every cancelled predecessor, even
  if the restored schedule and route match a predecessor exactly. Repeated
  materialization retains that replacement. All replacements represent the same
  logical delivery slot; a new work ID is not a second entitlement to send.
- **Same policy, restored target.** A delivery target becoming inactive
  does not edit the policy. If the binding becomes actionable again before
  cancellation, retain equivalent work. If cleanup already committed
  `notification_routing_changed` on unstarted work, keep that row cancelled.
  When the same opportunity is selected again under §3's creation floor,
  bind the replacement to that exact cancelled row, preserving the original
  policy origin. Repeat this rule on each subsequent cancellation. A toggle
  alone never advances identity. An explicit policy edit and reversal still
  use the distinct origins of those edits. In both paths prove exact ancestry,
  preserve replay and check protection across the entire logical slot.
- In-progress work, any durable attempt, or a positive attempt count in that
  slot's lineage bars fresh successor work and a new delivery identity. Do not
  reset retry state. Only an otherwise-authorized retry on the original work
  can start, subject to the same freshness and time gates. A distinct new nominal
  instant is evaluated normally. Serialize this check against competing writes
  and attempt starts; it is not merely a planner filter.

The [machine-contract companion](task-completion-reminder-contracts.md) defines
the ratified successor preimages, proposed restoration derivation and
computed vectors. Existing v1 identities remain frozen.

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
7. A fresh direct write and a timed composite evaluated at `18:39Z` but
   serialized at `18:40:30Z` do not create the `18:40Z` slot. An earlier
   dry run may have shown it but wrote nothing. Replaying a committed request
   returns its original selection and clock evidence, even hours later.
8. With zero opportunities after cutoff and one expired unstarted row, cleanup
   produces only the cancellation ID and its audit/receipt. Replay adds nothing;
   the next unchanged automatic cycle makes zero ledger writes.
9. Extend only the cutoff, then separately change a cadence from ten to fifteen
   minutes from the same start. Test a future shared slot with unstarted work,
   a shared slot with an in-progress/attempted predecessor, and a new slot on
   the fifteen-minute cadence. Assert the §4 work IDs/classifications and no
   second delivery identity at a shared instant, including during an edit race.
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
    Separately queue `18:40Z` and deactivate the target without editing the
    policy. Reconcile, reactivate and reconcile again before `18:40Z`. Expect
    one cancelled row and one distinct runnable successor for the same
    opportunity and origin. Replay and overlap add nothing. Repeat the outage
    to prove a single chain. Without intervening cancellation retain the first
    ID. An in-progress predecessor or any attempt evidence bars replacement.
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
