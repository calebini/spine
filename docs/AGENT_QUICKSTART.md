# Spine Agent Quickstart

Status: trusted-local cold-start path; check the installed schema and contracts with `system.info`
Audience: an agent with repository access and no prior Spine context

**“Remind me until I mark the task complete”**: on schema 23, use the
[task-completion reminder workflow](AGENT_OPERATOR_GUIDE.md#repeat-until-a-task-is-complete).
Keep one task and let its reminders repeat. The cutoff is optional; do not
ask for an artificial deadline. For an undated task, creation saves the policy
and the rolling worker queues the reminders. Verify with `schedule.show` v3;
queueing is not delivery.

Runtime 0.12.0 adds [recurring-source related-task rules](RECURRING_RELATED_TASKS.md).
Use a rule for one pickup/task per recurring source occurrence; keep
`schedule.related_task.create` for a single selected occurrence. Rules require
explicit worker actor/cursor configuration for unattended generation. Upgrade
through the migration tool; ordinary commands never migrate a ledger.

For event attendance and task responsibility, use [People commands](PEOPLE_COMMANDS.md)
(runtime 0.11.0/schema 19). Discover exact IDs in an explicit scope; participants,
assignees, access owners and reminder recipients are separate. Existing scheduling
requests remain valid; scheduling v4 adds atomic people authoring without new DDL.

Combined release 0.11.1 also includes [timezone compatibility](TZDB_COMPATIBILITY_OPERATIONS.md).
Retain the existing trusted `SPINE_TIMEZONE_BASELINES` catalog configuration when
upgrading; it is independent of the new people cursor configuration.

For historical facet-schema pins, runtime 0.10.0/schema 19 provides the read-only
[exact revision lookup](FACET_COMMANDS.md#exact-revision-readback). It needs neither
a known root nor cursor configuration; existing authoring/scheduling flows remain
unchanged.

For typed archetype attributes, use the dedicated trusted-local
[facet commands](FACET_COMMANDS.md) (runtime 0.8.0/schema 17). Create the archetyped
item first, then attach values with `item.facets.update`; verify with `item.facets.show`.
Schema publication never upgrades existing items automatically. The separate
[facet API](FACET_WEB_API.md) exposes these operations with permission checks;
they are not new fields on `schedule.create`/`schedule.update`.
Schema 18 protects canonical fields of facet-referenced locations too: corrections
require a new location ID and an explicit item-version update, not an in-place edit.

Selected facet facts in reminders use the separate schema-19
[rendering setup guide](NOTIFICATION_RENDERING_GUIDE.md). Ordinary scheduling needs
no new setup. Local v3 authoring/v2 readback do not extend the current web families.

Use this document to reach a verified first success. Use `docs/AGENT_OPERATOR_GUIDE.md` afterward for migration, long-running operation, real-send controls, inspection, and troubleshooting.

## The Five Facts to Retain

1. Spine is the canonical coordination ledger; calendars, messengers, and dashboards are projections.
2. Authoring commands never send. Notification work must be materialized before a worker can process it.
3. Recurring-item cadence, notification cadence, and delivery retry are separate facts.
4. Recurrence-bound notifications require current `occurrence_provenance` before opportunity expansion.
5. Real delivery requires an explicit target, active worker mode, gateway sender, and `--allow-real-send`. This quickstart uses only the fake sender.

## Prerequisites

Bind the host-selected checkout first. No checked-in path is authoritative for a deployment:

```bash
export SPINE_CHECKOUT=/absolute/path/to/spine
export SPINE_PYTHON="$SPINE_CHECKOUT/.venv/bin/python"
export SPINE_COMMAND="$SPINE_CHECKOUT/.venv/bin/spine-command"
export SPINE_MIGRATE="$SPINE_CHECKOUT/.venv/bin/spine-ledger-migrate"
export SPINE_WORKER="$SPINE_CHECKOUT/.venv/bin/spine-worker"
```

From that Spine checkout, require:

- Python 3.12 or newer;
- `sqlite3` and `jq` on `PATH`;
- Spine installed into the checkout-local virtual environment;
- the audited Tickerd `0.2.0` distribution installed into that environment with package metadata.

Verify the checkout-local installation. Create the virtual environment first only when provisioning a new checkout:

```bash
test -d "$SPINE_CHECKOUT/src"
test -x "$SPINE_PYTHON" || python3 -m venv "$SPINE_CHECKOUT/.venv"
"$SPINE_PYTHON" --version
sqlite3 --version
jq --version
"$SPINE_PYTHON" -m pip install -e "$SPINE_CHECKOUT[test,dev]"
test -x "$SPINE_COMMAND"
test -x "$SPINE_MIGRATE"
```

Install the audited Tickerd checkout; a bare `PYTHONPATH` source injection is not
deployment proof and fails worker admission:

```bash
export TICKERD_CHECKOUT=/absolute/path/to/audited/tickerd
"$SPINE_PYTHON" -m pip install --no-deps "$TICKERD_CHECKOUT"
"$SPINE_PYTHON" -c 'from importlib.metadata import version; print(version("tickerd"))'
```

Do not continue to worker commands until that import succeeds.

## Choose the Correct Ledger Entry Path

### New disposable ledger

Create a unique directory and initialize a ledger at the installed current schema:

```bash
export SPINE_DEMO_ROOT="$(mktemp -d /tmp/spine-agent-quickstart.XXXXXX)"
export SPINE_DB="$SPINE_DEMO_ROOT/spine.sqlite"
export SPINE_STATE_DIR="$SPINE_DEMO_ROOT/worker-state"
"$SPINE_MIGRATE" --db "$SPINE_DB" --initialize-if-empty
```

### Existing current ledger

Do not initialize or migrate it. When a deliberate deep-integrity pass is appropriate, verify it without mutation:

```bash
export SPINE_DB=/absolute/path/to/ledger.sqlite
"$SPINE_MIGRATE" --db "$SPINE_DB" --verify-only
```

This explicit verification scans ledger data and may be expensive on a large database or cold disk cache. The specified bounded-runtime-preflight amendment separates ordinary command and worker admission from this deep pass, but operators MUST verify that the executing release implements that amendment before relying on bounded startup latency. Do not place `--verify-only` in an interactive scheduling loop or worker restart loop.

### Existing older ledger that requires migration

Stop its worker first. Do not run current-schema `--verify-only` as a prerequisite because an older schema is expected to fail that check. Back up, migrate once, then verify:

```bash
export SPINE_DB=/absolute/path/to/ledger.sqlite
cp "$SPINE_DB" "$SPINE_DB.pre-schema-12"
"$SPINE_MIGRATE" --db "$SPINE_DB"
"$SPINE_MIGRATE" --db "$SPINE_DB" --verify-only
```

If migration preflight rejects provisional scheduling rows, stop and inspect the reported inventory. Do not edit around it.

## Discover the Exact Local Authoring Context

Never copy a timezone-data version from documentation or another host. Read it from the executing runtime and ledger:

```bash
"$SPINE_COMMAND" --db "$SPINE_DB" --pretty system info
```

Successful output includes:

- `runtime_version`;
- equal `implemented_ledger_schema_version` and `ledger_schema_version`;
- `timezone_database_version`, which must be copied exactly into local-date and local-instant authoring;
- `implemented_contract_versions`.
- `runtime_dependencies`, containing compatible Tickerd `0.2.0`, capability
  `tickerd.runtime-capabilities.v1`, and the pinned descriptor hash.

For `schedule.create`, callers do not need to copy the concrete timezone version into the request. Use `"timezone_database_version":{"kind":"system_current"}` and Spine pins the executing runtime's concrete version before mutation. The response and later `schedule.show` return that concrete version. Replaying the same `command_id` retains the originally pinned version; omission is not a default and remains invalid. Lower-level local-time authoring continues to use the concrete value discovered here.

To capture the timezone-data version:

```bash
export SPINE_TZ_VERSION="$("$SPINE_COMMAND" --db "$SPINE_DB" system info | jq -r '.timezone_database_version')"
test -n "$SPINE_TZ_VERSION"
```

## Discover Canonical Owners Before Catalog Authoring

Use the public bounded read instead of SQLite when choosing the owner of an archetype,
notification profile, or binding:

```bash
"$SPINE_COMMAND" --db "$SPINE_DB" --input - --pretty owner_scope list <<'JSON'
{"contract_version":"spine.owner-scope-discovery.v2","limit":"100"}
JSON
```

The default page returns active system, subject, and subject-group scopes in canonical
order. A returned owner is a catalog scope only; it does not imply actor authority,
group membership, notification recipient, or delivery route. Continue with the opaque
cursor when present and restart on `stale_cursor`.

## Owned schedule example

On a disposable schema-26 ledger with the example identities and private
[owner configuration](../specs/schedule-create.md#owned-local-schedules),
use the [one-reminder request](../examples/owned-schedule.json).
The host sets `SPINE_SCHEDULE_OWNER_ACCESS_CONFIG`. Run the write only
after reviewing the preview. Require the same scope on readback.

```bash
REQUEST="$SPINE_CHECKOUT/examples/owned-schedule.json"
"$SPINE_COMMAND" --db "$SPINE_DB" --input "$REQUEST" --dry-run schedule create
```

```bash
RESULT=$("$SPINE_COMMAND" --db "$SPINE_DB" --input "$REQUEST" schedule create)
ITEM_ID=$(jq -er '.result.item_id' <<<"$RESULT")
jq -n --arg id "$ITEM_ID" '{contract_version:"spine.owned-schedule-show.v1",
  request:{contract_version:"spine.schedule-show.v1",item_id:$id}}' |
  "$SPINE_COMMAND" --db "$SPINE_DB" --input - schedule show
```

## Ten-Minute Automated First Success

The checked-in example exercises the complete safe path on a new disposable ledger:

- bootstrap one agent subject and explicit fake-only delivery target;
- author an event every three days at 08:00 local using the installed timezone-data version;
- expand four occurrences;
- author six hourly notification opportunities before every occurrence;
- regenerate recurrence provenance before opportunity expansion;
- expand 24 opportunities and materialize 24 future work rows;
- seed one immediately eligible canary;
- prove observe-only creates zero send evidence;
- process exactly one fake send in bounded active mode;
- verify one successful attempt and zero foreign-key errors.

Run it from the repository root:

```bash
PATH="$SPINE_CHECKOUT/.venv/bin:$PATH" \
"$SPINE_CHECKOUT/examples/agent-first-success.sh"
```

It creates a unique directory under `/tmp` and prints a summary like:

```json
{
  "ok": true,
  "recurrence_occurrences": 4,
  "notification_opportunities": 24,
  "materialized_notification_work": 24,
  "observe_only_fake_sends": 0,
  "active_fake_sends": 1,
  "item_id": "item_...",
  "timezone_database_version": "<installed-version>",
  "evidence_root": "/tmp/spine-agent-first-success...."
}
```

No gateway sender or external destination is used. Preserve the printed evidence directory while reviewing the generated request and response JSON.

## Stable CLI Invocation Shape

CLI options precede command words. A request may come from a file:

```bash
"$SPINE_COMMAND" --db "$SPINE_DB" --input /absolute/path/request.json --pretty event create
```

Or from stdin:

```bash
"$SPINE_COMMAND" --db "$SPINE_DB" --pretty schedule create < /absolute/path/schedule-create-request.json
```

## Preferred Atomic Scheduling Path

Use `schedule.create` for a new event or task that must receive reminders. It is one transaction and one receipt: the item, optional recurrence, all initial policies, optional occurrence provenance, and optional bounded work either commit together or all roll back. It never sends and never creates a `side_effect_attempts` row.

Start from the checked-in executable event request:

```bash
cp "$SPINE_CHECKOUT/tests/fixtures/schedule_create/contracts/request_event_repeat_window_materialized.json" \
  "$SPINE_DEMO_ROOT/schedule-create-request.json"
```

Before invocation, replace its actor, recipient, and explicit `delivery_target_id` with active rows from this ledger. The request uses `timezone_database_version.kind=system_current`, so the command pins the executing runtime's exact local timezone-data version and returns that resolved version in its receipt. Then preview and commit using the same request:

```bash
"$SPINE_COMMAND" --db "$SPINE_DB" --input "$SPINE_DEMO_ROOT/schedule-create-request.json" \
  --dry-run --pretty schedule create
"$SPINE_COMMAND" --db "$SPINE_DB" --input "$SPINE_DEMO_ROOT/schedule-create-request.json" \
  --pretty schedule create
```

The example creates a two-hour countdown every 20 minutes and materializes six work rows. Require `effect=schedule_created`, `phases.delivery=not_attempted`, `materialization.work_instance_count=6`, and six returned work IDs. Repeating the committed request with the same `command_id` returns `effect=schedule_create_replay` and no new rows.

Read the committed schedule back without SQL:

```bash
export ITEM_ID=item-id-from-schedule-create
"$SPINE_COMMAND" --db "$SPINE_DB" \
  --item-id "$ITEM_ID" \
  --include policies,work,attempts \
  --pretty schedule show
```

The four lifecycle sections are independent: authored, opportunities, work, and delivery. Immediately after authoring, delivery remains `attempt_state=not_attempted`; after a worker runs, the same readback exposes attempts and terminal outcome evidence.

To bind a place during atomic creation, add one closed `item.primary_location` value:

```json
{
  "mode": "create",
  "label": "Lakeside Golf Club",
  "kind": "place",
  "address_text": "123 Fairway Road"
}
```

Use `{"mode":"reference","location_id":"location_..."}` only when the exact
canonical row is already known. Spine performs no venue search or geocoding. The
location timezone is descriptive and never changes the schedule timezone. Verify it
with `schedule show --include primary_location`; use
`schedule.update.patch.primary_location` to create/reference a replacement, `null` to
clear, and omission to retain. See `specs/schedule-primary-location.md` for the exact
contract and `docs/AGENT_OPERATOR_GUIDE.md` for the operational rules.

For chat-sized audit output, add `--compact` to either command. Full JSON remains the default:

```bash
"$SPINE_COMMAND" --db "$SPINE_DB" --input "$SPINE_DEMO_ROOT/schedule-create-request.json" \
  --compact schedule create
"$SPINE_COMMAND" --db "$SPINE_DB" --item-id "$ITEM_ID" --compact schedule show
```

Use the stable lifecycle language in every operator response:

- **saved/authored**: canonical item and policy truth exists;
- **calculated/expanded**: bounded reminder opportunities were evaluated;
- **queued/materialized**: durable work exists;
- **attempted**: a durable adapter-attempt row exists; and
- **delivered**: that attempt has a successful terminal outcome.

Saved is not queued; queued is not attempted; attempted is not delivered. Use compact output for routine chat acknowledgement. Use full create output for consequential dry-run inspection, and full `schedule.show --include policies,work,attempts` before claiming delivery, investigating failure or cancellation, or following a compact truncation flag. `schedule.update` and `schedule.cancel` return full receipts; verify current evidence with `schedule.show` afterward.

For the common relative intent “event in two hours; every 30 minutes until it starts,” use the read-only `schedule.build` request defined in `specs/schedule-operator-tools.md`. Supply an explicit `reference_time_utc`, `event_delay_seconds=7200`, and `reminder_interval_seconds=1800`; inspect `effect=schedule_create_request_built`, then submit the returned `schedule_create_request` unchanged. The builder pins the executing timezone-data version and resolves any context-default delivery route to an explicit target before authoring.

For a request that uses `delivery.target.resolution=context_default`, bind the name explicitly in the CLI context:

```bash
"$SPINE_COMMAND" --db "$SPINE_DB" \
  --delivery-target-default owner_whatsapp=delivery_target_owner_whatsapp \
  --input /absolute/path/context-default-schedule-request.json \
  --pretty schedule create
```

The option only resolves an existing active route. It cannot create, approve, reactivate, or authorize sending through that route. Zero or multiple values for the requested default key fail closed.

A separate read request can also come from stdin; for example:

```bash
"$SPINE_COMMAND" --db "$SPINE_DB" --input - --pretty item occurrences <<JSON
{
  "item_id": "<item-id>",
  "range_start": "2035-01-01T00:00:00",
  "range_end": "2035-01-12T00:00:00",
  "range_basis": "original_schedule",
  "limit": "100",
  "include_diagnostics": true
}
JSON
```

For `reminder.create` with `channel=whatsapp`, include the local binding switch before the command words:

```bash
"$SPINE_COMMAND" --db "$SPINE_DB" --input - --pretty --openclaw-whatsapp reminder create
```

That switch validates authoring context only. It does not send.

## Canonical Scheduling Command Order

For a recurring item with recurrence-bound notifications, use this order:

1. `subject.upsert`
2. `delivery_target.upsert`
3. `event.create` or `task.create` with a structured recurrence set
4. `item.occurrences` to inspect current virtual occurrences and capture recurrence identities
5. `reminder.create` with `application_scope=each_occurrence` or `selected_occurrence`
6. `occurrence_provenance.regenerate` for `consumer=notification_schedule`
7. `notification.opportunities`
8. `notification_work.materialize`
9. `"$SPINE_WORKER" --mode observe_only ... --max-cycles 1`
10. `"$SPINE_WORKER" --mode active --openclaw-sender fake ... --max-cycles 1`

Do not reverse steps 6 and 7. Recurrence-bound opportunity expansion reads current active provenance; without it, no recurrence targets authorize opportunities.

Every successful item-version mutation returns `current_version`. Use that exact value as the next write's `target_version`. After a recurrence mutation, call `item.occurrences` again and use the returned current `recurrence_revision_id`; occurrence keys and provenance are revision-bound.

Capture these response facts rather than reconstructing them:

| Response | Facts needed by the next operation |
|---|---|
| `event.create` or `task.create` | `item_id`, `current_version` |
| `item.occurrences` | `recurrence_set_id`, `recurrence_revision_id`, `occurrences[].occurrence_key` |
| `reminder.create` | new `current_version`, `notification_intent_id`, `notification_policy_id` |
| `occurrence_provenance.regenerate` | `effect`, `selected_count`, unresolved or closed report facts |
| `notification.opportunities` | `notification_opportunity_id`, `eligible_at_utc`, `actionable`, `next_cursor` |
| `notification_work.materialize` | `effect`, created/retained/cancelled work-instance IDs |

The executable example captures these with `jq` and stops when any expected count or success fact is missing.

## Public Command Map

| Purpose | Command | Writes? | External send? |
|---|---|---:|---:|
| Inspect local authority | `system.info` | No | No |
| Verify one complete schedule lifecycle | `schedule.show` | No | No |
| Read a bounded cross-item agenda | `agenda.show` | No | No |
| Bootstrap/update actor | `subject.upsert` | Yes | No |
| Create/update delivery endpoint | `delivery_target.upsert` | Yes | No |
| Atomically create scheduled item + reminders | `schedule.create` | Yes | No |
| Atomically update schedule truth and reconcile work | `schedule.update` | Yes | No |
| Cancel a schedule and never-started work | `schedule.cancel` | Yes | No |
| Author recurring event | `event.create` | Yes | No |
| Attach recurrence to non-recurring event | `event.reschedule` | Yes | No |
| Author recurring task | `task.create` | Yes | No |
| Expand occurrences | `item.occurrences` | No | No |
| Add one occurrence | `recurrence.instance.add` | Yes | No |
| Remove one occurrence | `recurrence.instance.remove` | Yes | No |
| Move/change one occurrence | `recurrence.instance.override` | Yes | No |
| Edit one/following/whole series | `recurrence.series.edit` | Yes | No |
| Refresh occurrence authorization | `occurrence_provenance.regenerate` | Yes | No |
| Author notification policy | `reminder.create` | Yes | No |
| Revise notification policy | `reminder.edit` | Yes | No |
| Disable notification policy | `reminder.disable` | Yes | No |
| Expand virtual opportunities | `notification.opportunities` | No | No |
| Persist actionable work | `notification_work.materialize` | Yes | No |
| Create/revise an item archetype | `item_archetype.create|revise` | Yes | No |
| Create/revise a reminder profile | `notification_profile.create|revise` | Yes | No |
| Correct reminder-profile display metadata | `notification_profile.metadata.update` | Yes | No |
| Bind or resolve an archetype default | `notification_profile.binding.set|resolve` | Set only | No |

The complete command catalog, including ordinary item and relation commands, is normative in `specs/agent-command-contract.md`.

## Evidence and Source Map

Use these in order when more detail is needed:

1. `docs/AGENT_OPERATOR_GUIDE.md` — operations, migration, worker modes, inspection, and troubleshooting.
2. `specs/agent-command-contract.md` — exact public command behavior and errors.
3. `specs/schedule-create.md`, `specs/schedule-show.md`, `specs/schedule-operations.md`, `specs/recurrence.md`, and `specs/notifications.md` — atomic orchestration, readback, operational lifecycle, scheduling semantics, and identity.
4. `contracts/schemas/schedule-*.schema.json`, `contracts/schemas/relative-temporal-binding-types.schema.json`, `contracts/schemas/recurrence-*.schema.json`, and `contracts/schemas/notification-*.schema.json` — machine-readable shapes.
5. `tests/fixtures/schedule_create/contracts/`, `tests/fixtures/schedule_operations/contracts/`, `tests/fixtures/relative_temporal_bindings/contracts/`, `tests/fixtures/recurrence/contracts/`, and `tests/fixtures/notifications/contracts/` — copyable structural examples.
6. `tests/fixtures/recurrence/vectors/` and `tests/fixtures/notifications/vectors/` — computed identity and expansion evidence.

Never infer a write from the relational schema. Use public commands and verify the structured response plus ledger readback.

## Handoff Checklist

An agent is ready to operate when it can truthfully report all of the following:

- the ledger verifies at schema 12;
- `system.info` reports matching implemented and actual schema versions;
- it used the locally reported timezone-data version for local schedules;
- it can explain recurrence cadence versus notification cadence versus retry;
- it can author and expand a recurring item;
- it regenerates provenance before recurrence-bound opportunity expansion;
- it can materialize work without claiming that materialization sent anything;
- observe-only produced no attempt and no fake-send evidence;
- bounded active fake mode produced a durable `side_effect_attempts` row;
- it knows that gateway mode requires separate explicit approval.


## Optional trusted web backend

Spine 0.4.0/schema 13 adds a separately started trusted-identity backend. Existing
CLI scheduling commands and worker authority are unchanged; do not rewrite agent
workflows to use HTTP automatically. `web_access.plan` and `web_access.apply` are
explicit local administration commands for account bindings, group roles, ownership
adoption, grants, and route member-use approval. No automatic subject/account or
historical-item adoption occurs. See [TRUSTED_WEB_OPERATIONS.md](TRUSTED_WEB_OPERATIONS.md).
The backend is not authenticated sign-in and must not be exposed publicly.
