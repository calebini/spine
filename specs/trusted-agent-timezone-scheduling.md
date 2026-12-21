# Trusted-agent timezone scheduling

Status: Ratified logical amendment v1.0.0, 2026-12-21 (SPINE-113).
Not implemented. The [released timezone contracts](subject-timezone-contracts.md)
remain trusted-local only. Ratification grants no access.

## 1. Decision

“Schedule a task for Lynn to call me at 09:00 her time on January 12.”
Spine resolves the date in Lynn's effective timezone. Anchor can propose
and create the task **as Anchor**. It cannot inspect Lynn's travel periods
or change her preferences. The person asking is recorded for attribution,
not used as a source of permissions.

This is an opt-in, shared scheduling capability for a trusted audience.
Everyone admitted through that binding can exercise the same limited
authority, even if they have different permissions elsewhere. Do not enable
it for an audience that needs per-person enforcement.

| Fact | Source and consequence |
|---|---|
| Authorizing actor and executor | One dedicated active `agent` subject, bound by the host. The inner `actor_subject_id` must match. |
| Observed requester | One current-message sender mapped to an active person subject; `agent_observed`, unverified. Do not evaluate or borrow this person's grants. |
| Time basis | The explicitly requested person. Never infer from an assignee, requester, venue, route or chat. |
| Access owner | One explicitly configured, adopted subject group. Neither the agent nor the requester acquires creator-derived edit rights. |
| Assignee, participant and delivery target | Independent scheduling inputs. No implicit association, sharing, routing or reminder. |

## 2. Admission and grants

1. Default off. A trusted operator binds one ledger and configured
   `multi_user` / `trusted_identity` realm, agent, exact WhatsApp integration
   account and conversation, same-chat reply audience, and owning group.
   Give this binding a stable identity and revocable generation. A different
   audience needs a distinct binding; no wildcard, forwarding to another
   chat or automatic DM access. Trust in a group's membership is operational;
   the binding does not prove who can see it.
2. Select this mode **before** interpreting a request. Require a host-supplied
   conversation binding outside model control, or an isolated entry point
   restricted to that one conversation. A prompt, session key, payload actor,
   caller-chosen configuration or `--openclaw-whatsapp` delivery switch is
   insufficient. If the deployment cannot restrict the source and response
   this way, keep it disabled. Never retry a denial through a different mode,
   unrestricted CLI, operator credentials or a worker identity.
3. Use only a unique, current operator-approved mapping of the observed
   sender for this source. Pin the mapping mechanism in the binding, not
   per message. Neither the model nor the message selects the mapping.
   A subject-only mapping records a claim, not an account
   association. Unknown, inactive, conflicting or missing attribution stops
   the operation. No names, quoted senders, forwarded authors, prior turns
   or enrollment by inference. This observation is **not** an account login
   or command on the human's behalf. If using the [account attribution
   path](accounts-and-chat-attribution.md), all its lifecycle, binding and
   registration checks still apply. Never downgrade a failed account or
   delegated request to agent authority.

   Even in a single-chat deployment, the trusted adapter must bind each
   proposed operation to one immutable observation of its originating
   message reference, conversation and sender **before** dispatching it.
   Preserve that association through queued work, callbacks, preview,
   confirmation, commit and retry. Never reconstruct it from a session's
   latest sender. Reject missing, mixed or ambiguous associations; an
   operation cannot take another message's sender. This preserves an
   observation, not proof of identity.
4. Require the agent's own current ordinary `member` role in the bound group
   and an active named-subject `subject_timezone.use` grant on the exact
   person's `subject_timezone_preferences`. Reuse [operator provisioning](subject-timezone-contracts.md#grant-provisioning)
   and its expiry, revocation and access epoch. The grant interval covers
   the time of use, not the appointment date. A use grant authorizes
   conversion, not the publication of a new item to arbitrary readers.
   No timezone grant to the requester, group or chat is required or created.
5. Apply [resource permissions](permissions.md) as the bound agent, with
   member-level authority at most. Check creation, [D-01 people selection](people-and-responsibility.md),
   catalog and reference use, rendering disclosure, route use and content
   release independently, including defaults and resulting state. Permit
   delivery only through an independently approved same-group route to the
   bound audience under the [existing protected creation rules](trusted-multi-operator-web-api.md).
   A reply is not delivery approval. Reject unsupported effects rather
   than dropping requested people or reminders.

This is a narrow exception to [mapped-user admission](permission-enforcement-and-web-admission.md#11-immediate-trusted-multi-operator-delivery),
not a new ACL. Do not provision the agent as a selectable web operator, interpret a
missing account as unrestricted access, or reuse `self`, `trusted_operator`
or a human's `selected_account`. Ordinary trusted-local tools stay unchanged.
An integration with unrestricted shell or ledger access remains trusted
at the host boundary; this path alone cannot contain that process.

## 3. Preview and create

The only new chat operations are the following two. Preserve the existing
[resolution rules](subject-timezones.md#3-resolving-a-new-request) and
[v6 scheduling semantics](subject-timezone-contracts.md#preview-create-and-retry).

- **Preview:** `subject_timezone.resolve` over one complete proposed
  `spine.schedule-create.v6`, with stable command ID and no previous guard.
  Check the same scope, use and people permissions as for fresh creation,
  at admission and again before release. Resolve in Spine, not from chat
  history or hand-converted offsets. No writes, reserved slot or sends.
  “Don't create it yet” stops here. No bare conversion or itinerary lookup.
  Ask for clarification if the time subject or assignment is ambiguous;
  discovery requires its own existing authority.
- **Create:** `schedule.create` v6 only on an instruction to schedule. An
  unambiguous request can use an internal preview in the same interaction. A later
  confirmation must match the pending proposal and observed requester in
  the same binding. Every fresh chat create must echo the preview guard
  over the unchanged intent. Recheck current authority and recompute inside
  the write transaction, including checks before commit. An expired grant
  denies; a stale preview requires a new preview and confirmation. Never
  drop a guard or silently substitute an explicit zone. No chat dry-run or
  unguarded create; the local direct-create and dry-run rules do not change.

No chat `show`, `display` or `update` of subject timezones, grant planning
or application, owner administration, or general command passthrough.
An explicit zone or exact instant **as the target time basis** is outside
this subject-local operation. This does not exclude the reference instant
needed for “tomorrow”. If the target is explicitly zoned or absolute,
initially or in a clarification, stop the shared operation without creating
an item and invalidate its pending proposal. Never
transfer its intent, guard or authority to another path. Existing
explicit-zone and UTC creation remain available only to a separate,
independently admitted request. No change to HTTP, existing schedules,
recurrence, reminder work, rendering or dispatch.

## 4. Disclosure, evidence and retries

Keep the full conversion and guard inside the trusted scheduling adapter.
Before handing anything to the model or chat, restrict the answer to the
approved audience and the requested wall date/time and time basis, authorized
item facts and preview/commit outcome. For example: “January 12 at 9 AM
Lynn's time. Nothing created.” Do not return the derived zone, offset, UTC
instant, home/override source, boundaries, revisions, private identifiers,
guard, raw receipt or diagnostics through this path, including tool traces,
logs and shared histories. Authorized ordinary item reads outside this
path can show the pinned zone, and notification timing can reveal an offset.
The operator must accept that exposure for the owning group and any
delivery audience when enabling the binding.

Recheck the active agent, binding and mapping generations, membership and
applicable permissions against current state before releasing a preview
or committing. Serialize permission checks with revocation as in
[permissions §6](permissions.md#6-multi-user-evaluation). Recheck attribution,
binding and applicable disclosure rights before releasing any result.
Return only a generic denial when unauthorized, including for errors and
retries. Authorized `date_required` asks for a definite date;
`time_unresolved` asks for another subject-local time or explains that
an explicit zone or instant needs a separate request under §3. Never
reveal candidate zones, a roster match or preference existence on denial.

Bind the guard and pending intent to the existing preview inputs **plus**
the agent mode, binding identity/generation, owner, audience, observed
requester, mapping generation and originating request reference. Isolate
pending intents by request, not shared chat session. A follow-up carries
its own message observation. Link it to exactly one pending operation and
require the same conversation, observed sender, mapped subject and binding
and mapping generations. Never replace the original observation. A missing,
expired, ambiguous or mismatched confirmation cannot commit a proposal.

On success atomically persist group ownership (no creator entitlement),
ordinary schedule, audit, receipt and [restricted conversion evidence](subject-timezone-storage.md)
plus a restricted attribution link identifying the same context and originating
request. Record the agent as actor and executor, and the observed subject
separately as unverified. No raw messages or phone numbers. No new durable
observation per preview, denial or duplicate.

**Message redelivery precedes command replay.** Before allocating a command
ID, distinguish a new instruction from redelivery using the originating
message reference in its integration and conversation namespace, not text
or session history. Within the supported retry window, concurrent or repeated
delivery of the same instruction or confirmation must select the same
operation, never a new preview or create under a replacement ID. Preserve
the prepared command ID, timestamp and normalized intent across retries.
If the message is too old, freshness is uncertain, or the association or
prepared operation cannot be recovered (including after restart or expiry),
reject or reconcile the original outcome; missing transient state is not
proof of a new instruction. A genuinely new message can request identical
work. Define the bounded retry window and recovery evidence before activation.

**Command replay.** For an existing command ID, before conversion, guard
checks or conflict disclosure, require the original agent context and
request correlation, active binding and current item,
reference, receipt and audience disclosure rights. A different requester,
chat, mode or inaccessible receipt gets no result or conflict detail, even
with the same agent and ID. Apply this separation in both directions across
local, web and chat entry points. An authorized identical retry returns the
permitted original outcome, even after the use grant expires; no fresh
conversion or duplicate work. Different intent under an authorized prior
ID conflicts. Recheck disclosure before release. If a committed result
cannot be released, do not claim rollback or retry with a new ID.

## 5. Exit and acceptance

Disabling the binding stops admission, pending proposals and chat replay;
it never cancels committed items or reminders. For [verified delegation](identity-and-access.md#5-trusted-request-context-and-agent-delegation),
disable shared authority, invalidate pending contexts, require qualified
[origin and audience evidence](openclaw-admission.md) and close privileged
bypasses. Apply the intersection of verified requester rights, executor
limits and delegation/channel scope. No shared fallback or historical
reattribution.

Before implementation publish the versioned admission and attribution
extension, bounded sender mapping and correlation rules, guard and replay
bindings, safe response projections, storage/atomicity requirements and
positive and negative fixtures. Keep existing schemas frozen. Activation
also requires demonstrating actual conversation isolation on the host;
this amendment asserts no OpenClaw capability.

| Acceptance case | Required outcome |
|---|---|
| Fresh chat; Lynn has Paris home and a Toronto override covering January 12, 2027. Preview the opening task for 09:00, explicitly assigning Lynn. | With the agent's use, group and people authority, resolve internally to 14:00Z. Reply with Lynn's wall time only; nothing persisted. Matched confirmation creates one group task with Lynn assigned, no inferred recipient. |
| Only the requester has use; then only the agent has use. | First denies. Second succeeds with all independent checks; requester evidence remains unverified. No operator fallback. |
| Grant is valid but membership, requested assignment, route approval or release is missing. | Deny the complete request before disclosure or commit. No partial task, policy or work. |
| Unknown sender, quoted operator, other chat, forged actor or delivery flag alone. | None can supply missing admission or increase rights. Even a recognized operator cannot inspect trips or change grants here. |
| Revoke use during preview or before commit; alternatively shorten the trip after preview. | Withhold conversion or deny creation on lost authority. A changed answer requires fresh confirmation; no silent switch to 08:00Z. |
| Another sender says “yes” or reuses the command ID; original sender retries after a lost reply. | No cross-sender commit or receipt disclosure. Original authorized retry yields one result and one task even after use expiry. Loss of item access denies replay. |
| Caleb and Lynn submit overlapping requests in one chat. Caleb's preview callback runs after Lynn's message. | Keep Caleb's operation and observed sender together. Reject a mixed callback or ambiguous confirmation, even when both senders are registered. |
| After `time_unresolved`, Caleb replies “use 09:00 Toronto time.” | End the shared operation, discard its pending proposal and create nothing. No switch to a privileged CLI. A separate independently admitted explicit-zone request still works. |
| Creation commits but the reply is lost. The original message arrives twice within the retry window and again after correlation state expires. | Within the window reuse the original operation and apply protected replay. After expiry reject or reconcile; never mint a replacement command ID. One task, no duplicate work. |
| Cut over with a pending preview and an existing reminder. | Old preview and shared path denied; no fallback. Existing schedule, work, attribution and historical receipt unchanged. |
