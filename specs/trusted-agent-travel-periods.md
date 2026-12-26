# Confirmed travel periods through a trusted agent

Status: Draft logical amendment (SPINE-114). Not ratified, implemented or
enabled. No change to the [trusted-local commands](subject-timezone-contracts.md)
or [scheduling-only agent contract](trusted-agent-timezone-contracts.md).

## 1. User outcome

> **Caleb:** Lynn will be in Toronto January 10 through 17, 2027. Update her timezone.
>
> **Anchor:** Use Toronto time for Lynn for all eight days, from midnight
> January 10 until midnight at the start of January 18, Toronto time?
> Her home setting and existing events and reminders won't change. Approve or decline?
>
> **Caleb:** Approve.
>
> **Anchor:** Saved: Lynn, Toronto time, January 10–17 inclusive. Afterward
> the usual timezone rules resume. Receipt: T7K2.

The receipt label is illustrative. Nothing changes before explicit approval.
This changes **one person's temporary preference**, not the group's timezone
and not a schedule. An authorized new request for 09:00 Lynn's time on
January 12 resolves to 14:00 UTC. In this example, with Paris home and no
following trip, 09:00 on January 18 resolves to 08:00 UTC.

## 2. Exactly whose preference may change?

Use the [trusted-agent admission boundary](trusted-agent-timezone-scheduling.md#2-admission-and-grants)
with a separately enabled travel capability, initially `subject_only`.

- A trusted operator binds one active agent, exact WhatsApp integration
  account and conversation, same-chat audience and **one** active adopted
  Spine group in the selected ledger and realm. No wildcard, implicit DM,
  group-name match, delivery-target inference or caller-selected group.
- Extend the existing [grant framework](permissions.md) with one travel-only
  operation scoped to that group and granted to the **named agent**. Require
  a current, unexpired, unrevoked grant and ordinary member role for the agent.
  Use trusted-local operator provisioning and existing revision, expiry,
  revocation and access-epoch rules. No per-traveler grants, new ACL, implicit
  power from membership alone or grant administration in chat.
- The target must be one active `person` with a unique effective membership
  in that exact group at evaluation time, regardless of role or account.
  Use [D-01 roster rules](people-and-responsibility.md#6-scoped-discovery-and-protected-admission--approved-product-policy)
  even for a known ID. A new member becomes eligible; departure removes
  eligibility. Another group the agent serves cannot supply the missing
  membership. No recursive expansion or global directory fallback.
- The requester is the uniquely mapped current sender, recorded as
  unverified attribution. Their approval confirms the instruction, not the
  traveler's consent or an authenticated identity. Authority comes from the
  agent alone. Only enable for an audience trusted to request changes for
  **any** eligible person, including future members.

The preference remains person-owned. Its effect on authorized future
conversions is shared across contexts, even after the person leaves the
group. Do not copy it per group or silently undo it on revocation.
Travel authority confers no scheduling, general timezone use, home edit,
itinerary read, grant, delivery or independent disclosure authority.
Conversely, `subject_timezone.use` never authorizes a travel change.

## 3. Propose one change, then approve or decline

1. Select the bound travel operation before interpretation. Require an
   explicit request to add, correct or withdraw one period for one person.
   Talking about a trip is not an instruction. Clarify unclear names,
   destinations, dates, years or boundary times without disclosing stored
   preferences. A clarification is never approval.
2. Apply [existing time rules](subject-timezones.md#2-preferences-and-travel-periods):
   a named IANA zone, inclusive start, exclusive end, two finite unambiguous
   endpoints, no overlap. For clearly inclusive whole dates, **propose**
   destination-local midnight at the start and midnight after the last day,
   both shown explicitly. Do calendar arithmetic, not elapsed 24-hour days.
   Ask if the end day is unclear or a boundary is skipped or repeated.
   Never infer boundaries from the new override itself. At expiry use any
   next effective period, otherwise home, otherwise unknown. No reset job.
3. For a correction or withdrawal, require an exact prior same-binding travel
   receipt identifying the subject and still-current period version. A
   private lookup verifies it; no listing or guessing by proximity. If
   another path has changed it, direct the user to private management.
   Never overwrite, split or expose an unrelated period to resolve overlap.
4. Present the action, authorized person label, proposed zone and exact
   boundaries in the originating chat. For withdrawal identify what would
   end by its same-chat receipt and previously disclosed scope. Ask explicitly
   for approval or decline. Keep the pending proposal private and transient;
   no durable reservation, receipt or preference change. Only mark it
   confirmable after successful summary handoff. If the handoff is uncertain,
   do not accept approval against that summary.
5. Accept a distinct, fresh affirmative or negative response from the
   **same observed sender** with the same mapping in the same binding,
   correlated to exactly one unchanged pending summary. Plain “yes” works
   only when unambiguous; never pick the latest group turn. Quoted text,
   a forwarded approval, a different sender or the original instruction
   cannot approve. Decline closes the proposal without writing. Changed
   terms invalidate the proposal and require a new summary and approval.
   Serialize competing decisions: the first valid decision consumes the
   proposal; a later decline cannot undo a commit or vice versa.
   Never interpret “yes, but until Friday” as approval of either version.

## 4. Commit, disclosure and retry

Reuse [message correlation and recovery](trusted-agent-timezone-contracts.md#3-message-correlation-precedes-command-admission)
across both agent operations: one serialized admission owner per ledger,
one message namespace independent of sender, 256 live slots total and the
original 900-second window without retry extensions. Each follow-up has
its own immutable host observation. A clarification may supply missing
facts, not authority. Disallow message reuse between scheduling and travel.
If pending state is lost, expired or disabled, require a new request;
an old approval cannot revive it.

Bind the proposal to the exact normalized change, target, preference revision,
period version if applicable, resolved endpoints and timezone data, original
observation, binding and mapping generations, requester, group, audience,
agent, membership identities/revisions, grant and access evidence. Recheck
current authority and eligibility before summary release, inside the write
transaction through commit and before each result release. Use trusted now,
not the trip dates. Leave/rejoin or disable/re-enable cannot revive a proposal.
If facts or authority drift, withhold stale results. A different permitted
proposal needs fresh approval; never silently refresh and write.

On approval use the [preference writer's invariants](subject-timezone-storage.md):
one transaction for the version-checked change, restricted audit, receipt,
agent attribution and origin/approval claims. Preserve no-change semantics.
Record the agent as actor, never as self or trusted operator. Persist no
raw chat or phone identifiers. Denials and rollbacks leave no partial writes.
No item version, recurrence, reminder work, notification or reset timer.

An authorized duplicate returns only the original permitted outcome, not
current trip information. Check original context, binding, current authority,
target membership and disclosure **before** exposing results or conflicts.
A changed request cannot reuse a receipt. A lost reply never justifies a
fresh write. No cross-lane replay. If release fails after commit, do not
claim rollback. Use a generic refusal for inaccessible targets or periods.

The only new disclosure is the proposed change and its safe same-chat
receipt: action, authorized person label, user-supplied or clarified zone
and interval, outcome and opaque correlation label. A label alone grants
nothing. No home value, other trips, private IDs, raw receipt, guard or
diagnostic in chat, model inputs or logs. Never switch to a privileged CLI.

## 5. Acceptance before activation

| Case | Required outcome |
|---|---|
| Toronto example, then decline or silence | No write. Fresh request plus approval records one period; test both boundaries, adjacent trip and missing home. |
| Same name twice, unclear last day, DST gap/fold, or correction after preview | Clarify and summarize again. No mutation on clarification or partial approval. |
| Two people interleave requests; another person says yes; sender has two pending proposals | No cross-confirmation or guessed match. An exact same-sender approval applies only its proposal. |
| Wrong chat/account, member of another group only, use grant only, or home change | Deny without confirming roster or itinerary facts; no fallback. |
| Target joins, leaves, then rejoins; grant revoked during approval | Fresh eligibility follows membership. Old summary never becomes usable again. Revocation ordered before commit prevents the write. |
| Local edit or overlap races approval; same-chat correction or withdrawal | No lost update or leaked conflicting facts. Only a current exact period can change, once per confirmed action. |
| Duplicate approval, restart, lost reply, or release denied after commit | At most one change. Replay only under current protected authority; unknown pending state cannot commit. |
| Prior appointments and queued or leased reminders exist | No changed instants, regenerated work, sends or history edits. Existing scheduling-only chat cannot manage preferences. |

This draft requires successor contracts and storage evidence before
implementation.
