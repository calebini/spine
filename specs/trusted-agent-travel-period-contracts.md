# Confirmed travel periods: private machine contracts

Status: **Ratified v1 source contracts and fixtures**, 2026-12-23 (SPINE-114).
The operator ratified `spine.trusted-agent-travel-periods.v1` under the
[logical amendment v1.0.0](trusted-agent-travel-periods.md), including the
post-review clarification of omitted selectors in §4.
The [descriptor](../contracts/trusted-agent-travel-periods.v1.json) selects
the nine closed Draft 2020-12 schemas, limits and six synthetic fixture files.
The private implementation
is tested offline on the rehearsed layout. This does not qualify the full
descriptor for runtime use, register a command, allocate a migration or
enable a channel.

## 1. Boundary

| Shape | Producer → consumer | Effect |
|---|---|---|
| [Request](../contracts/schemas/trusted-agent-travel-periods/request.v1.schema.json) | Private host → Spine | One explicit, complete instruction after scoped target selection. No write. |
| [Proposal](../contracts/schemas/trusted-agent-travel-periods/proposal.v1.schema.json) | Spine → private admission owner | Frozen snapshot for one summary. No receipt, reservation or durable pending state. |
| [Decision](../contracts/schemas/trusted-agent-travel-periods/decision.v1.schema.json) | Host → admission owner | A distinct observed message bound to that snapshot. Decline closes; only approval can enter the writer. |
| [Evidence](../contracts/schemas/trusted-agent-travel-periods/evidence.v1.schema.json) | Writer → restricted ledger | Immutable link for one commit including an unchanged correction. Never client input. |
| [Reply](../contracts/schemas/trusted-agent-travel-periods/safe-response.v1.schema.json) | Trusted projection → same audience | Only model/chat-visible output, after disclosure checks. Not a delivery instruction. |

Use strict UTF-8 JSON with unique keys, asserted formats, whole-string
patterns, valid Gregorian dates and whole UTC seconds without leap seconds.
Bound each private travel object to 65,536 bytes before parsing, including
the assembled evidence before commit. Enforce inherited limits, positive
revisions/epochs within signed 64-bit range (zero only where specified),
and exact known versions. Use Spine canonical JSON and lowercase SHA-256
hex for `H(value)`. A matching hash proves equality, **not authority**.
Reject unsupported fields and failed joins; do not strip and retry. Existing
[local commands](subject-timezone-contracts.md) and [agent scheduling](trusted-agent-timezone-contracts.md)
do not accept these objects or acquire travel rights.

## 2. Grant and eligibility

Only trusted-local operator `web_access.plan` and `web_access.apply` use the
ratified `spine.trusted-web-provisioning.v5` [plan](../contracts/schemas/trusted-agent-travel-periods/provisioning-plan-request.v5.schema.json)
and [apply](../contracts/schemas/trusted-agent-travel-periods/provisioning-apply-request.v5.schema.json)
families for this grant. Inherit v4 normalization, limits, conflicts,
transaction, refusal, replay, epoch and access audit. Use the same
[plan and apply hash field sets](../contracts/local-ownership-bootstrap.v1.json)
with v5 throughout; reject mixed versions. Retain all v4 grant shapes.
The **only** new create branch is:

- `subject_group_travel_periods`, resource ID = exact adopted group, intrinsic
  owner revision `"1"`, named agent subject grantee, singleton operation
  `subject_timezone.travel.manage`. This is an authority scope, not group
  ownership of someone's preference or a grant to all group members.
- At plan and apply require the configured multi-user trusted-identity realm,
  active adopted group, active agent and exactly one effective ordinary
  member row for that agent in the group. Pin the subject, subject_group
  and membership (including revision) as full canonical row references;
  recheck adoption and eligibility under the write lock and in resulting
  state. Reject a plan also mutating that agent's membership in that group.
  A missing reference fails as in v4; an ineligible agent, unadopted group
  or conflicting membership change yields `invalid_state` at that grant
  path. No trip, chat or traveler snapshot in the plan. A grant does not enable a
  binding or register an operator.
- Revoke by grant ID and expected revision under the usual operator rules,
  even after membership loss, deactivation or expiry. Older provisioning
  versions cannot create this resource or target its IDs through the shared
  revoke shape (treat as missing reference). No chat administration.

For each request derive the host's enabled **travel** binding before
interpretation. Reuse [protected observations and mappings](trusted-agent-timezone-contracts.md#2-host-facts-and-current-authority)
with `subject_only`, null account and a stable opaque `audience_ref` identifying
the approved same-chat audience. It is not proof of actual chat membership.
Never recycle handles or binding identities for a different scope. Both
observations must match their binding on integration and conversation and
their requester on sender. Require a unique current mapped active person;
no rights derive from this person, their role or an account. No raw provider
identifiers, credentials, text or phone numbers in these objects or logs.

Check ledger, realm, recovery epoch, binding and mapping generations,
audience, agent and group eligibility as above; use trusted now and the
grant's half-open effective interval, never the trip clock. Require a
current active named grant with that operation and revision. If several
qualify, select the first grant ID in binary order **once**, at proposal
creation. Before summary handoff and through final commit, look up that
pinned ID directly and require the same revision, scope and current
eligibility. Never re-rank or substitute grants. A lower ID entering its
already configured interval does not displace a valid pin; it cannot save
an expired or revoked pin either. The access epoch and all other freshness
checks still apply. Postcommit disclosure follows §5 instead.

Check [D-01](people-and-responsibility.md#6-scoped-discovery-and-protected-admission--approved-product-policy)
even for a supplied ID: only one active person with exactly one effective
membership in that group, any role. A new member qualifies immediately.
No other group, alias, assignment, account, global directory or delivery
target can substitute. The host resolves the subject privately; never
accept a model's selection as proof. Subject to §4's edit gate, ambiguity
asks for clarification without listing candidates. Validate labels against
authorized roster facts.

## 3. Shared correlation and confirmation

Inherit [one admission owner and recovery fence](trusted-agent-timezone-contracts.md#3-message-correlation-precedes-command-admission)
**across both operations**, not one per feature. Claim the tuple
`(integration_ref, conversation_ref, message_ref)` within the ledger before
dispatch, independent of lane, role or sender. Both lanes share 256 live
slots including closed markers, 256 mappings per binding, the monotonic
unknown-message watermark (including rejected future timestamps), recovery
upper bounds and committed-claim lookup. Refuse unsupported or uncertain
handoffs; no fallback to another path. A lost pending state never authorizes
a fresh write. Check known claims before treating an observation as new.

For an origin with these three key components, in that order:

- `command_id = "tztravel_" + H(["spine.trusted-agent-travel-command.v1", ledger_instance_id, integration_ref, conversation_ref, message_ref])`.
- On add only, `period_id = "trip_" + H(["spine.trusted-agent-travel-period.v1", command_id])`.
  Require an unused subject-local ID. On correction or withdrawal derive it
  only from §4, never from chat. Neither prefix classifies prior receipts.

An incomplete request or a response changing terms cannot approve.
Use [the amendment's single-use link](trusted-agent-travel-periods.md#4-commit-disclosure-and-retry):
close the superseded origin, retain its marker and consume only an
unexpired, unambiguous in-memory link to explicit choices from an authorized
question or summary. Require the same protected scope, sender, mapped person
and generations, a distinct fresh message no earlier than the prior origin,
and consumption before the prior deadline. Atomically claim this answer
as a **new origin**, not a decision. Recheck everything and issue a new
summary even for a complete answer. No link survives restart.

Freeze the entire proposal. Recheck it before summary handoff. Only the
trusted host's first successful handoff of the **exact authorized summary**
to the originating binding's integration, conversation and approved audience
establishes `summary_handed_off_at_utc`. Record that instant privately;
never renew it or extend the origin deadline. Apply the same rule to the
exact authorized clarification question: only that handoff enables its
single-use link. Private release to a model, callback completion or enqueue
alone establishes neither. Wrong route, changed content, failure or
uncertainty leaves no confirmable summary or usable link for that attempt.

Require a causally subsequent explicit yes or no, not a quotation, forward,
edit, silence or guessed latest turn. If more than one summary fits, accept
only an unambiguous protected association. Require:

1. Exact proposal command ID, `proposal_sha256 = H(proposal)` and the recorded
   handoff time. The trusted owner supplies these from pending state, not
   the model. The two admissions are identical except for their observations;
   the observations differ in message ID and may differ in time only.
2. Origin ≤ handoff ≤ decision ≤ trusted now. At every applicable gate
   (including commit and each release), each observed source is nonfuture
   and strictly younger than 900 seconds. Equal whole seconds still require
   proven ordering. The deadline is never extended by approval or retry.
3. Serialize competing callbacks. The first valid decision consumes the
   pending summary. A decline leaves only transient closed markers. A failed
   or uncertain handoff cannot be confirmed. Resolve uncertain commits by
   protected lookup, never by creating a new command. No unapproved write.

## 4. Selection is not replay

For `correct_period` and `withdraw_period` require the exact `selector`.
Look up one immutable travel link by its opaque receipt reference. Verify
the link's integrity and compare the descriptor's stable binding fields,
audience and target. Require a non-withdrawal result and that the same
subject and period ID are still live at its **resulting period revision**.
Live means not withdrawn, not necessarily covering today. No join on the
old requester's identity, expired message window, old access epoch or
generation counters. Fresh admission uses today's authority; a different
requester must obtain and approve their own summary. Do not fetch a chain
of prior selectors, replay an old result or disclose private edits.

For edits apply this precedence, including when faults coincide:

1. Honor §3 claims first: a committed duplicate is **replay**, never a new
   selector attempt. Require safe routing (otherwise withhold all output)
   and current source admission, including agent authority and requester
   correlation, before processing a fresh edit. Do not treat target
   selection as source admission.
2. Before constructing a normalized request, the trusted host distinguishes
   **supplied** from **omitted**. For a supplied selector (even malformed),
   privately prove its shape and all joins above, including the uniquely
   eligible target. If any cannot be proved (even an ambiguous name,
   a roster failure, or a well-formed
   reference with no row), return only the exact `unusable_reference`
   reply, without a clarification link. This precedes any person or date
   prompt, conversion error or structural diagnostic. Do not use the
   receipt to guess the person.
3. If the selector is **omitted**, do not look up a receipt. Apply the
   first matching rule:

   - Return `denied` for an independently invalid instruction (for example,
     a withdrawal carrying a replacement period), even if the person is
     unresolved. A known ineligible target also yields `denied`. Missing
     choices that can be clarified are not independent invalidity.
   - For an unresolved person, return `clarify` for `person` without
     listing candidates. Do not ask for a reference in the same reply.
   - Otherwise, with a uniquely eligible target, return `clarify` for
     `reference`.

   None of these outcomes produces a proposal or write. Only clarification
   can establish a §3 link, after successful question handoff. Recheck
   the full edit on the new origin.
4. Only a complete, strictly schema-valid request may proceed to proposal.
   Repeat the selector checks before summary and through fresh approval
   and commit. Once source and route gates pass, an inaccessible,
   mismatched, superseded or withdrawn selection always takes the same
   refusal, even if the aggregate also changed. An unrelated aggregate
   change alone invalidates the pending proposal with `denied`.

For add or correct require the full [period input](../contracts/schemas/subject-timezones/commands.v1.schema.json#/$defs/periodInput).
Pin exact named zones and concrete admitted timezone data for zoned
endpoints, retaining conversions as v1 `instant`; UTC endpoints remain
`{kind: "utc", instant}`. The interval timezone is the override, not
necessarily either endpoint zone. Reject unknown zones, gaps, folds,
empty/reversed intervals and overlap under the existing
[preference rules](subject-timezones.md#2-preferences-and-travel-periods).
For an otherwise admitted initial add or correction, a skipped or repeated
local boundary rejects the interval, **not** the conversation: return
`clarify` with the affected field, `start` or `end` (start first if both).
Do not choose an offset, create a proposal or write.
Keep only §3's closed marker and, after successful question handoff, the
single-use clarification link. A linked answer is a fresh origin: reconvert
and recheck all terms, then require a fresh summary and distinct approval.
Conversion drift on a frozen proposal instead closes it with `denied`
subject to the edit precedence above. Never reconvert committed evidence.
For clearly inclusive dates use destination-local midnight and the next
calendar midnight after the last date. A withdrawal has **no** replacement
input: copy the selected version's original interval without re-resolution.
Never expose an itinerary or silently split/replace a conflicting period.

## 5. Atomic write and historical disclosure

Check for prior claims and global command ID collisions first, including
under the write lock. For a fresh approval, validate §2 and rederive every
proposal field under current facts, including the selected period revision,
aggregate revision (zero if absent), both membership IDs/revisions/roles,
the original grant by direct §2 revalidation, access epoch, target label
and conversion evidence. Require equality before summary and through
commit, including for no-change. Do not silently refresh a stale proposal.
A change to the selected period itself invokes §4. Serialize host
generations through commit and separately through each
actual release. Serialize ledger changes with the immediate transaction;
sample trusted time again at final checks. If either fence is unavailable,
stop. No database transaction spans transport.

Use the [preference writer](subject-timezone-storage.md#3-management-transaction)
invariants with private command discriminator `subject_timezone.travel.change`,
not the local admission mode. The agent is both actor and executor.
The ordinary audit change is the instruction minus `selector`, plus
`period_id`; validate it against the v1 change union with only the three
period branches allowed. Receipt construction:

- Semantic facts are exactly `{contract_version, actor_subject_id, subject_id, instruction_sha256}`:
  request version, bound agent, target and `H(request.instruction)`. Include
  the selector when present. Source proof and computed freshness are not
  supplied intent. Compare actual instruction and target as well as the hash.
- Use `spine.command-id.v1` with that command name and ID, roles/prefixes
  `command_receipt` at `/` and `audit` at `/audit`. Preserve v1 action time,
  effect, null item/version and result facts. Save both immutable observations,
  proposal, exact approval, action time and receipt joins in the evidence.
  Generate a unique opaque `T-` plus 128 random bits as lowercase hex
  once at commit; never derive it from a person or accept it as authority.
  A label collision aborts the transaction; it is not a match for replay.
- On change advance the aggregate revision by one; the resulting period
  revision equals that new revision (withdrawal writes a tombstone).
  An identical correction compares both canonical input and conversions;
  keep the aggregate and the selected period revisions **independently**.
  Even unchanged, commit one audit, receipt, link and pair of claims.

On first result and on retry require the original admissions, including
recovery, mapping and binding generations, matched message role, original
approval, current §2 authority, target eligibility and safe routing. Receipt
disclosure is limited to that same binding's approved audience, the original
requester and the §5 projection. Require the original label still authorized.
This confers no general receipt-read grant. Check current effective grants,
not equality of old access epoch or preference state. A known duplicate of either message
can recover the other observation from the link, never infer missing proof.
No version check against today's trip, new conversion, current selector
validation or stale-preview rejection on this path. Check original result
disclosure **before** returning conflict for changed intent. A mismatched
source, cross-lane hit, expired window, inconsistent link or lost authority
cannot disclose prior success or conflict. No write on replay.

Project only the [safe response](../contracts/schemas/trusted-agent-travel-periods/safe-response.v1.schema.json).
Summary and receipt use the frozen action, target label, selector if any,
override zone and exact submitted boundaries, dropping release and computed
metadata. For withdrawal use the previously disclosed interval. Show both
endpoints, explicitly start-inclusive and end-exclusive. Ask approve or
decline on summary. A receipt adds only the new opaque label and changed or
unchanged result. Mark a replay explicitly historical. No promise of a home
value after expiry. Map invalid selectors per §4; otherwise use only
`clarify` for unresolved input, `declined` for an accepted decline, `conflict`
for authorized incompatible replay and `denied` for other failures.
Denial never asserts rollback. Never emit private objects, diagnostics,
identifiers or authority in model context, chat or shared logs.

## 6. Storage successor and compatibility

Contract constraints only; the physical layout remains a candidate, with
no migration number or DDL. Extend, never rewrite in
place, the [preference history](subject-timezone-storage.md) and
[scheduling links](trusted-agent-timezone-contracts.md#5-atomicity-and-replay).
New IDs and JSON are non-null binary-equality TEXT unless noted. One
immediate transaction inserts the ordinary receipt, restricted audit,
any changed preference history and projection, travel link and both claims.
Validate the complete set both directions and final authority before commit.
No access epoch bump for a trip, schedule resolution, web link, item,
reminder, send, worker lookup or reset timer.

| Record | Successor constraints |
|---|---|
| `access_grants` and `access_grant_operations` | Extend both closed sets with exactly the §2 pair. Mirror the [revision seals](subject-timezone-storage.md#6-extend-grants-in-place): root active revision 1 then revoked revision 2 only, exactly that operation when active and none when revoked. Preserve subject grantee FK, require no group grantee, guard group resource ID against deletion or replacement even for revoked history. No retargeting, type switch or extra operation. |
| `subject_timezone_audit` | Extend authority with `trusted_agent_travel` iff new nullable `travel_link_receipt_id` equals its own receipt ID (non-null deferred FK to travel link). Require a period-only change and the matching private command. Old rows keep their original self/operator rules with null marker. |
| `trusted_agent_travel_links(command_receipt_id, command_id, receipt_ref, evidence_json)` | Receipt PK and FK to audit's unique receipt; command ID unique FK to command receipt; opaque reference unique. Check all three against canonical evidence and the same marked audit, receipt, exact actor, operation, result, membership/grant revision evidence and period history. No link to a scheduling resolution. |
| `trusted_agent_timezone_messages` | Keep the sender-independent PK and unique (receipt, role). Retain `command_receipt_id` as required FK to command receipt. Add nullable FKs `schedule_receipt_id` and `travel_receipt_id` to the respective link PKs. Exactly one non-null, equal to the required receipt ID. Preserve schedule cardinality; travel requires exactly `origin` and `confirmation` matching the two observations. |

Prevent update, deletion and insert-as-replacement on every immutable key,
including with recursive triggers off. One shared message index prevents
cross-role and cross-lane reuse. Seek by message, command or receipt with at
most two claims; resolve a selector by its unique index plus exact current
period key, not history scans. Classify **all** command/replay paths by
positive markers, command and links before mode-specific dispatch. Never
infer a lane from an ID prefix, missing web link or presence of a local audit.
Cross-lane or incomplete evidence fails closed. Re-read a uniqueness winner
through these gates. Any failed write or final check rolls everything back.

For a future upgrade inventory dependencies, preserve indexes, triggers,
foreign keys and historical rows, and populate only the schedule FK for
existing scheduling claims. No invented agents, grants, labels, links,
history or approvals. Decode older evidence by its own version. Verify
foreign keys, integrity, exact row parity and the new joins, including
no-change and tombstone history, without current tzdb or live grants.
Require fresh and populated upgrades, collisions in both directions, forced
rollback after every write, revocation races, concurrent decisions, lost reply
and restart, disabled lanes and matched backup restoration with the shared
recovery fence. Disablement never removes committed evidence. A failed
upgrade restores the previous schema and data atomically. No activation by
migration. These are exit requirements, not results from fixture tests.

## 7. Offline examples

The [inventory](../contracts/trusted-agent-travel-periods.v1.json) names
synthetic files, not provider evidence. The
[operator vectors](../tests/test_trusted_agent_travel_provisioning_contracts.py)
assume an adopted group; the revoke request is an alternative, not applied
to the travel examples. The [wire checks](../tests/test_trusted_agent_travel_period_contracts.py)
use a Paris home at revision 1. Add Toronto January 10–17 inclusive; the next
day a different mapped sender after binding rotation corrects the exclusive
end to January 19. An unrelated private edit advances the aggregate to 4
while this period stays at 3. An identical correction keeps both numbers;
withdrawal makes a revision-5 tombstone. The decline replaces the first
approval in a separate history. The [claim witness](../tests/fixtures/trusted_agent_travel_periods/claims.json)
shows the unchanged correction's receipt and audit projections (decimal
revisions, decoded change, semantic hash only) alongside the preserved
scheduling claims. Dates, labels, references, release and grants are synthetic.

Mutation rows are case, base, dotted member path and optional replacement
(omit to delete). Decision and gate rows are independent, starting with
valid checks except as stated. In the [sequences](../tests/fixtures/trusted_agent_travel_periods/sequences.json),
`edit_gate` rows give case, base edit, selector state, target state, extra
faults and expected result before normalization. `replacement` adds a
prohibited period to a withdrawal. Only `normalize` permits a proposal;
even then a write requires separate approval. `handoffs` applies independently
to a summary and a question. The two times in `grant_windows` are the
lower ID's start and the pinned grant's exclusive end in seconds from
the add origin, with the same access epoch. Times in link cases are
seconds from the original question; assume successful chat handoff before
the answer, then a new summary before the decision. Tests check contract arithmetic, shapes,
privacy and ordering witnesses only. They neither invoke the writer nor
qualify the host or any deployment.
