# OpenClaw integration for confirmed travel periods

Status: **Draft 0.1.4 · SPINE-114**. Host requirements for one WhatsApp
group and one named Anchor. Not a new Spine command, wire version, grant or
approval to connect a gateway. The [logical design](trusted-agent-travel-periods.md)
and [private v1 contracts](trusted-agent-travel-period-contracts.md) govern
the operation. This document specifies how a host can satisfy them.

**Scope of the staging revision.** §§1–7 remain the normal host and
production requirements. [§8](#8-isolated-staging-pilot) qualifies only
an isolated synthetic pilot. It changes the treatment of forwarded proposal
text and what must be demonstrated about interception, composition provenance
and transport, not who may change a trip, the exact reply
rule or either ratified v1 contract. It does not enable any route.

## 1. One conversation, one change

> **Requester:** /travel Lynn will be in Toronto January 10 through 17, 2027. Update her timezone.
>
> **Anchor:** Add a temporary timezone for Lynn: America/Toronto, from
> January 10, 2027 at 00:00 inclusive until January 18, 2027 at 00:00
> exclusive, both Toronto time. Reply to this summary with
> `/travel approve` or `/travel decline`.
>
> **Same requester, using WhatsApp Reply on that summary:** `/travel approve`
>
> **Anchor:** Added for Lynn: America/Toronto, January 10, 2027 at 00:00
> inclusive until January 18, 2027 at 00:00 exclusive, both Toronto time.
> Receipt: `T-0123456789abcdef0123456789abcdef`.

Only add, correct or withdraw **one** person's temporary period. A trip
mention is not a request. No home edits, itinerary reads, grant management
or scheduling through this path. The preference belongs to the person
across groups. Existing items and reminders do not move. After the interval
the next applicable period, home zone or unknown applies; no reset command.

## 2. Trust and ownership

| Component | Owns | Must not do |
| --- | --- | --- |
| OpenClaw host bridge | Intercept the original event, select the enabled route, bind the turn and deliver the exact authorized reply. | Let the model choose an actor, approval, message key, audience or destination. |
| Anchor interpreter | Extract the explicit person label and travel choices from this request or proven continuation. | Execute a command, query preferences, infer missing facts from chat history or issue a second reply. |
| Spine | Admit the agent and source, resolve the group member, validate times and receipts, correlate turns, authorize the write and decide what may be disclosed. | Treat routing, a human's name or a quoted receipt as authority. |

The operator binds the ledger, realm and recovery epoch, one agent, one
WhatsApp integration account and exact group conversation, its approved
same-chat audience and **one** adopted Spine group. No DM, wildcard, route
by label or fallback group. Use an independently enabled travel binding
with `subject_only` attribution (null account). Exactly one current sender
mapping to an active person is required. This is **unverified attribution**;
approval confirms the request, not the traveler's consent. Enable only for
an audience trusted to request changes for any eligible member, including
future members. An audience reference does not prove WhatsApp membership.

Spine checks the agent's ordinary membership and separate group-scoped
`subject_timezone.travel.manage` grant, and the target's unique current
membership as an active person in that group, under
[§2](trusted-agent-travel-period-contracts.md#2-grant-and-eligibility).
Neither the requester nor a timezone-use grant supplies that authority.
Provisioning does not turn on the bridge. This trusted host does not provide
[protected human authentication](openclaw-admission.md) or isolate a process
with shell or ledger access. Never fall back to those privileges.

## 3. Capture before interpretation

The first implementation should be a narrow OpenClaw ingress and reply
hook connected to the [private host entry](../src/spine/commands/trusted_agent_travel_host.py).
This is a logical interface, not a model tool, shell wrapper, public API
or reuse of the [outbound reminder adapter](../src/spine/adapters/openclaw.py).

1. Select the exact route and travel operation before semantic
   interpretation, session merging, debounce, batching or asynchronous
   delegation. Require a dedicated `/travel` entry or a protected
   follow-up. The prefix selects the workflow, not the person or grant.
   A decision requires **both** the exact command and the direct reply.
2. Take exclusive responsibility for an intercepted turn, including ambiguous
   continuations. Suppress normal dispatch, generic messaging, tools and
   error fallback even on disablement, exception, timeout or silence. If
   interception cannot be guaranteed, leave travel disabled. Do not divert
   unrelated traffic into the travel workflow. In particular, do not
   capture every “yes” in the group.
3. Capture **one** immutable original event and the current binding, audience
   and sender mapping together. Preserve this association through any
   asynchronous callback; discard late or mismatched callbacks. Never
   take the last sender in a shared session or split a merged event.

### Entry and follow-ups

Match `/travel` as a standalone first token in the current sender's own
original text, after trimming outer whitespace. Require the literal
lowercase spelling followed by whitespace or end of text. First reserve
the decision forms below. For a new instruction only, pass the
complete remainder, including subsequent lines, as **data** to the bound
interpreter only after admission. Do not execute nested commands, infer
an action from an empty body or treat `/travel yes` as approval.
An unsupported or incomplete command cannot write. Use §4 for
clarifiable choices. A plain travel mention, `Travel:`, `/traveler`,
an embedded token or a quoted command cannot initiate a change.

Never admit an alias, colon form, mention rewrite or truncated argument
merely because OpenClaw normalized it to a match. If the command is
claimed but its original text or boundaries cannot be proved, stop.
An answer or amendment still requires the independent §4 association;
never translate a follow-up into a fresh slash command.

**Decisions in this binding.** After outer trimming, match exactly
`/travel approve` or `/travel decline` in the sender's own original text:
lowercase, one ASCII space, no additional text or lines. Use the same
admission and command authorization as for the original request. Do not
give malformed decisions, aliases (including `/travel@anchor decline`)
or unlinked commands to an interpreter, select the newest summary, or
reinterpret them as new requests. A plain yes, no, approve or decline
is ordinary chat, even as a reply. It never advances a travel proposal.
This narrows the host input to the existing private decision kinds; it
does not change the underlying grant or message contracts.

### OpenClaw command versus protected handling

Use the OpenClaw plugin command API, not a prompt shortcut. Register
`travel` (without the slash) for WhatsApp only, with `acceptsArgs: true`
and `requireAuth: true`. Reserve the name once. Reject collisions; never
override another command. Registration identifies the entry, not a
second executor or a per-group restriction.

The bridge must own **both** the initial command and its travel follow-ups
before the normal command handlers or Anchor session can process them.
Check the channel's existing admission and command authorization even
when intercepting before the registered handler. Do not rely on that
handler's later `requireAuth` check, or on `/travel` being recognized as a
control command for mention or batching rules. Never bypass group policy.

The registered handler must stop a missed travel invocation without
calling Spine, posting its own reply or setting `continueAgent: true`.
It is a backstop, not proof of terminal interception. Independently of
the bridge and command registration, the host must stop any missed
reserved command on the pinned ingress account and group **before**
ordinary resolution, including on disablement, mismatch, exception,
timeout or malformed syntax. Include case, colon, mention, tab and
multiline variants at the token boundary, not `/traveler` or embedded
mentions. A refusal path has no writer, reply, alternative destination
or approval authority. Keep it in place while changes are disabled.
Preserve §6 observation bounds even for refusals; a stop alone does not
prove safe resumption. Never use session
history to join a command callback to a separately observed sender.
See [the qualification requirements](#7-evidence-required-before-use).

### Original observation

| Private `TravelEvent` field | Required evidence |
| --- | --- |
| `integration_ref`, `conversation_ref`, `audience_ref` | Exact inbound account and chat matched to the operator-approved binding and audience, not the agent's default reply target. |
| `sender_ref` | Original message participant, distinct from the integration account, chat, quoted author and forwarded text. |
| `message_ref`, `occurred_at_utc` | Original message identity stable across redelivery and independent of sender; immutable source instant in canonical UTC, never arrival, replay or processing time. |
| `form`, `kind` | Only `original`; host classifies `request`, `answer`, `amend`, `approve` or `decline` per §4. Edits, forwards, echoes and quoted content cannot supply an instruction or decision. |
| `follows_handoff`, optional `reply_to` | False and absent for a new request. For follow-ups require proven order and true. For both decisions require the link. It identifies the original **inbound** (integration, conversation, message) tuple, never an outbound ID or receipt. |

Use [stable opaque host references](trusted-agent-timezone-contracts.md#2-host-facts-and-current-authority),
never recycled across restarts or rebinding. Keep provider IDs, phone
numbers, text and credentials out of admission objects and logs. A missing
or unprovable observation cannot enter as a new request; apply §6 even
to rejected messages.

The host must keep the original turn private until the adapter finishes.
If the hook and Spine run in different processes, use a protected local
connection to the single owner. Correlate each callback, acknowledgement
and cancellation to that turn and owner generation, never a shared session.
An interrupted connection is not a negative commit result. Transport
encoding and process placement are not new public Spine contracts.

## 4. A question, a summary and a decision are different turns

Invoke `consume(adapter, event, choices)` once per intercepted observation.
It returns **no result**, even on failure. Only the fenced handoff in §5
can emit a reply. The bridge supplies a zero-argument, event-bound choices
callback for fresh instructions. Spine invokes it only after the shared
claim and source checks, outside a ledger transaction. No callback for
decisions; recovered deliveries need no reinterpretation.

- **Request.** Return `TravelChoices(person, instruction, keep_person=False)`,
  not an ID or a private command. Spine resolves the exact name within the
  bound roster. Ask without listing candidates when ambiguous. Preserve
  omitted versus supplied selectors, including malformed ones. For a fresh
  edit use [§4 precedence](trusted-agent-travel-period-contracts.md#4-selection-is-not-replay):
  a supplied unusable reference gets only the uniform refusal. Never use
  it to infer a person or turn an edit into an add.
- **Answer or amendment.** Link an answer to a handed-off question, an
  amendment to a handed-off summary. Consume the link once and start a
  **new origin** with its own deadline. The callback must supply the full
  explicit instruction, not a delta. It receives no prior state. Carry
  choices only via the matching transient context; `keep_person=True`
  requires a proven prior target and no new label. If that context is
  missing, do not reconstruct it. Clarify missing choices, including
  skipped or repeated local boundaries. Always summarize again before a
  write. “Yes, but until Friday” invalidates the old proposal; it cannot
  approve either version.
- **Approve or decline.** Require the exact §3 command as a direct reply
  to the exact acknowledged summary, not a clarification or receipt.
  Accept only a distinct, explicit decision from
  the same sender and mapped person under the unchanged binding, mapping
  generations and audience. The host recognizes an unmodified affirmative
  or negative action, not an LLM's assertion of consent. Spine supplies
  the frozen proposal, digest and handoff time. First valid decision wins;
  decline closes without a write. Revalidate the original pinned grant,
  target, selected period and all freshness guards through commit. No
  substitute grant, implicit correction or silent reconfirmation.

A native reply link must resolve privately from an acknowledged outbound
question or summary to its exact inbound origin. Never discard an invalid
link and treat it as bare text. An unlinked **decision** is invalid even
with a single pending proposal. For other follow-ups without a native link,
require one independently proven eligible turn, considering scheduling and
travel together and ruling out competing chat prompts. Never pick the
latest. Prove the decision followed
handoff even within the same UTC second; arrival order of queued callbacks
alone is insufficient. Neither the original instruction nor a quotation
of “yes” can approve.

WhatsApp may attach the quoted summary to a direct reply. Separate the
current participant, own typed body, source ID and timestamp from that
supplemental context. A native reply ID can locate an entry in the host's
private handoff map; quoted text or author cannot establish it. Require
one matching route, outbound author and summary ID with no conflicting
metadata. Reject missing, filtered, ambiguous, expired, superseded or
unmapped links. Never loosen quote visibility to recover one. A new
proposal does not inherit an older reply or supersede another merely
by arriving later.

For example, inbound `m1` yields question `q1`. The answer `m2` to `q1`
points to the inbound key of `m1`. Its summary `s2` belongs to **m2**.
Approval `m3` replying to `s2` points to the inbound key of `m2`, never
`m1` or `s2`. Only `m2` and `m3` form the committed message pair.

## 5. What counts as a reply

Implement the [private TravelHost interface](../src/spine/commands/trusted_agent_travel.py):

- `now()` supplies trusted UTC. `travel_fence(ledger_id, integration, conversation)`
  holds the current enabled binding, audience and mappings stable during
  each protected operation. Serialize changes against commit and separately
  against reply release. Loss of route or eligibility after commit can
  withhold a receipt; it cannot undo the change.
- `handoff(route, response)` accepts only the exact
  [safe response](../contracts/schemas/trusted-agent-travel-periods/safe-response.v1.schema.json)
  for `(integration_ref, conversation_ref, audience_ref)`. Render deterministically
  without model rewriting, truncation or added facts. Preserve labels,
  zones, inclusive start, exclusive end, choices, receipt references and
  historical status as applicable. Never disclose private evidence,
  diagnostics, other trips or the person's home setting.
- Return `Handoff(route, response, at)` only on positive synchronous
  acceptance of that exact reply by the pinned outbound transport, with
  the actual UTC acceptance time between Spine's samples. This is not
  proof of handset delivery. A hook's “handled” flag, generated text,
  enqueue or uncertain result is not acceptance. Refuse mismatches and
  return no acknowledgement on failure. No alternative route or delayed
  unguarded send. Only a successful handoff can establish a transient
  question or confirmation link; bind any outbound reply handle privately
  to that turn. Never extend the deadline on retry.

For a decision-capable summary, require one complete, unaltered message
and one non-placeholder provider ID for the exact outbound account and
chat. Bind that ID privately to the inbound origin, sender, pinned scope,
summary and acceptance instant under the fence. Check the original
deadline and current authority again on use. A duplicate or conflicting
ID is ambiguous, not a replacement mapping. Withhold on uncertainty,
including partial delivery or a queue-only result. A transport receipt
does not itself establish that association. Keep links transient; do
not persist pending consent.

An edit uses the exact same-scope travel receipt as a **selector**, not
authority. Another admitted requester may start such an edit with their
own confirmation. Only an authorized duplicate of the original committed
exchange can recover its historical result; these are different operations.

## 6. Duplicate delivery, interruption and recovery

Use one long-lived [admission owner](../src/spine/services/trusted_agent_timezone_messages.py)
per ledger across both capabilities and all gateway workers. A process-local
lock or a new interpreter per message is insufficient. Apply the shared
[correlation rules](trusted-agent-timezone-contracts.md#3-message-correlation-precedes-command-admission)
before interpretation, including committed lookup and rejection handling:

- Key by ledger and the three-part inbound tuple, never sender, operation
  or role. Each source must be nonfuture and younger than 900 seconds at
  each gate; approval also stays within the proposal's original window.
  Preserve closed markers for each source's lifetime. No eviction at 256
  slots. Enforce the 256-mapping and 65,536-byte private-object limits.
- On disablement, restart, ownership transfer or clock uncertainty, fence
  the old owner and callbacks. Discard pending links, never persist a
  proposal. Before reopening, establish exclusive ownership and a watermark
  at least the maximum of trusted now, the prior watermark and a proven
  independent upper bound on all possibly lost observations, including
  future-dated rejects. Unknown sources must be strictly newer. A clock,
  empty cache or restored ledger alone is insufficient. Without proof
  stay disabled. Automatic recovery is deferred. Losing a pending
  request is acceptable; never revive it. Verify any uncertain change
  manually through existing authorized controls, not through the group
  chat. After restore require a fresh external
  [recovery epoch](permission-enforcement-and-web-admission.md) and review
  of bindings and grants.
- After an uncertain commit or lost receipt, only retry the same protected
  observation. Require original role, correlation and ordering evidence,
  current authorization, exact route and both original time windows for
  [historical disclosure](trusted-agent-travel-period-contracts.md#5-atomic-write-and-historical-disclosure).
  A surviving receipt cannot manufacture missing host facts. No new ID,
  second write, autonomous resend or claim of rollback.

## 7. Evidence required before use

These are full qualification gates. For a disposable rehearsal or a
separately approved isolated trial only, apply §8 to the two host gates.

**Open gate:** registration and a successful hook alone are insufficient.
Prove a terminal failure path for unprefixed follow-ups as well as commands.
Trace the original WhatsApp event through any queue, normalization, logging
and dispatch. Verify one-to-one provenance before batching, no private
content in logs, the exact account, group, channel and any thread, and
reject configuration drift. A synthetic context is not source proof.
The [simulated Spine host](../tests/test_travel_host_qualification.py) and
[recovery tests](../tests/test_travel_host_recovery.py) do not test the
gateway. Exercise the connected bridge offline on a pinned build with a
recording transport and no live grant before attempting staging.
Require independent verification that the guard cannot disappear while
turns can reach ordinary processing, or a terminal host reservation
outside the plugin lifecycle. Verify the actual egress route, accepted
content, reply visibility, binding and handoff clock without logging
private messages. Do not equate this with automatic recovery.

| Probe | Required result |
| --- | --- |
| Register twice; send `/travel` with and without arguments, multiline input, a colon alias, `/traveler`, a quote, an unauthorized command and a plain linked reply. | No collision, silent truncation, alias-based admission, authorization bypass or second handler. Only an explicit complete change may produce a summary. |
| Interleave two senders, duplicate IDs, wrong account/chat, missing metadata, batch and edit; force hook exception or timeout. | Only a singular bound event can reach interpretation. No sender substitution, duplicate command, ordinary fallback or cross-chat reply. Unrelated scheduling still works. |
| Ask for dates; answer, amend, decline, approve; interleave another sender and a scheduling preview. | Only the matching requester can advance a proven link. No write on a date alone, ambiguous yes, decline, stale or superseded approval. |
| Interleave two summaries; swap reply IDs, omit the link, reuse an outbound ID, filter the quote, retry both decisions. | Both exact commands require the correct summary. Decline writes nothing; approval writes once. No reply may select a replacement implicitly. |
| Disable, remove, misbind or fail the bridge; try both commands and `/travel@anchor decline`. | Independent stop before ordinary resolution. No alternative write, reply or send. Ordinary yes/no and unrelated chat still pass. |
| Add, correct and withdraw; try a stale or cross-chat receipt. | Each accepted change requires its own summary and approval. Unusable selectors get the same refusal without disclosing history. |
| Acknowledge, queue, alter, misroute or lose each kind of reply. | Only exact positive handoffs establish links. Withhold on unsafe routing. A lost receipt is not a failed write. |
| Revoke the grant, change mapping or remove the member between summary, approval and receipt. | No stale authority at commit; no unauthorized disclosure afterward. Existing schedules stay fixed. |
| Race two workers, restart before approval and after commit, lose the owner or restore an older snapshot. | No surviving pending authority, second change or unproven replay. Missing exclusive ownership, observation bound or recovery epoch keeps admission closed. |

Record the build, interception point, source-field provenance, acknowledgement
semantics, owner and recovery mechanism, and redacted pass/fail evidence.
If a guarantee is missing, identify the smallest missing host primitive;
do not weaken v1 or substitute agent instructions. A separately authorized
two-sender staging exercise must verify the actual route, handoff and
disablement before leaving the binding enabled. No production authorization
follows from this document or a staging pass.

## 8. Isolated staging pilot

**Decision.** Optimize for a usable one-trip test, not seamless recovery.
One approved test account, one exact WhatsApp group, two allowlisted
testers, one disposable ledger and one serial owner. Use synthetic
people and dates only. No scheduling lane, real preferences, home edits,
corrections or withdrawals in this pilot. Unsupported input may fail.
No automatic retry, recovery or production exception.

Three conditions are essential:

1. **Only the authorized path can write.** Keep §2 and the
   [original grant and eligibility checks](trusted-agent-travel-period-contracts.md#2-grant-and-eligibility).
   Pin the agent, audience, integration, group, generations, original
   observation and currently mapped requester. Check current authority
   through commit and separately at disclosure. An operator must approve
   that specific route and both testers. A chat identifier is not strong
   human authentication. Never let a model provide a protected field.
2. **Only the requester can decide this proposal.** Keep §3's exact
   verbs and §4's same-sender direct reply, first decision and expiry
   rules. Both verbs need the native reply ID, the matching visible
   summary and consistent author metadata, privately bound to exactly
   one acknowledged origin in this account and room. A quoted label or
   body cannot establish identity or consent. Reject missing, filtered,
   known edited, merged, stale, disputed or ambiguous observations.
   Reject known forwarded decisions; see the pilot limitation below.
   Never repair a bad link by selecting the only or newest trip.
3. **At most one change.** Keep §6 and the
   [shared claims and handoff contract](trusted-agent-travel-period-contracts.md#3-shared-correlation-and-confirmation).
   One transaction, one receipt, the same origin and approval claims.
   Redelivery can only stop or recover authorized history. Never repeat
   the operation under a new ID. Decline writes nothing.

### Pilot differences

- **A proposal is not consent.** The current authorized participant can
  submit forwarded initial text. Attribute the new turn to that participant,
  never the forwarded author. Only a separate, exact, direct decision by
  that participant counts. Refuse a forward/edit marker on a decision.
  The pinned WhatsApp projection does not reliably supply these markers;
  for synthetic testing only, trust the current participant's explicit
  reply to the exact acknowledged summary without claiming proof of how
  the text was composed. The private observation identifies this new turn,
  not the provenance of its content. This does not certify the production
  original-message requirement or change the ratified contract.

- **Resolver entry is not authority.** A missing/failed hook may leave a
  command unanswered, discard the proposal or reach ordinary chat.
  Mandatory interception by a second independent guard is not a pilot
  prerequisite. This is safe **only** when neither ordinary chat nor
  another reachable route can use a tool, shell, file, delegated agent,
  configuration, privileged CLI, writer pipe or ledger to effect a change,
  impersonate a source or disclose private results. This is not permission
  to hand a failed operation to another executor. No model or ordinary
  reply can manufacture a decision, acceptance or receipt. Fence the owner
  on uncertain continuity. Do not infer this separation from prompts,
  hook order or a mock resolver.
- **Trust the pinned adapter at acceptance, not the handset.** For the
  approved synthetic audience only, the trusted host may use its own
  synchronous, single-text adapter acceptance as §5's handoff. Under the
  release fence, pin the exact authorized bytes, route and audience before
  calling the adapter. Require one short plain-text call without other
  recipients, chunking, rewriting, mentions or alternate delivery. Check
  the returned channel, matching destination and one non-placeholder
  unique ID. Sample trusted UTC on successful return between Spine's
  checks; bind the accepted text, ID, sender, time and origin privately.
  Invalidate collisions rather than overwriting. Verify the direct quote
  again on decision. Neither a queue success, duplicate key, failed call,
  uncertain acceptance nor a later quotation can create a valid link.

  Independent proof of final provider text, destination and provider
  time is **not** required for this pilot. The adapter can echo the
  requested room; its return is not independent proof of egress, delivery
  or a human reading the message. Scope trust explicitly to the single
  pinned adapter and synthetic audience. A known mismatch or uncertainty
  about even that handoff means **no approval**. If the host cannot bind
  the exact accepted summary, remain record-only. The pilot cannot waive
  the [ratified confirmation rule](trusted-agent-travel-periods.md#4-commit-disclosure-and-retry).

### Trial and stop conditions

1. **Prepare separately.** Use a disposable instance, immutable candidate
   and private schema 28, not a shared service. An existing staging group
   and account can be used in a dedicated window if explicitly authorized:
   pause the usual handling of this room, fence all competing writers and
   use a fresh, exclusive test binding. Do not start a second listener on
   an active account. Bind the exact account and peer to a reduced agent,
   no other accounts, default privileged route, broadcast or shared
   workspace. Set an explicit sender allowlist and zero debounce; reject
   any turn whose original identity, source time or singularity is unclear.
   Use an isolated principal without access to operator configuration,
   shared ledgers or other agents. Deny ordinary tools (`tools.deny: ["*"]`),
   elevation, shell commands, delegation and config changes. Verify the
   effective policy including sender overrides, mounts and fallback routes
   before connecting. Keep the writer and its channel-bound ingress out of
   model tools. No paid fallback, content tracing or private identifiers in logs.
2. **Bind through supported APIs only.** Use WhatsApp-only
   `api.registerCommand` (inert command handler), `api.on("reply_dispatch")`
   and `api.runtime.channel.outbound.loadAdapter("whatsapp")` →
   `sendText` with the pinned account, group, reply source and safe text.
   Fail closed for writes if any required fact is unavailable. The
   [offline entry](../tests/openclaw_travel_pilot.mjs) remains a simulator.
   The [pilot extension](../extensions/spine-travel-pilot/README.md) runs
   a single disposable owner without importing tests. Verify the isolated
   host and current group policy first. Stop if the actual direct reply
   fails to carry a usable ID, body or matching author.
3. **Exercise.** In a fresh approved test fixture, use the §1 example
   with synthetic Lynn and a second tester requesting synthetic Caleb
   for January 20–21. Verify no change on summaries. Cross the replies;
   try an unlinked command and an old link after a new summary. None
   may decide anything. Tester B replies `/travel decline` to B's summary;
   repeat, then try approving it: zero writes. Tester A replies
   `/travel approve` to A's summary. Replay the same observation once.
   Privately verify exactly one active interval
   `[2027-01-10T05:00Z, 2027-01-18T05:00Z)`, one audit increment, one
   receipt and two distinct claims. Check existing items/reminders unchanged.
   Interrupt before approval and after commit; test missing hook and
   ordinary-chat isolation separately. No independent change or second write.
4. **Disable first.** Close the binding/owner and pending links; stop
   the isolated path. Late replies must not write. If a receipt was lost,
   verify the trip privately under existing authority before deciding
   anything further; no claim of rollback. Revert only isolated test
   configuration under its authorization, remove any separately authorized
   test grant through operator controls, and retire the disposable instance.
   Never downgrade a ledger, reuse an uncertain epoch or restore pending
   authority. No automatic re-enable, shared rollout or production promotion.
