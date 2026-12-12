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
