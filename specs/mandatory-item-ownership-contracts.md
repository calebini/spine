# Mandatory ownership — authoring and offline evidence

Status: **Candidate · SPINE-112 · 2026-12-26.** Source only. Companion
to [mandatory ownership](mandatory-item-ownership.md) and
[Calendar storage](application-calendar-storage.md). No command is
activated and no schema version or migration is allocated. The
[registry](../contracts/mandatory-item-ownership.v1.json) and
[pins](../contracts/mandatory-item-ownership-pins.v1.json) are not
runtime capability declarations.

## Local entry boundary

At successor cutover the trusted-local caller submits the closed
[authoring envelope](../contracts/schemas/mandatory-item-ownership/authoring.schema.json)
as the entire input for a listed command. Match the exact dispatched
command; never dispatch on an untrusted inner name. There is one
`create_owner_scope` beside `request`. No command ID, actor, time, dry-run
or correlation override here. Keep the existing transport/context,
command ID namespace, command names, field validation and domain semantics.
No stripping the envelope to retry on a predecessor. Old authoring clients
must upgrade. Exact historical replay is the only unwrapped write exception.

Apply Draft 2020-12 with pinned local references and asserted formats;
reject duplicates before parsing into a mapping, invalid Unicode, invalid
Gregorian UTC instants and suffix controls on IDs. The typed scope uses the
existing web owner union with strict bootstrap ID endings. Native event and
task branches close the field sets; delegated values such as anchors,
roles, priority and visibility must also pass the full predecessor
[command contract](agent-command-contract.md), **not** JSON shape alone.
Require exactly one matching schedule-create version (v2 through v6),
or the exact builder, resolver or single-related-task body as dispatched.
An archetype or delivery scope inside a request is not an access owner.

Validate the active reference and scope authority on preview and before
fresh writes under lock. A successful [preview](../contracts/schemas/mandatory-item-ownership/preview.schema.json)
requires outer `ok=true`, copies that same scope and embeds the unchanged
command-specific success object (including its own `ok=true`).
For [build](schedule-operator-tools.md), wrap
`result.schedule_create_request` as `schedule.create` with that scope;
the builder is not an approval or proof. For
[resolve](subject-timezone-contracts.md), include the envelope tag
and owner in the protected proposed-create binding. Carry the original
v6 proposed body plus the returned guard into the owned create. A changed
scope invalidates the guard; a fresh direct create without reliance or
after only a dry run still performs its own checks. Preserve denial,
revocation and release checks. No preview ownership, guard from dry run,
web creator right, rendering approval or route authority. Write successes
(including hypothetical dry runs) retain the inner response shape. Errors
remain ordinary failures, never nested in a success wrapper.

Do **not** apply this wrapper on protected web, generated, bound-agent
or import paths. Use their single [admitted sources](mandatory-item-ownership.md#supplying-the-scope).
Enforce one header and revision per new item at outer finalization across
all paths. A composite successor must define unique approved per-child
paths before activation; it cannot reuse a single local owner ID for many
children. Reuse existing generated and proven web derivations.

## Replay and evidence

Use Spine canonical JSON v1, UTF-8 bytes, SHA-256 lowercase hex without
a prefix for every digest here. The [owned intent](../contracts/schemas/mandatory-item-ownership/intent.schema.json)
commits to the exact command, owner and digest of the predecessor's
normalized **request** replay facts (before generated results, not raw
transport bytes). Preserve command-specific equivalences and freshness;
e.g. v6 retains the original subject-local expression and excludes the
guard and answer. Retain the normalized domain facts and their original
evidence. Bind the owned intent and its digest in the restricted outer
receipt evidence; do not substitute this digest for existing version,
domain or full semantic-facts hashes. No child receipt. No new public
evidence fields or access paths.

For native task creates normalize `subject_roles` before hashing:
reject duplicate (subject_id, role) pairs, materialize omitted status as
`active`, sort by unsigned UTF-8 bytes of subject_id then role, and omit
an empty set. Compare the normalized set including status. A task role
named `owner` has no bearing on the separate access scope.

Use `spine.command-id.v1` with the actual outer command and command ID,
prefix and row role `item_access_owner`, path `/create_owner_scope`.
Keep inherited receipt derivation. A retry resolves the global command ID
and enforces replay authority and current disclosure before revealing
identity or comparing intent. Require the **same family** and compatible
domain request and exact owner. Replay returns only permitted original
evidence, not a new adoption, re-resolved preview or epoch increment.
Never match a legacy receipt by inferring the owner from a current header.
On an unknown commit outcome reconcile by the original authorized receipt,
never a changed default or automatic fresh command ID.

For these local commands, classify by recorded receipt evidence: pre-cutover
bare (legacy) versus successor owned intent. After authorized lookup, bare
to legacy uses original replay rules **without** an owner comparison.
Owned to legacy and bare to owned both fail as incompatible replay
(`semantic_conflict`, `command_id`, exit 6), even after matching offline
adoption. Only absent receipts take the fresh bare-write missing-scope
branch. A malformed successor receipt is corruption, never legacy evidence.

For all six commands, including owned `subject_timezone.resolve` and
v6 create, **outer ownership refusals** use the common command failure
`{ok:false,command,error:{code,message,field}}` with a nonempty message,
not the closed timezone failure variant. This discriminator is the failing
layer, not a change to the timezone schema. Preserve protected denials
and inner timezone failures unchanged; never expose a scope failure in
place of a required non-disclosing denial.

For authorized local callers the [guard witnesses](../tests/fixtures/mandatory_item_ownership/guards.json)
fix owner-related errors and CLI exits. Missing owner (including a fresh
bare write with no prior receipt) is `missing_required_field`; conflicting
targets or malformed scope are `invalid_request`; a second access scope
inside the body is `unsupported_field`. Report these at `create_owner_scope`
or `request.create_owner_scope` respectively, exit 2. A wrong envelope
command or version is `invalid_request` at that field, exit 2. Use
`referenced_row_not_found` (4) for a missing target and
`invalid_state_transition` (2) for an inactive one, at `create_owner_scope`.
A well-shaped changed owner on authorized replay is `semantic_conflict`
at `command_id` (6), before fresh owner lookup. Preserve inherited
non-disclosing denials and other domain errors. No writes on refusal.

## Private one-time cutover

The [cutover shapes](../contracts/schemas/mandatory-item-ownership/cutover.schema.json)
are offline artifacts, **not** CLI requests. Apply the
[exclusive protocol](mandatory-item-ownership.md#3-one-time-migration).
The exact nonempty inventory is the complete hash preimage. Sort by
unsigned item-ID UTF-8 bytes ascending, no duplicate IDs even with different
versions or targets. Inventory `item_id` is an existing nonempty stored
identifier, not a new local input: preserve its exact UTF-8 bytes, even
a historical trailing control, escaped in JSON. Do not trim or normalize;
display escaped for review. This exception does not apply to owner IDs.
Bind
physical instance, predecessor schema (positive decimal), exact existing
access row or explicit null and every version/scope. Review visibility
including history. Verify real approval authority, time, reference and
exact inventory digest separately; a matching hash is not consent.
Under lock recompute that identical inventory from canonical facts and
the authorized mapping. No skipping, guessing or overwriting. Empty
means **no** plan, approval, owner receipt or ownership effects, not a
zero-length assignments array or access bootstrap.

For nonempty cutover use the registry's internal migration command,
command ID prefix plus inventory digest, command-derived receipt ID
(prefix and role `command_receipt`, path `/`) and one owner ID per
zero-based sorted assignment at `/assignments/{index}/create_owner_scope`.
No caller-supplied IDs. Fence collisions, interrupted work and completed
steps under [storage rules](STORAGE_ATOMICITY_SPEC.md). Bind the exact
approval digest and inventory digest to the restricted receipt result,
actual migration actor, action time and assignment count; preserve the
approved inventory and decision as private audit evidence. The successful
receipt records the resulting singleton: advance access exactly once,
preserving every other field, or [bootstrap](local-ownership-bootstrap.md)
from verified physical identity at epochs 1/1. Reject invalid state and
overflow. One atomic offline step including coverage and index checks;
the receipt is evidence only after commit. Never infer success from a
plan, or retry an uncertain outcome as a new assignment.

## Verification boundary

The [source tests](../tests/test_mandatory_item_ownership_contracts.py)
verify the local reference graph, examples, deterministic hashes and
derivations, malformed envelopes and stale evidence. The configured and
absent-state examples use synthetic data only. The guard cases also
illustrate [provisioning checks](application-calendar-storage.md#writer-safety-and-recovery):
check each affected group's **net final** heads at plan and locked apply,
including pending starts. These are decision witnesses, not new wire
codes, online quotas, maintenance thresholds or an alert format.
Actual authorization, replay, issuer binding, no-effect and failure
checks, all-writer atomicity, cutover and recovery require implementation
tests. No fixture grants permission, emits a notice or proves a migration.
