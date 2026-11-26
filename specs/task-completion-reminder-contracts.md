# Task-completion reminders: machine-contract candidate

Status: source-only candidate, 2026-11-27. The [logical design](task-completion-reminders.md)
is ratified; this package has not been independently reviewed or activated.
The [manifest](../contracts/task-completion-reminder-fixture-manifest.json) maps
each command to its exact draft 2020-12 request and success-response schema.
The request fixture envelope selects the command; only its `request` object
is the CLI input. Response fixtures are whole command outputs.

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
An expired but active intent still counts. Authoring two policies and choosing
one later is not a successful partial outcome. A time-free task may be created
with its policy but no bounded materialization. No artificial due instant appears
in the result. Honor existing command-specific replay, conflict and validation
precedence. A compatible replay returns the saved response; a failed fresh
mutation persists no task, work, audit or receipt.

The materializing clock fact reports the supplied instant, trusted sample
taken under write serialization, effective floor, and selected opportunity IDs
in selection order. The floor applies to **new lifecycle work only**. A finite
sibling retains its own evaluation rules. Compare the combined selection to
the composite limit before any writes. Returned work IDs are unique; created,
retained and cancelled sets are disjoint. A cancellation-only result needs
nonempty cancellation evidence and no new or retained work. An explicit receipt
and an idle automatic cycle are not interchangeable; the latter writes nothing.
Dry runs describe the hypothetical result without storing a receipt or reserving
work. A later commit samples independently.

Opportunity paging retains the [notification cursor bindings](notifications.md#6-late-handling-density-and-bounded-evaluation),
including item/version, selected policy IDs and hashes, explicit evaluation,
range, filter and last ordering tuple. Bind the successor selector and each
family's versions. Do not use a moving wall clock as read-cursor input.
A stale cursor fails, rather than silently restarting or returning a partial page.
Frozen item/schedule reads must check representability **before** include filters
and detail limits; when incompatible return only the version error, directing
the caller to the successor read. An ordinary finite-only version remains readable.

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

## What the fixtures prove

Wire fixtures use illustrative IDs to isolate structural branches; computed
identity vectors, not those placeholders, are byte-level identity oracles.
The [behavior vectors](../tests/fixtures/task_completion_reminders/contracts/behavior_vectors.json)
express rolling windows, missed slots, cutoff and restart races, fair paging,
cleanup ownership, edit and route reversals, and mixed-policy limits. The
[offline checks](../tests/test_task_completion_reminder_contracts.py) do not
execute a Spine command or simulate durable transactions. Storage constraints,
worker interval evidence, exactly-once admission under contention, and actual
no-op suppression still require implementation and integration tests before activation.
