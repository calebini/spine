# Subject timezone wire contracts

Status: **ratified 2026-12-11; implemented trusted-local on schema 24**. The authoritative policy is
[Subject timezones v1.0.0](subject-timezones.md). The [descriptor](../contracts/subject-timezones.v1.json)
maps command names to exact [request and response schemas](../contracts/schemas/subject-timezones/).
The [command registry](agent-command-contract.md#52-command-runtime-contract-registry)
declares local admission. No new HTTP route, WhatsApp admission or worker lookup.

| Ratified surface | Meaning |
|---|---|
| `subject_timezone.update` | Self or trusted operator: one set/clear/add/correct/withdraw at one expected subject-preference revision. |
| `subject_timezone.show` | Same management authority: home plus a bounded page of intersecting current periods, never the history of other subjects. |
| `web_access.plan/apply` v4 | Trusted-local operator provisioning; extends v3 grants, not a second ACL. |
| `subject_timezone.resolve` | Non-mutating preview of one proposed v6 create. Same scope, subject-use and people checks as that create, including at release. |
| `schedule.create` v6 | Subject-local dated seed lane; existing explicit/UTC, undated and repeat-while-open lanes retain their contracts. Does not extend those policies or add a new recurrence mode. |
| `subject_timezone.display` | Read one authorized item's selected current anchor; optional conversion, not an agenda or a trip query. |

### Trusted-local admission

The host supplies a ledger-bound `CommandContext.subject_timezone_admission`,
or the CLI loads its equivalent `spine.subject-timezone-access.v1` from private
configuration. Never derive that binding from request content. The actor must
match it. Management uses self or trusted-operator authority; v4 provisioning
requires the trusted operator. A selected account needs a current binding and
the ordinary independent permissions for its proposed owner and references;
its use grant cannot authorize management. This trusted-local interface is not
an authentication boundary against the process controlling its own environment.

`spine.subject-timezone-keys.v1` binds a private secret, key ID and generation
to exactly one ledger. Use domain-separated HMAC-SHA256 keys for management
cursors and preview guards. Accept only the current generation. Rotation
invalidates outstanding tokens, not committed receipts. Missing or unusable
keys fail closed where required; an unguarded direct create and a committed
retry do not need a preview key. See the [operator procedure](../docs/SUBJECT_TIMEZONES.md)
for the exact file formats and rotation procedure.

### Resource and management

The resource key is `(subject_timezone_preferences, exact person subject ID)`.
Ownership by that person is intrinsic, even if they have no stored preference;
its ownership revision is always `"1"`. This is **not** the preference revision.
Reject missing, inactive or non-person subjects on new authoring; a denied or
inaccessible lookup must not disclose whether preferences exist. A client
cannot assert its admission mode or establish self by setting an actor field.

Revision zero denotes no prior mutation. In one transaction check admission,
command identity, expected revision, valid named zones against admitted data,
start < end, and non-overlap with all other non-withdrawn periods for this
subject. Resolve zoned endpoints under their own stated concrete release;
reject folds/gaps. Store the input and resolved endpoints together. IDs are
subject-local, supplied on add, never reused after withdrawal. Correct/withdraw
requires an existing current period. Retain prior facts for restricted audit.
Effective changes increment the subject's aggregate revision by one; identical
set/clear/correction is a no-change receipt at the same revision. A compatible
retry returns the original permitted receipt, not a second mutation. An
unauthorized retry cannot reveal success or conflict. Success evidence and
changed facts commit together; conflict or denial leaves both untouched.

List a nonempty UTC range of at most 366 elapsed days. Intersect by
`start < range_end && end > range_start`; order by (start instant, period ID)
ascending. Limit 1–100. The opaque integrity-protected continuation binds
subject, caller, range, limit, revision and last key; never put private facts
in cleartext in the cursor. Recheck management authority before release.
Return null continuation at exhaustion; reject changed scope or stale revision.

### Grant provisioning

Use the existing normalized plan, reference checks, access epoch, plan hash,
apply/replay and audit rules. The only added create branch grants exactly
`subject_timezone.use` to a named subject. Resolve and validate the resource
subject and grantee at plan and apply, binding references to their subject
records, **not** their mutable trip facts. Use the existing grant-ID/revision
revoke form. Intervals use existing grant semantics; expiry controls authority
at use time, not the target appointment date. V4 hashes the same canonical
preimage as v3 with the v4 discriminator. Other grant types keep their old
rules. No group grantee, delegated manage, user-facing grant API or WhatsApp
administration. This lane does not grant item, roster or receipt access.

### Preview, create and retry

Select an exact subject and either a definite date or `today`/`tomorrow` at
an explicit reference instant. Do not send a fallback reference zone. A
preview uses the same proposed create request **without** an earlier preview
guard. Capture one preference revision and one concrete tzdb selection for
both legs. For bounded work, enumerate overrides intersecting the requested
wall datetime interpreted as UTC ±24 hours (IANA offsets have magnitude less
than a day). Count intersecting periods before deduplicating zones. Include
home as a fallback candidate only if the stored periods leave a gap in that
window. A single period or adjacent periods covering the whole window rule
out the fallback without loading home-zone data. If a period itself selects
the same zone as home, that zone remains a candidate. Stop with `resource_limit` on more than
100 intersecting periods or 101 distinct candidate zones; never silently
truncate and accept a partial set. Use the target algorithm and unavailable
data/fold rules in [§3](subject-timezones.md#3-resolving-a-new-request).
A missing/unusable reference zone yields `date_required`, not a guessed date.

Only `subject_timezone.resolve` issues a preview guard alongside the concrete
time. The guard is opaque and integrity-protected, not a preference revision
or trip ID. Bind it to the ledger, initiator, normalized
proposed create, preference snapshot and concrete resolver selection. It
confers no authority. Only a create that relies on a `subject_timezone.resolve`
result must echo that result's `preview_guard`. If its bound inputs have
changed, resolve again; revoked use denies the create. On a fresh direct
create, capture and recheck the inputs within the command. Recheck
ordinary item authority and any independently requested people associations.
Commit restricted conversion provenance, concrete anchor, ordinary scheduling
facts and receipt atomically. For recurrence, only the seed is resolved.

A fresh v6 `schedule.create` in the inherited dry-run **command context**
is a preview, not a commit. Check subject-use and the applicable item/scope
and people authority at admission and again before releasing the conversion.
If authority is lost, return only the safe denial, not the would-be receipt
or converted time. Authorized fresh success has `dry_run: true`, with
`schedule_created` as both top-level and nested receipt effect. Its IDs,
receipt, work and phase facts are hypothetical: persist nothing (including
restricted evidence), invoke no delivery, and issue no preview guard.
A real create following only that dry run is a fresh direct create: it
requires no guard, resolves the current inputs again and rechecks subject-use
and applicable item/scope and people permissions before committing.
This does not change protected replay of an already committed command.

For v6, the receipt's semantic hash covers the canonical normalized scheduling
intent with the **original subject-local** scheduled_time (including the tzdb
directive, expression kind, subject, and relative reference instant). Exclude
the transport guard and computed answer. Retain the answer and exact source
revision separately as [restricted evidence](../contracts/schemas/subject-timezones/resolution-evidence.v1.schema.json):
the original basis, preference revision, home/period source, relative reference
conversion when applicable, and pinned target conversion. Both conversions
share the captured release. No public receipt or projection embeds this object,
including inside inherited open objects such as `archetype`. Validate this
before release; top-level structural rejection alone does not establish privacy.
Perform protected receipt lookup
before fresh resolution or guard validation: check original initiator and
current item/receipt disclosure rights first, then compare intent. An
authorized matching retry returns only the original permitted canonical
receipt, even with expired use or an obsolete guard. Never re-author.

### Display and failures

An instant conversion identifies the stored UTC instant, local wall time,
signed decimal offset in seconds, named zone and concrete display release.
Both projections describe **the same instant**; the canonical projection
retains its own authored pin. Do not invent a zone for UTC-only originals
or an instant for date-only/undated items. The anchor must belong to the item;
an absent optional end is not a request to convert the start. Inaccessible
item: deny. Readable item with unavailable conversion (including lost use):
return the ordinary canonical projection and null display, without a private
reason. No new agenda membership, work, recipient or rendering behavior.

The shared timezone failure shape gives a bounded message and stable code.
Use generic safe messages; never interpolate candidate zones, revisions or
trip boundaries. `date_required` asks for a definite date; `time_unresolved`
requests an explicit zone/instant or another time. `stale_preview` requires
fresh confirmation; `stale_cursor` requires starting the list again.
Existing non-timezone schedule/provisioning failures remain applicable.
Nothing in this package introduces a new authentication mechanism.

### Evidence

The [fixture inventory](../contracts/subject-timezones-fixture-manifest.json)
distinguishes public wire evidence from the private authoring record.
The [wire examples](../tests/fixtures/subject_timezones/wire.json) are individual
envelopes, not a single execution transcript. For every success or failure,
the body command must match the fixture envelope, even for the shared failure
schema. [Rejected envelopes](../tests/fixtures/subject_timezones/invalid-wire.json),
[wall-time vectors](../tests/fixtures/subject_timezones/resolution.json) and
[state/permission scenarios](../tests/fixtures/subject_timezones/transitions.json)
separate structural checks from rules that require runtime state. Top-level
privacy rejection is structural; nested evidence rejection is a semantic
release check. The differing-offset display scenario uses synthetic offsets
for two release selections, not the host timezone database as proof of
historical release behavior.
The [offline checks](../tests/test_subject_timezone_contracts.py) do not call
Spine or prove transactional enforcement. The [three-slice implementation
plan](../docs/IMPLEMENTATION_PLAN.md#subject-timezones-spine-110) records the
separate storage, permission and scheduling tests.
