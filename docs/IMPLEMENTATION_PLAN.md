# Spine Implementation Plan

SPINE-062 implementation (2026-10-22): operator selected two isolated patches,
mainline 0.10.1/schema 19 and maintenance 0.6.0+tzdb.1/schema 15 from confirmed
production `a28bdf0e20cdb671e4a3862572d85c952f354056`. Both use the same verified-zone
resolver, baseline catalog and regression corpus. No schema migration, unrelated
capability backport or deployment is included. Full repository suites and isolated wheel checks pass;
see [validation](TZDB_COMPATIBILITY_VALIDATION.md) and [operations](TZDB_COMPATIBILITY_OPERATIONS.md).


Role: Roadmap rationale and delivery history; current task status lives in [BACKLOG.md](BACKLOG.md)
Last updated: 2026-12-26 (SPINE-112 Calendar v2 successor candidates)

This is a non-normative delivery plan. The specifications and machine-readable contracts remain authoritative.

## Calendar v2 design (SPINE-112)

**Design ratified 2026-12-26 (`1b4c42a`),
not implemented.** Start with the
[Calendar v2 design](../specs/application-calendar-scalability.md)
and [physical storage and indexing design](../specs/application-calendar-storage.md).
The 2026-12-20 decision supersedes unreleased Calendar v1, not
[Decision 0008](../specs/decisions/0008-application-api-boundary.md) or
the independent reads v2 API used by Kinflow. [SPINE-112](BACKLOG.md#spine-112--calendar-reads-fail-as-accessible-history-grows)
still blocks 0.17.0 rollout and client adoption.

**Machine-contract gate (2026-12-26): ready for human review.** The source-only
[range package](../specs/application-calendar-v2-contracts.md) and
[ownership package](../specs/mandatory-item-ownership-contracts.md)
include corrections from the bounded reviews. Review both with the pending
range and storage clarifications against the ratified design in `0a0f7f2`.
Keep the v1 source and packaged runtime
unchanged. Static vectors verify representations and expected boundaries;
they are not router, authorization, race, capacity or migration evidence.
Implementation, packaged qualification and rollout remain separate gates.

**Browsing contract draft (2026-12-24).** [Assemble once and recheck
disclosure](../specs/application-calendar-scalability.md#4-snapshot-consistency-and-current-disclosure).
Compare the complete logical result on continuation, not unrelated history.
Remove calendar owner stamps, not owner revisions or mandatory access fences.
Offer only primary location, people and links as optional context at launch.
Deferred reminder evidence and command eligibility do not change core
actionability or existing detail APIs. No new consistency modes or services.

**[Current disposition and evidence](design-notes/calendar-read-scalability.md#ratification-readiness).**
Use owner-scoped range and neighbor seeks and test transactional indexes
of eligible grant and membership facts. The group-key-only alternative
failed at fixed rights. Recheck current contributors, directory proof
and transitions in both snapshots on [one private connection](../specs/application-calendar-storage.md#request-lifetime).
No cached permission answers, background propagation or separate service.
Keep individual membership writes incremental. Separate provisioning
validation from [operation-based maintenance](../specs/application-calendar-storage.md#group-changes-and-preflight)
for activation, deactivation, first adoption and bulk changes; no size cutoff.

The [isolated generation trial](design-notes/calendar-read-scalability.md#generation-integrity-trial)
supports cooperating exclusion, not file custody or cursor continuity
across replacement. Fence old proofs separately. **Planner decision
(2026-12-24):** guard each affected group's net final active set at
100 including pending starts at plan and locked apply. Preserve swaps,
owner, access and replay checks. Review existing excess separately
offline with explicit authority, without automatic repair. Defer larger
online rosters. No maintenance threshold. The [fixed inventory trial](design-notes/calendar-read-scalability.md#fixed-inventory-cost-trial)
charges current target memberships in addition to label proofs. The
[parallel cost trials](design-notes/calendar-read-scalability.md#parallel-cost-gates)
and [design checks](design-notes/calendar-read-scalability.md#design-closure-trial)
support the compact ordered point lookup over two ranges. Preserve
distributed and concentrated future starts without discounting misses;
qualify plan selection through statistics changes. Protect the writer
planner before wide rows, reserve spill and rollback, and distinguish
busy from maintenance. Show independent recovery of canonical invariants
and derived data.

**Family scope selected (2026-12-24).** Apply [both decisions](design-notes/calendar-read-scalability.md#family-release-proposal)
to the draft. Require structural bounds, generation custody, all-writer
participation, safe refusal and feasible household headroom before
design approval. [Resource governance](../specs/architecture.md#resource-governance)
revises the assurance method: qualify the combined package before
activation with enforced limits and targeted plan, privacy, overload
and recovery checks, including setup, release, cancellation, writer
failure and cleanup. Neither universal opcode/WAL forecasts nor passing
lab responses alone establish safety.
The [targeted household month](design-notes/calendar-read-scalability.md#household-acceptance-trial)
passed at limit 24 with four proof rows remaining at peak. The
[density trial](design-notes/calendar-read-scalability.md#household-density-comparison)
found a whole-range refusal at 33 items in that fixture. **2026-12-25:
split selected for Calendar v2 only.** Require 100 non-transferable
proof rows per transaction, 200 maximum, unchanged 100-resource union.
Encode the exception in successor agreements before implementation;
the existing aggregate ceiling remains binding for existing contracts.
Use [combined-direction owner seeks](design-notes/calendar-read-scalability.md#combined-direction-household-trial)
for the 80-item engineering check. The isolated trial returned all 98
entries and all three links at 98 proofs per transaction, with no change
to the link index, visibility or SQL limits. Retain the full HTTP matrix,
writer coverage and independent recovery obligations.

**[Writer safety and recovery trial](design-notes/calendar-read-scalability.md#writer-safety-and-recovery-trial)
(2026-12-25).** Keep membership edits incremental, govern exceptional
changes by operation, and verify recovery from canonical facts with
admission withdrawn. The isolated candidate recovered the exercised
item, edge and eligibility projections together. An authorized replay
can require more bytes than apply. The [design closure trial](design-notes/calendar-read-scalability.md#design-closure-trial)
exercised separate receipt sizing, helper and propagation limits, pooled
waits, storage pressure and unwind. Ratification excludes
trial allowances. Define versioned successor contracts and fixtures
before implementation. Packaged process failure, backup
restore, actual notices and participation of every writer remain
activation checks.

**Ownership prerequisite (2026-12-23).** [All new items must have an owner](../specs/mandatory-item-ownership.md)
at commit. Define successor local authoring inputs and replay fixtures;
reuse existing web and generated-task owner sources. Upgrade all writers
together. Resolve pre-existing gaps from an approved per-ledger mapping
in the offline migration before indexing. This removes the runtime
preparation and publication protocol for high-degree items. Successor
machine contracts and fixtures are candidates; no schema version is allocated.

### Calendar v2 reuse and replacement

This inventory maps the existing backend to the draft, not a second
implementation or a work authorization. Keep the [earlier failures](design-notes/calendar-read-scalability.md#snapshot-and-disclosure-recheck)
as negative controls. The revised plans address specific cases, not the
entire supported envelope.
Follow the [two cost and privacy gates](../specs/application-calendar-storage.md#72-remaining-proof-gate).
Preserve the other ceilings and predecessor evidence.

| Area | Reuse | Revise or retire for v2 |
|---|---|---|
| Range and time | [Placement](../src/spine/web/calendar_placement.py), [recurrence](../src/spine/web/calendar_series.py), occurrence identity and unplaced coverage | Replace catalog-first discovery in [calendar_read](../src/spine/web/calendar_read.py) with authorized indexed candidates and conservative evaluation. Rebind schema validation to v2. |
| Context | [People and directory checks](../src/spine/web/calendar_people.py), [location disclosure](../src/spine/web/calendar_evidence.py) and directed edges | Narrow [sections](../src/spine/web/calendar_sections.py) to the three launch keys. Replace [all-pairs discovery](../src/spine/web/calendar_links.py) with owner seeks and grant-only pairs. Permit authorized project/collection summaries, never container roots. |
| Paging | [Page sizing](../src/spine/web/calendar_packing.py), shared proof quotas, identity and expiry fences | Replace the [second assembly](../src/spine/web/calendar_pages.py) and [inventory proof](../src/spine/web/calendar_proof.py) with targeted release checks and full result comparison on continuation. Replace the [cursor domain](../src/spine/web/calendar_cursor.py); no conversion. |
| Storage | [Schema-25 bare-link index](../src/spine/ledger/migrations/0025_calendar_bare_links.sql) and [migration regressions](../tests/test_calendar_index_migration.py) | After design approval, add the offline ownership cutover, derived indexes, atomic maintenance and rollback checks. No online first-ownership preparation. |
| Machine package | [Admission](../src/spine/web/calendar_contracts.py), [asset verification](../scripts/sync_web_contracts.py) and [HTTP tests](../tests/test_calendar_http.py) | Define distinct v2 registry, schemas, cursor rules, hashes, fixtures and pins. At cutover replace [declarations](../src/spine/__init__.py), packaged family and [both routes](../src/spine/web/http.py) together. No parallel registration or fallback. |

Keep v1 fixtures and tests as evidence of what the predecessor did, not
automatic v2 acceptance criteria. Retain true overflow, privacy and
revocation cases. Reverse two expectations in the successor tests: the
[101-item, one-hit read](../tests/test_application_calendar_read.py) must
succeed for proven misses, and an [unrelated rename](../tests/test_calendar_pages.py)
alone must not invalidate a cursor. Pair these with real overflows,
changed off-page results and access-epoch changes. Recheck the
[fixed-month regressions](design-notes/calendar-read-scalability.md)
against the successor routes before considering adoption.

## Application API and calendar range (SPINE-111)

**Historical record — Calendar v1 only.** The ratification, original
instructions, measurements and CAL1–5 results below describe the local
0.17.0/schema-25 backend. They are not v2 requirements or release approval.

The [architecture](../specs/architecture.md#application-facing-queries-and-commands)
and [Decision 0008](../specs/decisions/0008-application-api-boundary.md) put
shared query assembly and mutation orchestration inside the existing backend.
The [v1 range](../specs/application-calendar-view.md) was chosen because
the original Plan client joined a catalog, individual schedules and agenda pages.
The independent-read preview already avoids much of that work. Preserve its
privacy protections and prove earlier-start overlap rather than rebuilding
the existing API or requiring a matching write endpoint for every view.

1. **Ratified 2026-12-12:** Decision 0008 and calendar range v1.0.0.
   The design covers application commands and queries; the first capability
   is read-only. No reduced time coverage, wider disclosure or higher budget.
2. **Ratified 2026-12-12:** The [wire companion](../specs/application-calendar-contracts.md)
   defines discovery, request/page/error schemas, private release checks,
   [cursor rules](../contracts/application-calendar-cursor.v1.json) and
   [fixture oracles](../contracts/application-calendar-fixture-manifest.json).
   The recurrence and logical-result limits are contract ceilings, not measured
   backend performance. Existing API families retain their pins.
3. **Backend complete locally, 2026-12-13.** Baseline `e98b4cf`: 86 tests
   and 549 subtests passed including runtime declaration checks. CAL1–4
   stayed private. CAL5 activates discovery and range together in 0.17.0.

Original draft evidence (2026-12-12; historical SHA-256, not release pins):
architecture `ebbc63eb255f845eeb24bf9dcf419d4d326548352100b701285ff975a47e7b18`,
decision `c03d6dcb70dee4944cd4a1f224154ba5230cb6b560c18ed15f8003f2889a0310`,
calendar `c61a9439085f79cd55cb3286f2bdd3a588244b6cffa5242908d06c2f9458fbed`.
Existing offline trusted-web, independent-read and people contract suites:
48 tests and 340 subtests passed. These checks cover the baseline only;
they predate the calendar package.

Candidate evidence (2026-12-12): calendar and predecessor contract suites,
78 tests and 497 subtests passed. The 40-activity oracle compares one page
with four for identical placement, defer, assignment and relationship facts
under complete and unavailable context. This is not a measured Kinflow trace
or a backend capacity result. No runtime or consumer behavior changed.

### Calendar backend slices

**Historical v1 instructions and exit evidence.** For current work see
[Calendar v2 reuse and replacement](#calendar-v2-reuse-and-replacement).

Use the [acceptance examples](../specs/application-calendar-view.md#6-acceptance-examples)
and ratified fixtures as independent oracles. Exercise the real read path on
disposable ledgers. Reuse trusted-web admission, permissions and time semantics;
do not call existing HTTP endpoints in a loop. The approved [relationship
index](../specs/STORAGE_ATOMICITY_SPEC.md#calendar-relationship-index-spine-111)
is the only calendar storage addition. No CLI, worker, timezone preference,
application write or client change is planned here.

**CAL1 — Private range read for non-recurring items.** Start with a single
snapshot and an internal result, not a releasable page. Normalize the request,
fix evaluation time and reuse [read snapshots and accounting](../src/spine/web/read_context.py).
Discover authorized roots in bounded batches by owner and direct grant before
range filtering. Share resource and access-proof counters with supporting
reads. Apply archive and terminal rules; authorize required upstream facts
before projecting time. Do not traverse downstream followers.

Implement interval overlap separately: the [agenda assembler](../src/spine/web/read_assembly.py)
filters by start and can miss events already underway. Clip civil spans by
expressed dates; resolve instant boundaries with the pinned zone. Distinguish
no primary anchor from unavailable time. Return one generic unplaced core
per unresolved root and compute coverage across the whole result.

**Exit:** Test midnight overlaps, points, exclusive ends, skipped civil dates,
task due windows and defer, terminal inclusion and stale out-of-range bindings.
Prove a smaller page cannot admit a 101st distinct resource. Seed the
[40-activity case](../tests/fixtures/application_calendar/integration/consumer.json)
and measure query plans, statements and SQLite VM steps for two reads. Check
exact limits and one over without changing existing read limits. Resolve any
index or budget shortfall before building on this path.

**CAL1 measurement (2026-12-12):** On the disposable 40-activity fixture,
two complete core snapshots (limits 50 and 10) shared one budget: 35,164
of 75,000 core VM steps, 82 of 100 access-proof rows, 40 distinct items
and 24 traced statements including preflight and transactions. Discovery,
root and anchor queries used indexed searches. No new index was needed for
this case. The remaining proof allowance is narrow: remeasure with grants,
follow-source checks and optional context before release. These were two
private reads, not a release fence, page count or Kinflow trace.

**CAL2 — Recurring overlap and occurrence identity.** Extend CAL1 with
bounded regular-start lookback by duration basis, using proven zone-offset
bounds for wall time. Independently inspect active exceptions, including
distant moves and end-only extensions. Reuse [canonical expansion](../src/spine/core/occurrences.py)
and occurrence overlays without changing the existing start-based API.
Prove rule-local rank before exclusions, deduplicate by canonical occurrence
identity and apply occurrence lifecycle before deriving actionability.

**Exit:** Cover inherited, replaced and cleared ends, additions, exclusions,
moves in/out, DST gaps and folds, COUNT and terminal overrides. Unavailable
required time suppresses the entire series into one unplaced core. Test each
unsplit 3,660-day window, 1,000 definition rows, 100,000 recurrence work units
and 1,000 logical rows together across both streams at the limit and one
over. Charge seek, zone proofs, exceptions and repeated work through release;
count result rows per snapshot. Fail excess work with `capacity_exceeded`,
never a partial expansion or a scan from inception.

**CAL2 measurement (2026-12-13):** Two private reads of the
[distant-exception case](../tests/test_application_calendar_series.py)
used 27,300 core VM steps, 14 definition rows and 108 recurrence work units
in total. Each read used indexed definition queries, one regular window
and two one-second probes. The 40-activity CAL1 case now used 34,772 core
VM steps and 82 access-proof rows across two snapshots. These are separate
fixture measurements, not guarantees for mixed calendars or public pages.

**CAL3 — Authorized context and query cost.** Compute requested sections
in contract order once per root/version per snapshot before pagination. Adapt
[section evidence](../src/spine/web/read_sections.py) for primary location,
people, policies, work, attempts, actions and linked items. Respect independent
role/label visibility and historical work evidence. Actions describe root
eligibility, not permission to execute a future write. Reuse the authorized
set for indexed one-hop reads in both directions. Return only eligible bare
edges with authorized endpoints; never widen range membership.

**Exit:** Exercise hidden versus absent links, assigned without a visible
label versus unassigned, unavailable scopes, repeated occurrences and
standalone link-map overflow. Mandatory proof failures release nothing.
Repeat the CAL1 measurements with people and links. Verify bounded batch
queries, no per-item fan-out and room for release: 75,000 core and 25,000
optional VM steps, five seconds total including busy wait, plus the contract's
row and byte ceilings. Record measured costs separately from those limits.

**CAL3 measurement (2026-12-13):** Two private snapshots on the
[40-activity fixture](../tests/test_application_calendar_read.py), requesting
people and links at limits 50 and 10 before page packing, used 38,332 core
and 14,796 optional SQL VM steps, 61,928 core and 36,490 optional bytes,
84 access-proof rows, 41 distinct resources and 36 traced statements.
One local run with SQLite 3.53.2 took 978 ms for both snapshots.
The preparation task at position 10 remained assigned with its label
withheld and linked to the class at 11. The task at 12 remained unassigned.
These are local measurements, not public release or consumer results.

**CAL3 storage decision (2026-12-13).** Explicitly probing the
authorized endpoint pairs avoids traversing private followers, but the
active-pair index must still examine opaque metadata between readable
endpoints. In a separate synthetic 40-item case, one visible link plus
40 edges to an unreadable endpoint used 7,306 optional steps in one snapshot. Adding
1,560 opaque rows alone reached the 12,500-step reservation and made
links unavailable. That difference violates the [disclosure rule](../specs/application-calendar-view.md#edge-scope-and-disclosure).
The [approved index](../src/spine/ledger/migrations/0025_calendar_bare_links.sql)
includes only active edges with SQL NULL or exactly `{}` metadata.
The [private query](../src/spine/web/calendar_links.py) requires its exact
definition, reserves pair-probe cost from the authorized sets, and meters
actual work. [Regressions](../tests/test_calendar_context.py) preserve the
visible link at 7,303 steps before and after the opaque additions, and
match empty and private-only graphs on either side of the reservation.
Local probes on SQLite 3.51.0 and 3.53.2 covered 109 root/support sizes
per graph shape (empty, private-only, visible). No limit was increased.
The original offline rehearsal used a disposable schema-23 predecessor.
The [ordered migration tests](../tests/test_calendar_index_migration.py)
now start from timezone schema 24. SPINE-105 restoration is not part of this release.

**CAL4 — Pagination and fresh authorization before release.** Buffer each
page and repeat CAL1–3 in a fresh read snapshot against one request budget,
following the [release pattern](../src/spine/web/read_release.py). Freeze
evaluation time, not permissions. Hash the complete public streams and union
map separately from private evidence for all authorized candidates, including
off-page and out-of-range facts. Compare both reads and, on continuation,
the original proof and resume position. Use a distinct `cal1` codec and share
the [pager's](../src/spine/web/read_pages.py) service-wide 128-family/8 MiB
ceiling with independent reads. No renewal, live eviction or ledger writes.

**Exit:** Test first-page and continuation races, unchanged counts with
changed evidence, selection switches, missing identity, guard removal,
tampering, restart, proof exhaustion and expiry at 900 seconds or an earlier
permission transition. Verify exact error precedence. Find the longest
consecutive prefix that fits with real tokens, repeated sections and the
page map, including a longer final prefix that fits without a token.
Check 64 KiB per section name, 1 MiB optional and 4 MiB response limits;
verify no gaps or duplicate identities through the unplaced-only final page.

**CAL4 measurement (2026-12-13):** The [private pager](../src/spine/web/calendar_pages.py)
ran the [40-activity case](../tests/test_calendar_pages.py) with people
and links. Limit 50 returned one 64,150-byte page. Limit 10 returned four
pages of 18,920, 18,757, 18,036 and 16,639 bytes with identical combined
entries and the appropriate page-local links. Each request, including
fresh authorization, used 40,658 core and 14,800 optional SQL VM steps,
46 traced statements, 84 proof rows and 41 resources. Projected work was
61,928 core and 36,490 optional bytes per request. A local SQLite 3.53.2
run took 934–1,037 ms per page. The four-page chain retained one 193-byte
serialized private proof against the existing shared quota; the one-page
read needed none. Smaller pages reduce response size, **not** the cost of
revalidating the calendar. No HTTP, release packaging or Kinflow trace is
implied by those measurements.

**CAL5 — Package, qualify and expose the two routes together.** First
promote the index into the next free ordered migration, coordinating with
other storage work. Require the exact definition in the new runtime
manifest and fresh initializer, retire the private installer, and verify
the populated upgrade, rollback and installed wheel. Do not expose the
routes on a ledger lacking the approved access path. Extend
[contract packaging](../scripts/sync_web_contracts.py) to include the nested
schemas, registry, cursor and transitive references with deterministic pins.
Verify installed resources and fail closed on missing or altered pins. Wire
`GET /api/v1/application/calendar/capabilities` and
`POST /api/v1/application/calendar/range` into the [existing web service](../src/spine/web/http.py).
Only declare and advertise support with the complete verified family.

**Exit:** Exercise both routes from the installed wheel, including admission,
Host/Origin checks, forbidden GET bodies, early 403/413 responses, correct
error envelopes and no-store headers. Repeat the acceptance cases with live
permission changes on disposable data, measured SQL and response costs,
negative privacy pairs and no ledger writes. Run predecessor web, people,
independent-read and release checks; preserve their pins and behavior.

**CAL5 exit evidence (2026-12-13).** The calendar-only rehearsal on CAL4
`5ec49dc` was superseded, not shipped. The combined build keeps the
0.16.0 timezone migration and its exact schema-24 manifest. Schema 25
adds only the partial relationship index. [Migration tests](../tests/test_calendar_index_migration.py)
cover 23 → 24 → 25, direct populated 24 → 25, fresh initialization,
drift, retry and rollback preserving home and corrected travel history,
receipts, audit and ledger identity. No operator ledger was upgraded.

The [installed wheel](../tests/test_facet_schema_revision_readback.py)
exercised both [HTTP routes](../tests/test_calendar_http.py) and the
40-activity page comparison. Combined offline suites: calendar, declarations
and sync 146 tests / 325 subtests; timezones, preflight and prior migrations
220 / 731; web, independent reads and people 248 / 448; wheel and exact
revision readback 8 / 26. Ruff and contract sync passed. Strict mypy over
core and ledger still reports the merged baseline's 1,010 errors in 61 files,
with identical diagnostics after removing line numbers. No Kinflow switch
or deployment is included.

**Post-CAL5 finding (2026-12-16).** The original 40-activity checks did
not hold the visible month constant while accessible history grew. The
[follow-up measurements](design-notes/calendar-read-scalability.md) reproduced
both missing relationship context and failure of the entire range request.
[SPINE-112](BACKLOG.md#spine-112--calendar-reads-fail-as-accessible-history-grows)
blocks 0.17.0 rollout before the separate client adoption check below.

**SPINE-112 draft (2026-12-17).** The [corrective design](../specs/application-calendar-scalability.md)
separates indexed range selection from catalog change detection and
looks up authorized neighbors without pairing roots with all owned
history. V1 explicitly requires catalog-first overflow, so this change
requires the [successor contract](../specs/application-calendar-scalability.md#8-contract-transition-and-release-evidence).

## Kinflow adoption gate

**Separate from backend release.** Apply the [client adoption check](../specs/application-calendar-scalability.md#separate-client-adoption-check)
only to the successor after the SPINE-112 blocker is cleared. Before switching clients, measure both
requests and render-ready output for the 40-activity case with people and
links. After selection and discovery, expect one call at limit 50 versus
four at limit 10, with identical placement, order, defer, responsibility
and authorized edges across the task/class split. Repeat with each section
unavailable; make no unsupported claims and issue zero follow-up reads.
Use that evidence to identify which client joins can be removed.

## Subject timezones (SPINE-110)

**TZ1–TZ3 complete locally; trusted-local commands only.** The [logical design](../specs/subject-timezones.md)
and [machine contracts](../specs/subject-timezone-contracts.md) are ratified.
Use the [fixture inventory](../contracts/subject-timezones-fixture-manifest.json)
as the acceptance baseline. See [operator setup](SUBJECT_TIMEZONES.md) before use.
No preference read belongs in worker delivery or an ordinary item read.

**TZ1 — Store and manage preferences (2026-12-12).** Schema 24 implements the
[storage design](../specs/subject-timezone-storage.md) ratified 2026-12-12:
one aggregate revision per person, current and historical
home/period facts, restricted resolution evidence, and indexes for subject-local
point, overlap and keyset-page reads. Migration 0024 extends the existing
grant constraints in place and preserves the schema-23 object manifest
alongside the successor. Update/show remain internal with
self/operator checks, atomic receipt and audit, non-reusable period IDs, and
revision-bound opaque cursors. Absence is revision zero, not an inferred home.

*Exit verified:* [SPINE-110](BACKLOG.md#spine-110--specify-subject-home-and-temporary-travel-timezones)
records the installed-wheel rehearsal on fresh and populated disposable
ledgers, injected rollback and backup recovery. Tests preserved grant history,
scheduled items, work and attempts; covered competing writers, adjacent
periods, corrections, withdrawal, no-op/replay, stale cursors and bounded
indexed reads; and denied management to a use-only grantee.

**TZ2 — Authorize use, resolve and display (2026-12-12).** Internal v4
operator provisioning extends the existing plan/apply, reference, epoch,
hash, replay and revoke path with named-subject use only. The bounded resolver
uses one timezone-data selection for both legs and retains the exact source
keys in memory only. Resolution and selected-anchor display check current
use and independent scope, people or item rights again in a fresh snapshot
before disclosure. Display preserves the authored pin and converts only a
known instant using the current release.

*Exit verified:* [SPINE-110](BACKLOG.md#spine-110--specify-subject-home-and-temporary-travel-timezones)
records source and installed-wheel checks. All 15 resolution vectors passed,
including definite-date clarification, gaps, folds and unavailable competitors.
Additional cases covered 100/101 periods, adjacent full coverage, roster
versus grant, use versus management, cross-scope assignment, revocation,
concurrent rescheduling, canonical-only fallback, item denial and no invented
instant for date-only or undated items.

**TZ3 — Integrate scheduling and activate (2026-12-12).** The host supplies
ledger-bound admission and rotatable, domain-separated cursor and preview
keys. Only creates relying on a resolve result echo its guard. A fresh v6
create resolves and rechecks permissions under the scheduling transaction.
Restricted evidence commits with the seed and receipt; recurrence keeps its
accepted seed zone. Replay checks current disclosure rights before comparing
intent and never re-resolves against current preferences.

*Exit verified:* [SPINE-110](BACKLOG.md#spine-110--specify-subject-home-and-temporary-travel-timezones)
records the source and installed-wheel checks. [Scheduling](../tests/test_subject_timezone_schedule.py)
and [permission tests](../tests/test_subject_timezone_protected.py) cover
guard invalidation, dry-run rollback, independent fresh create, revoke and
expiry, conflicts, protected replay, interrupted queries, nested evidence and
rollback after evidence insertion. The existing-schedule tests check that
preference changes preserve versions, work, attempts and recurrence. No new
HTTP allowlist entry, WhatsApp administration, implicit default or deployment.

## Google Calendar first working slice (SPINE-108)

Start with one group, one dedicated Google calendar, a one-off class and a timed pickup. The [projection design](../specs/google-calendar-projection.md) and [adapter contract](../specs/google-calendar-projection-adapter.md) describe the broader feature.

1. Connect the group calendar through an authorized owner or admin. Bind the exact destination and apply the existing group and item export rules.
2. Publish the class and pickup. Move the pickup in Spine and update the same Google entry. Cancel the class in Spine and show the agreed cancellation label at its original time, marked Free.
3. Exercise restart after a lost create reply. Recover the known event by its preassigned ID and retain durable attempt evidence. Verify one correctly timed pickup, one labeled class, and no export of restricted details. This is the demonstration for the slice.

Use the [bounded buildability report](../whetstone_runs/google-calendar-projection-buildability-audit-002/change_audit/change_audit_report.md) to check for material gaps in this path, especially wrong destinations, disclosure, stale times and duplicate writes. Revisit personal Tasks, recurring series, destination replacement and WhatsApp outage messages with their own delivery slices. Their findings remain tracked in the full design.

## Task-completion reminders — implementation sequence (SPINE-105)

### SPINE-105 successor implementation

**In progress.** The operator authorized implementation of the ratified
trusted-local design. The first increment builds on the offline schema 26
restoration candidate. The released runtime stays at 0.17.0 on schema 25.

- [Slot history](../src/spine/ledger/task_completion_history.py) uses the
  original task, exact policy ancestry and nominal UTC slot. A committed
  miss closes that instant. A successful attempt closes strictly earlier
  instants, even before work finalization. Planning filters both before
  paging and merging finite work. Cleanup, selection, admission and
  retry settlement recheck the same history. A blocked in-flight `skip`
  retry finishes failed with its original reason and no new retry time.
  The existing slot and attempt indexes support both lookups.
- The [provisional skip claim](../src/spine/ledger/task_completion_admission.py)
  compares the active interval, work ID, prior count and retry time inside
  the rendered-attempt transaction. A lost claim or rollback preserves
  the eligible row. The [admission tests](../tests/test_task_completion_admission.py)
  exercise this path directly with a separate reader and no transport.
- [Grace timing](../src/spine/core/task_completion_grace.py) computes the
  latest eligible slot, future ticks and bounded recovery ranges. The
  [retry rules](../src/spine/core/task_completion_retries.py) classify
  normalized replies, schedule from the recorded start second and check
  the current budget and precise due time at admission. They require
  verified authority from the caller.
- The [ledger projection](../src/spine/ledger/task_completion_readback.py)
  computes counts and policy continuity for visible lifecycle work using
  the read snapshot. The tests use stored `skip` work to exercise this
  query before grace storage is available.

**Offline verification.** The task-completion and notification suites
plus the selected ledger, worker, adapter, recurring-attempt and
people-work tests passed 315 tests and 456 subtests. The disposable
ledger checks include a missed slot through route reversal, a mixed
update at limit one, an unproved ancestry edge, a later success before
retry settlement, and stale claims. The mixed update uses the candidate
schema version in the test harness. Ruff passed across the checkout,
strict mypy passed on the six core and ledger modules and the frozen
v1 package still matches. No real notification or operator ledger was used.

**Remaining work.** Resolve storage and migration for opt-in grace and
the trusted policy effective time, ratify the machine package and retry
ontology, then integrate authoring, recovery, v4 readback including item
totals, worker admission, outcome persistence and diagnostics. The current
worker still leases separately. The new rules have no delivery binding.
Package activation and rollout remain separate.

### SPINE-105 focused final review

**Ratified by the operator.** The reviewed [logical successor](../specs/task-completion-reminders.md)
at SHA-256 `93e29c0c2ddb31fd8cf583eda53ca4baedd00dc25efcecfaef831170ab372e2b`
covers §4's shared rules and restoration, case 18 and §§7–8. The
ratification edit updates status and headings, preserving the reviewed
rules and links. The [machine companion](../specs/task-completion-reminder-contracts.md) was
review context. Its [draft JSON package](../contracts/task-completion-grace.draft.json)
was checked locally. Separate decisions remain for machine contracts,
retry ontology, storage and migration. Schema 26 remains provisional.

**Evidence.** Whetstone Next run `f9d0fd2bb39c483d942cb37cc834f91b`
reported zero findings, quarantines or questions. Buildability, consistency,
utility_mvp, determinism, operability and proportionality all completed on
the first attempt. Pilot `64eb18c6091c136b9dc40c3a19a14337c84857d3`
used Codex CLI 0.177.4, requested model `gpt-6.3-astra` (identity
unverified), rubric `mvp-v1` and a 180-second timeout. The report is
in Whetstone Next at `.whetstone/runs/f9d0fd2bb39c483d942cb37cc834f91b/report.md`.

At review time the [amended files](#spine-105-ledger-readback-and-retry-safeguards)
matched their recorded hashes. The notification context was unchanged.
The focused scope in Whetstone Next at `build/spine-105-final-check/scope.md`
(SHA-256 `1d2f7a9805724e158019d7ce77cc398dc59ff516f4fc5e296504931c2aa66bc3`)
covered refusal evidence, timestamp precision, planner clock reversal,
later-success suppression, limit denials and ledger-only readback.
Comparison `5cef8549109441bca0407c83b1a15031` marks all nine earlier
observations **unverified** because the scope changed. The assessment
below still applies, including the deferred terminal diagnostic. The
focused offline rerun passed 44 tests and 162 subtests. The frozen v1
package still matches. No runtime, migration or release was activated.

### SPINE-105 ledger readback and retry safeguards

**Draft amendment.** This revision addresses the [six-lens findings](#spine-105-retry-timing-and-worker-diagnostics)
from Whetstone Next run `d5b4a9ba2bf349f79c123981f6eae0a7`.
The operator chose a ledger-only [retry projection](../specs/task-completion-reminder-contracts.md#grace-work-readback).
The worker retains every delivery check. The following dispositions refer
to the [successor cases](../specs/task-completion-reminders.md#8-proposed-successor-acceptance-cases).

| Review IDs | Change and offline evidence |
| --- | --- |
| `b357754f` | Case 23 requires a complete authoritative temporary refusal tied to the exact binding and attempt. The [adapter examples](../tests/test_task_completion_worker_adapter.py) distinguish a refusal from ambiguous or conflicting evidence. The gateway's generic transient result alone cannot authorize an automatic resend. |
| `060bc1ba`, `784b0f0f`, `91116941` | Case 36 truncates the admission sample to the stored UTC second and keeps full precision for eligibility. A one-second offset can leave only 100 ms after a start at .900. The [projection tests](../tests/test_task_completion_grace_projection.py) exercise both sides of an exclusive cutoff. |
| `2c3ff1f2` | Case 32 retains the planner's supplied evaluation and original range during a backwards correction. The future creation floor still applies to a formerly due tick. |
| `d8ed84ac` | Case 27 shares later-success suppression across changes between skip and grace for the same continuing intent. Both directions cover selection, cleanup, protected work and admission. |
| `7df88573` | Case 37 uses the existing worker log for limit denials, including on first delivery. A repaired limit permits fresh selection inside the window. No extra ledger record or command field. |
| `50abca1f` | Cases 28, 30, 35 and 37 replace the live assessment with `retry_policy`. A stored time can outlive dispatch authority. [Contract tests](../tests/test_task_completion_grace_contract.py) reject the live fields. A [disposable ledger](../tests/test_task_completion_admission.py) verifies the shared origin lookup on skip work through a rename, timing edit and reversal without an active worker. |
| `43ab72fd` | Deferred. The terminal reason `notification_retry_unavailable` still groups several causes. Recovering the exact cause later would require more durable evidence. |

**Verification.** The offline task-completion, notification, Tickerd and
worker suite passed 208 tests and 420 subtests. Ruff and frozen package
sync passed. Grace decisions and warnings are draft examples. Existing
gateway normalization and ledger ancestry were exercised locally. No live
provider or new Whetstone pass was used. The prior review covers its
original inputs only. Operator ratification and implementation remain pending.

| Revised file | SHA-256 |
| --- | --- |
| `specs/task-completion-reminders.md` | `93e29c0c2ddb31fd8cf583eda53ca4baedd00dc25efcecfaef831170ab372e2b` |
| `specs/task-completion-reminder-contracts.md` | `b3cda8ccc8be65a24f707291240cc71ff33d985e329f62bed893fa55b45f9244` |
| `contracts/task-completion-grace.draft.json` | `898885c2e4e0d28e972bd5e5006979241dd30afb719441546ff048ac627c9648` |

### SPINE-105 retry timing and worker diagnostics

**Draft reviewed. Hold successor ratification.** The operator selected
four clarifications after the [delayed retry recheck](#spine-105-delayed-retry-and-readback-recheck).
The [acceptance cases](../specs/task-completion-reminders.md#8-proposed-successor-acceptance-cases)
and [machine companion](../specs/task-completion-reminder-contracts.md#retry-evidence-and-authority)
now specify the following behavior.

| Prior review IDs | Decision and verification |
| --- | --- |
| `6d1f0100`, `e5f518f3` | Case 36 uses the just-failed attempt's persisted start and the delay in force at refusal commit. A 09:00 start with a five-minute delay gives 09:05 even if the refusal arrives at 09:04 or 09:06. Require fresh selection inside the original window. A subsequent refusal uses its own start. |
| `7024cd44` | Case 37 checks the active worker's adopted binding limit at each decision against all committed starts. A decrease can block a pending retry. An increase can allow fresh selection without moving its due time, resetting its count or reopening terminal work. Readback reports unknown when the limit cannot be verified. |
| `76f5ddb8` | Case 38 preserves the proven refusal on clock failure, invalidates the admitting interval and fails the work without a retry time. Verified exhaustion takes precedence over unavailable retry. A distinct later tick retains its own eligibility. |
| `e6aaccff` | Case 39 and the [worker diagnostic](../specs/task-completion-reminder-contracts.md#worker-clock-diagnostic) require a bounded event with phase, clock cause and required reactivation. A handoff or healthy empty queue emits none. |

**Offline evidence.** The task-completion, notification, Tickerd and
worker suite passed 204 tests and 398 subtests. The [projection tests](../tests/test_task_completion_grace_projection.py)
exercise synthetic grace decisions. The [contract tests](../tests/test_task_completion_grace_contract.py)
check readback under changing limits. The [admission tests](../tests/test_task_completion_admission.py)
validate diagnostic shape and use a test observer with a disposable ledger
and controlled worker state. These
checks do not establish production support for grace or diagnostic emission.
Ruff and frozen package sync passed. The frozen digest remains
`f768a90642136a74c72dd07487a5ae18dc5921a4dea3812a2fdaf44e797ad16d`.

**Live review.** Whetstone Next run `d5b4a9ba2bf349f79c123981f6eae0a7`
completed buildability, consistency, utility_mvp, determinism, operability
and proportionality. Buildability completed on its second attempt after
`INVALID_ENVELOPE`. The pilot was `64eb18c6091c136b9dc40c3a19a14337c84857d3`,
Codex CLI 0.177.4, requested model `gpt-6.3-astra` (identity unverified),
rubric `mvp-v1`, no guidance and a 180-second timeout. The four input
hashes matched the index. The [review scope](design-notes/spine-105-grace-review-scope.md)
and [notification context](../specs/notifications.md) were unchanged.
The report is in Whetstone Next at
`.whetstone/runs/d5b4a9ba2bf349f79c123981f6eae0a7/report.md`.

| Revision | SHA-256 |
| --- | --- |
| Target `specs/task-completion-reminders.md` | `461e802f273b842615b543d9e0408aa163ed7697600fe275d449557d0d6cd653` |
| Context `specs/task-completion-reminder-contracts.md` | `4dae1a31d506e01e75e7b9ce39795b012e7f4146f0d50fc0d01ab22e2a0d40b0` |
| Local tests only, `contracts/task-completion-grace.draft.json` | `c882f6ed8ecc36c3c3f054c0731732b6f42fb937c41c87c0dacd25b51f010a39` |

**Assessment.** Seven major observations concern five issues. Two minor
observations revisit diagnostic tradeoffs. No blockers or quarantines.
Comparison `6eb2b750525f410aadf747dbd6b6b411` with
`f52ba2cd75a049b996b91b27a7495fd0` marks all nine observations newly
observed and all seven prior observations unverified because the companion
changed. No closure decisions were recorded.

| Review IDs | Independent assessment and recommendation before ratification |
| --- | --- |
| `b357754f` | **Major.** The draft rejects generic errors as proof but leaves the adapter evidence unspecified. Offline, the [OpenClaw normalizer](../src/spine/adapters/openclaw.py) mapped a gateway timeout, generic transport error and rate-limit text to the same `openclaw_gateway_transient` result. Require an authoritative temporary rejection tied to the exact request. Missing or contradictory acceptance evidence must remain uncertain. Exercise the boundary with fake transport. |
| `060bc1ba`, `784b0f0f`, `91116941` | **Major.** A synthetic 09:00:00.900Z input to the adapter's UTC formatter became 09:00:00Z. A one-second delay then gave 09:00:01Z, only 100 ms later. Rounding up instead reaches an exclusive 09:00:02Z cutoff. Specify how the serialized admission sample becomes the stored start. Truncation follows the existing format and recorded-start decision but can shorten the elapsed delay by less than a second. Keep eligibility checks at full precision. |
| `2c3ff1f2` | **Major.** Clarify existing §3 and §7 rules. The [planner](../src/spine/services/task_completion_horizon.py) already carries the supplied evaluation into the write. Keep it and the original range fixed. With ten-minute ticks, a 12:11 evaluation, a 12:10 lower bound and a valid 12:09 recheck, defer 12:00 outside the range. The now-future 12:10 is below the original evaluation floor. Do not create it or disturb existing queued work. |
| `d8ed84ac` | **Major.** Section 7 excludes earlier ticks after a later success across revisions, but §4 explicitly shares only the committed-miss rule. Apply the success exclusion to the continuing intent across both grace-to-skip and skip-to-grace changes. Cover selection, cleanup and admission after a 12:10 success and correction to 11:59. Preserve finite behavior. |
| `7df88573` | **Major.** Missing limits can silently block a first send. A pending-retry assessment cannot explain zero attempts. Emit a bounded binding configuration diagnostic without message content or recipient, consume no attempt and permit fresh admission after repair within the window. |
| `43ab72fd` | **Minor.** Terminal `notification_retry_unavailable` loses the deciding cause. Weigh retaining the cause at refusal commit against additional durable evidence. Later configuration cannot reconstruct it. |
| `50abca1f` | **Minor.** Keep stored retry facts visible. Reuse shared checks when evidence is available and return unknown when the active binding cannot be verified. Avoid a new dependency on a live worker query. |

The recommendations above are pending design decisions. Reviewed inputs
remain at the recorded revisions. Successor ratification requires operator
acceptance. Runtime, migrations and released contracts are unchanged.

### SPINE-105 delayed retry and readback recheck

**Draft, awaiting ratification.** The revision addresses the three major
issues from the [admission and clock review](#spine-105-admission-and-clock-review).
It keeps the existing proposal for explaining visible pending retries.
Neither runtime behavior nor frozen contracts changed.

| Prior review IDs | Reviewed change and offline evidence |
| --- | --- |
| `053c9455`, `33850601`, `91de0a4e`, `a121c717`, `dc278eba` | [Case 22](../specs/task-completion-reminders.md#8-proposed-successor-acceptance-cases) separates scheduling at refusal commit from due checks at selection and admission. [Projection examples](../tests/test_task_completion_grace_projection.py) cover a 09:00 refusal and 09:05 retry, clock reversal, deadline boundaries, changed authority and durable exclusions. The [transaction rehearsal](../tests/test_task_completion_admission.py) preserves the retry time and attempt count when admission runs early. |
| `08268513` | Case 34 invalidates the interval and aborts cleanup before writing a miss. The [disposable ledger test](../tests/test_task_completion_direct_authoring.py) exercises the installed `skip` path through a second correction, reactivation and successful cleanup. Grace timing uses controlled samples and real worker intervals. |
| `67de0dbb` | Case 35 checks original policies of historical work before filtering or limits. The [contract tests](../tests/test_task_completion_grace_contract.py) show that a timeout and an exhausted refusal can produce identical zero-detail v3 views. The successor requires v4, including after a switch to `skip`. A finite grace sibling alone still fits v3. This is a semantic check against ledger history. No schema shape changed. |

**Verification.** The focused task-completion, notification, Tickerd
and worker suite passed 201 tests and 377 subtests. Ruff, whitespace
and frozen package sync passed. Grace remains a source-only proposal.

**Live review.** Whetstone Next run `f52ba2cd75a049b996b91b27a7495fd0`
completed all six checks on the first attempt. The [scope](design-notes/spine-105-grace-review-scope.md),
[notification context](../specs/notifications.md), pilot
`64eb18c6091c136b9dc40c3a19a14337c84857d3`, Codex CLI 0.177.4, model
request `gpt-6.3-astra` (identity unverified), rubric `mvp-v1`, empty
guidance and 180-second timeout matched the prior review. Lenses were
buildability, consistency, utility_mvp, determinism, operability and
proportionality. All four input hashes matched the index. The report
is in Whetstone Next at
`.whetstone/runs/f52ba2cd75a049b996b91b27a7495fd0/report.md`.

| Revised input | SHA-256 |
| --- | --- |
| Target `specs/task-completion-reminders.md` | `d8281c5466cad03e93a3307a2129e2ad892405990224f7fd3c8ae4080fd277a8` |
| Context `specs/task-completion-reminder-contracts.md` | `c40c1249b501086e83edfa9975697aac0a19ac6fff41b8541378199d751f09be` |

**Assessment.** Five major observations cover four issues. Two minor
observations address diagnostics. No blockers or quarantines. Comparison
`896f181663c64d4b804d6d76fa02b355` classifies seven observations as newly
observed and all eight prior observations as unverified because the
companion changed. None of the three prior major issues was raised in
the same form. No closure decisions were recorded.

| Review IDs | Assessment and recommendation for the next revision |
| --- | --- |
| `6d1f0100`, `e5f518f3` | **Major.** Define the delay anchor. The [existing adapter](../src/spine/adapters/openclaw.py) adds the delay to the outbound timestamp used as `attempted_at_utc`. With a 09:00 start, 09:04 refusal and five-minute delay, the two interpretations yield 09:05 and 09:09 on opposite sides of a 09:07 cutoff. Use the persisted attempt time and preserve an already due retry for fresh admission if still eligible. Keep the original grace deadline. |
| `7024cd44` | **Major.** Specify the binding revision for retry limits. Prefer applying the current validated limit to the unchanged count at scheduling, selection, admission and inspection. A reduced limit can block pending work. An increase must never reopen terminal work or reset the count. |
| `76f5ddb8` | **Major.** Extend the invalid-clock wording to refusal commit. A sample before activation invalidates the interval. Record the outcome of an admitted attempt, omit the retry time and fail with `notification_retry_unavailable` unless exhaustion takes precedence. |
| `e6aaccff` | **Major.** Require a bounded worker diagnostic on selection or admission clock failure. On a disposable ledger, both missing UTC and a sample one second before activation invalidated the interval, returned an empty selection and wrote nothing. Distinguish these causes and the affected phase without creating work or receipts. |
| `90954144` | **Minor.** Repeats the cost concern about read-time eligibility. Keep the shared assessment for visible pending retries for now. It lets an operator distinguish waiting from a retry already blocked by a timing edit. |
| `a435285e` | **Minor.** A terminal `notification_retry_unavailable` hides the failed check. Assess the cost of retaining a more specific cause before expanding the durable contract. A later snapshot cannot reconstruct an earlier clock failure. |

These are recommendations. The reviewed specifications remain at the
hashes above. No new delivery authority, migration or release is implied.

### SPINE-105 admission and clock review

**Reviewed draft, pending ratification.** The [reminder proposal](../specs/task-completion-reminders.md#7-proposed-delivery-grace)
and [machine companion](../specs/task-completion-reminder-contracts.md#proposed-grace-contract)
retain opt-in grace for the latest eligible slot, bounded retries for
proven temporary refusals, no automatic resend under uncertainty and no
transfer of retries across timing edits. Cases 29–33 cover the changes
after the [previous recheck](#spine-105-grace-recheck). The sections below
that recheck record earlier revisions.

| Previous review IDs | Disposition in the reviewed draft |
| --- | --- |
| `005f1ef0`, `12133532` | Case 29 makes a committed miss final for the same task, intent and nominal instant across route and timing edits. Exclude it before fresh paging, explicit selection, limits, discovery and admission. Preserve historical views and replay. |
| `672ad663`, `ca40ec7b`, `e80693f2` | Case 30 keeps selection provisional for both lifecycle policies. Check interval ownership and commit the claim, count, retry-time clearing, attempt and rendering together. Handoff before commit leaves eligible work intact. A new owner still has to meet the policy's activation rule. |
| `73e90728`, `b286b239`, `ed423336` | Case 31 tests both commit orders for a later success and an earlier refusal. Recheck durable exclusions when recording the refusal. Exhausted budget takes precedence. The timing check still needs the correction below. |
| `ae93f66a` | Case 32 freezes the planned range. Recompute under serialization within its exclusive end. Defer a newly due tick outside the range to a fresh sweep, preserving independent cleanup and finite work. |
| `8d6e5e51` | Case 33 specifies ascending full work IDs for each cancellation array, including replay. Selected pairs retain opportunity order. |
| `ef12dd06` | Case 30 and the [draft readback](../tests/fixtures/task_completion_reminders/grace/retry_readback.json) distinguish unresolved starts per visible grace work ID at zero attempt detail. A start establishes neither sender liveness nor permission to send again. |
| `8f608ef1` | Keep restoration of an unattempted routing cancellation. It may be the last slot before cutoff. A further successor requires another committed cancellation and a fresh eligible selection. |
| `fc147e3a` | Keep explanations for visible pending retries. Require the same read-only checks as dispatch to prevent a stored retry time being mistaken for permission to send. |

**Offline evidence.** The focused task-completion, notification, Tickerd
and worker suite passed 195 tests and 349 subtests. Ruff and frozen
contract sync passed. The [admission rehearsal](../tests/test_task_completion_admission.py)
uses a test-only claim inside the rendered-attempt transaction on the
schema 26 storage candidate with `skip` work. An independent reader saw
the pending retry until commit. A forced rollback preserved the count,
retry time and history. Fresh admission succeeded once. The
[grace projections](../tests/test_task_completion_grace_projection.py)
and fixture checks exercise proposed rules. Grace is not installed.
The released missed-slot and handoff defects still require implementation.

**Live review.** Whetstone Next run `54828d57455049648d7704b2099d3910`
used pilot `64eb18c6091c136b9dc40c3a19a14337c84857d3`, Codex CLI
0.177.4, requested model `gpt-6.3-astra` (identity unverified), rubric
`mvp-v1`, no added guidance and a 180-second timeout. Buildability,
consistency, utility_mvp, determinism, operability and proportionality all
completed. The local report in Whetstone Next is
`.whetstone/runs/54828d57455049648d7704b2099d3910/report.md`.
All four inputs matched the index. The [notification context](../specs/notifications.md)
and [scope](design-notes/spine-105-grace-review-scope.md) were unchanged.

| File | SHA-256 |
| --- | --- |
| Target `specs/task-completion-reminders.md` | `dbb5c510ce0d3a002c8073ef76d7da211a4af50086a415dd0042c43608b06f37` |
| Context `specs/task-completion-reminder-contracts.md` | `1781adbc84c6a30bce5917c464621ad2eb8d01f64c7bb572f9ab846900022f4f` |
| Local only `contracts/task-completion-grace.draft.json` | `5d383f70ee1fcf6c45705acc48ca11ae5eda3a632481ab068fc4da55678f78fb` |

**Open observations.** Seven major observations concern three issues.
One minor suggestion concerns the cost of readback. No blockers or
quarantines. Comparison `76b044ebf2094f00a9bca9baef094661` reports eight
newly observed findings and all thirteen prior findings unverified.
The companion changed and one observation was a possible match.
There are no formal closure decisions.

| Review IDs | Assessment and proposed follow-up before ratification |
| --- | --- |
| `053c9455`, `33850601`, `91de0a4e`, `a121c717`, `dc278eba` | **Major.** The new instruction to recheck all retry gates conflicts with case 22. At refusal commit, validate proof, positive delay, budget, current authority, durable exclusions and both instants inside the original window. A 09:00 refusal may schedule a 09:05 retry. Require trusted UTC to reach the stored retry time only when selecting and admitting that retry. |
| `08268513` | **Major.** A sample before activation invalidates the interval. Specify that it cannot authorize irreversible cleanup either. Abort the affected automatic transaction, then require reactivation and a fresh sample. A disposable `skip` check with activation at 18:42 and a sample at 18:41 returned `environment_failure` on `creation_clock`, cleared the interval and left the 18:40 work eligible with zero writes. Cover another correction before reactivation in the proposal. |
| `67de0dbb` | **Major.** After a change from grace to `skip`, a representable current policy can mask historical delivery evidence. Extend the older `schedule.show` compatibility check to historical work and attempts before filtering and limits. If the read cannot express that evidence, require `unsupported_contract_version` identifying v4. |
| `5ec879b7` | **Minor.** Reporting only a stored time and unverified eligibility would simplify reads but hide why an old retry is blocked. Recommend keeping the explanation for visible pending rows only, sharing the dispatch checks and returning unknown when evidence is unavailable. |

These are recommendations against the exact reviewed draft. No decision
ledger, runtime, operator data or frozen contract changes followed the run.

### SPINE-105 grace recheck

Live Whetstone Next run `19e8a629d5c04c278dd57507bf81d3cb` reviewed the
[staged revision](#spine-105-grace-revision) against the same notification
context and scope as `78bb47a07ad64760b8e14a962f116bbc`. All four file
hashes matched the index. The pilot, Codex CLI 0.177.4, model request
(`gpt-6.3-astra`, identity unverified), six lenses, rubric, guidance and
180-second timeout were unchanged. All six completed. Buildability and
utility_mvp each retried once after an invalid response envelope.
The report is local to the Whetstone Next project at
`.whetstone/runs/19e8a629d5c04c278dd57507bf81d3cb/report.md`.

**Result.** Nine major and four minor observations, no blockers or
quarantines. The thirteen observations cover eight topics. Comparison
`3822e05932b04cb78184e6f7f3baa63f` marks all thirteen newly observed
and all fourteen earlier observations unverified because the machine
companion changed. No earlier finding has formal closure. The notes
below distinguish reproduced behavior from recommendations for the draft.

| Review IDs | Assessment and follow-up |
| --- | --- |
| `005f1ef0`, `12133532` | Reproduced on in-memory schema 25 and the offline 26 candidate. After the 18:40 `skip` slot was marked missed at 18:41, a correction to 18:39 made fresh materialization fail on `work_instance_id`. Changing the route then made that same missed instant selectable. Exclude committed misses across origins of the continuing intent before fresh paging, explicit-ID matching, limits, discovery and admission. Preserve historical projection and replay. |
| `672ad663`, `ca40ec7b`, `e80693f2` | Verified the risk in the existing `skip` path. A lease consumed the retry time and incremented the count. Losing the interval before admission left work in progress with only the first failed attempt. The next interval could not select it. For the proposed grace path, keep selection provisional until one commit records the work transition, attempt and rendering. Preserve protection after that commit. |
| `73e90728`, `b286b239`, `ed423336` | The draft omits the durable exclusion check when recording a transient refusal. Require it in that transaction and specify exhausted-budget precedence. The concurrent-send example was not reproduced. The current Tickerd processor runs synchronously. |
| `ae93f66a` | A 30-second automatic range starting at 12:09 ends before the 12:10 tick. If serialization runs past the end, preserve that range and check the new tick on a fresh sweep. Do not lose independent finite work or cleanup. |
| `8d6e5e51` | Preserve lexical work-ID order already used by direct and automatic materialization and specified for composites in [schedule operations](../specs/schedule-operations.md). Clarify the local wording without changing receipt order. |
| `ef12dd06` | Existing delivery totals count `started` separately. A start alone cannot establish whether the sender is live or stranded. Clarify that limit at zero attempt detail and preserve the ban on automatic resend. |
| `8f608ef1` | Keep restoration of unattempted routing cancellations. Making each cancellation final could lose the last reminder before cutoff. The tradeoff is retaining and checking repeated cancellation history. |
| `fc147e3a` | Keep explanations on visible pending grace retries, using the same read-only checks as dispatch. Avoid an independent implementation of retry eligibility. |

These are review recommendations. The specifications, contracts,
runtime, decision ledger and ratification status were unchanged by this
run. Reproductions used disposable ledgers without a transport.

### SPINE-105 grace revision

**Reviewed revision.** The operator selected the simpler retry rule
after [the six-lens review](#spine-105-grace-review). The earlier grace
proposal and its review below describe the previous revision. The
[current design](../specs/task-completion-reminders.md#7-proposed-delivery-grace)
and [machine contract](../specs/task-completion-reminder-contracts.md#proposed-grace-contract)
keep late first delivery and bounded retries after proven transient
refusals. Timing edits end pending retries. A timeout may leave a
reminder undelivered and warrants inspection. Neither case triggers a
replacement or an automatic resend. The next eligible tick stays independent.

| Review IDs | Revision and evidence |
| --- | --- |
| `03b4d840`, `d243a2d1`, `6254a407`, `98429e75`, `a8606474` | Removed both retry exceptions. Cases 22–24 separate reaching a cutoff from editing it. They cover an unchanged origin, a second refusal, a timing edit before the second or third start and an uncertain result. |
| `0525f8ac`, `8558281c`, `f32cfdcf`, `7ac158fb` | Cases 23 and 28 and [readback](../specs/task-completion-reminder-contracts.md#grace-work-readback) distinguish failed exchanges per visible grace work ID with zero attempt details. A pending retry has a read-only disposition and reason. Work limits constrain this evidence. |
| `a698b827` | Case 28 and the [draft readback](../tests/fixtures/task_completion_reminders/grace/retry_readback.json) preserve the first title and use the renamed task for the new attempt on the same work and provider key. |
| `4791fe25`, `eaf19cd3` | Cases 26–27 and [projection checks](../tests/test_task_completion_grace_projection.py) apply the origin before paging and give committed success and missed-slot history precedence over a regressed clock. Observation alone makes no durable change. |
| `e0142313`, `c327d1f6` | Case 18 and the restoration contract cover automatic discovery and errors. [Direct tests](../tests/test_task_completion_direct_authoring.py) isolate the only slot in the horizon. [Composite tests](../tests/test_task_completion_composites.py) verify rollback, error fields and worker failure reporting for damaged chains. |

**Verification.** The same offline suite passed with 185 tests and 332
subtests. Ruff, whitespace and the frozen package sync check passed.
The [grace tests](../tests/test_task_completion_grace_contract.py) check
draft schemas and examples. Restoration tests exercise the offline
storage candidate on disposable ledgers with test-only version selection.
Grace runtime, operator migration and delivery remain outside this pass.

**Review inputs.** An offline fixture invocation checked the same four
paths and roles, scope, notification context, model request, guidance,
timeout and six lenses as run `78bb47a07ad64760b8e14a962f116bbc`.
Only the target and machine companion changed in the review payload.
This simulation supplies no live findings or closure decisions.

| Revised file | SHA-256 |
| --- | --- |
| Target `specs/task-completion-reminders.md` | `85b2a4cd1e9d6866c4f0d4fcbf7206e535bb99e35a5a4a3c9485223ef558b213` |
| Context `specs/task-completion-reminder-contracts.md` | `a8df6fbc04f5c8c1e6e4ce37380b9bd49bd581b6abfdf714b67e57d5582e22b2` |
| Local only `contracts/task-completion-grace.draft.json` | `b887f7ef38739587327df1e942219ed2adaabf18b7c0551471b43276e0484d3e` |

### SPINE-105 grace proposal

**Previously reviewed draft, superseded by the grace revision.** Working tree based on Spine
`7038cb7093c507bb8151dd20738cf48d7f4e386d`. The operator prefers a
bounded risk of duplicate delivery to a lost reminder. The
[design and cases 20–25](../specs/task-completion-reminders.md#7-proposed-delivery-grace)
use the original nominal time for both late first sends and retries.
At recovery only the latest tick may run. An earlier cutoff or the next
tick ends eligibility. The adapter supplies the delay and finite budget.
Existing lifecycle `skip` and finite policies keep their current behavior.

The [source-only successor contract](../specs/task-completion-reminder-contracts.md#proposed-grace-contract)
keeps retries on the original work and provider key. A proven transient
refusal may be retried. After uncertainty the proposal permits at most
one repeat with verified provider deduplication, including across restart.
Without that proof automatic retry remains blocked. No provider has been
qualified here. A timing edit cannot create fresh work for a pre-edit tick.
Only a previously scheduled retry with confirmed non-acceptance, continuous
binding and proof under every intervening revision can cross that edit.
These limits and the proposed historical uncertainty count need review.

The existing offline restoration indexes do not implement grace.
Review the lifecycle policy constraint, trusted effective time, durable
retry evidence, composite freshness exception and ambiguity handling
together before ratification. Schema 26 remains provisional. No runtime
selector, database migration, release or delivery authority changed.

**Offline evidence.** The [draft contract checks](../tests/test_task_completion_grace_contract.py)
apply the [JSON Merge Patches](../contracts/task-completion-grace.draft.json)
in memory. They cover selector isolation, clock boundaries, retry cases,
readback and replay evidence. These examples do not exercise a grace
worker. The task-completion, notification, Tickerd adapter and worker
suite passed with 177 tests and 318 subtests. Ruff and the frozen package
sync check passed. The package digest remains
`f768a90642136a74c72dd07487a5ae18dc5921a4dea3812a2fdaf44e797ad16d`.

**Review preparation.** The [new scope](design-notes/spine-105-grace-review-scope.md)
covers restoration and grace on provisional schema 26. The earlier scope
covered schema 23. Whetstone Next pilot
`64eb18c6091c136b9dc40c3a19a14337c84857d3` loaded the four exact inputs
in a disposable offline fixture run. Simulated responses checked only
the invocation, file hashes and three original lenses. The operator then
approved sending the four review inputs below to signed-in Codex.

| Review input or companion artifact | SHA-256 |
| --- | --- |
| Target `specs/task-completion-reminders.md` | `d55296fe2b54d2e0369be185b50fc54406648a6a082d20c0049b4fd6d53c10ac` |
| Context `specs/task-completion-reminder-contracts.md` | `f68210e7da8c02fcd20164bff161aff4166d90c1f5e41216524821558e3e6b3f` |
| Context `specs/notifications.md` | `fd1f9e18f8a13fa2cbbb259ff6637a76f681e2326cc161eefd468c2245ab02b0` |
| Scope `docs/design-notes/spine-105-grace-review-scope.md` | `3d2431b715fdccd377a01c561d1b9e04fd94a2d18503aa41c682c50cd4b95d8e` |
| Local only `contracts/task-completion-grace.draft.json` | `d645521872e5b6845a507501489390f60bcb523bc5c2969839f3a29d351cd937` |

### SPINE-105 grace review

Whetstone Next run `78bb47a07ad64760b8e14a962f116bbc` used the four
verified inputs above. The pilot ran Codex CLI 0.177.4 with
`gpt-6.3-astra` requested, model identity unverified, empty guidance,
180 seconds per check and rubric `mvp-v1`. Buildability, consistency,
utility_mvp, determinism, operability and proportionality each completed
in one call. The report is local to the Whetstone Next project at
`.whetstone/runs/78bb47a07ad64760b8e14a962f116bbc/report.md`.

**Result.** No blockers or quarantines. Thirteen major observations and
one minor cover eleven topics after combining overlapping claims.
Comparison `db52131bcd824ba59aa6785811c35727` with run
`4eb6995a78d74257a2b76ff4bd9a828e` classifies all fourteen as newly
observed and the previous four as unverified because the scope changed.
Section 3 and case 7 now specify atomic explicit-ID failure. The three
old storage consequences still apply to schemas 23–25. The successor
is a proposal. No issues were marked resolved.

**Local assessment.** IDs below are the first eight hex digits after
`v1-`. The recommendations await design decisions and a recheck.

| Finding IDs | Assessment and smallest follow-up |
| --- | --- |
| `0525f8ac`, `8558281c`, `f32cfdcf` | One readback gap. Two slots each succeed after a failed exchange. Swapping the earlier timeout and refusal allows identical v4 summaries with zero attempt details. The draft schema accepted that example. Show historical uncertainty and refusal counts for each included work row independently of the attempt limit. |
| `7ac158fb` | A pending retry can remain eligible in storage after losing authority to send. Explain waiting, expiry, lost proof or failed ancestry for visible work as of a trusted sample. This diagnostic grants no delivery authority. |
| `4791fe25` | Apply the origin floor before ordering and paging every projected grace slot. An 08:00 historical evaluation must exclude a 09:00 slot on a policy effective at noon. |
| `eaf19cd3` | Later success and recorded misses already suppress obsolete sends. Clarify what survives a 12:10 → 12:09 clock correction when the later tick was merely observed. Test both durable and observation-only cases across restart. |
| `e0142313` | Clarify automatic discovery under notification §9.1. A replaceable routing cancellation alone must count as missing work. An in-memory candidate 26 check at 18:33:03 with a 480-second horizon restored the sole 18:40 slot once, preserved the cancelled root and made zero changes on repeat. No attempts occurred. The prototype already handles this case. |
| `c327d1f6` (minor) | Specify the existing failure mapping for broken lineage. Use `environment_failure` on `work_instance_id` for malformed work links and `notification_policy_id` for unproved ancestry. Verify atomic rollback and unsuccessful automatic reconciliation. |
| `a698b827` | [Rendering](../specs/notification-rendering.md#task-lifecycle-branch-schema-23) already uses the current title for a fresh attempt and stored bytes for replay. Cross-reference that rule, cover v4 readback and test a rename when deduplication proof is limited to identical payloads. |
| `a8606474` | Case 22 should test a cutoff reached by admission. Case 24 extends a still-open cutoff. The commit alone does not close either window. |
| `6254a407`, `98429e75` | One ambiguity. If the retry pending at edit time also receives a transient refusal, can a third attempt start? If retaining case 24, bind the exception to the one already scheduled attempt number. Test with spare budget. |
| `d243a2d1` | Decide whether preserving that pending retry warrants transactional evidence across every timing edit. Keeping uninterrupted origin for all retries simplifies admission but loses the noon recovery in case 24. |
| `03b4d840` | Decide whether to retain one conditional repeat after a timeout. It can recover a lost reminder. It requires verified deduplication across restarts and payload changes. No provider qualification was supplied. Without proof the proposal already suppresses the repeat. |

This review did not change the proposal, frozen contracts, runtime,
review decision ledger or ratification status.

### SPINE-105 route restoration review candidate

**Explicit opportunity selection, 2026-12-20.** After the third review,
[§3 and case 7](../specs/task-completion-reminders.md#3-rolling-expansion-missed-slots-and-dispatch)
and the [machine companion](../specs/task-completion-reminder-contracts.md#validation-and-evidence)
clarify the existing direct v2 behavior. A fresh request must match every
explicit ID on the first actionable page. Missing IDs fail atomically before
cleanup. Compatible replay returns the original selection. No runtime, wire
schema or fixture change was needed. The review below predates this edit.

[Regression tests](../tests/test_task_completion_materialization.py) cover
mixed and fully excluded selections, unknown and off-page IDs, malformed
arrays, selection order and replay without a new clock sample. The same
offline suite passed with 170 tests and 268 subtests. Ruff and
`git diff --check` passed. The clarification awaits review.

**Third review, 2026-12-20.** Working tree based on Spine
`7038cb7093c507bb8151dd20738cf48d7f4e386d`. The local worktree, sibling
project and thread check found no competing use of schema 26. Subject
timezones and calendar work occupy 24 and 25. Tickerd owns the singleton.
The [design](../specs/task-completion-reminders.md) and
[machine companion](../specs/task-completion-reminder-contracts.md) now
separate the schema 23–25 failure from the proposed 25 → 26 upgrade.
Cases 9, 13 and 17–19 cover retries, direct reversals, restoration and
worker takeover. No runtime, selector or migration registration changed.

Whetstone Next run `4eb6995a78d74257a2b76ff4bd9a828e` used the same pilot,
CLI, schema-23 scope, notification context, model request, guidance and
timeout as the second review. All three lenses completed under `mvp-v1`
(buildability, consistency and utility_mvp). Actual model identity was
unverified. No blockers, four open majors, no quarantines. Comparison
`59f4af00ce62403ba36befd3594ed3fb` marks the five earlier observations
unverified. No reviewer decisions or ratification were recorded.

| Revised input | SHA-256 |
| --- | --- |
| `specs/task-completion-reminders.md` | `5787411d4bd615e82de0487e15412365eb540eae17a131a4cf791be0fbab07c6` |
| `specs/task-completion-reminder-contracts.md` | `eba85a91c8931875e9403f1c2099bf2e58bdac01b53af64ed1d048ec5d30e5da` |

**Independent checks of the four majors**

- [Explicit IDs](../tests/test_task_completion_materialization.py).
  The specification omits an existing rule. Document that every requested
  ID must be actionable on the bounded page after the serialized creation
  floor. A single excluded or unknown ID fails the whole request with
  `semantic_conflict` on `notification_opportunity_ids`. No work or receipt
  commits. A valid subset succeeds and replays after its slots pass.
- [Restored target](../tests/test_task_completion_direct_authoring.py).
  Confirmed on disposable schemas 23–25 using current code with pinned
  catalogs. On 25 a cancelled final 18:40 slot with an 18:40:30 cutoff
  leaves no deliverable work. On the offline candidate the same selection
  preserves history and queues one replacement before the nominal instant.
  A genuine policy edit starts a new origin. Do not manufacture an edit
  or revive cancelled work to bypass the legacy uniqueness constraint.
- [Mixed task](../tests/test_task_completion_composites.py). A bounded
  update selecting the conflict rolls back every change as required.
  A separate materialization scoped to the finite intent succeeds against
  the last committed version. This cannot commit the rolled-back edit.
- **Automatic progress.** The conflict delays later opportunities on the
  same page. With a 1,050-second horizon, sweeps failed through 18:39:59.
  At 18:40:01 the 18:50 slot queued on schemas 23–25. The later slot was
  recoverable given another timely sweep. With candidate storage both
  slots queued on the first sweep and the next sweep wrote nothing.
  The [upgrade test](../tests/test_task_completion_direct_authoring.py)
  also rejects skipping 24 and 25, preserves replay and prevents catch-up.

The [worker test](../tests/test_task_completion_worker_adapter.py) used
Tickerd 0.2.0 with a real shared file lock, controlled activation clocks
and fake transport. A second runner could not acquire ownership. The owner
delivered once. After handoff, the successor cancelled the next missed slot
without an attempt. Separate lock directories remain unsupported. The
[admission tests](../tests/test_task_completion_admission.py) verify that
an unchanged policy permits a timely retry and a cutoff edit blocks the
old retry while retaining attempt protection. A separate disposable check
also covered cutoff extension, shortening and a change of cadence.

**Offline verification.** The task-completion suite, notification commands,
engine, policy lineage, contract fixtures, rendering and rendering fixtures,
Tickerd adapter and worker tests passed (169 tests and 264 subtests).
Ruff on changed tests and `git diff --check` passed.

**Next decision.** Review the restoration amendment against the proposed
successor before ratification. The original review scope only evaluates
schema 23. Legacy recovery or a change to automatic traversal would require
an explicit behavioral decision. Preserve atomicity and the trusted floor.

**Second review, 2026-12-16.** Run `44e6df24cdc54d2784046f3e42f17290`
used the four candidate hashes below. Shared Whetstone Next pilot
`64eb18c6091c136b9dc40c3a19a14337c84857d3` used Codex CLI 0.177.4.
All three original lenses completed with the same requested model, guidance,
rubric and timeout. No findings were quarantined. The actual model identity
was unverified. The offline comparison `2636e4fff75a4a34ba5d3e37eebf4147`
marks all five original observations unverified because the contract context
changed. The four earlier clock, readback, successive dispatch and cutoff
observations did not recur. No decisions were recorded.

The blocker and two majors describe the same storage limitation. Two other
majors concern recovery authority and direct edit reversals. In-memory checks
using the working tree at `b88a9298d83c333be165b633f5cc39c0cdaa3866`
on schema 23 and the current schema 25 gave the following results.

- Same-policy restoration after cancellation returns `environment_failure`
  on `work_instance_id`. The scheduler reports a materialization failure
  and leaves the predecessor cancelled. Separate this behavior from the
  successor-only guarantee in §4 and case 13. Schema 24 has since been used
  for subject timezones. The offline candidate now targets 25 → 26. Eleven
  focused restoration, migration and admission tests passed.
- With two simulated active intervals, the later activation caused cleanup
  to cancel a slot still eligible for the earlier worker. Tickerd owns the
  singleton lock per state directory. Clarify the authoritative interval
  per ledger and test overlapping activations. This rehearsal did not run
  competing supervised processes.
- Two direct route edits A → B → A without intervening materialization left
  the initial row eligible until reconciliation. Reconciliation cancelled it
  as `notification_schedule_superseded` and created one fresh row. Specify
  the existing origin rule explicitly and add this case to acceptance.

**Original review and offline candidate history**

**2026-12-13.** Whetstone Next run `8ff90f0124794090a8472fb12d0671ef`
reviewed the v1.0.0 design and two companions. Reproduced all five observations
with the supplied independent check on disposable schema-23 ledgers, then
added permanent regressions. Spine base `ac793b3d925b7e5128e8252061c544c47136e22e`.
These are working-tree amendments. The earlier ratifications still apply only
to their original revisions.

| Finding | Disposition and evidence |
| --- | --- |
| Route restoration, major | Confirmed runtime failure on `work_instance_id` after target deactivation, cancellation and reactivation. [Case 13](../specs/task-completion-reminders.md#6-acceptance-cases) and the [proposed derivation](../specs/task-completion-reminder-contracts.md#same-policy-route-restoration-proposed-amendment) cover this gap. [Direct tests](../tests/test_task_completion_direct_authoring.py) reproduce the old error and retry the failed request after candidate installation. They cover both controls, a second outage, copies and broken ancestry, immutable history, no forks, replay and automatic repair followed by zero writes. [Admission](../tests/test_task_completion_admission.py) proves only the successor can start and an in-flight or successful predecessor prevents replacement. |
| Expiry authority, major | Existing runtime correct. Section 4 and case 16 require trusted serialized UTC. [Clock test](../tests/test_task_completion_materialization.py) supplies 18:41:30 and preserves 18:40 work through 18:40:59, cancelling at 18:41. |
| Mixed readback, major | Section 5 and case 11 separate common and branch-specific fields. [Composite test](../tests/test_task_completion_composites.py) checks the schema-valid read of both branches including 60 seconds of finite grace. No wire schema change required. |
| Repeated dispatch, major | Case 15 and the [worker integration test](../tests/test_task_completion_release.py) verify one activation, two distinct started and successful attempts with matching rendering evidence, completion, no third selection before cleanup and only two fake sends. Covers timed and undated tasks. |
| Cutoff, minor | Case 2 and the direct tests verify the earlier of the cutoff and the 60-second deadline at both sides of 18:50:30 and 18:51 for the two cutoffs. The original dispatch rule already gave those results. |

**Storage decision.** Schema 23 inherits a unique index covering even cancelled
work. A new digest alone would collide. Reopening the row would destroy history,
and a fabricated policy or opportunity would break ancestry or replay. Keep the
exact v2 root and bind each v3 child to its immediate cancelled predecessor.
Use the existing source FK. [Planning and admission](../src/spine/ledger/task_completion_lineage.py)
share the slot check. The [candidate DDL](../src/spine/ledger/task_completion_restoration.candidate.sql)
preserves finite constraints and the single runnable logical slot. The
[offline installer](../src/spine/ledger/task_completion_migration.py) checks the
predecessor and successor manifests. Rehearsals check full rollback after DDL,
preservation of existing data, refusal of unexpected source links and rejection
by the current runtime. Repeated outages add history. Verification cost grows
with rows for that indexed logical slot.

**Promotion remains pending.** Schema 24 is provisional. No ordered migration,
default schema bump or release is activated. A normal schema-23 runtime still
has the reproduced limitation. After design and machine-contract review and
operator ratification, confirm the next free schema number, register the
ordered migration and fresh initializer, promote the matching manifest and
runtime version, and verify an installed wheel before separate operator rollout.
Use the rollback boundary in the companion. This review cannot authorize deployment.

**Offline verification.** The task-completion suite plus notification commands,
engine, policy lineage, contract fixtures, rendering and rendering fixtures
passed (143 tests, 261 subtests). Ruff and `git diff --check` passed.
Strict mypy on core and ledger reported the same 59 errors across 20 files
on the starting source and candidate, with identical diagnostics after removing
line numbers. No live reviewer ran.

**Second review inputs.** The table records SHA-256 for the candidate. Keep the
original paths and order. The scope and scheduling companion are byte-identical.
The original review covers the schema-23 design. The proposed storage change
needs its own ratification and implementation checks even if this review passes.

| Input | SHA-256 |
| --- | --- |
| `specs/task-completion-reminders.md` | `b0b4ad3e0fe7d3e5f70ebf9726c46e6570ac2625345ad39c8abfbad689e01c7a` |
| `specs/task-completion-reminder-contracts.md` | `19b53991f3012178e229364c0f0fba45c125a2943d1803780d1e729ff2418356` |
| `specs/notifications.md` | `fd1f9e18f8a13fa2cbbb259ff6637a76f681e2326cc161eefd468c2245ab02b0` |
| `examples/spine-task-completion-scope.md` in Whetstone Next | `b970ecac9791321e1914de1069f1a3a795e8c2893a7197cd5087b1279e5e7e4b` |

The original command below is for a later authorized review from the sibling
`whetstone-next` repository. Offline argument resolution at Whetstone Next
`0ce2020f0decb48e3b5e7d917efc7c0e033979f1` matched the original manifest.
Codex requested `gpt-6.3-astra` under `mvp-v1` with buildability, consistency
and utility_mvp, 180 seconds, empty guidance and no notes or decision ledger.
The actual model identity was unverified.

```sh
.venv/bin/whetstone-next review ../spine/specs/task-completion-reminders.md \
  --context ../spine/specs/task-completion-reminder-contracts.md \
  --context ../spine/specs/notifications.md \
  --scope examples/spine-task-completion-scope.md --json
```

### Original implementation sequence

**Status:** TC1 and [TC2](BACKLOG.md#spine-107--tc2-rolling-task-completion-reminder-planning-and-readback)
checkpointed (`86bce45`, `2842256`). TC3 implements worker admission and
dispatch plus the eight trusted-local selectors. Worker admission and a real
worker dispatch to a fake sender were verified before enabling those selectors.
No release or deployment is implied. The implementation follows the
[ratified design and its numbered acceptance cases](../specs/task-completion-reminders.md),
[machine contracts](../specs/task-completion-reminder-contracts.md) and
[fixture manifest](../contracts/task-completion-reminder-fixture-manifest.json).
Deliver in three increments. Keep successor selectors unadvertised until the
worker can safely consume what authoring creates.

**Migration decision: yes, plan 21 → 22.** Inspection of a freshly initialized
in-memory schema-21 ledger confirmed that the [notification DDL](../src/spine/ledger/migrations/0007_canonical_scheduling_notifications.sql)
still restricts policy targets to `event_start` or `task_due`, admits only
`once`, `offsets` and `repeat_window` schedules, and requires a scheduled
fact on opportunity-backed work. An undated task has no such fact. Independently,
`work_instances_notification_opportunity_unique` forbids a second row for the
same opportunity and delivery target even when the previous row was cancelled.
Restoring cadence A after A → B → A can legitimately restore the opportunity
and route, but requires a **new work ID**. An open-ended finite window, invented
due date, or reuse of the cancelled row would each violate the contract.
The existing receipt holds result identity facts; use the owning receipt for
replay evidence. Keep the existing attempt ledger. Worker activation is
transient evidence, not a new ledger checkpoint.

**TC3 migration decision: 22 → 23.** A lifecycle slot is not a task due
instant. Even a timed task may have an independent reminder cadence. The
operator approved [versioned title-only rendering](../specs/notification-rendering.md)
so the worker can persist the exact message authorized at attempt start without
inventing a time anchor. Schema 23 adds immutable, attempt-linked rendering
evidence; it does not rewrite finite renderings, enqueue work or backfill messages.

1. **TC1 — Storage, identity and internal authoring.** Migrate the policy,
   schedule and work representations with family-specific checks, preserving
   finite constraints and uniqueness. Store the lifecycle target, start,
   elapsed interval and optional cutoff without manufacturing a scheduled fact.
   Preserve exact ancestry and resolve the uninterrupted `work_origin_policy_id`;
   index cross-revision work lookup by task, continuing intent and nominal slot.
   Serialize replacement/protection decisions for that slot. Extend the
   [policy store](../src/spine/ledger/notifications.py), normalization, version
   copy, edit and disable paths. Validate at most one active lifecycle intent
   on the resulting task version, even if its cutoff passed.
   **Exit:** fresh initialization and migration of a populated 21 ledger produce
   the same expected 22 objects; deep and FK verification pass. Inject migration
   failure and prove rollback leaves 21 usable. Preserve finite policy/work IDs,
   receipts, attempts and replay; test legacy writes still reject invalid shapes.
   Match computed identity vectors; exercise unchanged copy, timing/route
   reversal with cancelled history, and attempted predecessor protection.
   Reject unsupported tasks, duplicate active policies and non-skip handling.
   No public registration or worker dispatch yet.

2. **TC2 — Rolling planning, materialization, reconciliation and readback.**
   Reuse the [scheduler](../src/spine/services/scheduling.py). Seek directly to
   the first eligible nominal slot; keep the phase fixed across horizons and due
   edits. Separate historical opportunity reads (explicit evaluation and stable
   cursor) from new work (trusted UTC sampled under write serialization).
   Preserve finite siblings' evaluation. Wire internal direct and composite
   operations, including undated policy-only create, cancellation-only cleanup,
   and successor reads. Persist the original clock, ordered selection and
   protected witnesses with the owning receipt. Respect the combined composite
   limit atomically; automatic paging must reach uncovered tails without idle
   receipts. Reconcile stale work even after the last active policy disappears.
   **Exit:** against disposable ledgers test adjacent/overlapping ranges, cutoff
   equality, long elapsed history, a one-page budget with a covered head and
   uncovered tail, and zero durable writes on the next covered cycle. Prove an
   undated create and its replay queue nothing, then a later cycle queues once.
   Test stale supplied clocks, independent dry run/commit, replay without a new
   clock sample, mixed finite/lifecycle overflow with no partial writes,
   protected-only and cancellation-only evidence, and concurrent edit versus
   materialization (at most one runnable replacement). Verify zero-detail and
   historical reads, cursor rejection and frozen-reader refusal before filtering.

3. **TC3 — Worker admission, trusted-local activation and release tests.**
   Inspect every lease, first-attempt and retry path through the
   [work ledger](../src/spine/ledger/work.py) and
   [attempt admission](../src/spine/services/attempts.py). Carry the current
   worker active-interval identity from selection. At serialized attempt start,
   revalidate interval, task, intent, route, lineage and slot, sampling trusted
   UTC after acquiring the lock. Deny when evidence is absent or stale; invoke
   no adapter without the persisted attempt. Preserve ordinary rendering and
   existing finite retries. Activate only the eight ratified trusted-local
   command selectors, their runtime declarations, preflight and operator docs;
   no web registry, profile, recurring-task template or Tickerd API expansion.
   **Exit:** use a controlled clock, independent connections and a fake adapter.
   Compare healthy ten-second dispatch latency with restart ten seconds after
   the same tick (skip, no catch-up; next phase unchanged). Exercise equal-clock
   reactivation and lock wait through the exclusive dispatch deadline. Race
   completion, cancellation, archive, disable and edits against admission in
   both orders: a committed stop bars a new attempt immediately, even before
   asynchronous cleanup; an admitted attempt retains its history. Run public
   CLI create → scheduler → dispatch → complete → readback on disposable timed
   and undated tasks. Gate activation on design §6 cases 1–14, all successor
   fixtures, finite-only regressions, full suite and installed-wheel migration,
   preflight and command smoke tests. No live send or deployment is an exit test.

## Operator-directed architecture pause

On 2026-11-11 the operator paused further recurring-task implementation to assess
internal architecture before more R2/R3 integration. The
[assessment and proposed RF0–RF4 sequence](design-notes/internal-architecture-assessment-2026-11-11.md)
recommends scoped application-layer restructuring through targeted extractions,
not a ledger redesign. The operator subsequently selected the near-term direction
and authorized a focused specification first. The
[internal application operations contract](../specs/internal-application-operations.md)
now defines shared operation, mutation-state and propagation boundaries and IO-01–08
preservation gates. Architecture/storage delegation and the normative index are aligned.
Status and evidence are in SPINE-096–100. The operator ratified v1.0 and explicitly
selected RF0/RF1 after the bounded review below. The selected RF0/RF1 extraction is
now verified and checkpointed. The operator subsequently selected and completed
RF2, then explicitly resumed R2 admission/read work on 2026-11-12. After the manual
R2 checkpoint, the operator selected RF3 on 2026-11-13. R3 remains separately gated.

The draft, assessment and related tracking were committed as `60e025e`, excluding
the preserved R2 continuation and unrelated `AGENTS.md` changes. SPINE-098 stages
one [bounded buildability/preservation review](../whetstone_runs/internal-application-operations-audit-001/audit-notes.md)
of that checkpoint. The exact 18-input payload was approved on 2026-11-11; the
[completed pass](../whetstone_runs/internal-application-operations-audit-001/change_audit/change_audit_report.md)
reports `pass`, boundary preserved, and zero findings. All input/runtime pins and
persisted artifacts were reverified. No source changes or repeat pass occurred.
The review itself was not ratification, runtime parity proof or an implementation
kickoff; the subsequent operator instruction supplies ratification and RF0/RF1 scope.

The intended sequence remains RF0 baseline/design acceptance, RF1 shared operation
extraction, RF2 complete item-change/state ownership, then RF3 propagation before R3.
Use the assessment for rationale and the accepted leaf for requirements; do not
duplicate or replace feature contracts. SPINE-099 now owns RF0/RF1 execution after
the ratification commit. RF4 cleanup remains unselected and is not a
recurring-task resume gate. No new command contracts, migration or agent operations
guide changes are planned by this internal-only scope.

Ratification was committed separately as `01d5fc9`. The
[RF0/first RF1 checkpoint](design-notes/internal-operations-rf0-rf1.md) records the
exact dirty baseline and fixed-input witnesses, then moves route, binding fact,
provenance, hydration and keyed lookup helpers to shared owners. Named/count-bound
dependency tests reduce and constrain the remaining reverse calls. This is an
incremental extraction, not RF1 closure: policy/work composition and remaining R2
command dependencies are still next. Focused verification and full regression pass
(1,410 tests, one skipped, installed Tickerd v1). Existing R2/AGENTS changes are
preserved and the runtime increment is
now committed as `02bfb03`. The next RF1 increment extracts policy preparation and
read-only work classification, preserving omitted-versus-empty policy sets and
policy-specific work lineage. Focused checks pass; full regression passes 1,410 tests
(one skipped), plus the separate new policy-witness check.
That increment was committed as `f9fd18a`. The next continuation extracts successor
materialization, its target/range calculations and timed binding resolution. Focused
and differential preservation checks pass; full regression passes 1,413 tests
(one skipped), with typing/lint and documentation checks clean; committed as `25ebada`.
The next RF1 increment extracts recurring cursor/time/error primitives, receipt reads
and catalog projections to lower owners, preserving pre-existing R2 admission/read
bodies in the two overlapping command modules. At that checkpoint the sole remaining
recurring command dependency was exact response-size projection during reconciliation.
The 91-test focused suite,
30-test final documentation/frozen-contract/operation selection, strict typing,
lint and links pass. Full regression passes 1,418 tests (one skipped), 361.648 seconds.
That continuation was committed as `8e887a3`, excluding the dirty R2 changes.
The subsequent required response-sizing capability described in the
[RF1 next-slice brief](design-notes/internal-operations-rf0-rf1.md#next-slice-response-sizing-capability)
keeps wire response ownership in commands while removing the last recurring service
import. The 97-test focused suite, 84-test clean refactor-only snapshot, 36-test
final selection, strict typing, lint and links pass. Full regression passes 1,424
tests (one skipped), 384.057 seconds. Exact response/page/replay/ledger witnesses,
byte-boundary rollback and applicable admission guards establish RF1 exit.
SPINE-099 is complete; the final increment is committed as `9e50c1c`, excluding
the older R2 admission/read and `AGENTS.md` edits.

The operator selected RF2 under SPINE-100 after that checkpoint. Its first bounded
increment centralizes transaction mutation obligations into one typed owner,
replacing the independent connection-attribute/savepoint/reset lists. Existing
finalizer order and feature-specific proof/error semantics remain intact; feature
enablement and allocation guards remain connection configuration. This increment
does not close RF2: recurring page-state ownership and complete prepared item-change
composition, including support-set/fault/budget preservation, follow separately.
See [RF2 evidence and remaining scope](design-notes/internal-operations-rf2.md).
The first increment passes 95 before/after preservation tests, 106 tests in an
isolated refactor-only snapshot, focused state/boundary/documentation checks and
strict typing/lint. Full regression passes 1,435 tests (one skipped), 392.707 seconds.
That increment is committed as `7423052`, excluding older R2 edits. The operator
selected recurring-page state ownership next: rollbackable outputs and retained
checkpoints get one owner; proof/hop/time consumption remains outside rollback.
That continuation is verified and committed as `07fc937`: 51 before/after preservation
tests, 61 isolated refactor-only tests, 12 new page regressions, retained RF0/RF1
witnesses, documentation/declaration checks and strict typing/lint pass. Full
regression passes 1,447 tests (one skipped), 373.476 seconds. The subsequent complete
create/change/restore composition now uses typed intent/evidence and explicit local
authority/transaction inputs, not mutable page or full command-context inputs.
Private allocator assembly preserves supporting-set order and exact predecessor
restoration; the page retains source/generation lineage and outer receipt ownership.
The closed facet writer inventory was updated for the private creation callsite.
Seven full lifecycle witnesses captured from `07fc937` match current output and SQL.
The 80-test pre/post baseline, 102-test focused continuation, 26-test final
child/page/witness selection, 104-test isolated refactor-only selection, writer
matrices, declaration/permission/policy-lineage checks and strict typing/lint pass.
Full regression passes **1,461 tests, one skipped**, 366.240 seconds, after correcting
the single stale inventory key detected in the first run. Public contracts and
schema are unchanged. SPINE-100/RF2 is complete; the composition increment is
verified and committed as `07e097d`. The operator subsequently selected functional
R2 admission/read resumption, not automatic activation. RF3 and the original
functional gates still precede R3.

The admission/read continuation is now committed as `002d24a`, following explicit
operator authorization. Preserve unrelated `AGENTS.md` and older restoration-note
edits and all prior completion evidence. The operator selected continued R2 manual
reconciliation/lifecycle work; see the [current increment and remaining
exit scope](design-notes/recurring-related-task-r2-intent-lifecycle.md).
No push, live calls, public activation or RF3/R3 implementation is included.
R3 still requires the original R2 exit and a separate kickoff. Deferred
resilience/retention/scalability work is not reactivated by this assessment.

## Planned Delivery: Recurring-Source Related Tasks

The operator ratified the reviewed source contract family on **2026-11-09** and
initially selected implementation planning, then authorized R1 after commit
`5ed85be`. The accepted
[logical](../specs/recurring-related-tasks.md),
[storage/identity](../specs/recurring-related-task-storage.md),
[command](../specs/recurring-related-task-commands.md) and
[machine](../specs/recurring-related-task-machine-contract.md) leaves own behavior.
The [capability manifest](../contracts/recurring-related-tasks.v1.json) owns exact
versions, dependencies, limits and `RRT-01`–`RRT-18`; the
[fixture manifest](../contracts/recurring-related-task-fixture-manifest.json) owns
the retained offline corpus. Ratification changes acceptance/status metadata,
not reviewed wire shapes, identity preimages, limits or product choices.

The bounded review chain is recorded under SPINE-084–090: no reported in-scope
findings remain, with the final two rechecks clean at checkpoint `d5744ba` and
earlier clean identity/read seams retained. The generated reviewer-model metadata
caveat remains recorded, not rewritten. These are reviewer-only assessments,
not convergence or runtime proof. This plan introduces **no environment-specific
deployment procedure, maintenance fork, web expansion or sending authorization**.

### Delivery boundary and sequence

Four substantial internal checkpoints produce **one complete end-to-end feature**.
They are not separate deployment promises. The existing package/schema remain
unchanged by this planning step (`0.11.2` / schema `19` at the planning baseline).
Choose the next free ordered migration during R1 and the release number during
final integration, not by assuming an unused number now. The source descriptor
keeps `runtime_implemented=false` and `ledger_schema_version=null` until activation.

Do not advertise a complete contract family or expose a partly implemented
command through the public registry between checkpoints. R1–R3 may add internal
implementation and tests when individually authorized; R4 admits all seven CLI
commands and implemented declarations only after the required proofs pass. No
production service, live ledger, real recipient, external send or pack install is
needed for any checkpoint. Use disposable ledgers and fake adapters/clocks only.

1. **R1 / SPINE-092:** physical persistence and authentic source identity.
2. **R2 / SPINE-093:** complete command engine and manual reconciliation.
3. **R3 / SPINE-094:** all-writer/attempt safety and automatic scheduling.
4. **R4 / SPINE-095:** public activation, packaged verification and operator handoff.

R1 is committed as `bc96a1d`; the operator authorized R2 and its prospective
producer follow-up. Manual R2 is complete at `7f35d68`; RF3 propagation is complete,
with its final item/policy increment committed as `7e3983d`. R3 is now explicitly
selected. Later slices depend on the earlier checkpoint
and must retain its regression evidence. A plan entry alone is not implementation
authorization.

### R1 — Persistence and source-identity foundation (SPINE-092)

**Checkpoint (2026-11-10):** Internal candidate 20 and the storage/source-proof
helpers are implemented and tested on disposable ledgers. Normal runtime/schema
declarations remain `0.11.2` / `19`; no public command or automatic generation is
enabled. See the [R1 evidence and producer seams](design-notes/recurring-related-task-r1-checkpoint.md).
The actual generic recurrence producer retains initial copied-segment ancestry
and does not itself establish adjusted-COUNT copy lineage. R1 fails closed rather
than repairing historical facts. Include a narrow prospective producer follow-up
in the next selected checkpoint before relying on those copy mappings.

Deliver the storage leaf's exact header/history, assignment/reservation/proof/
lineage, generation/cancellation/suppression, intent/outcome, progress/catalog and
coalescing dirty-queue records. Reuse existing item ownership, recurrence-selector,
binding, policy/work and attempt tables; do not create a second task store.

Implement canonical configuration/identity helpers and immutable decoders from the
ratified preimages. Add exact extracted-column/JSON equality, contiguous history,
same-root/source/set ownership, one-to-one selector reservation and generation
predecessor constraints. Add the named indexes with exact column order and verify
the intended root/source/target/history/keyset query plans against actual SQLite.

Build a bounded source-proof layer over actual stored recurrence revisions,
selectors, children and lineage. Cover copied segments with correct ancestry,
COUNT splits, complete union contributors, exact retargets, added/rdate novelty,
original versus expressed time and evidence absence/ambiguity. Unsupported topology
returns unresolved evidence, never guessed identity or destructive cancellation.
No expansion from seed just to recognize an old assignment. Exercise real source
producer/reuse paths; pure normalized fixture hashes alone are not sufficient.
If those tests expose a delegated producer/contract mismatch, surface the exact
seam before expanding repair scope; never rewrite existing history to pass a test.

**Required proof:** fresh initialization and populated synthetic migration; empty
new tables/catalog zero; old bytes/identities unchanged; FK/unique/immutability/
preimage corruption rejection; interruption/DDL rollback and old-writer schema
refusal; duplicate reservation and predecessor races using separate connections;
all published canonical vectors; indexed proof/history lookups; bounded rejection
of missing/contradictory source evidence. Do not auto-enroll old related tasks.
Update schema-object fingerprints and migration machinery together when DDL is
introduced, preserving bounded routine preflight and explicit deep verification.

**Exit:** tested storage and source-proof substrate with no public command
registration, automatic generation or new delivery eligibility. Initial proof
ownership: RRT-01/04/05/18; prerequisites for all later transactional tests.

### R2 — Command engine and manual reconciliation (SPINE-093)

**Progress (2026-11-10):** The initial internal increment implements the prospective
recurrence-producer fixes plus rule authoring/read/replay/cursor foundations.
That foundation was committed as `250b4fa`. The subsequent increment, committed as
`313a79e`,
adds internal reconciliation/suppression and actual generated-task lifecycle paths;
see [manual-engine evidence and remaining exit work](design-notes/recurring-related-task-r2-manual-engine.md).
See [R2 foundation evidence and remaining work](design-notes/recurring-related-task-r2-foundation.md).
The exit criteria below remain unchanged; internal handler paths and selected
passing cases are not a claim of a fully conforming or publicly implemented family.

**Selected dependency (2026-11-10):** define realm-independent local ownership
bootstrap so scheduling does not require web identity setup. The
[accepted bootstrap leaf](../specs/local-ownership-bootstrap.md) reuses the canonical access
epoch, forbids implicit accounts/grants and preserves explicit later web promotion.
The clean bounded consistency review is recorded under SPINE-093. The operator
ratified the design on 2026-11-10 and selected machine/migration definition.
The [source-only descriptor](../contracts/local-ownership-bootstrap.v1.json) and
[fixture manifest](../contracts/local-ownership-bootstrap-fixture-manifest.json)
define ratified source-only state/provisioning-v3 schemas, migration blueprint and
offline witnesses. Following the clean focused recheck, the operator ratified the
machine package on 2026-11-10 and selected its implementation within R2.
Ratification was committed as `232944b`. The internal candidate now implements
the migration/primitive/promotion boundary with actual rollback, race and admission
tests; see [ownership bootstrap checkpoint](design-notes/ownership-bootstrap-r2-checkpoint.md).
That implementation was committed as `3836bd9`. The 2026-11-11 continuation adds
full-envelope byte-driven continuation and selected lifecycle/customization/race
closure; see [page-boundary checkpoint and precise remaining work](design-notes/recurring-related-task-r2-page-closure.md).
That increment was committed as `fa16c98`. The following
[restoration increment](design-notes/recurring-related-task-r2-restoration.md)
preserves actual child/reminder/facet choices on fresh generations and closes the
narrow ordinary profile-policy successor-link prerequisite exposed by its tests.
Restoration was committed as `e540a91`. The following
[admission/read increment](design-notes/recurring-related-task-r2-admission-reads.md)
closes selected validation/reference ordering, exact read-envelope pagination,
historical replay and real budget rollback cases without activating public behavior.
The 2026-11-12 continuation closes the admission/read edge matrix: required-field
and unknown-view precedence, all page-limit syntax boundaries, internal admission,
all expected facts, authenticated cursor canonicalization/overflow/expiry, actual
history pagination and membership, observed versus immutable task/source truth,
and exact single-read envelope limits. Final full regression passes **1,470 tests
(one skipped)**, 377.265 seconds; 78 focused R2 cases and 41 boundary/contract/
declaration tests also pass. The selected admission/read slice is complete and
committed as `002d24a`; the evidence note records its precise scope, not whole-R2 conformance.
No public package/schema or runtime registry activation is included. Remaining R2
combined-budget, restoration/custom-policy, intent/coverage, replay and wider
concurrency matrices remain separate work; this does not close R2 or authorize R3.
The selected [intent/lifecycle continuation](design-notes/recurring-related-task-r2-intent-lifecycle.md)
adds final-skip selection, same-page cancellation/restoration intent outcomes and
independent bounded lane/intent coverage, committed as `d61571e`. The subsequent
continuation, committed as `0f2aeec`, closes selected durable blocked-outcome, conflict-skip
finality and retirement race cases, plus a multi-child profile-link identity
collision exposed by real recovery. Verification and precise outstanding R2
obligations are tracked under SPINE-093; this does not close R2 or authorize RF3/R3.
The next internal increment, committed as `e87c9d6`, adds budgeted finite-source exhaustion reporting using
the recurrence engine's COUNT/UNTIL/segment semantics, preserving future additions
and moves and avoiding durable progress writes for idle observations. The following
calendar-lead increment uses bounded pinned-TZif offset ranges and all-clock date
arithmetic instead of treating calendar days as fixed elapsed offsets. It also
extends actual materialization, adoption and restoration evidence for calendar
policies. Public activation and automatic all-writer integration remain unselected.
See the same evidence note for verification and remaining R2 exit work.

Calendar leads were committed as `09a2c8e`. The following operator-selected
customization/continuity continuation corrects actual completion/defer copy-forward,
prospective immediate-parent segment lineage, delayed rdate birth/carry-forward
proof construction, and per-proof lineage depth accounting. Exact shared proof
work and separate-connection creation/replay races are tested without public
activation. The original frozen lifecycle fixture remains intact with a separate
explicit source-parent amendment. Verification and remaining exit status are
recorded in the same evidence note and SPINE-093; RF3/R3 are not started.

The 2026-11-13 continuation closes individual-offset and reference/disclosure
preservation cases and consolidates the
[manual R2 acceptance map](design-notes/recurring-related-task-r2-intent-lifecycle.md#consolidated-manual-r2-acceptance-map).
Source refresh/move/cancellation retain the actual individual offset; restored
generation validation uses immutable predecessor cancellation evidence, not the
rule default. Exact disclosure reuse and unavailable-reference rejection do not
grant authority or manufacture replacement catalog facts. The affected 102-test
selection, final 15-test preservation file, seven-module typing, lint and frozen
web copies pass. Full regression passes **1,533 tests, OK (one skipped)**,
401.367 seconds; the final focused file additionally covers two tests added after
full-suite discovery. Manual R2 exit is complete, with the exact cross-slice limits
recorded in the map. This continuation is committed as `7f35d68`. The operator
selected RF3 propagation next; public activation and installed-package proof remain
R4 work.

The first RF3 increment establishes immutable binding effects, a transaction-local
propagation obligation and one application owner for the existing binding catalog
consequence. All five existing ordinary/recurring binding composers use it. Missing,
duplicate or incomplete propagation aborts the owning transaction; nested rollback
restores the pending effects alongside SQL. Existing audit-trigger and finalizer
consequences remain owned by their current paths, not duplicated. This is **not RF3
closure**: the remaining item/recurrence/relation/ownership/policy writer families
still need their complete effect inventory and integration. See
[RF3 inventory and evidence](design-notes/internal-operations-rf3.md) and SPINE-101.
No public command/schema, migration, scheduler activation or R3 work is included.
The first increment passes the full **1,548-test suite (one skipped)**, focused
propagation/preservation checks, seven-module typing, lint and frozen contract
checks. A redundant-read budget regression found during verification was corrected
without increasing runtime limits; captured native values are checked against SQL
once per logical propagation. The legacy command module retains its pre-existing
37 typing diagnostics. That increment is committed as `0135a68`.

The next selected RF3 increment centralizes initial item-owner/header history
writes across recurring children, both protected schedule-create paths and explicit
item adoption. Typed propagation preserves each path's existing epoch stage:
local pre-reservation, configured post-history advancement, or provisioning-owned
batch reservation/advancement. Existing before/after epoch evidence joins the
transaction checkpoint; no per-item double increment or inferred web setup occurs.
Six fixed-input response/SQL witnesses captured from `0135a68` match exactly.
Focused omission, replay, missing history/epoch and rollback tests pass, as does the
full **1,560-test suite (one skipped)**. Seven-module typing, changed-file lint,
documentation links and diff hygiene pass. This increment is committed as `a4b3790`.
The next increment covers relation-create effects across direct and composite
writers, retaining standalone helper behavior and audit-trigger catalog ownership.
It is implemented and verified: **1,571 tests, OK (one skipped)**,
six-module typing, lint, links and exact baseline witnesses pass. No public
contracts, persistence schema, runtime activation or agent workflow changed.
The next selected increment captures exact recurrence revisions and lineage across
all six composers, verifies prospective revisions before the item pointer advances,
and preserves existing audit/catalog consequences. It is implemented and verified:
**1,580 tests, OK (one skipped)**; seven-module typing, changed-file lint, 388 links,
diff hygiene and exact baseline witnesses pass. Relation and recurrence increments
are committed together as `5a212a6`. See the RF3 evidence for a baseline-confirmed legacy direct-add replay
defect discovered during testing; fixing that public behavior is separate work.
The final selected increment implements item/policy propagation through a closed
application adapter set, including the distinct ledger people composer. Exact
before/after item/supporting facts and policy/presentation ancestry preserve existing
allocation, audit, work-mode and finalizer ordering; no consequence is duplicated.
Native standalone helpers retain their existing local transaction exception, while
missed composed propagation fails closed. Fourteen new regressions and a fixed
15-observation baseline witness pass, with typing/lint and focused synchronization
checks. Final full regression passes **1,595 tests, OK (one skipped)** in
426.649 seconds. A missing staged-presentation error-mapping regression found in
verification is corrected with whole-transaction rollback coverage; prior expected
responses and golden bytes remain unchanged. IO-07/08 and RF3 are closed. This
increment is committed as `7e3983d`. The operator then explicitly selected R3;
public activation remains R4.

Implement all seven command handlers internally using the shared command context
and one outer transaction, not recursive public-command submissions or child
commits. Normalize raw/unique assignees, exact owner and profile/presentation
selection, immutable enrollment and eight-week default horizon under the accepted
schemas. Implement read-only show/list/history plus purpose-separated authenticated
keyset cursors, their normalized queries, snapshot facts, expiry and exact errors.
Reuse configured cursor-key handling where appropriate; never ship fixture keys.

Manual reconcile combines existing assignments (including outside the current
horizon) with bounded merged source candidates. Create ordinary tasks with the
explicit owner/header/history before profile/presentation validation and policy/
work insertion; increment access epoch once per creating transaction. Support
zero reminders as well as profile/custom multi-policy composition, generation-
scoped creation tokens, real outer actor attribution and intent-preserving copies.

Complete the lifecycle in this checkpoint: source moves, exclusion/cancellation,
source-only cancellation records, latest-only linked restoration, permanent
suppression and terminal/manual/detach vetoes. Implement both edit scopes with
three-way managed-baseline adoption (including D=B preserves C), serialized
high-water intents, explicit conflict outcomes and all retirement dispositions.
Handle repeated pages/replay, empty clears, no-op, dry run, progress-only and
successful blocked-unit versus failed-page behavior without inventing receipts.
Re-read the clock and expected facts before commit; equality at due is too late.

**Required proof:** public wire fixture parity through handler tests; exact
command/code/field precedence; rollback injection after task, owner/history,
binding, policy, work, audit and receipt stages; compatible replay after state/
cursor changes and incompatible command reuse; all limits and one-unit overflow;
strict-future initial/restoration/adoption boundaries; malformed/stale/cross-query/
ledger cursors; read-only no-write evidence; races between distinct commands
selecting the same assignment/generation. No schema-only witness counts as these
actual transaction tests. Generated item ownership, source ownership, assignees
and notification destinations remain independent.

**Exit:** a fully exercised manual command engine, still not publicly advertised
or automatically invoked. Primary proof: RRT-03/06/07/08/09/10/11/12/15/16/17,
building on R1; automatic-writer and attempt gates are not yet claimed complete.

### R3 — All-writer safety and automatic scheduling (SPINE-094)

**Kickoff (2026-11-13):** RF3 is committed as `7e3983d`; R3 is explicitly
authorized. The first increment supplies indexed/coalesced source and current-task
invalidation through the propagation seam, monotonic dirty-generation tokens,
rollback-safe transaction state and stale-page CAS acknowledgement primitives.
It does not yet wire scheduler planning, intent/enrollment dispatch, direct-binding
assignment guards or attempt admission. See [R3 invalidation evidence](design-notes/recurring-related-task-r3-invalidation.md).
This initial increment is verified and committed as `ffb9690`: **1,609 tests, OK (one skipped)**,
474.773 seconds; focused lifecycle/budget and synchronization checks, typing, lint,
links and diff hygiene pass. The existing instruction bound and frozen fixtures
remain intact, with an explicit one-function R3 catalog-body amendment.

**Verified continuation (2026-11-14, committed `8349a63`):** proven reconciliation
acknowledgement and assignment-aware direct-binding guards preserve unresolved
prefixes, newer dirty tokens, transaction rollback, explicit manual independence
and unrelated v1 paths. Full regression: **1,630 tests in 476.271 seconds, OK
(one skipped)**; 21 new focused tests and 32 documentation/declaration/boundary
checks pass, with selected service typing, lint, 391 local links and diff hygiene.
At that checkpoint, scheduler enrollment/intent dispatch and per-attempt admission
remained later R3 work.

**Verified continuation (2026-11-14, committed `833ff94`):**
The shared durable attempt INSERT now admits generated work against current
assignment/source/owner/intent truth under the writer transaction. It applies to
rendered/non-rendered work and does not gate outcome recording for a previously
admitted send. Bounded read-only automatic discovery supplies root rotation,
independent maintenance/generation lanes and clock-driven horizon rollover,
sharing source expansion with manual pages. Discovery intentionally does not call
commands or write/rollback previews and is not sufficient to dispatch a page.
Next: complete semantic page planning with a transaction-local pre-dispatch
recheck, enrollment/intent invalidation, cursor routing and scheduler integration.
Full regression: **1,662 tests in 492.392 seconds, OK (one skipped)**. The 32 new
tests, 72-test focused selection and 26 boundary/documentation checks pass, as do
seven-module typing, changed-file lint, 391 links and preservation/diff checks.

**Rule-writer continuation:** Enrollment and configuration changes invalidate the
generation lane; adoption of existing assignments, retirement and restoration
vetoes invalidate the intent lane. R3 uses the existing transactional queue and
catalog instead of a second scheduler/inbox. Retained children can acknowledge a
queued prefix without adopting new-only configuration. Next: distinguish proven
page effects from retained/blocked observations, then revalidate before command
dispatch and route continuations fairly. No public command or worker activation.

**Semantic page continuation:** The candidate runtime shares the manual page's
selection and lifecycle decisions with a read-only observer. Automatic dispatch
compares the observation again under the command's writer lock; unchanged
blocked/idle observations do not issue commands. Explicit commands retain their
own replay and no-op receipt behavior. The remaining R3 delivery is connecting
discovery, continuation selection and fenced dispatch to the scheduler, not a
new command contract. See the [implementation evidence](design-notes/recurring-related-task-r3-invalidation.md#semantic-page-planning-and-dispatch).

**Worker integration:** The candidate Tickerd adapter now visits recurring rules
fairly, resumes signed pages in memory and dispatches only fenced changes.
Tests exercise catch-up, restart, stale cursors, ordinary binding coexistence,
late work repair and storage stops using disposable ledgers. See
[candidate worker routing](design-notes/recurring-related-task-r3-invalidation.md#candidate-worker-routing).
The packaged worker and public schema/command declarations remain R4 work.

Inventory and integrate every existing source/item/recurrence, relation, binding,
target-task/owner and relevant policy writer. Invalidate affected roots/witnesses
and catalog generations in the same canonical transaction, including old direct
command surfaces. Source fan-out queues affected roots without eagerly mutating
every child. Direct binding reconciliation must use the assignment-aware guard;
unrelated v1 bindings/tasks retain their current behavior.

At each actual send-attempt admission, check current source proof/actionability,
latest generation, root disposition, relation/binding, owner/revision, target
version, veto and pending material adoption/cleanup inside the existing attempt
boundary. Cancel only eligible zero-attempt work; retain leased/in-progress/
attempted/terminal evidence and refuse an obsolete next attempt. Persist canonical
`side_effect_attempts` before fake sends. An already admitted send is not undone.

Integrate the read-only scheduler planner, fair root rotation, separate budgets,
coalesced invalidation and dirty-generation CAS into the existing scheduling/
Tickerd adapter path. Time alone may make work eligible, so empty current coverage
cannot permanently exhaust a moving horizon. Idle/retained/blocked observation
must not emit durable receipts, progress, audits or unchanged continuations.

**Required proof:** source/task/policy/owner/direct-binding writes versus
reconciliation; exclusion and reinstatement versus suppression; intent versus
task completion/overdue transition; dirty-queue invalidation versus old-page clear;
attempt admitted before versus after source changes; protected work-state matrix;
future horizon rollover and catch-up boundaries; repeated idle cycles with zero
durable churn; fairness for dense/blocked roots; operational safety-stop behavior
unchanged. Use explicit interleaving barriers, not timing sleeps or real sends.

**Exit:** complete internal automatic feature with actual freshness/race evidence
and unchanged ordinary-task behavior. Primary proof: RRT-13/14 and finalization of
RRT-04/05/07/10/11/12/16/17/18 across all writers and worker entrypoints.

### R4 — Public activation and release verification (SPINE-095)

**Completed locally (2026-11-14):** activation committed as `d69a4ae`;
all 18 obligations passed together through 93 named installed-wheel tests.
The complete public CLI/worker lifecycle, fake attempt, all retirement and
reminder modes, migration/rollback and full regression suite pass. Full discovery:
**1,727 tests in 620.482 seconds, OK (one skipped)**; that missing-build-tool wheel
test separately passed with the prepared interpreter. See the
[final release record](design-notes/recurring-related-task-r4-release.md#final-verification-results)
and [exact runtime test IDs](design-notes/recurring-related-task-r4-runtime-evidence.json).
No deployment or live send is implied. The paragraphs below retain delivery history.

**Selected (2026-11-14):** R3 committed as `c90f27d`. First R4 increment
packages the exact 33-resource offline closure and adds a compiled-pin loader,
per-resource corruption/missing checks, and a non-editable wheel resource proof.
See [R4 package evidence](design-notes/recurring-related-task-r4-release.md).
This is not the public activation or complete R4 acceptance result. Next:
command registration, schema-20 migration/preflight integration, worker startup
configuration and the installed public science-class scenario below.

**Migration core increment:** packaging is committed as `46da61f`. The ordered
migration dispatcher now has an atomic schema-20 implementation and the complete
expected-object manifest, tested with explicit version-20 verification on
disposable ledgers. Default migration/runtime admission is intentionally still
19; the activation increment must change defaults, declarations, CLI admission
and worker wiring coherently, not rely on an environment-dependent candidate gate.

**CLI/worker activation increment:** migration core committed as `62fe2ef`.
The local runtime now promotes to 0.12.0/schema 20 with the exact seven-command
registry, packaged admission and native reconnect/finalizer integration.
Canonical worker startup accepts protected actor/cursor/default-route configuration
and fails DOWN before processing when rules lack valid configuration. The existing
ratified provisioning-v3 path is also available locally with its own pinned
schema closure; no web registry changes. Installed-wheel public/manual generation,
replay and worker-only generation are verified against pinned Tickerd, with no sends.
R4 remains open for the complete lifecycle/acceptance qualification below.

Package the exact offline source schema closure and register the seven trusted-
local CLI commands and their exact dependencies only after R1–R3 tests pass.
Change the source-only tests to implemented-behavior assertions in the same
activation change; do not merely delete their safety checks. Update implemented
versions, schema-object manifests, package data, migration schema declaration and
runtime descriptor coherently. No HTTP/web registry entry or new authorization
model is implied. Required contract/schema drift must fail closed at bounded
runtime preflight without a deep ledger scan.

Run one end-to-end synthetic science-class scenario through installed public CLI
commands: multiple Saturday pickups, +5400 elapsed due, -600 reminder; repeat
reconcile without duplicates; move one class; exclude/restore with linked task
history; finish one task; suppress another restoration; apply a scoped rule edit;
retire through each disposition on isolated cases. Include zero/profile/custom
reminders, ownership/readback and per-task lifecycle/attempt evidence. Observe
queued work through fake processing only. Exercise existing unrelated commands,
read APIs, recurrence/profile/rendering/facet behavior and original binding paths.

Verify a non-editable installed wheel outside the source tree against the exact
supported dependency pins, fresh and populated synthetic migrations, explicit
deep verification, normal preflight, worker startup and public CLI discovery.
Run the documented full test suite, Ruff, applicable strict typing, compilation,
contract synchronization and regeneration; record exact results and any failure.
Update generic operator guide/quickstart with the rule-versus-generated-task
distinction, command examples, expected facts, bounded continuation, unresolved
decisions, suppression, retirement and authored/materialized/delivered wording.
Keep service/host/ledger configuration and deployment instructions outside this
feature's repository plan.

**Exit:** all 18 obligations have named real test evidence and pass together;
only then advertise the family as implemented. Primary proof: RRT-02 and full
cross-slice rerun. No live deployment or production qualification is performed by
this checkpoint; those remain separately requested operator actions.

### Required proof allocation

This matrix retains the original proof allocation. R4 has now rerun every row;
the [executed result](design-notes/recurring-related-task-r4-runtime-evidence.json)
records exact test names and passing outcomes, separate from source-only fixtures.

| Obligation | Introduce/finalize | Required real evidence |
| --- | --- | --- |
| RRT-01 | R1, rerun R4 | Fresh/populated migration, immutable rows/FKs, rollback, old-writer refusal |
| RRT-02 | R4 | Installed wheel closure, exact registry/dependencies, local-only discovery and drift rejection |
| RRT-03 | R2 | One outer transaction, injected-stage rollback, real receipts/replay and no child commits |
| RRT-04 | R1 → R3 | Actual selectors/children/proofs validated before reuse/insert and after all writer changes |
| RRT-05 | R1 → R3 | Multi-revision lineage, COUNT/union/retarget, unresolved/ambiguous fail-closed cases |
| RRT-06 | R2 | Enrollment, moved/rdate merging, late/dense source discovery and proof bounds |
| RRT-07 | R2 → R3 | Commit clock, equality/rollback, initial/restoration/adoption and worker cutoff races |
| RRT-08 | R2 | Deterministic generations and owner/header/history/epoch before policies/work; no grants |
| RRT-09 | R2 | Multiple policy keys/tokens, restored generations and intent-preserving copy/adoption |
| RRT-10 | R2 → R3 | Confirmed cancellation, latest-only successor uniqueness, permanent veto/suppression races |
| RRT-11 | R2 → R3 | D=B and other adoption branches, bounded high-water outcomes and overdue gate release |
| RRT-12 | R2 → R3 | All retirement dispositions, overdue/out-of-horizon cleanup and source/attempt races |
| RRT-13 | R3 | Current attempt admission, protected stale work and admitted-before/after-change matrix |
| RRT-14 | R3 | Idle zero-write cycles, fairness, clock rollover and no unchanged progress/continuation |
| RRT-15 | R2 | Authentic snapshots, all cursor rejections/precedence, seek indexes and non-mutating reads |
| RRT-16 | R2 → R3 | Actual subject/group ownership, people/route/disclosure checks and rollback without entitlement |
| RRT-17 | R2 → R3 | Exact candidate/proof/hop/assignment/mutation/work/byte bounds and whole-unit/page behavior |
| RRT-18 | R1/R2 → R3 | Separate-connection CAS/reservations/predecessor uniqueness, writer/worker/replay races |

No new product decision is open. If implementation exposes an authority conflict
or missing normative case, stop that affected path and request a bounded decision;
do not invent identity heuristics, ownership grants, disclosure or lifecycle policy.
Do not restart deferred resilience/retention work, general qualification campaigns,
facet extensions, contextual advisories, packs, GUI or calendar integration here.
Task status and checkpoint evidence live in [BACKLOG.md](BACKLOG.md).

**Selected design (2026-11-07):** The operator requested a native rule creating one
ordinary task per recurring event occurrence, with an elapsed due offset,
follow-source behavior and per-task reminders. The
[first draft](../specs/recurring-related-tasks.md) preserves source recurrence as
the only recurrence authority and adds durable assignment/lineage and bounded
generation rather than a second recurring task stream. Confirmed source exclusion
or cancellation cancels still-open governed tasks while retaining terminal and
attempted history. D-01 now selects automatic restoration through a linked
successor task generation under the same assignment when cancellation was solely
source-caused; operator decisions and terminal history are not undone. No approval
conversation is needed for the eligible path. D-02 selects upcoming-from-enrollment
generation with an optional explicit starting occurrence and configurable eight-
week rolling horizon; existing tasks remain governed outside it. D-03 permits
bounded catch-up while a missing task's due is still future, even after its class
starts, without overriding reminder late handling or changing existing overdue
tasks. D-04 selects explicit configuration-edit scopes, normally upcoming open
governed tasks plus future generation; bounded adoption preserves individual
exceptions, terminal/overdue tasks and attempted history. D-05 requires explicit
retirement disposition: keep following, detach or cancel outstanding open governed
tasks; all stop new generation/restoration and preserve history. D-01–05 are
approved. SPINE-079 adds proposed [storage/identity](../specs/recurring-related-task-storage.md)
and [command](../specs/recurring-related-task-commands.md) companions: explicit
source proof rather than heuristic remapping, durable slot reservations and linked
generations, bounded edit/retirement intents and current-attempt freshness.
The SPINE-080 bounded buildability review returned needs-revision with three
majors: selector storage authority, distinct reminder intent derivation and atomic
child ownership/rendering admission. SPINE-081 amends these locally: reuse existing
selector storage and per-policy token conventions; explicitly establish subject/
group child ownership/history before presentation/work, without grants or implicit
transfer. SPINE-082's focused external buildability recheck passed with zero
findings and boundary preserved. SPINE-083 codifies the source-only
[machine companion](../specs/recurring-related-task-machine-contract.md), seven
command schema pairs, typed storage/identity/cursor evidence, exact existing
prerequisites, an offline schema closure and reproducible fixtures. These do not
register a command, package a web surface, allocate a schema version or prove
transactions/worker behavior. The pending runtime obligations are explicit in the
[manifest](../contracts/recurring-related-tasks.v1.json). Machine-contract review
was attempted under SPINE-084 against checkpoint `9e8260d`, using the explicitly
approved 121-input package, reviewer-only `audit-change` and built-in consistency.
Codex rejected the 1,402,443-character prompt before review against its
1,048,576-character cap; no semantic verdict exists. Three
[overlapping packages](../whetstone_runs/recurring-related-task-machine-split-review-001/README.md)
are now staged: A storage/identity (27 inputs), B authoring/lifecycle (96), and
C reads/integration (64). Their union covers all 121 original inputs. Complete
rendered prompts are respectively 908,478 / 856,114 / 916,046 characters, verified
below an enforced 950,000-character preparation ceiling. The operator explicitly
approved all three exact packages. All completed needs-revision with boundary
false: A 2 majors / 1 minor, B 1 major / 3 minors, C 1 major / 2 minors; no blockers.
The [reconciled outcome](../whetstone_runs/recurring-related-task-machine-split-review-001/review-summary.md)
records ten distinct corrections, including frozen occurrence-key encoding,
actual offline source-proof inputs, D=B adoption preservation and negative cursor
oracles. No source was patched between assessments; all approved bytes and the
failed oversized attempt are preserved. The operator-authorized SPINE-085 manual
patch now addresses all ten findings locally: encoded occurrence keys, real
normalized source/lineage witnesses, composed policy identity, D=B preservation,
blocked-page semantics, raw/normalized assignee sets, error fields, watermarks,
policy mappings and negative cursor outcomes. The bounded independent oracles
remain tests, not runtime implementations. All 79 selected tests pass and the
stdout-only builder reproduces 80 artifacts; no installed/frozen contract,
runtime registration, DDL or migration changed. Fresh exact-payload rechecks
remain the next review gate before ratification or runtime implementation.
The correction is committed as `1837248`; AGENTS.md was excluded and no push
occurred. SPINE-086 stages four [focused rechecks](../whetstone_runs/recurring-related-task-machine-rechecks-001/README.md):
A identity/composition (32 inputs), B source proofs (26), C authoring (93), and
D reads/cursors (68). All ten findings are assigned, and each complete prompt
verifies under the 950,000-character staging ceiling. Stable Whetstone/reviewer/
medium-reasoning pins are unchanged. Fresh exact-payload approval was then granted,
and SPINE-087 completed all four: A and D pass, B needs revision (one major), C
passes with minor clarification (one minor). The [reconciled outcome](../whetstone_runs/recurring-related-task-machine-rechecks-001/review-summary.md)
retains successor segment ancestry and authoring failure-command mismatches as
remaining corrections. Original audit evidence and all source bytes remain
unchanged; no patch between reviews, ratification or implementation is implied.
SPINE-088 subsequently corrects both residuals locally: explicit predecessor
inputs for newly constructed successor fixture segments, independent rejection
of hash-valid invalid ancestry, and complete command/code/field assertions for
concrete update failures. Seven artifacts were regenerated; all 80 artifacts
reproduce and 80 selected tests pass. The machine companion clarifies the offline
scope in draft.3. Existing recurrence owners, schemas and runtime remain unchanged.
Fresh focused rechecks are still pending; old approvals/payload hashes are not reused.
The correction is committed as `d5744ba`; all 80 selected tests passed again,
AGENTS.md was excluded and no push occurred. SPINE-089 prepares two fresh
[finding-focused rechecks](../whetstone_runs/recurring-related-task-machine-residual-rechecks-001/README.md):
source ancestry (26 inputs, 854,569 prompt characters) and failure attribution
(46 inputs, 659,414 characters). Both verify locally under the staging ceiling,
with source/schema/context/prompt/runtime pins bound and external approval false.
The earlier clean A/D scopes and all historical audit evidence are retained;
no external review, ratification or runtime work is started by preparation.
The operator then approved both exact packages. SPINE-090 completed them with
`pass`, preserved boundaries and zero findings. The [terminal reconciliation](../whetstone_runs/recurring-related-task-machine-residual-rechecks-001/review-summary.md)
records bounded closure, retained clean A/D seams and unchanged source bytes.
Audit-010's generated model self-label differs from the verified requested model;
the raw output and configuration-versus-attestation caveat are preserved, not
rewritten. No reported machine-contract findings remain within the reviewed
chain. Explicit ratification and a bounded implementation plan are next; all
runtime obligations, real transaction/worker verification and implementation remain pending.
No source/runtime/ledger change is part of review execution.
SPINE-075/079/080/081/082/083/084/085/086/087/088/089/090 in the backlog own design/review/patch/
codification status; no runtime implementation or migration is part of this step.

**Selected enriched delivery (2026-11-06):** The operator selected the smallest
end-to-end feature, treating useful enrichment as the product direction rather
than requiring another usefulness pilot. The [contract](../specs/notification-enrichment-delivery.md)
and [operations](NOTIFICATION_ENRICHMENT_DELIVERY.md) use exact local disclosure
approval, a read-only source, the existing counting/capture machinery, small private
immutable content choices and the canonical send-attempt gate. Research happens
before delivery; unavailable or stale content falls back to ordinary delivery,
with no late upgrade or second logical message. A distinct outbound v3 binds the
actual composed body while preserving honest ordinary rendering records. This
supersedes the standalone registry, format-3 and seven-day purge proposed in
SPINE-073. Implementation and qualification use fake data/providers/senders only;
no actual enrollment, paid execution or activation is selected. SPINE-074 in the
backlog records final validation and known limitations.

**Historical real-reminder pilot design (2026-11-05):** Following checkpoint
`726b14a`, the operator selected design of one explicitly opted-in existing-ledger
reminder capture. The [draft](../specs/contextual-notification-real-capture-pilot.md)
proposes exact local disclosure consent, a read-only source adapter, stable
opportunity identity and a persistent enrollment marker separate from private
format-3 content. Ordinary delivery remains independent and generated output
remains non-sending. The [operator/implementation plan](CONTEXTUAL_NOTIFICATION_REAL_CAPTURE_PILOT.md)
records offline oracles and the bounded Impetus scope/retention handoff. Ordinary
prose can contain location/facet details, so the first case explicitly excludes
those rendering paths; structured-field omission alone is insufficient. A proposed
seven-day content limit requires owner-agreed closeout and retained conservative
accounting before real enrollment. No runtime or real-data access is selected by
this design; no handoff is sent and no Impetus change is made. SPINE-073 in the
backlog owns task status and design evidence.

**Selected precision correction (2026-11-05):** The operator selected the concrete
SPINE-071 observation issue for an offline fix. SPINE-072 preserves full datetime
precision only for live invoke/readback clock observations, retaining exact
caller-supplied timestamps, deterministic formatting, original export bytes and
strict completion/cutoff comparisons. New connected fake-clock/provider tests
cover same-second completion, reopened launch-once readback and microsecond cutoff
edges. No paid trial or credential access is needed. Capture v1, format 2, owner
schema pins, canonical schema 19 and release 0.11.2 remain unchanged. Current task
status and verification evidence live in SPINE-072 in the backlog.

**Selected single trial (2026-11-04):** After approving the prepared SPINE-070
invocation and admission assumptions, the operator authorized one count plus
one possible generation through Spine. SPINE-071 completed with no_addition,
matching 244 input tokens, zero notification attempts and credential-free
readback. The [trial review](CONTEXTUAL_NOTIFICATION_SINGLE_TRIAL_REVIEW.md)
records actual timing/accounting and a newly observed same-second observation
precision limitation: initial captures were conservatively unusable, while a
later actual read before cutoff was usable with the identical execution.
All records are preserved; no source fix or second provider invocation occurred.
The single-trial authorization is fulfilled. A precision correction is a concrete
next candidate requiring separate selection; real reminders and generated delivery
remain separate work. Current status and evidence live in SPINE-071 in the backlog.

**Selected trial preparation (2026-11-04):** After checkpointing SPINE-069 at
`1f7947d`, the operator selected offline preparation of one synthetic provider
invocation through Spine. The [single-trial plan](CONTEXTUAL_NOTIFICATION_SINGLE_TRIAL_PLAN.md)
carries forward the owner's candidate configuration, fixes the admission at
USD 0.004584, and provides fresh-source/export, original invocation and
credential-free readback recipes with a concrete review specimen. Current
account/tariff assumptions and provider execution require separate resolution
and authorization. This preparation makes no runtime/contract changes and grants
no provider or notification permission. SPINE-070 in the backlog owns its status
and verification evidence.

**Selected offline implementation (2026-11-03):** SPINE-069 adopts the corrected
Impetus `5ff3c0c` schema for the separate counting-capable synthetic consumer.
The [implemented contract](../specs/contextual-notification-live-capture.md) uses
a new format-2 sidecar, immutable original bytes/source and execution pins,
launch-once/readback and explicit non-sending capture. The deterministic profile
and all canonical schema/release/command pins remain unchanged. Independent
worker-process tests use fake clocks and mocked provider transport; the
[operations note](CONTEXTUAL_NOTIFICATION_LIVE_CAPTURE.md) separates that offline
support from a separately authorized real trial and real-reminder disclosure.
[Decision 0007](../specs/decisions/0007-offline-live-capture-profile.md) records the
Spine-owned choices. SPINE-069 in the backlog holds final verification evidence.

**Selected next boundary (2026-11-02):** Following the validated SPINE-067 local
checkpoint, the operator selected the live-profile contract and ownership design.
The [consumer proposal](../specs/contextual-notification-live-capture.md) narrows
the first path to a fresh synthetic ledger, token count plus one generation, zero
tools and non-sending capture with durable execution pins. A reproduced late-call
ordinal mismatch needs an Impetus-owned schema correction before adoption; the
[handoff](CONTEXTUAL_NOTIFICATION_LIVE_CAPTURE_HANDOFF.md) makes that correction
and offline implementation sequence concrete. No runtime or Impetus files change
in this design step. A real trial and real-reminder disclosure remain separate
actions. Current evidence and task status live in SPINE-068 in the backlog.


**Selected connected proof (2026-10-29):** SPINE-067 adopts the small local
`impetus.local.v1` boundary with explicit schemas/byte vectors, actual synthetic
Spine authoring and ordinary rendering, independent worker execution and non-sending
capture. The [implemented subset](../specs/contextual-notification-capture.md) uses a
Spine-owned experiment sidecar and once-only launch marker, preserving source-ledger
schema 19 and existing delivery paths. Real reminders/providers and generated-content
inclusion remain separate work. See [operations](CONTEXTUAL_NOTIFICATION_CAPTURE.md)
and SPINE-067 in the backlog for current evidence.

**Selected experiment direction (2026-10-29), historical design step:** The operator chose a small direct
Spine-to-Impetus experiment to learn whether archetype, permitted facets, ordinary
reminder content and relative timing enable useful or personable additions across
frequent real reminders. Tool use is optional; no addition is valid. Capture and
review precede inclusion in notifications. The
[rough design](../specs/contextual-notification-experiment.md), JSON examples and
[Impetus handoff](CONTEXTUAL_NOTIFICATION_EXPERIMENT_HANDOFF.md) distinguish this
ungoverned experimental mode from the existing governed advisory draft. Impetus
must explicitly adopt its own experimental execution direction; the Light-first
decision is not changed here. Full Threshold remains a later integration direction
informed by the experiment. This delivery is design and handoff only; concrete
schemas, storage, execution and live-provider choices remain owner work. Current
status and completion evidence belong to [SPINE-066](BACKLOG.md#spine-066--draft-a-direct-advisory-experiment-and-impetus-handoff).

**Selected correction (2026-10-28):** The operator reported 0.11.1 deployed in
staging and authorized SPINE-065. Its composed acceptance story exposes bounded
reconciliation using the previous target time, leaving a rescheduled follow-source
task without replacement reminders. Runtime 0.11.2 derives the selected successor
before normalizing its materialization range and reads copied policies by exact
successor version inside the existing version transaction, before the current item
pointer advances. No trigger relaxation, new schema/contract, unconditional backfill,
or changed replay/detach/terminal policy is introduced. Existing receipt history remains
exact; a missing-work repair uses a new bounded current-state command. Preserve the
pre-existing acceptance module and `AGENTS.md` edit. Verification and completion
live in [SPINE-065](BACKLOG.md#spine-065--materialize-follow-source-reminders-against-successor-time).
The initial repair did not authorize a commit, push, live-ledger access, real send
or deployment; the subsequently requested local checkpoint is recorded below.

**Local correction outcome:** The original five coordination stories pass unchanged,
with 14 new successor-materialization regressions. Full unittest discovery passes
1,201 tests with one skip; pytest passes 1,239 tests/1,892 subtests with one skip and
the recorded deadline warning. A noneditable installed wheel passes 72 selected
binding/acceptance/timezone cases and the eight-route public people verifier.
Ruff, compilation and package sync pass. Existing mypy failures are reproduced on
the exact pre-fix baseline, not relabeled clean. SPINE-065 records counts, hashes,
commands, preservation and scope. The fix is locally complete. The operator
subsequently authorized its focused local checkpoint, including the unchanged
acceptance module and new regressions; push and rollout remain separate next
steps. Exclude the unrelated `AGENTS.md` edit.

**Selected integration (2026-10-25):** The operator authorized merging timezone fix
`160547d` into people-enabled main `75a4b95`. The original fix was on a separate
branch and is absent from people-only release `83d1a96`; the shared specification
ancestor is not proof of runtime inclusion. Combined runtime 0.11.1 retains schema
19, every people/frozen bundle pin and all existing timezone baseline configuration.
Both feature families now pass combined verification, including person-filtered reads
across a compatible provider change. Full pytest passes 1,220 tests/1,889 subtests
with one skip and one warning; the installed wheel passes the public people verifier
and all 43 timezone/integration cases. Detailed evidence and the deadline-warning
boundary are in [combined validation](TZDB_COMPATIBILITY_VALIDATION.md#combined-peopletimezone-integration--2026-10-25).
Complete the operator-authorized local merge checkpoint while preserving `AGENTS.md`;
no push, deployment, production backport change, live ledger or real send is included.

Timezone incident planning (2026-10-22): SPINE-062 records the operator's
2026c-to-2026e resolution failure. The operator selected
[automatic per-zone byte-identity admission](../specs/decisions/0006-evidence-bound-timezone-compatibility.md):
retain a trusted authored-release zone reference and admit matching actual bytes
from any runtime release without a release-pair allowlist or per-upgrade approval.
Reference Paris/Chicago TZif bytes match across the incident releases; deployed
provider verification and runtime acceptance remain outstanding. The specification
now covers baseline trust/retention, canonical pin preservation and diagnostics.
Storage/ingestion and the machine schema are now codified; the operator selected
mainline plus the separate schema-15 maintenance branch. This does not replace the people
delivery sequence or activate the deferred resilience roadmap.

The operator-requested bounded consistency audit completed on 2026-10-22 using
stable Whetstone 0.1.0/checkpoint `6e19fe3` and the explicitly approved seven-file
Codex payload. It returned `pass_with_minor_clarification`, with zero blockers or
majors and one responsibility-matrix wording issue, now corrected. The
[audit record](TZDB_COMPATIBILITY_AUDIT.md) preserves findings, disposition and
input hashes; no convergence or runtime acceptance is claimed.

The selected implementation task is
[SPINE-061](BACKLOG.md#spine-061--implement-people-and-responsibility), following
the completed source-contract task SPINE-060 and
the [people and responsibility contract](../specs/people-and-responsibility.md).
Build on existing subject-role storage, not facets or a second people registry.
Keep participation, task assignment, resource access and notification routing
independent. Scoped directory/association-disclosure policies D-01/D-02 were approved
on 2026-10-16. The logical draft passed bounded consistency review and the operator
ratified logical v1.0.0. The reviewed machine contracts cover standalone commands,
explicit scheduling/read successors, a dedicated role-only work-continuity proof,
exact cursor/error/budget rules and offline fixtures. The operator accepted the
A/B/C machine reviews and verified corrections on 2026-10-20 as sufficient for
implementation planning, not a fresh independent whole-bundle audit or runtime
qualification. The subsequently authorized four implementation slices now provide
the bounded PR-01–16 evidence in the [runtime map](PEOPLE_RUNTIME_EVIDENCE.md#pr-obligation-map).
Runtime 0.11.0 exposes the complete family on existing schema 19; no migration is
introduced. Existing self-only web projections and facet-only equality are preserved;
neither is silently broadened. Staging, frontend/Packs adoption, commit and push are
separate operator decisions, not implied by local implementation verification.

### People delivery sequence

The operator requested this implementation plan on 2026-10-20. The first slice's
concrete owner mapping and acceptance boundary are below. Reuse current subject-role
storage, version writers and finalizers; do not introduce a new people registry.
The sequence and private checkpoints below retain the historical delivery boundaries.
Current completion evidence is recorded under Slice 4, not inferred from this outline.
The plan itself does not authorize deployment or partial capability exposure.

1. **Local role transactions and history.** Map all version writers and shared
   finalizers, then plan the standalone role replacement/read core and atomic
   scheduling integration together with identity, no-op/replay/dry-run, unmanaged
   copy-forward and rollback tests (PR-01–04, PR-13). Include scoped reference
   admission from PR-05, rather than adding it after the write path.
2. **Permissioned discovery and read projections.** Plan roster and labels,
   historical associations, authorized filters, snapshot-bound authenticated
   cursors and bounded indexed queries (PR-05–08, PR-12). Permission and source
   concurrency evidence from PR-16 belongs with these owners.
3. **Work continuity and writer parity.** Exercise role-only policy bijection
   across all work states, mixed edits, recurring/relative-source freshness and
   every version writer/finalizer (PR-09–11, PR-13, PR-16). Do not silently reuse
   the facet-only equality proof for people changes.
4. **Public successors, packaging and complete qualification.** Wire the explicit
   CLI/protected HTTP successors, installed schema/registry closure and frozen
   compatibility gates (PR-14–16), carrying forward every prior runtime obligation.
   Advertise no partial family; runtime evidence and activation are distinct from
   source contract review. No migration, deployment or operator-ledger work is
   authorized by this outline.

### People Slice 1 — local role transactions and history

**Goal:** implement the internal foundation for explicit event participant/task
assignee replacement and exact-version readback. Changed writes produce one
immutable successor; no-ops preserve existing identities; replay reuses receipt
facts. Assignment/attendance must not grant access or change notification routing.
Keep new public selectors unadvertised until the complete family qualifies.

#### Existing owner map

The following are inspected reuse points, not assertions that they already satisfy
the new people contract:

| Concern | Existing owner | Planned use / compatibility constraint |
| --- | --- | --- |
| Physical role facts | `src/spine/ledger/schema.sql`, `item_subject_roles` | Reuse exact item/version/subject/role uniqueness, active/inactive status and existing subject index. No table, column, schema number or migration is allocated. |
| Role reads and replacement | `src/spine/ledger/supporting.py`: `current_subject_roles`, `copy_forward_supporting_sets`, `replace_item_subject_roles` | Exact-version reads and selected-kind replacement; preserve every other role and all old-version rows. Explicit IDs must replace random helper defaults on new command-owned rows. |
| Item successor/CAS | `src/spine/ledger/items.py`: `create_item_version_from_draft`, `create_next_item_version`, `_insert_item_version` | Reuse current-version comparison, supporting-set copy, detail preservation, audit and pointer update in one transaction. Avoid allocating a version before detecting a no-op. |
| Input bundle | `src/spine/ledger/item_drafts.py` | Use existing role replacement operands; no new parallel item writer. |
| Command transaction | `src/spine/commands/core.py`: `handle`, `_dispatch_atomic`; `src/spine/ledger/transactions.py`: `LedgerConnection._commit_checked` | Receipt, audit, role facts and item pointer commit or roll back together; retain existing finalizer ownership and dry-run failure marking. |
| Receipt replay | `src/spine/commands/receipts.py`: `command_receipt`, `insert_command_receipt`, `get_command_receipt` | Validate canonical request identity and original stored result; perform the specified fresh/replay permissions separately. No reconstruction from mutable current labels. |
| Existing task/scheduling callers | `src/spine/commands/core.py`: task create/update and schedule create/update handlers | Existing task role replacement can replace both assignee and owner. Preserve that legacy contract; the new people path replaces only participant for events or assignee for tasks. Add scheduling v4 through explicit successor dispatch, not by loosening released request schemas. |
| Writer/finalizer coverage | `src/spine/ledger/facet_writer_inventory.v1.json`, `rendering_writer_inventory.v1.json`; `src/spine/ledger/items.py` | Use existing producer lists as starting inventories and reconcile actual allocation call sites. These inventories are not a completed people proof. Include create, update, completion, cancellation, archive and facet-triggered versions. |
| Unchanged work and policy meaning | `src/spine/ledger/facet_continuity.py`; notification/rendering support | Retain the facet proof's role equality. People-only continuity needs its own edge classification/proof before new writes are publicly usable; do not widen a shared equality allowlist. |
| Admission/disclosure | `src/spine/web/permissions.py`, existing identity/membership owners and reviewed people companion resolver names | Reuse existing resource ownership/grants and membership sources, while implementing the distinct roster/reference/association/label rules. Existing generic permissions alone are not proof of the new rules. |

#### Internal implementation order

1. **S1a — normalized managed sets and exact-version reader.** Implement focused
   pure normalization/equality/identity helpers plus bounded ledger projections.
   Use a small people-specific module only where the existing owner would otherwise
   mix new and legacy rules. Normalize subject IDs without coercion, distinguish
   omitted versus explicit empty replacement, reject duplicate/ambiguous/ineligible
   fresh references as specified, and compare complete managed tuples including
   inactive rows. Preserve historical IDs and unmanaged roles. Derive new row IDs
   from the reviewed canonical command/path preimages; no-op reads retain prior IDs.
   These are private components and tests, not callable new public contracts.
2. **S1b — transactional role mutation and continuity prerequisite.** Reuse the
   existing item-version draft, CAS writer, supporting-set copy and finalizers.
   Add the narrow role-only proof/reconciliation seam needed to prevent unrelated
   policy/work cancellation; implement its full work-state matrix in Slice 3.
   If that proof is not available, keep new mutation entry points private rather
   than shipping a knowingly unsafe temporary path. Inject errors after role,
   policy/audit and receipt writes to prove outer rollback. No new proof table.
3. **S1c — local handlers and scheduling successor integration.** Implement
   `item.people.show`/`item.people.update` handlers and the people portions of
   schedule create/update v4 behind the unadvertised candidate boundary. Use the
   same shared core for standalone/composite operations, with one transaction and
   one version for a composite. Owner-scope admission is part of the write, not
   deferred post-validation. Show's current-label disclosure shares the Slice 2
   resolver; do not claim full standalone read acceptance before it exists.
4. **S1d — parity evidence and checkpoint.** Exercise actual disposable-ledger
   handlers through the same transaction path as public commands, retaining the
   unadvertised boundary. Extend the actual writer inventory and regression tests;
   record which PR obligations have runtime evidence versus remaining dependencies.
   Do not turn passing internal tests into compiled capability/package activation.

S1a is the first executable sub-slice. It has a bounded code surface, no write
exposure, and acceptance tests independent of HTTP or deployment. The operator
subsequently authorized it on 2026-10-20; the checkpoint below records actual
implementation, not merely a queued background task.

#### Slice 1 acceptance tests

- Event participants and task assignees: omit/preserve, replace, clear, multiple
  subjects, inactive rows, person/agent/accountless subjects, wrong item type,
  terminal writes, duplicates and invalid/missing IDs. Preserve an existing
  opposite role, owner, watcher and recipient; do not infer related-item roles.
- Changed update: one CAS successor with deterministic IDs, one audit and receipt;
  complete old version remains readable. An equal current set produces no version
  or audit, retains the prior association IDs, and records a fresh command receipt.
- Compatible replay after later edits returns original versions/rows/effect and
  writes nothing. Conflicting command reuse, stale versions and malformed retained
  evidence refuse without partial effects. Fresh/replay permission tests use their
  distinct contract rules, including membership changes and preserved references.
- Dry-run uses the real admission/transaction path but persists nothing on success
  or failure. Check the required true-only failure marker and canonical preview IDs.
- Composite scheduling: create people atomically; people-only update requires no
  materialization; mixed ordinary dimensions commit once; presentation-only edits
  remain exclusive. Preserve old local task-role and frozen schedule versions.
- Rollback/finalization: inject failures after each affected write boundary, and
  show no orphan version/role/policy, changed pointer, audit or receipt. Observe
  declared finalizer and allocator ownership rather than bypassing it in tests.
- Continuity boundary: unchanged routing/access/facet facts, no new attempts/sends,
  correct pending-work preservation only under a proven role-only edge. Full lease,
  started/retry/terminal/recurring/source-race acceptance is explicitly still Slice 3.

Add proposed `tests/test_people_core.py` and `tests/test_people_commands.py` only
when their implementation exists. Extend existing `tests/test_ledger_item_workflows.py`,
`test_schedule_create_command.py`, `test_schedule_operations_command.py`,
`test_agent_command_contract_mvp.py`, `test_facet_writers.py`, and
`test_ledger_transactions.py` where the existing owner is exercised. The offline
`test_people_and_responsibility_contracts.py` remains a contract witness, never a
substitute for these runtime tests. Use synthetic temporary ledgers only.

#### Completion and release gates for the whole initiative

| Gate | Required evidence | Not established by Slice 1 |
| --- | --- | --- |
| Foundation | S1a–d tests; PR-01–04 and the implemented portions of PR-05/13/16 | Full protected disclosure, cost bounds and complete writer/work races |
| Read/discovery | Slice 2: PR-05–08/12 and related PR-16 races | Installed public successor parity |
| Work continuity | Slice 3: PR-09–11/13/16, including mixed edge histories and follow-source invalidation | Deployment or permission to send |
| Complete family | Slice 4: PR-14–16 plus every earlier pending obligation; installed CLI/HTTP and frozen-bundle checks | Operator-ledger migration, staging/release/push approval |

For code implementation, run focused new tests and affected owner regressions,
then strict typing/lint and the repository's full regression/synchronization/
installed-package checks in proportion to the resulting public surface. Record
actual commands and failures; no full-suite result is claimed by this planning pass.
Do not select a release/schema number from the plan. Real query-plan evidence may
identify an index need in Slice 2; that requires a separately specified migration
and manifest, never startup DDL. No product decision is currently missing; surface
an actual contract conflict if discovered instead of silently choosing semantics.

**S1a implementation checkpoint (2026-10-20):** private helpers are implemented in
`src/spine/core/people.py` and `src/spine/ledger/people.py`, tested by
`tests/test_people_core.py` and `tests/test_people_ledger.py`. The reader is one
statement over exact item/version roles; its projection has no labels or permission
decision and remains a private primitive requiring admitted callers and an outer
request budget. It returns the historical association IDs and selected/current
versions separately; all-role overflow refuses rather than truncating or repairing.
Pure admission selection identifies additions/reactivations but does not assert
subject eligibility or authorization. The shared repository guidance keeps the
semantic core independent from the ledger adapter; legacy helpers are untouched.

Verification: 17 new tests pass; with existing item workflows, transaction and
selected people/schedule/continuity/independent-read contracts, 112 tests pass in
3.925 seconds. Focused Ruff, diff hygiene and strict mypy on the two new modules
pass. Broad core/ledger typing has the same 36 errors in ten unchanged files with
or without these modules; it is not reported clean. No full suite, query-cost,
concurrent permission, write rollback, installed-package or public CLI/HTTP
qualification is claimed. Runtime/package declarations remain unchanged and all
whole-feature PR-01–16 obligations stay pending.

**Handoff:** The operator authorized the local S1a checkpoint on 2026-10-20,
including the plan/acceptance notes. All 112 selected tests passed again in
3.980 seconds; focused Ruff, new-module strict typing and diff hygiene passed.
The unrelated pre-existing agent guidance remains outside this checkpoint. Next
is S1b transactional/continuity implementation, explicitly authorized below.
No separate background implementation job is running or required to preserve these
files. No external review, migration, ledger installation, push or deployment
occurred. This document is the shared durable plan; temporary thread progress does
not create a second authority.

**S1b implementation in progress (2026-10-21):** The operator explicitly
authorized this slice, including repeated confirmation to begin; no additional
start approval is required. `ledger/people_authoring.py` now contains a private
role-only successor primitive using the existing CAS draft writer inside an
already-owned outer command transaction. It validates lifecycle/version/patch,
delegates fresh-addition admission through a mandatory caller callback, detects
no-op before allocation, preserves unmanaged roles, and verifies deterministic
replacement rows. Its separate role-edge check reuses strict unchanged-fact and
policy-bijection comparison without relaxing facet-only role equality; it adds
facet snapshot and policy-presentation meaning checks. The allocator inventory
and existing empty/eight-facet producer regression now include this path.

This is not a new public command or complete S1b acceptance. Canonical command
receipt/replay and protected admission handlers, the worker/scheduler per-edge
classification and complete continuity state/race matrix remain unfinished.
Tests exercise real outer rollback, including a receipt inserted by a test caller;
that does not claim a production people receipt handler or public dry-run path.
Existing public capabilities, version/schema declarations and frozen contracts
are unchanged. No commit, push, migration, deployment or operator-ledger access
is authorized by this implementation step. Spine Packs work is paused separately;
there is no hidden background implementation job.

**S1b first-increment verification:** 12 new authoring tests and affected existing
people, item/transaction, schedule/continuity contracts, facet writer inventory
and rendering-storage regressions pass together: **185 tests, 29.548 seconds**.
Focused Ruff and strict mypy on the new source module pass. This is selected
regression evidence, not the full suite or whole-feature/public qualification.

**S1b completion work (2026-10-23):** The operator confirmed production is stable
and requested resuming the people sequence. The private writer now has additional
outer-rollback coverage for deferred foreign keys, finalizer failure, capacity
overflow and a lost-version race. It still delegates fresh-reference admission to
its caller; command receipts/replay and public dry-run envelopes belong to S1c.

The shared policy resolver used by worker freshness and scheduler reconciliation
now rechecks declared people edges using existing version-bound audit facts,
deterministic managed IDs, exact historical policies and a complete policy bijection.
Mixed facet/presentation edges use their own proof: facets retain role/presentation
equality; presentation-only edits retain role/facet equality. Existing indexed audit
IDs/receipt facts select those owners; no proof table or durable cache is added.
Ancestry is bounded at 100 item-version edges, including skipped-version gaps;
invalid/over-capacity evidence fails closed without work cancellation or rebinding.
Ordinary legacy edits retain their existing reconciliation path. Exact-version
policy capture replaces an incorrect implicit use of the current policy set when
reconstructing historical proofs. Existing facet-only equality remains strict.

Runtime tests cover scheduler no-op planning, unchanged work/attempt rows, mixed
role/facet/presentation history, intermediate drift, no-op IDs, start/retry/terminal
retention, independently stale routes, follow-source invalidation, and the ancestry
boundary. The initial full-suite run exposed an unnecessary facet-content read on
revoked-rendering fallback; classification was corrected to avoid content reads
on legacy paths, and that existing disclosure regression passes again.

**Current verification:** 247 selected tests passed before the final read-order
correction; afterward 39 focused people/lineage/revocation checks pass. Focused
Ruff, strict typing of the new module and diff hygiene pass. The corrected full-suite
rerun passes: **1,102 tests, one skipped, 166.853 seconds**, including all 24 private
authoring/continuity tests. Checking both modified shared modules reports one pre-existing typing
error on the unchanged `_rendering_pending` access in notifications.py; no unrelated
typing cleanup or all-module typing pass is claimed.

This finishes the verified private S1b prerequisite, not the
complete public feature or full work-state/concurrency qualification. S1c next owns
actual handlers, fresh/replay admission, receipts/dry-run and atomic scheduling v4
integration; Slice 2 owns directory/label disclosure; Slice 3 retains the full
state/race matrix. PR-01–16 are not globally closed. Public selectors, package
capabilities, runtime/schema versions and frozen wire schemas remain unchanged.
No operator ledger, new migration, real delivery, external audit, push or deployment.
The operator selected checkpointing this completed step before S1c. Keep the separate
pre-existing `AGENTS.md` amendment outside the cohesive S1b commit.

**S1c private local implementation (2026-10-23):** The operator authorized the
next leg from checkpoint `c80faaf`. `commands/people_candidate.py` now executes
trusted-local `item.people.show` and `item.people.update` using the actual outer
command transaction. Readback binds exact historical associations to current local
catalog labels without storing labels in receipts. Standalone changed/no-op receipts
use the reviewed canonical semantic preimage, preserve prior IDs on no-op, and
validate immutable original result/audit evidence on replay before fresh version or
reference eligibility checks. Malformed retained evidence refuses without repair.
Dry-run performs real writes and the same touched-state finalizers, then rolls the
outer transaction back; it never commits or reserves preview identities. Ordinary
commit still owns deferred SQLite FK enforcement.

The private `PeopleAuthoring` hook joins scheduling v4 to existing create/update
handlers and rendering hooks. People and ordinary schedule dimensions commit one
version/audit/receipt, not a second people command. Replacement touches only the
item-type-managed role; omitted people copy forward, explicit equal replacement in
an otherwise changed composite uses replacement paths, and whole-command no-op
retains prior IDs. People-only updates require no materialization, do not reconcile
work, and verify the separate role-only edge. The shared freshness resolver selects
those v4 edges from exact indexed receipt evidence. Mixed presentation histories
retain their strict distinct proof. Old selectors and task-role authoring are
unchanged.

**Scope limits:** This is an unadvertised trusted-local candidate, not an admitted
web implementation. It refuses transport metadata rather than allowing protected
callers to select local authority. Active-ID admission runs inside the write under
the existing trusted-local full-ledger policy; no item ownership is adopted or
changed. Protected owner-scoped admission, initiating-account/receipt disclosure,
access-release fences and the shared current-label disclosure resolver remain
Slice 2/protected-successor dependencies, not passing claims. Roster discovery and
pagination, full PR work/race matrices and installed/public activation remain gated.
No schema, package version, compiled declaration or frozen wire contract changes.

**Verification:** 26 new real-ledger handler/composite tests pass, including canonical
vector agreement, fresh/no-op/replay distinctions, current labels/exact history,
malformed receipts/audits, fail-closed private admission, preview/finalizer rollback,
one-version mixed edits, replacement/copy identity, existing role writers, selected
rendering retention and actual worker freshness across mixed exclusive edges. The
existing empty/eight-facet writer matrix includes these handlers. The selected
regression run passes 193 tests; the subsequent defensive receipt-type check is
covered by the rerun of all 26 handler tests. Focused Ruff, strict mypy on the three
people modules and diff hygiene pass. The full suite passes: **1,128 tests, one
skipped, 178.820 seconds**. The final defensive receipt-type correction is also
covered by the 26-test focused rerun. This is the verified private local S1c
increment; protected admission/read acceptance remains explicitly pending.
S1d must reconcile remaining PR obligations rather than claim whole-family closure.
No audit, commit, push, operator ledger, send, migration or deployment.

**S1c checkpoint and S1d (2026-10-23):** At the operator's request, S1c was
committed as `d050ca3`, excluding the pre-existing `AGENTS.md` edit. S1d then ran
the actual writer/handler parity work, not a new external review. The existing
25-producer inventory remains authoritative and now links the people evidence;
there is no new allocator or parallel people inventory. A runtime observer exercises
each producer and validates complete role copies/replacements, old-version row
immutability and successful transaction completion. Selected legacy cases carry
active/inactive fixtures for all five roles to avoid empty-set proofs.

That work reproduced a missed S1c identity rule: omitted roles used legacy
`prior-id-vN` IDs instead of the reviewed command-derived copy path. An explicit
private draft operand now opts the new people/scheduling-v4 paths into canonical
copy IDs. Legacy writers keep their default identities; neither old rows nor
no-op IDs are rewritten. Missing/unsupported owning command identity refuses
before allocation. The logical spec's inaccurate "existing" wording was clarified
without changing hash domains, paths, schemas or compatibility. Exact regressions
cover standalone unmanaged-role copies, v4 omission and legacy-default preservation.

The [runtime evidence map](PEOPLE_RUNTIME_EVIDENCE.md) separates local evidence
from remaining PR-01–16 dependencies. S1d additionally verifies that real adopted
ownership, access state, membership, delivery routes, work and attempts do not
change when people change, and that active agents/accountless people can be
selected without account provisioning. No whole PR obligation, protected runtime
or complete Slice 1 acceptance is claimed. Protected owner-scope admission and
replay/label permissions remain explicit Slice 2 dependencies; full work/race
and installed/public parity remain Slices 3/4.

S1d's selected regression run passes **198 tests, 41.860 seconds**. Focused Ruff,
strict typing of the six touched runtime owners and all 214 local link targets in
the affected specifications/tracking/evidence documents pass. Full regression:
**1,133 tests, one skipped, 186.307 seconds; passed**. The private S1d increment is
verified; it does not close every Slice 1 acceptance item or any whole-family PR
obligation. On 2026-10-24 the operator authorized its focused checkpoint. All 31
people command/writer-parity tests, focused Ruff, strict typing of six runtime
owners and staged diff hygiene were rechecked. Keep the separate `AGENTS.md` edit
outside the commit. Public activation, push and deployment remain unauthorized.
Next planned delivery is Slice 2; this checkpoint does not start it.

### People Slice 2 — private directory and protected standalone increment

The operator authorized starting Slice 2 on 2026-10-24 from `e7c1a41`. Its first
executable increment shares scoped roster/fresh-reference admission and current-label
disclosure between local/protected paths, with a separate authenticated people cursor
codec matching reviewed vectors. The private protected standalone service reuses
current identity/item ownership/grant predicates and the same canonical mutation body;
it does not route protected callers through trusted-local admission. Current item
permission exposes role IDs/history, while self/shared-roster authority separately
controls names. Missing authority yields closed nondisclosure; missing FK/capacity does
not. Fresh owner eligibility is inside the write, and receipt replay checks initiating
identity/current disclosure rather than fresh edit/reference permission.

Real local/protected roster paging binds query/source/identity/access, ledger instance,
key generation and relevant future membership transitions. Read-only assembly and fresh
release share one bounded budget and write no durable evidence/cache. Failed protected
write release rolls back version, roles, audit, receipt and private attribution link.
Existing schema/indexes suffice for this increment; no migration or new persistence.

This is **partial Slice 2**, not its acceptance or public activation. The remaining
cohesive read-integration increment must wire the shared resolver into protected
scheduling-v4 authoring and independent reads: optional people sections, authorized
person filters before temporal expansion, source/authority proof integration and
successor agenda/occurrence/section cursor streams. Carry forward optional core-reserve
degradation, dense/hidden bounded query evidence and actual race matrices. Preserve
frozen independent reads and self-only `subject_roles`. Full continuity/installed
qualification remain Slices 3/4. The [runtime evidence map](PEOPLE_RUNTIME_EVIDENCE.md)
separates current partial tests from whole PR obligations. No external audit, public
selector, package/schema version, commit/push, live ledger or deployment is authorized.

### Slice 2 integration following checkpoint `c937661`

The operator authorized checkpointing the directory/standalone increment and proceeding
with its remaining integration. The checkpoint excludes `AGENTS.md` and was not pushed.
The private protected family now includes scheduling-v4 creation/update and successor
schedule/agenda/occurrence reads. It still has no public route or compiled activation.

Protected scheduling passes the admitted actual owner scope into the shared people
hook, retaining existing route/catalog/bound-item permission checks. Ownership creation
uses the existing access-owner/history pattern within the same canonical transaction;
an internal prospective-owner resolver lets definition rendering validate that exact
explicit scope before item insertion, and persistence precedes presentation selection.
It cannot invent disclosure approval, assign by route, or grant access by participation.
Replay uses initiating identity/current disclosure, not fresh reference admission.

Read integration selects authorized candidates before role predicates, then calls the
existing temporal assembly with that explicit selection. This avoids a second recurrence
engine or post-pagination filtering. The complete optional people section uses the shared
label authority, preserving legacy self-only roles and independent core/time availability.
The new stateless cursor family carries reviewed query/source/authority bindings and
existing ordering tuples; no durable cursor/cache is introduced. Both snapshots and
proof/serialization share one bounded budget. The frozen owner's default behavior and
versioned artifacts remain unchanged; new internal seams are adapter-selected, not JSON.

Local evidence covers protected event/task composites and rollback, definition rendering,
current-label disclosure, filter noninterference, unavailable/unplaced time, section and
occurrence paging, hidden dense growth, indexed selection, optional resource/SQL/byte
degradation and outer expiry. Full regression/final evidence are recorded in the backlog
and [runtime map](PEOPLE_RUNTIME_EVIDENCE.md). This does not claim whole PR-01–16 closure.
After the private Slice 2 verification, the next planned implementation owner is Slice 3's
full work-state/lease/mixed-lineage and temporal-source race matrix. Retain any remaining
cost/concurrency qualification explicitly; installed CLI/HTTP/frozen-bundle qualification
and public activation remain Slice 4. No second commit/push, audit, migration or deployment
is authorized by the integration work.

### Slice 3 — work-state and freshness integration

The operator authorized committing Slice 2 and starting Slice 3 on 2026-10-24.
Checkpoint `1e5abf9` contains the fourteen Slice 2 integration/test/evidence files;
the pre-existing `AGENTS.md` edit remains separate and no push occurred. Its final
71-test people integration/protected/contract check passed before commit.

Use the existing worker, policy-lineage resolver, people/facet/presentation proofs,
temporal-binding resolver and durable attempt gate. Do not add a lease table:
Tickerd supplies a selected immutable work item and Spine persists `in_progress`;
exercise both actual boundaries. Verify exact queued/in-progress/retry/started and
terminal work, original payload/rendering history, logical provider identity and
absence of implicit materialization/cancellation. Shared-intent sibling policies
must retain their own ordinary/definition presentations and disabled state through
a policy bijection, not an intent-keyed collapse.

Race evidence uses deterministic owner hooks and actual independent file-ledger
connections. Test competing version writes and the attempt-start write lock, then
stale retries without partial receipt/version evidence. A prebuilt body is still
subject to the normal source-version fence after people edits; already-started
evidence is replayed exactly without permission for a second external write.

Recurring role-only/facet edges preserve occurrence work/provenance. Actual recurrence
edits still use ordinary semantic reconciliation and stale-work fences. Source people
edits invalidate `follow_source` dependents, including selected-occurrence sources;
target people edits cannot refresh that source pin. Explicit binding reconciliation
may refresh an unchanged due time without allocating a target version. Snapshot
bindings remain non-governing. No people labels are added to outgoing messages.

New state/race tests and their affected owners run first, then full regression and
focused lint/typing. Record exact outcomes and remaining per-PR gates in
[runtime evidence](PEOPLE_RUNTIME_EVIDENCE.md). This work does not authorize public
activation, package/schema changes, new storage, Whetstone, operator-ledger access,
real sends, migration, deployment, another commit or push. No runtime correction is
assumed merely because additional tests are being added.

**Local outcome:** Twenty-four new real-ledger work/freshness/access-race tests
exercise the selected cases without requiring runtime corrections. The affected
168-test owner run, full 1,224-test discovery (one skip), and final 86-test group
including the last four permission-race cases pass. Exact results and limitations
are in the backlog/evidence map. The operator subsequently authorized its focused
private checkpoint, excluding `AGENTS.md`; all 24 new tests passed again before commit.
Slice 4 retains installed transport/package/frozen compatibility and all remaining
cost/concurrency qualification before whole-family activation. No feature is
advertised merely because these internal tests pass.

### Slice 4 — complete public people family

The operator selected the cohesive final slice after checkpoint `17b3d3e` on
2026-10-24. Runtime 0.11.0 adds the three standalone local commands, additive
schedule create/update v4 and exactly eight protected HTTP v3 operations. It reuses
the verified role, transaction, permission, freshness and worker owners from the
preceding slices. The separate people package contains the complete 36-schema
closure, exact registry and compiled/file pins; it does not broaden the frozen web,
rendering or revision-readback bundles. Schema 19 and the Tickerd pin are unchanged.

The final cost/privacy matrix verifies all-role and candidate/roster sentinels,
actual indexed owner/grant/role probes, request-global budgets across snapshots,
and equal work/output with 3,000 additional hidden roots and unrelated grants.
Public transport tests cover identity, admission, errors, mutation/replay result
parity, serialization rollback and a deadline spanning transport through release.
No additional runtime correction was needed in the underlying bounded-query owners.

Installed verification builds a noneditable wheel and runs outside the checkout
with no source-path injection. It exercises public CLI and all eight HTTP routes,
history/no-op/replay/dry-run, roster and occurrence pagination, frozen interfaces,
and explicit deep verification of a disposable ledger. See
[runtime evidence](PEOPLE_RUNTIME_EVIDENCE.md) for exact commands, hashes, test
results and the unrelated full-suite installed-test skip.

[People operator documentation](PEOPLE_COMMANDS.md) is progressive disclosure from
the existing quickstart/operator guide. Participation, assignment, ownership and
delivery remain independent. Protected cursor configuration is a separate,
operator-owned secret: local roster discovery reads `SPINE_PEOPLE_CURSOR_CONFIG`,
and web startup requires `--people-cursor-config`. Missing/bad web configuration
disables all v3 operations without disabling valid frozen v1/v2 interfaces. It is
not a new authentication mechanism or a change to trusted-local privileges.

This completes the planned local implementation sequence and its bounded acceptance
map, not deployment or consumer adoption. The pre-existing `AGENTS.md` amendment
remains separate. No Whetstone run, live ledger, migration, external send, commit,
push or deployment is part of this slice. A focused checkpoint and staging rollout
require separate operator authorization; no retained roadmap task starts automatically.

The operator subsequently authorized the focused Slice 4 local checkpoint on
2026-10-24, excluding the unrelated `AGENTS.md` change. Push, staging rollout
and consumer adoption remain separate; no retained roadmap item is selected.

The preceding bounded delivery is
[SPINE-058](BACKLOG.md#spine-058--deliver-trusted-local-facet-revision-readback):
an exact revision-addressed catalog read to unblock historical-pin planning in
Spine Packs. SPINE-055–057 delivered and pushed the draft, contracts,
fixtures and manually verified review clarification through `3968dfd`. The review
had no blockers or majors; its corrected minor has not been re-audited. This plan
did not itself authorize runtime work. The operator subsequently ratified the
contract and authorized implementation after planning checkpoint `d8dbc24` on
2026-10-15. Runtime 0.10.0 adds only the trusted-local read; schema 19 and web
exposure remain unchanged. The implementation is committed/pushed as `8f3c50b`;
exact-pin consumer adoption and deployment remain separately authorized gates.
Executable evidence is recorded in SPINE-058. This does not block the independent
Spine Packs FR-3/4 work or silently make people a prerequisite for flight packs.

The selected post-release correction is
[SPINE-054](BACKLOG.md#spine-054--repair-successor-notification-profile-listing).
An exact-source public-CLI reproduction at `01ebce7` confirmed that the shared
legacy projection rejects v2 profiles before the successor list can project them.
Runtime 0.9.1 separates projection from unchanged snapshot-bound page selection.
Schema 19, contract selectors and stored hashes remain unchanged. Spine Packs
qualification must use a separately approved repaired commit, not relabel the
original 0.9.0 baseline; deployment and pack adoption remain separate decisions.

Use [the backlog](BACKLOG.md) to select work, record dependencies, and track completion.
The status labels, audit reports, and checklists below are retained delivery snapshots;
they are not a second live task queue. Update this document when initiative scope or
sequencing rationale changes, and update the backlog for task progress. Future horizons
stay coarse until promoted into bounded work with acceptance criteria.

The backlog retains deferred resilience work in SPINE-004–007 and SPINE-010,
facet design/review history in SPINE-008–009, and later horizons in SPINE-011–014.
Facet delivery follows SPINE-027–029 after the clean integration recheck. The operator
authorized Slices A, B and C on 2026-09-27. Runtime 0.8.0 / schema 17 builds the eleven
permission-enforced facet HTTP commands on the trusted-local storage/command foundation.
A dedicated additive registry leaves the existing v1 command and v2 read families
unchanged. Concrete verification and delivery status are recorded under SPINE-029.
The broad web/staging review tasks SPINE-001–003 were withdrawn at the operator's
request; no general gap analysis is scheduled.
SPINE-015 separately tracks independent authorized activity reads when linked resources
are unavailable, including the ratified versioned read projection and Kinflow migration.
The operator accepted the read design on 2026-09-16. Machine-contract codification
and its manual validation fixes are checkpointed and pushed through `4d16670`;
focused machine-contract audit 002 passed with no findings on 2026-09-17. The v2
registry, schemas, cursor rules and fixtures remain separate from unchanged v1
runtime assets. Spine 0.6.0 now implements the complete v2 backend registry with
HTTP/package admission and behavioral tests. Exact release commit `ad1db8e` is pushed
and has passed operator-reported clean-room backend validation. Kinflow adoption and
deployment remain separate gates. Static contract checks alone do not establish
access-control or concurrent-read correctness; concrete backend evidence is recorded
in SPINE-015.

Current context correction (2026-09-13): the operator is already testing the connected
[Kinflow frontend](../../kinflow-web-ui/README.md) against staged Spine on `cortext1`.
Kinflow records browser/API staging checks in its
[integration guide](../../kinflow-web-ui/docs/staging-integration.md). Statements below
about a forthcoming GUI or first staging deployment describe the earlier delivery
plan. SPINE-001–003 are closed as withdrawn. Focus on concrete operator-supplied
backlog items; only perform a gap analysis when explicitly requested.

Resilience priority correction (2026-09-13): the operator is satisfied with containment
and resilience following the event-emission fixes and has deferred SPINE-004–007 and
SPINE-010. The historical resilience-first sequencing below no longer schedules work
or makes those initiatives blanket prerequisites for facets or advisories. Preserve
their feature-specific contract and verification requirements.

## Planned Delivery: Trusted-Local Facet Revision Readback (SPINE-058)

Spine Packs FR-2 needs to resolve historical revision pins without guessing roots
from desired keys or current catalog pointers. One indexed lookup is a smaller,
more coherent addition than a client probing protocol or changes to several closed
binding/rendering projections. The [readback leaf](../specs/facet-schema-revision-readback.md),
[machine companion](../contracts/facet-schema-revision-readback.v1.json) and
[fixture manifest](../contracts/facet-schema-revision-readback-fixture-manifest.json)
own behavior. Existing facet logical/storage and command/preflight owners retain
authority. Current progress and completion evidence belong only in SPINE-058.

The operator authorized this as one cohesive runtime slice on 2026-10-15, with
three internal gates rather than separate environment deployments:

1. **Contract acceptance:** Ratify draft v0.1.1 and its source-only machine contract
   without treating offline models as runtime proof. No additional routine audit
   is planned for the recommendation-aligned minor correction; new substantive
   ambiguity must still be surfaced.
2. **Implementation and proof:** Add trusted-local CLI dispatch, bounded read-only
   snapshot resolution, exact compiled prerequisite declarations and deliberate
   installed schema closure. Preserve original stored decoding and hashes, apply
   the specified deterministic error order, and add real disposable-ledger tests
   for all RR-01–11 obligations. Include concurrent catalog changes, failure/limit
   injection, no-write assertions and installed-package command verification.
   Do not advertise a partially verified capability.
3. **Release and consumer handoff:** Complete operator examples, version declarations,
   focused then full regression checks, contract-sync/package checks and RR evidence.
   After separately authorized commit/push, provide the exact implemented release pin
   to Spine Packs. Its adoption refreshes its inventory/schema closure and qualifies
   FR-2 planning against old cross-root pins; that is separate work, not accomplished
   by Spine's release tests. Deployment also remains separately authorized.

No database migration, index/layout change, HTTP/MCP route, new permission model,
batch/history enumeration or root probing is part of this delivery. Existing web
registries, packaged web bytes, facet commands and binding/rendering wire shapes
must remain unchanged; local packaging changes must not leak into the frozen web
closure. Do not choose a runtime version from this roadmap or claim a schema bump:
the inspected baseline is 0.9.1/schema 19 and the additive release number is assigned
with implementation (now 0.10.0, schema 19 unchanged). No Spine Packs changes, live
ledgers or notification sends are authorized by this plan.

**2026-10-15 implementation checkpoint:** The shared local command/registry and
dedicated installed schema closure now implement the accepted lookup. The facet
web adapter validates its frozen reviewed command set independently of additive
local commands; its routes, wire bytes and pins remain unchanged. Runtime/schema
declarations and operator examples align with the release. Executable RR mappings
and verification results are in SPINE-058. The implementation is included in the
authorized checkpoint; push and consumer adoption remain separate. The next handoff
must name the exact release commit, not a moving HEAD pin.

## Planned Delivery: Facet-Aware Notification Rendering (SPINE-051–053)

SPINE-042 closed the final machine-contract minor with a clean bounded consistency
recheck. SPINE-043 drafted the [integration amendment](../specs/notification-rendering-integration.md);
SPINE-048 closed its buildability recheck with no findings. SPINE-049 ratified the
design and codified source-only successor authoring/evidence/cursor schemas and computed
fixtures. SPINE-050's focused machine-contract recheck returned
`pass_with_minor_clarification`, no blockers/majors, with boundaries preserved.
The fixture-only residual was corrected and locally verified in `da128c5`, following
the main contract checkpoint `78fc71a`. The corrected bytes have not been externally
re-audited; this is not a clean post-patch audit or convergence claim. Existing
ordinary output, policy-specific work identity and source-only activation fences are
preserved. Schema-18 location protection is already delivered locally; broader
protected-location sharing, new web family exposure and pack adoption remain separate.
No further routine audit is scheduled for that fixture-only correction. Concrete
contract or product ambiguities discovered during implementation must still be surfaced.

SPINE-037 repairs the initial machine-contract review findings. Location-label rendering
also requires the newly explicit facet-reference freeze in facet storage Section 7.1:
the existing FK protects deletion, while schema 17's canonical-field trigger only
checks `item_locations`. Implement the versioned trigger/manifest migration and FS-14
proof before enabling this rendering path. This is not a facet layout redesign or an
already implemented guarantee at that checkpoint; existing canonical location values
are preserved at cutover without fabricating earlier labels. SPINE-038 subsequently
implements this prerequisite in runtime 0.8.3/schema 18, without activating the
rendering-definition family or changing the existing public facet contracts.

The ratified [rendering-definition spec](../specs/notification-rendering-definitions.md)
separates reusable presentation configuration from facet schemas and reminder timing.
Spine would own resolution, disclosure, rendering and attempt evidence; packs would
distribute definitions and profile references through public commands. Start with
explicit scalar and location-label detail suffixes and exact schema/definition revisions, preserving the
ordinary renderer for unselected reminders and eligible fallback. This is independent
of LLM advisory execution. The operator agreed reusable scoped disclosure with per-policy
evidence, narrow location-label lookup and retirement preserving existing pinned use.
The focused bounded recheck passed, and SPINE-035 ratifies the logical design and adds
initial source-only catalog/disclosure schemas, selection/evidence fragments and
reference fixtures. SPINE-049–050 subsequently closed the integration design and
machine-contract work for implementation planning. SPINE-051–053 subsequently closed
the executable local release in 0.9.0/schema 19, with evidence linked below. Pack-format
and installer adoption follow Spine's contract rather than
inventing renderer semantics. Historical evidence remains in SPINE-035 and SPINE-050.

### Delivery authority and release boundary

The [logical rendering spec](../specs/notification-rendering-definitions.md),
[integration leaf](../specs/notification-rendering-integration.md),
[storage/atomicity owner](../specs/STORAGE_ATOMICITY_SPEC.md),
[integration matrix](../contracts/notification-rendering-integration.v1.json),
[successor registry](../contracts/notification-rendering-integration-contract-registry.v1.json)
and [fixture manifest](../contracts/notification-rendering-integration-fixture-manifest.json)
own behavior. Existing profiles, notifications, permissions and facet-continuity
contracts retain their authority. This plan allocates implementation and proof; it
does not change schemas, assign a release/schema number or mark any capability implemented.

The planning update did not authorize runtime work or deployment. The operator
subsequently authorized Slice A implementation on 2026-10-05; deployment remains gated.
[SPINE-051–053](BACKLOG.md#rendering-delivery--implementation-sequence) are three
cohesive internal checkpoints for **one end-to-end release**. Add tests with each
slice, not only at the end. Keep successor command registration, compiled capability
advertising, production migration activation and deployment gated until all three
slices and all required RI families pass. Internal test harnesses may exercise the
candidate migration and handlers without exposing partially supported live contracts.
No service cutover or environment patch is required between these checkpoints.

### Slice A — Persistence and authoring (SPINE-051)

Build the complete storage and authoring foundation against schema 18 or a separately
verified successor; do not select a schema number from this roadmap.

- Implement the Section 5 relational tables, immutable canonical payloads/reference
  projections, FKs, unique indexes, guards, hashes and catalog generation. Extend the
  existing rendering table for its v1/v2 branches; do not create a second attempt ledger.
- Add a candidate atomic migration and equivalent fresh initialization. Backfill
  explicit ordinary presentations for active, disabled and historical policies;
  preserve existing IDs, receipts, v1 profile hashes and rendering bytes. Add expected
  schema objects and explicit deep verification without introducing startup scans.
- Cover every item-version/policy producer with an explicit writer inventory and
  shared finalization. Copy from exact predecessor policy IDs, including shared-intent
  and multi-copy-forward cases; reject missing, forked or inconsistent support rows.
  Establish the common current-descendant resolver for worker/scheduler use in Slice B.
- Implement rendering-definition and disclosure catalog commands, immutable revisions,
  retirement/revocation, bounded show/list, exact/unique-match selection, permission
  resolvers and authenticated cursor/config handling. Preserve owner/role boundaries,
  the protected-location denial and trusted-local exact-location approval rules.
- Implement profile v2, schedule create/update v3 and direct authoring v2 through
  shared services: profile pins, complete-plan composition, presentation-only edits,
  origin provenance and application evidence. Honor replay, no-op, dry-run, transaction
  rollback, v1 historical decoding and the old-request lossy-replacement/revise guards.
- Preserve fresh trusted-local ordinary-only creation followed by explicit owner
  adoption and presentation editing. Never infer ownership or introduce a scheduler hold.

**Exit evidence:** Real disposable-ledger tests for catalog and authoring transactions,
permission/cursor bounds, writer coverage, history preservation, migration interruption
and failed-write rollback. Exercise the fixed profile-list limits, shared failure
envelopes, dry-run markers and original composition evidence. Candidate storage and
all writers must agree before proceeding; public activation remains off.

**2026-10-05 internal checkpoint:** Candidate relational storage and atomic migration,
historical ordinary backfill, metadata-only object-manifest checks, exact-policy
supporting-row finalization, catalog/permission/cursor handlers and shared successor
authoring are implemented. Real disposable-ledger tests cover catalog and authoring
replay/no-op/dry-run, owner adoption, exact/ambiguous grants, protected-location denial,
work-preserving presentation edits, all inventoried item/policy writers, shared-intent
lineage, migration interruptions and unchanged populated v1 profile/attempt evidence.
See [SPINE-051 evidence](BACKLOG.md#spine-051--rendering-persistence-and-authoring-foundation)
for test mappings and the local wheel-build limitation. This is not public activation
or full RI-family closure. Committed as `653e135` on 2026-10-06 before beginning B.

### Slice B — Delivery integration (SPINE-052)

Wire the foundation into the existing scheduler/worker attempt path, not a new pipeline.

- Share exact-policy/current-descendant resolution across scheduler and worker.
  Presentation/facet-only edits retain eligible, leased and retry work identities,
  leases, retries and provider keys; absent work stays absent and independently stale
  work still follows its existing rules. Preserve started/terminal history.
- Implement deterministic scalar and permitted location-label suffixes over the
  unchanged ordinary renderer, using pinned schema/definition decoders and current
  facet values. Revalidate item owner, grant, route and access at the attempt fence.
- Keep unselected reminders byte-identical v1. Selected-but-omitted detail remains
  v2 evidence with ordinary wording; revocation, empty selections and suffix overflow
  must not leak values or source references. Corruption and evidence-size failures
  fail closed before adapter invocation, not through an invented fallback.
- Persist one final rendering with its existing side-effect attempt atomically.
  Same-attempt replay uses stored bytes; a new retry may use current facts while
  retaining the provider idempotency key. No second send identity or advisory execution.
- Exercise edit/revoke/ownership/route races and recurring/follow-source items.
  Prove the setup interleaving rules both with verified operational exclusion and
  without it: materialization=none is command-local, and ordinary delivery can begin
  between separately committed create/adopt/edit steps without exclusion.

**Exit evidence:** Real-ledger work-state and race tests, injected commit/adapter-boundary
failures, immutable replay evidence and provider-key assertions. Use deterministic
test adapters, not real recipients. Ordinary bytes and delivery identity remain
unchanged; activation and deployment remain off.

**2026-10-06 internal checkpoint:** Delivery integration is implemented over the
existing attempt ledger and shared exact-policy resolver. Selected reminders append
deterministic scalar/permitted-location labels, with omission privacy and immutable
v2 evidence; ordinary reminders retain their v1 bytes and envelope. The attempt-start
transaction rechecks current facts and commits rendering plus attempt atomically.
Same-attempt replay uses stored bytes; fresh retries preserve the provider key.
Real disposable-ledger proofs include shared-intent policy distinctions, recurring and
follow-source targets, work-state preservation, prepared-edit/revocation/ownership/route
races, two-connection SQLite writer contention, commit faults, byte limits and the
already-due/grace/setup interleavings. See
[SPINE-052 evidence](BACKLOG.md#spine-052--integrate-facet-details-into-notification-attempts)
for executable mappings and verification results. No live
ledger, service, public contract activation or release version changed. Slice C is
the next separately authorized checkpoint; do not deploy A/B alone.

### Slice C — Readback, operator handoff and release verification (SPINE-053)

- Complete full schedule-show v2 and successor response/receipt projections with
  preserved selection, scope-chain, revision-hash, overlay and policy-origin evidence.
  Distinguish persisted v1/v2 attempts; preserve old summary/redaction behavior without
  adding fields to frozen compact or web contracts.
- Finish CLI discovery/help and generic operator guidance with progressive disclosure:
  definition/grant setup, ownership adoption, exact presentation edits, optional
  explicit materialization and evidence readback. Explain retirement versus revocation,
  ordinary fallback versus failure, and the operational exclusion needed for strict
  details-before-delivery ordering. No automatic service control or assumed chat consent.
- Re-run populated/fresh migration, all-writer, concurrency, rollback/restore, old-worker
  refusal and ordinary rendering regressions as a single release candidate. Check
  non-editable package resources, exact registry/schema pins, bounded preflight and
  current web-contract nonactivation. Run focused checks first, then the appropriate
  full suite; record any skipped or blocked proof explicitly.
- Only after end-to-end evidence passes, enable the coherent local command families,
  integration capability and matching migration/runtime manifest together. Do not
  advertise support earlier. Broader HTTP registry exposure needs its own versioned
  contract and approval; this slice does not silently extend the current web registry.
- Prepare a separately approved staging handoff: preserve/verify the ledger backup,
  stop all writers for migration, provision protected cursor configuration deliberately,
  verify startup/readback and use controlled canaries. Rollback pairs the pre-migration
  backup with matching code and preserves the newer ledger; it is not a down migration.

**Exit evidence:** All RI families linked to executable passing tests, honest release
capability declarations, complete package/CLI readback, and actionable operator and
rollback instructions. Deployment and any real send remain separate authorizations.

**Implemented 2026-10-06 (release checkpoint; not pushed/deployed):** Runtime 0.9.0/schema 19
activates the local successor authoring/catalog/readback families as one release.
Full suite: 1,017 tests passed; focused final contracts/readback: 41 passed. The installed
non-editable wheel passed fresh/populated migration, exact resource/registry pins,
actual predecessor worker refusal and paired-backup verification using the pinned
Tickerd package. Compact and current web contracts remain unchanged. See
[SPINE-053](BACKLOG.md#spine-053--complete-rendering-readback-and-release-verification)
for the RI-01–14 evidence map, artifact hash and
[operator handoff](NOTIFICATION_RENDERING_GUIDE.md). Next action requires a separate
push/deployment decision; do not expose successor payloads through frozen HTTP routes.

### Required proof allocation

The table preserves the introduction/allocation plan. Slice C has now rerun these
families together and recorded test names/results under SPINE-053. Static schemas,
vector regeneration and audit reports still do not count as executed stateful proof.

| Family | Introduce proof | Required release evidence |
| --- | --- | --- |
| RI-01 | A/B | Historical migration and unselected ordinary bytes/hashes/provider envelope unchanged |
| RI-02 | A | Profile/presentation hashes, exact/unique selection, decoder guards and historical replay |
| RI-03 | A/B | Authoring rollback plus operational-exclusion and automatic-scheduler interleavings |
| RI-04 | A | Changed/no-op/dry-run/replay presentation edits preserve work and reject lossy old requests |
| RI-05 | A/B | Shared-intent exact ancestry, repeated copy-forward and conflict on ambiguity/forks |
| RI-06 | B | Eligible, leased, retry, started, terminal, stale and absent work-state matrix |
| RI-07 | B | Attempt versus edit/revoke/owner/route races; no private values on omission |
| RI-08 | B | Atomic attempt/evidence commit, suffix overflow and corruption fail-closed behavior |
| RI-09 | B | Same-attempt stored replay, fresh retry evidence and stable provider identity |
| RI-10 | A/B | Role/grant checks at authoring and attempt time, protected-location denial |
| RI-11 | A | Signed cursor/context/epoch/time fences, bounded indexed reads and no durable read writes |
| RI-12 | A/C | Fresh/populated migration, interruption, verified backup restore and old-worker refusal |
| RI-13 | A | Exhaustive producer inventory and finalization detects missing/mismatched support rows |
| RI-14 | C | Complete v1/v2 readback, safe old projections, coherent packaging and activation |

No unresolved product decision is currently identified. If implementation exposes a
missing normative rule, stop that affected path and seek a targeted specification
decision rather than inventing policy. These slices do not restart deferred resilience,
retention or general qualification campaigns, introduce authentication, expand protected
location visibility, install packs, change the GUI, or implement contextual advisories.

## Delivered Fix: Schedule-Show CLI Notification Profile Include (SPINE-031)

Runtime 0.8.2 accepts `notification_profile` in `schedule.show --include`, including
mixed detail sets, and lists it in CLI help and validation errors. This repairs an
adapter omission against the existing `spine.schedule-show.v1` contract; schema 17,
handler behavior, and public contract versions are unchanged. CLI-entry-point tests
cover every contract include, JSON-input parity, and unknown/duplicate rejection.
Local verification and deployment status are recorded in SPINE-031 in the backlog.

## Delivered Fix: OpenClaw Retry Delivery Idempotency (SPINE-026)

The operator reported successful WhatsApp delivery followed by a CLI timeout and
duplicate messages on subsequent retries. Spine 0.6.1 separates the existing
per-attempt ledger key from a provider key derived solely from the work-instance ID.
Distinct attempts and rendering evidence remain durable, while the gateway receives
`openclaw-delivery:{work_instance_id}` on every retry. The outbound v2 envelope hashes
both keys and the exact attempt-time rendering. Schema 15, ledger uniqueness,
timeout values and retry timing are unchanged.

Real-ledger tests model a delivered-but-timed-out call, reconstruct a retry from
durable work in a fresh process, and prove two ledger attempts with one visible
delivery through an idempotent gateway double. Old-envelope replay remains
fail-closed. SPINE-026 records exact verification and limitations. The real gateway's
key retention, restart persistence and handling of changed retry prose still require
separate runtime evidence; no deployment or service restart is part of this repair.

## Planned Delivery: Versioned Archetype Facets (SPINE-027–029)

The 2026-09-26 integration recheck passed with no findings and preserved boundaries.
Its approved model was gpt-5.6-sol. The reviewed sources are checkpointed through
`4060e89`; the physical storage design is accepted v1.0 and the reviewed logical
integration draft was v0.7. This closes that focused contract review, not runtime verification or
a convergence declaration. The [backlog](BACKLOG.md#facet-delivery--implementation-sequence)
owns live task status; this section defines implementation order and release fences.

The subsequent operator-selected diagnostic found a dry-run wire-contract conflict
and an all-writer activation-proof gap. The manual v0.8 amendment defines previews and
the storage leaf's Section 5.1 gate without changing the accepted physical layout.
Local contract checks are not a new Whetstone verdict or SQLite enforcement proof.

Authoritative inputs are [the logical facet contract](../specs/archetype-facets.md),
[its storage leaf](../specs/archetype-facet-storage.md),
[Decision 0004](../specs/decisions/0004-versioned-item-facets.md),
[Spine-wide atomicity](../specs/STORAGE_ATOMICITY_SPEC.md), and the
[integration companion](../contracts/archetype-facet-integration.v1.json),
[command registry](../contracts/archetype-facet-contract-registry.v1.json) and
[fixture manifest](../contracts/archetype-facet-fixture-manifest.json).
These own behavior; the delivery plan does not invent missing policy or override them.

### Slice A — Persistence and all-writer foundation (SPINE-027)

**Implemented, 2026-09-27:** one cohesive internal slice covering
the canonical storage substrate and every existing item-version producer. Do not split
the migration from its writer support, or deploy a database that existing commands
can leave without facet markers. Public facet commands stay unregistered in this slice.

Runtime 0.6.2 assigns schema 16 and supplies the atomic predecessor migration,
canonical codecs, eight-table layout, shared precommit enforcement and
[closed writer inventory](../src/spine/ledger/facet_writer_inventory.v1.json).
The [implementation handoff](FACET_STORAGE_IMPLEMENTATION.md) maps each FS family
to real SQLite tests and explicitly retained Slice B/C gates. No live migration,
deployment, public facet command or web registry activation occurred. The numbered
scope below is retained as the delivered Slice A checklist, not a second queue.

1. Implement pure definition/value normalization, compatibility checks, pinned decoder
   selection and canonical hashes against the published vectors. Keep I/O out of core;
   unknown decoder selectors and corrupt/noncanonical persisted bytes fail closed.
2. Codify all eight specified tables, constraints, triggers, FK parent keys and indexes;
   extend the existing catalog audit resource kinds without losing historical rows.
   Produce matching fresh-schema SQL, migration, schema-object fingerprints and package
   data through existing mechanisms. Allocate the next available schema number against
   the actual implementation base; schema 15 is the inspected baseline, not a reserved
   next-number promise. Do not add dynamic DDL per operator schema.
3. Add transaction-owned ledger primitives for immutable definitions/bindings, complete
   snapshots, historical reference protection and current-only typed projections.
   Helpers never commit, invent audit/receipt identities, or repair canonical rows on read.
   Stored definitions/values remain authority; typed rows are derived.
4. Wire empty-marker creation and exact snapshot/reference copy-forward into **every**
   version producer: item/lifecycle, schedule, recurrence, notifications/profile
   application and temporal-binding reconciliation. Publish the closed machine-readable
   producer/call-site/finalizer/test inventory required by storage Section 5.1 and prove
   coverage. Gate allocation and outer commit through the shared transaction-owned
   touched-version finalizer, including negative bypass/missing-marker tests. Complete
   this gate before releasing the migration, even with public facet commands disabled.
   Retain original authoring evidence; enforce archetype-change guards;
   update only the changed item's current typed rows in the same outer transaction.
5. Backfill explicit empty snapshots for every existing historical item version; leave
   existing items, audit, receipts, work and attempts semantically unchanged. Prove
   rollback on injected failures and rejection of old runtimes against the new schema.
   Verify backup/restore on disposable ledgers; no live deployment or automatic downgrade.
6. Extend explicit deep verification to canonical/projection parity. Keep routine
   preflight object/contract-bounded and all read paths free of repair or durable traces.
   Prove indexed candidate-rooted queries and operation budgets against unrelated data.

**Exit evidence:** real SQLite tests for FS-01–05, storage/reference portions of FS-06,
transaction/concurrency portions of FS-07–09, and FS-10–11. Publish a concrete mapping
from every FS family to tests or a named follow-on gate; do not label permission,
public replay or notification acceptance complete based on helper tests. Include
multiple existing command paths against seeded nonempty facets, historical decoding
after catalog retirement, deferred-FK/commit failures, current-index parity, and
missing/drifted-object admission failures. Pure oracles supplement these tests.

### Slice B — Public commands and notification continuity (SPINE-028)

**Implementation checkpoint, 2026-09-27:** runtime 0.7.0 adds all eleven shared-handler/
trusted-local commands, six-write atomic preview/replay behavior, authenticated bounded
pagination and stable-intent notification continuity. The
[operator guide](FACET_COMMANDS.md) covers exact contract pins, private cursor configuration,
schema upgrade/removal, and the explicit boundary against automatic web exposure.

Public SQLite tests exercise a reference-rich flight lifecycle, explicit schema upgrade,
historical decoding, eight-entry retention, same-value reference revalidation and atomic
failure. Notification tests cover successive facet versions, queued/in-progress/retry/
terminal rows, recurring provenance, follow-source staleness, and attempt/render replay
without permission to send again. Two-connection tests cover source-release races and
concurrent scheduling writes; the large unrelated-ledger fixture exercises the public
owner-rooted indexed query. No live ledger, service or web route was changed. Final
verification and completion status are recorded under SPINE-028 in the backlog.

The following scope is retained as the Slice B delivery checklist.

Build on Slice A to implement all eleven reserved facet commands through shared
handlers and the trusted-local CLI. Enforce exact request/response pins, produced-row
identities, stale-version checks, one outer transaction, audit counts and same-ID
replay. Fresh sets require the concrete item type in both pinned compatibility sets,
even for same-value no-ops; retained/removal/replay paths keep their specified exemptions.

Cover all six writes' applicable dry-run changed/no-op/replay/failure paths, including
zero durable deltas, no sends, bounded previews, later-commit identity equality and
`reconciliation_performed=false` in preview despite required equivalence validation.
The invocation flag remains outside facet request JSON; see logical Section 10.2.1.

Integrate facet-only edits with ordinary notification continuity before exposing
`item.facets.update`. Resolve the current policy by stable item/intent, not a one-hop
copy predecessor. Verify semantic equality atomically and preserve existing work,
leases, attempts and rendering evidence without expansion, cancellation or sending.
Respect downstream follow_source staleness and reconcile it only through its existing
path. Cover multiple successive edits, recurring work, queued/leased/retry/terminal
states, independent stale work, concurrent lease/attempt start and lost-response replay.

Implement bounded local show/list/query and the authenticated facet cursor contract,
including protected key/context provisioning, clone/restore invalidation and no
durable cursor store. Use the single-request budget for evaluation and release checks;
first-page source races fail without internal retries and continuations fail stale.

Complete CLI effect/replay portions of FS-07–09, FS-12 and the trusted-local FS-13
flight proof: register, bind, create item, attach, inspect, query, replace, retire/remove.
The create/attach pair remains two atomic commands and a failed attach leaves the item.
Activate only fully tested runtime contract families and command registry entries;
ship operator documentation and packaged contracts together. No automatic web route
registration, schedule projection extension or pack-v2 activation follows from CLI support.

### Slice C — Permission-enforced reads and web admission (SPINE-029)

**Implementation checkpoint, 2026-09-27:** runtime 0.8.0 / schema 17 adds the
`spine.trusted-web-facets.v1` family with a dedicated eleven-command registry,
closed request/response/error/discovery schemas and packaged digest pins. The
canonical handlers remain shared; a protected adapter owns transaction, permission,
receipt-attribution and release fences. Offline schema 17 extends catalog grant
storage, with v2 local provisioning alongside unchanged v1. No new authentication,
shared-location resolver, schedule projection or Kinflow UI behavior is claimed.

The [admission leaf](../specs/facet-web-admission.md) records the exact transport and
migration decisions; the [consumer/operator handoff](FACET_WEB_API.md) covers
configuration, permissions, retries and upgrade boundaries. Verification exercises
all six write replay mappings, admin demotion, retained-read/lost-edit, hidden
references, complete access proofs, grant time boundaries, release races and rollback.
The task's test counts and final status remain in SPINE-029 rather than this history.

Implement the reviewed catalog resolver/grant extension and item/reference authority
on the same handlers, including all six receipt-disclosure replay mappings. Prove
current initiating identity/read checks, safe foreign-ID failures, read-retained/
write-revoked replay, hidden nested references and release-time revocation with real
ledger state. Do not reuse fresh write authority as a replay prerequisite or expose
facet values through receipt replay.

Complete protected pagination with configured context/key, bounded candidate/access
proofs and fresh release fences: tampering, expiry, key/generation rotation, gained/lost
visibility, grant transitions and source races. Reuse existing independent-read
machinery only where semantics match; preserve the distinct facet cursor pin/bytes.
The permission-enforced subset permits scalar/self-subject references, not implicit
shared locations; the reference-rich flight demonstration remains trusted-local.

Before activation, codify and test the exact versioned web registry/admission mapping
and package/capability declarations required by the owning web contract. No mutation
of a frozen registry or invented permission mapping. If that codification reveals an
unsettled API/product choice, surface it rather than treating this plan as authority.
Finish permission portions of FS-06–09 plus adversarial cursor/replay/revocation tests.
Kinflow UI integration is a separate consumer task, not an implied Spine deliverable.

### Verification, handoff and release discipline

- Run focused tests during each slice, then the relevant full suite, configured strict
  core/ledger type checks, lint, contract-package parity, clean initialization/upgrade
  tests and diff/link hygiene. Record actual versions, counts and any skips/limitations.
- Retain tests proving existing non-facet scheduling, reads and worker behavior; no
  full integrity/quick/FK scan is introduced at routine startup. Feature-local bounds
  and failure injection are required, not a restart of the deferred resilience campaign.
- These are implementation checkpoints, not three mandatory staging deployments.
  Prefer one cohesive deployable release after its selected public surface is proven.
  A foundation-only checkpoint must not advertise facet support. Deploy only with a
  consistent backup, writer-stop/migration procedure, matching runtime and explicit
  post-commit rollback/restore warning as required by the storage leaf.
- No blanket audit sweep is planned. A genuine contract conflict discovered while
  building goes back to its owning spec for a targeted decision/correction.
- Recipes, observations/advisories, occurrence-level facets, richer types, field ACLs,
  atomic create-with-facets, generalized location sharing and retention remain outside
  this delivery. No pack installation or UI changes are implied.

## Planned Fat Slice: Independent Authorized Activity Reads (SPINE-015)

This is one cohesive Spine backend delivery, followed by a separately coordinated
deployment and Kinflow adoption. The steps below are an implementation order, not
six environment deployments. Live task status and completion evidence remain in
[SPINE-015](BACKLOG.md#spine-015--read-authorized-activities-independently-of-unavailable-linked-resources).
This planning update does not begin implementation or authorize staging changes.

Delivery checkpoint (2026-09-18, subsequent operator authorization): internal
foundation and the next assembly slice are implemented. Pinned validation,
normalization, read-only bounded contexts, authorized candidates/core/time, all eleven
detail sections, all four agenda summaries, and canonical occurrence/resolved/unplaced
agenda assembly are locally tested. Collection assembly prepares the full bounded
authorized set; public pagination is still pending. Separate optional permissions and
budgets preserve root admission and distinguish null/empty from unavailable context.

Actual query plans justified schema 15's index-only migration for endpoint-pair
relations/bindings, policy-rooted work and creation receipts. Fresh initialization,
manifest and upgrade tests are included; candidate grant discovery now explicitly
uses existing grantee indexes. Real canonical occurrence keys also exposed and fixed
the unadvertised projection/cursor schema's incorrect 256-character key limit, without
changing any canonical identity or v1 pin. See SPINE-015 for exact test evidence.

The foundation and assembly checkpoints were subsequently pushed, and SPINE-025
repaired their contract synchronization/source-only typing gates; the operator
reported clean Python 3.12 cloud validation. That evidence does not activate v2.

Delivery checkpoint (2026-09-19, subsequent operator authorization): internal fresh
release fences and authorized source hashing are now implemented. The shared read
path closes assembly before opening a fresh read-only snapshot, rechecks selected
identity/authorization (including denied prerequisites and timed transitions), and
reassembles relevant authorized source facts before releasing an internal result.
One bounded request budget spans both transactions with separate optional reserves.
Public hashes follow the exact authorized-only snapshot preimage; optional section
summaries retain their projected row evidence. First-read and retained private-proof
races use the specified generic access/version failures. No wire cursors or public
HTTP responses are implemented by this checkpoint.

Actual transition-query plans use existing grantee, membership, owner and operation
indexes; no new migration was necessary. The selected-subject fence compares the
full canonical subject row because subjects have no numeric revision column. The
cursor's numeric `subject_revision` needs an explicit implementation at cursor
integration; no synthetic value or public capability was introduced here.

Verification: focused **95 tests/160 subtests**; full unittest **590 tests** and
pytest **590 tests/572 subtests**, without skips. Both mypy 1.20.2 and 2.3.0 pass
source-only and editable strict core/ledger runs (37 files, no incremental cache).
Ruff, compileall, contract synchronization and diff hygiene pass. The additional
local offline wheel attempt could not run because `setuptools.build_meta` is absent;
no new installed-wheel or cloud acceptance is claimed. SPINE-015 records exact
commands, durations, query-plan evidence and the environment limitation.

Remaining order at that checkpoint: cursor codec/identity encoding and actual section/combined-stream
pagination; complete HTTP/package/capability integration and behavioral gates;
operator/Kinflow handoff and separate consumer acceptance/deployment. All new objects
remain internal and unpaged; v2 routes and capability advertisement remain inactive.
The operator subsequently authorized a local commit of this release-fence slice;
no push, deployment or staging change is included in that authorization.

Delivery checkpoint (2026-09-19, subsequent operator authorization): implemented
internal v2 cursor codec, selected-identity encoding and actual section, occurrence
and combined resolved/unplaced agenda pagination from `629c7a4`. Tokens match the
computed HMAC vector, use closed stream-specific keys, and preserve the original
query/snapshot/issuance/expiry. Paging and response validation run before the fresh
release fence under the shared request budget. Every continuation reassembles and
reauthorizes; a bounded service-local volatile proof store retains only private
evidence, never responses. Proof loss fails closed with `access_changed`; live
families are neither evicted for admission nor renewed by child pages.

The positive-decimal `subject_revision` is now a pinned content fingerprint of the
selected subject's six canonical fields, supporting equality only. The full row
remains in the private fence; persisted account-subject binding revision maps
directly to its distinct v2 field. Contract/vector pins and the consumer handoff
document this encoding and bounded proof retention. Actual identity lookup plans
use existing primary-key indexes, and pagination adds no SQL scans or migrations;
schema 15 is unchanged. See SPINE-015 for exact verification and environment limits.

Verification: new paging suite **31 tests / 36 subtests**; combined focused suites
**126 tests / 196 subtests**; full unittest **621 tests** and full pytest **621 tests /
608 subtests**, without skips. Mypy 1.20.2 and 2.3.0 each pass source-only and
editable-install strict core/ledger checks (37 files). Ruff, compilation, contract
synchronization, 71 local documentation links and diff hygiene pass. A fresh offline
wheel attempt on a temporary source copy still cannot import `setuptools.build_meta`;
no wheel/installed-wheel or cloud acceptance is claimed for this slice.

Remaining order at that checkpoint: HTTP integration, package admission, complete capability activation
and backend behavioral gates; final operator/Kinflow handoff and separate consumer
acceptance/deployment. All paging remains internal; no public v2 route, packaged
asset or capability declaration was activated, and no commit/push/deployment is
included in this slice.

Delivery checkpoint (2026-09-19, subsequent operator authorization): completed
HTTP/package/capability integration from clean `141d995`. Runtime **0.6.0** implements
all four v2 routes in the existing backend. The new read service admits the exact
packaged manifest, complete transitive pins, runtime declarations and route registry.
Selected capability discovery has its own fresh identity fence. All read routes use
the authorized pager; actual HTTP serialization and byte limits run before fresh
release checks. V1 pins, routes, command semantics and writes remain unchanged.
Schema **15** is unchanged; actual discovery identity query plans use existing
primary-key indexes, with no new item traversal or migration.

The fixture manifest now maps IR-01–IR-15 backend evidence to executable tests.
All eleven sections, canonical occurrence and resolved/unplaced agenda facts,
transport boundaries, cursor/source/access races and no durable read effects have
local backend coverage. IR-16 and the consumer portion of IR-15 remain pending.
Operator documentation and the Kinflow handoff now describe supported versions,
public examples, failure/cache behavior and deployment/rollback boundaries.

Verification: combined focused suite **190 tests / 269 subtests**; full unittest
**650 tests**; full pytest **650 tests / 652 subtests**, no skips. Mypy 1.20.2 and
2.3.0 each pass all 37 core/ledger files in source-only and editable-install strict
checks. Ruff, synchronization, compilation, 125 local file links and diff hygiene
pass. Temporary build tooling resolved the prior environment blocker: a fresh
0.6.0 wheel contains 97 byte-matching web JSON assets; its isolated installation
passes all 26 HTTP tests, synthetic schema-15 initialization/deep verification and
system-info checks. SPINE-015 records commands, versions, wheel digest and exact
results. This is local package/HTTP evidence, not a cloud or deployment result.

The completed slice was committed and pushed as
`ad1db8e1a4c7aa9a525612324d08824802a86351`. Operator-reported clean-room validation
of that exact commit passed the complete focused suite (**190 tests / 269 subtests**),
all **26** installed-wheel HTTP tests, package parity for all **97** web JSON assets,
synthetic schema-15 migration/deep verification, strict source-only and
editable-install mypy 1.20.2, Ruff, compilation, synchronization, documentation and
diff checks. Full cloud discovery remained **650 tests**: **617 passed + 33
Tickerd-dependent skips**, plus **652 passing subtests**. Tickerd absence also blocked
an unpatched successful `system.info`, and the cloud proxy prevented provisioning
mypy 2.3.0; both paths passed locally and no actionable Spine failure was found.

Next steps are separately authorized deployment/canaries and Kinflow integration
acceptance. Backend validation does not complete IR-16 or the consumer portion of
IR-15, and no deployment, staging change or consumer implementation is claimed here.

### Authority and delivery boundary

Build against [independent activity reads](../specs/independent-activity-reads.md),
its [machine-contract companion](../specs/independent-activity-read-contracts.md),
the [read registry](../contracts/spine.trusted-web-read-registry.v1.json),
[projection rules](../contracts/trusted-web-read-projection.v1.json),
[normalization and budgets](../contracts/trusted-web-read-normalization.v1.json),
[cursor protocol](../contracts/trusted-web-read-cursor.v2.json),
[schema pins](../contracts/trusted-web-read-schema-pins.v1.json), and
[fixture manifest](../contracts/independent-activity-read-fixture-manifest.json).
These artifacts, not this plan, define wire behavior and exact limits.

The deliverable is the complete initial read registry: two POST command routes for
`schedule.show` and `item.occurrences`, `POST /api/v2/agenda`, and selected-identity
`GET /api/v2/read-capabilities`. An accessible event must remain readable when an
unowned or inaccessible downstream task follows it. An accessible follow-source
task still requires its own authorized, current temporal-source proof; otherwise
its time is unavailable, not guessed from a stored deadline.

Preserve v1 API/registry/pins and complete-or-deny behavior, direct CLI behavior,
all write authorization/replay rules, canonical recurrence identity, workers and
delivery semantics. No v2 writes, identity/authentication redesign, ownership repair,
task-creation ownership provisioning, facets, advisory execution, or deferred
resilience campaign belongs in this slice. No new service is needed: extend the
existing `spine.web` backend. No canonical data migration is assumed.

### Implementation order

1. **Establish bounded selection and shared read infrastructure.** Use the existing
   `src/spine/web/service.py`, `permissions.py`, `contracts.py`, and `http.py` as
   integration seams, keeping new projected reads separate from v1 graph admission.
   Inspect query/index support for authorized candidates, temporal dependencies,
   section evidence and indexed creation-receipt selection. Record either a supported
   no-migration conclusion or the concrete required query/index migration with its
   normal manifest and migration tests; do not assume a full hidden-graph scan is
   acceptable. Implement exact normalization, mandatory calendar-format validation,
   shared read context, consistent source snapshots, and separate core/optional
   budgets from the machine artifacts. Reuse canonical engines without invoking
   receipt-bearing mutation commands or introducing read-time repair.
2. **Implement authorized core and temporal projections.** Build root admission and
   closed field allowlists shared by all three reads. Reuse canonical recurrence
   expansion, overlays, timezone resolution and temporal-binding freshness rules;
   do not re-derive occurrence IDs. Traverse only required authorized time sources,
   not downstream followers. Implement available/not_scheduled/unavailable time,
   event-start/task-due placement rules and generic direct denial. Cover the reported
   Science-class/following-task case with real local domain fixtures immediately.
3. **Complete sections and agenda assembly.** Implement all eleven detail sections
   and the four agenda section states using their field-to-authority predicates.
   Authorize before selection, counting and pagination. Keep absent and undisclosable
   singleton evidence equally null; empty authorized summary buckets remain non-null.
   Do not release raw receipt/rendering/provider payloads. Add canonical resolved
   agenda entries followed by unplaced authorized cores under the combined limit;
   temporal coverage and pagination remain distinct. Optional context failures may
   degrade only that context, never mask failed root admission or release checks.
4. **Finish freshness fences and continuation before enabling routes.** Revalidate
   identity selection, account-subject binding revision, authorization epochs and
   timed grant/membership activation or expiry in a fresh release snapshot. Fence
   relevant source versions on first and later pages. Implement the separate v2
   HMAC cursor codec and computed vectors, fixed original expiry, section/stream
   binding, query normalization and authorized source hashes. Hidden follower
   mutations alone must not invalidate independent event facts. Use deterministic
   clock and assembly hooks to test races; do not rely on timing sleeps. Keep these
   fences in the shared read path so no route can omit them.
5. **Integrate HTTP, package and activate the complete contract family.** Retain
   selected-identity admission, Origin/CSRF protection, request bounds, no-store
   responses and generic errors. Wire all four routes, validate responses, package
   the exact new registry/transitive schemas/artifacts and add runtime declarations
   with pin parity checks. Missing/mismatched required assets must fail closed.
   Advertise v2 only when the complete initial registry and behavioral gates pass;
   no partial-capability advertisement or silent fallback. Keep the v1 codec and
   command registry unchanged and do not expose these projections as CLI v1 output.
6. **Verify, document and hand off one releasable backend.** Run the acceptance
   gates below. Update affected contract/spec implementation-status declarations,
   host-neutral operator/API documentation, README orientation and the existing
   [Kinflow handoff](INDEPENDENT_READS_KINFLOW_HANDOFF.md) to match actual behavior.
   Provide exact supported versions, example public responses, failure/cache rules,
   migration assessment and deployment/rollback instructions. Do not mark Kinflow
   adoption or staging verification complete based on backend tests.

### Runtime acceptance and evidence

- Map IR-01–IR-15 to executable backend/HTTP tests with real canonical item,
  recurrence, ownership, permission and binding fixtures; IR-16 is the consumer
  integration gate, supported by backend fixtures but verified in Kinflow.
- Exercise independent event/occurrence/agenda success, legitimate visible related
  items, generic direct denial, and indistinguishable missing versus hidden context.
  Include hidden-graph growth, protected nested evidence and cursor/hash inspection;
  no hidden-dependent count, capacity result or existence explanation may leak.
- Prove stale/unavailable own-source time never releases an old due date; cover
  resolved-empty recurrence, unscheduled tasks, unplaced cores, DST/all-day/UTC,
  overrides/exclusions and terminal lifecycle against canonical engine output.
- Exercise first-page and continuation races, grants appearing/disappearing through
  time without epoch writes, version guards, identity switches, cursor tampering,
  cross-route/section replay, fixed expiry and combined agenda limits. Hidden-only
  follower changes must leave independent snapshots valid absent a global epoch change.
- Trace/read-check success and failure paths to prove no durable domain writes,
  receipts, provenance regeneration, work creation or sends. Test budget boundaries
  and optional degradation without consuming core reserve. Preserve existing v1,
  CLI and cross-resource write denials, including writes attempted after a v2 read.
- Extend `tests/test_independent_activity_read_contracts.py` and add dedicated
  runtime/HTTP tests without replacing existing expectations in
  `tests/test_trusted_web_runtime.py` and `tests/test_trusted_web_contracts.py`.
  Run focused tests first, then the full project suite with its required local
  dependencies, lint/diff hygiene and installed-package contract checks. Record exact
  commands/results and any genuine environment limitations in SPINE-015.

### Release and consumer sequence

Backend completion means implemented contracts, passing runtime gates, packaged pins,
and an actionable handoff—not a deployed capability. On separately approved deployment,
preserve the ledger and existing worker, follow any demonstrated migration requirement,
and verify service health plus v1 and v2 canaries. Use controlled mixed-access fixtures;
do not repair ownership or send real reminders as a test shortcut.

Kinflow then adopts the exact advertised capability, canonical occurrences and
structured time/section states. Verify IR-16 late-response/identity-switch handling
and IR-15 mixed-client/rollback behavior in that repository. Capability loss clears
v2 caches/cursors and retains explicit unsupported/legacy failure behavior; it must
not turn into a fabricated empty calendar. Record backend delivery, staging validation
and consumer adoption as separate evidence so SPINE-015 closes only when its agreed
end-to-end acceptance is met.

## Delivered Sustaining Slice: Canonical Owner-Scope Discovery

Schema 11 implements the contract in `specs/owner-scope-discovery.md` as a bounded read-only `owner_scope.list`
projection so agents can discover active system, subject, and subject-group owner
scopes before creating archetypes, notification profiles, and bindings. The slice
removes routine table knowledge from owner selection while retaining existing
per-owner catalog list commands. It requires closed schemas, fixtures, cursor and
generation tests, indexed bounded selection, runtime registry parity, and a no-write
proof before advertisement.

## Delivered Slice: Deterministic Notification Rendering

The schema-9 runtime now turns admitted ordinary reminder work into deterministic,
concise `en-CA` prose at attempt start. Rendering uses the proposed attempt time plus
current canonical title, target, item type, pinned target timezone, occurrence or
follow-source binding evidence, and primary location. Relative phrases cover the
six-hour window; longer horizons use calendar wording such as `at 2 PM tomorrow`.

Each rendering is immutable evidence linked one-to-one with its side-effect attempt.
The rendering and `attempt_status=started` row commit atomically, the OpenClaw request
envelope binds rendering identity/content hash/exact body, compatible replay cannot
authorize another transport call, retries receive new attempt-time evidence, and
`schedule.show` nests stored evidence under the corresponding attempt. The public
schema, schema-object manifest, computed vector, failure oracles, migration, runtime
capability declarations, and operator documentation ship with the implementation.

## Delivered Sustaining Slice: Scheduler Planning and Durable No-Op Suppression

The Tickerd-driven horizon cycle now performs bounded read-only Spine planning before
dispatching receipt-bearing provenance or notification-work operations. Active policy
presence alone no longer causes materialization. A plan dispatches only when it can
create missing actionable work, repair recurrence provenance needed by the evaluated
horizon, or reconcile stale cancellable work with `status=eligible`, zero attempts,
and no side-effect-attempt evidence.

Past exhausted one-shot and bounded policies, already-materialized opportunities, and
recurrence horizons with no qualifying occurrence now produce zero ledger growth.
`deliver_within` remains eligible through its exact grace interval; disabled-policy
work remains discoverable for reconciliation; existing retry, in-progress, and
terminal work remains protected history. The dispatch limit counts actionable plans
rather than raw active-policy rows, preventing exhausted items from starving later
work. Explicit `notification_work.materialize` retains its receipt-bearing
zero-selected, all-retained, changed, collision, and replay semantics.

Behavioral proof covers exhausted and future one-shots, exact late grace, local-time
target-relative expansion, equivalent-work suppression, explicit no-op receipts,
policy-edit and policy-disable reconciliation, exhausted and active recurrence,
repeat-cycle provenance suppression, and dispatch-limit fairness. The complete suite
passes without a schema migration or public command change.

## Delivered Fat Slice: Atomic Schedule Creation

The audited `spine.schedule-create.v2` contract is implemented as one environment-sized delivery. The operator-facing `schedule.create` command creates an event or task, its local-instant anchor, optional archetype and notification-profile application, optional inherited recurrence, complete initial reminder-policy set, optional occurrence provenance, and optional bounded notification work in one transaction and returns one replay-safe composite receipt.

The delivery includes:

- transport-neutral command registration plus the `spine-command ... schedule create` CLI alias;
- normalized `CommandContext.delivery_target_defaults` resolution without route creation or approval;
- exact timezone-version pinning, fail-closed initial local-time resolution, and internal UTC horizon normalization;
- direct reuse of canonical recurrence, notification, provenance, opportunity, and work engines without public subcommand chaining;
- one version-`1` item, one composite audit, and one composite command receipt with full rollback on any child failure;
- compatible replay from stored result evidence, deterministic dry run, and post-commit receipt/evidence verification;
- behavioral coverage for event/task, recurrence, policy-only/materialized branches, routes, DST, replay, semantic uniqueness, injected rollback, and the no-send boundary; and
- runtime command/version declarations plus agent/operator documentation aligned with the executable surface.

Behavioral proof covers non-recurring events, recurring tasks, policy-only and bounded branches, named and explicit routes, recurrence provenance, response-schema conformance, replay without current-environment re-resolution, dry-run identity equivalence, DST ambiguity rejection, task-role semantic uniqueness, injected failure after each write phase, and the no-send boundary.

This original slice required no schema migration because schema 7 already owned every canonical row required by schedule creation. Schema 8 was later added for explicit relative temporal bindings.

## Delivered P0: Canonical Schedule Verification

The `spine.schedule-show.v1` read model is implemented as the operator verification boundary over the current schema. It returns current item and schedule facts, concrete timezone-version and UTC-resolution evidence, recurrence, current notification policies and intent IDs, bounded work and attempt detail, route snapshots, relations and temporal bindings when requested, complete status counts, and separate authored/opportunity/work/delivery lifecycle dimensions. The direct CLI `--item-id` and `--include` form maps to the same transport-neutral command request.

The related documentation audit treats `notification_policies.policy_id` and the public `notification_policy_id` alias as distinct intentional surfaces, replaces item-specific operator SQL with `schedule.show`, and documents `timezone_database_version.kind=system_current` as a one-time pin to a concrete version. Omission remains invalid and compatible replay retains the original resolved version.

## Delivered Operator Layer: Compact Receipts and Countdown Builder

The `spine.schedule-compact.v1` CLI projection provides audit-complete, chat-sized success output for `schedule.create` and `schedule.show` while retaining full JSON as the default. It carries item/command/receipt identity, scheduled time and pinned timezone data, policy and intent IDs, bounded work identity, route source/target references, and separate authoring, expansion, materialization, attempt, and outcome states.

The read-only `schedule.build` command implements `spine.schedule-countdown-builder.v1`. It compiles an explicit reference instant plus relative event delay and reminder cadence into a normal, fully pinned `schedule.create` request. Its first tested profile—event in two hours, remind every 30 minutes until start—resolves the route and timezone version, bounds four work opportunities, performs no write, and feeds the existing atomic authoring path unchanged.

## Delivered Fat Slice: Operational Schedule Lifecycle

`specs/schedule-operations.md` defines the implemented contract family for daily schedule operation after creation:

- `agenda.show` provides one bounded cross-item local-time agenda with recurrence expansion and snapshot-bound pagination;
- `schedule.update` atomically changes whole-item schedule truth, whole-series recurrence, reminder policies, and delivery routing while reconciling obsolete never-started work and optionally materializing a replacement horizon; and
- `schedule.cancel` performs a type-neutral terminal transition and cancels all never-started notification work without rewriting started or terminal evidence.

The implementation is one environment-sized service-layer slice over the canonical scheduling engines rather than public subcommand chaining. It declares the complete version family, exposes all three commands through transport-neutral dispatch and the generic CLI, writes deterministic receipts and audits, preserves immutable canonical detail, supports dry run and replay, and has behavioral coverage for agenda selection/cursors, recurrence replacement, reminder replacement, reconciliation, bounded materialization, cancellation, and no-send behavior. This slice itself required no migration.

## Delivered Fat Slice: Relative Temporal Bindings and Atomic Related Tasks

`specs/relative-temporal-bindings.md` is implemented as one schema-8 family. `schedule.related_task.create` atomically creates a normal task, concrete due anchor, stored `part_of` relation, explicit `snapshot|follow_source` binding and immutable first revision, optional reminders, optional bounded work, one audit, and one receipt. A selected recurring source also creates or refreshes bounded `consumer=temporal_binding` occurrence provenance in that transaction.

`schedule.binding.list` provides bounded state-ordered discovery with generation-bound cursors. `schedule.binding.reconcile` resolves one follow-source binding at a time, creating an ordinary next task version when derived due time changes, refreshing only binding evidence for source-only changes, applying terminal/detach/decision outcomes, and reconciling notification work without sending. Tickerd's horizon cycle invokes only automatically eligible branches.

Safety is independent of sweep cadence: direct due replacement is rejected while a follow binding governs the task, agenda/readback expose stale or decision state without erasing the task, and work processing checks binding freshness before a side-effect attempt can start. Structural schemas and initial fixtures live in `contracts/relative-temporal-binding-fixture-manifest.json`; runtime coverage includes atomic rollback, replay, dry run, selected occurrences, source movement, source-only refresh, snapshot divergence, cursor invalidation, scheduler terminal handling, agenda actionability, and stale-delivery rejection.

## Delivered Additive Slice: Primary Schedule Location

`specs/schedule-primary-location.md` activates the existing canonical `locations` and
version-scoped `item_locations` model across the high-level scheduling surfaces without
adding another location authority or a schema migration. `schedule.create` and
`schedule.update` accept closed inline-create/reference forms; `schedule.show` and
`agenda.show` expose an explicitly requested clean view; `schedule.build` passes the
public authoring value through; and compact create/show receipts preserve the complete
bound view when present.

The implementation derives deterministic location and item-location identities,
copies retained primary roles across item versions, preserves immutable historical
rows on replace/clear, validates references inside the transaction, and snapshots
replay evidence. Location timezone remains descriptive and cannot alter schedule time,
location-only mutation does not stale recurrence provenance or reminder work, and
authoring still performs no send. Structural fixtures plus behavioral tests cover
inline/reference creation, dry run, replay after metadata refresh, read projections,
no-op/copy-forward behavior, replace/clear, missing references, rollback, work
retention, and runtime capability declarations.

## Delivery Goal

Ship one environment-sized implementation that supports the complete path from a structured recurrence or notification command to deterministic virtual results, canonical relational state, durable notification work, Tickerd processing, and a recorded adapter attempt.

The delivery is intentionally broad because recurrence identity, occurrence provenance, notification scheduling, reconciliation, and work authorization are one connected system. Internal gates isolate faults; they are not separate deployment units.

## Authority Map

- `specs/recurrence.md`: recurrence normalization, identity, expansion, mutation, lineage, and occurrence provenance.
- `specs/notifications.md`: notification schedules, opportunities, late handling, materialization, and reconciliation.
- `specs/notification-rendering.md`: deterministic attempt-time prose, immutable evidence, and adapter-envelope binding.
- `specs/operational-resilience.md`: draft cross-cutting resource bounds, failure containment, recovery, dependency admission, and sustained-operation proof.
- `specs/ontology.md`: relational authority and lifecycle invariants.
- `specs/agent-command-contract.md`: public command and receipt behavior.
- `specs/schedule-show.md`: canonical aggregate schedule and delivery-lifecycle readback.
- `specs/schedule-operator-tools.md`: relative countdown compilation and compact operator projection.
- `specs/schedule-operations.md`: implemented cross-item agenda and atomic schedule update/cancel reconciliation lifecycle.
- `specs/schedule-primary-location.md`: implemented primary-location authoring, mutation, builder, readback, and compact-projection extension.
- `specs/relative-temporal-bindings.md`: implemented atomic related-task creation, binding persistence/state, bounded discovery, reconciliation, and attempt freshness.
- `contracts/schemas/recurrence-*.schema.json` and `contracts/schemas/notification-*.schema.json`: public machine shapes.
- `contracts/vector-manifest.json`: computed identity and behavior evidence.

## Delivered Surface

### Deterministic scheduling engine

- Canonical `local_date`, `local_instant`, and `instant_utc` schedule facts.
- `DAILY`, `WEEKLY`, `MONTHLY`, and `YEARLY` frequencies.
- Positive intervals, count and inclusive-until bounds, selector defaults, weekday/month/month-day/set-position selectors, and week starts.
- Invalid-calendar-date omission, pinned timezone facts, nonexistent-local omission, and earliest-instant ambiguous-time resolution.
- Rdates, exdates, detail/lifecycle overrides, moved occurrences, duplicate collapse, deterministic ordering, diagnostics, density limits, bounded ranges, and revision-bound cursors.
- Exact original-schedule and expressed-time range behavior, including occurrences moved into the requested expressed range.

### Canonical persistence and migration

- Schema version 8, retaining schema-7 recurrence and notification authority while adding explicit temporal-binding headers, immutable revisions, and a cursor-invalidation catalog generation.
- Occurrence provenance snapshots, slot uniqueness, supersession, and unresolved-range reports.
- Stable notification-intent identities, immutable policy versions, structured schedule rows, boundaries, selectors, and occurrence target selectors.
- Opportunity-bound work snapshots and fail-closed work/attempt constraints.
- One transactional migration bundle with clean-prior-schema, structural, constraint, rollback, and scheduling-data preflight coverage.
- One active scheduling authority after migration.

### Commands and mutations

- Structured recurrence authoring on event-start and task-due anchors.
- `item.occurrences` with bounded pagination and diagnostics.
- `recurrence.instance.add`, `.remove`, and `.override`.
- `recurrence.series.edit` with `one`, `this_and_following`, and `whole_series` scopes.
- `occurrence_provenance.regenerate` with closed effects and report behavior.
- `reminder.create`, `.edit`, and `.disable` for structured notification policies.
- `notification.opportunities` and `notification_work.materialize`.
- `schedule.show` with bounded policy, work, route, receipt, and attempt evidence.
- `schedule.related_task.create`, `schedule.binding.list`, and `schedule.binding.reconcile`, plus relation/binding schedule readback and agenda actionability.
- Deterministic replay, stale-version checks, dry runs, receipts, and atomic item/supporting-set writes.

### Notification and delivery path

- Once, explicit-offset, fixed-elapsed repeat-window, and local-calendar notification schedules.
- Item, each-occurrence, and selected-occurrence application scopes.
- Stable intent, schedule, slot, opportunity, cursor, and work identity.
- Explicit late handling and deterministic opportunity diagnostics.
- Duplicate-safe materialization and unstarted-work reconciliation after policy, target, routing, recurrence, occurrence, or lifecycle changes.
- Tickerd horizon reconciliation, observe-only execution, active bounded execution, and fake OpenClaw evidence.
- `side_effect_attempts` as the sole adapter-attempt ledger.

### Contract evidence

- Full Draft 2020-12 validation for all schemas, manifests, and contract fixtures.
- Computed recurrence and notification vectors generated through the executable normalizers and expanders.
- Published canonical inputs, normalized output, preimage JSON, digests, and expansion results for the two primary scenarios:
  - every three days at 08:00 local;
  - every hour during the six hours before an event.

## Final Acceptance Evidence

The fat slice passed the following consolidation and proof campaign:

1. Keep normative specs, README, operator guide, and this plan aligned with the executable surface.
2. Remove dead prototype helpers and obsolete golden artifacts so only the canonical command family is discoverable.
3. Run strict type checks and focused style checks over every changed scheduling module.
4. Run the complete test suite with the sibling Tickerd source available so integration tests execute rather than skip.
5. Run the official schema/fixture validator and computed-vector corpus independently.
6. Rehearse migration from a clean schema-version-6 ledger, migration preflight rejection, injected rollback, and post-migration verification.
7. Run a bounded canary sequence: seed, observe-only, active with fake OpenClaw, inspect work and `side_effect_attempts`.
8. Review the diff for one-authority behavior, accidental direct-send paths, secret material, and unrelated user changes.

## Acceptance Campaign

The environment handoff should support one concentrated user test campaign:

1. Author every three days at 08:00 in an IANA timezone, cross a DST boundary, and verify stable pagination and identity.
2. Exercise weekly selected weekdays, monthly last-day, yearly selectors, local dates, and fixed UTC schedules.
3. Add, remove, move, and lifecycle-override occurrences; inspect immutable revisions and lineage.
4. Apply one, following, and whole-series edits, including a count-bounded split.
5. Author every hour during the six hours before an event, inspect six opportunities, materialize, and replay an overlapping range without duplicate work.
6. Author every-day-at-08:00-local notification cadence and verify wall-clock behavior through DST.
7. Target every occurrence and one selected occurrence; verify current provenance is required before work is authorized.
8. Edit recurrence, reschedule a target, change routing, disable a policy, and end the parent lifecycle; verify unstarted-work reconciliation and immutable started history.
9. Process materialized work through Tickerd and fake OpenClaw; inspect success, retryable failure, permanent failure, idempotency, and attempt evidence.
10. Consider a real OpenClaw canary only as a separate explicitly approved operation after all fake-path evidence is clean.

## Exit Criteria

The fat slice is ready for one environment patch only when all of the following are true:

- Every accepted recurrence and notification schedule surface is implemented across core logic, persistence, services, commands, responses, and tests.
- Equivalent commands on fresh ledgers produce byte-identical identities, hashes, order, cursors, effects, and receipts.
- Recurrence-bound work and side effects fail closed without active current occurrence provenance.
- Notification cadence and delivery retry remain observably distinct.
- Every adapter attempt is recorded in `side_effect_attempts` before the external boundary.
- The complete tests, strict type checks, focused style checks, official schema validation, computed vectors, migration rehearsals, and fake canary pass.
- The operator guide provides exact inspection, migration, rollback, and bounded canary instructions.
- No external send or deployment has occurred during implementation verification.

## Internal Gates

| Gate | Proof | State |
|---|---|---|
| Engine | Pure recurrence and notification normalization/expansion tests and computed vectors | Passed |
| Ledger | Schema-8 constraints, v6-to-v8 migration, preflight, and rollback tests | Passed |
| Commands | Authoring, reads, mutation, replay, cursor, and provenance tests | Passed |
| Notifications | Opportunity, materialization, reconciliation, and recurrence-binding tests | Passed |
| Delivery | Tickerd observe-only and active fake OpenClaw with durable attempts | Passed |
| Handoff | Full no-skip suite, documentation, migration rehearsal, and bounded fake canary | Passed |

## Deferred Beyond This Delivery

- governance-authority approval integration.
- Calendar and vendor adapters beyond the OpenClaw path.
- General daemon ownership in Spine; Tickerd remains the runtime owner.
- Conversational parsing as canonical truth; ingest must persist explicit structured facts.
- Dashboards and broad external projections.
- Release freeze-manifest promotion.

## Next Initiative: Operational Resilience and Boundedness

Historical initiative, now deferred by operator direction (2026-09-13). The heading
is retained for existing links; consult the backlog for current scheduling.

`specs/operational-resilience.md` is the draft authority for the next sustaining
initiative. It converts the storage-growth incident and the broader runtime sweep into
one cross-cutting contract without moving notification semantics into Tickerd or
granting automatic deletion authority over the ledger.

The planned delivery order is:

1. **Containment:** wire process-enforced Tickerd event-file limits at every Spine sink;
   retain host rotation/quota as defense in depth; expose storage pressure; validate
   retry configuration; implement `spine.tickerd-compatibility.v1` against Tickerd
   `0.2.0`, capability `tickerd.runtime-capabilities.v1`, and audited revision
   `ffe613c65ea3d6fc70a1dc3603c32068f06350df`; report that exact dependency; and add a transitional
   fail-closed dry-run size ceiling.
2. **Recovery:** isolate poison-item reconciliation failures; add bounded backoff,
   circuit breaking, and retry exhaustion; define in-progress lease recovery and
   ambiguous external outcomes through an accepted decision, ontology amendment,
   migration, readback, and operator workflow.
3. **Scalability:** replace full-fetch and count/offset automatic discovery with fair
   keyset traversal; make notification materialization continuation-complete; bound
   agenda/readback computation; and enforce request, text, collection, and expansion
   budgets at the core boundary.
4. **Qualification:** run the required idle/backlog/provider-outage/crash/tzdb/WAL/disk-
   pressure/large-ledger scenarios before declaring conformance.

This initiative does not subsume the future ledger-storage lifecycle below. It adds
budgets, alarms, stop conditions, and classification; archival or compaction still
requires its own explicit authority and recovery proof.

Runtime `0.2.0` completes the Tickerd compatibility portion of containment: exact
package/capability admission, `system.info.v2`, bounded worker event sinks, pre-cycle
storage pressure stops, and a process-local durability latch. Retry-budget validation,
the transitional dry-run ceiling, broader storage readback, and the recovery/scalability
items remain future slices.

### Future Horizon: Bounded Ledger Storage Lifecycle

Spine's ledger is canonical, append-oriented coordination evidence, so its storage
lifecycle must not be treated as ordinary log rotation. The recent scheduler no-op
suppression removes accidental idle growth; the remaining legitimate growth should be
measured in staging before retention or archival policy is designed. This horizon item
does not authorize automatic deletion, compaction, or archival.

The future work should proceed in this order:

1. Establish a post-fix storage baseline and a supported storage readback that reports
   database, WAL, table, index, and major evidence-family growth without requiring raw
   SQL from operators.
2. Classify every durable fact family as permanent canonical truth, replay/audit
   evidence, reconstructable derived data, archive-eligible evidence after semantic
   closure, or prohibited ephemeral telemetry.
3. Resolve the idempotency boundary before pruning command receipts: either preserve
   indefinite replay evidence or define a finite replay window backed by a compact,
   durable replay fingerprint or tombstone contract.
4. Specify explicit archival and compaction operations with immutable manifests,
   content hashes, verification, restore/readback behavior, and fail-closed handling.
   Delivery attempts and other safety evidence remain durable unless a normative
   retention rule proves otherwise.
5. Add disk budgets, growth alarms, and operator stop conditions. Spine must never
   automatically delete canonical evidence merely because a storage threshold is
   crossed.

Backups protect recovery but do not reduce the active ledger. WAL checkpointing only
controls the WAL sidecar, and `VACUUM` only reclaims pages after an independently
authorized retention operation. Rotating whole database files is not an acceptable
substitute because it would fragment Spine's canonical authority.

### Future Horizon: Archetype Facets and Workflow Recipes

Specification work started 2026-09-07: `specs/decisions/0004-versioned-item-facets.md`
and `specs/archetype-facets.md` define the proposed first facet slice. Decision 0004's
logical architecture was ratified on 2026-09-24; the companion facet specification
remains a draft and implementation is not authorized. The v0.2 bounded recheck passed; draft
machine schemas, structural fixtures and pure identity/type vectors were added on
2026-09-09. The first machine-contract audit identified replay-response alignment
and test-dependency scope issues; both were manually patched on 2026-09-12, with a
focused recheck subsequently passing with preserved boundary. Its only clarification
concerned wording in the recheck notes, not a source-contract mismatch. The hybrid
physical design in [archetype-facet-storage.md](../specs/archetype-facet-storage.md)
was accepted as v1.0 on 2026-09-25 after a bounded buildability audit and its manual
minor patch. The 2026-09-26 v0.6 logical amendment specifies permission resolver mappings,
authenticated cursor/source-snapshot semantics and exact notification continuity,
with `contracts/archetype-facet-integration.v1.json` and test-only oracles. Its targeted
v0.7 corrections passed the focused buildability recheck on 2026-09-26 with zero findings
and preserved boundaries. Implementation is sequenced above as SPINE-027–029;
remaining executable gates include exact DDL/object manifests,
migration fixtures and persisted/concurrent proofs of those contracts. In particular,
attempt-start policy resolution must survive multiple copy-forwards by stable intent;
source-event edits retain existing downstream follow_source invalidation. Shared
location references remain unavailable in the permission-enforced web subset until
their family owns a disclosure rule; the flight proof remains trusted-local. Static fixtures do not prove runtime
behavior. Workflow recipes and external observations remain separate future work;
current pack and web registries are unchanged.

Spine's current archetypes are intentionally thin, owner-scoped semantic identities.
Their future value should grow primarily through separately versioned capabilities
that bind to them, rather than through rigid event subclasses or an expanding set of
archetype-specific core tables. The facet delivery plan does not depend on the deferred
Operational Resilience and Boundedness campaign and does not authorize implementation.

The intended boundary is:

- Spine owns a generic, versioned facet substrate and the canonical facet values
  attached to immutable item versions.
- Reusable packs may define owner-neutral facet schemas and workflow recipes, but pack
  artifacts do not contain an operator's item data and do not execute at runtime.
- Domain-specific facts such as airline, flight number, provider, or opponent remain
  typed facet values unless a concept becomes broadly useful enough to promote into
  Spine's generic coordination model.
- External, volatile facts such as a live flight gate, delay, weather forecast, or
  vendor status remain provenance-bearing observations and must not silently overwrite
  canonical scheduled facts.
- Workflow recipes remain declarative authoring conveniences outside Spine. A
  deterministic runner or agent may expand an explicitly selected recipe through
  Spine's public commands; Spine owns the resulting items, relationships, temporal
  bindings, policies, and receipts.
- A future owner-scoped activation preference may record which exact recipe version is
  suggested, automatic, or disabled for an archetype, without moving recipe execution
  into Spine.

The architectural progression is retained below; steps 1–2 now have the accepted
design and reviewed machine-contract foundation described above. Their runtime proof
belongs to SPINE-027–029; steps 4–5 remain separate future work:

1. Accept an architecture decision defining the core-versus-facet promotion rule,
   schema ownership, immutable schema versioning, provenance, query/index requirements,
   and the boundary between canonical facts and external observations.
2. Specify a generic facet registry, versioned item-facet persistence, command
   authoring and mutation surfaces, deterministic validation, and complete readback.
   Arbitrary unregistered attribute bags and direct database writes remain prohibited.
3. Prove the substrate narrowly with `flight_details.v1`, covering airline, flight
   number, and typed origin/destination references while retaining departure, arrival,
   time-zone, lifecycle, and primary-location authority in Spine's generic model.
4. Specify external observation provenance and expiry before adding live terminal,
   gate, delay, or status enrichment.
5. Specify pack-distributed workflow recipes, deterministic plan/apply/verify behavior,
   owner-scoped activation preferences, and explicit authorization before allowing
   recipe-driven authoring.

Starter packs may anticipate these future references in design notes, but released
pack contracts must not claim facet or recipe capabilities until the corresponding
Spine contracts, migrations, commands, readback, and compatibility declarations exist.

### Future Horizon: Notification-Activated Contextual Advisories

The first contextual-advisory product path should enrich an explicitly selected
notification rather than create an independent, hidden scheduling system. The operator
selected notification-template activation and ordinary fallback on 2026-09-12, while
the advisory definition, governance decision, model/tool execution, and accepted
evidence remain separate versioned artifacts with distinct owners. This horizon does
not authorize implementation and does not expand the current notification-profile
contracts.

The intended boundary is:

- A notification template may optionally reference an immutable contextual-advisory
  definition and declare deterministic fallback behavior. It defines trigger timing,
  not executable logic, prompts, credentials, providers, or a runtime-selected plan.
- Spine remains the temporal and coordination authority. It owns deterministic
  opportunity and work identity, exact item or occurrence provenance, source and
  deadline freshness, derivative notification lineage, and delivery readback.
- A separate advisory definition bounds the objective, visible context, capability
  profile, tool/model/runtime budgets, evidence requirements, usefulness deadline,
  allowed outcomes, and whether intentional silence is permitted.
- The governance authority grants or denies capability. An external agent runtime may
  decide what to investigate only within that grant and cannot mutate Spine or deliver
  directly.
- Ordinary deterministic reminder rendering remains the reliable default. Advisory
  outage, timeout, denial, invalid evidence, or stale evidence normally falls back to
  the base reminder and must never be misreported as a successful no_action outcome.
- Accepted no_action also falls back by default; suppression requires explicit bound
  silence permission. Accepted content, fallback, and suppression share one persisted
  selection for one notification delivery identity. Late enrichment cannot create a
  second notification. Materialization failure after selection requires explicit
  recovery, not an automatic branch switch or another model run.
- Context is acquired near delivery under explicit freshness bounds. Temporal
  expansion remains model-free, and recurrence produces separately bound advisory work
  for each applicable occurrence.
- Reusable packs may eventually distribute owner-neutral advisory definitions and
  template activation references, but pack artifacts remain declarative and have no
  runtime or operator data.
- Proactive planning sweeps are a separate trigger model. They may reuse mandate, run,
  evidence, and governance machinery, but they must not inherit authority merely from
  notification-template support.

The delivery sequence should be:

Shared architecture drafting (SPINE-020) follows the protection and native-handoff
investigation. [Cross-System Execution Architecture](../specs/cross-system-execution.md)
is the proposed versioned source for the Impetus HLD and later component mappings.
Component specs reference an exact document version and committed source, without
copying authority or claiming automatic adoption. The initial draft does not select
a runner backend or close the native execution and advisory machine-contract gaps.

Before the advisory machine-contract step, apply the narrowly scoped architectural
protection amendment in [Decision 0005](../specs/decisions/0005-profile-scoped-advisory-execution.md)
and compare it against the [preservation checklist](design-notes/advisory-protection-preservation-checklist.md).
This is the selected specification-only task SPINE-017, not selection of the broader
SPINE-011 horizon or general workflow implementation. Native field correlation,
run/attempt/retry and budget ownership, and freshness handoff must be settled before
the advisory contracts are finalized. Future people/responsibility or facet context
uses its own authoritative contracts when consumed; those implementations and general
workflow support do not become blanket prerequisites for basic event enrichment.
A later bounded audit should examine explicit preservation objectives and the three
extension cases without claiming implementation readiness or restarting deferred
resilience/storage campaigns. Current status and completion evidence live in the backlog.

1. Publish and operationally prove the Version 1 pack format using only archetypes,
   notification profiles, and owner-scoped default bindings.
2. Audit the reconciled notification-template activation/fallback direction in
   specs/contextual-advisories.md and settle the remaining definition/activation schema,
   work-kind, evidence-ownership, context-minimization, budget, and operator-surface details.
3. Specify immutable advisory definitions, notification-template references,
   deterministic fallback and silence semantics, per-occurrence identity, freshness,
   replay, reconciliation, and complete readback.
4. Define and audit cross-system capability, governance, submission, execution-result,
   and evidence-acceptance contracts before creating runtime adapters.
5. Implement one bounded read-only vertical slice: a location-bearing event, one
   target-relative template activation, bounded agent-selected research, and zero or
   one accepted advisory routed through ordinary notification delivery. Use the golf
   preparation scenario as a conformance example, not a hard-coded weather workflow.
6. Only after the Spine and advisory-runtime capabilities exist, introduce a new pack
   manifest version that may independently carry facet schemas, advisory definitions,
   and template activation references. Version 1 packs and installations remain valid.

The companion non-normative exploration is
docs/design-notes/scheduled-agent-autonomy.md. The existing
specs/contextual-advisories.md draft now records this selected direction. Machine
contracts, timing/selection race fixtures, native mapping, and implementation remain
future work; the prior selective-synthesis audit did not cover this subsequent change.

## Next Delivery: Trusted Multi-Operator Web API

First delivery: multiple trusted operators, initially two, selecting their identity
honestly in the web interface. Existing WhatsApp agent operation remains unchanged;
new protected chat admission or account-attribution integration is not a gate for this slice.
`specs/accounts-and-chat-attribution.md` owns accounts and attribution;
`specs/identity-and-access.md` owns authentication/delegation architecture;
`specs/permissions.md` owns resource permissions, group roles, and access modes.

Use `access_mode=multi_user` and `identity_mode=trusted_identity`. Accounts bind to
distinct subjects; owners, roles and grants govern the selected identity's operations.
No automatic full-scope grant for both operators and no impersonation protection claim.
Restrict deployment to trusted devices/operators. Unknown identities never fall back
to an operator. Single-operator full scope remains a separate optional access mode.

`specs/permission-enforcement-and-web-admission.md` preserves the broader normative draft:
physical ownership/role/grant revisions, an exhaustive current-command disposition,
verified web sessions, access epochs, bounded queries, receipt linkage and delivery
authorization. Section 1 separates the immediate trusted slice from the preserved
deferred protected path; it declares no runtime or schema support.

`specs/trusted-multi-operator-web-api.md` now drafts that first service slice: honest
per-request identity context, local plan/apply provisioning, thirteen allowlisted
scheduling/catalog-use commands, scoped agenda and unscheduled-item reads, permission
checks, atomic owner/attribution evidence, replay and bounded service operation.
It preserves current task-completion behavior rather than claiming that completion
automatically cancels all queued work.

### Audit Status

- Web API draft committed in `63aee41`; manual corrections committed in `a0f9da1`.
- `trusted-multi-operator-web-api-contract-audit-001`: `pass_with_minor_clarification`,
  boundary preserved; one terminology clarification and one stale schema reference.
- `trusted-multi-operator-web-api-contract-audit-002`: focused recheck `pass`, boundary
  preserved, zero findings. The corrections use canonical `access_epoch` /
  `expected_access_epoch` and align the schedule-create reference to schema 12.
- Reports are retained under `whetstone_runs/` in each run's `change_audit/` directory.
  This is bounded logical consistency evidence, not full convergence, runtime verification
  or qualification of every future permission/authentication feature.

No additional broad spec draft or routine audit loop is scheduled now. Resolve concrete
gaps exposed by codification with narrow updates to the existing authorities; escalate
material product/boundary decisions instead of inventing them in schemas or runtime code.

### 1. Codify the Contracts — Initial Bundle Added

The first bundle is indexed in [TRUSTED_WEB_CONTRACTS.md](TRUSTED_WEB_CONTRACTS.md):
closed registry, pinned inner schema dependencies, HTTP/provisioning/evidence schemas,
plan/ID vectors and positive/negative fixtures. The dedicated static suite checks these
artifacts; runtime tests now accompany the `WEB-01`–`WEB-15` scenario mapping. Schema 13
and signed-wire vectors are implemented. Catalog nested-result authorization remains
an executable resolver concern, not a claim made by the broad canonical response schema.

Add machine-readable artifacts to this repository; this does not mean external publication
or deployment. Cover:

- HTTP request/response and error envelopes, identity selection, operator/context reads,
  scoped agenda/item projections and cursor encoding/normalization.
- Local `web_access.plan` / `web_access.apply` provisioning, normalized plan hashes,
  explicit operation paths, registered row-ID roles, effects and failure shapes.
- Minimal account/access persistence and receipt-attribution linkage, including the
  shared access epoch and atomic ownership/evidence requirements; align the ontology
  and migration design without adopting the entire deferred authentication model.
- The closed thirteen-command web registry with pinned inner request/response versions,
  required contracts, resource/effect resolvers and projection rules. Do not change the
  canonical inner CLI families or advertise unimplemented web capabilities.
- Positive/negative/replay/concurrency fixture scenarios mapped to `WEB-01`–`WEB-15` in
  the web spec. Define expected state/evidence as well as wire shapes; schema validation
  alone is not proof of permission or transaction behavior.

Exit gate: artifacts validate, registry/fixture coverage is checked, and no unresolved
logical decision prevents the backend from being implemented. Runtime-dependent oracles
remain explicitly pending until exercised in the next stages.

### 2. Cohesive Backend Slice — Implemented

Spine 0.4.0 adds the optional `spine-web` entry point, local plan/apply provisioning,
schema-13 access heads/history and owner indexes, complete-or-deny resolvers, shared
outer transactions, exact runtime pins, signed cursors, bounded private HTTP admission,
and no-write reads. Existing local CLI and worker remain full-scope. See
`docs/TRUSTED_WEB_OPERATIONS.md` for provisioning and paired rollback.

The original delivery scope below remains the checklist:

Build the minimal migrations, account/subject selection and permission state, local
provisioning commands, bounded HTTP service, scoped reads and allowlisted scheduling/
catalog-use handlers. Reuse shared transaction-owned command services, not CLI subprocesses
or separately committing composites. Commit owner/attribution facts with canonical effects
and receipts; preserve replay, current versions and all existing scheduling capabilities.

Include readiness, request-integrity checks, capacity limits and bounded diagnostics.
Use established HTTP framework mechanisms without adding authentication/session machinery.
Keep the browser GUI as a separate follow-on deliverable; the backend must be testable
with an API client and fixtures without a completed GUI. These are internal implementation
gates, not a requirement to deploy many small intermediate slices.

### 3. Verification — Local Checks Added; Deployment Gates Remain

The runtime suite exercises all thirteen commands, canonical scheduling results,
private/group rights, route approval invalidation, same-ID concurrent creates, local
writer contention, stale revisions/cursors, failure rollback, immutable access history,
1,000 idle reads, and a ledger with 100,000 unrelated receipts. Budgets remain fixed;
overflow returns capacity rather than false completeness. No external transport was
invoked. Full regression verification remains required for each release.

Still perform the network/TLS and two-device staging acceptance below. Actual browser
identity-switch/discard behavior belongs to the forthcoming GUI, not these backend tests.


Execute the `WEB-01`–`WEB-15` oracles, focused contract/runtime tests and the appropriate
full regression suite. Explicitly cover two distinct selected subjects; member/admin/owner
and private/group boundaries; denied nested/history disclosure; default profiles and custom
reminders; recurrence/location; task completion versus work reconciliation; and unchanged
local CLI/worker behavior. Test identity-switch correlation using a client harness; reserve
actual browser cache/late-response UX verification for GUI acceptance.

Exercise same-ID retries after ambiguous outcomes, atomic rollback, foreign-ID disclosure,
access-epoch changes, stale cursors and simultaneous CLI/web/worker activity. Benchmark
production-sized fixtures, qualify the proposed SQL/time/response ceilings and ratify any
adjustments explicitly. Prove bounded preflight and absence of read/idle receipt or log floods.
Passing static fixtures alone does not meet this gate.

### 4. Restricted Staging Deployment and Evaluation

After separate deployment approval, back up the ledger and provisioning evidence, migrate
with schema-compatible rollback/restore instructions, and explicitly provision both operators
and their intended scopes. Do not infer ownership or adopt every historical item automatically.
Verify allowed/disallowed reachability, readiness, permission-aware readbacks, canonical
schedule canaries and continued local worker operation; observe resource use and retry behavior.
Use controlled fixtures or separately approved sends, not unsolicited delivery canaries.
Update generic operator guidance and report residual limitations. Browser UI design/build
and its visible unverified-identity warning remain a separate tracked follow-on, required
before calling the operator-facing web experience complete.

### Boundaries Preserved Throughout

Unsupported commands or unresolved ownership must fail, not imply full access.
Owner-only item transfer and admin/owner-approved member route use are ratified policy;
their full administration UI and future delivery-security machinery need not ship first.

Defer verified web sign-in, automated/WhatsApp-code recovery, executor tokens and
protected agent admission. Manual host-side account/binding repair is enough recovery
now. Retain the stronger specs for later qualification; do not make authentication-method
selection a blocker for the trusted web interface. The bounded logical audit is complete;
contract codification and executable verification remain delivery gates.

Keep the CLI as a direct trusted-local full-scope path for now. The web backend does
not shell out to it; both reuse command/services code. Mixed CLI/web/worker operation
needs concurrency and replay verification. Moving CLI behind a service is a separate
future enforcement choice, not a prerequisite for facets or accounts.
Existing trusted-local worker delivery continues without claiming per-user mandate
enforcement. Stronger audience/derivation decisions gate those deferred protected features.

Protected executor and OpenClaw qualification drafts remain future work. Preserve the
provisional inspection note without requiring new instrumentation or token machinery
for current trusted-local staging. No deployment or external audit is authorized
merely by this roadmap entry.
