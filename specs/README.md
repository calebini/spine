# Spine Specs

This directory contains Spine's normative design and compatibility promises.

Current spec surface:

- [Decision 0008: application API boundary](decisions/0008-application-api-boundary.md) and [Decision 0009: serve Calendar v2 on plain SQLite](decisions/0009-calendar-range-plain-sqlite.md) are accepted. [Calendar v2 (plain SQLite)](application-calendar.md) is the active specification implemented in `src/spine/calendar/` on Schema 26.
- [Calendar v2 scalability](application-calendar-scalability.md) and [Calendar v2 storage](application-calendar-storage.md) — superseded by ADR 0009 (historical SPINE-112 VM-step proof and custody architecture archived at `archive/spine-112-native-v2`).
- [Mandatory item ownership](mandatory-item-ownership.md) — ratified ownership policy; Calendar v2 indexes owned items synchronously and skips unowned legacy CLI rows until owned.
- [Calendar v2 wire and verification](application-calendar-v2-contracts.md) and [ownership authoring and offline evidence](mandatory-item-ownership-contracts.md) — machine wire schemas packaged for Calendar v2 (`/api/application/calendar/v2/{capabilities,range}`).
- [Calendar v1 design](application-calendar-view.md) and [wire contracts](application-calendar-contracts.md) — retired before rollout. Historical reference only.

- [Subject timezones](subject-timezones.md) — trusted-local home and travel preferences for new requests and optional display; no rescheduling. [Wire contracts and fixtures](subject-timezone-contracts.md); [schema 24 storage](subject-timezone-storage.md).
  - [Trusted-agent timezone scheduling](trusted-agent-timezone-scheduling.md) — ratified logical amendment v1.0.0 (SPINE-113), chat preview and guarded creation only. [Ratified v1 adapter contracts and fixtures](trusted-agent-timezone-contracts.md); not activated.
- [Group schedule projection to Google Calendar and Tasks](google-calendar-projection.md) — draft high-level design and [adapter contract](google-calendar-projection-adapter.md).

- [timezone-compatibility.md](timezone-compatibility.md): implemented automatic per-zone byte identity, trusted baseline schema/provisioning and coherent provider capture; no ledger migration

- [decisions/0006-evidence-bound-timezone-compatibility.md](decisions/0006-evidence-bound-timezone-compatibility.md): accepted logical v1.0.0 automatic per-zone byte-identity admission against trusted authored-release references; no release-pair allowlist or per-upgrade approval; SPINE-062 implemented by the timezone runtime contract

- [people-and-responsibility.md](people-and-responsibility.md): implemented in 0.11.0/schema 19; participation/assignment, scoped subject selection, person-filtered protected reads and role-only notification continuity; exact [machine companion](../contracts/people-and-responsibility.v1.json), separately packaged [schemas](../contracts/schemas/people/), [fixtures](../contracts/people-and-responsibility-fixture-manifest.json), and [operator guide](../docs/PEOPLE_COMMANDS.md). Existing interfaces remain valid; deployment/consumer adoption separate.

- [facet-schema-revision-readback.md](facet-schema-revision-readback.md): ratified trusted-local exact revision-to-root lookup and immutable definition readback; implemented in runtime 0.10.0/schema 19, no HTTP exposure

- [Independent activity reads](independent-activity-reads.md) — implemented v2 authorized schedule, occurrence and agenda reads in Spine 0.6.0 (SPINE-015). The application calendar design does not change this contract.

- `ledger-instance-identity.md`: implemented schema-14 immutable ledger identity, deterministic migration, bounded validation, system.info v3 and restore semantics

- `archetype-facets.md`: draft registered typed item facts, immutable schema revisions, archetype bindings, closed permission/cursor/work-continuity contracts, bounded readback/query and flight proof; not implemented
- [archetype-facet-storage.md](archetype-facet-storage.md): accepted v1.0 physical facet storage implemented by SPINE-027; canonical JSON/relational hybrid, typed indexes and migration/rollback; Section 7.1 facet-location freeze implemented in runtime 0.8.3/schema 18 (SPINE-038)
- [STORAGE_ATOMICITY_SPEC.md](STORAGE_ATOMICITY_SPEC.md): Spine-wide persistence/atomicity authority consolidation and feature-leaf delegation; draft, not a new storage runtime
- `decisions/0004-versioned-item-facets.md`: accepted logical core-versus-domain-data boundary and pack/schema ownership; physical storage design separately accepted, runtime pending

- `trusted-multi-operator-web-api.md`: implemented trusted web backend; identity selection, local provisioning, scheduling routes, bounded permission-filtered reads and replay; Kinflow is connected to staging; concrete requested work is tracked in the backlog
- `permission-enforcement-and-web-admission.md`: trusted multi-operator identification first; preserves deferred verified web/session, command/effect and delivery-enforcement contracts; no runtime declaration
- `permissions.md`: trusted web ownership/role/grant subset implemented; broader protected authentication and administration remain draft, with trusted-local CLI exception

- `accounts-and-chat-attribution.md`: immediate trusted web identification and observed chat attribution for distinct accounts/subjects; verified web login/recovery preserved but deferred
- `overview.md`: purpose, doctrine, ontology, and non-goals
- `architecture.md`: component boundaries and relationships to tickerd, the governance authority, adapters, and projections
- [internal-application-operations.md](internal-application-operations.md): accepted v1.0 internal scheduling/binding/notification operation ownership, complete mutations, transaction/page state and synchronous propagation; behavior-preserving RF0–RF3 design, implementation pending
- [cross-system-execution.md](cross-system-execution.md): proposed shared architecture `cortext.cross-system-execution` version `0.1.0-draft.1`; role ownership, capability adapters, evidence/budget/freshness boundaries and exact downstream references; no runtime or cross-repo adoption claim
- `operational-resilience.md`: draft cross-cutting resource bounds, failure containment, recovery, runtime compatibility, and operational proof requirements
- `compatibility.md`: implemented exact Spine-to-Tickerd package, capability, admission, diagnostic, v2 readback, and safety-gate contract
- `ontology.md`: first durable ontology and data model sketch
- `recurrence.md`: canonical flexible recurrence-set model, deterministic expansion and identity, mutation, and occurrence provenance
- `schedule-create.md`: implemented atomic operator-facing creation of one scheduled event/task, initial reminder policies, and optional bounded work
- `schedule-show.md`: implemented canonical readback of current schedule, notification, work, route, and delivery-attempt evidence
- `schedule-operator-tools.md`: implemented relative-event countdown request building and compact schedule operator projections
- `schedule-operations.md`: implemented cross-item agenda, atomic whole-schedule update, terminal cancellation, and mandatory notification-work reconciliation
- `relative-temporal-bindings.md`: implemented schema-8 cross-item temporal bindings, bounded discovery/reconciliation, and atomic related-task creation
- [recurring-related-tasks.md](recurring-related-tasks.md): ratified logical owner for series rules generating ordinary follow-source tasks per source occurrence; D-01–05 approved, bounded review chain complete, no runtime activation
- [recurring-related-task-storage.md](recurring-related-task-storage.md): ratified physical tables, immutable configuration/proof/history, slot and generation identity, indexes, all-writer freshness and migration contract under the storage owner; not implemented
- [recurring-related-task-commands.md](recurring-related-task-commands.md): ratified trusted-local rule command family, exact request/readback branches, bounded reconciliation, adoption/retirement/suppression, effects/errors, clocks and authenticated continuation; not registered
- [recurring-related-task-machine-contract.md](recurring-related-task-machine-contract.md): ratified source-only schemas, exact dependency/capability manifest, offline reference closure, computed identity/cursor fixtures and finite policy witnesses; all 18 runtime obligations allocated in the implementation plan, not fulfilled
- `contextual-advisories.md`: draft role-based contract for notification-template activation, governed read-only enrichment, ordinary-reminder fallback, explicit silence permission, and one logical delivery path
- [contextual-notification-experiment.md](contextual-notification-experiment.md): rough draft for useful or personable reminder additions from a small Impetus worker; separate experimental mode without governance, capture-only first; [handoff](../docs/CONTEXTUAL_NOTIFICATION_EXPERIMENT_HANDOFF.md) and [examples](../examples/contextual-notification-experiment.request.json), not implemented or adopted by Impetus
- [contextual-notification-live-capture.md](contextual-notification-live-capture.md): implemented offline synthetic-only consumer of the corrected Impetus live profile; counting, execution pins, usage/reservations and non-sending readback; no live-provider or real-reminder qualification
- [notification-enrichment-delivery.md](notification-enrichment-delivery.md): optional approved-source research and one enriched reminder with ordinary fallback; offline implementation, default off, no real activation
- [contextual-notification-real-capture-pilot.md](contextual-notification-real-capture-pilot.md): historical capture-only proposal, superseded for the selected slice by SPINE-074
- `decisions/0005-profile-scoped-advisory-execution.md`: proposed protection amendment separating advisory-specific requirements from future execution boundaries; preserves current contracts and does not add general automation
- `schedule-primary-location.md`: implemented primary-location authoring, mutation, readback, builder pass-through, and operator projections on scheduled events and tasks
- `notification-rendering.md`: implemented schema-9 deterministic ordinary-reminder prose and immutable per-attempt rendering evidence
- [notification-rendering-definitions.md](notification-rendering-definitions.md): accepted v1.0 design for owner-scoped facet detail rendering, exact policy selection, disclosure and attempt evidence; initial machine contracts/fixtures specified, not implemented
- [notification-rendering-integration.md](notification-rendering-integration.md): ratified storage, authoring/evidence successors, policy-specific continuity, permissions and bounded catalog-read integration; source-only machine contracts and computed fixtures, not implemented
- `notification-profiles.md`: implemented dynamic item-archetype catalog, reusable versioned notification profiles, deterministic scoped defaults, and snapshot application
- [task-completion-reminders.md](task-completion-reminders.md) — implemented trusted-local reminders on schemas 23–25. The ratified logical successor covers route restoration, [opt-in grace](task-completion-reminders.md#7-delivery-grace), verified retries and ledger-only readback. Schema 26 remains provisional.
- [task-completion-reminder-contracts.md](task-completion-reminder-contracts.md) — ratified wire contracts, identity derivations and offline fixtures. The [grace contract](task-completion-reminder-contracts.md#proposed-grace-contract) is a source-only draft.
- `owner-scope-discovery.md`: implemented bounded read contract for discovering canonical system, subject, and subject-group owner scopes without raw SQL
- `identity-and-access.md`: protected authentication/delegation architecture preserved as deferred; immediate trusted multi-operator scope is identified separately; not implemented
- `single-operator-admission.md`: deferred protected admission, command/effect permissions, replay, service grants, and deployment enforcement; not implemented
- `openclaw-admission.md`: deferred message-specific bridge and qualification, including sender evidence, isolation and audiences; no qualified provider build yet
- `agent-command-contract.md`: draft agent-facing command/request contract for authoring and inspecting Spine coordination truth
- `SPINE_SPEC_VERSIONING_AND_FREEZE_POLICY.md`: lightweight policy for spec versions, runtime declarations, and one-way freeze-manifest pinning
- `decisions/0001-kinflow-is-donor-not-foundation.md`: accepted decision on the Kinflow relationship
- `decisions/0002-first-class-delivery-targets.md`: accepted decision separating subject/group identity from delivery endpoints
- `decisions/0003-role-based-governance-boundary.md`: proposed decision keeping component and product names out of cross-system authority contracts

Executable contract artifacts:

- `../contracts/command-fixture-manifest.json`: manifest for MVP golden command responses
- `../contracts/schemas/command-response.schema.json`: shared command response envelope schema
- `../tests/fixtures/command_responses/mvp/`: golden MVP command response examples
- `../contracts/recurrence-fixture-manifest.json`: flexible recurrence contract fixture index
- `../contracts/schemas/recurrence-*.schema.json`: recurrence authoring, normalized-set, command, and occurrence-response schemas
- `../tests/fixtures/recurrence/contracts/`: initial flexible recurrence contract examples
- `../contracts/schedule-create-fixture-manifest.json`: atomic schedule-create structural fixture index
- `../contracts/schemas/schedule-create-*.schema.json`: atomic schedule-create request and response schemas
- `../tests/fixtures/schedule_create/contracts/`: initial atomic schedule-create structural examples
- `../contracts/schemas/schedule-show-*.schema.json`: canonical schedule-readback request and response contracts
- `../contracts/schemas/schedule-countdown-builder-*.schema.json`: deterministic relative-event countdown builder request and response contracts
- `../contracts/schemas/schedule-compact-response.schema.json`: compact schedule create/readback operator projection
- `../contracts/schedule-operator-fixture-manifest.json`: relative-countdown builder fixture index
- `../tests/fixtures/schedule_operator/`: checked-in operator-builder request examples
- `../contracts/schedule-operations-fixture-manifest.json`: implemented operational-lifecycle structural fixture index
- `../contracts/schemas/schedule-operations-types.schema.json`: shared operational-lifecycle machine types
- `../contracts/schemas/schedule-{agenda,update,cancel}-*.schema.json`: implemented agenda/update/cancel request and response contracts
- `../contracts/schemas/schedule-operation-failure-*.schema.json`: shared failure-response and state-aware semantic-failure scenario contracts
- `../tests/fixtures/schedule_operations/contracts/`: operational-lifecycle structural examples and no-mutation failure scenarios
- `../contracts/schedule-primary-location-fixture-manifest.json`: primary-location schedule contract fixture index
- `../contracts/schemas/schedule-primary-location-types.schema.json`: shared closed authoring, read view, and update-change types
- `../tests/fixtures/schedule_primary_location/contracts/`: primary-location structural examples and missing-reference scenario
- `../contracts/relative-temporal-binding-fixture-manifest.json`: relative-temporal-binding structural fixture index
- `../contracts/schemas/relative-temporal-binding-types.schema.json`: shared binding, revision, state, and readback types
- `../contracts/schemas/schedule-{related-task-create,binding-list,binding-reconcile}-*.schema.json`: implemented binding-family request and response contracts
- `../tests/fixtures/relative_temporal_bindings/contracts/`: initial binding-family structural examples
- `../contracts/spine-tickerd-compatibility.v1.json`: exact Tickerd provider baseline and Spine consumer requirements
- `../contracts/schemas/spine-tickerd-compatibility.schema.json`: machine validation for the compatibility agreement
- `../contracts/schemas/runtime-dependency-failure.schema.json`: planned fail-closed worker dependency diagnostic
- `../contracts/schemas/system-info-response-v2.schema.json`: implemented exact dependency-readback shape
- `../contracts/schemas/storage-safety-facts.schema.json`: bounded Spine facts carried by Tickerd's generic safety-stop envelope
- `../tests/contract/test_tickerd_compatibility_contract.py`: cross-repository compatibility and public-shape checks

Spec status labels:

- Draft: useful for design and implementation planning, but not yet version-pinned as a compatibility contract
- Accepted: a ratified decision or policy that future changes should explicitly supersede
- Canonical: version-pinned behavior with matching contracts or tests

Spine is currently in seed-spec phase, so the active documents are Draft or Accepted.

- [Synthetic contextual notification capture](contextual-notification-capture.md): implemented local contract and non-sending proof with Impetus.
