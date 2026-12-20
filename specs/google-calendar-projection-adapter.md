# Google Calendar and Tasks projection adapter

Draft for SPINE-108. This internal adapter contract accompanies the [high-level design](google-calendar-projection.md), which defines routing, exported fields, lifecycle labels, recurrence, and catch-up eligibility.

**Implemented pilot boundary.** The trusted-local `google-calendar-pilot.v1` adapter binds one explicit class and pickup to an existing writable secondary calendar. It stores both mappings atomically in `external_projections` and commits each outbound write to `side_effect_attempts` before dispatch. The scoped external reference retains the group, binding actor, calendar ID, representation and opaque Google event ID. Remote private properties identify the copy, desired revision and write for restart recovery. Authority and export eligibility are rechecked on publish. The pilot exports no location fields. The [operator procedure](../docs/GOOGLE_CALENDAR_PILOT.md) describes tailnet consent, manual binding, and one-pass scheduling. Automatic calendar provisioning and the broader lifecycle below remain draft.


## Ownership and interface

The Spine service computes the desired copies from the current group, schedule, assignments, lifecycle and authorized destinations. The adapter translates an operation on one copy into a Google request and interprets the result. Provider reads supply delivery evidence. Only a Spine command can change the underlying schedule or assignment.

| Internal operation | Required input | Evidence returned |
|---|---|---|
| Provision a destination | Authorized account binding, group calendar or subject list, stable setup operation identity | Verified account and container reference, or the outcome requiring recovery |
| Ensure a copy | Copy identity, current source version, desired revision, allowed fields, known provider reference if available | Confirmed creation or update and scoped provider reference, definitive rejection, or uncertain outcome |
| Retire a copy | Copy identity, current desired revision, proof Spine published it, bound provider reference | Confirmed removal or verified absence, definitive rejection, or uncertain outcome |
| Inspect an operation or copy | Same account, container and exact reference or recoverable creation identity | Verified match, verified absence, or inconclusive evidence with reason |

These are proposed in-process types. A separately deployed caller would require a versioned request/result schema and compatibility fixtures before consuming the interface.

For a shared calendar connection or replacement, verify that the authenticated caller currently holds the owner or admin role in the target Spine group and has authorized the destination Google account. Check both before provisioning or activating a binding. An ordinary member presenting a valid Google grant receives a denial before any Google write. On a denied replacement, the current binding stays active.

For shared-calendar publication, use the authorized group binding as the grant for eligible items in that canonical group. Creator identity adds no approval step. Build the outgoing entry from the intersection of the representation’s approved fields and the item’s current export permissions. Recheck restrictions at dispatch, including on retries and restoration. Reconcile a previously published copy if restrictions tighten: clear fields that can no longer be shared, or retire the mapped copy if export of the whole item is prohibited.

Acceptance case: A member who did not connect the Family Loop calendar creates science class in that group. Its approved title and time appear without separate approval. An item-level restriction on location omits the location even if Spine knows it. A second eligible class marked as prohibited for calendar export produces no Google entry.

### Concurrent initial setup of a shared calendar

After authorization and before any Google create, atomically claim initial setup by ledger instance and Spine group. The first committed claim binds the operation to its authorized Google account. Caller identity, Google account, and request ID cannot partition that claim. A competing authorized request returns the existing setup status without changing the account or sending a create. Reuse the durable claim after restart, including when the outcome is unresolved. Once active, an initial setup request reports the active binding. Switching accounts requires **Replace calendar**.

Acceptance case: Two Family Loop admins select different Google accounts concurrently. Exactly one initial setup wins and sends a calendar create. The other sees the winning setup’s status. If the reply is lost, reopening setup with either account shows the same unresolved operation and the create count stays at one.

On definitive provider evidence that the initial create produced no calendar, record terminal failure and release that attempt’s group claim atomically. Retain the attempt and its evidence. Replaying the failed request returns its recorded outcome. A fresh explicit request must recheck the caller’s current group role and Google grant and compete for the released slot under the normal first-claim rule. A timeout, inaccessible account, or inconclusive lookup leaves the existing claim flagged and held.

Acceptance case: Google definitively refuses the first admin’s create. A second current Family Loop admin can start a fresh operation with a different authorized account. A replay of the first request neither sends a create nor releases the second admin’s claim. The same fresh-start path is available on the original authorized account.

### Uncertain destination setup

Record the setup intent before sending the calendar or list create. If the reply is lost and the particular container cannot be verified, persist an unresolved status for that setup. Repeated setup requests for the same destination return the outstanding operation, including after restart or reauthorization. While unresolved, no worker, user or operator may issue a second create. Inspection can confirm success only with evidence tying the exact container in the authorized account to that operation. A matching display name is insufficient. Until confirmed, keep publication to that destination pending. For a replacement, keep the old binding active and defer its cleanup.

Acceptance case: Google may have created Family Loop before the reply was lost. After a restart a second authorized admin opens setup and sees it flagged. The create-attempt count stays at one and no events are sent to the unconfirmed calendar. Apply the same case to Sam reopening setup for a personal Tasks list. Other active destinations continue syncing.

### Unavailable shared calendar

If the bound container is unavailable, suspend writes there, retain the account, calendar ID, copy mappings and pending work, and expose its status to the group owner and admins. Container unavailability cannot establish deletion of individual entries. Recheck access to the stored calendar ID. On recovery, verify the binding is still active and authorized, then reconcile pending work from current Spine facts. A different calendar with the same name cannot satisfy recovery. Only an explicit authorized replacement may switch destinations.

Acceptance case: The Family Loop calendar disappears, then Friday’s pickup moves to 4:00 in Spine. Calendar publication pauses while personal Tasks continue. When the original calendar returns, publish the current 4:00 pickup once. If a replacement has already become active, recovery of the former calendar may resume authorized cleanup there but never ordinary publication.

### Replacing the shared calendar

Before provisioning, atomically claim one replacement operation per ledger and group and record the expected active binding and revision. The first authorized claim wins. Return its status to competing authorized callers without provisioning another calendar. Preserve the claim across restart and uncertain provisioning. At activation, atomically verify the winning claim, the original active binding and revision, and current authorization before switching. Replaying a successful activation returns its recorded outcome. A stale completion cannot activate a destination, redirect publication, release a newer claim, or start cleanup.

Acceptance case: Alex and Sam both request replacement of calendar A with different accounts. Alex wins and Sam sees Alex’s status. A remains active while Google provisions B. If A is still current at the expected revision, activate B once. If a delayed response arrives after the active binding changed, record the stale outcome and leave the current calendar and its copies alone.

Track replacement publication and retirement against both destination bindings. Before retiring an upcoming copy, verify its old binding and recorded provider reference, its current confirmed replacement, and that it is still upcoming. Retry outstanding cleanup independently. A missing grant or inaccessible calendar leaves cleanup outstanding and visible to the operator. Restrict cleanup to recorded Spine copies. Retain the old calendar, its past entries, and entries added manually.

For a native series spanning past and future, preserve past occurrences and exceptions. Limit retirement to future occurrences covered by the confirmed replacement. If the adapter cannot safely isolate that portion, report outstanding cleanup for the series.

Acceptance case: Friday’s pickup is confirmed on the new calendar while Saturday’s publication times out. Remove only Friday’s old pickup. On retry, reconcile Saturday’s publication before removing its old copy. Yesterday’s pickup and a manually entered Friday pickup with the same title stay on the old calendar.

### Callback deployment

Serve the Google OAuth callback on `cortext1` over tailnet-only HTTPS and register its exact redirect URI with the Google OAuth client. Scope tailnet access to the callback service. Google redirects the consenting browser there after authorization. Validate the response against the pending Spine request before exchanging the authorization code with Google. Tailnet access alone grants no authority to link a subject or group. Keep the token exchange, credential storage, and subsequent sync on `cortext1`. A Cloudflare relay is a possible later deployment.

Acceptance case: Sam approves on a phone with access to the callback over Tailscale and completes linking. The same browser outside the tailnet cannot reach the callback, so that attempt cannot activate a new binding. After successful linking, sync continues when Sam disconnects the phone from Tailscale.

### Personal Tasks setup

Key initial list provisioning by ledger instance and subject. Atomically claim setup before creating a list. Concurrent requests for the same person, including requests from different groups, reuse the active binding or return the existing setup status. A different group or Google account cannot initiate a second list alongside a pending, unresolved or active binding.

Store the subject’s explicit publishing choices separately from the list binding, scoped by group. Check the source group’s opt-in and current eligibility before publishing to the personal list, including on catch-up and replay. First enabling a group starts catch-up for that group only. Keep the source group in each task’s logical copy identity.

Acceptance case: Sam belongs to Family Loop and a volunteer group. With only Family Loop enabled, an assigned volunteer task produces no copy. When Sam enables the volunteer group, its eligible task appears in the existing list, the Family Loop copy keeps its mapping, and the list-create count stays at one.

When Sam disables the volunteer group, retain its mapped copies and disable writes scoped to that subject and group. Recheck opt-in before every write attempt, including a queued completion, reassignment removal or retry. If a request was already sent, record its outcome without issuing a compensating write while the group is disabled.

Acceptance case: A volunteer task completion and a Family Loop date change are queued for Sam when Sam turns off the volunteer group. The volunteer copy stays in the list with its existing checkbox state. The Family Loop date change publishes through the same list binding.

On group re-enablement, reconcile that subject’s copies and eligible assignments in the enabled group against current Spine facts. Apply the same deletion, checkmark, reassignment, unresolved-create and initial eligibility rules as on reconnect to the same list. Reuse surviving mappings. Other groups keep their existing sync progress.

Acceptance case: While the volunteer group is off, a Friday shift moves to Saturday, Sam deletes a different personal copy, and another assigned task becomes overdue before its first publication. Turning the group back on updates the surviving shift to Saturday, preserves the confirmed deletion for the continuous assignment, and skips the never-published overdue task. Open undated tasks and open tasks due on or after Sam’s fixed catch-up date qualify.

### Unavailable personal Tasks list

Keep the unavailable binding, scoped copy mappings, group selections and pending work. List disappearance is insufficient evidence of task deletion. Before resuming, verify write authority and the same active Google account and list ID. Reconcile under existing reconnect rules for each currently enabled group. A same-name list with a different ID requires explicit replacement by the verified subject. If the original returns after replacement, the old binding stays inactive.

Acceptance case: Sam’s list goes missing with Family Loop and Volunteer enabled. Both groups’ writes to Sam pause while Alex’s list and the shared calendar continue. Sam disables Volunteer during the outage. When the original list returns, only Family Loop catches up. If the list stays missing, a group admin cannot replace it for Sam.

For a confirmed personal-list outage, persist one alert intent per binding and outage together with the transition to unavailable. Route through an explicit active OpenClaw WhatsApp direct delivery target bound to the assignee. Use the private target established and authorized through verified setup. A group route, display name, or initiating chat context is insufficient. If the private route is unavailable, expose the undelivered alert in sync status. Use the canonical side-effect attempt ledger and a stable delivery identity across retries. An uncertain send outcome must be reconciled before resending.

For recovery, use a distinct durable notification identity on the same personal binding and outage. Make one private recovery message eligible only when the pause alert has confirmed delivery and catch-up for that outage has completed successfully. Restored access alone is insufficient. A queued send or an ambiguous result is insufficient evidence of pause delivery. Recheck that the binding is current and healthy before dispatch. Apply the same private routing, durable attempt recording and replay rules as for the pause alert.

Acceptance case: With the pause alert delivered, restoring access starts catch-up and sends no recovery message yet. Completing catch-up across the enabled groups makes one recovery message eligible. Replaying completion after a restart leaves one intent. With no confirmed delivery of the pause alert, the same catch-up completion produces no recovery send.

Acceptance case: A timeout followed by a successful list read emits no alert. Confirmed loss then triggers one private pause alert even if two enabled groups detect it, checks repeat, or the worker restarts. A confirmed recovery followed by another confirmed loss creates a new alert intent.

### Replacing the personal Google account

Use an explicit subject-authorized replacement operation. Apply the same verified WhatsApp confirmation and destination provisioning rules as initial setup. Show the old and new accounts, enabled groups and old-copy retention before confirmation. Cancellation or uncertain provisioning leaves the current binding active. On confirmed readiness, atomically switch the subject’s active binding. Start first sync under the new binding for currently enabled groups, using current assignments and existing suppression rules. Recheck the active binding before each write so queued work cannot resume writes to the former list. A replay after cutover reuses the new active binding and its copy mappings.

Acceptance case: Sam confirms a move from work to personal Google. During setup a pickup preparation task changes date. Once the personal list is ready, the eligible task appears there once at its current date. The work copy stays in place and receives no further writes. A group Sam disabled remains excluded.

### Verified WhatsApp sign-in for personal linking

On an authorized invitation request in Family Loop, record the pending invitation in Spine against the ledger, group and intended subject before acknowledging it in the group. The acknowledgement tells the assignee to open a DM with Kinflow and ask for their invitations. The group handler completes its turn there. In the new DM, authenticate the sender before looking up or displaying pending invitations for that subject. The assignee selects and accepts the intended invitation in that private conversation. Neither an outbound invitation DM nor access to another chat’s history is required. Apply the [Spine identity and messaging rules](identity-and-access.md): verify the gateway event and originating sender, resolve the sender’s active identity binding, and match the subject, private conversation and pending invitation to the intended setup. An unmapped sender requires explicit enrollment before proceeding. Confirm current group eligibility and the subject’s publishing choice separately.

Acceptance case: Sam starts a DM with empty history and asks for invitations. Spine returns Sam’s pending Family Loop invite. Acceptance in that DM can start Google consent. Alex asking the same question can see only Alex’s invitations. Alex forwarding the invitation or replying to it from Alex’s account cannot initiate a Google link for Sam. Receiving the same reply twice cannot initiate a second consent request. The [trusted web account chooser](trusted-multi-operator-web-api.md) and tailnet access alone cannot establish the assignee’s identity. Verified WhatsApp admission is an implementation prerequisite.

Bind the pending Google consent request to the verified WhatsApp setup, subject and group. When Google returns, validate the callback against the pending request, recheck the subject binding and group eligibility, and confirm the required Tasks grant before provisioning. In the original private WhatsApp conversation, show the Google account verified during authorization and ask the assignee to reply CONFIRM or CANCEL. Accept CONFIRM only from the verified initiating subject in that conversation for a single unambiguous, still-pending request for the displayed account. Consume the reply once before provisioning. CANCEL closes the pending setup. A stale, duplicate, ambiguous or wrong-sender reply authorizes no new operation. Activate the binding only after the dedicated list is confirmed. Persist the Google account and list identifiers with the subject binding and a reference to the protected credential for ongoing sync. Declined consent or a mismatched subject leaves the assignment in Spine and the connection inactive. Apply the existing provisioning recovery rules to an uncertain list creation.

## Copy identity and ownership

Identify a copy by ledger instance, group, item, representation, destination binding, and stable occurrence identity for an individual occurrence. A native series uses the series identity. A moved exception keeps its original occurrence identity. The destination binding identifies the account and container and, for personal Tasks, the assignee subject. Renames, token refresh, rescheduling and ordinary edits preserve identity. Replacing an account or container requires a new binding.

Keep the provider reference separate from the logical key. Retain the last confirmed source version and a desired revision that also changes when assignment, occurrence or export facts affect the request. Scope all lookups to the binding. Matching titles, dates or assignee names cannot establish ownership. Project only the fields allowed for that destination. In particular, construct a calendar entry from Spine's shared-field selection even when a personal task already exists.

For a timed event with a start alone, derive the Google end as the start plus 15 minutes and mark the entry Free. Use this interval only when rendering the Google copy. For example, “Doors open at 6:00” appears from 6:00 to 6:15, while the Spine event retains only its 6:00 start. For first sync and catch-up, compare the actual start instant with the selection time. At 6:00 the unpublished event qualifies. At 6:05 skip its creation, including a queued catch-up create that has yet to start. A copy already published at 6:00 stays in place. If an end or duration is later supplied in Spine, update the mapped entry using the actual interval.

### Google fields and create recovery

**Calendar events.** Before inserting an event, generate a Google-compatible opaque event ID and persist it against the logical copy and calendar binding. Supply that ID on insert. After a lost reply, look up the saved ID in the bound calendar. A verified match confirms the create. Any retry uses the same ID. Store the export-approved Spine item type, such as `pickup`, in `extendedProperties.private` on the event copy. The type classifies the entry. Only the scoped event identity can identify this particular pickup. [Google event creation](https://developers.google.com/workspace/calendar/api/guides/create-events) and [event fields](https://developers.google.com/workspace/calendar/api/v3/reference/events).

**Native Google Tasks.** Keep the item type and logical copy identity in Spine. Leave task notes free of projection metadata. After a successful insert, persist the returned task ID with the account and list binding. If the create may have succeeded but Spine has no durable ID, persist an unresolved-create flag for that logical copy. The first release exposes the flag for inspection and disables automatic, assignee-requested and operator-requested retries of that create. Before any insert, check for an unresolved create for the same Spine task and assignee’s bound Google account and list across all assignments of that task. Restart, reconnect, source edits and reassignment away and back preserve this flag. Other copies continue syncing. A matching title, due date, or task type never authorizes adoption or another insert. [Google Task fields](https://developers.google.com/workspace/tasks/reference/rest/v1/tasks).

## Choosing a recurring event representation

Apply one decision to every frequency in the [Spine recurrence contract](recurrence.md). Use a native Google series only for a rule combination the adapter has verified preserves Spine’s occurrence dates and times, interval and selectors, local or UTC time basis, end condition, and any moves, cancellations or series splits. Preserve the visible cancellation policy for individual occurrences. Qualification covers the full rule, including behavior beyond the current publication window. A few matching dates within that window are insufficient evidence. For an unverified combination, publish individual Spine occurrences over the rolling 90-day window. Complex selectors can qualify under the same criteria.

Acceptance examples include every three days, alternate Tuesdays across a daylight-saving change with one moved class, monthly on the 31st across February, and yearly on February 29 across a non-leap year. Check expected occurrences against Spine expansion. For monthly on the 31st, if the available mapping shifts a missing date to the end of the month, use individual occurrences and omit February. Qualify a last-day-of-month rule separately.

### Switching recurrence representation on the same calendar

For both native-to-individual and individual-to-native transitions, use the effective boundary of the Spine schedule change. For a moved exception, partition by its effective scheduled start in Spine. A start before the boundary stays in history. A start at or after the boundary belongs to the portion being reconciled. Use the original Spine occurrence identity to find its mapping throughout. First retire the entire obsolete portion on the active calendar. For a native series, shorten or retire its future portion, including affected exceptions. For individual entries, retire the mapped obsolete copies. Preserve earlier occurrences and manually added entries. Confirm all required retirements before the first replacement write. If cleanup is partial or its outcome is uncertain, retain progress, inspect or retry the outstanding cleanup under the existing recovery rules, and hold publication for this transition.

After cleanup, publish from the current Spine revision. Individual entries use the rolling 90-day window. Record each confirmed replacement so a restart resumes pending work without duplicating successes or restoring obsolete times. Recheck the source revision before further mutations if another edit arrives.

After confirmed cleanup, allow each replacement to become visible as its write takes effect. Mark the switch complete only once all replacements required for the current revision and the switch’s publication window are confirmed, including applicable exceptions. An outstanding, failed or uncertain replacement keeps the switch in progress. Later rolling-window extensions follow normal publication. [Google Calendar batch semantics](https://developers.google.com/workspace/calendar/api/guides/batch)

Acceptance case: Tuesday class changes to Thursday from next week and switches representation. Last week’s class stays in history. If cleanup of next week’s obsolete Tuesday entry is unconfirmed, Thursday publication waits. If cleanup succeeds and the first Thursday write fails, the calendar may show a gap until publication recovers. If the first Thursday succeeds and the second write times out, the first stays visible and the switch stays in progress. Reconcile the second write and resume pending work. Mark complete only after confirming the full replacement set. Apply the same ordering when individual entries become a native series.

Acceptance case: With a Wednesday cutover, a Tuesday class moved to Thursday participates in cleanup and replacement under its original Tuesday occurrence ID. A Thursday class moved to Tuesday remains in history under its original Thursday occurrence ID. Apply both cases in either representation switch, including when retiring a native series could otherwise drop the historical exception.

### Resuming the rolling window after downtime

For each window pass, capture the group calendar’s local date D once. Upcoming starts qualify when their date in that timezone is earlier than D + 90 calendar days. For example, with D = January 1, 2027, March 31 falls inside the window and April 1 enters on January 2.

For individually published occurrences, rebuild coverage from the current schedule at recovery time. Include occurrences already underway and upcoming occurrences in the current window. Skip missed occurrences whose end is at or before recovery. Advancing the window leaves previously published history intact. Apply the same eligibility check before dispatching queued catch-up creates, so an old queue entry cannot backfill a finished event. Use the existing occurrence mapping when a qualifying occurrence already has a copy.

Acceptance case: The worker resumes Wednesday at 10:30. A previously published Monday class stays untouched. An unpublished class that ended Wednesday at 10:30 is skipped. An unpublished class running from 10:00 to 11:00 appears at its original times, and Thursday’s class appears once even if recovery resumes a second time.

Acceptance case: On Monday an open task due Sunday is newly assigned to Sam while the group and personal list are syncing normally. Google receives Sunday as the due date, including on an ordinary retry after a confirmed retryable refusal. If the same never-published assignment is first selected during Monday’s first sync or catch-up, skip it.

## Personal catch-up timezone

Resolve the assignee’s saved Spine timezone before starting a new personal catch-up run. If it is missing or unusable, prompt the assignee in their verified private WhatsApp conversation and hold personal catch-up until a valid timezone is saved for that subject. Reuse it across enabled groups and reconnects. A resumed run keeps the local cutoff date already captured for that run.

Acceptance case: Sam has no saved timezone when enabling Family Loop. Personal sync waits for Sam’s reply. Sam selects America/Los_Angeles while it is Monday there and Tuesday in Family Loop. A Monday task qualifies when sync starts. Enabling Volunteer later reuses Sam’s timezone without another prompt.

## Initial scan and incremental changes

Capture a durable ledger change position before scanning the selected group and fix the initial selection instant. Use the [first-sync selection rules](google-calendar-projection.md#first-sync). Persist the applicable local date for catch-up with the run so pagination and restart keep the same cutoff. Revalidate each write against current source facts.

After the scan, consume every relevant change since the saved position, including edits to items already scanned and newly eligible items. Reconcile through the same logical copy identity. Advance the change position only after the resulting work is durably recorded. A restart may revisit an item. A pickup moved during setup must settle as one calendar entry at its new time.

## Publication and recovery

1. Compare desired copies with known mappings. Exclude personal copies suppressed for the current assignment before planning creates. Ensure missing eligible copies, update changed owned fields on surviving copies, and retire copies whose assignment or representation ended. Apply cancellation and completion to existing copies as specified in the high-level design. Preserve a local task checkmark on ordinary updates. A change to an open task's due date or title must not reopen it.
2. Serialize writes per copy. At attempt start, recheck source version, desired revision, destination binding and authorization, including cleanup authority for retirement. Persist a started attempt in the canonical [side-effect ledger](ontology.md#93-side_effect_attempts) before each Google mutation. A repeated work claim cannot send a second outstanding write. Treat newer source facts as a new reconciliation pass. A late success is evidence of what was written and can leave the copy due for another update.
3. On confirmed success, record the terminal attempt and the mapping change together. Keep the logical operation identity across retries and a distinct attempt identity for each actual write. A definitive transient refusal can be retried with backoff after revalidation. A lost reply or crash after dispatch requires inspection first. Resume writes only when evidence establishes the previous outcome or the provider guarantees replay of that operation is idempotent.
4. Before a create, persist its logical operation identity and any provider ID Spine can choose in advance. Adopt a recovered object only on an exact ownership match. If an event, task, calendar, or list cannot be correlated reliably, keep the operation unresolved and expose it for inspection. For an update or removal, inspect the known object in its bound destination. Loss of access, a missing container, or an incomplete read cannot prove the object was deleted. Suspend that binding on revocation. An unreachable personal list does not block delivery to other destinations.
5. When an ordinary update or same-list reconnect confirms user deletion of a known personal Task, persist suppression for that item and assignee’s continuous assignment. Recheck suppression before any create or replay. It survives item revisions and reconnects. A later assignment back to that person ends the prior deletion suppression. Any unresolved create on the same task and list still blocks insertion. Spine-initiated retirement and inconclusive reads do not establish user deletion. Use the due-date cutoff for never-published tasks selected by first sync or catch-up. For a fresh assignment during normal sync, preserve an overdue due date and publish the otherwise eligible task. A retry of that ordinary operation after a definitive retryable refusal follows the same rule after revalidation. If the task is still never published when selected by a later reconnect catch-up, apply the catch-up cutoff. An uncertain create stays in review on reconnect. Disconnection alone never triggers removal.

During ordinary publication, a verified deletion of the mapped shared entry can require restoration. Recheck the active calendar binding, current schedule, occurrence and export permission. Restore one copy through the normal durable write and recovery path. A failed read or lost calendar access leaves the outcome unresolved. Retirement work on a replaced calendar cannot trigger restoration there.

Acceptance case: Someone deletes Friday’s shared pickup in Google. A later Spine edit moves the pickup from 3:15 to 4:00. Publishing that edit confirms the deletion and leaves one shared pickup at 4:00, including after a retry. If Spine has cleared the pickup time before publication, follow the personal-task handoff instead.

Acceptance case: Sam deletes a mapped Friday task while connected. Moving it to Saturday in Spine leaves Sam’s Google copy absent, including after reconnect. A continuing co-assignee receives the Saturday update. If Sam is removed and later assigned the task anew, Sam can receive a new eligible copy.

## Acceptance case: Sam's pickup acquires a time

Sam has an open undated pickup in a connected personal Tasks list. Spine sets a 3:15 deadline on the same item. Both connections are active.

| Step | Observable result |
|---|---|
| Publish the new representation | Ensure one Free entry on the group calendar from 3:15 to 3:30, with Sam in the title and Google event reminders disabled. Keep the personal copy until calendar creation is confirmed. |
| Calendar create reply is lost | Read the saved event ID on the group calendar. On a verified match, record success and proceed to personal cleanup. Keep the personal task while calendar delivery is unresolved. |
| Calendar succeeds, personal removal fails | Record the calendar reference and success. Keep the old personal reference and show cleanup outstanding. Both copies may briefly be visible. |
| Worker resumes with the same desired state | Retry only removal of the identified personal copy after a definitive retryable refusal. If the removal reply was lost, inspect first. Verified absence satisfies cleanup. |
| Handoff completes | The current calendar copy is confirmed and the former personal copy is confirmed absent. Retain evidence of both outcomes. If access to Sam's list was revoked, report outstanding cleanup until it can be verified. |

If Spine clears the time while calendar creation is in flight, recompute the desired copies, preserve any eligible personal copy, and reconcile the outstanding calendar attempt by its saved ID. A late calendar success triggers retirement under the current schedule.

**Reverse handoff after calendar delivery.** Sam’s pickup is already on the group calendar when Spine clears its time. Immediately queue removal of the shared entry. Its removal can proceed even if Sam has no connected personal list or Google loses the personal Task create reply. Track both operations independently. For a lost Task create reply, flag that personal copy for review. If calendar removal fails, retain its reference and track cleanup until absence is confirmed. The assignment stays in Spine throughout.

### Cleanup after reassignment

At retirement, verify that the subject is still a former assignee, their personal connection is active with removal permission, the source group remains enabled for that list, and Spine’s confirmed publication record identifies the exact task ID in that Google account and list. Together these authorize removal without another approval. A similar title or date cannot establish ownership. Disconnect or revocation leaves cleanup pending. On reconnect to the same account and list, revalidate before acting. Verified absence satisfies cleanup. If the task is assigned back to the subject, reconcile the current assignment and discard the obsolete removal.

Acceptance case: Sam disconnects before “Pack lunch” moves to Alex. Alex’s connected list receives its copy while Sam’s cleanup waits. When Sam reconnects, remove the mapped copy if Alex still holds the assignment and Sam does not. A manually added task with the same title stays in Sam’s list.

## Status requests in a private WhatsApp conversation

Resolve the verified DM sender to their active Spine subject. For a personal query select that subject’s list. For a group query resolve the requested group and require current owner or admin authority. If more than one group could match, ask the caller to choose among authorized destinations. Return a bounded summary from the selected destination’s stored state, including pending work and unresolved failures when both apply. Device reachability, previous chat history and an invitation confer no status-read authority.

Acceptance case: Sam opens an empty DM and learns that their own list is paused. A Family Loop admin can inspect the shared calendar’s unfinished handoff, but a request from that admin for Sam’s list status discloses no personal status. An ordinary member asking for shared-calendar status is denied. A request made in the group chat receives no status details.

Acceptance case: Google may have accepted Sam’s “Pack lunch” task without returning its ID. Spine assigns it to Alex, then back to Sam. Alex’s connected list syncs independently. Sam sees the current assignment in Spine and the unresolved copy in private sync status. The attempt count for inserting that task in Sam’s original list stays at one.

## Implementation boundary

The current [projection record](ontology.md#101-external_projections) requires an external reference. Setup and first-create intent need a durable identity before that reference exists. Before runtime delivery, specify their valid attempt origin, operation-to-attempt linkage, concurrency guard, durable assignment-scoped suppression and representation of unresolved outcomes in a compatible storage change. Keep the canonical attempt ledger as the sole record of external writes. Readback must distinguish a pending handoff, a confirmed copy, unresolved delivery, and blocked cleanup per destination.

Acceptance case: Google may have accepted Sam’s “Pack lunch” insert before the reply was lost. After a worker restart and same-list reconnect, the copy is still flagged, the create-attempt count is unchanged, and there is no retry action. Another eligible task on Sam’s list publishes normally.

Contract tests should exercise both handoff directions, including shared retirement while personal creation is unresolved, a lost native Task create reply that flags only that copy for review and leaves its notes clean, two workers claiming the same copy, a source change during dispatch, a local checkmark surviving an update, and reconnect with a deleted task. The draft does not publish a wire protocol.
