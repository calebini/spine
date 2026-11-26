# Task reminders that repeat until completion

Status: Draft v0.1.0 (SPINE-105); proposed behavior, not an advertised runtime capability.

Authority: This leaf proposes a successor to the schedule and target unions in
[notification scheduling](notifications.md). It does not change the executable v1
contracts or authorize implementation, migration, or deployment.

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
part of this draft. The existing explicit disable action is available to stop an
unneeded stream without completing the task.

## 2. Proposed policy and target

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
  cadence. The proposed first-slice range is `60..31557600` seconds, including the
  existing cadence ceiling; there is no implicit cadence. At most one active
  `repeat_while_open` intent per task is proposed as an initial guardrail. Other
  finite reminders remain legal under their existing limits. An expired cutoff
  does not implicitly disable an intent; explicitly disable or replace it when
  authoring a new stream under this guardrail.
- `cutoff_at_utc` is optional and exclusive, must be later than `start_at_utc`, and
  when supplied is a canonical whole-second UTC instant. Omission, not `null`,
  means there is no time cutoff. A cutoff is not a synthetic completion event.
- `late_handling` on the containing policy MUST be `{"kind":"skip"}`. Reject
  `deliver_within`; there is no caller-selectable catch-up mode for this schedule.

The proposed normalized target is
`{"anchor_role":"task_lifecycle","application_scope":"item"}`, binding the exact
task, with no recurrence or temporal-anchor reference. Only this target can use
`repeat_while_open`, and it cannot use the existing schedule kinds. A task does
not need a due date: an existing due date is independent, and editing or removing
it MUST NOT shift the reminder phase or enable a new first slot. The successor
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

**Skip applies to work queued before an interruption, too.** Each nominal slot
`T` has a dispatch interval `[T, E)` where `E` is the earlier of `T + 60 seconds`
(proposed ordinary worker tolerance) and the cutoff, if any. This does not grant
permission to materialize an overdue slot. The minimum cadence means two slots
of the same policy never have overlapping dispatch intervals. At or after `E`, no
new delivery attempt may start for that slot, whether it was materialized early,
leased, or previously attempted. `E` or a derived equivalent must be enforced in
both worker selection and the authoritative attempt-start gate.

In addition, a newly active delivery worker tracks its trusted UTC activation
time as a lower bound for admission of these slots. This is runtime evidence,
not item or policy state; merely activating does not write canonical ledger rows.
Startup, restart, and an observed transition from unavailable/inactive to active
establish a new bound.
Any slot nominally before the current activation time is missed, even if it
still falls in the ordinary 60-second window. A worker unable to prove its
current active interval or current dispatch time MUST NOT admit work of this
kind. Selection and the final attempt transaction use the same activation bound
and evaluate timing using a trusted worker clock, not a caller-authored timestamp.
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

Reconcile incompatible unstarted work via the existing freshness/reconciliation
ownership without weakening any synchronous mutation guarantees. Expired or
recovery-missed unstarted rows must not sit in the runnable queue indefinitely.
A successor contract must register a missed-slot cancellation
reason, used after existing semantic/route/lifecycle reasons; do not reinterpret a
frozen reason code. Protected retry, in-progress, and terminal rows retain their
history under the existing ownership rules, and must not be selected for a new
attempt after expiry or recovery invalidation. No replacement slot is minted for a
missed reminder, failure, or retry. No audit/work/receipt row is created merely to
account for an elapsed slot that never materialized. The sole delivery evidence
remains `side_effect_attempts`.

Identical schedules copied through item revisions preserve intent and overlapping
slot/work identity. Derive slot identity from the normalized cadence and nominal
instant under the successor schedule family; opportunity/work use existing
identity ownership with the logical task target, exact intent/policy continuity,
and existing route binding. Neither horizon, replay, activation time, task due
time, nor retry attempt changes identity. Start/cadence/cutoff edits create a
successor policy using normal version and replay rules; reconcile invalidated
work without causing duplicate delivery or reopening historical slots. Exact
successor preimages and edits that overlap already-attempted slots must be closed
with computed vectors before implementation. Existing v1 identities remain frozen.

## 5. Authoring, readback, and activation boundary

Proposed trusted-local entry points reuse the existing owners:

- Successors to `reminder.create`/`reminder.edit`/`reminder.disable` author or
  stop one direct intent on an existing task. As today, authoring alone does not
  imply materialization or delivery.
- A successor to `schedule.create` can atomically create one task with this
  direct reminder and optionally materialize a bounded range. For a standalone
  task with only lifecycle-targeted policies, it can omit `scheduled_time`; it
  MUST NOT create a dummy due anchor. When a task also has due-targeted policies,
  the normal due-anchor requirement still applies. A successor to `schedule.update`
  preserves the existing replacement, intent mapping, and reconciliation rules.
- Successor opportunity, materialization, and schedule readback surfaces report
  the policy start, cadence, whether a cutoff is present, and lifecycle/timing
  separately from materialized work and actual attempts. Report the selected
  range and do not imply unbounded work or guaranteed future delivery. Operators
  must be able to distinguish “while open, no time cutoff” from “ends at X”.

The above are draft command bindings, not permission to extend closed request or
response unions in place. Before implementation, close the wire and storage
representation, identity and cancellation vectors, lifecycle writer/worker
coverage, readiness/fail-closed behavior for legacy readers or writers, scheduler
activation evidence, and exact command versions. Existing clients and stored v1
policies keep their meanings. No new adapter, scheduler service, task status, or
attempt ledger is proposed. No automatic adoption of the new kind by old clients,
profiles, bundles, web/UI or agents.

## 6. Acceptance cases for the draft

1. A 10-minute schedule with no cutoff rolls through two adjacent/overlapping
   horizons on the same task. No duplicate work, drift, second task, or false
   exhaustion at a horizon edge. The same policy works on a task without a due
   date; an independent due-date edit does not change phase.
2. Start at `18:20Z`, cadence ten minutes, cutoff `19:00Z`: the nominal slots are
   `18:20Z`, `18:30Z`, `18:40Z`, `18:50Z`. A cutoff between slots also limits the
   preceding slot's dispatch window; exact cutoff time is ineligible.
3. During downtime several slots pass, both materialized and unmaterialized.
   Restart ten seconds after a nominal tick: no old slot starts, including that
   tick. The next original-phase slot is still eligible, with no catch-up burst.
   Compare a healthy cycle ten seconds after a previously queued slot, which may
   dispatch it under the bounded tolerance.
4. Completion, cancel, archive, or disable after planning but before attempt
   admission prevents dispatch. The owning mutation or subsequent scheduler
   reconciliation cancels stale unstarted work without altering already-attempted
   evidence; route and permission checks still apply. A no-op cycle writes nothing.
5. Reject events, recurrence-bound targets, cutoff at/before start, invalid
   cadence, a second active policy in this family, and catch-up late handling.
   Existing finite reminders, including their valid `deliver_within` branch,
   retain their behavior and replay identities.
