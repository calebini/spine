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

**Review amendment, 2026-12-13.** The proposed v3 work derivation below is
pending review and operator ratification. The ratified wire selectors, v2
preimages, canonical JSON version and replay rules remain unchanged.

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

**Protected selections.** After applying the creation floor and checking the
opportunity limit, classify each selected opportunity exactly once: mapped to
created/retained work, or blocked by a protected obsolete predecessor at the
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

A work ID is not a second entitlement to send. The logical slot is the same
task, proven continuing intent and nominal instant. Serialize the decision
across all revisions: preserve cancelled history; allow at most one runnable
replacement for an eligible instant with no protected predecessor. Any durable
attempt, positive attempt count or in-progress predecessor bars new work for that
slot. Revalidate at attempt start, not just during planning. No change to v1 IDs.

### Same-policy route restoration (proposed amendment)

The v2 work preimage identifies the root of each exact (opportunity, target,
policy origin) chain. Policy equivalence here concerns the policy binding.
Temporary loss of target actionability does not end policy ancestry. An
explicit change of binding still starts another v2 root, even on reversal.

Under the serialized write, resolve the exact current descendant and check
the logical slot across all origins. If the chain has a current row, retain
its ID subject to normal freshness and retry rules. Only a tip cancelled for
`notification_routing_changed` with zero attempts and no attempt row can
source a replacement. Recheck actionability, creation floor and protection.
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

**Storage boundary.** Schema 23 makes the whole tuple unique even for
cancelled rows. Changing the digest alone cannot work. A separately versioned
successor must retain uniqueness for roots, enforce one child per cancelled
source, keep the existing runnable-slot constraint and protected-history
trigger, and reject mismatched or attempted sources. Preserve all predecessor
rows and receipts. Verify the old catalog and reject unexpected lifecycle
source links before changing indexes. Verify the successor catalog and ledger
inside the same exclusive transaction. Roll back fully on failure. The offline
candidate uses 24 provisionally, pending review and allocation. Schema 23 and
older writers must reject that successor. Before an operator migration stop
writers and verify backup and restore. After commit, binary rollback alone is
unsafe. Restoring a pre-migration backup loses subsequent writes and requires
reconciliation of any external sends before resumption.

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
