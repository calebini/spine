# Spine Architecture

Status: Draft v0.2.6
Scope: Component boundaries, module posture, and runtime relationships

## 1. Architectural Doctrine

Spine is a **scheduling and coordination operating system**. Kinflow is a
family planner built on it. Family workflows are one use of the shared
coordination model, not the definition of that model
([Decision 0001](decisions/0001-kinflow-is-donor-not-foundation.md)).

Spine stores coordination truth. Tickerd keeps time. The governance authority
governs boundary crossing. Adapters touch the outside world. Applications,
local agents and dashboards consume Spine facts and propose actions; none
replaces the ledger.

### Who owns each guarantee?

| Layer | Responsibility |
|---|---|
| Kernel invariants | Spine preserves canonical identity and history, atomic mutations, applicable access and disclosure checks, safe command replay and recorded attempts before external writes. No application may waive these protections. |
| Service guarantees | Spine defines and enforces what each operation promises: for example, which instant a read represents, how long a page remains usable, what a delivery result proves and how bounded work fails. Different operations can warrant different guarantees. |
| Product policy | Applications choose among supported operations and decide how to collect intent, suggest defaults, refresh views and present results. Kinflow can suggest a family calendar; Spine validates the requested owner and determines access. |

Different products may need different guarantees. Choose the operation
whose contract meets the use case. As in [Decision 0008](decisions/0008-application-api-boundary.md),
the same operation makes the same promises to equally authorized clients.
An application cannot bypass a check by naming itself, falling back to a
weaker read or treating a displayed capability as permission to act.

For example, distinguish **which state a view represents** from **whether
the caller may still see it** and **whether an edit may proceed**. Kinflow
can decide when to refresh its calendar. Spine controls disclosure and
rechecks authority and applicable version preconditions at edit time.

When designing an operation, name the failure it must prevent before choosing
the mechanism. A stronger guarantee for one operation does not automatically
become a kernel invariant. Existing operation contracts govern until explicitly
revised; this distinction introduces no selectable consistency mode.

### Resource governance

Separate the result Spine owes the caller from the cost of obtaining it.
Use [four layers of assurance](operational-resilience.md#resource-assurance):

| Layer | What must hold |
|---|---|
| Correctness | Authorization, disclosure, atomicity, replay, temporal meaning and recovery hold even under pressure. No partial result disguised as success. |
| Structural bounds | Bound inputs, intermediate sets, fan-out, expansion and outputs. A page limit cannot excuse a scan of unrelated history. |
| Operational containment | Limit execution, memory, waits, retries and storage exposure. Detect exhaustion, stop safely and preserve cleanup and operator visibility. |
| Performance | Define supported workloads and exercise them on the supported build. Regressions block that release; measurements are not worst-case proofs. |

For each hard counter identify the failure it prevents, why existing
controls are insufficient and how to verify enforcement. A proxy for
cost need not be a permanent product constraint. Retire it only after
its independent protections have replacements and affected contracts
explicitly change. No client chooses a lighter profile. Database-specific
instruction counts and journal behavior belong in storage qualification,
not the meaning of an item or who may read it.

## 2. Boundary Summary

The [recurring-related-task draft](recurring-related-tasks.md) keeps recurrence
authority on the source event while a Spine-owned series rule generates ordinary,
independently completable tasks through existing relation, binding and notification
machinery. Durable occurrence assignments prevent duplicate generation; bounded
planning/reconciliation belongs to Spine, not a second recurrence engine or daemon.
This is a draft extension, not an implemented capability or a change to current
command or transport exposure.

The ratified logical [people and responsibility leaf](people-and-responsibility.md) builds on
subject identities, explicit memberships and item-versioned subject roles. Participation,
task assignment, resource ownership/access and notification routing remain distinct
Spine facts. Runtime 0.11.0 implements the complete local/protected successor family
without a new identity registry, daemon, authorization bypass, pack-owned people
state or schema-19 migration. A separately pinned people schema closure preserves
the frozen web bundles. The CLI remains trusted local; v3 HTTP uses existing
admitted identity and scoped directory/item permissions, not model-authored identity.

[Ledger instance identity](ledger-instance-identity.md) is Spine-owned authoritative
metadata, validated through bounded preflight and exposed by system.info v3.
Only explicit migration performs logical backfill; workers, adapters and web
provisioning cannot regenerate it. It detects accidental targeting, not impersonation.


Domain-attribute support is specified in [archetype-facets.md](archetype-facets.md)
and [Decision 0004](decisions/0004-versioned-item-facets.md). Spine owns registered
schemas and item-versioned canonical values; packs distribute definitions, not runtime
code or user data. Facets do not replace core scheduling semantics or external observation
provenance. Trusted-local commands and the additive permission-enforced
[facet web family](facet-web-admission.md) share canonical mutation handlers.
The CLI retains full local scope; HTTP requests use the selected operator's current
authority and protected receipt attribution. This is not verified authentication.

Spine owns:

- coordination item identity
- item versions and current pointers
- item lifecycle validity
- item relationships and dependency status
- subject, group, and participation references
- first-class location records
- time models and temporal anchors
- notification policy and work eligibility
- deterministic notification-opportunity expansion and work materialization
- generated work instances
- candidate actions
- external projection records
- side-effect attempts
- audit log and replay facts

Spine does not own:

- runtime tick loop mechanics
- process singleton ownership
- approval policy evaluation
- vendor APIs
- external rendering state
- side effects without a persisted attempt row

## 3. Shared Core With Profiles

The accepted [notification rendering definitions](notification-rendering-definitions.md)
keep reusable presentation configuration in Spine and bundled definitions in packs.
Spine resolves explicitly selected facet fields and persists deterministic attempt
evidence; packs do not execute renderers. Definition revisions are pinned by policy
application, current values and single-hop location labels are resolved at attempt
start, and reusable scoped disclosure is separate from catalog use or item read access.
Existing canonical locations are reused; no new venue catalog is implied.
This accepted design adds no current runtime capability
and does not move advisory execution, scheduling or delivery authority.
The ratified [rendering integration leaf](notification-rendering-integration.md) specifies
how this connects to storage, authoring, current-policy resolution and one immutable
final rendering per attempt. It delegates to the same ledger and permission owners;
it adds no daemon, renderer plugin runtime or separate send pipeline.

Spine SHOULD use one shared coordination core with profile-specific detail tables.

It MUST NOT split event scheduling and task management into unrelated services joined by glue. They share subjects, time, locations, dependencies, notifications, work generation, audit, projections, and daemon processing.

It also MUST NOT collapse task and event semantics into a single overloaded lifecycle.

Recommended shape:

- `coordination_items` for shared identity and state
- `coordination_item_versions` for versioned canonical facts
- `event_details` for event-specific facts
- `task_details` for task-specific facts
- `coordination_item_relations` for graph structure
- shared supporting tables for subjects, time, locations, policies, work, projections, attempts, and audit

## 4. Runtime Relationship to tickerd

tickerd owns:

- heartbeat
- runtime cycle
- `active`, `observe_only`, and `suspended` modes
- health/readiness reporting
- singleton ownership
- daemon cycle cadence and overrun behavior
- reconciliation loop
- bounded work item processing

Spine owns:

- what exists
- what is due
- what is blocked
- what is true
- which work instances are eligible
- which candidate actions exist
- which state transitions are valid
- how canonical notification schedules produce bounded opportunities and durable work

The Spine tickerd adapter SHOULD map eligible Spine work instances to tickerd work items.

In `observe_only` mode, the adapter MUST inspect or report eligible work without external side effects.

In `active` mode, the adapter MAY process eligible work through an explicit processor. The adapter MUST start the work before invoking the processor and MUST persist the processor outcome as Spine work lifecycle state. Any external write MUST pass through Spine side-effect attempt accounting and any required governance-authority approval.

### 4.1 Ledger Verification Boundary

**Version boundary:** the admission rule below describes current formats
through schema 25. [SPINE-112 proposes a managed successor](STORAGE_ATOMICITY_SPEC.md#managed-operational-schema-spine-112-draft-successor-only)
with exact persistent inventory and bounded SQLite metadata. It is not
an active preflight requirement.

Interactive commands and runtime workers require fast admission to a current ledger, not an implicit forensic examination of the whole database. Their startup preflight is therefore a bounded structural check over file access, SQLite open behavior, the exact ledger-schema version, the schema-versioned object manifest, and the compiled contract requirements of the resolved operation. Its work MUST be independent of domain-row count and database-file size. Worker readiness MUST NOT depend on a cold-cache scan of historical coordination, notification, work, attempt, receipt, or audit data.

The executing Spine package owns both bounded-admission authorities. `spine.command-runtime-contract-registry.v1` maps each exact public command to read/write mode and exact required implemented contract versions; it is runtime capability metadata, not ledger truth. `spine.sqlite-schema-object-manifest.v1` maps the implemented ledger-schema version to required table, index, and trigger names, types, and canonical SQLite-definition fingerprints; it is generated or reviewed from the canonical schema/migration corpus, not learned from the target ledger. The command resolver, dispatcher, access classification, `system.info` capability projection, migration verifier, and startup preflight MUST share these authorities or prove exhaustive parity. Extra non-colliding SQLite objects remain outside Spine authority and do not block admission.

Worker preflight occurs before Tickerd kernel startup and before any work discovery, reconciliation, processing, attempt creation, or adapter access. It includes validation of the versioned operational-budget catalog in addition to the schema and runtime-contract checks. Failure or timeout leaves health `DOWN`, readiness false, emits the structured `ledger_runtime_preflight_failed` diagnostic—including deterministic budget violations for invalid configuration—and terminates that process nonzero; supervisor restart is the only retry. This preserves Tickerd's ownership of cadence and health mechanics while Spine owns the ledger-admission decision. A successful preflight permits Tickerd to enter its ordinary ready lifecycle but does not itself claim an `UP` cycle result.

Exact Tickerd package and capability admission occurs between Spine runtime-contract
validation and budget-catalog validation. `specs/compatibility.md` is the sole authority
for that provider baseline, descriptor verification, dependency diagnostic, planned
system-info readback, and safety-gate API mapping. Tickerd emits the generic
`event=safety_stop` envelope; Spine supplies bounded storage-domain `reason_facts` and
owns the thresholds and durability latch. Neither side duplicates the other's
authority.

Deep ledger verification is a separate operator and migration concern. It reuses the bounded schema checks, then owns full SQLite integrity checking, full foreign-key checking, and unscoped Spine domain-invariant validation, may take time proportional to ledger size, and is appropriate after storage incidents or before or after controlled migrations. The explicit deep path does not become a prerequisite for every command or daemon restart. Runtime writes remain fail-closed through foreign-key enforcement, relational constraints, triggers, transactions, command validation, replay rules, and mutation-scoped invariant checks. `specs/agent-command-contract.md` Section 5 is normative for registry entries, manifest identity and comparison, failures, and acceptance tests.

### 4.2 Operational Resilience Boundary

`specs/operational-resilience.md` owns the cross-cutting requirements for sustained
resource bounds, telemetry containment, disk/WAL pressure, worker failure isolation,
retry and crash recovery, Tickerd capability admission, timezone-data availability,
and operational qualification. It is a draft implementation target and does not imply
that the current runtime already conforms.

Spine owns work eligibility, attempt evidence, retry/recovery truth, and deterministic
failure classification. Tickerd owns cadence, ownership, health, readiness, and event
emission. Adapters own provider request mapping and outcome normalization. The host or
supervisor owns process restart, filesystem quotas, reserved capacity, and external
log rotation. None of those external roles may delete or reinterpret canonical Spine
truth.

A bounded response is not sufficient if its implementation first copies, counts,
hydrates, or sorts the complete ledger. Routine commands, dry runs, worker cycles,
discovery, expansion, and readback MUST be bounded by accepted request and configured
cycle budgets. Deep verification, backup, migration, export, and future archival remain
explicit offline/operator operations.

Long-running file sinks require process-enforced bounds even when the host also applies
rotation. Critical disk pressure must prevent new external effects before attempt
preparation, preserve committed truth, and avoid restart or diagnostic amplification.
Canonical ledger retention and archival remain a separate future lifecycle and are not
authorized by a low-disk condition.

## 5. Relationship to the Governance Authority

`specs/decisions/0003-role-based-governance-boundary.md` proposes that Spine name this relationship by protocol role rather than by repository, package, deployment, or product brand. Concrete component bindings belong to operational configuration.

Spine creates coordination pressure:

- an item becomes actionable
- a projection is stale
- a reminder is due
- a dependency puts an event at risk
- a user decision is needed
- an automation candidate exists

The governance authority constrains boundary crossing:

- allowed
- requires approval
- blocked
- needs evidence

Spine SHOULD persist candidate actions before asking any external approval or execution system to act.

## 6. Adapter and Projection Boundary

Adapters are replaceable projections or side-effect executors.

Examples:

- Google Calendar mirrors selected event views.
- Google Maps geocodes, enriches, or renders locations.
- WhatsApp and Discord deliver reminders.
- Local agents act on approved candidate actions.
- Dashboards render current Spine truth.

Adapters MUST NOT own canonical item state.

Adapters MUST write outcomes back as projection records, side-effect attempts, audit records, or explicit domain transitions.

Projection drift MUST be recoverable by replaying or reconciling from Spine truth.

## 7. Notification Scheduling Boundary

`specs/notifications.md` owns the canonical notification-scheduling semantics. A notification policy may express one notification, explicit target-relative offsets, or a bounded repeat window. Spine expands that intent into virtual notification opportunities and materializes selected actionable opportunities as durable `work_instances` rows.

Calendar notification cadence may reuse the frequency, selector, timezone-version, invalid-date, and DST-resolution semantics of `specs/recurrence.md`, but it does not create a recurrence set or store recurrence on a notification trigger anchor. Recurring-item notification policies bind to canonical item occurrences through current occurrence provenance before work is created.

Tickerd may initiate bounded materialization and process eligible work. It does not own notification schedule interpretation. Before an automatic cycle invokes a receipt-bearing provenance or materialization operation, the Spine scheduling service performs bounded read-only planning against current policy, recurrence, route, lifecycle, and work facts. Only a plan that can create missing actionable work or reconcile stale unstarted work is dispatchable. A planned skip is ephemeral runtime observation and writes no receipt, audit, provenance, work, or attempt row; repeated unchanged exhausted state therefore causes no ledger growth. Direct operator invocation of the public materialization command retains its complete receipt and replay contract. Repeated notification opportunities are separate work instances; adapter retries remain attempts or retry state for one work instance. No policy or opportunity may invoke an adapter directly.

`specs/notification-rendering.md` defines the implemented deterministic prose boundary for ordinary `notification_reminder` attempts. Rendering occurs only after existing freshness and late-handling gates grant attempt-start admission, uses the proposed attempt time plus current canonical item, target, occurrence/binding, and primary-location facts, and atomically persists immutable body evidence with the generic started attempt before external contact. It is a pure service/core concern with adapter-specific escaping at the edge; it does not make prose a scheduling fact or introduce a second attempt ledger. Contextual model-generated advisories remain a separate authority chain.

## 8. Composite Schedule Authoring Boundary

`specs/schedule-create.md` defines `schedule.create`, a provider-independent orchestration service over existing item, recurrence, notification, provenance, work, audit, and receipt authorities. It introduces no new canonical entity and MUST live in the service/command layer rather than core schedule normalization or an adapter.

`specs/schedule-show.md` defines the matching provider-independent read model. `schedule.show` aggregates current item and schedule truth with bounded policy, work, route, receipt, and side-effect-attempt evidence. It introduces no persistence and never treats its projection as a second authority. In particular, authoring commitment, virtual opportunity expansion, durable work materialization, delivery attempt, and delivery outcome remain separate observable lifecycle dimensions.

`specs/schedule-operator-tools.md` defines provider-independent operator compilation and projection conveniences. `schedule.build` resolves explicit input facts into a normal `schedule.create` request without consuming its command ID or writing ledger state. CLI `--compact` projects canonical schedule responses after command handling; it cannot replace, mutate, or become an alternate source for their full receipts and read models.

`specs/schedule-operations.md` defines the implemented provider-independent operational lifecycle layer. `agenda.show` is a computed cross-item read model, not an agenda entity or projection authority. `schedule.update` and `schedule.cancel` are composite services over existing item, recurrence, policy, provenance, work, audit, and receipt authorities. Their defining responsibility is atomic truth mutation plus mandatory stale-work reconciliation; they do not own recurrence math, notification cadence, delivery execution, or adapter state. The current schema-12 runtime declares the complete version family and proves it with behavioral tests.

`specs/relative-temporal-bindings.md` defines the implemented cross-item derivation layer. `schedule.related_task.create` is an atomic convenience boundary over ordinary task, anchor, `part_of`, binding, policy, provenance, work, audit, and receipt authorities. `schedule.binding.list` and `schedule.binding.reconcile` provide bounded eventual follow-source repair without synchronous source-mutation fan-out. Concrete target anchors remain the schedule authority for ordinary reads; binding revisions explain and govern derivation. Attempt-start freshness blocks stale follow-source work independently of sweep cadence. Tickerd may run the bounded reconciliation loop, but it does not own binding state or temporal derivation.

### 8.1 Notification Profile and Archetype Boundary

`specs/notification-profiles.md` defines the implemented reusable-reminder authoring layer.
Spine owns explicit item-archetype assignments, immutable notification-profile
revisions, scoped default bindings, and immutable application provenance because those
facts determine canonical scheduling intent. Item type remains the structural and
lifecycle authority; an archetype adds classification metadata, not a new execution
path.

A profile is an authoring template, not a second notification engine. Profile-aware
schedule orchestration resolves one exact revision, composes suppressions,
replacements, and custom additions, then persists ordinary item-owned notification
policies. Expansion, work, rendering, attempt admission, and delivery continue through
the existing authorities. Profile revision or binding changes never mutate existing
items through live inheritance.

Core and service code MUST NOT classify free text, consult agent memory, or infer
owner-scope precedence. The accepted command supplies an explicit archetype selection
and ordered scope chain. Agent interpretation remains outside Spine and becomes
canonical only through accepted command facts. Profile-aware behavior is implemented
through `spine.schedule-create.v2` and `spine.schedule-update.v2`, the sole high-level
schedule write contracts. Their closed request shapes remain unchanged. The proposed
rendering-definition selection requires successor versions of those v2 contracts;
it must not widen either current schema in place.

One fresh success is one database transaction containing the complete new item bundle, initial policies, requested recurrence provenance and bounded work, one audit, and one command receipt. The orchestration service reuses internal deterministic domain and persistence functions; it MUST NOT chain public command handlers whose independent commits would expose partial state or synthetic subcommand receipts.

An explicit or named context-default delivery target resolves only to an existing canonical route. Transport context cannot approve, create, update, or send through that route. The governance authority retains approval authority, and adapters remain inaccessible until later durable work processing passes the ordinary side-effect-attempt gate.

## 9. Scheduled Contextual-Advisory Boundary

[Cross-System Execution Architecture](cross-system-execution.md), architecture
`cortext.cross-system-execution` at `0.1.0-draft.1`, is the proposed shared design
reference for coordination, governance, execution and consumption. This is a design
link, not cross-repo adoption or runtime conformance. The advisory profile below
retains its complete requirements; the shared draft does not supersede them.

`specs/contextual-advisories.md` defines the draft cross-system boundary for one notification-template activation to request at most one governed, bounded, read-only agent run. Accepted enrichment and ordinary-reminder fallback share one logical delivery identity; a failed or unavailable enrichment preserves the ordinary reminder only while it remains independently eligible. Accepted `no_action` means ordinary fallback unless intentional silence was explicitly permitted. Persisted content selection prevents late advice from creating a second notification. Spine remains the coordination and schedule authority; the governance authority owns authorization and evidence acceptance; the agent runtime owns bounded reasoning and allowed tool use; the existing delivery path owns contact with a destination. Activation schemas and runtime support are not yet implemented.

Cross-system contracts name these roles rather than their implementing components. Agent plans, tool choices, and generated prose are execution evidence, not canonical coordination truth. No model or tool is invoked during deterministic schedule expansion, and no agent outcome may bypass source-freshness checks or Spine's attempt-gated notification pipeline.

`specs/schedule-primary-location.md` defines the prerequisite public activation of the existing first-class location model on schedule create, update, readback, builder, agenda, and compact surfaces. It creates no location authority outside `locations` and `item_locations`, never lets location timezone alter schedule time, and does not make current notification work location-sensitive.

### 9.1 Advisory-specific versus reusable execution boundaries

The proposed [Decision 0005](decisions/0005-profile-scoped-advisory-execution.md)
separates advisory-profile bindings from reusable external execution responsibilities.
Activation, permitted coordination scope and exact source dependencies, execution
request, native run/evidence, and result consumption MUST remain distinguishable.
For advisory v1 they retain the event/location/notification requirements in Section 9;
the distinction permits no generic bypass or new supported execution mode.

An external workflow's future waiting and step mechanics must not be encoded in
reminder work status, delivery retries, or advisory expiry. Scope-wide work and new
result consumers need their own contracts. Existing item-bound work and candidate
actions are not an implicit universal process model. Native governance and evidence
semantics remain owned outside Spine, while canonical item transitions and the
existing side-effect attempt gate remain Spine-owned. Exact native attempt/retry
mapping precedes advisory implementation; general workflow support remains outside
this slice and is not a prerequisite for advisory v1.

## 10. Suggested Future Package Boundaries

Implementation directories should be added when behavior exists:

- `src/spine/core/` for pure domain rules and deterministic state transitions
- `src/spine/models/` for storage-facing records or typed data shapes
- `src/spine/services/` for orchestration that stays provider-agnostic
- `src/spine/adapters/` for database, tickerd, and vendor integration boundaries
- `src/spine/protocols/` for stable public interfaces

Core code MUST NOT depend on adapters.

### 10.1 Internal application-operation refinement

The accepted [internal application operations](internal-application-operations.md)
leaf specifies incremental extraction into the existing `services` layer, with
`ledger` retaining concrete persistence and transaction ownership. It separates
family-specific command/replay adaptation from shared scheduling/binding/notification
operations, complete item-change composition, transaction-local state and synchronous
propagation. This is not a move of SQL into adapters or a new service process.
Feature contracts and [storage atomicity](STORAGE_ATOMICITY_SPEC.md) retain their
authority. The leaf's preservation gates do not change public contracts, activate
recurring tasks or claim that the current implementation already meets the target.

## 11. Proposed Identity and Access Boundary

`specs/accounts-and-chat-attribution.md` owns accounts, login identifiers, subject
bindings, and lower-assurance staging attribution. Observed chat metadata does not
prove web authentication; accounts and coordination subjects remain distinct.

`specs/identity-and-access.md` owns authentication/delegation architecture;
`specs/permissions.md` owns the full multi-user ownership, role, and grant model.
Single-operator mode gives the configured operator full application scope without
rewriting owners. Multi-user mode enforces subject/group resource permissions.
Identity posture is independent. First delivery targets `multi_user` with
`trusted_identity`: two honestly identified operators, not verified sign-in.
Permissions apply to the selected/mapped subject; impersonation is not prevented.

`specs/permission-enforcement-and-web-admission.md` develops the proposed persistence,
command/effect registry, verified web sessions, revocation fences, bounded authorized
queries and delivery mandates. Section 1 scopes the immediate trusted-identity web
surface; verified sessions, recovery and protected agent admission remain deferred.
Account credentials, when introduced, remain
authentication state; access evidence uses existing canonical receipt/attempt authorities.
Unresolved multi-user authority choices remain disabled pending ratification. No runtime
or schema capability is declared by this reference.

Trusted selection must be limited to trusted devices/operators, not an openly reachable
website. Changing identity posture later does not replace accounts, subjects or owners.

Authentication adapters establish identity. Spine owns resource authorization; the
governance authority retains consequential-action approvals. Provider types remain
outside the command core. Human sessions and executor identities are separate.

The optional trusted-identity web backend calls shared command handlers directly. Today's CLI retains
direct trusted-local full ledger access; the worker remains a trusted local process.
`specs/trusted-multi-operator-web-api.md` defines the first HTTP/provisioning slice:
explicit selected-account context, a closed scheduling/catalog-use allowlist, and
separately versioned permission-scoped agenda/item projections. It must filter before
expansion and preserve domain transaction/receipt behavior. It does not authenticate
operators or change existing local command/worker semantics. Its schema-13 provisioning and wire artifacts are implemented; actual trusted-network
reachability remains a deployment prerequisite.
Web permissions do not constrain those host privileges. Mixed CLI/web/worker access
requires concurrency, stale-version, timeout, and retry tests before web release.
Existing local delivery is not claimed to enforce the deferred per-user mandate contract.

`specs/single-operator-admission.md` and `specs/openclaw-admission.md` retain the stronger
future target for protected executor admission and provider qualification. Moving CLI
behind that service or introducing an OpenClaw extension is not required now. These
draft references declare no implemented authentication or per-user isolation.


## Trusted web implementation boundary

Spine 0.4.0/schema 13 adds `spine.web` as a transport/permission adapter, with Flask
request handling and a bounded Waitress listener. It reuses canonical scheduling
handlers through an explicitly transaction-owning ledger connection. Local callers
retain their ordinary connection behavior. Accounts/access heads and immutable
revisions are ledger truth; a browser remains a projection. Offline schema pins and
compiled resolver identifiers must match before readiness. No CLI subprocess, external
schema lookup, OAuth server, OpenClaw extension or web-triggered transport send exists.

The backend is opt-in and deliberately unverified identity selection on a restricted
network. See `docs/TRUSTED_WEB_OPERATIONS.md`; verified admission is still deferred.

### Application-facing queries and commands

[Decision 0008](decisions/0008-application-api-boundary.md) places use-case
assembly in this backend. Spine supplies authorized facts, scoped action
eligibility and typed relationships; clients own presentation and interaction.
Use existing command semantics and transaction boundaries for writes.
The first application-level read is calendar range. The local 0.17.0
backend implements the [v1 route pair](application-calendar-contracts.md)
on schema 25. [Calendar v2](application-calendar-scalability.md) supersedes
it before rollout, not as a second supported calendar. This does not change
the independent-read API or require existing callers to switch.
