# Group schedule projection to Google Calendar and Tasks

Status: Draft high-level design. Product decisions through December 6, 2026. Runtime and machine contracts remain unimplemented.

## Purpose and authority

A family can see its shared schedule in a familiar calendar. Each connected person can also see their assigned date-only and undated tasks in Google Tasks. Spine owns the schedule, assignments, task lifecycle and reminder policy. Publication flows from Spine to Google. A Google edit affects the Google copy. Drift reporting and accepting Google edits as Spine commands are possible later releases.

Select activities by their canonical Spine group, independent of authoring channel. For example, a class and its pickup can both belong to Family Loop even if different people participate or hold responsibility. Google Calendar sharing controls who can see the published entries. Group membership alone grants no Google access. The export path must check the authority to publish that group's selected fields to the configured destination.

An authorized shared-calendar binding covers every eligible item in its canonical group regardless of who created it. Publish only fields approved for that representation and permitted by the item’s current restrictions. Omit restricted fields. If the item prohibits shared-calendar export, withhold the entire entry. Apply these rules on initial publication, updates and restoration.

## Setup and representations

The current owner or an admin of the selected Spine group may connect or replace its shared calendar. Both operations require a Google grant for the destination account. Spine creates a dedicated secondary calendar and retains the returned calendar identifier across renames and reconnects. Personal setup is self-service. An admin may invite the assignee from the group chat. Spine persists a pending invitation for the group and subject. Kinflow acknowledges it in the group and directs the assignee to start a private chat. Only the assignee can activate the personal connection, using verified WhatsApp as the first-release Spine sign-in path and their own Google consent. When the assignee asks for invitations in their private chat, Spine resolves the verified sender’s active identity binding, looks up that subject’s pending invitations, and lets the assignee accept the intended group’s invite there. The lookup works with an empty DM history. After Google consent, the assignee types CONFIRM in the original private WhatsApp chat to approve the displayed Google account, or CANCEL to stop setup. Provision the personal list only after confirmation. Spine remembers one personal Tasks list per subject across groups. Only the subject may enable publication from each eligible group. All personal publication rules below apply within that selection. Enabling another group reuses the existing list and applies first-sync eligibility to that group’s assignments. The operator manages calendar sharing in Google. A missing personal connection leaves the assignment in Spine without a Google Tasks destination.

| Source | Destination and representation |
|---|---|
| Scheduled event | Group calendar entry with title, time and location when known. For a timed event with no end or duration, display 15 minutes starting at the known start and mark the entry Free. Spine retains the start alone. Default export omits private notes, booking references and passenger details. |
| Timed task, including a generated pickup | Group calendar entry marked Free. Include the Spine assignees' display names in the title even when they have no Google connection. A deadline without duration gets a 15-minute display interval starting at the deadline. The duration exists only in Google. |
| Date-only task | Native Google Task dated for that day in each connected assignee's list. A Google checkmark applies only to its own copy. |
| Undated task | Native Google Task without a date in each connected assignee's list. |
| Recurring event | Apply the same equivalence test to daily, weekly, monthly and yearly rules, including multi-interval and weekday or month-day selectors. Publish a native Google series with exceptions when the full pattern passes. Otherwise publish individual Spine occurrences over a rolling 90-day horizon and extend it as time advances. |

Disable Google event reminders on each published event, including updates. Google Tasks uses its own notification settings. A Spine participant or assignee is never automatically added as a Google invitee.

### Google consent callback

For initial linking and reauthorization, both Calendar and Tasks use a Tailscale-only HTTPS callback hosted on `cortext1`. The person completing consent needs tailnet access to that endpoint on the device running the browser. People who only view the shared calendar in Google can do so without Tailscale. Spine performs ongoing sync through outbound Google API calls. A public callback relay on Cloudflare is deferred.

### First shared-calendar setup

Allow one initial setup per ledger and group. The first authorized request that claims setup determines the Google account. Other authorized admins see the existing pending, unresolved, or active status, including when they select another account. An active binding can be changed through **Replace calendar**.

When Google definitively confirms that an initial setup attempt created no calendar, mark that attempt failed and release its group slot. The current group owner or any current admin may explicitly start a new setup using the same or a different authorized Google account. An uncertain outcome stays flagged and retains the slot across restarts.

### Uncertain destination setup

If Google may have created the requested calendar or Tasks list and its exact identity is unconfirmed, persist an incomplete setup for that destination. Reopening setup, reconnecting, or restarting Spine returns the outstanding status. The first release disables automatic and operator- or user-requested retries of that create. Activate the binding and begin publication only after verifying the exact destination in the intended account. Existing active bindings continue independently.

### Unavailable shared calendar

Pause publication to the active group calendar if the destination disappears or becomes inaccessible. Keep its binding and show the unavailable status to the group owner and admins. Resume against current Spine facts once the same bound calendar is accessible with write authority again. A different destination requires explicit replacement by the current group owner or an admin. Other destinations continue syncing independently.

### Replacing the shared calendar

The first authorized replacement request to claim the group wins. Other authorized callers see that replacement’s status even if they select a different Google account. Continue ordinary sync to the original binding while provisioning. Switch only when the replacement is ready and the active binding is still the exact revision the winner requested to replace. If it has changed, keep the current binding and report the stale replacement.

Publish to the replacement calendar first. For each upcoming entry, confirmation of its current replacement authorizes cleanup of the corresponding Spine-owned copy on the old calendar. An unconfirmed entry stays on the old calendar. Preserve past entries, including past occurrences of a continuing series, and all manually added entries. If access to the old calendar is unavailable, report outstanding cleanup to the operator.

### Changing recurrence representation on the same calendar

For a switch in either direction, first retire the old representation from the effective change onward. Compare each occurrence’s effective start in Spine after applying its move with the cutover. Preserve occurrences before the boundary as history and reconcile those at or after it. Keep the original Spine occurrence ID throughout. Confirm cleanup of the affected Spine-owned series portion or individual entries before publishing replacements. A temporary gap is acceptable. After confirmed cleanup, show each replacement as it is published. Keep the switch in progress until every replacement required for that switch has been confirmed. When transferring an unchanged schedule to a different calendar, follow the shared-calendar replacement rule above.

### Unavailable personal Tasks list

Pause all writes to the assignee’s unavailable list and preserve their group selections. If the same bound account and list become writable again, apply same-list reconnect catch-up for the groups currently enabled. Other personal lists and shared calendars continue syncing. Only the verified assignee can choose **Replace list** to provision a new destination. Apply the personal replacement rules below, including first sync after the new list is confirmed.

On transition to confirmed unavailability, send the assignee one private WhatsApp alert explaining that personal Tasks sync is paused and will catch up when the list returns. Keep inconclusive or transient failures out of this trigger. The outage is shared by all groups using that personal list. Repeated checks and worker restarts must preserve its notification state. When access returns, run catch-up for the currently enabled groups. Once catch-up completes successfully, send one private recovery message to the assignee if delivery of that outage’s pause alert was confirmed. A failed, unsent or unconfirmed pause alert does not qualify. A later confirmed loss starts a separate outage.

### Replacing a personal Google account

Only the assignee can request replacement. After Google consent, the private WhatsApp confirmation identifies the current and proposed accounts, lists the enabled groups, and explains that old copies stay in place and stop updating. Keep the current binding active until the assignee confirms and the replacement list is ready. Switch the active binding once, retain the subject’s group selections, and apply first-sync eligibility on the new destination. Stop issuing writes to the former list, including cleanup of its existing copies.

## First sync

When the group calendar first connects, select ongoing and future scheduled events, including eligible occurrences of a series that began earlier. Skip already ended and canceled events. For first sync and catch-up, a start-only event or individual occurrence is eligible at its start instant. Once that instant has passed, skip an unpublished entry even if its 15-minute Google display interval would still be underway. This cutoff leaves already-published entries alone. Include open timed tasks due on or after the group calendar’s local date at sync start, including a pickup due earlier that day. Skip previously completed or canceled tasks and historical backfill. Later lifecycle changes to published copies follow the rules below.

For a personal Tasks list, determine “today” from the timezone saved for that subject in Spine. If a new initial or catch-up run has no usable saved timezone, wait for the assignee to provide one in their verified private WhatsApp chat. Save it once for that subject across groups. Compute the local date when the run starts. Keep that date fixed for every page and for retries of the same run. Open undated tasks qualify regardless of the cutoff.

## Publication and recovery

For individual occurrences, count today in the group calendar’s timezone as day 1. Include upcoming starts through day 90 and ongoing occurrences at their original times. The window advances one date at local midnight, including across daylight-saving changes. Native series follow their own recurrence and end conditions.

When the worker resumes after a gap in rolling-window publication, evaluate occurrences against the recovery time. Skip unpublished occurrences that have already ended. Include an occurrence still underway even if it started during the gap, then cover upcoming occurrences in the current 90-day window. Leave previously published history alone when advancing the window.

1. A Spine service selects changed items and due horizon extensions in bounded pages. Tickerd supplies worker cadence. Aim to publish ordinary changes within a few minutes. Idle cycles can inspect local state without querying Google.
2. Derive the desired fields from current Spine facts. Identify each copy by its source ledger, group, item, destination and, where applicable, occurrence. Keep this identity stable through ordinary edits. Track source version and recurrence revision separately from identity. Recheck lifecycle, assignment, destination and export permission before writing.
3. Use the existing projection records and durable side-effect attempt boundary. Before a Google mutation, persist the intended operation. On success, record the returned identifier, applied source facts and outcome. Recovery must distinguish a recorded intent from a confirmed Google write. An accepted create with a lost response must be reconciled before another create, including during calendar and list setup. Where the provider cannot establish the outcome, surface the unresolved operation instead of blindly retrying.
4. Track each destination independently. On reassignment, the former assignee’s active personal connection authorizes removal of the exact Google Task Spine created in the bound account and list. Use the recorded Google task ID. Disconnect or revocation defers cleanup until reconnection to that account and list, when Spine checks the current assignment again. Retain continuing assignees’ copies and publish independently to newly assigned people who have connected. Partial success can be resumed per destination. Pace bulk work and back off under throttling.

## Lifecycle

Disabling one group on a personal list leaves that group’s existing Google Tasks in place for the assignee to keep or delete. While disabled, Spine starts no creates, updates or removals for that group on that list, including previously queued work. The list connection stays active for other enabled groups. Opt-out changes only this person’s publication preference. When the assignee turns the group back on, apply the same-list reconnect rules below to that group alone. Use the assignee’s local date at the start of catch-up for newly eligible, never-published tasks.

On the next publish of an item to the active shared calendar, restore its Spine-owned entry if its absence is confirmed and Spine still schedules it there. Use the current schedule and exported fields. A Google deletion alone does not trigger a scan or change the Spine item.

On cancellation, retain the projected entry and prefix its title with “Canceled — ” once. Calendar entries remain at the scheduled time and become Free. For a single canceled occurrence preserve a visible exception for that occurrence. Personal Tasks retain their checkbox and date, if any. On completion, mark all connected personal copies complete. A timed task stays Free at its time with “Done — ” prefixed once. Ordinary updates to open tasks preserve Google-local checkmarks.

When a task gains a time, keep its existing personal copy until calendar creation is confirmed. When a task loses its time, promptly retire the obsolete shared calendar entry. Personal delivery proceeds independently, including when a connected list is unavailable or a Task create needs review. Reconcile each destination against the current Spine assignment and schedule.

During normal sync for an enabled group and active personal list, publish a newly assigned open date-only task even if its due date has passed. Use the date recorded in Spine.

At first personal connection, publish open assigned tasks with no date or a date of today or later. A published task can remain visible after it becomes overdue. Disconnect or Google revocation stops updates and leaves existing copies in place. On reconnect to the same account and list, reconcile surviving known copies against current facts, including reassignment. During ordinary updates and reconnect, honor confirmed user deletion of a mapped personal Task for the duration of that assignee’s continuous assignment. Edits to the item do not recreate the personal copy. Spine retains the assignment and other assignees’ copies continue syncing. Reassignment back to the same person starts a new assignment, with ordinary publication eligibility unless an earlier create for that task on that same personal list is still unresolved. In that case, keep the flag visible to the assignee and withhold a second insert. An incomplete read cannot establish deletion. During first sync and catch-up, apply the cutoff to currently assigned tasks never published to that assignee. A definitive first-create refusal counts as never published. A personal Task create with an unknown outcome and no confirmed ID stays visibly flagged across restart and reconnect. First-release policy disables both automatic and user- or operator-requested retries for that copy. Other copies continue syncing.

The [projection adapter contract](google-calendar-projection-adapter.md) defines copy identity, operation outcomes, and recovery across personal and shared destinations.

## Private sync status

A verified WhatsApp DM is the first-release on-demand status surface. A subject may read the status of their own personal Tasks list. A current group owner or admin may read the status of that group’s shared calendar. Reply in the requesting private conversation. Resolve identity, destination and current authority on every request. Read persisted sync state even when the DM has no prior history. Show whether the destination is current, catching up, paused or has work needing attention, including outstanding cleanup or unresolved writes. Reading status has no effect on publication.

## Implementation details to settle before delivery

- Specify how eligible source rows and their current export restrictions are read, along with credential custody, and account-to-subject binding. Minimize Google permissions separately for Calendar and Tasks.
- Specify copy identity, retry evidence and recovery for each provider operation, particularly ambiguous Tasks inserts and setup requests. The current projection record tracks item version. Design any additional destination, occurrence, cursor, revision or tombstone storage it needs and its migration.
- Qualify specific rule and exception combinations against the common equivalence criteria in the adapter contract.
- Specify bounded readback of pending, current, stale and failed projections.

## Acceptance examples

- At first group sync, a class already in progress and an upcoming pickup appear. Yesterday’s class and a previously completed pickup are skipped. If the upcoming pickup moves from 3:15 to 4:00 during setup, catch-up leaves one entry at 4:00.
- At personal sync start it is Monday for Sam and Tuesday for the group. Sam’s open Monday task qualifies even if its page is processed after Sam’s midnight. A never-published Sunday task is skipped.
- Moving one class updates the correct calendar occurrence and its independently tracked pickup. Other occurrences retain their times. Advancing the clock extends fallback coverage without editing the series.
- Two connected assignees each receive one task. Checking a Google copy leaves Spine and the other copy unchanged. Completing in Spine updates both surviving copies. A reassignment interrupted between writes converges without duplicate tasks.
- Disconnect leaves copies alone. Reconnect preserves a confirmed local deletion, reflects a changed date on a surviving copy, and skips never-published overdue work.
- Retrying after a timeout, calendar rename or quota delay preserves destination identity. Lost create responses and revoked credentials leave observable, recoverable state. Superseded or unauthorized work cannot start a stale write.

The [product decision record](../docs/design-notes/google-calendar-projection.md), [Spine adapter boundary](architecture.md), [projection and attempt model](ontology.md), and [people and responsibility model](people-and-responsibility.md) supply the design context.
