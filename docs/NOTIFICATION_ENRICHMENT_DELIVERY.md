# Opt-in enriched reminder delivery

SPINE-074 implements the [bounded contract](../specs/notification-enrichment-delivery.md)
as an optional library integration. It is qualified with fictional source data,
an independent mocked Impetus worker and fake notification senders. Nothing in
this change enrolls real work, accesses credentials, invokes a provider or activates
delivery. Normal workers remain ordinary unless explicitly injected with enrichment.

## Operator-owned inputs

Select one existing timed, non-recurring event reminder and its resolved subject
owner. Agree the exact disclosed ordinary prose/selected primitive facets and
private retention with the operator and Impetus owner before actual use. Notes,
routes, contacts and unselected structured fields are omitted; ordinary prose may
itself contain locations or facet values and must be reviewed in full.

The closed configuration schema is
`contracts/contextual_notification/enrichment-v1.schema.json`, `$defs.config`.
It requires `synthetic_only=false`, one exact `work_instance_id`, one opted-in item,
`actor_subject_id`, `permit_ordinary_text=true`, selected `facet_fields`, definition
and disclosure revisions, a retention reference, the approved context SHA-256,
lead seconds (1–300) and zero allowed tools. Provider configuration is the existing
counting-capable profile and is required for fresh export/invocation. Readback can
omit it and uses the immutable stored binding to retain execution facts. Omitting
or changing it changes the current configuration fingerprint, so that readback
does not establish freshness for delivery. Restore the approved configuration to
consider a previously observed on-time candidate; never invoke again.

These local references are trusted operator configuration, not authenticated
consent grants. A changed context requires a new explicit approval; it does not
authorize reusing or replacing a consumed research opportunity.

## Library flow

1. `spine.adapters.enrichment.open_source(existing_path)` opens an exact current-schema source
   read-only without bootstrapping, migrating or changing its journal mode.
   `source.preview(work_id, config)` exposes the exact `context` for local review.
   Approve its canonical digest with `spine.adapters.contextual_experiment.digest`
   and put that value in `approved_context_sha256`. Do not paste real context into
   a chat as part of approval.
2. Explicitly initialize a fresh `EnrichmentStore` for the source namespace and
   independent Impetus worker state. Open that same continuous store thereafter;
   existing synthetic stores cannot be adopted. Do not recreate a missing store
   to resume research. The profile reuses format 2 with extra immutable choices
   and prepared envelopes, without changing synthetic formats or canonical tables.
3. Construct `EnrichmentExperiment(source, store, launcher, config, enabled=True)`
   only under trusted configuration. The default is disabled. The independent
   `LiveLauncher` also requires explicit invocation enablement/configuration.
   Call `export(work_id, now_utc)` and `run(opportunity, now_utc)` before the reminder.
   Exact original request bytes and bindings precede the launch-once marker.
   Invocation follows the existing mandatory count/one-generation/zero-tools bounds.
4. If invocation response is lost, reopen the same state and use `readback`, or
   `run` on the consumed marker. This never starts a second invocation and needs
   neither credentials nor live enablement. A first observation after cutoff is
   retained but cannot become an on-time proposal.
5. Inject the configured experiment through
   `run_spine_worker(..., enrichment=experiment)` or
   `OpenClawNotificationProcessor(sender, enrichment=experiment)`. Delivery reads
   persisted state only. It never launches research, polls the worker or waits for
   a provider. The ordinary attempt gate, rendering/route checks, work identity and
   gateway idempotency key remain in force.

The source connection and sidecar are caller-owned; close them after use. There is
no delivery CLI switch or environment default. The connected test module is a fully
disposable example of construction, approval, mocked research and fake delivery;
it is not a real-ledger trial command.

## Outcomes and evidence

An on-time usable addendum is appended after two newlines. No-addition, failed,
uncertain, absent, stale, revoked or late capture sends the ordinary body. Reject
an overlong composition rather than truncate it. A persisted ordinary choice never
upgrades. An enriched choice may downgrade when stale; it never changes addendum.
Consent/source and prepared evidence are checked again inside the canonical
attempt transaction. A failed enrichment check rolls back and immediately takes
the ordinary path. Private-store trouble cannot hold the reminder hostage.

Captures retain `selected=false` and `sent=false` as capture facts. Enriched outbound
v3 records the ordinary rendering hash separately from the composed-body hash and
selection. The canonical rendering row/public rendering readback describes the
ordinary base. Use `experiment.delivery_evidence(connection, attempt_id)` for the
full private composed envelope and canonical attempt status/provider reference.
It verifies the canonical request hash and returns no enriched evidence for an
unused prepared envelope after ordinary fallback. An attempted/failed envelope is
not proof of delivery. Missing private content cannot be reconstructed from a hash.

Research is launch-once. Delivery keeps normal retry behavior and a stable gateway
key; one logical message depends on the gateway honoring that key. Current ordinary
text can be re-rendered on retry, and stale enrichment is removed. Late capture
never creates a new notification or invokes research again.

## Qualification and next activation decision

The backlog records exact offline commands, totals and limitations. This includes
the connected independent worker, fallback/races/replay/retry, ordinary regressions,
contract/resource parity and installed-wheel checks. Schema 19/runtime 0.11.2 and
existing registered capabilities remain unchanged. This is experimental injected
behavior, not a released or deployed public capability.

For an actual reminder, separately agree the specific source/owner/disclosed
context, provider configuration/account and spend bounds, continuous private store
locations/retention, gateway duplicate suppression and the one-message authorization.
Then review that concrete configuration and activate only the selected work.
There is no additional usefulness study or general resilience campaign prerequisite.
No real-source, live-provider or real-reminder qualification is claimed here.

## Trusted-local staging pilot

`spine-enrichment-pilot` previews and optionally captures one reminder. It is not
a worker setting, an agent-facing command, or a way to send an enriched message.
Keep the pilot directory and provider credential under operator control, outside
the checkout, shared logs and agent workspaces. Do not let a scheduling agent
generate its own approval from a preview hash. Confirm the installed command
with `--help` and confirm the staging ledger schema, health and **full** ledger
ID through `system info`. The pilot needs a Spine build that includes this command
and the exact ledger schema required by that build (currently 21). Do not point
it at production; source identity is pinned, not automatically classified.

1. Select one existing, already-materialized, non-sensitive, pre-event reminder
   on a timed non-recurring event with an assigned archetype and a resolved subject
   owner. Nominate one continuous state directory for Spine and another for the
   Impetus worker. No settings or work are created on the source ledger. If the
   owner scope or source facts do not qualify, choose the source explicitly before
   creating a pilot; never substitute automatically.
2. Prepare private local inputs. The pilot input uses the enrichment config from
   above **without** `approved_context_sha256` or `provider_configuration_json`.
   Use `synthetic_only: false`, `permit_ordinary_text: true`, one selected item and
   work ID, the resolved owner as `actor_subject_id`, `facet_fields: {}`,
   `allowed_tools: []`, meaningful definition/disclosure/retention references,
   and a lead window such as `lead_seconds: 300`. The non-secret provider file is
   separate and must be the qualified counting-capable configuration, not the
   synthetic pricing example. Use the pinned Impetus interpreter and trusted state
   paths; preserve both after the trial. Do not pass credentials on the command line.
3. Within the lead window and with more than 30 seconds before the reminder, run
   `spine-enrichment-pilot preview --db <staging-db> --ledger-id <full-staging-id> --config <input.json> --provider-config <provider.json> --state-dir <new-private-pilot-dir> --impetus-python <absolute-pinned-venv-python> --impetus-state <absolute-owner-state-dir>`.
   This does not call Impetus, initialize its state or look up credentials. On a
   private terminal inspect `preview.json` in the pilot directory: review the actual
   context/objective (sent to the provider for counting and generation), local wire
   references, model/accounting bounds and agreed retention. The ordinary prose can
   contain incidental location, rendered facets or third-party data even though the
   structured facets array is empty. Refuse sensitive or unresolved disclosure.
4. **Stop after preview until the operator approves its exact `approval_sha256`.**
   Also require Impetus owner signoff on one real reminder, the installed runtime,
   provider/account and retention for the two state stores. Impetus's synthetic
   qualification alone is not that signoff. Resolve the agreed, continuous owner
   store and credentials under that authorization; the pilot will not create or
   repair that store. If approval and readiness arrive before cutoff, run
   `spine-enrichment-pilot capture --db <staging-db> --config <input.json> --state-dir <pilot-dir> --approve-preview-sha256 <operator-approved-sha256> --impetus-approval-ref <owner-signoff-ref>`.
   Do not reuse the approved digest after drift, miss the cutoff and retry, run a
   second pilot from replacement state, or reinitialize either store to recover.
5. Use `spine-enrichment-pilot show --state-dir <pilot-dir>` for metadata; add
   `--private` only on a private terminal to inspect the retained preview/result.
   `show` and capture replay do not call Impetus. `capture_recorded` means status
   evidence was recorded; check `capture_reason` for success, failure or uncertainty.
   `launch_consumed_no_local_result` is not license to retry or proof the worker
   did not run. No result enters delivery. Preserve the state and follow the agreed
   private retention rules; this command has no purge or recovery mode.

### Inspect what Spine would disclose, without choosing a provider

On builds that include `preview-local`, use it when the goal is only to review
the reminder context. Identify one eligible future reminder as in step 1, get
the full ledger ID from `system info`, and choose a private, not-yet-existing
output directory and an operator-approved local retention reference:

```sh
spine-enrichment-pilot preview-local \
  --db <staging-db> --ledger-id <full-staging-id> --item-id <selected-item> \
  --work-instance-id <selected-work> --actor-subject-id <resolved-subject-owner> \
  --retention-reference <local-retention-rule> --output-dir <new-private-dir>
```

Inspect `disclosure-preview.json` only on a private terminal. It shows the
title, timing, nominal ordinary reminder text, archetype and objective that the
current projection would expose. Review the ordinary text for incidental details.
The command needs no provider file, credentials, Impetus installation or state.
You can run it before the usual five-minute window, but not once the nominal
reminder time has passed. It leaves the ledger and delivery untouched.

Stop there. This artifact has no approval digest and cannot be used to capture.
Actual capture requires a new exact-request `preview` under the existing rules.
