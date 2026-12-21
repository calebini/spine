# Trusted-agent timezone scheduling: adapter contracts

Status: **ratified v1 source contracts and fixtures, not activated**, 2026-12-21
(SPINE-113). Implements no commands and enables no channel.
The [ratified amendment](trusted-agent-timezone-scheduling.md) owns
policy. The [descriptor](../contracts/trusted-agent-timezones.v1.json)
selects the private Draft 2020-12 contracts and fixture inventory. The released
[timezone protocol](subject-timezone-contracts.md), CLI, web registry, worker
and schema 24 stay unchanged. There is no model-facing admission field.

## 1. What crosses each boundary

| Surface | Authoritative producer → consumer | Exact shape |
|---|---|---|
| Initiator | trusted host → permission evaluator and guard | [admission](../contracts/schemas/trusted-agent-timezones/admission.v1.schema.json) |
| Preview or create | isolated adapter → Spine, internally | [dispatch](../contracts/schemas/trusted-agent-timezones/dispatch.v1.schema.json) |
| Private success | Spine → isolated adapter only | Existing [resolve response](../contracts/schemas/subject-timezones/commands.v1.schema.json#/$defs/resolveResponse) or [v6 result](../contracts/schemas/subject-timezones/schedule-create-response.v6.schema.json) |
| Commit evidence | Spine → restricted ledger only | [attribution](../contracts/schemas/trusted-agent-timezones/attribution.v1.schema.json) and separate unchanged [conversion evidence](../contracts/schemas/subject-timezones/resolution-evidence.v1.schema.json) |
| Authorized reply | trusted projection → model and bound chat | [safe response](../contracts/schemas/trusted-agent-timezones/safe-response.v1.schema.json) only |

Require strict UTF-8 JSON, unique object keys, asserted formats, actual calendar
dates and UTC seconds, no leap seconds. Bound a dispatch to 65,536 bytes before
parsing; enforce all tighter inherited shape, byte and operation limits too.
Reject unknown versions, duplicate keys, extra members, invalid joins and
unsupported effects; schemas do not establish provenance or authorization.
Use Spine canonical JSON for equality and hash preimages, not transport bytes.

## 2. Host facts and current authority

No binding means off. The host selects the private lane before interpreting
text. Resolve exactly one enabled binding by ledger and trusted source
(integration account, conversation); require the bound reply path or do not
respond. The binding object is the complete approved snapshot, not an
enablement request. Pin the current ledger instance, realm and recovery epoch
from ledger access state. Require the exact agent, active adopted group,
ordinary membership, and modes in the amendment. No synthetic login account,
web chooser entry, actor fallback, role promotion or implicit creator rights.

Use stable, non-reassigned opaque references for integration, chat, sender,
message and account identifier. They are host handles, not raw provider IDs,
phone numbers, user names, content, secrets or hashes of guessable phone
numbers. Never recycle a namespace across rebinding or restart. Require a
stable per-conversation source message identity **independent of observed
sender**, original immutable source timestamp and unambiguous callback
association. Missing or conflicting host evidence disables this route.

Operator-only mapping: at most 256 active rows per binding. Select by exact
binding ID, generation and current source sender reference; require exactly
one approved active row. Its [requester](../contracts/schemas/trusted-agent-timezones/admission.v1.schema.json#/$defs/requester)
must identify an active person and agree with the observed sender. Never take
an actor from a quote, forwarded author, last turn or model payload.

- `subject_only`: account is null. Do not query or infer an account.
- `observed_account`: require all pinned account, identifier, binding and
  staging registration identities and revisions current, active, same realm,
  source and subject under [account attribution](accounts-and-chat-attribution.md).
  At commit and independently at each private-to-model or chat handoff,
  require **all four authorities** to participate synchronously in the
  corresponding fence (§4), even if hosted elsewhere. Serialize the final
  checks through the commit or handoff, respectively. A suspension,
  reassignment, revocation or revision change ordered first prevents that
  action. A change after commit but before release withholds the result,
  not the committed item. A prior read, cached revision or eventual notice
  cannot close that interval. If any authority cannot maintain this ordering,
  disable this mode; never downgrade to subject-only.

Both modes are unverified. Capture the original observation, binding and
requester together at ingress, before any asynchronous dispatch. The trusted
adapter pins the instruction to that operation before preview; ambiguous
intent cannot be treated as an instruction to schedule. Neither approval
nor account status lends any human permissions. Invalidate old generations on
change, revocation or re-enablement, including reuse of an old mapping; never
reuse a generation. Re-read the current approved binding and mapping, including
generations, at every authorization gate. Disable if freshness, host source
isolation, registration uniqueness or bounded access cannot be established.

## 3. Message correlation precedes command admission

Use a single serialized admission owner per ledger, including across binding
changes. A message key is exactly the ordered tuple `(integration_ref,
conversation_ref, message_ref)` within that ledger. One instruction, at most
one operation. The original observation must agree with the selected binding
on integration and conversation and with the requester on sender. Callbacks
must match the entire original snapshot. A different sender for the same key
is an error, not another operation.

1. Check both committed message claims (§5) and this owner's in-memory map by
   message key **before** preparing work. Atomically claim a new message before
   any callback; serialize simultaneous arrivals. Tag it as origin or confirmation,
   never both. Reject ambiguous or unsupported requests. Keep closed markers
   even after rejection or invalidation so replay cannot reinterpret a message.
   Do not persist a preview, guard, failed observation or reservation.
2. Require `0 <= now - occurred_at_utc < 900` elapsed seconds, using trusted
   UTC at each admission, commit and release. A confirmation must also fall
   at or after the origin within that original window and be fresh itself.
   No extension on retry. Keep each message's marker through **its own**
   900 seconds, even if its operation expires first. At most 256 live message
   slots across the ledger, including confirmations and closed markers. No
   eviction of live claims. Refuse unclaimed messages on overflow; keep
   existing claims and their original deadlines.
3. Use **one monotonic UTC watermark per ledger** for unknown messages.
   Admit only trustworthy original timestamps **strictly later** than the
   watermark and within step 2's age bounds. Before releasing serialization
   on any unmarked rejection (including overflow), advance it to the maximum
   of the prior watermark, trusted now **and the rejected source timestamp**.
   Include future timestamps even though their initial age check fails.
   Freeing slots never lowers it. An untrustworthy timestamp requires a
   proven upper bound covering that observation, or admission stays disabled.
   On startup, clock uncertainty, lost state or transfer, fence old callbacks
   and restore or conservatively bound the prior watermark and timestamps of
   all possibly lost claims, including future-dated rejections. Take the max
   with trusted now before reopening. A restart clock alone is insufficient.
   Require this guarantee from the host without writing per-denial ledger
   records. If it cannot be established, stay disabled. A known committed
   claim may still undergo protected replay within its original window when
   all gates are available. No cache miss proves freshness.
4. Only for a new origin compute `command_id = "tzchat_" + hex_sha256(C)`
   (lowercase), where C is canonical JSON of
   `["spine.trusted-agent-timezone-command.v1", ledger_instance_id, integration_ref, conversation_ref, message_ref]`.
   Pin `created_at_utc` to the origin timestamp, and use that instant for
   `relative_day.reference_utc`. Freeze the complete normalized v6 proposal,
   not a later interpretation of the text. A genuine new message can ask
   for identical work. A retry never changes the ID, timestamp or intent.
5. On duplicate, join the in-flight operation, reuse a still-authorized pending
   result after fresh checks (including current guard), or follow protected
   replay. Never independently preview or commit a second operation.
   An uncertain write is resolved by
   the same ID under serialization; absence of both a receipt and recoverable
   prepared state means stop. An unconfirmed proposal stays unconfirmed.
   No “try again with a fresh ID” on a lost reply.

### 3.1 An answer to a clarification is a new origin

`date_required` and `time_unresolved` close the unresolved operation:
no guard, confirmation, write or automatic retry. Keep its closed marker.
Only after authorized release, keep a single-use **in-memory** association
to the explicit choices until the original deadline. Do not copy raw text.
For example, “January 12” after “tomorrow at nine her time” supplies a
definite date, **not** permission to commit.

- Require a distinct, fresh, independently observed message at or after
  the original timestamp, uniquely linked to that unexpired question with
  identical binding, requester, sender and mapping generations. Recheck
  admission and claim it as an origin under §3; atomically consume that
  association. Ambiguous, lost, expired or already consumed context cannot
  supply omitted choices. Redelivery of either message uses its own claim,
  never a second clarification or confirmation.
- Reuse only explicitly selected item facts, time subject, unchanged wall
  components, people, delivery and reminder choices. Revalidate the full
  proposal, including all references, defaults and permissions. Do not
  inherit a resolved answer, prior reference instant, guard, authorization
  or instruction. A definite date replaces the relative expression with
  `kind: date`, preserving the requested clock time and skipping the
  reference conversion. A replacement local time likewise needs an
  unambiguous date. An explicit zone or instant as target ends the shared
  flow (§4); never transfer its choices to another authority.
- Derive the new ID and timestamp solely from the clarification's observation.
  A bare answer uses `preview_only` and needs a later distinct matching
  confirmation to create. Only an explicit instruction to schedule in the
  new message can select `schedule`, still with a fresh internal preview.
  If the proposal is incomplete ask for the missing choices; never guess.

## 4. Fresh application

The [unchanged v6 request](../contracts/schemas/subject-timezones/schedule-create-request.v6.schema.json)
has the agent actor, an explicit person as time subject, and the bound group
as recipient of an approved WhatsApp route. Validate the **resolved** route,
including defaults, against the bound integration, conversation and group.
A group or channel match alone does not establish the audience. A valid
v6 plan needs delivery and at least one effective reminder. In particular,
`notification_plan.mode=none` means direct policies, not zero reminders.
Ask for missing scheduling choices before dispatch. Never invent delivery
from the chat, timezone, assignment or membership. The logical Lynn example
assumes a complete proposal; the fixture explicitly requests a group reminder
ten minutes before. Reminder-free creation is not added here.

At admission and before authorizing a preview or write, check §§2–3 and
[permissions](permissions.md) as the member agent. Require an effective,
unexpired exact **subject** grant to this agent for `subject_timezone.use`
on this person's `subject_timezone_preferences` now. Independently check
creation, [people D-01](people-and-responsibility.md), catalogs, references,
rendering disclosure, route member approval and resulting release including
inherited effects under [protected creation](trusted-multi-operator-web-api.md).
Evaluate all defaults, requested assignments and references; never repair a
denial by dropping them. Use the same prospective group owner with null
creator entitlement throughout. Keep timezone management, display, grants,
general commands and dry run out of this lane.

- **Preview**: `subject_timezone.resolve` over the complete proposal, no
  guard or confirmation. No ledger writes or domain reservations. Check prior
  identity (§5) before resolution. Follow [subject-local resolution](subject-timezones.md)
  including date ambiguity, folds, gaps and captured timezone data. Recheck
  under current state before release. Store the private result only in the
  pending context. A preview-only instruction cannot auto-create.
- **Guard**: use the existing ledger-local `tzp1.` HMAC-SHA256 construction
  with the **entire admission object** as `initiator`. The current ledger key
  derives the HMAC key over canonical
  `["spine.subject-timezone-keys.v1","subject_timezone.resolve",ledger_instance_id,key_id,key_generation,secret_byte_count_as_decimal_string]`.
  Authenticate the canonical object with the descriptor's seven guard fields:
  initiator, original v6 semantic intent without guard, decimal preference
  revision, reference and target period keys (each null for home/absent or
  `[period_id, decimal_period_revision]`), nullable reference conversion and
  resolved target. Lowercase hex tag. Never disclose or log the guard.
- **Create**: `schedule.create` requires the exact proposal plus this guard.
  `schedule` requires explicit immediate intent, internal preview, null
  confirmation. `preview_only` requires a subsequent explicit confirmation.
  Resolve its independent observation to exactly one pending command via a
  host-maintained association; no “latest in chat”. Require distinct message,
  same integration, conversation, sender, exact requester snapshot, current
  matching binding ID/generation and `confirms_command_id` equal to the original
  command ID. Check both snapshots, not just the asserted equality. Attach
  confirmation once; do not replace the origin or let a second confirmation
  claim it.
- Recheck prior first under the write lock. For fresh creation authorize,
  recompute current inputs and conversion and verify the guard in constant
  time, repeating final checks before commit. Serialize ledger changes with
  revocation via the write transaction and access epoch; hold a current host
  generation fence through commit or abort. Serialize host configuration
  changes and the actual reply handoff with the same fence. Unavailable
  checks fail closed. No DB transaction spans a transport call.
- Lost authority denies before stale or conflict detail. A changed answer,
  key, period or stale guard invalidates the pending proposal. Require a
  new explicit preview and confirmation on a **new instruction**, not automatic
  consent. Stop on an explicit target zone or exact instant, including a
  clarification: close the old context and never bridge to another mode.
  A separate independently admitted request remains possible. An instant
  anchoring “tomorrow” is not an explicit target.

## 5. Atomicity and replay

Before implementation allocate a successor migration; **do not** edit schema
24. Require these two restricted append-only relations (TEXT NOT NULL columns,
binary equality, no cascading changes), not a new account or grant model:

| Record | Keys and checks |
|---|---|
| `trusted_agent_timezone_links(command_receipt_id, command_id, attribution_json)` | Receipt PK/FK to `subject_timezone_resolutions(command_receipt_id)`; unique command ID FK to `command_receipts(command_id)`. Both must identify the same receipt. Canonical attribution object, binding the exact initiator, nullable confirmation, matching receipt ID, command ID, stored v6 semantic facts hash, actor and executor (both the bound agent). |
| `trusted_agent_timezone_messages(integration_ref, conversation_ref, message_ref, command_receipt_id, role)` | PK first three; FK to link by receipt; unique (receipt, role). Exactly one `origin` plus one `confirmation` iff present. Each key must exactly match its observation. A confirmation cannot also be another operation's origin. |

One immediate transaction writes ordinary item, people, policy and requested
work, audit, v6 receipt, [original resolution evidence](subject-timezone-storage.md#5-restricted-resolution-evidence-empty-until-tz3),
`item_access_owners` and its revision one with
`creator_entitlement_subject_id = NULL`, ordinary epoch propagation exactly
once, the link and its complete message set. No `web_receipt_links` row.
Validate coverage, actor/command/receipt/intent equality, version-one item,
original group ownership, basis and attribution before commit. No authorizing
effect from the observed subject. Any failure rolls back **all** effects.
A uniqueness race re-reads the winner through the protected gate. Never
write extra links, observations, audits, work or receipts on replay.

Use a positive storage discriminator, not a reserved prefix that could
reclassify legacy command IDs. Add nullable TEXT `agent_link_receipt_id` on
the successor's `subject_timezone_resolutions`: null for every old and
non-agent row; for this lane it must equal its own receipt PK and reference
the link PK by deferred FK. Insert the marked resolution before its link;
require the matching marker on link insertion. Preserve the existing
resolution evidence JSON, keys, indexes and immutability checks. Block
UPDATE, DELETE and insert-as-replacement on every unique key of each new
relation, even when recursive triggers are off. No change
to the command-ID grammar or old receipts. A collision with another lane
denies chat admission; never generate an alternative ID.

Globally classify prior receipts by command ID, marker and restricted link **before**
any mode-specific replay, conflict, fresh use, conversion or guard check.
Absence of a web link is not proof of local authority. Missing or inconsistent
claims, cross-mode IDs or mixed evidence fail closed, including local and web
attempts against chat IDs. No replay of a non-chat receipt from this lane.

**Source correlation is not proposal equality.** For a matching prior,
check the original command ID, agent actor, initiator and exact confirmation
against the restricted link. Do not compare incoming item fields to a
pending proposal here. Only the fresh callback/create path requires equality
with the frozen proposal excluding the guard, which is checked separately.
Require the current binding, recovery epoch, ordinary
membership, attribution and message correlation (§§2–3), current item, reference,
receipt and audience disclosure and the original owner scope. Verify the
stored evidence set and the initiating context, including original confirmation
when present. A duplicate of either message can identify the **same** stored
operation: compare that message's full observation and current requester, load
the other pinned observation from the restricted link and verify both.
Missing transient state permits only this read-only reconstruction, never a
fresh dispatch. For a resubmitted dispatch, only **after** correlation and
current disclosure of the original result, compare the normalized v6 intent
to the committed semantic facts, excluding the guard. A changed title then
returns `conflict`; with lost disclosure or changed sender it returns only
`denied`. Matching retry returns the original permitted result
from historical evidence, even after use expiry, key rotation or timezone
change. Do not evaluate a fresh use grant, re-resolve, or substitute current
route/default values. A later edit is not a new answer to the original request.

Migration starts both tables empty. Verify parent/index coverage, command-ID
collision isolation and no legacy relabeling on populated and fresh ledgers. Deep
verification checks both directions, including exact message cardinality.
Use indexed lookups by message, command or receipt with at most two associated
claims; no routine history scans. Restore only matched pre-upgrade backups
and fence old admissions after restore. Disabling the lane does not remove
evidence, reschedule items or cancel work.

## 6. Projection and exit tests

Recheck binding, current attribution and applicable disclosure immediately
before each release. Recheck use for a preview, not for disclosing a committed
outcome. On success allow only `preview`, `created` or `replayed`, item type,
original requested wall date and time from the pinned conversion and the fixed
subject-local basis tag. Never copy arbitrary item strings. The caller can
render the person's name from its authorized request context, not this result.

An authorized fresh preview can ask for a definite date (`date_required`)
or a different subject-local time (`time_unresolved`). A formerly valid
proposal that no longer resolves requires `stale_preview` after authorization.
All other failures except authorized conflict collapse to `denied` with no
detail. This does **not** assert that a write rolled back. If the audience
itself is unsafe, withhold even this reply; the internal denial cannot
authorize a transport. No alternate audience. Keep private responses,
identifiers, clocks, traces, guard, mappings and evidence out of shared
logs/history and model context. No delivery promise.

[Wire vectors](../tests/fixtures/trusted_agent_timezones/wire.json) are
alternative synthetic runs, not live approvals. Both use a Paris home and
Toronto override `trip-1` revision 2 covering January 11–12, 2027, synthetic
release 2026e and a test-only 32-zero-byte key with ID `fixture`, generation
`1`. The immediate variant assumes the approved account path is available.
The [offline checks](../tests/test_trusted_agent_timezone_contracts.py)
validate both branches, private joins, guards, derived IDs,
[message claims](../tests/fixtures/trusted_agent_timezones/claims.json), an exact
[reply inventory](../tests/fixtures/trusted_agent_timezones/responses.json),
[rejected mutations](../tests/fixtures/trusted_agent_timezones/invalid.json)
and [decision witnesses](../tests/fixtures/trusted_agent_timezones/transitions.json).
The [private v6 results](../tests/fixtures/trusted_agent_timezones/private-results.json)
and [join checks](../tests/test_trusted_agent_timezone_results.py) cover both
commits, the immediate origin-only claim, relative reference conversion and
safe historical projection. The synthetic approved route maps `ref_testroom`
to this integration only; the raw v6 route is not authority for that join.
Both examples author one policy but request no work or delivery at creation.

The [ordered scenarios](../tests/fixtures/trusted_agent_timezones/sequences.json)
reuse wire inputs in independent histories. For the clarification only,
assume no home, a Toronto override at the target but not at the reference
instant, and an explicitly requested group reminder. The date answer uses
the confirmed vector's origin. `closed` and `reuse_preview` are internal
deduplication decisions, not additional response outcomes. Overflow times
are UTC on the initial watermark date; replay the same rejection sequence
both without restart and with recovery of the indicated upper bound.

Mutation tuples are case, base, member path, optional replacement (omit to
delete). Each decision starts independently with all applicable checks true,
age zero and no new commits unless specified. Age is in seconds; replay starts
after one original commit. `invalidate_pending` marks explicit cancellation
on target switch or stale guard, not a complete cache retention policy.

Before activation exercise the same cases against the real permission and
transaction paths, including race losers, mapping replacement, restart with
and without committed evidence, message-role collisions, overflow, lost
reply after commit, forced rollback at every write boundary, both directions
of cross-mode replay and revocation immediately before release. Demonstrate
host isolation, source stability, private callbacks and same-chat replies;
no OpenClaw capability is presumed. To switch to verified delegation disable
shared admission and invalidate pending contexts. Never upgrade historical
attribution, assume human authority, or fall back on failure.
