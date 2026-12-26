# Spine

**A local-first coordination ledger and planning fabric for agents.**

Plans should survive the agent that made them.

[Explore the Spine field guide →](https://calebini.github.io/spine/)
Operator documentation and ten interactive architecture diagrams.

Spine gives assistants and operators a durable, deterministic account of what is
planned, when it is due, how it relates to everything else, what work should be
generated, and what actually happened. Calendars, messengers, maps, dashboards, and
agents can project from that truth or act on it. They do not become the truth.

The difficult part of agentic scheduling is not creating a calendar event. It is
answering, later and without guesswork:

- What did the user actually ask for?
- Which local time, timezone, and timezone-data version governed it?
- Which recurrence and reminder rules were authored?
- What changed when the event moved?
- Which reminder opportunities became durable work?
- Was delivery merely planned, attempted, or confirmed?
- Can the same command be replayed without duplicating anything?

Spine is the system that keeps those answers.

## Why Spine Exists

An assistant can write directly to a calendar or send a message, but that shortcut
turns an external product—or the assistant's transient context—into an accidental
source of truth. It becomes difficult to distinguish intent from projection, current
state from stale state, and a requested side effect from a completed one.

Spine inserts a durable coordination layer between intent and execution:

```mermaid
flowchart LR
    A[Agents and operator tools] -->|versioned commands| S[Spine command and service layer]
    S <--> L[(Canonical SQLite ledger)]
    L -->|eligible durable work| T[Tickerd runtime]
    T -->|attempt-gated execution| X[Adapters]
    X -->|calendar, messenger, map, dashboard| E[External systems]
    X -->|outcome evidence| L
```

Spine stores coordination truth. Tickerd keeps time and runs bounded worker cycles.
Adapters touch the outside world. A separately configured governance authority can
constrain boundary-crossing actions. Each component has one job, and no projection is
allowed to quietly become canonical.

## What Works Today

An isolated [contextual notification capture demo](docs/CONTEXTUAL_NOTIFICATION_CAPTURE.md)
now connects real synthetic Spine event export to the independent deterministic
Impetus worker and retained, non-sending review. It supports optional fixture tools,
context-only wording and no addition, with separate states for failures and late work.
It does not enable real-reminder sampling or generated notification content.

The separate [live-profile capture](specs/contextual-notification-live-capture.md)
now supports synthetic source export to Impetus's counting-capable live profile,
with fresh format-2 bindings and retained non-sending readback. Its
[offline proof and operations](docs/CONTEXTUAL_NOTIFICATION_LIVE_CAPTURE.md) use
mocked providers. One separately authorized
[synthetic provider trial](docs/CONTEXTUAL_NOTIFICATION_SINGLE_TRIAL_REVIEW.md)
succeeded with no_addition and retained readback. The local SPINE-072 correction
preserves subsecond observation precision. Real-reminder disclosure and generated delivery remain
separate work.

The optional [enriched reminder path](specs/notification-enrichment-delivery.md)
connects explicitly approved event context, pre-reminder research and one ordinary
message with a validated addendum. Missing, failed, stale or late research takes
ordinary fallback; it cannot create a late second message. This library integration
is tested offline and disabled by default. See [operations and limits](docs/NOTIFICATION_ENRICHMENT_DELIVERY.md).
The [trusted-local staging pilot](docs/NOTIFICATION_ENRICHMENT_DELIVERY.md#trusted-local-staging-pilot)
can prepare a private preview for one reminder and capture an explicitly approved
result without enabling enriched delivery.
The earlier [capture-only pilot](specs/contextual-notification-real-capture-pilot.md)
is retained as superseded design history. Real-data access, providers and actual
delivery still require explicit configuration and authorization.


Runtime 0.11.2 repairs bounded reminder materialization when a follow-source task
is reconciled to a new due time. Replacement work uses the successor time and
policy version in the same transaction. The people and timezone capabilities from
0.11.1 are retained, with no ledger migration. See
[related-task operations](docs/AGENT_OPERATOR_GUIDE.md#atomic-related-tasks-and-temporal-bindings),
[timezone baseline setup](docs/TZDB_COMPATIBILITY_OPERATIONS.md), and the
[timezone contract](specs/timezone-compatibility.md).

Runtime 0.12.0/schema 20 adds [recurring-source related-task rules](docs/RECURRING_RELATED_TASKS.md):
one pickup, preparation task or follow-up per occurrence, with independent task
history, follow-source timing and reminders. Public activation and release
verification are tracked under [SPINE-095](docs/BACKLOG.md#spine-095--r4-recurring-task-activation-and-release-verification).

Spine `0.17.0` is an implemented alpha; its scheduling core is exercised in a staging
agent environment. The current SQLite ledger schema is version `25`. The trusted multi-operator backend is also running in staging on `cortext1`, with
operator testing through the connected [Kinflow frontend](../kinflow-web-ui/README.md).
Concrete operator-reported work is tracked in the [backlog](docs/BACKLOG.md);
this checkout version is not a deployment claim.

**0.17.0 rollout is blocked.** The local [calendar v1 backend](specs/application-calendar-contracts.md)
can [lose links or fail the entire read](docs/design-notes/calendar-read-scalability.md)
as accessible history grows. [Calendar v2](specs/application-calendar-scalability.md)
supersedes it for future adoption but is not implemented. The
[schema 24 → 25 index migration](specs/STORAGE_ATOMICITY_SPEC.md#calendar-relationship-index-spine-111)
belongs to the v1 baseline and does not resolve this blocker.

Version 0.16.0 adds [subject timezones](docs/SUBJECT_TIMEZONES.md) for explicit
trusted-local scheduling and display. Home zones and temporary travel periods
do not move existing items or reminders. Stop writers and verify a restorable
backup before upgrading schema 23 to 24. Migration does not set preferences
or grant access. Configure the local caller and preview keys separately.

Version 0.15.0 adds [reminders that repeat until task completion](docs/AGENT_OPERATOR_GUIDE.md#repeat-until-a-task-is-complete)
through the trusted-local commands. A standalone task needs neither a due date nor a time cutoff;
missed slots are skipped. The offline upgrade from schema 21 applies 22 and 23 in order.
Stop writers and verify a restorable backup first. Migration does not send or backfill reminders.

Version 0.14.0 adds the [trusted-local staging enrichment pilot](docs/NOTIFICATION_ENRICHMENT_DELIVERY.md#trusted-local-staging-pilot).
It does not enable enriched delivery, change existing command contracts, or add a
ledger migration. The release continues to require schema 21.

Version 0.13.1 clarifies version-specific location rules, aligns disclosure lookup
and revocation errors, and tightens v2 revocation record validation. It retains
schema 21, with no migration from 0.13.0 or changes to existing grants.

Version 0.13.0 adds [attached-field disclosure](docs/NOTIFICATION_RENDERING_GUIDE.md#2-record-reusable-scoped-disclosure):
approve an airport field for a route once, without maintaining an airport allowlist.
Existing exact-location grants and attempt history retain their original semantics.
Offline schema 20 → 21 migration requires a verified backup and stopped writers.

Version 0.11.0 adds explicit event participants and task assignees, scoped people
discovery, historical role readback, atomic scheduling v4 and permissioned
people-aware reads. Attendance, responsibility, access ownership and reminder
routing remain independent. Existing command versions and web routes stay valid;
schema 19 needs no new migration. See [people commands](docs/PEOPLE_COMMANDS.md).

Version 0.10.0 adds trusted-local `facet_schema.revision.show`: resolve any exact
historical schema pin to its actual root and complete immutable definition without
catalog probing. It adds no HTTP exposure or database migration; schema 19 remains
unchanged. See [exact revision readback](docs/FACET_COMMANDS.md#exact-revision-readback).

Version 0.9.1 repairs v2 notification-profile listing, including mixed v1/v2 catalogs
and pagination. It preserves historical decoders, existing cursor semantics and
schema 19; upgrading an existing schema-19 ledger requires no new migration.

Version 0.9.0 adds facet-aware notification details: versioned rendering definitions,
reusable destination-scoped disclosure, policy presentation pins, and exact attempt
evidence. Ordinary reminders remain unchanged. The local CLI gains v3 schedule
authoring, v2 profiles/full readback, and definition/disclosure commands; current web
and compact families stay unchanged. See [the operator setup guide](docs/NOTIFICATION_RENDERING_GUIDE.md).
Schema 19 requires an offline migration with all writers stopped and a verified backup.
An older runtime refuses the upgraded ledger; rollback pairs that backup with matching
old code and preserves the newer ledger. This checkout is not a staging deployment claim.

Version 0.8.3 adds the schema-17-to-18 location-freeze migration: locations referenced
only by facets now have the same canonical-field protection as primary locations,
including historical/non-queryable references. Existing values and notification
history are preserved. This does not activate facet-aware notification rendering.
Stop all writers and back up the ledger before migrating; older runtimes cannot open
schema 18. Rollback requires restoring the pre-migration backup with matching code.

Version 0.8.2 repairs CLI `schedule.show --include notification_profile` validation,
help, and diagnostics to match the existing readback contract. Ledger schema 17 and
public contract versions are unchanged.

Version 0.8.1 restores policy-specific notification lineage for preserved multi-policy
intents, including repeated facet copy-forwards; it requires no new ledger migration.
Version 0.8.0 adds permission-enforced facet HTTP commands and catalog grants to
the versioned storage and trusted-local commands introduced in 0.7.0.
Offline schema-15-to-16 and schema-16-to-17 migrations preserve existing data.
Existing item-version commands preserve complete facet snapshots; facet-only edits
retain semantically unchanged notification work. The dedicated facet API leaves
existing schedule and web read contracts unchanged. See the
[facet command guide](docs/FACET_COMMANDS.md) and
[facet API integration guide](docs/FACET_WEB_API.md), plus the
[storage handoff and verification map](docs/FACET_STORAGE_IMPLEMENTATION.md).

### Trusted multi-operator web backend

An optional backend now serves scoped agenda/items, canonical scheduling commands,
and archetype/profile reads for honestly selected operator accounts. It shares the
same ledger and command handlers as the CLI. Explicit ownership, group roles,
revisioned grants, atomic attribution, signed cursors, and bounded requests keep the
interface deliberate without introducing an identity provider.

This is **trusted identification, not authentication**. Restrict network access to
trusted devices. The existing Kinflow frontend provides connected read-only views;
verified sign-in and browser write controls remain separate work. Existing local CLI
and worker privileges are unchanged.
[Provision and operate the backend](docs/TRUSTED_WEB_OPERATIONS.md).

For new calendar integrations, follow the [calendar v2 design](specs/application-calendar-scalability.md).
Do not adopt the unreleased v1 calendar routes. Existing clients can keep
using independent reads; their v2 version is separate from calendar v2.

Spine 0.6.0 adds independent authorized v2 schedule, occurrence and agenda reads,
with selected-identity capability discovery, explicit optional-context/time
availability, and freshly fenced pagination. An unavailable follower no longer
prevents reading an independently scheduled event through v2. V1 reads and writes
retain their existing complete-or-deny rules. The complete v2 contract family is
packaged and admitted together; staging rollout and Kinflow adoption remain separate.
See the [read contract](specs/independent-activity-reads.md) and
[Kinflow handoff](docs/INDEPENDENT_READS_KINFLOW_HANDOFF.md).

### Atomic scheduling

`schedule.create` commits a scheduled event or task, its time facts, optional flexible
recurrence, reminder policies, bounded occurrence provenance, materialized work,
audit evidence, and one deterministic receipt in a single transaction. Either the
whole requested bundle exists or none of it does.

`schedule.update` and `schedule.cancel` apply the same standard to change: canonical
truth and stale-work reconciliation commit together. Already-attempted work remains
historical evidence rather than being rewritten as if it never happened.

### Flexible recurrence

The recurrence engine supports:

- local dates, local instants, and fixed UTC instants;
- daily, weekly, monthly, and yearly frequency;
- arbitrary intervals such as every three days;
- selectors, bounds, counts, exceptions, additions, overrides, and series edits;
- one-occurrence, this-and-following, and whole-series mutation;
- deterministic occurrence identity, provenance, diagnostics, and bounded pagination.

Timezone and timezone-database facts are explicit and replay-bearing. Local-time
expansion does not depend on whatever timezone data happens to be installed later.

### Recurring notifications

A notification can fire once, at explicit offsets, on a calendar cadence, or across a
repeat window—for example, “start two hours before, repeat every twenty minutes, stop
at the event.” Recurring-item reminders bind to canonical occurrence provenance rather
than duplicating recurrence logic inside the notification layer.

A standalone task can also [repeat a reminder until completion](specs/task-completion-reminders.md)
without a due date or a required time cutoff. The trusted-local command authors
one policy; the rolling scheduler queues upcoming slots and skips missed ones.
This does not change ordinary repeat windows, which still require a timed stop.

Spine keeps five lifecycle statements separate:

| Stage | Meaning |
|---|---|
| **Authored** | The item and policy are committed canonical truth. |
| **Expanded** | Virtual notification opportunities were calculated for a bounded range. |
| **Materialized** | Selected opportunities became durable work instances. |
| **Attempted** | An adapter-side operation was started and recorded. |
| **Delivered** | The adapter returned a successful terminal outcome. |

That vocabulary prevents “reminder set” from being mistaken for “message sent.”

Ordinary reminder prose is rendered deterministically at attempt time from canonical
item, schedule, occurrence, binding, and primary-location facts. It can produce useful
language such as “Reminder: Tee time at Lakeridge at 2 PM tomorrow” or “Reminder: Tee
time at Lakeridge in 1 hour” without making prose part of scheduling truth.

### Related plans and temporal bindings

Events and tasks share the same coordination core without being forced into the same
lifecycle. Spine can atomically create a task related to an event and give it either:

- a **snapshot** time copied from the source at creation; or
- a **follow-source** binding that can be deterministically reconciled when the source
  moves.

Bindings, revisions, `part_of` relations, due times, reminder policies, and work remain
individually inspectable. The high-level command adds choreography without hiding the
granular model underneath it.

### First-class locations

Scheduled items can reference an existing canonical location or create an inline
primary location. Location identity, address text, schedule timezone, delivery target,
and notification destination remain separate facts. Updating a venue does not silently
rewrite time or delivery semantics.

### Verified readback

Operators do not need raw SQL to determine what Spine believes:

- `schedule.show` returns the current item, schedule, recurrence, policies, work,
  routes, locations, bindings, receipts, and delivery-attempt evidence.
- `agenda.show` returns a bounded cross-item view of what is coming up.
- `schedule.binding.list` and `schedule.binding.reconcile` expose follow-source state.
- Full JSON preserves evidence; `--compact` produces chat-sized operator receipts.

### Durable side effects

No notification policy invokes a provider directly. Eligible work is processed through
the single generic `side_effect_attempts` ledger. Attempt identity, request evidence,
outcome, retry posture, and replay behavior remain durable even when an adapter or host
fails.

The included OpenClaw adapter supports a fake sender for end-to-end verification. Real
gateway delivery requires explicit operator configuration and opt-in.

Spine 0.6.1 keeps the gateway delivery idempotency key stable across retries of one
notification work instance while recording each attempt separately. Suppression of
duplicate delivery after an ambiguous timeout depends on the gateway honoring that
key; see [delivery compatibility](specs/compatibility.md#11-openclaw-delivery-idempotency).

### Sustained-operation safeguards

The current runtime includes:

- bounded command and worker preflight independent of ledger size;
- an explicit deep-verification path rather than a full integrity scan on every
  command;
- scheduler planning that suppresses durable receipts for unchanged exhausted work;
- bounded and rotated Tickerd event files;
- a pre-cycle storage safety gate;
- a monotonic SQLite durability-failure latch that prevents further effects after a
  disk-full or I/O failure;
- fail-closed worker readiness with structured diagnostics;
- exact admission of the audited Tickerd package, capability descriptor, and public
  API.

Spine protects canonical truth first. Recovery, archival, and retention remain explicit
operator concerns rather than permission to delete evidence under pressure.

## The Operator Journey

The preferred high-level path is intentionally small:

```text
schedule.build   → compile relative intent without writing
schedule.create  → atomically author item + reminders + optional work
schedule.show    → verify the committed truth and lifecycle evidence
agenda.show      → read a bounded cross-item schedule
schedule.update  → atomically change truth and reconcile stale work
schedule.cancel  → terminalize the schedule and reconcile outstanding work
```

Additional commands expose the lower-level recurrence, notification, provenance,
relation, location, work, and attempt surfaces. High-level commands compose those
authorities; they do not replace them.

## Core Invariants

1. **Spine is canonical.** External systems are projections or side-effect targets.
2. **Explicit facts beat hidden inference.** Time, timezone data, targets, versions,
   bounds, and policy are persisted when they affect behavior.
3. **Composite convenience is atomic.** A high-level command cannot expose a partial
   schedule bundle.
4. **Authoring is not delivery.** Creating or changing a schedule never claims an
   external message was sent.
5. **Every external effect has an attempt record.** Provider outcomes cannot bypass the
   durable attempt ledger.
6. **Replay is a first-class behavior.** Command IDs, normalized preimages, receipts,
   and deterministic identities make retries safe and auditable.
7. **Routine work is bounded.** Readback, expansion, worker cycles, diagnostics, and
   operational trails must remain controlled as history grows.
8. **Granularity is preserved.** Operator composites never erase access to the item,
   relation, recurrence, policy, opportunity, work, route, attempt, or audit facts they
   orchestrate.

## Quick Start

Requirements:

- Python 3.12 or newer;
- SQLite;
- `jq` for the executable first-success example;
- the exact audited Tickerd `0.2.0` distribution described in
  [`specs/compatibility.md`](specs/compatibility.md).

Create a checkout-local environment and install Spine:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev,test]"
.venv/bin/python -m pip install --no-deps /path/to/audited/tickerd
```

Create a disposable ledger and inspect the runtime contract:

```bash
.venv/bin/spine-ledger-migrate \
  --db /tmp/spine-demo.sqlite \
  --initialize-if-empty

.venv/bin/spine-command \
  --db /tmp/spine-demo.sqlite \
  --pretty system info
```

Run the complete fake-only first-success path:

```bash
PATH="$PWD/.venv/bin:$PATH" ./examples/agent-first-success.sh
```

The script creates a disposable ledger, authors recurrence and recurring
notifications, materializes work, proves observe-only produces no send, processes one
fake delivery, and verifies the final attempt evidence. It never contacts a real
destination.

For a zero-context walkthrough, continue with
[`docs/AGENT_QUICKSTART.md`](docs/AGENT_QUICKSTART.md). For persistent ledgers, worker
operation, and real-send controls, use
[`docs/AGENT_OPERATOR_GUIDE.md`](docs/AGENT_OPERATOR_GUIDE.md).

## Command Surface

The checkout installs these entrypoints:

| Command | Purpose |
|---|---|
| `spine-command` / `spine` | Versioned command and readback surface |
| `spine-ledger-migrate` | Schema migration and explicit deep verification |
| `spine-worker` | Tickerd-backed work execution |
| `spine-tickerd-runner` | Bounded foreground Tickerd integration |
| `spine-tickerd-observe` | Read-only eligible-work observation |
| `spine-seed-demo` | Deterministic local demonstration data |
| `spine-seed-canary` | Controlled notification-delivery canary |
| `spine-openclaw-smoke` | Fake-by-default OpenClaw delivery smoke |

CLI options precede command words:

```bash
.venv/bin/spine-command \
  --db /path/to/spine.sqlite \
  --input /path/to/request.json \
  --pretty \
  schedule create
```

Use `--dry-run` where supported to inspect normalized effects before mutation. Use
`--compact` for operator-facing output; retain full JSON when evidence or debugging
matters.

## Architecture and Boundaries

Spine is deliberately narrower than an “agent operating system.”

| Component | Owns |
|---|---|
| **Spine** | Coordination items, versions, relationships, time, locations, recurrence, notification eligibility, work, receipts, audit, projections, and side-effect attempts |
| **Tickerd** | Cadence, singleton ownership, bounded cycles, runtime modes, health, readiness, and generic safety-stop mechanics |
| **Governance authority** | Approval and policy for unsafe or boundary-crossing action |
| **Adapters** | Provider request mapping and normalized outcomes |
| **External systems** | Their own vendor-side state—not canonical coordination truth |

Core domain code does not depend on adapters. Provider-independent orchestration lives
in services. Machine-readable public agreements live in `contracts/`; normative
design and compatibility promises live in `specs/`.

## Current Boundary

Spine is substantial, but it is not finished.

Implemented today: the schema-25 coordination ledger, command contracts, recurrence,
notifications, atomic scheduling, operational lifecycle, readback, locations, temporal
bindings, deterministic notification rendering, dynamic item archetypes, reusable
notification profiles, durable attempt processing, Tickerd integration, and the first
storage-containment controls, trusted multi-operator web backend, and immutable ledger
instance identity. Kinflow supplies the existing connected read-only frontend under
operator testing. The backlog tracks concrete requested work; general staging and
frontend reviews SPINE-001–003 were withdrawn.

The trusted-local [recurring-source related-task family](docs/RECURRING_RELATED_TASKS.md)
adds one governed task per occurrence, with explicit following, restoration,
retirement and per-task reminders. Native [ownership bootstrap](specs/local-ownership-bootstrap.md)
does not provision web accounts or grants. The
[release evidence](docs/design-notes/recurring-related-task-r4-release.md) separates
runtime tests from the retained source-only wire examples and from deployment.

Still deliberately separate or in design:

- governed contextual LLM advisories and agent-generated enrichment;
- canonical archival and retention policy for long-lived ledgers;
- broader external projection adapters;
- production qualification across sustained load and failure campaigns;
- general approval-policy implementation, which belongs to the governance authority.

Draft work is not advertised as an implemented compatibility promise. See
[`specs/README.md`](specs/README.md) for status labels and the complete normative index.

## Documentation

The [Family Loop pilot](docs/GOOGLE_CALENDAR_PILOT.md) publishes a one-off class and a timed pickup to one dedicated Google calendar with `spine-google-calendar`. The [Google Calendar and Tasks projection design](specs/google-calendar-projection.md) describes the proposed one-way group calendar and personal task lists.

- **People and responsibility:** [People contracts](specs/people-and-responsibility.md) —
  event participation, task assignment and person-based reads over existing subject roles;
  access ownership and notification routing stay separate. Implemented local and
  protected successors, separately pinned schemas, and [operator examples](docs/PEOPLE_COMMANDS.md).

- **Ledger identity:** [Ledger instance identity](specs/ledger-instance-identity.md) —
  stable backup-preserved instance ID, schema-14 migration and system.info v3.


- **Versioned archetype extensions:** [Archetype facets](specs/archetype-facets.md) and
  [Decision 0004](specs/decisions/0004-versioned-item-facets.md) — typed domain facts,
  schema ownership and versioning; trusted-local commands implemented, web integration pending.

- **Historical schema discovery:** [Facet revision readback](specs/facet-schema-revision-readback.md) —
  trusted-local exact revision-to-root and immutable definition lookup, implemented
  in runtime 0.10.0/schema 19. No catalog probing, cursor setup or HTTP exposure.

Start with the document that matches the job:

- **Explore the illustrated product guide:**
  [Spine field guide](https://calebini.github.io/spine/) — operator chapters and a ten-view
  architecture atlas. Also open [`docs/site/index.html`](docs/site/index.html) locally, or follow the
  [`site preview instructions`](docs/site/README.md).
- **Understand the product:** [`specs/overview.md`](specs/overview.md)
- **Understand ownership and boundaries:**
  [`specs/architecture.md`](specs/architecture.md)
- **Review the contextual notification experiment:**
  [rough design](specs/contextual-notification-experiment.md) and
  [Impetus handoff](docs/CONTEXTUAL_NOTIFICATION_EXPERIMENT_HANDOFF.md) — opted-in
  reminder context and timing for useful or personable additions; a separate
  experiment without governance, capture-only first, not implemented.
- **Review the proposed shared execution architecture:**
  [`specs/cross-system-execution.md`](specs/cross-system-execution.md) — versioned
  coordination, governance, execution and result-consumption boundaries; draft,
  not an implemented cross-system capability.
- **Review the first trusted web API slice:**
  [`specs/trusted-multi-operator-web-api.md`](specs/trusted-multi-operator-web-api.md) —
  honest identity selection, scheduling, provisioning and permission-aware readback;
  backend implemented and used by Kinflow in staging; concrete requested work is
  tracked in the backlog.
  Identity selection is not verified authentication.
- **Review independent activity reads with unavailable linked resources:**
  [`specs/independent-activity-reads.md`](specs/independent-activity-reads.md) — ratified
  read authorization, temporal availability, and related-context disclosure rules;
  [machine contracts and fixtures](specs/independent-activity-read-contracts.md)
  codified; runtime still pending, tracked as SPINE-015.
- **Review the immediate account/onboarding proposal:**
  [`specs/accounts-and-chat-attribution.md`](specs/accounts-and-chat-attribution.md) —
  accounts and trusted web selection implemented for the backend subset;
  broader chat attribution and protected onboarding remain deferred.
- **Review the proposed resource permission model:**
  [`specs/permissions.md`](specs/permissions.md) — multi-user roles and grants,
  independent identity/access modes and the trusted-local CLI exception; the trusted
  web subset is implemented, with broader protected enforcement deferred.
- **Review the proposed enforcement and web-admission contract:**
  [`specs/permission-enforcement-and-web-admission.md`](specs/permission-enforcement-and-web-admission.md)
  — trusted multi-operator identification first; verified sessions, recovery and
  protected delivery deferred. Restricted trusted deployment only; no authenticated
  isolation claim. Draft, not implemented.
- **Review the proposed identity and access model:**
  [`specs/identity-and-access.md`](specs/identity-and-access.md) — draft authentication,
  subject mapping, group roles, and authorization; protected authentication deferred.
- **Review the deferred protected chat-admission design:**
  [`specs/single-operator-admission.md`](specs/single-operator-admission.md) and
  [`specs/openclaw-admission.md`](specs/openclaw-admission.md) — protected command
  admission and OpenClaw qualification; neither is implemented.
- **Review the travel-only OpenClaw integration:**
  [Confirmed travel in one WhatsApp group](specs/openclaw-travel-periods.md)
  — draft trusted-host contract for SPINE-114, not an enabled chat feature.
- **Test the separate trusted-Anchor CLI offline:**
  [Propose and decide](docs/SUBJECT_TIMEZONES.md#anchor-travel-pilot) on a
  disposable private ledger. No plugin; sender and handoff are agent-reported,
  not authenticated. Not enabled on a public release.
- **Operate Spine as an agent:**
  [`docs/AGENT_OPERATOR_GUIDE.md`](docs/AGENT_OPERATOR_GUIDE.md)
- **Reach a safe first success:**
  [`docs/AGENT_QUICKSTART.md`](docs/AGENT_QUICKSTART.md)
- **Inspect the public command contract:**
  [`specs/agent-command-contract.md`](specs/agent-command-contract.md)
- **Inspect machine-readable agreements:** [`contracts/`](contracts/)
- **Choose and track the next work task:**
  [`docs/BACKLOG.md`](docs/BACKLOG.md) — ordered work, dependencies, and acceptance criteria.
- **Review roadmap rationale and delivery history:**
  [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md) — larger initiatives and sequencing context.
- **Deploy the OpenClaw worker path:**
  [`docs/OPENCLAW_DEPLOYMENT_RUNBOOK.md`](docs/OPENCLAW_DEPLOYMENT_RUNBOOK.md)

## Repository Map

```text
specs/          normative design, invariants, and compatibility promises
contracts/      JSON Schemas, manifests, and cross-component agreements
docs/           quickstarts, operations, deployment, and implementation notes
src/spine/core/ pure deterministic domain behavior
src/spine/services/ provider-independent orchestration
src/spine/ledger/ SQLite persistence, migrations, and verification
src/spine/adapters/ Tickerd and external side-effect boundaries
src/spine/protocols/ stable public interfaces
tests/          unit, behavioral, migration, fixture, and contract proof
examples/       runnable safe demonstrations
deploy/         host-neutral deployment templates
```

## Verification

Run the local verification suite from the repository root:

```bash
.venv/bin/python -m unittest discover -s tests
.venv/bin/ruff check .
.venv/bin/python -m compileall -q src tests examples
```

Deep ledger verification is explicit because it can scale with database size:

```bash
.venv/bin/spine-ledger-migrate \
  --db /path/to/spine.sqlite \
  --verify-only
```

Do not place that deep path in interactive command startup or a worker heartbeat.
Routine commands and worker admission use bounded structural preflight instead.

## Lineage

Kinflow 1.0 is a donor, not the foundation. Spine carries forward its strongest
lessons—deterministic lifecycle discipline, reason-coded outcomes, replay safety,
attempt-ledger accounting, migration verification, and fail-closed adapter
boundaries—without inheriting its event-root ontology or family-specific core.

## License

MIT
