# Subject timezones: trusted-local operation

Use this when someone explicitly asks for “09:00 Lynn's time” or asks to see
an existing appointment in her local time. Check `system info` for schema 24
and the [declared contracts](../specs/subject-timezone-contracts.md). No
installed preference silently changes a request. Explicit zones, UTC requests
and ordinary reads keep their existing behavior.

## Schedule or display

Use `spine-command --db <ledger> --input - <resource> <verb>` with one JSON
request on stdin. The [wire examples](../tests/fixtures/subject_timezones/wire.json)
show the individual bodies, not a script to run against an operator ledger.

1. Prepare an ordinary dated v4 create with an explicit actor and command ID.
   Select `spine.schedule-create.v6` instead and replace `scheduled_time` with
   the subject-local basis below. The time subject does not become an owner,
   attendee, assignee or recipient. Get those facts independently.
2. To confirm the instant, call `subject_timezone resolve` with
   `{"contract_version":"spine.subject-timezones.v1","proposed_create":<full create>}`.
   Explain the returned `resolved` wall time, zone and UTC instant. Echo the
   opaque `preview_guard` at the top level of the unchanged create when relying
   on that answer. On `stale_preview`, resolve and confirm again; do not strip the guard.
3. Call `schedule create` with the full request. Direct creation without a
   preview is allowed. A `--dry-run` tests the real transaction but saves
   nothing, issues no guard and reserves no time or permissions. A subsequent
   unguarded create resolves afresh. After an uncertain commit retry with the
   same command ID and intent. A permitted replay returns the original schedule.
4. For display only, call `subject_timezone display` for the item and one
   current anchor: event start, event end or task due. If `display` is null,
   report only the authorized canonical time. Never guess itinerary details.

```json
{
  "time_basis": "subject_local",
  "subject_id": "subject_lynn",
  "expression": {"kind": "date", "local_date": "2027-01-08", "local_time": "09:00:00"},
  "timezone_database_version": {"kind": "system_current"}
}
```

For today/tomorrow supply a reference instant. If the reference zone is
unknown (`date_required`), ask for a definite date and keep the requested
wall time. For `time_unresolved`, ask for an explicit zone, instant or different
time. Don't relabel an unsupported tzdb release. Recurrences use the accepted
seed zone. Later preference changes never move scheduled items or reminders.

## Manage preferences and grant use

Use `subject_timezone show` as the person or a trusted operator for a bounded
UTC window (at most 366 days, 1–100 rows per page). Restart on `stale_cursor`.
Use `subject_timezone update` with that subject's expected revision and one
change: set/clear home, or add/correct/withdraw a travel period. Revision
zero means no previous mutation. Use named zones and non-overlapping
start-inclusive, end-exclusive intervals. On conflict, reread before retrying.

Only an operator can provision `subject_timezone.use` with local
`web_access plan` then `web_access apply`, both
`spine.trusted-web-provisioning.v4`. Name the grantee subject and exact
`subject_timezone_preferences` subject resource. Its owner revision is
always `"1"`, independent of the preference revision. Review the plan before
applying it; revoke by grant ID and revision. This grants neither management
nor access to the person's calendar. Shared groups alone grant nothing.
No grant administration over WhatsApp, HTTP registration or chat admission.

## Anchor travel pilot

**Only for an explicitly configured private schema-28 pilot.** No slash
command. If this path isn't available, leave the change to a trusted local
operator. Never use operator credentials, the general update command or
direct SQL for chat. [Trust limits and contract](../specs/trusted-agent-travel-cli.md).

**User:** “Lynn will be in Toronto January 10 through 17, 2035. Update her timezone.”

1. Use the preassigned opaque room and sender handles and the stable
   opaque reference and original timestamp for this message. Do not
   make up a sender or time. Clarify the exact name, zone and inclusive
   dates if needed. Send one JSON object on stdin to
   `spine-command --db <absolute-pilot-ledger> --openclaw-whatsapp --input - subject_timezone travel propose`.
   Synthetic example:

   ```json
   {
     "contract_version": "spine.travel-cli.v1",
     "conversation_ref": "ref_testroom",
     "sender_ref": "ref_sender_b",
     "message_ref": "ref_request",
     "occurred_at_utc": "2035-01-03T10:00:00Z",
     "person": "Lynn",
     "timezone": "America/Toronto",
     "start_date": "2035-01-10",
     "end_date_inclusive": "2035-01-17"
   }
   ```

2. Share only the authorized `reply` in the originating chat. For
   `summary`: “Lynn: Toronto time from January 10 at midnight until
   January 18 at midnight, 2035, Toronto time. Existing events and reminders
   won't move. Approve or decline?” Keep the original JSON and token
   private. If the summary didn't reach the right conversation or you
   can't tie a reply to it, stop. A changed request needs a new summary.
3. Only for a clear, explicit reply by the original sender, call the
   same CLI with `subject_timezone travel decide`. Use the same version,
   sender and room, the **new** reply's message reference and timestamp,
   plus `original` (the unchanged proposal input object), `confirmation_token`,
   `summary_handed_off_at_utc` (actual summary handoff, not CLI issuance)
   and `decision` (`approve` or `decline`). Never include private fields
   in chat or logs. A date, quote, forwarded approval or ambiguous “yes”
   isn't approval. Don't select the most recent summary by default.
4. Report the returned outcome and receipt label, not a guessed success.
   If a reply was lost, retry the **identical** approval only within
   the original 15 minutes. Otherwise verify privately, not by resubmitting
   a new trip. To withdraw, replace the three range fields in step 1 with
   `"instruction":{"kind":"withdraw_period","selector":"T-…"}` using the
   actual receipt. To correct, supply `correct_period` with that selector
   and a complete replacement [period](../contracts/schemas/trusted-agent-travel-periods/request.v1.schema.json).
   Both need fresh approval. Home timezone stays unchanged.

### Pilot operator setup

Use **only** a disposable, already qualified private ledger and one
trusted launcher. This does not upgrade the public release. The named
agent needs the operator-provisioned group travel grant, not operator
or self access. Disable other chat owners. Set `SPINE_TRAVEL_CLI_CONFIG`
outside the chat to a separate private file (same file rules below):

- `contract_version`: `spine.travel-cli-config.v1`; `binding`, `audience_ref`
  and `mappings` (a list of distinct sender-to-requester mappings) per
  [travel admission](../contracts/schemas/trusted-agent-travel-periods/request.v1.schema.json).
  Use subject-only mappings for the approved audience. The CLI prefixes
  the configured binding ID with `cli:` in evidence.
- `started_at_utc`: last excluded UTC second after cutting off old traffic.
  `secret_hex`: independent 32 random bytes as lowercase hex. `state_path`:
  a new absolute file in a private local volatile directory (owner-only
  0700, POSIX locks, no backups). Never share this file across sessions.
- Once, before opening the route, call
  `spine.commands.travel_cli_session.initialize_session(config_path)`
  as the trusted operator under the launcher UID. It creates the 0600
  file exclusively. See the [synthetic setup](../tests/test_travel_cli.py).
  Stop admission and drain invocations **before** disable, rotation or
  reconfiguration. Removing a file does not cancel a running write.
  Retire the old session; never restore its markers. Verify any uncertain
  result privately before opening a fresh session with a new key and cutoff.

## Host configuration (operator only)

Supply the following files from an isolated trusted launcher. Use absolute
paths, private directories, regular files owned by root or the invoking user,
mode 0400 or 0600, no symlink at the file, UTF-8 JSON ≤8192 bytes and no
duplicate fields. Use the full actual ledger ID, not an abbreviation.
Never put the files' contents in command arguments, chat, logs or source control.
This is a trusted host binding, not authentication of someone who controls
their shell, configuration or database.

- `SPINE_SUBJECT_TIMEZONE_ACCESS_CONFIG` points to a file like the example
  below. `self` is for managing one's own preferences. Use `trusted_operator`
  only for a trusted local operator, including for v4 provisioning.
  For permissioned scheduling or display use `selected_account` with the
  existing linked `account_id` and a `create_owner` object, for example
  `{"owner_kind":"subject","owner_subject_id":"subject_lynn"}` or
  `{"owner_kind":"subject_group","owner_group_id":"crew"}`. Install the web
  dependencies for the protected scheduling checks; no web server is required.
- `SPINE_SUBJECT_TIMEZONE_KEY_CONFIG` points to a separate private file for
  show cursors, resolve and fresh guarded creates. Generate 32–64 random bytes
  on the host using a cryptographic generator and store as lowercase hex.
  Use 1–64 letters, digits, underscores or hyphens for the key ID and generation.
  Rotate by atomically replacing the file with a new secret and generation.
  Previous guards and cursors stop working; re-preview or restart listing.
  No item, preference or committed receipt needs rewriting.

Access file (substitute real identifiers):

```json
{"contract_version":"spine.subject-timezone-access.v1","ledger_instance_id":"<full ledger ID>","actor_subject_id":"subject_lynn","mode":"self"}
```

Key file (template only):

```json
{"contract_version":"spine.subject-timezone-keys.v1","ledger_instance_id":"<full ledger ID>","key_id":"local","key_generation":"1","secret_hex":"<fresh private hex>"}
```
