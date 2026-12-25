# Calendar reads fail as accessible history grows

Measured 2026-12-13 · Recorded 2026-12-16 ·
[SPINE-112](../BACKLOG.md#spine-112--calendar-reads-fail-as-accessible-history-grows)

**Hold the 0.17.0 rollout.** A family can lose relationship details and
then the entire calendar by adding older activities, even when the month
being viewed has not changed. The failures affect the application calendar
read path. This assessment does not change the [calendar contract](../../specs/application-calendar-contracts.md)
or establish a limit on scheduling or delivery.

**Start here: [Ratification readiness](#ratification-readiness)** (2026-12-25).
The following links and experiments preserve the sequence of trials,
including failed alternatives. Use the readiness section for the current
recommendation, evidence scope and unresolved gates.

**[Design closure trial](#design-closure-trial):** The reader uses an
upfront, occupancy-independent quote, not the historical residual-cost
calculation. The writer reserves separately for resolution and cleanup.
The links below summarize earlier checkpoints at the time of each run.

**[Combined direction trial](#combined-direction-household-trial):**
80 roots, 98 entries and complete context at ten years. This supersedes
the [density comparison](#household-density-comparison) for the tested
shape only. The first [household trial](#household-acceptance-trial)
used separate direction probes and a shared proof allowance.

**[Earlier cost and planner disposition](#fixed-inventory-cost-trial):**
Existing provisioning can strand groups above its validation capacity.
Net-batch prevention selected for the design. Neither the old label-only
proof counts nor an index name suffice. No live writer cutoff or release clearance.

**[Precomputed membership eligibility](#precomputed-membership-eligibility):**
Both pages held through 1,000 inactive groups on the target build.
The new posting work is bounded separately; no full writer budget yet.

**[Managed schema and writer trial](#managed-schema-and-writer-experiment):**
Persistent guards closed the tested writer gaps. The group-key reader
still refuses at fixed rights; keep the hold.

**[2026-12-24 service-interpreter HTTP experiment](#service-interpreter-http-experiment):**
The two pressure comparisons held on the service library with the
experimental reader. No v2 endpoint, ratification or rollout clearance.

**[2026-12-24 Cortext1 system SQLite](#cortext1-system-sqlite-replay):**
The two pressure pairs fit the target system build in isolated SQL replay.
The installed service and an integrated request bound are not qualified.

**[2026-12-24 WAL reader and maintenance](#wal-reader-and-maintenance):**
Keep Option B provisional. Local Python still exposes two private-volume
cliffs. The second build is a comparator, not a qualified Cortext1 reader.

**[2026-12-24 setup and paging follow-up](#setup-and-paging-follow-up):**
Keep the directory guards. The bounded reader trial preserved page and
cursor availability; the current SQLite build still fails under pressure.

**[2026-12-24 Option B permission experiment](#option-b-permission-experiment):**
The two tied-start controls now fit. A directory cursor difference and
statistics-sensitive request failure remain. Keep the hold.

**[2026-12-24 snapshot and disclosure recheck](#snapshot-and-disclosure-recheck):**
One assembly and targeted release protect a coherent page without a second
calendar search. The revised tests still distinguish private-only cases
near resource limits. Do not ratify or roll out.

**[2026-12-23 query experiment](#query-experiment-2026-12-23):** The draft
range and neighbor seeks kept the same answer and cost through 1,000
items in the fixed-month controls. Cold SQLite statistics and grant
transition costs still invalidate a general budget claim. Keep the hold.

**[Connection and grant validation](#connection-and-grant-validation):**
One connection helped, but **do not ratify that read plan**. The
same visible result can still switch from success to 503 because of
future grants or cold metadata. These are disposable experiments, not
observations of a deployed v2 service.

**Ownership decision (2026-12-23):** [Require ownership at creation](../../specs/mandatory-item-ownership.md)
and resolve existing gaps in the [offline cutover](../../specs/application-calendar-storage.md#5-ownership-cutover).
The read-only inventory found many ownerless items but few links per
item. The most connected case was a recurring event with already-owned
children. That count can grow: inventory again at migration, do not set a
degree limit from the observation. Removing the publication key changes
the neighbor plan. See the [recheck](#owned-neighbor-recheck) for the new
measurements; the original query experiment describes the prior draft.

## What changed as history grew

The test requested December 2026 in UTC with 29 events, one assigned task
and one `part_of` link from the task to an event. Only earlier, unrelated
events were added. Each ownership model used a separate disposable ledger.

| First failure for the same 30 visible items | Group total (older) | Personal total (older) |
|---|---:|---:|
| People and links: HTTP 200, links unavailable | 46 (16) | 47 (17) |
| Links alone: HTTP 200, links unavailable | 48 (18) | 48 (18) |
| People and links: HTTP 503 | 48 (18) | 49 (19) |
| Basic calendar or links alone: HTTP 503 | 49 (19) | 50 (20) |

These are observed thresholds for this fixture, not universal item limits.
An unavailable section is **not** evidence of no links. HTTP 503 returned
`capacity_exceeded` without a result. At the basic calendar failure point,
asking for just December 1 or changing the links request to a page size of
1 or 100 did not restore access. The 100-, 300-, 500- and 1,000-item
catalogs failed all three monthly request shapes.

**Control:** With 30 personal items and 0, 270 or 970 additional items
owned by an inaccessible subject, people plus links still returned the
same items and link. Each request used 64 proof rows, 40,192 core and
8,780 optional SQLite VM steps. The trigger in this comparison was
readable history, not simply having more rows in the database.

## Why the whole request fails

[Discovery](../../src/spine/web/calendar_read.py) accounts for owners,
memberships and grants before date filtering. The [pager](../../src/spine/web/calendar_pages.py)
repeats discovery to check current access before releasing the response.
Both snapshots share the [100-row proof budget](../../contracts/application-calendar.v1.json).
For this group fixture, each pass needs one identity, one membership and
one ownership row per accessible item. At 48 items the two passes use
exactly 100 rows. At 49 they would need 102; the request stops at row 101.
Requesting the other person's label adds another proof per pass here.
Pagination limits the response, not this discovery work.

## Why links disappear earlier

The [link reader](../../src/spine/web/calendar_links.py) probes pairs of
independently readable endpoints to avoid letting private or opaque edges
change the result. It treats all other discovered items as possible
endpoints, even if they are unrelated. For R distinct result items and
S other readable items, the probe count is R² + 2RS. Cost is quadratic
in R and grows linearly with history when R is fixed.

| Total readable | Pairs | Initial reservation | Measured link SQL steps |
|---:|---:|---:|---:|
| 30 | 900 | 5,888 | 3,817 |
| 40 | 1,500 | 9,608 | 6,411 |
| 48 | 1,980 | 12,584 | 8,379 |
| 100 | 5,100 | 31,928 | 21,171 |
| 300 | 17,100 | 106,328 | 70,371 |
| 500 | 29,100 | 180,728 | 119,571 |
| 1,000 | 59,100 | 366,728 | 242,571 |

These are **per snapshot**. The initial reservation is
`128 + 12 × (R + S) + 6 × pairs`, before charges for edges and endpoint summaries.
[Optional sections](../../src/spine/web/calendar_sections.py) share at most
12,500 steps per pass. At 48 items the reservation alone exceeds that
allowance. At 46 group items, people used 656 steps, leaving 11,844.
The 11,840 reservation fit, but the additional 12 for the one edge did not.

The last column measures the actual SQL separately with a SQLite progress
callback on the synthetic ledger. It is not work performed by a rejected
HTTP request. This isolates the cost that would remain if discovery alone
were fixed. Reducing the reservation alone would also leave the underlying
growth intact.

## Release criteria

Recommended checks for the corrective design, not new wire requirements:

1. Repeat the personal and group cases at the failure boundaries and through
   1,000 readable items. Require the same 30 visible items, authorized
   assignment and link with no history-induced degradation. Check the
   single-day case and reassemble pages across different limits.
2. Measure proof rows and SQL work across both reads. Show that unrelated
   history no longer requires proving every item or probing every possible
   pair. Preserve bounded execution and explicit failure on genuine overload.
3. Keep earlier-start overlaps, recurrence exceptions, unavailable-time
   coverage and authorized out-of-range linked endpoints. Recheck access
   before release and reject stale continuations. Repeat the inaccessible
   history control and [private/opaque link regressions](../../tests/test_calendar_context.py).
4. Record the corrected measurements and add permanent automated tests.
   The [Kinflow adoption check](../IMPLEMENTATION_PLAN.md#calendar-backend-slices)
   remains separate.

## Reproduction and evidence

Spine 0.17.0/schema 25 working tree on `b88a929`, **including uncommitted
CAL5**; that commit alone lacks the routes. Python 3.14.6, SQLite 3.53.2.
The harness used the in-process HTTP test client, synthetic subjects and
temporary ledgers. No staging, production or external services were used.

- [Measurements](calendar-read-scalability-2026-12-13/measurements.csv):
  152 scenario rows across 20 sizes and two ownership models. Each default
  limit-50 timing is the median of three calls; limit-1 and limit-100 probes
  are single calls. Counters come from a separate request using the same
  budget implementation. Timings are local observations, not latency targets.
- [Raw observations](calendar-read-scalability-2026-12-13/observations.txt):
  includes the single-day, second-operator and private-history controls.
  Arrays contain HTTP outcome, milliseconds, proof rows, candidate visits,
  core steps and optional steps. Successful outcome suffixes describe
  `linked_items`, not every requested section.
- Original [catalog harness](calendar-read-scalability-2026-12-13/measure.py.txt)
  and [control](calendar-read-scalability-2026-12-13/control.py.txt), archived
  as text. From the repository root with the test dependencies installed:

```sh
bench=docs/design-notes/calendar-read-scalability-2026-12-13
PYTHONPATH=src:.:tests .venv/bin/python -B "$bench/measure.py.txt" group
PYTHONPATH=src:.:tests .venv/bin/python -B "$bench/measure.py.txt" person
PYTHONPATH=src:.:tests .venv/bin/python -B "$bench/control.py.txt" private
```

The SQL probe uses private helpers from this baseline. If the lookup is
replaced, retain the public scenarios and measure the replacement separately.

## Query experiment 2026-12-23

**Historical experiment, before mandatory ownership.**
Keep the draft indexes, change the read plan, do not ratify yet.
The two history multipliers are avoidable. The result is not a bound
on the entire request. In particular, even a correctly indexed query
can lose privacy at a budget boundary if opening the database costs
more in the presence of private data.

### What ran

`4cb9152`, Python 3.14.6 / SQLite 3.53.2 with STAT4, temporary schema-25
test ledgers, no external traffic. The [v1 reproduction](calendar-read-scalability-2026-12-23/v1.txt)
matched all 152 archived rows on non-timing counters and outcomes. Group
links with people disappeared at +16; mandatory discovery failed at +19.
Personal failures were +17 and +20. The assignment and link were unchanged.

For the v2 experiment, [catalog.py](calendar-read-scalability-2026-12-23/catalog.py)
seeds disposable examples using the four [archived DDL blocks](calendar-read-scalability-2026-12-23/specs/application-calendar-storage.md)
from the earlier storage draft.
[measurement.py](calendar-read-scalability-2026-12-23/measurement.py)
substitutes fixture-specific candidate, singleton and neighbor reads
inside the v1 in-process HTTP test pager. This retains actual preflight,
selection, snapshot, placement, people, authorization deadline, paging,
metering and release work. It uses a known UTC window, manually seeded
postings and the fixture's known permissions and disclosure rules, not a
general authorization resolver, writer, v2 proof codec or service. No
v2 schema manifest, migration or public API was installed.

### Fixed answer, growing history

All 148 rows in the [matrix](calendar-read-scalability-2026-12-23/v2.csv)
passed. The 30-root runs cover total sizes 30, 40, 45–51, 100, 101, 300,
500 and 1,000 per owner kind; 40 roots cover 40, 300 and 1,000. Each
tests basic, links, people + links and a one-hit day. Extra rows are
March points under the same owner. Repeated the 30-personal case with
0/270/970 private rows instead. The probe checks the actual entries,
assignment, appropriate label disclosure, typed edge endpoints and
coverage. All counts below are **both reads combined** except resources
(union) and final column (per pass). Core/optional are SQLite progress
callbacks at quantum one, including preparation; not timings.

| Scope and month | Proofs / resources | Core measured / with trial charges | Optional measured | Directed probes | Prior + link reservation per pass |
|---|---:|---:|---:|---:|---:|
| Group 30 basic | 68 / 30 | 43,120 / 45,064 | 0 | 0 | 0 |
| Group 30 both | 70 / 32 | 46,760 / 48,704 | 5,678 | 240 | 656 + 2,651 |
| Personal 30 both | 66 / 31 | 44,520 / 46,440 | 3,408 | 120 | 573 + 1,433 |
| Group 40 links | 88 / 40 | 50,060 / 52,064 | 5,606 | 320 | 0 + 3,371 |
| Group 40 both | 90 / 42 | 50,060 / 52,064 | 7,218 | 320 | 806 + 3,371 |
| Personal 40 links | 84 / 40 | 47,800 / 49,800 | 2,882 | 160 | 0 + 1,793 |
| Personal 40 both | 86 / 41 | 47,800 / 49,800 | 4,328 | 160 | 723 + 1,793 |

These are flat for each shape, not always cheaper at small sizes.
The CSV totals the prior, link ticks and link reservation across reads;
do not sum overlapping measured and reserved work. `charged_core`
substitutes the candidate charges for measured batched statements,
keeping other work at actual cost. It is an accounting check after the
probe, not a production enforcement test. Each pass visits 30 or 40
candidates, not N. Group: two typed keys × (one evaluation seek, one
start range and 39 cover probes) = 82 time ranges per pass. Personal:
41. One link between roots gives two matches, one verification and no
new endpoint. The day query checks one candidate and one off-range
summary per pass, including N=101 (14 group proofs total).

### Controls and counterexamples

[Raw controls](calendar-read-scalability-2026-12-23/controls.txt), with
CSV rows in the matrix's column order:

- Zero roots at 0 and 1,000 stored items: eight group proofs, no
  candidates or link probes. At 1,000 the group month reassembled at
  limits 1/10/50/100 in 30/3/1/1 pages. A real 46-root group month
  uses exactly 100 proofs basic. With people and links, 55 proofs
  already charged leave 45; candidate 46 on release stops the read
  before further owner checks at both limits 1 and 100. No prefix.
- In the 40-root group fixture, 195 eligible edges yielded 390
  direction hits. The 14,964 reservation alone exceeded the per-pass
  allowance. The optional scope was unavailable, never a partial map.
  At 3,164/3,165/3,166 remaining steps the empty case was unavailable /
  unavailable / available-empty. Adding successively 80 private edges,
  1,560 opaque edges and 40 unpublished directions kept those results
  and a prior continuation usable. Actual link ticks when admitted
  varied 2,160 → 2,940 → 2,940 → 2,960; the 3,165 charge did not.
  Adding a visible edge then returned it. The unpublished rows test
  the W fence only, not a preparation protocol.
- Two grant-only IDs (one out of range), a redundant grant and three
  incoming/outgoing relations: 31 roots, 186 probes, four hits,
  three distinct relations and one missing summary per pass. Both
  reads used 76 proofs. This does not price all grant checks.
- [Mixed pin control](calendar-read-scalability-2026-12-23/ranges.py):
  six isolated directory/evaluation/start/cover statements per block,
  repeated twice at 6/300/1,000 items. Each cost 1,448 ticks and found
  the inclusive start, UTC and civil carry-ins and unresolved task.
  Excluded start at B and end at A. Simulated evidence loss reads the
  entire affected stable partition or stops at witness 46 with 45
  slots. This is not a timezone resolver or an end-to-end pin test.
- With an unrelated unowned series present, one matched singleton's
  1/100/1,000/5,000 versions cost 43,708/44,698/53,698/overflow using the
  old details-first recurrence check. The negative source-first probe
  cost 43,120 throughout. An empty series table can mask the walk.
  Apply storage §3 at read time too: detect ambiguity before filtering
  by historical role. This tests singletons, not series expansion.

### What is bounded

[Statement shapes and EXPLAIN checks](calendar-read-scalability-2026-12-23/plans.py)
and [candidate coefficients](../../specs/application-calendar-storage.md#71-statement-reservations)
refer to the same programs. The driver is a constant VALUES coroutine
of 1–100 tuples. A scan of that driver is expected. Require full
prefix SEARCH operations, no catalog scan or sorter, no hidden row
rejection on a range loop, and only unique point joins outside it.
Count initialization plus final driver yield once, all binding opcodes
and the full exit path per tuple, and the complete repeating section
per emitted row. For example, an owner probe has four Variables plus a
Yield and at most 13 consumer instructions including the final key test
and jump back. Each match adds at most nine (fence, five columns, result,
limit, Next). Thus 10 + 18n + 9m executed instructions suffice for that
program even on misses. LEFT JOIN synthetic null rows can re-enter the
match-flag block once; the flag prevents a second null extension.

[Native counters](calendar-read-scalability-2026-12-23/native.txt):
11 shapes including both summary branches (12 cases), 100 widths, four
inputs (miss before, hit, miss after, hit with LIMIT 1), before/after
ANALYZE. 9,600 cells, two executions each. Checked the opcode structure
at both limit extremes. Zero full-scan steps, sorts, automatic indexes
or reprepares in the corrected programs. SQLite VM_STEP agreed with
execution callbacks. The build lacks statement scan-status: reported
probe counts are issued keys and loop bounds derived from the program
and rows, **not** measured page reads or exact physical loop counts.
This proves neither constant wall time nor every SQLite planner choice.

Using a bound LIMIT on the original relation check cost 68 prepare
callbacks plus 121 on first step (53 executed instructions, one
reprepare), **189 > 188** reserved, and 199 after ANALYZE. Some
unforced joins scanned then. Force unique lookup paths, bound internal
integer limits and cast the validated watermark. The corrected check
cost 11 + 53. Small-fixture preparation peaked at 41. Do not infer a
general prepare bound from this.

### What is not bounded yet

1. **Statistics and admission.** [Plans and retest](calendar-read-scalability-2026-12-23/statistics.txt).
   After ANALYZE on 1,000 items, start preparation alone reached 183.
   The group start query took 438 against a first estimate of 384
   (128 + 10 + 2×23 + 40×5). Charging 256 for start preparation gives
   512, inside the unchanged budget. This is measured headroom, not a
   proof of every supported compilation path.
2. **Cold-open privacy.** Two new connections with statistics hit core
   interrupt 75,001 for 40 group roots with links, with or without
   people. Reusing the already verified identical index fingerprint
   *within each snapshot* (`once`) restored this case (73,900 charged
   at 1,000) but did not solve privacy. With 40 group roots and a
   private item, loading schema/statistics rose from 15,279 to 20,234
   callbacks on adding only private relations and reanalyzing. A
   successful empty-link request became a mandatory failure although
   no authorized match changed.

   Smallest successful retest here (`two-tx`): one request-private
   read-only connection, no statement cache, **two fully closed and
   independently admitted transactions**, both original index checks
   retained. Charged core was 61,663 empty vs 66,618 private or private
   plus opaque. Same public results at and just above the link fence.
   With a real link, 40 roots and 1,000 items: 61,078 group and 57,896
   personal. In both, an access-epoch write between transactions
   produced `access_changed`, no page. Even here cold costs **vary**.
   Require a deterministic envelope for supported statistics and prior
   optional work, and prove file replacement, concurrency, admission
   and failure semantics before choosing connection reuse. Do not
   exempt startup from metering or disable checks to make it fit.
3. **Grant transitions.** [Isolated subject-item grant experiment](calendar-read-scalability-2026-12-23/grant_control.py),
   two executions per shape, no other request costs. At 1,000
   active-status headers, zero effective, the current deadline SQL
   used 14,120 expired / 122,136 future ticks. A grantee SEARCH can
   still walk the entire prefix. Expiry indexing alone: 98 / 114,114.
   A current-authority expiry range plus ordered first eligible future
   start: 176 / 10,254. Earliest transition agrees because each future
   expiry follows its own start. Keep all current grant checks and
   the other transition sources. This split still visits future
   headers on the current arm and can skip many ineligible starts.
   Bound those residuals and validate group/membership variants;
   never infer work from effective grant count or omit a transition.

**Decision sequence:** These results support continuing design, not
ratification. Reads at W did not establish write safety or justify
the proposed 64-direction cutoff. The later ownership decision removed
both. No relaxation of release criteria. Additional work includes the
full successor manifest, all scopes, series, stale bindings, access
races, privacy at core limits, bytes, memory and elapsed-time gates.

### Repeat the query experiment

Use the [original commands](#reproduction-and-evidence) for v1. For the
historical v2 experiment, start at the repository root with the same test
environment. **Run from the evidence directory** so `plans.py` opens the
archived fixture at its relative path rather than the evolving design.
Do not enable Python optimization (the scripts assert results):

```sh
cd docs/design-notes/calendar-read-scalability-2026-12-23
PYTHONPATH=../../../src:../../..:../../../tests ../../../.venv/bin/python -B probe.py
PYTHONPATH=../../../src:../../..:../../../tests ../../../.venv/bin/python -B controls.py
PYTHONPATH=../../../src:../../..:../../../tests ../../../.venv/bin/python -B ranges.py
PYTHONPATH=../../../src:../../..:../../../tests ../../../.venv/bin/python -B grant_control.py
PYTHONPATH=../../../src:../../..:../../../tests ../../../.venv/bin/python -B native_cost.py
PYTHONPATH=../../../src:../../..:../../../tests ../../../.venv/bin/python -B statistics_probe.py
```

The first script prints versions before the CSV. The last two require
Python's SQLite extension to expose the matching public SQLite C API.
Native tuples are prepare callbacks followed by two executions of
(rows, step callbacks, VM steps, reprepares, full-scan steps).
Plans, statistics and exact counts are build-specific. Investigate
deviations; do not make a failing profile pass by relaxing the limits.

## Owned neighbor recheck

2026-12-23 · **The revised equality seek fits the tested budget.**
Removing the publication column does not require more link queries.
This closes the statement-level question for this build, not the
[whole-request gate](../../specs/application-calendar-storage.md#72-remaining-proof-gate).

### Fixed month, one assignment and one internal link

The [40 runs](calendar-read-scalability-2026-12-23/owned-matrix.csv)
use the [revised layout and query](calendar-read-scalability-2026-12-23/owned_neighbors.py)
in the existing synthetic UTC pager experiment. Each request uses two
independently admitted transactions on one private read-only connection.
Compare links alone and people plus links at the visible size, 300, 500
and 1,000 accessible items, then again at 1,000 after ANALYZE. For each
row below the authorized result and link cost stayed constant as unrelated
history grew. Link ticks include statement preparation and verification,
not the preceding people section. Proof counts include people.

| Scope | Roots | Probes/pass | Link ticks, both passes | Trial reservation/pass, prior → revised | Proofs, both passes |
|---|---:|---:|---:|---:|---:|
| Personal | 30 | 60 | 1,772 | 1,433 → 1,193 | 66 |
| Personal | 40 | 80 | 2,292 | 1,793 → 1,473 | 86 |
| Group | 30 | 120 | 3,386 | 2,651 → 2,171 | 70 |
| Group | 40 | 160 | 4,426 | 3,371 → 2,731 | 90 |

For 40 group roots after ANALYZE, the two passes together used 59,112
core ticks (60,832 with measured statement padding) and 6,582 optional
including people. Per pass 1,078 prior + 2,731 reserved = 3,809 against
12,500. No grants or additional endpoint summaries in that example.
These are not full v2 HTTP costs: the harness seeds projections on
disposable schema-25 ledgers and substitutes reads into the v1 test pager.

### Execution bound

[Native probe](calendar-read-scalability-2026-12-23/neighbor_vm.py) and
[recorded controls](calendar-read-scalability-2026-12-23/owned-controls.txt),
SQLite 3.53.2 with STAT4. The VALUES driver is outermost; EXPLAIN shows
`SEARCH n USING PRIMARY KEY (root_id=? AND owner_kind=? AND owner_id=? AND side=?)`.
No residual predicate inside the result loop. For one statement with n
driver tuples and m matches before deduplication (including any witness):

- Fixed **10**: initialization, transaction and jumps, coroutine setup
  and exhaustion, LIMIT, open and halt.
- Per tuple **14**: four variables and yield; consumer yield, four
  copies, affinity and SeekGE; allow one terminating IdxGT and loop-back.
- Per hit **9**: IdxGT, five columns, ResultRow, DecrJumpZero and Next.
  Early LIMIT, misses and final-key exhaustion can only shorten this path.

All 6,000 cases fit `10 + 14n + 9m` executed VM instructions, with
two native executions per case. Widths 1–100, LIMIT 1/9/1,001, empty
and skewed indexes, misses, 31/4/960-match keys and last-prefix hits,
before and after ANALYZE. No full scans, sorts, automatic indexes or
reprepares. Warm preparation peaked at 15 callbacks. This is separate
from VM execution; **128 remains a trial debit**, not a portable bound.

### Privacy, overflow and endpoint checks

[Pressure controls](calendar-read-scalability-2026-12-23/neighbor_controls.py):
40 group roots with 960 private items. Compare no links, then 1,920
private links touching one root, then also 1,560 opaque edges. At
2,524/2,525 steps of remaining room all withheld the section before
seeking; at 2,526 all returned the same complete empty set. Continuation
survived each hidden change. Adding one visible edge returned only it.
A self-link emitted two directions but one verified ID. At 2,526 only the
overflow witness was fetched; at 2,731 verification was withheld; at
2,732 the full link was returned. No partial section.

After ANALYZE, private links still changed **core** work from 58,808 to
62,772 ticks. No failure at this boundary, but the prior cold-open risk
remains. Do not treat stable link costs as proof of equal availability
near the core ceiling. Grant transitions and full preparation costs
[remain unbounded by this experiment](#what-is-not-bounded-yet).

[Isolated summary probe](calendar-read-scalability-2026-12-23/container_cost.py):
998 active/archived projects and collections plus one event and one task.
Across 6,400 cases, the prior CASE expression fit `20 + 67n` but hid
an unexpected event detail on a malformed project. Returning both
non-null detail status columns privately permits a kind/presence check
before projecting one public status. It fits `18 + 61n`: two tuple
instructions, 57 consumer instructions and two possible repeated IfPos
tests per key, no range loop. No extra lookup. This is isolated SQL,
not integrated permission, field disclosure, payload or release evidence.

### Reproduce the recheck

From the repository root with Python 3.14.6 and the same SQLite build
and native API requirements as above. Assertions must be enabled.

```sh
bench=docs/design-notes/calendar-read-scalability-2026-12-23
PYTHONPATH=src:.:tests .venv/bin/python -B "$bench/owned_neighbors.py" personal 30
PYTHONPATH=src:.:tests .venv/bin/python -B "$bench/owned_neighbors.py" personal 40
PYTHONPATH=src:.:tests .venv/bin/python -B "$bench/owned_neighbors.py" group 30
PYTHONPATH=src:.:tests .venv/bin/python -B "$bench/owned_neighbors.py" group 40
PYTHONPATH=src:.:tests .venv/bin/python -B "$bench/neighbor_vm.py"
PYTHONPATH=src:.:tests .venv/bin/python -B "$bench/neighbor_controls.py"
PYTHONPATH=src:.:tests .venv/bin/python -B "$bench/container_cost.py"
```

## Projects and collections: Calendar v2 assessment

2026-12-23 · `4cb9152` plus the SPINE-112 drafts · **Direction selected.**
The [v2 draft](../../specs/application-calendar-scalability.md#linked-endpoint-kinds)
now includes this recommendation. The overall design remains unratified;
the v1 wire contract and runtime have not changed.

### Why this matters now

- **Existing model:** [Ontology §§4.1–4.2, 4.5](../../specs/ontology.md)
  and [ledger](../../src/spine/ledger/schema.sql) admit all four item kinds.
  Projects and collections have common versions, active/archived shells
  and [zero event/task details](../../src/spine/ledger/sqlite.py). Both
  appear in [historical migration fixtures](../../tests/test_facet_migration.py).
  Generic [commands](../../src/spine/commands/registry.py) include item
  reads, archive and relation create/list, not dedicated container
  authoring or unlink. [Scheduling](../../specs/schedule-operations.md#3-shared-boundary)
  targets events/tasks. Outcome-oriented project vs organizational
  collection is a product hypothesis, not a lifecycle contract.
- **V1 mismatch:** [Discovery](../../src/spine/web/calendar_read.py)
  can admit readable kinds that cannot be calendar roots.
  [Linked summaries](../../src/spine/web/calendar_links.py) then produce
  SQL NULL for their `detail_status`. The [closed endpoint](../../contracts/schemas/application-calendar/sections.schema.json)
  requires event/task and matching detail. In an offline schema check the
  [page 1](../../tests/fixtures/application_calendar/wire/page_1.json) map
  passed unchanged; changing one endpoint to either container kind failed
  with null **or** omitted detail. If included, [map validation](../../src/spine/web/calendar_sections.py)
  can reject the whole read (`admission_unavailable`). Static path analysis,
  not a reproduced HTTP incident.

### Selected endpoint boundary

**Authorized one-hop context only.** Keep both placed and
unplaced roots event/task-only. In the [v2 successor](../../specs/application-calendar-scalability.md#successor-wire-boundary)
explicitly distinguish endpoint types: preserve event/task requirements;
for exactly project/collection return ID, current version, kind, title,
shell status and required `detail_status: null` (not applicable). Keep
archived endpoints eligible on still-active, authorized edges; archive
is not completion, unlink or a child cascade. No new fields, grants or
v1 edits. This does widen the allowed endpoint values; clients must
handle that branch. It preserves [complete incident sets](../../specs/application-calendar-contracts.md)
without adding a kind filter to both lookup paths.

**Alternative not selected:** restrict the calendar's edge domain to event/task
pairs. Smaller client type surface, but loses useful context. Plan exclusion
before metering matches on both owner and grant-only paths, retain grant
proofs and distinguish kind from time-lane exclusion. Do not fetch a large
set then silently filter it, or use `excluded` to drop archived activities.

### Hockey walkthrough and acceptance cases (proposed, not executed)

1. Practice series, game and equipment task each point to Season via
   `part_of`. Game also points to Tournament; Tournament points to Season.
   With all readable, three distinct in-range roots and links requested,
   expect four incident edges and two extra summaries. No Tournament →
   Season edge: neither endpoint is a root. Repeat occurrences share
   item membership, not occurrence-specific assignment. Stored child →
   parent suffices for direct membership; [`contains`](../../specs/agent-command-contract.md)
   is an inverse query alias, not a second row. Active triple uniqueness
   does not guarantee one parent, acyclicity, transitivity or rollups.
   `depends_on` stays distinct. Neither edge transfers dates,
   [people, responsibility, ownership, permissions or routing](../../specs/people-and-responsibility.md).
2. Compare a private Tournament or an opaque game link
   with no such link. Holding authority and disclosed facts fixed, expect
   the same game, no stub, count, reason, cursor invalidation or availability
   signal. Equally, a readable Season does not
   reveal a private game. Check [edge and endpoint/field authority](../../specs/application-calendar-view.md#edge-scope-and-disclosure)
   independently in both directions. An unknown kind or missing required
   canonical evidence on an admitted hit should fail closed as
   `admission_unavailable`, not become a container, hidden row, empty
   set or partial page.
3. Keep all containers in the [excluded time lane](../../specs/application-calendar-storage.md)
   without owner generations (updated 2026-12-24). Retain exact grant-only
   evidence. Recheck disclosure of each edge and endpoint before release;
   compare the whole authorized result on continuation, including an
   endpoint rename. Hidden links cannot affect either check. Compare limits
   1 and 100: same ordered roots, complete per-root scopes and only the
   page's endpoint union, even with repeated parents.
4. With two owner keys and no grant-only items, the example gives
   12 directed probes in assembly and exact release checks, not a walk
   of 1,000 Season children.
   Test incoming/outgoing, grant-only and hidden variants at the budget
   boundary. Charge hits, distinct endpoint proofs, standalone bytes and
   both reads; genuine visible overload retains existing whole-scope
   unavailability or mandatory failure. [Previous probes](#what-is-bounded)
   did not qualify the two-absent-detail summary branch or close the
   [cold-open and grant gaps](#what-is-not-bounded-yet).
   A previously unowned Season with 1,000 eligible child links must be
   assigned an owner [offline](../../specs/application-calendar-storage.md#5-ownership-cutover)
   before building both directions. New Seasons are owned from creation,
   so adding a child never requires indexing its siblings.

**Later:** authoring/removal, parent limits, nesting and cycle policy,
completion, milestones and rollups can be designed separately. No container
filter now. A future filter needs explicit direct vs descendant semantics,
authorization before selection, bounded indexed lookup and query/cursor
binding; filtering a page of optional links cannot establish membership.

## Connection and grant validation

2026-12-23 · `4cb9152` plus the uncommitted SPINE-112 drafts · Python
3.14.6 / SQLite 3.53.2 with STAT4. [Storage §§6–7](../../specs/application-calendar-storage.md#6-required-read-plans)
requires both an affordable request and equal availability when only
private facts change. **The second condition failed.** The symptom is
an availability difference, not private titles or a partial calendar
returned on failure.

### Request controls

[Pager probe](calendar-read-scalability-2026-12-23/read_window.py) ·
[measurements](calendar-read-scalability-2026-12-23/read-window.csv).
Use the existing synthetic UTC singleton experiment and v1 in-process
HTTP test client. Add the expiry seeks and grant evidence, budget every
distinct owner consulted, retain membership and directory deadlines and
meter connection pragmas. Compare 405 schema-25 object checks plus 14
draft objects (16 with the alternative's start indexes) in each fresh
transaction. Extra expectations come from the disposable fixture, not a
released manifest. No service, existing database or client is involved.

All 40 fixed-month requests with the revised connection passed: personal
and group, 30 and 40 roots, links alone and with people, growing from
the visible count to 300, 500 and 1,000 items, then ANALYZE at 1,000.
One assignment and one internal edge. Without ANALYZE, core counts were
flat within each series. After ANALYZE with people and links:

| Scope / visible | Two opens, core | One open, core | One open, optional | Proofs |
|---|---:|---:|---:|---:|
| Personal / 30 | 68,710 | 52,682 | 3,150 | 66 |
| Personal / 40 | 71,990 | 55,962 | 4,050 | 86 |
| Group / 30 | 71,936 | 55,562 | 5,162 | 70 |
| Group / 40 | interrupted at 75,001 | 58,862 | 6,582 | 90 |

These are actual progress callbacks across both passes, not complete
reservations. The group/40 schema checks took 26,243 then 9,869 on one
connection, versus 26,243 twice. The CSV's `padded` adds §7.1 trial
padding for the measured core range/check statements only. It does
**not** reserve worst-case startup, grants or every other SQL operation.
`duplicate_check=0` consumes the identical bare-index fingerprint already
verified **inside that transaction** instead of doing a second lookup;
both admissions still run. The overlapping personal/group grant case
kept three current contributors, one additional future owner check and
the earliest expiry. It used exactly 100 proofs and 61,800 core ticks
after ANALYZE.

### Cold metadata still matters

With one personal key and one group key, 40 or 45 visible items, 1,000
total items and no qualifying links, adding both private edge directions
and then opaque edges preserved the complete result and tested continuation.
At 40 roots the analyzed core cost nevertheless rose 61,972 → 65,936.
The extra 3,964 callbacks were in the first schema check. Hidden link
matches and nonexpired grant visits both stayed at zero.

Pressure control: 30 visible items, the same selected subject and eight
active groups in both worlds. Add only 1,940 links to 970 private items
and refresh statistics. Core cost went from 72,868 to **interrupt at
75,001** with the duplicate check. Without it both responses and the
continuation agreed (69,228 → 73,192), but partial padding alone gives
72,010 → **75,974**. This does not qualify the optimized plan. The
observed delta is not a universal cold-open allowance.

[Connection controls](calendar-read-scalability-2026-12-23/connection_controls.py)
in WAL and rollback-journal modes observed intervening commits, revocation
and clock-only expiry with closed statements. Interruption and contention
left no persistent reader. With an unfinished cursor, COMMIT plus an idle
flag still let a WAL reader see pre-revocation state, or blocked a rollback
journal writer. A retargeted temporary symlink left an open reader on the
old file even with matching logical IDs. A swap and reversal around open
also defeated equal before/after path stats. Retain explicit finalization,
reader drain on replacement and a verified file binding; these controls
do not establish a safe production replacement protocol.

### The grant cutoff and proof counter are different failures

[Isolated grant probe](calendar-read-scalability-2026-12-23/grant_window.py)
uses the owner, operation and grant table shapes in memory without the
rest of the FK graph. Across 44 plain/analyzed cases, compare against
exhaustive eligibility and first transition, including mixed typed
grantees, ties, revoked/expired rows, exact boundaries and open ends.
The query plan seeks the typed ID **and** exclusive expiry range. All
1,000 expired grants took zero header visits (190 ticks after ANALYZE,
both passes); one remaining eligible future row cost one visit per pass.

On the checked programs only, execution costs at most `14 + 11m` per
prefix (13 fixed instructions, final index fence, 11 per returned header)
and `12 + 57n` per validation batch (4 producer, at most 50 consumer
and 3 repeated null-join tests per tuple). For k keys and trial raw
allowance B, a conservative per-pass **execution-only** bound is
`14k + 11(B+1) + 12 ceil(B/100) + 57B`. Example: k=2, B=16 gives
1,139 before preparation, membership work and subsequent evidence reads.
B=8 and 16 are stress settings, not proposed quotas or qualified limits.

- **Raw rows:** same subject, same item, identical future access and
  earliest start. Eight redundant future grants pass with B=8; nine
  stop at the witness, with no change to rights or distinct owners.
  The pager likewise switches at eight/nine with 30 roots and distinct
  future resources. Raising B moves the boundary. Removing the guard
  is unsafe: the lab-only 1,000 future-row control took 114,770 ticks
  for just the two grant lookups.
- **Owner proofs:** hold nine private items, nine grants, epoch, current
  rights and earliest start fixed. Vary only which grants have already
  expired versus start at that same future time. For 40 group roots,
  five future items cost `2 × (45 + 5) = 100` proofs; six need 102.
  The latter hit the guard at 101, well inside B=16. With statistics
  the successful request used 62,220 core ticks. Both cases repeated
  at page limits 1 and 100 with and without ANALYZE. No partial payload.
- **Ordered alternative:** separating the first eligible future start
  per grantee from current grants fixed those two pager examples. It
  did **not** solve the general problem. With 44 visible roots the base
  cost is 98 proofs. One subject winner fits; also checking a group
  winner at the same instant fails with no change in present rights
  or deadline. The current arm still examines future rows; even after
  ordering, stale-owner and inapplicable-operation stress rows can force
  long searches for a valid start. These are adversarial SQL cases,
  not claims about which malformed states current writers can produce.

Membership is separate. With the same 40 roots and current groups,
one, 25 and 100 additional future memberships used 56,466, 61,674 and
67,534 core ticks after ANALYZE; 200 interrupted. Eligibility stayed
unchanged in the successful controls and all had the same next start.
Provisioning changes the epoch here; this is a cost stress test, **not**
a fixed-epoch privacy pair or an estimate of household usage.

### Recommendation before ratification

1. Keep the one-connection design and expiry seeks. Reuse the identical
   manifest check only within a transaction. Establish a cold-start
   reservation independent of private statistics for each supported
   build/profile. Test equal admission at the boundary, not just lower
   average cost. The largest observed sample is not a bound.
2. Separate authority **now** from **when it might change**. Next test
   taking the earliest eligible transition across all typed grantees
   without charging one owner proof per future row or per partition
   winner. Preserve exact checks and charges for all current contributors.
   Any change to proof units needs an explicit draft amendment. Verify
   bounded visits for rejected starts, mixed expired/future rows and
   memberships, not just one returned timestamp. Do not ignore grants,
   round deadlines, raise limits or introduce a background ACL system.

This is a rejection of the proposed cost/availability argument, not
qualification of another design. File fencing, full initialization and
preparation costs, all context types and integrated v2 release remain
unproved. No change to the design, runtime, schemas or release hold.

### Repeat the connection and grant checks

Run from the root with the earlier test environment, assertions enabled.
The 2026-12-23 pager now uses the [frozen three-block DDL](calendar-read-scalability-2026-12-23/specs/owned-2026-12-23.md)
from that run, including the superseded owner stamps. The last
command takes **one** scenario; repeat for `personal`, `group`, `private40`,
`private45`, `keys7`, `keys8`, `keys9`, `future`, `split`, `overlap`, `members`.

```sh
bench=docs/design-notes/calendar-read-scalability-2026-12-23
.venv/bin/python -B "$bench/connection_controls.py"
.venv/bin/python -B "$bench/grant_window.py"
PYTHONPATH=src:.:tests .venv/bin/python -B "$bench/read_window.py" group
```

The CSV prepends the scenario to each output row. Of 183 requests,
162 returned a page; 5 hit the VM ceiling, 4 the trial header guard
and 12 the modeled proof ceiling. These include deliberate negative
controls, not a failure rate. The client verified the generic capacity
error and absence of a result on every refusal. Counters on interruption
are partial; `visits` means raw returned headers per pass except in
`split`, where it counts future winners, **not** residual work. Dashes
denote absent or unmeasured values.

## Snapshot and disclosure recheck

2026-12-24 · **Keep the design and rollout gates open.** The
[range amendment](../../specs/application-calendar-scalability.md#4-snapshot-consistency-and-current-disclosure)
separates a coherent browse snapshot from current disclosure and edit
authority. The [storage plan](../../specs/application-calendar-storage.md#release-plan)
no longer requires an owner-wide stamp or a second range assembly.
The fixed month improved, but two private inputs can still change
availability without changing what the reader may see.

### Measured on disposable ledgers

[Probe](calendar-read-scalability-2026-12-23/snapshot_window.py) ·
[location control](calendar-read-scalability-2026-12-23/snapshot_location.py) ·
[request counters](calendar-read-scalability-2026-12-23/snapshot-window.csv).
Python 3.14.6 / SQLite 3.53.2. The v1 **test** pager supplies admission,
HTTP error checks, paging, digest and retained proof comparison.
Substitute the draft reads in the test process only. Read one synthetic
file on one request-private read-only handle with no statement cache,
two transactions, a manifest check in each and no duplicate bare-index
lookup within a transaction. The new DDL has 13 extra objects including
the two trial expiry indexes, or 15 with the experimental start indexes,
over the 405-object fixture baseline. No release manifest was issued.

Meter one assembly, then re-admission and exact checks on the full
buffer: owners, roles, directory, inline location and bare relations.
The release check ignores a people projection's version wrapper only,
not its associations or disclosure evidence. No repeat time selection
or neighbor discovery. Continuations recompute the full result in their
own first transaction. The harness keeps the legacy codec and empty
`not_requested` wrappers for the four deferred keys. It does **not** test
the successor wire shape, new routes, unsupported-include rejection,
writer coverage or a production verifier.

The 30-root month kept its assignment, single internal edge and answers
from 30 through 1,000 items, including the former 46/49 failures. The
separate 40-root controls passed through 1,000 too. At 1,000 after
ANALYZE, with people and links:

| Owner / roots | Proofs total | Neighbor keys assembly / release | Core VM assembly + release | Optional VM total |
|---|---:|---:|---:|---:|
| Personal / 30 | 64 | 60 / 0 | 31,661 + 10,899 | 2,328 |
| Personal / 40 | 84 | 80 / 0 | 33,051 + 11,119 | 2,968 |
| Group / 30 | 66 | 120 / 0 | 33,240 + 11,346 | 3,535 |
| Group / 40 | 86 | 160 / 0 | 34,640 + 11,576 | 4,435 |

The group/40 case uses **46,216** core callbacks, versus 58,862 in the
[earlier single-handle experiment](#request-controls). This measures the
combined change, **not** the saving from a single optimization. Each
successful month checked actual facts with no context, links alone,
people plus links, and all three launch sections. At 1,000 items the
people/links chains at limits 1, 10, 50 and 100 reassembled exactly;
a single day kept the authorized off-day endpoint. With 1,000 older items
and no overlaps the request used four proofs. With 47 group roots,
one assignment and one link, all 100 proofs were used; at 48 the core
alone fits but adding people crosses the guard. Correct mandatory refusal
is distinct from a private-data-dependent refusal.

### Privacy and cost boundaries

**Future shares.** Within each pair, keep the same nine extra private
items, nine grant rows, membership, access epoch, current rights and
earliest transition. Change only how many grants are future rather than
expired. At limits 1 and 100, with and without ANALYZE:

- With 40 group roots and a raw allowance of 16, five and six future
  resources now fit (96/98 proofs). Seven use 100 and **eight require
  102**: a page becomes a 503. Checking each distinct owner still costs
  `2 × (40 + 3 + n)`. Returning one timestamp does not make the checks free.
- The alternative that checks the first eligible future owner per
  grantee now fits the prior 44-root pair. At **46 roots**, one winner
  uses 100 proofs; two at the identical instant require 102. The current
  arm still examines future rows. These ordered controls contain valid
  future/expired grants only. They are not a general grant resolver.
- The 30-root trial with raw allowance 8 still flips at eight/nine
  headers. Neither trial allowance is a proposed sharing quota. With
  actual overlapping grants, the 40-root control preserved all three
  contributors, a grant-only item, earliest expiry and 96 proofs.

**Private relationships and cold statistics.** Hold authority and
epoch fixed within each comparison. Refresh ANALYZE on the same ledger
with no edges, both directions to each inaccessible item, those links
plus opaque edges, then opaque alone. Test the full page and reuse an
existing one-item cursor. With 30 roots and nine typed owner keys,
the old failure now passes: 55,747 → 59,711 core callbacks for empty
versus 1,940 private links. With no pending memberships, the tested
variants agreed through 19 keys and in the two-key 40/45-root controls.
At 12 keys the 30-root link section was available; at 14 and above in
this sample it was unavailable in all four variants. This is bounded
optional work, not an empty link assertion or an authorization decision.

Pressure control: repeat the nine-key pair with **200 future memberships
present on both sides**. No current rights or deadline changed. The empty
case used 73,491 core callbacks; private links alone changed the initial
schema check from 32,328 to 36,292 callbacks and the request **interrupted
at 75,001**, including on continuation. This is an observable availability
difference despite zero disclosed links. Separately, with two current
keys, 40 roots and 200 pending memberships, people and links fit at 65,454
core callbacks. That case alone would have missed the issue. These are
stress controls, not expected family usage or a claim that private
content was returned.

### Snapshot and release controls

An old, unrelated rename permitted continuation. A title edit after
assembly released the original title, not a mixture. A rename elsewhere
in the result invalidated continuation despite the unchanged first page.
Moving a previously out-of-range event into the month also forced a
restart; the fresh read contained five items instead of four.
Revoking the only grant for an off-range endpoint at a fixed epoch
blocked release and the fresh view contained no link to it.
Hiding an edge while both endpoints remained readable, removing a managed
role, changing a disclosed label, clearing the inline primary location,
advancing the access epoch or crossing a timed grant boundary stopped
release. Changing only a withheld label did not. The location check also
excluded the provider reference and observed the clear on a new read.
These are controlled intervening writes on disposable data, including
deliberate fault injections, not proofs of production writer behavior.

### Reproduce the snapshot checks

Run from the root with assertions enabled and the earlier test environment:

```sh
PYTHONPATH=src:.:tests .venv/bin/python -B docs/design-notes/calendar-read-scalability-2026-12-23/snapshot_window.py all
```

Or substitute one of `personal`, `group`, `future`, `private`, `cold`,
`pressure`, `races`. The CSV has one header in that order. Slashes separate
assembly and release. `visits` counts grant headers, except `split` where
it counts only winners; `probes` counts planned neighbor keys even when
their reservation is refused. `first_links` refers to the first returned
entry only. `proof`, `headers` and `vm` denote generic capacity refusals;
interrupted counters are partial. Dashes are absent or unmeasured.

The seven runs recorded 580 requests: 541 successes, 12 `access_changed`
and 27 capacity refusals (4 header, 17 proof, 6 VM). Every refusal had
no result. These include required denials and deliberate counterexamples;
the counts are **not** an estimate of defect frequency. The earlier
183-request comparison also reproduced against its archived DDL, along
with the isolated grant, connection, range, neighbor and summary controls.

**Still open:** these are measured callbacks and checked statement
reservations on UTC singleton fixtures, not a whole-request upper bound.
The candidate grant plans are negative controls, not the required
occupancy-independent solution. Test a bounded current-interval and
aggregate next-transition path across typed grantees, counting all real
owner probes and separately bounding membership and rejected rows.
Reserve cold metadata independently of private statistics, then repeat
the paired failures at the new limits. Keep the
[proof gate](../../specs/application-calendar-storage.md#72-remaining-proof-gate)
for exact release costs, zones, series, protected sources, integrated
container summaries and file identity. No budget increase, dropped
grants, partial responses, authorization cache or v2 activation.

## Option B permission experiment

2026-12-24 · **The tied-start fix works in isolation; the combined path
still fails the privacy gate.** Disposable UTC point items, one shared
label and one link. Same selected identity, test pager, separate assembly
and targeted release snapshots, budgets and proof rules as the
[snapshot checks](#snapshot-and-disclosure-recheck). No runtime index.

Reproduce from the root (assertions on, SQLite 3.53.2 with STAT4 here):

```sh
PYTHONPATH=src:.:tests .venv/bin/python -B docs/design-notes/calendar-read-scalability-2026-12-23/snapshot_window.py future
PYTHONPATH=src:.:tests .venv/bin/python -B docs/design-notes/calendar-read-scalability-2026-12-23/option_b.py all
PYTHONPATH=src:.:tests .venv/bin/python -B docs/design-notes/calendar-read-scalability-2026-12-23/option_b.py plans
```

[Driver](calendar-read-scalability-2026-12-23/option_b.py) ·
[index and transaction helper](calendar-read-scalability-2026-12-23/option_b_index.py) ·
[independent exhaustive reference](calendar-read-scalability-2026-12-23/option_b_oracle.py) ·
[requests](calendar-read-scalability-2026-12-23/option-b.csv) ·
[statement plans and counters](calendar-read-scalability-2026-12-23/option-b-plans.txt).
Slashes separate assembly/release. Totals include preparation and misses;
interrupted counters are partial. `point_seek` counts planned prefixes,
`visits` actual grant hits, `owner_reads` grant owner lookups and
`distinct_owners` the union with calendar owners per completed phase.
The exhaustive scan runs outside the metered path.

**Separate “now” from “next”.** Within the synthetic write transaction,
index only eligible heads by typed recipient. Split each grant interval
[start, end) into disjoint power-of-two blocks plus one start entry.
Each phase seeks 39 exact block prefixes and the first strictly later
start per key. Even ties return one timestamp, not IDs. Recheck every
current hit against its canonical head, revision, operations and owner;
retain overlapping contributors. Take the minimum of future starts,
current expiries and applicable membership/directory transitions.
Active memberships here have no end until explicitly ended: seek started
memberships and the next start separately, distinguish adopted groups
from directory-only groups and recheck roles/status. No pending group
grants before membership starts.

The isolated current query took 595 VM instructions on a miss, 600 on
one hit; the next-start seek took 16/20. One grant with edit and read
took another 161 for validation, one membership 86. Plans used keyed
searches (constant drivers; bounded operation sort), zero full-scan
steps. Compilation and automatic reprepare cost extra. These are measured
on this build, not reservations or a bound on total VM work.

**Before T.** First reproduced the original 104-request future controls
against the archived results. With the same nine private resources,
epoch, visible rights and T = 2026-09-10 00:00 UTC:

| Visible group activities / future starts | Previous proofs required | Option B proofs | Core steps including release (ANALYZE) |
|---|---:|---:|---:|
| 46 / 1 → 2 (one per key) | 100 → 102 | 98 → 98 | 52,324 → 52,370 |
| 40 / 7 → 8 | 100 → 102 | 86 → 86 | 51,064 → 51,104 |

Both pairs preserved full responses, one-item pages, tokens and original
continuations. Per phase: 78 block prefixes, four next-start seeks including
memberships, zero future owner probes. In the 40-root stress series, add
successively 1,000 rejected grants (revoked, wrong/missing operation or stale
owner), 1,000 expired at request time, 1,000 later starts, one then 1,000 more
pending memberships and 1,000 additional ties. Full pages stayed identical:
86 proofs and 49,694–55,650 core steps. No read-side walk of rejected or
later headers; the writer paid for classification. Cursor exception below.

**At T.** Old tokens refused. For eight original roots, refresh included
all 1/2/7/8 newly readable activities (26/30/50/54 proofs). Both phases
of every successful request agreed with exhaustive current contributors,
roles, operation sets, shared label groups and earliest deadline. In the
large paired months, grants now really contribute: two phases would
require `2 × (roots + 3 + 2 × starts)` proofs including the newly
consulted owners, even for off-month items. All four refused, no partial
page. The narrower day refreshed with every grant and owner checked. The
1,001-current-grant case stopped on the 99th hit with two proofs already
spent, before validation. Overflow is not a successful rights comparison.

**Mutation controls.** Tested overlap (including redundant rights), expiry
coinciding with starts and membership, subsequent expiry, active vs inactive
groups, adopted vs directory-only, and time crossing before release.
Injected rollback restored membership, grants, postings, epoch and cursor
usability. Committing membership end and revocation together between phases
blocked release and continuation; fresh rights matched the reference.

**Two counterexamples (no added private links):**

- Holding epoch artificially fixed, the *first* pending caller membership
  after T changes the separate D-02 directory transition witness despite
  unchanged rights, labels and aggregate T. Full response equal, but the
  old continuation **and** same-second first-page proof collision return
  `access_changed`. Basic reads without the people section preserve both.
  One vs 1,001 pending memberships with the same directory transition
  preserves the people cursor too. This is a fixed-epoch diagnostic, not
  evidence of an ordinary mutation bypassing its epoch. Preserve refusal;
  distinguish identical aggregate deadlines from identical required
  directory evidence before promising equivalence.
- 30 activities, 11 current keys: adding 1,000 later grants and 1,000
  pending memberships with both transition times fixed kept **71,902**
  core steps and 84 proofs with statistics frozen. After ANALYZE, first
  and continuation interrupted at **75,001**; initial manifest work alone
  rose 28,774 → 31,574. Ten keys fit at 72,599; twelve also flipped.
  This independently reproduces sensitivity to statistics with permission
  volume. It does not resolve or rerun the private-link control above.

**Disposition.** 150 requests: 120 successes, 21 `access_changed`, five
proof/witness refusals and four VM interruptions. Retain the split as a
candidate, not a ratification result. Require an occupancy-independent
reservation for setup, statement preparation and both read phases, then
retest both pressure families. Freezing statistics is a control, not a
fix. Reconcile D-02 equivalence separately; do not strip proof fields.

The cost shifts to writes: at most 2 × 39 blocks plus a start per grant
(30 postings for the open T example), one start per eligible membership,
and a reverse index. Exact future starts depend on maintained eligibility.
Rechecking current hits cannot prove missing postings or detect every
stale future start. Still need checked backfill, drift detection, writer
coverage and fan-out bounds for owner changes, group status/adoption,
membership and operation changes. No general directory cross-product,
other time shapes, production update path or integrated cost proof here.

## Setup and paging follow-up

2026-12-24 · **Keep the hold.** The current SQLite build still lets private
history change request availability. A different reader configuration
passed this bounded experiment. The observed D-02 refusal is required,
not a reason to weaken cursor checks.

### Setup and statement preparation

First reproduced all 35 archived Option B pressure requests byte for
byte, including 30 roots/11 keys, one assignment and link: 71,902 →
75,001 core callbacks on both first page and continuation after ANALYZE.
The comparison adds 1,000 later grants and 1,000 pending memberships with
unchanged rights, epoch, earliest grant and directory deadlines. Separately
vary 1,940 links to 970 private endpoints, 870 opaque links, both or
neither, holding 200 pending memberships fixed.

Both new readers verify the full expected manifest, version and ledger
in **each** transaction but scan metadata once per check, without the
418-name IN list. Use QPSG (query planner stability), distinct key drivers
for roots, anchors and release, and exact role probes per item/version
with the same overflow witness. An early EQP showed `SCAN r` on a one-row
role table even with zero full-scan steps. Test with 970 unrelated roles
as a separate pair. Move directory membership probes to the core meter;
reserve preceding people work before deciding on links.

`stock` = local SQLite 3.53.2 with STAT4, actual-only negative control.
`alt` = local system SQLite 3.51.0 without STAT4, on an independent
disposable copy with the statistics retained (DELETE journal, not a WAL
qualification). The reader ignores samples by construction, **not** by
freezing statistics, editing them or skipping a live check. These builds
also differ in version and compilation; do not infer a production library
choice or attribute all differences to one flag.

Core progress counts (including release where completed); first and next
agreed. Keep the link family separate from the permission volume pair.

| 30 roots, before → after fresh statistics on larger fixture | Stock control | Alternative measured | Alternative reserved |
|---|---:|---:|---:|
| 11 keys, later grants + pending memberships | 56,547 → 59,525 | 44,372 → 44,550 | 54,215 |
| 18 keys, same change | 73,472 → **interrupt** | 61,692 → 61,968 | 71,914 |
| 9 keys, empty → private links | 56,226 → 60,190 | 39,556 → 39,576 | 49,149 |
| 16 keys, empty → private links | 72,683 → **interrupt** | 56,988 → 57,008 | 66,848 |
| 16 keys, empty → opaque only | 72,683 → **interrupt** | 56,988 → 56,998 | 66,848 |

[Permission matrix](calendar-read-scalability-2026-12-23/setup-permissions.csv)
and [link matrix](calendar-read-scalability-2026-12-23/setup-links.csv):
433 requests including raw controls. Successful pairs compared exact pages,
tokens and live continuation, plus exhaustive current rights and deadline.
The alternative kept links available through 13 keys; at 14 and above
the **same** optional refusal applied with or without hidden rows. At 19
keys/100 proofs the core still fit. With 13 keys adding unrelated roles
kept 49,532 core steps and identical pages. No hidden-volume flip observed
under the alternative reservation.

An interrupt is a failed diagnostic, not a 75,001-step total: stock
stopped at callback 75,001, plus three cleanup callbacks. Include the
larger native statement count when callbacks lag. Across interruptions
`load + prepare + vm − optional` reached 75,021 including cleanup. No page
was returned. Successful matrix totals reconciled exactly. A progress
handler alone cannot guarantee an exact ceiling.

**Reservation, not a timing estimate.** The [trial formula](calendar-read-scalability-2026-12-23/setup_reserve.py)
is for this fixed UTC shape only. Charge both phases by admitted roots
and current keys, not by statistics, pending volume, page size or observed
miss rate. Per phase reserve 6,520 for schema loading (602 × 7 for the
fixture schema, ≤452 × 5 for ordinary table/index stat1 rows, 46 fixed)
plus 3,300 for the manifest pass, setup, admission and finish. Reserve all
39 interval prefixes per key, membership and directory work including
misses, range batches, root and anchor checks, and exact-ID release
separately. Before optional reads refuse if the sum exceeds 75,000.
Reserve the prior people scope, full neighbor seeks, matches, overflow
witness and verification under 12,500 per phase. Keep actual interrupts,
100 proofs and no partial pages. Count preparation and reprepare in
addition to statement VM work; after interruption report cleanup separately.

At 30/19, first-time ANALYZE **between** transactions caused a release
reprepare: 7,781 callbacks on a 3,014-VM-step schema statement. The
request used 68,013 core vs 74,415 reserved. At 29/20 the reservation
requires 76,725 and consistently refuses both pages; a measured-only
witness fits. This is conservative lost capacity, not a new sharing cap.
The witness only supplies a valid test cursor; no denied request mints one.

These are checked program allowances, **not** a proof for arbitrary
statistics, schema extensions, builds, files, DDL, retries or query
shapes. The reservation matrix has no current grant hits, one role,
one anchor per root, no recurrence, and at most one visible internal
link. Backfill, drift, writer fan-out, grant-hit and multi-label bounds,
other placement/summary shapes, file identity, target build and integrated
release proof remain open. Next test an explicitly supported reader build
with bounded schema and preparation costs on the target platform; don't
ratify based on the system library or make it a silent fallback.

### Paging verdict

[39 D-02 controls](calendar-read-scalability-2026-12-23/option-b-paging.csv)
and the [same checks on the revised stock reader](calendar-read-scalability-2026-12-23/setup-paging.csv)
each gave 27 successes and 12 required refusals. At fixed epoch, the
first later membership changes the people witness from no future caller
start to L, even though grant T < L still fences the token. Independent
proof stores with the same codec produce identical pages and tokens.
Reusing the old store must reject the stale people cursor, a release
race and a same-second proof collision. Links alone continue. Restarting
one second later succeeds without overwriting the old proof. One vs
1,001 pending memberships with unchanged L preserves the people cursor.

Normal disposable provisioning advanced epoch 4 → 5: **both** old chains
refused; a new request succeeded immediately. A timed label gain before T
invalidated only the people chain at fixed epoch; crossing T refused
stale cursors and refresh included the new grant-only activity. Preserve
[the original proof rules](../../specs/application-calendar-scalability.md#result-scoped-continuation).
After rechecking access, restart from page one on `access_changed`, not by reusing or silently
replacing the old proof. No policy change required. An additional [75 rights controls](calendar-read-scalability-2026-12-23/setup-rights.csv)
on the revised stock reader preserved the tied pairs, expiry, overlap,
revocation and rollback results. These semantics controls retain the
earlier meters, not the alternative's zero-hit reservation.

### Reproduce setup and paging

[Driver](calendar-read-scalability-2026-12-23/setup_window.py) ·
[native meters](calendar-read-scalability-2026-12-23/setup_native.py) ·
[plans](calendar-read-scalability-2026-12-23/setup-plans.txt) ·
[reload](calendar-read-scalability-2026-12-23/setup-reload.txt) ·
[controls](calendar-read-scalability-2026-12-23/setup_controls.py) ·
[paging](calendar-read-scalability-2026-12-23/option_b_paging.py).
Use the same virtual environment and the two local macOS SQLite builds
above. From the repository root with assertions enabled:

```sh
export PYTHONPATH=src:.:tests
lab=docs/design-notes/calendar-read-scalability-2026-12-23
.venv/bin/python -B "$lab/option_b.py" pressure
.venv/bin/python -B "$lab/setup_window.py" permissions 30-2 40-2 46-2 30-11 30-12 30-13 30-14 30-17 30-18 30-19 29-20
.venv/bin/python -B "$lab/setup_window.py" links 9 13 14 15 16 17 19
.venv/bin/python -B "$lab/setup_controls.py" plans
.venv/bin/python -B "$lab/setup_controls.py" reload
.venv/bin/python -B "$lab/option_b_paging.py"
.venv/bin/python -B "$lab/setup_controls.py" paging
.venv/bin/python -B "$lab/setup_controls.py" rights
```

## WAL reader and maintenance

2026-12-24 · **No target qualification or release clearance.** Main
`4cb9152` plus the local draft indexes. Disposable UTC point fixtures
only; no deployed file, public v2 reader, dependency change or migration.

**Target vs proxies.** Reported Cortext1 Python 3.12.3 does not identify
its SQLite. [Packaging](../../pyproject.toml) requires Python ≥3.12;
[ledger setup](../../src/spine/ledger/sqlite.py) requests WAL on disk;
[web reads](../../src/spine/web/read_context.py) use the linked stdlib
read-only connection. No target library or verified host fingerprint was
available here. Actual host journal and sidecar permissions remain unverified.
[Local source IDs and compile options](calendar-read-scalability-2026-12-23/reader-builds.txt):

- `python`: macOS arm64 CPython 3.14.6, LedgerConnection, mode=ro,
  statement cache off. `stock`: same SQLite 3.53.2 (STAT4) via public
  native calls to separate preparation from VM_STEP. The two agreed on
  outcomes, successful pages, counters and cleanup.
- `alt`: Apple SQLite 3.51.0 without STAT4, diagnostic C API only.
  Different programs, not a flag-isolation experiment or a fallback.
  Both builds confirmed QPSG enabled, WAL, an idle same-library writer,
  real sidecars and a committed WAL marker read by each transaction.
  Separate temporary images, not cross-library concurrent opens. Unlike
  the preceding DELETE test, no journal switch or sample manipulation.

**Method.** Same pager and result-scoped proofs. One cold reader, two
snapshots; charge marker, setup, schema checks, prepare, execution and
release. Before T, one grant-only root has overlapping subject read and
group edit+read, plus a redundant grant on an owned root. At T one
expires, two grants start on a second root and a withheld label becomes
visible. Two visible edges include a grant pair. Five roles cover self,
repetition, directory-only sharing and nondisclosure. Compare every
successful snapshot with [exhaustive rights](calendar-read-scalability-2026-12-23/option_b_oracle.py)
and canonical per-person D-02 proof, metadata and transitions, not only
the minimum. Compare first, original continuation and selected full pages
including token bytes within each equivalent family. No metadata fetch
for an undisclosed label. No new proof on a stale continuation.

**Observed core callbacks**, same result on first and next; n includes
grant-only roots, k includes the caller. Interrupt means refusal, not
completion at 75,001. Reservations below are for `alt` alone.

| Fixed authorized result; fresh statistics unless noted | Python / stock | alt measured | alt reserved |
|---|---:|---:|---:|
| 31/2 after all permission pressure | 40,500 | 23,685 | 33,575 |
| 31/11, same pressure | 62,116 | 46,591 | 57,474 |
| 20/18, seed → 1,000 rejected grants | 74,901 → interrupt | 62,025 → 62,025 | 73,954 |
| 22/17, rejected → +1,000 later → +1,000 pending | 74,294 → interrupt → 74,876 | 59,821 → 60,653 → 60,083 | 71,645 |
| 20/16, no hidden edges → private only or opaque only | 73,890 → interrupt | 57,347 → 57,347 | 68,636 |
| 20/18, first ANALYZE **between** snapshots | interrupt | 65,855 | 73,954 |

[Permissions](calendar-read-scalability-2026-12-23/reader-permissions.csv):
hold epoch, rights, earliest grant and directory starts fixed. At 20/18,
the original stats still passed after adding rejected heads; refresh grew
schema preparation from 20,583 to 22,123. Separately,
[links](calendar-read-scalability-2026-12-23/reader-links.csv) hold
1,000 items and 201 pending caller memberships fixed. Vary only 1,944
private directions to 972 inaccessible items, 341 opaque relationships,
both or neither. At 16 keys the stock load grew from 23,963 to 27,403
or 26,163. **Two distinct privacy failures**, not an incorrect grant
match or proof overflow. No equivalent flip observed on `alt`.

Across 260 requests per interface (plus 10 diagnostic witness attempts),
each refused nine stale and 12 proof-limited requests. Python and its
native control each returned 141 pages and interrupted 98 times. The
comparison returned 203 pages and refused 36 on reservation. Counts
include deliberate boundary cases, **not** estimates of failure rates.

**Bounds vs legitimate refusals.** [Trial](calendar-read-scalability-2026-12-23/reader_trial.py)
and [component checks](calendar-read-scalability-2026-12-23/reader_bounds.py)
extend the previous 3.51 UTC allowances per snapshot: +32 setup, +96
and 174 per current contributor h for point hits, revision, owner and
operation checks. Replace single-target membership work with 300 + 30
per caller-group × non-self target (3k pairs, misses included). Book
256 + 26n for five roles and four labels before links. Use the existing
owner/verification charges plus both directions for every grant-only
pair, including sentinels. [Plans](calendar-read-scalability-2026-12-23/reader-plans.txt)
show indexed grant checks, including operation keys; unique operations
allow exact read/read+edit set validation without ordered group_concat.
These are component-tested trial envelopes, not a derivation for other
builds, statistics, schema sizes, role sets, corrupt heads, off-month
shares, recurrences or arbitrary fan-out. The guard runs before optional
work; it is **not** pre-admission proof of every early or failed path.

- Proofs = 2 × (n + k + h + 4) here: all owners, including the grant-only
  root, all contributors even on overlap, one extra caller membership
  and three non-self labels. At 31/11: 98; 31/12: 100, but the prior and
  link reservations require 12,640 > 12,500 so linked context alone is
  unavailable. At 31/13 the 101st proof stops the page. At 20/19 the
  76,581 core reservation refuses even where a diagnostic witness fits.
  Witness-only requests supply test tokens, never a fallback for users.
- [Races](calendar-read-scalability-2026-12-23/reader-races.csv):
  crossing T and a committed WAL revocation between snapshots block
  release and stale continuation. Refresh after revocation keeps the
  item via its surviving read grant. At T the 31/2 case refreshes to
  32 roots, four contributors and 84 proofs; the 31/11 case exceeds 100.
  A first ANALYZE at 20/18 forced a release reprepare; on `alt`, 41,477
  assembly + 24,378 release fit 46,290 + 27,664 reserved.
- CSV: `stat1/stat4` count **source fixture** rows, not later WAL race
  writes or samples used. Core includes setup and preparation. Native
  VM and prepare columns span both lanes; reprepare work may show up
  only in total callbacks. CPython lacks statement status here.
  On interrupted diagnostics include cleanup (three more callbacks);
  native load + prepare + VM − optional reached 75,080 even without a
  replan. No interrupted request returned a page.

**Maintenance, independently.** [Writer](calendar-read-scalability-2026-12-23/reader_maintenance.py)
and [results](calendar-read-scalability-2026-12-23/reader-maintenance.txt)
on 3.53.2 WAL. One synthetic exclusive offline transaction, 32-head
keyset batches, ≤79 postings per eligible grant and one per eligible
membership. At 1,000 fan-out, 2,006 grant and 1,006 membership heads
produced 30,098 + 1,004 postings. Independent recursive reconstruction,
per-reference comparison with overflow sentinel and paged physical
count caught seven drift cases. Full build and seal: 2,891,541 writer
callbacks including 1,367,502 verification; extreme 32-head refresh
alone: 2,400 postings / 89,026. Warm writer observations, not read costs.

Abort/rebuild, old and new WAL snapshots, revoke, membership end, revision
and operation edits passed. The four-edit transaction stayed at 4,444
callbacks. Group adoption rose from 346 to 158,667; at 1,000 heads group
deactivation/reactivation cost 123,734/145,733. A **hypothetical** owner
revision invalidated 30,000 postings (530,913). Batching limits memory,
not transaction duration. Epoch mismatch blocks a cooperating reader;
missing both epoch and delta passed the toy gate but failed deep check.
No reader integration, complete writer coverage or crash proof claimed.

**Next:** obtain the actual Python-linked target fingerprint and repeat
on an authorized matching disposable environment, not a replacement
library. Require fixed setup/prepare/release reservations for that build
and both privacy pairs. If it also fails, revisit the reader design
before any library or host decision. Map every writer and bound group
changes separately. Keep D-02, limits and release hold.

### Reproduce the WAL trial

[WAL adapter](calendar-read-scalability-2026-12-23/reader_wal.py) ·
[workload](calendar-read-scalability-2026-12-23/reader_workload.py) ·
[matrix](calendar-read-scalability-2026-12-23/reader_matrix.py) ·
[controls](calendar-read-scalability-2026-12-23/reader_controls.py).
Same environment as above. Arguments give **owned** roots before the
extra grant-only root. On a matching offline environment use `linked`
for inventory and append `--linked` to matrix/control calls to test
only the Python-linked build (requires QPSG and SQLite C symbols;
diagnostic counters, no borrowed reservations).

```sh
export PYTHONPATH=src:.:tests
lab=docs/design-notes/calendar-read-scalability-2026-12-23
.venv/bin/python -B "$lab/reader_wal.py"
.venv/bin/python -B "$lab/reader_matrix.py" 30-2 30-11 30-12 30-13 21-17 19-18 19-19
.venv/bin/python -B "$lab/reader_matrix.py" links 19 11 14 15 16 17 18 19
.venv/bin/python -B "$lab/reader_controls.py" plans
.venv/bin/python -B "$lab/reader_controls.py" races
.venv/bin/python -B "$lab/reader_maintenance.py"
```

## Cortext1 system SQLite replay

2026-12-24 · **Positive for the tested SQL; retain the hold.** The
[target evidence](calendar-read-scalability-2026-12-23/reader-target.txt)
is from Cortext1 x86-64 `/usr/bin/python3 -I -B` 3.12.3, SQLite 3.45.1
(`e876e51a…ccalt1`, STAT4 off), not the Mac comparator. Verified QPSG,
read-only handles and committed WAL-only marker with sidecars on all
seven synthetic files. No service, installed application environment
or live file inspected. Service interpreter, permissions and parity unknown.

System Python lacked Flask and Werkzeug. [Local generator](calendar-read-scalability-2026-12-23/reader_target_bundle.py)
ran the linked test pager against exhaustive truth and captured final
statements, bindings, lanes and row digests. [Isolated replay](calendar-read-scalability-2026-12-23/reader_target.py)
used only stdlib, the lab meters and disposable fixtures. All 55 native
traces matched ordered rows (exclude only generated statistics objects
from the manifest digest, charge the full scan). All 54 Python repeats
agreed on statement callbacks; first ANALYZE between snapshots ran once,
natively. All 24 first/next pairs matched costs. Proof counts, cursor
decisions and optional admission are **local trace inputs**, not host
HTTP results. No target execution of the permission or cursor policy.

| Authorized roots / keys | Measured core, assembly + release | Trial reservation |
|---|---:|---:|
| 31/2, analyzed control | 22,629 | 33,575 |
| 31/11, 98 proofs | 44,119 | 57,474 |
| 31/12, 100 proofs, links unavailable | 46,485 | 60,101 |
| 20/18, seed → 1,000 rejected → +1,000 later → +1,000 pending | 58,871 → 58,871 → 59,747 → 59,147 | 73,954 |
| 20/18, ANALYZE during page | 39,516 + 23,201 = 62,717 | 73,954 |
| 20/16, no hidden links / private / both / opaque | 54,480 each | 68,636 |
| 20/19, raw diagnostic only | 61,237 | **76,581: refuse** |

No hidden-volume refusal observed. Private edges added one **optional**
step (9,598 → 9,599 assembly); variation is not zero. Peak optional
11,076 per phase, 11,656 combined. At 31/13 the captured 101st proof
stopped the page. Stale and refreshed traces at T matched, including
21 roots, four active grants and 94 proofs after the 20/18 transition.
No component overruns observed; retain the conservative 19-key refusal
for this shape. These samples do not prove the comparator allowances
for arbitrary 3.45.1 programs or future statistics.

The 21 sampled plan summaries stayed stable before/after pressure:
39-slot grant driver, indexed operation/owner and 54 directory pair
seeks at 18 keys. Unlike local 3.53.2, the relation verifier has two
`Next` opcodes and root seed existence uses nested correlated subqueries.
Analyzed schema preparation was 4,575 callbacks (71 stat1 rows);
reprepare charged a further 4,575 during release. In the evidence,
`A/R` and `OA/OR` are core and optional phase totals; setup is included.
Load + other prepare + VM + delta reconciles to all four. An initial
attempt stopped on the native harness tail assertion; retained the SQL
buffer through the check and reran from fresh fixtures. Python 3.12
warned about numbered placeholders in diagnostic EXPLAIN; check binding
portability when qualifying another interpreter.

Reproduce with the preceding local environment in private scratch:
`reader_target_bundle.py --linked OUT.zip` (new path). On an authorized
isolated matching interpreter, pipe that archive into
`python3 -I -B reader_target.py --linked --target SHA256` using its
actual digest. The archive is executable test input; use only the trusted
generator. The low-priority process removed its own scratch. Next verify
service build parity separately if authorized, then check integrated
admission and release on that build, including reservation derivation
and writer coverage. No library change indicated.

## Service-interpreter HTTP experiment

2026-12-24 · `4cb9152` plus local SPINE-112 drafts. **Experiment only;
hold 0.17.0.** [Integrated tests](calendar-read-scalability-2026-12-23/reader_api.py)
and [complete target results](calendar-read-scalability-2026-12-23/reader-api.txt).
This extends the 55 SQL replays; those were not HTTP tests.

**Parity and isolation.** The web process's interpreter path and resolved
Python executable matched the isolated venv probe. Its mapped CPython
`_sqlite3` and `libsqlite3.so.0.8.6` matched both paths and inodes.
x86-64 Python 3.12.3, SQLite 3.45.1 (`e876e51a…ccalt1`, no STAT4);
the probe enabled QPSG. Used that interpreter and installed dependency
directory (Flask 3.1.3, Werkzeug 3.1.8), **not** installed Spine 0.16.0.
Loaded checkout 0.17.0 and test code from private scratch. No claim
about deployed code, connection flags, WSGI/server settings or latency.
No listener, service requests, operator configuration or ledger inputs.

**What ran.** Six unchanged [HTTP tests](../../tests/test_calendar_http.py)
first, including route/header integrity, account selection and errors.
Then in-process Flask POSTs to `/api/v1/application/calendar/range`:
real v1 envelope and schema validation, selected-operator admission,
page packing, signed cursor/proof cache, final identity and time checks,
canonical encoding and errors. No v2 route or wire. Substituted the
lab's cold connection reuse, fixture manifest check, Option B authority,
UTC point selection, D-02 queries, neighbor reads and exact-ID recheck
of the original buffer instead of v1 reassembly. Synthetic service time;
real monotonic request budget. Committed WAL marker, one fresh read-only
connection per request, two transactions on success. Exhaustive rights,
first transition and canonical label/proof oracles ran outside the meter.

**Measured, after ANALYZE.** Core includes both transactions. Optional
shows assembly + release. Keys include the caller; activities include
grant-only roots. Caps are trial reservations, not cost observations.

| Authorized shape | Proofs | Core / cap | Optional | HTTP / links |
|---|---:|---:|---:|---|
| Personal 30, one key | 66 | 18,816 / 29,713 | 1,501 + 679 | 200 / available |
| Group 31, 11 keys | 98 | 44,119 / 57,474 | 10,541 + 886 | 200 / available |
| Same roots, 12 keys | 100 | 46,485 / 60,101 | 779 + 779 | 200 / unavailable |
| Same roots, 13 keys | 101 | 48,900 / 62,792 | 779 + 723 | 503 proof overflow |
| 20, 18 keys: seed → rejected → later → pending | 90 | 58,871 → 58,871 → 59,747 → 59,147 / 73,954 | 10,663 + 687 | 200 / available |
| At T, 21 roots, 18 keys | 94 | 59,585 / 74,493 | 613 + 613 | 200 / unavailable |
| 20, 19 keys | 42 at stop | 40,664 / 76,581 | 0 + 0 | 503 before context |
| 20, 16 keys: 1,000 items, private/opaque variants | 86 | 54,480 / 68,636 | 9,598–9,599 + 687 | 200 / available |

The 18-key steps cumulatively add 1,000 rejected grants, 1,000 later
starts and 1,000 pending memberships with unchanged rights, epoch,
earliest transition and D-02 evidence. At T the old cursor received
409. Refresh included both tied grants, lost the expired contributor,
retained the overlapping edit+read, added the new root and disclosed
the previously withheld label. Links no longer fit: 802 prior + 11,966
requested exceeds 12,500. Likewise 1,062 + 11,578 at 31/12. Both
returned an unavailable section and empty map, not a truncated graph.
The 19-key refusal is **not** a measured 75,001-step exhaustion.

At 16 keys the same calendar included two authorized links. With
200 pending memberships and 972 expired grants fixed, compare no extra
edges, 1,944 private edges, both, then 341 opaque edges alone. One
optional callback of variation; no change in available data. Both
pressure families reused their **original** cursor before minting
another, including before and after each ANALYZE. Seven-item pages
reconstructed the exact ordered entries and normalized link facts of
the full 20-item result. No evidence of a private-volume refusal on
this build in these shapes. This is not a timing privacy test.

**154 experimental POSTs** (77 per driver): 132 successes, 22 expected
refusals; all 22 first/next comparisons matched budgets. Unknown
selection account: 403. Altered signature: 400. Cross-account reuse:
409. Revoking both grants between assembly and final check with an
epoch advance withheld the page and invalidated the old cursor (409).
Refresh lost exactly one root and its link. A visible label edit at
unchanged epoch also withheld the buffer (409); refresh showed the
new name. No refusal emitted a result or added a proof.

**Recommendation:** retain Option B for this target, not a SQLite swap,
new limits or release clearance. Peak accepted core 59,747, optional
10,663 assembly / 886 release (maxima separately); narrowest successful
core reservation leaves 507 steps. Keep the 100-proof, 75k core,
12.5k per-phase optional, 25k optional total and 5 s guards. Local
3.53.2/STAT4 still refused on rejected-only ANALYZE. No portable proof.

Next prove the [§7.2](../../specs/application-calendar-storage.md#72-remaining-proof-gate)
cold/prepare/reprepare envelope against the final manifest, including
denials, busy/identity races, non-point shapes, protected dependencies and
project/collection summaries. D-02 parity here is for fixed labels,
not arbitrary fan-out. Writer coverage and drift prevention remain
independent gates. The 3.12 runs reported deprecation warnings (63
records per batch; messages not retained); check placeholder portability
before targeting another Python. 103 local regressions passed.

**Reading the evidence.** Each paired row compares Python `LedgerConnection`
(no statement cache) to native counters on the same linked library:
status, decoded result including cursor, proof count, lanes, SQL, bindings,
row counts and per-statement callbacks. Race sequences run once per
driver on independent fixtures. `coreA/coreR` and `optA/optR` include
setup, read and transaction end. Setup is a subset, not an addend.
Native load + other prepare + VM + delta reconciles to the four totals;
Python-only rows marked `callbacks` have no native breakdown. `coreCap`
is the trial reservation at context admission **after** root discovery;
`linkCap` is the assembly debit, not the entire optional allowance.
Early denials have measured cost but no success-shape reservation.
These do not bound every rejection or measure all preparation work,
host CPU or file I/O.

**Reproduce.** In a private empty scratch directory choose a new output
path outside the repo. From the root use the existing lab path (L =
`docs/design-notes/calendar-read-scalability-2026-12-23`):

```sh
PYTHONPATH="src:.:tests:$L" .venv/bin/python -B "$L/reader_api_bundle.py" "$OUT"
.venv/bin/python -I -B "$L/reader_api_isolated.py" --linked "$SHA" < "$OUT"
```

The [bundler](calendar-read-scalability-2026-12-23/reader_api_bundle.py)
selects imported project sources and fixture reads. Verify the SHA-256;
the second command is a local smoke only. On the authorized host, feed
the same trusted archive on stdin to the [bootstrap](calendar-read-scalability-2026-12-23/reader_api_isolated.py)
as code via `-c` under the service venv's Python `-I -S -B -u`, clean
environment, nice +15, `--linked --target access SHA`, then separately
`--linked --target links SHA`. No package install. Temporary databases
are generated there and discarded. The first combined trial stopped at
a bad **test** assertion: limit participates in v1 query/snapshot hashes.
Compare hashes only within the same family; compare ordered entries and
link facts across limits. Also distinguish the terminal suffix from a
complete unpaged result. A second trial completed the link pressure checks but incorrectly
applied a native status assertion to a Python-only race control. Check actual phase
totals on both, statement status only on native. Results above use
the corrected harness only.

## Cost and maintenance disposition

2026-12-24 · SPINE-112 · `4cb9152` plus drafts. **Neither gate qualifies.
Hold ratification, release and activation.** The previous 154-request
result stands for those cases. The new experiments found an actual
private-row availability difference, unbounded setup inputs and writers
which skip the proposed indexes. No change to contracts, limits, D-02,
runtime or data. No conclusion that deployed Spine runs this reader.

**Evidence.** [Target traces](calendar-read-scalability-2026-12-23/cost-target.txt)
and [local contrasts](calendar-read-scalability-2026-12-23/cost-local.txt).
Seven isolated runs on the previously verified service interpreter:
Python 3.12.3, SQLite 3.45.1 `e876e51a…ccalt1`, QPSG on, STAT4 off.
Each asserted the full SQLite source ID. Private synthetic WAL, in-process
Flask test client, checkout sources, no service or operator data. Same
[v1 transport and substitutions](#service-interpreter-http-experiment);
primarily native instrumentation on that linked library, **not** new
Python/native parity for every variant. 158 logged request rows (123
HTTP 200 including diagnostic negatives, 35 denials); the three bad
identity/token comparisons each used both readers and log one paired
row. Excludes bundle construction, SQL-only probes, extra opcode
capture requests and reruns. Count rows, not independent samples.

### Query and disclosure results

- **Authority and paging: pass on tested shapes.** After statistics
  refresh, 30 roots, nine keys, 200 pending memberships and private,
  mixed or opaque edges: same initial/continued pages, 26,646 + 11,006
  core, 80 proofs, optional assembly 7,868–7,869. At a fixed first
  transition 40 roots with 5/6/7/8/1,001 starts and 46 with 1/2/1,001
  preserve results. 47 plus people and 48 links-only use 100 proofs;
  48 plus people refuses at 101. Five roots, two keys, 42 current grants
  use 100; 99/100 hit the point-query witness before head validation.
  With three directory targets, 99 to 102 pairs crosses a **driver**
  batch, not a row cutoff. 111 probes/39 hits still match the oracle
  at 100 proofs; one more caller membership hits 101. At the transition
  the old token fails, refresh includes the new root (94 proofs);
  optional links no longer fit. Tamper, revocation and changed D-02
  label controls refuse without installing a new proof.
- **Placement: partial.** [Mixed controls](calendar-read-scalability-2026-12-23/shape_gate_local.txt)
  describe the substitutions. On target UTC and civil carry, three
  occurrences, unplaced and defer-only distinctions, forced fallback,
  and a grant-dependent out-of-window source exercised real loaders.
  Mixed 11,154 + 4,000 core (100 cover seeks, two hits, two definition
  rows, 25 recurrence work units). Source change before release: 409.
  Not arbitrary fan-out, seed ambiguity, real pin loss or transitive proofs.
- **Private location cliff: fail, narrow alternative passed.** With
  stale statistics, same authority, epoch, deadline and content, private
  history 1,536 → 1,537 changed the inherited primary-location scan from
  available (12,496 per phase) to unavailable (12,500 in assembly;
  VM counter three higher). Driving indexed lookups with authorized IDs
  yielded identical full results at **163 per phase** in both worlds.
  Keep that plan for qualification; still bound receipt depth. This is
  independent of the private-link control above.
- **Containers and edges: pass on fixtures.** [Endpoint adapter](calendar-read-scalability-2026-12-23/cost_endpoint.py)
  privately checks canonical kinds and both detail columns. Only a
  test-local validator admits null detail on containers; v1 rejects this
  graph. A group project and individually shared collection appeared as
  endpoints only, never roots or second-hop discovery. Five roots, four
  matches, three verified edges, two missing summaries, 20 proofs,
  2,592 optional bytes including standalone projections. Analyzed
  11,943 + 5,023 core, 708 + 146 optional. Bare→opaque race, endpoint
  revocation and stale page each refused. [Dense control](calendar-read-scalability-2026-12-23/cost_edges.py):
  self/last key, 204 matches → 102 distinct relations; 8,099 + 4,134
  optional with/without statistics. At 182 distinct relations the trial
  asked for 13,939 assembly steps: no partial map, no release reads for
  that scope. Not a complete endpoint authorization or byte proof.

### Cost accounting: why the gate fails

[Base and sensitivity tests](calendar-read-scalability-2026-12-23/cost_budget.py)
check **all** 405 shipped schema-25 object fingerprints plus 11 calendar
objects and two Option B objects. [Combined trial](calendar-read-scalability-2026-12-23/cost_seal.py)
adds both draft expiry controls, the publication marker, and 29 actual
lab permission guards. 418 → 450 named objects, 600 → 632 schema rows
including automatic indexes before statistics. Check marker and clean
queue **in both transactions**. Expected additions come from synthetic
fixture construction, not an independently compiled successor manifest.
No durable time/edge writer fence or final version/migration
objects are included. The `proxy/expanded` experiment
is size sensitivity only; `seal` actually runs the guards.

| Combined trial, 20 roots | Core assembly + release | Old trial reserve | Optional A + R |
| --- | ---: | ---: | ---: |
| 16 keys, refresh between phases | 36,775 + 22,048 | 68,636 | 9,598 + 687 |
| 18 keys, cold | 39,928 + 18,329 | 73,954 | 10,663 + 687 |
| 18 keys, refresh between phases | 39,928 + 23,628 | 73,954 | 10,663 + 687 |
| 18 keys, refreshed first/next | 40,674 + 18,812 | 73,954 | 10,663 + 687 |

Core includes setup (23 per transaction), preparation, reads and close
SQL. In the 18-key reload, 6,855 prepare callbacks + 63,237 VM steps +
4,814 nested reload callbacks (one reprepare) = 74,906 total across
**both** lanes; cold load 4,431 is already inside preparation. No double
charge. SQL callbacks do not price OS work or prove elapsed deadlines.
Local 3.53.2/STAT4 refused 18-key reload and both refreshed pages.

**Conditional bounds, not fits.** [Program checks](calendar-read-scalability-2026-12-23/cost_vdbe.py)
count one outer sequence, each driven tuple including miss and end test,
each traversed loop body (including prefetched/witness rows), plus
LEFT JOIN null paths and extra unique-key successor tests. For the
recognized target opcodes, K input tuples, H visited hits, **excluding
prepare**:

| Program | VM upper expression |
| --- | ---: |
| Current point / owner | 10 + 16K + 5H / 10 + 14K + 9H |
| Ordered next start / membership prefix | 17 + 5H (next H ≤ 1) |
| Membership recheck / directory pairs | 15 + 96K / 11 + 13K + 13H |
| Grant recheck including operations | 18 + 156K + 11H |
| Explicit share pairs / edge verify | 11 + 10K + 10H / 17 + 45K |

Grant H counts **operation rows**, ≤2 per eligible item grant, ≤5
defensively under canonical PK/CHECK. Every grantee drives 39 point
seeks and a separate next seek, not just successful heads. On overflow
include the extra visit even if validations never start. Verification
on 3.45.1 has two additional `Next`/unique owner end tests vs local
19 + 41K. The former 42/key allowance isn't established by this
derivation; no measured breach in the 100-key batch (4,017 VM hits
case / 817 all misses, 11 prepare). The 45/key trial preserved both
pages. Recognizer success on one arity is not induction over every
batch, distinct hit count or other plan. No corresponding general
bound yet for all range, recurrence, receipt, protected-time, repeated
label, denial or release shapes.

**Why not adopt those numbers?** [Shadow worksheet](calendar-read-scalability-2026-12-23/cost_terms.py)
retains the old point/range terms but substitutes the following *trial*
allowances per phase. For S=633 schema rows, I≤455 ordinary stat1 rows
(one per table/index, no STAT4), use 7S + 5I + 46 cold, 5S + 322 for
manifest, admission and control. For k grantees, h current grant hits,
d additional D-02 caller memberships and y targets:

- 168 + 101(k−1) and 168 + 101d for the two membership lanes;
  101 = 5 visit + 96 recheck. For P=(k−1+d)y directory pairs add
  51 ceil(P/100) + 26P, including misses at the hit price.
- 728k + 96 + 216h + 5 for grants. Per prefix: 10 + 16×39 + 22
  plus assumed prepare 40 + 32; each hit 5 + 156 + 11×5. Extra five
  for a terminal point witness. These use single head batches up to 100.
- The fixed and prepare allowances and prior point terms remain
  hypotheses. They don't justify arbitrary reloads or authorize charging
  from observed hidden row counts. Compare **max(reserved, metered) per
  term**, including release and denial, before relying on any total.

Even ignoring other gaps, the original directory formula is wrong:
at +35 caller memberships the old member+shared 730 covers only a
fraction of 5,042 measured per phase. Group the two bins: raw SQL
classification can attribute a directory recheck to membership.
The shadow total grows from 28,800 to 42,498 on that shape. At 20/16
it gives 69,898, but 20/18 becomes **75,244** before a new interrupt
allowance. This is a conservative estimate that **fails to certify**
a real success, not proof it must fail. Tighten real paths and bounds,
not the shared limit or the user's rights.

**Independent counterexamples and controls.**

1. No bound on unrelated noncolliding schema objects follows from
   [runtime preflight](../../src/spine/ledger/preflight.py). Stress
   only: with 755 auxiliary indexes, 1,389 schema rows fixed, one
   unrelated row and fresh ANALYZE moved stat1 from 75 to 830 rows.
   The same 90-proof first/next pages went from 72,287 core to an
   interrupt at 75,001 plus three rollback callbacks. This is not a
   normal deployment estimate or an edge-volume failure. A reservation
   needs a known schema/statistics envelope **before** cold preparation;
   inspecting the loaded file after the fact is too late.
2. Leaving four callbacks free covered rollback but not executed
   instructions. With 1,360 / 2,110 extra indexes, using the larger
   of progress and prepare+VM per statement adds 22 / 7 to 75,000
   (release / assembly). A **diagnostic**, not a product cutoff, left
   256 free and checked interruption after prepare: sampled 74,760,
   74,809, 74,773 including cleanup for +755/+1,360/+2,110. On local
   STAT4 the unchecked nested prepare even proceeded to step, 84,981
   callbacks and wrong refusal; pre-step stop + diagnostic margin gave
   74,748 and capacity refusal. Neither margin is a general bound.
3. [Connection tests](calendar-read-scalability-2026-12-23/cost_races.py):
   uncommitted WAL writer invisible, checkpoint possible after cleanup;
   missing required index at release refused. A synthetic path swap
   between phases let an unguarded reused handle serve the detached
   snapshot. A second same-file check refused that swap, and a fresh
   request refused the old cursor. This does **not** close open-time
   races or ABA: require pinned file identity and drain before restore.
   Separate read-only lock probe observed SQLITE_BUSY with six callbacks
   and rollback at a nominal 30 ms timeout. Not an HTTP busy proof:
   per-statement busy waits can reset. Need one cumulative busy and
   elapsed deadline through close, including both transactions.

### Maintenance: fail without complete writer participation

- [Permission writer inventory and results](calendar-read-scalability-2026-12-23/writer_gate.txt)
  and [probe](calendar-read-scalability-2026-12-23/writer_gate.py).
  Local provisioning, both protected create paths, recurring child creation,
  membership/adoption, direct group status and grant changes including
  revocation. A real group update can leave eligibility stale. A grant
  operation change can evade epoch equality; a status-only trigger misses
  group replacement. Expanded guards plus finalization caught tested
  omissions; joined target reader refused a dirty same-epoch queue at
  release and fresh admission. Synthetic foreign-key-off fault only.
- [Projection writer inventory and results](calendar-read-scalability-2026-12-23/projection_gate.txt)
  and [probe](calendar-read-scalability-2026-12-23/projection_gate.py).
  Standalone relation missed both directions, v2 title left an indexed v1
  at unchanged epoch, separate WebService connection skipped projection.
  Lab-only tracking passed selected final-owner orderings, replay,
  rollback, interrupted builds and independent WAL visibility. Independent
  reconstruction caught 11 projection defects; a plausible zone-counter
  surplus evaded touched-row checks. Permissions have a separate seven
  fault reconstruction. Neither family proves the other. TEMP hooks
  cannot enforce participation by new or old connections.
- **Bounded per item/edge, not per group.** Local projection-only
  callbacks at +100 and +1,000 degree: 311 remove, 342 restore, 171
  archive excluded project, 4,350 title update with 33 old/new blocks.
  Largest reconstruction 1,008 heads and 4,006 directions. Each eligible
  grant interval needs ≤79 postings (two per level ×39 plus start);
  replacement ≤158. But flipping a 1,000-member group touches 1,000
  postings and cost 299,614–336,614 local writer callbacks. The current
  roster precheck admitted member 101 then refused the next plan. It
  is **not** a storage invariant; do not infer a cap. A hypothetical
  owner-revision change affected 30,000 postings at 1,000 grants;
  this is not a supported transfer or a reason to build a bridge.
  These are samples, not charges to the calendar read budget.

**Next decision.** Recommend a controlled schema/reader envelope for
Calendar, including an explicit treatment of extra objects, not a limit
on grants, private rows or group size. This is a compatibility decision,
not permission to reject currently valid files. If operator-added DDL must
remain possible without qualification, the cold-open approach needs
a different bounded strategy. Independently prototype durable writer
participation across connections and group-key invalidation without a
roster rewrite; keep first ownership offline. Until then neither assuming
a clean epoch nor checking just the old manifest is safe. Qualify the
combined final layout, including migration/restore exclusion, placement,
all release paths and tight reservations, before changing the hold.

**Reproduction.** Same private synthetic environment and bundle procedure
as [above](#service-interpreter-http-experiment). With L set to the
evidence directory and M one of `fixed cost shape endpoint race seal edges`:

```sh
PYTHONPATH="src:.:tests:$L" .venv/bin/python -B -c "import cost_gate; cost_gate.run('$M')"
```

For isolated runs build a fresh archive per matrix with
`reader_api_bundle.py --gate G OUT` (G=M except cost→budget, race→races);
use its digest with `--linked --local M SHA` locally or the authorized
target bootstrap `--linked --target M SHA`. Lazy fixture imports require
exercising the shape setup when bundling. Use the writer files' commands
separately. Per-run digests identify the actual sent archive; later
harness edits change archive bytes. No host paths, credentials, operator
database or server required. Local regressions: 103 calendar/ledger
unittests, 28 writer-focused unittests, and the focused series/read
tests passed (sets not necessarily disjoint).

## Deployed catalog compatibility

SPINE-112 · 2026-12-24 **12:46:31 UTC**. No observed current deployment
needs an exception for extra persistent objects. This is a compatibility
observation, **not** a change to the [existing rule](../../specs/architecture.md)
or a qualification of Calendar v2.

| Cortext1 ledger | Installed release / schema | Tables | Explicit indexes | Triggers | Views | Required matched | SQLite autoindexes | Total |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Production worker | 0.15.0 `e626945` / 23 | 114 | 132 | 125 | 0 | 371/371 | 172 | 543 |
| Staging worker + web | 0.16.0 `ded9c0e` / 24 | 119 | 135 | 150 | 0 | 404/404 | 181 | 585 |

Both: **zero extra, missing or changed objects**; no statistics tables
or other internal objects. Autoindexes had null SQL and canonical table
parents. No custom trigger side effects, optimizer indexes or views to
preserve. Not finding statistics today does not rule out future ANALYZE.

**Method.** Matched service arguments, working directories, install
metadata, worker file handles and distinct file identities. Production's
release symlink is an alias; older release directories are not additional
deployments. Both staging units specify the same file. Used SQLite 3.45.1
with existing WAL and SHM, read-only URI, query-only, process filesystem
write denial, short deferred snapshots, 35 ms busy timeout, progress and
row limits. Only main catalog and ledger schema version allowed; no
instance or domain rows. Each successful snapshot took about 5 ms.
Compared type, exact name and SHA-256 of stored SQL with each installed
manifest using [preflight semantics](../../src/spine/ledger/preflight.py);
also enumerated objects outside the required set. Package and release
files match the retained [23](../../src/spine/ledger/schema_object_manifest.schema23.json)
and [24](../../src/spine/ledger/schema_object_manifest.schema24.json)
manifests (SHA-256 prefixes `be209f6d0b33`, `d09e417f8d5c`). Neither
deployment should be compared to checkout schema 25.

**Dependency evidence.** The host deployment skill's environment map
(lines 8–11, 24–26), Anchor and Stage Anchor operating files and
`ops/spine_daily_agenda` (18–19, 66) agree with the service paths.
No custom-object creation or dependency found in the checked deployment,
backup guidance, helper, installer or reporting paths. Spine Packs
uses the command interface; Kinflow web uses HTTP. Thalamus's older
read-only SQL prototype names 14 tables in both manifests. Spine's
[connection-local triggers](../../src/spine/ledger/transactions.py),
migration staging and [separate capture stores](../CONTEXTUAL_NOTIFICATION_LIVE_CAPTURE.md)
are not persistent extensions to the main ledger.

**Exclusions.** No additional active unit or local operational ledger
identified. Local Spine and Thalamus editable installs point to the same
source, not separate running deployments. The older Kinflow daemon is
disabled and inactive. Stage Anchor explicitly excludes the August
private staging file. The June `ledger.sqlite` in the staging data
directory is distinct, unchanged since June 16, with no observed holder
or active path reference; the [runbook](../OPENCLAW_DEPLOYMENT_RUNBOOK.md)
uses that name as an example. No sidecars: opening it under the write
guard failed read-only; its catalog is **unverified**. No immutable
retry. Archived copies, inactive unit backups, disposable tests and
hypothetical lab extensions are not deployments. No claim about unknown
installations, private automation or future restores.

**Recommendation.** A Spine-managed persistent schema appears compatible
with both active ledgers. Recheck each target or restore against its own
release before any future enforcement. Distinguish SQLite-managed objects,
budget statistics separately, and surface unexpected objects for review,
not automatic deletion. Existing cost and writer gates remain open.

## Managed schema and writer experiment

2026-12-24 · SPINE-112 · `4cb9152` plus drafts. **Keep the managed
schema direction and the release hold. Do not select the filtered group
join.** It removed roster writes but introduced a read failure. No
shipping schema, authorization, compatibility or budget change.

### What the managed boundary buys

[Current admission](../../src/spine/ledger/preflight.py) requires a set of
objects; it does not bound the catalog. The [draft successor](../../specs/STORAGE_ATOMICITY_SPEC.md#managed-operational-schema-spine-112-draft-successor-only)
requires an exact catalog, bounded engine profile and custody across
opens. The [deployment check](#deployed-catalog-compatibility) supports
that direction, not automatic acceptance of future upgrades or restores.

[Local catalog controls](calendar-read-scalability-2026-12-23/schema_envelope.txt)
([script](calendar-read-scalability-2026-12-23/schema_envelope.py)) distinguished
405 required schema-25 objects, 181 automatic indexes and 80 separate
TEMP hooks. Required-index drift failed both rules. Only the trial
rejected all four classes of extras, an orphan sequence table, six
invalid stat1 cases, unexpected STAT4 and a TEMP shadow. A drained or
stale registration and a different file were refused before ordinary
open. At +755/+1,360/+2,110 extra indexes on the combined layout,
offline inspection refused publication; **zero request opens**.
No removal of extras. A same-inode view addition still defeated file
identity alone. The lease is a simulation, not cross-process exclusion:
protect the entire file family and namespace, disallow online DDL/stat
changes and fence replacement before budgeting cold setup. Offline
inspection itself can be costly.

### Persistent writer trial

[Barrier and verification](calendar-read-scalability-2026-12-23/durable_fence.py),
[connection tests](calendar-read-scalability-2026-12-23/fence_checks.py),
[roster tests](calendar-read-scalability-2026-12-23/group_fence.py) and
[local output](calendar-read-scalability-2026-12-23/fence-local.txt).
Persistent main triggers require a versioned per-handle function, pin
incarnation and track coalesced SQL obligations with a deferred FK to
an empty parent. The test hook extends the existing authorizer and
finalizer; TEMP observations are not the publication barrier. Verify
membership, group, grant, time and neighbor rows from canonical fixtures.
Only the offline fault injector can explicitly bypass ordinary checks
in the lab. Synthetic counterfactuals for **read** costs hold epoch
fixed and are not evidence of writer participation.

- Backfill rolled back mid-build and after installation; a second WAL
  reader saw only committed state. Independent reconstruction checked 8
  heads, 37 cover rows, one pin set, 6 directions. Old precompiled SQL
  with FK off, unregistered standalone helper, title command and separate
  web writer refused. With participation: both creation orders, relation,
  title without epoch change, series removal, completion, web create and
  replay passed. Preview copies needed explicit registration after backup.
  Test-only hooks, not changes to those entry points.
- Savepoint, interrupted SQL, post-refresh failure, missing finalizer,
  direct derived writes, epoch-less grant operation deletion, stale
  incarnation and grant revocation (37 → 0 slots) checked. Pin recursive
  trigger behavior: resetting it allowed implicit replacement to skip
  anchor deletion tracking in an early trial. Final tests reject the
  reset and replacement. A second fault let a reused handle recertify
  a mismatched seal on empty read; re-admission plus finalizer checks
  now reject tested read, write and standalone edge cases. **Fast
  readiness missed all four forced projection faults**; the independent
  audit caught those and four group/grant/candidate faults.
- [Group-key trial](calendar-read-scalability-2026-12-23/group_key.py)
  and [evidence](calendar-read-scalability-2026-12-23/group_key.txt):
  a status change flips one group key, **zero membership posting
  changes**. Adoption at 1/100 also updates one requested role.
  Existing provisioning still refuses the 1,000-member plan; isolated
  adoption there is hypothetical. Revocation while inactive did not
  resurrect authority after reactivation. No new group-size policy.
- **Unexpected FK cost:** even with fixed projection writes, deactivation
  took 4,346 / 4,940 / 10,340 warm writer callbacks at 1/100/1,000.
  The fixture grows grant and membership history together. Local statement
  tracing localized the growth to receipt insertion with pending deferred
  debt. Seven experimental indexes on previously unindexed receipt FK
  children held the full command at **1,264 off / 1,262 on** at each
  size on both builds, 10 changes including bookkeeping. No proof all
  seven are necessary, or all other FK paths are bounded.

Not an every-writer proof. The trigger inventory is the lab's WATCH set
plus anchor and revision guards; not all recurrence children, selectors,
worker compositions, imports or maintenance paths. No arbitrary writer,
privileged SQLite configuration or filesystem tamper defense. Require
exclusive custody and compatible, safely registered functions, independent
validation of prior postings, complete canonical writer/connection
coverage, rollback and old-binary checks against the final migration.
The group generation is not a permission or a new cursor field.

### Combined read cost and privacy

[Target output](calendar-read-scalability-2026-12-23/owned-target.txt)
and [integrated probe](calendar-read-scalability-2026-12-23/cost_owned.py).
Same [v1 Flask substitutions and service interpreter](#service-interpreter-http-experiment);
isolated linked SQLite 3.45.1, STAT4 off, QPSG on. No service access.
An independent trial catalog includes both expiry controls, seven
receipt indexes and all persistent lab guards: **526 explicit + 182
automatic = 708 rows**, 232,087 stored SQL bytes before statistics.
Allow one standard stat1 table and at most 465 keys for this layout,
including WITHOUT ROWID primary keys. Tested 81 stat1 rows, not 465.
Both transactions compared type/name/parent/SQL and clean seal. The
catalog is not a packaged successor manifest. Pre-open exclusion is a
separate test, not part of this HTTP implementation.

| 20 visible roots, three active grants, four people | Cold A + R | Refresh between phases A + R | First/next after ANALYZE | Proofs |
| --- | ---: | ---: | ---: | ---: |
| 16 keys | 39,500 + 18,990 | 39,500 + 24,975 | 60,134 | 86 |
| 18 keys | 42,771 + 20,640 | 42,771 + 26,533 | 64,729 | 90 |

- 41 logged access requests: 37 successes, three required authority
  refusals and one unpublished-state refusal. 18-key holder: rejected,
  later and pending additions (1,000 each) retained exact rights, D-02,
  deadline, results and continuations. Refreshed costs varied up to
  65,657. At the deadline the old cursor failed; refresh included all
  four grants, 94 proofs, links unavailable under the optional budget.
  Revocation before release refused both page and old cursor. At 16
  keys, growing private, mixed or opaque links on 1,000 total items
  kept the 60,134 core count; optional assembly differed by one.
- Combined mixed-time location control (four logged calls, fixture
  postings, **not** writer qualification): 1,536 → 1,537 private items
  reproduced the inherited location loss. Authorized-ID seeks held at
  163 optional steps per phase with equal full output and zero location
  scans. No change to the installed reader.
- **New failure, 16 skew requests.** At fixed 20/16, add caller and
  target membership heads in inactive adopted groups. Current rights,
  next deadline, epoch and directory proof stay fixed. Each rejected
  group cost 53 × two membership lanes × two phases = **212** additional
  steps here. 77 passed at 74,814; 78 returned 503 on **both** pages.
  At 1,000 even assembly refused, also after ANALYZE. This is not a
  limit on users per group; it is the number of ineffective groups
  encountered for one subject. Rejects do not count as returned rows.
- **Interruption still unproved.** Per statement take the greater of
  callbacks and prepare plus VM, including rollback once. At 78 that
  measured 75,019, at 1,000 75,012 cold / 75,016 refreshed. Earlier
  diagnostic stop with 256 headroom measured 74,761 / 74,750 cold,
  not a safe margin proof. Do not mask hidden work with an earlier cutoff.
- **Measured ≠ reserved.** The 69,304 reload stress includes 46 setup
  callbacks, 4,963 cold load and 5,381 nested reprepare callbacks;
  optional 10,663 + 687 is separate. This forces ANALYZE as a stressor,
  not permission for online schema maintenance. In the previous shadow
  worksheet, substituting 709 catalog rows, 465 stat keys and six instead
  of five instructions per inventory row adds 3,342 across two phases:
  **73,240 / 78,586** for 16/18 keys *before* group-query and stop
  corrections. These are sensitivities, not valid upper bounds. The
  old trial reservation fields do not certify new SQL. Still prove
  preparation, supported plans, workload-wide bounds, file fencing,
  elapsed/busy limits and cleanup. No change to 100 proofs or 75k core.

**Discriminator and decision.** [Same-layout local contrast](calendar-read-scalability-2026-12-23/lane-contrast-local.txt)
([script](calendar-read-scalability-2026-12-23/lane_contrast.py)) rebuilt
eligible adoption/directory lanes offline. With zero or 1,000 inactive
groups, both pages held at **56,352** vs 58,502 → 503 for filtering.
Same schema, not the same maintenance algorithm. Do **not** combine
precomputed lanes with group-key-only writes. Recommend testing indexed
eligibility with explicit maintenance for rare group-wide changes that
cannot fit a proven synchronous writer bound. Keep ordinary single-member
changes incremental. Decide first whether such large status/adoption
changes may require controlled maintenance instead of always completing
online. If always online is required, investigate a bounded alternative
with atomic visibility; do not admit stale authority, partial results or
a new hidden group quota. No such decision or algorithm adopted here.

**SPINE-112 operator visibility (proposed).** If controlled maintenance
is selected, [notice and acceptance requirements](../../specs/application-calendar-storage.md#spine-112-group-maintenance-notice)
distinguish immediate interactive guidance from a durable private
signal for Pulse on an actual unattended block. The 77 → 78 result
above measures read cost, not when to require maintenance.

**Reproduction.** Local commands in the linked transcripts. For target
use the [same bounded bundle procedure](#service-interpreter-http-experiment)
with `reader_api_bundle.py --gate owned OUT` and isolated
`--linked --target MODE SHA` for `owned`, `skew`, `location`, `writers`
separately. First digest ran all four; second reran writers with the
stale-publication fix. Same catalog hash and reader SQL. Synthetic
pressure seeding and oracle checks are outside query measurements.
All five target runs removed private scratch. 148 selected calendar and
preflight tests plus 48 web/recurring writer tests passed locally.

## Precomputed membership eligibility

2026-12-24 · SPINE-112 · `4cb9152` plus drafts and lab. **Prefer
precomputed eligibility to filtering group status on reads. Keep the
release hold.** The working direction for this investigation is to keep
ordinary edits incremental and refer exceptional group-wide changes
outside a proven live work envelope for controlled maintenance. Not a
ratification, group quota, scheduled operation or live permission change.

[Reader replay](calendar-read-scalability-2026-12-23/cost_eligibility.py) ·
[posting checks](calendar-read-scalability-2026-12-23/eligibility_lane.py) ·
[writer cases](calendar-read-scalability-2026-12-23/eligibility_writer.py) ·
[target transcripts](calendar-read-scalability-2026-12-23/eligibility-target.txt) ·
[local controls](calendar-read-scalability-2026-12-23/eligibility-local.txt).

### Discriminator

Same isolated [service interpreter procedure and Flask substitutions](#service-interpreter-http-experiment),
private disposable WAL, no service contact. Two target processes, linked
SQLite 3.45.1, Python 3.12.3, STAT4 off, QPSG on. Local 3.53.2 with
STAT4 is a separate control. Both use the checkout, **not** a shipping
v2 handler. Same 708-object trial layout as the [owned experiment](#managed-schema-and-writer-experiment)
by count, different guard function and manifest hash. An old writer with
only the prior function cannot update the new fixture.

Instead of raw candidates, store an active, open-ended, current membership
in exactly one subject/start lane while its group is active. Adopted groups
use the authority lane; the directory also sees the other active groups.
Include future starts. Revalidate current hits against canonical heads,
revisions, group state and adoption. Keep D-02's own caller start, target
pair checks and exact proofs even when another event sets an earlier
deadline. No per-reader cache. Never use a group-key-only writer with
these postings.

**Measured reads.** 20 visible activities, 16 grant keys, three
active grants, four people. The number below is **inactive groups for
one caller**, not members of one group. Offline paired worlds keep the
epoch fixed and include both caller and target heads. Equal exhaustive
rights, D-02 proof, transitions, labels, full first and continuation
pages (including cursors) at all four sizes for the new path.

| Inactive groups | Filtered control, no stats | Precomputed, no stats | Precomputed, refreshed |
|---:|---:|---:|---:|
| 0 | 58,490 | 56,340 | 57,510 |
| 77 | 74,814 | 56,340 | 57,510 |
| 78 | 503 / 75,019 | 56,340 | 57,510 |
| 1,000 | 503 / 75,012 | 56,340 | 57,510 |

Target core counts per page (both positions), including setup, prepare,
assembly and release/cleanup as in the owned trial. **78 was a read
failure, not a writer cutoff.** Without stats: 38,425 + 17,915;
with 81 stat1 rows: 39,159 + 18,351. The first forced ANALYZE between
phases triggered reprepare and cost 62,159 (38,425 + 23,734); subsequent
refreshes did not force that reload. Not authorization for online DDL.
Local STAT4 control without ANALYZE: 56,352. The target's 39 new-path
requests gave 34 successes and five required access refusals. Fixed
pairs used 86 proofs; peaks across the new cases were 90 proofs and
10,443 + 720 optional steps. No increase to 100 proofs, 75k core or
12,500 optional per phase. These are measurements, not reservations.

Actual status deactivation between assembly and release denied the
response. Old cursors were refused both after removal and after reversal.
Fresh reads had the changed rights and then the original rights with
an advanced epoch. Both runs refused the old cursor at the deadline;
refresh saw the expected four grants. No new proof on denial. This does
not discharge the general interruption, mixed shape or worst-case
statistics proof; the old filtered control still overshot on cleanup.

### What must be charged before a write

The [writer trial](calendar-read-scalability-2026-12-23/eligibility_writer.py)
uses real `subject_group.upsert`, the test harness's local provisioning
**v1** plan/apply and a test-only hook on the owned trial's persistent
barriers. One existing group per trial. Hold the write transaction
(`BEGIN IMMEDIATE`); re-read status/adoption and the prior projection,
reserve the old active roster only on a lane change, add direct IDs
separately, deduplicate, verify prior rows, then replace only changed
postings and verify before commit. Capture the old roster **and** direct
edits: a create isn't in the old roster and a revoke isn't active in
the final one. New status/adoption, membership, epoch and index must
publish together. The projection is derived; do not rewrite the roster.

**Structural bound for the added posting work only.** In
[Reservation](calendar-read-scalability-2026-12-23/eligibility_lane.py),
one credit is a submitted SQL statement or a roster row visited.
For the tested clean, one-group transitions, let D be the number of
direct edits (0 or 1), N the old active heads including future starts,
and L the number of nonempty old/new lanes (1 for off/on, 2 for
adoption of an active group). Reserve:

- No lane change: `2 + 6D`; no roster query. Two group lookups plus
  pre/post canonical and slot checks and at most two slot DML per edit.
- Lane change: `4 + 6D + (5 + L)N`. Add one prefix query and its
  overflow witness. Each old head costs one row, four keyed checks
  and at most L single-row writes. Overlapping direct keys can be
  charged twice but are processed once. Check slot multiplicity with
  LIMIT 2; no grant deletion via a colliding membership identifier.
- Given test allowance B, first reserve the fixed/direct terms, then
  seek only the active prefix on `(group_id,status,subject_id)` with
  `LIMIT floor((B - 4 - 6D)/(5 + L)) + 1`. Refuse before mutation on
  insufficient room or a witness. Never count the whole roster first.
  This is a work bound for these extra calls and this roster prefix,
  **not** a VM, I/O, memory or elapsed-time proof. Keyed plan details
  are in the transcript. Existing finalization, checks, triggers, audit,
  receipts and commit are outside this formula, not outside measurement.

**Measured target writer callbacks**, progress interval one on a warm
connection including invoked command and commit/rollback. Adoption
sets the existing owner's role and moves both present and pending
heads from directory to authority. Off/on are before adoption. The
large status trials deliberately use ample synthetic credits to
measure work, not permission to do this online.

| Active heads | Off | On | Adopt | One role edit after adoption |
|---:|---:|---:|---:|---:|
| 1 | 1,742 | 1,712 | 2,381 | — |
| 10 | 4,631 | 4,574 | 6,188 | 2,126 |
| 77 | 26,138 | 25,880 | 34,529 | 3,868 |
| 78 | 26,459 | 26,198 | 34,952 | 3,894 |
| 100 | 33,521 | 33,194 | 44,258 | 4,466 |
| 1,000 | 322,421 | 319,394 | existing planner refused | not admitted |

At 10 active plus 1,000 ended, the four counts were unchanged.
Adopting with a simultaneous create or revoke made 21 or 19 slot
changes at 10 active, replay made none. Individual create/revoke after
adoption wrote one slot, role edit none, each checked one key with
zero extra roster visits. That does **not** make end-to-end provisioning
constant: the [existing planner](../../src/spine/web/provisioning.py)
inspects up to 101 active heads per changed group and rechecks on apply.
A create at 100 succeeded; the next revoke at 101 got
`capacity_exceeded`. A separate synthetic end under the same guards at
1,000 active + 1,000 ended took 1,412 callbacks, one changed posting;
this is **not** an alternate public path. Similarly, public provisioning
refused an inactive group: a lower-level synthetic end of a non-owner
while inactive did not restore their grant, directory path or deadline
upon reactivation. No eligibility rule overrides current admission.

**Failure and notice checks.** Each off/adopt boundary pair fit at
its structural reservation and refused at one credit less with zero
changes. With an illustrative B of 64, the 1,000-head case refused
after at most 11 roster rows (210 callbacks). A 10-head off plan fit;
after one member joined, both apply attempts and replanning refused.
Interactive [notice](../../specs/application-calendar-storage.md#spine-112-group-maintenance-notice)
simulation: “The group is still active. Nothing changed. Ask the operator
to schedule a maintenance review.” The lab logs the example only.
No notification storage, Pulse delivery, unattended or unknown-outcome
handling was implemented. A display-only update needed no roster query.
A mismatched intent, missing reservation, old writer, missing prior
posting, injected post-adoption fault and interrupt after three slot
mutations all failed closed. A second WAL connection observed the prior
state through rollback and held it over a successful commit until its
snapshot ended. Independent [reconstruction](calendar-read-scalability-2026-12-23/reader_maintenance.py)
checked both membership lanes and grant rows, with separate group,
calendar and FK checks, outside request and write measurements.

**Recommendation and remaining proof.** Keep this split, not a read-time
filter. The trial supplies known, single-group intents. A real gate
must derive them inside the authorized writer after replay/conflict
checks, covering every affected group, direct edit and retry. A plan
does not authorize apply. Under the writer lock reserve the whole
command, including refusal/rollback, before mutation; bound the
preflight itself. Only a known group-wide excess warrants a maintenance
refusal, never an unknown commit, ordinary read, existing permission or
provisioning refusal. No deferred partial publication.

**Smallest next action:** establish the writer resource envelope and
qualify the simplest single-group status flip end to end. Price the
bounded prefix and slot programs with a pinned plan, including cold
setup, preparation, indexed work, FK/trigger/receipt paths and cleanup;
also bound bytes, contention and lock time. No separate live local writer
VM budget is established; neither the Calendar read limit nor the
[web request ceiling](../../contracts/trusted-web-budgets.v1.json)
provides one. Do not fit a threshold from the callback slopes. Before
claiming immediate edits generally, resolve the existing provisioning
100 → 101 asymmetry and test successor provisioning, owner changes and
bundles. Still open: complete writer and file custody, drift/recovery,
final manifest and request reservations, prior optional-location issue,
and the operational maintenance/notice workflow. No release clearance.

**Reproduce.** From the repository root with L set to the adjacent lab,
OUT a new file in a private scratch directory and SHA its reported digest:

```sh
PYTHONPATH="src:.:tests:$L" .venv/bin/python -B "$L/reader_api_bundle.py" --gate eligibility "$OUT"
.venv/bin/python -I -B "$L/reader_api_isolated.py" --linked --local eligibility "$SHA" < "$OUT"
.venv/bin/python -I -B "$L/reader_api_isolated.py" --linked --local incremental "$SHA" < "$OUT"
```

For authorized target reproduction only, follow the isolated procedure
linked above with `--target` instead of `--local`. Both runs on each
build removed private scratch. Prior `cost_gate.run("writers")` controls
and 213 focused local calendar, preflight, web, reconciliation and
ownership tests passed; not full-system qualification.

## Provisioning boundary and automatic work decision

2026-12-24 · SPINE-112 · `4cb9152` plus drafts and lab. **Keep the hold.**
The earlier [read failure](#precomputed-membership-eligibility) counted
inactive groups for one caller at fixed rights, not members per group.
Its successful indexed replay stands. Neither that count, the 100 read
proofs, nor the 75,000 core read steps sets a local writer threshold.

[Command and cost cases](calendar-read-scalability-2026-12-23/cost_boundary.py) ·
[injected guards](calendar-read-scalability-2026-12-23/roster_guard.py) ·
[isolated target and local transcripts](calendar-read-scalability-2026-12-23/boundary-evidence.txt).

### What the current planner allows

The [provisioning contract](../../specs/trusted-multi-operator-web-api.md)
requires bounded final-set validation, unique active subjects and one
owner after the whole batch. The [budget catalog](../../contracts/trusted-web-budgets.v1.json)
and [bootstrap rules](../../specs/local-ownership-bootstrap.md) bound
operations, references and selected-account work, not group size as a
product promise. [Current plan/apply](../../src/spine/web/provisioning.py)
loads up to 101 active heads per touched group, rejects more than 100
**before** edits, simulates changes and checks final owners but not
final size. Future starts count as active heads, not current rights.
Apply checks the actor and receipt, then replans under the write lock.

- Stock v1–v4 each accepted 100 → 101 then refused even a non-owner
  revoke or role edit with `capacity_exceeded`. A v1 batch reached 199
  (99 new subjects plus the shared group = 100 references). This is
  a provisioning trap, not evidence that any real group is oversized.
- Separately, on an already configured realm, a first adoption by setting
  the same role passed planning but rolled back with `domain_conflict`
  on v3/v4. [Change prediction](../../src/spine/web/ownership_provisioning.py)
  sees no role delta; apply also inserts the adoption and advances the
  revision. Changing role worked. Count adoption itself once in both
  paths; a capacity guard does not fix that disagreement.

**Smallest prevention tested.** In the lab only, check each touched
group's projected active size on an otherwise applicable plan; refuse a
final set beyond the planner's existing validation capacity. Keep the
preimage check, all conflicts, and repeat inside locked apply. This
belongs in the existing final-owner loop, not an intermediate row
trigger or an order-sensitive client check. The harness reconstructs
the net count as an observer. A stale pre-guard proposal failed; exact
committed receipts still replayed and changed facts under the same ID
failed. 99 → 100, a same-group swap at 100 in either order, atomic
owner handoff, reduction and mixed net growth to 100 succeeded.
Growth beyond 100, including a compensating revoke in another group,
failed. Last/second owner, duplicate, ended, stale revision, epoch,
missing v4 authority, wrong actor and altered hash checks remained.
This would intentionally refuse previously accepted *new* growth.
It is not a permanent quota or a ratified behavior change.

**Existing excess.** No ordinary reduction was possible above 100. In
a separate, opt-in simulation on an active already adopted group,
verify exact active non-owner revokes, then read the surviving active
prefix excluding just those IDs. Refuse duplicate subjects (including
across the split), stale heads, unadopted groups, mixed operations or
more than 100 survivors. Preserve the final owner check. This costs up
to 101 survivors plus R excluded unique IDs visited, plus point checks;
not the ordinary 101-row work bound. With one group and no other work
`1 + 2R ≤ 100` references gives R ≤ 49. 101 → 100 passed post-slot fault
rollback, retry, receipt replay and subsequent ordinary reduction.
102 → 100 and 149 → 100 worked; 150 could not reach 100, and even on a
100-head group 50 distinct revokes exceeded references. No partial
repair or new public path. These trials do not authorize any removal.

**Recommendation, not policy:** use the narrow prevention guard and
an explicit, quiescent review of any excess found at cutover. Never
pick whom to revoke, trim to fit or leave an urgent revoke waiting for
a calendar retry. A controlled repair would need named changes, complete
invariant/receipt checks and a verified rebuild. If larger live groups
must remain fully manageable, choose a separately specified indexed
uniqueness/owner proof and bounded delta validation instead of widening
the scan, allowing unrestricted growth or shipping the limited repair
branch. No live roster inventory here.

### Automatic decision in the lab

Use one allowance **per command**, never a fresh allowance per group.
Sum the [posting reservations](#what-must-be-charged-before-a-write)
over distinct groups. D now counts every direct target in that group.
Protect `2 + 6D` for each first. For a lane change add two fixed units
and `(5 + L)N` using only the remaining headroom plus one overflow row;
charge overlap conservatively and publish a key at most once. Reserve
on preview, discard it, then derive again inside apply after authority,
receipt and plan checks, before any mutation. An invalid command or
insufficient direct-work capacity is not maintenance. Only a **known
group-wide** excess triggers the simulated refusal, never an alert from
a read/preview or an assertion of no change on an unknown commit.

- v4 membership-only first adoption with a role edit (10 heads) needed
  80 trial credits; simultaneous adoptions of 2 and 5 heads needed
  24 + 45 = 69. Each group in that pair separately fit 64; together
  they did not. Both commands refused at one less than their sums on
  preview and repeated apply, committed at exact fit, replayed with
  zero posting credit and admitted a subsequent direct edit at 8.
- Group status: a synthetic preview at 10 fit 64. One future join then
  made two apply attempts refuse with no change. Example for the
  [authorized caller](../../specs/application-calendar-storage.md#spine-112-group-maintenance-notice):
  “Nothing changed; the group is still active. Ask the operator for a
  maintenance review.” Simulated only. Actual status apply used
  `subject_group.upsert` with the gate injected after replay. No new
  plan API, maintenance operation, notification or Pulse integration.

**Measured on the matching Cortext1 interpreter** (private synthetic WAL,
Python 3.12.3, SQLite 3.45.1, no STAT4; same 708-object trial). The
four columns are SQLite progress callbacks, not timings. Each case
opens a fresh connection from the checkout, checks the catalog and
attaches the guard (36,726 callbacks), previews, then rechecks under
the writer lock. Preview and apply share that handle; no cold apply claim.
Replay cost 214. A separate failure injected after slot edits rolled back.
Independent state and posting checks use another connection outside
the meter. Neither a cold OS cache nor a bound on prepare or close.

| Active heads | Full preview | Apply through commit | Apply through rollback | Refused preview / apply |
|---:|---:|---:|---:|---:|
| 10 | 1,586 | 4,548 | 4,394 | 198 / 214 |
| 100 | 13,826 | 32,718 | 32,564 | 204 / 220 |
| 1,000 | 136,226 | 314,418 | 314,264 | 204 / 220 |

Successful deactivation and post-write fault tests reserved exactly
`4 + 6N` credits; refusal allowances were 63 at 10 and 64 at 100 and 1,000.
These were prebuilt group fixtures, **not** planner authority to create
oversized groups. No changed ledger on known failure. Full local control
on SQLite 3.53.2 with STAT4 agreed on behavior; counts differed.

The formula bounds the added membership posting statements and old
prefix visits on these clean fixtures, **not** planner SQL, applied
VM steps, bytes, writer occupancy or storage I/O. It does not cover
mixed operator/grant bundles, new groups, every failure mode or every
writer. No production allowance follows from those samples. A busy
timeout limits lock acquisition, not work after acquisition; the web
100,000-step request envelope is not a trusted-local writer budget.

### Remaining gates in order

Historical ordering for this experiment. Caleb subsequently selected
prevention plus explicit offline review; see [current decisions](#ratification-readiness).

1. **Smallest product decision:** treat 100 as today's validation
   capacity, prevent growth past it in this planner and explicitly
   review existing excess, or require larger groups online now. Prefer
   prevention plus review. Preserve role, revocation and ownership checks;
   align unchanged-role adoption change prediction with apply.
2. **Before an automatic live decision:** specify a local write envelope
   (maximum work, bytes and lock occupancy, including refusal and rollback).
   Deduct conservative costs for setup and reprepare, admission, validation
   and locked replan, prefix and point programs, FK/trigger/audit/receipt
   work, commit and worst-case unwind. Only use the remainder for fan-out;
   require all dimensions to fit or refuse safely. Then qualify writer
   coverage, notice and recovery, cross-process exclusion, adoption and
   the ownership cutover. No cutoff inferred from the VM slope.
3. **Before ratification:** with final manifest and plan shapes close the
   [integrated read proof](../../specs/application-calendar-storage.md#72-remaining-proof-gate),
   including interruption/cleanup, D-02, mixed items, summaries, expiry,
   private location and paging. The previous indexed privacy replay is
   useful evidence, not a general bound.
4. Only then finalize successor contracts and implement, migrate and
   qualify a real v2 route against the [full release matrix](../../specs/application-calendar-scalability.md#8-contract-transition-and-release-evidence).
   No 0.17.0 clearance.

**Reproduce:** use the [preceding recipe](#precomputed-membership-eligibility)
with `--gate boundary`. Run the same digest with `--linked --local boundary`
and `--linked --local threshold`. The two isolated target runs
used `--target` instead of `--local`. Both builds removed their scratch.
64 focused local tests plus 80 subtests passed (calendar budgets, preflight,
ownership bootstrap, timezone provisioning and trusted web runtime).

## Ratification readiness

**SPINE-112 · 2026-12-25 · design candidate 1: ready for human review
and ratification, not ratified.** Hold 0.17.0 and Kinflow calendar
adoption. No change to v1, independent reads, deployed permissions or
budgets. This is the current disposition. Earlier recommendations,
including “do not ratify”, describe the particular trials below; they
are not parallel gates. Keep their counterexamples as regression cases.

**Decision requested.** Approve the [range design](../../specs/application-calendar-scalability.md),
[physical design](../../specs/application-calendar-storage.md),
[mandatory ownership and one-time cutover](../../specs/mandatory-item-ownership.md)
and [managed schema amendment](../../specs/STORAGE_ATOMICITY_SPEC.md#managed-operational-schema-spine-112-draft-successor-only)
as one first-release design under [resource governance](../../specs/architecture.md#resource-governance).
The benefit is complete household browsing without work proportional to
irrelevant history. The cost is synchronous index upkeep, controlled
exceptional group changes and conservative refusals for some larger
requests that might have fit. Do **not** approve lab partition sizes,
a live writer budget, an automatic maintenance threshold, a migration
or any release here.

| Design check | Disposition and evidence |
|---|---|
| Selection, ownership, context | Bounded owner partitions and one combined-direction seek per root/owner, exact grant exceptions. Only events/tasks are roots; no additional graph traversal. [Mixed shapes and container summaries](#parallel-cost-gates), [controlled mapping](../../specs/mandatory-item-ownership.md#3-one-time-migration) and [persistent fence](#persistent-writer-trial). No online first-ownership or transfer. Existing private history requires an approved mapping, not inference. |
| Rights and deadlines | Index eligible **source facts**, never permission answers. Revalidate exact contributors in both snapshots. The [group-only reader](#precomputed-membership-eligibility), raw cutoffs, aggregate-only D-02 and two-range pricing are rejected controls. Preserve time transitions, directory facts and independent expiry checks. [Earlier pressure pairs](#parallel-cost-gates) isolate the failure modes; [new boundary](#design-closure-trial) uses the selected split. |
| Disclosure, paging and capacity | One assembly, fresh release, one private handle under [generation exclusion](#generation-integrity-trial); continuations compare the full authorized result. [Household](#household-acceptance-trial), [80 roots, proof overflow and revocation](#combined-direction-household-trial) and [short windows](#design-closure-trial) support feasibility. **Only Calendar v2** gets 100 proofs per transaction, no borrowing; 100 distinct resources across both, 75k core and 25k optional unchanged. No right or field dropped to fit. |
| Writes, interruption and recovery | [Operation rule](#online-or-maintenance), [writer trial](#writer-safety-and-recovery-trial) and [new bounds](#design-closure-trial). Keep direct edits, valid swaps and owner handoffs synchronous. Group activation/deactivation, first adoption and bulk/mixed changes require controlled maintenance. Use the private [notice](../../specs/application-calendar-storage.md#spine-112-group-maintenance-notice) on actual blockage; never infer rollback from timeout. |
| Provisioning | Preserve the [2026-12-24 decision](#provisioning-boundary-and-automatic-work-decision): validate **net final** heads per affected group including pending starts at plan and locked apply against 100. Not a read limit, group quota or maintenance threshold. Review old excess separately offline with explicit authority, never auto-repair. |

**After approval:** version successor agreements, proofs, ownership
inputs, errors and fixtures **before** runtime work. Before activation
qualify the [actual package](../../specs/application-calendar-scalability.md#gates-before-activation):
real resolver, locks and all writers, supported statement families under
ordinary and stale/refreshed statistics, cold and cancellation margins,
full page/role/time/denial matrix, migration rehearsal, backup/restore,
crash, disk, rollback and notice delivery. Require exact release inventory,
file custody and rejection of unsupported generations. Any unbounded
path, hidden-only difference or failed success check blocks activation.
No successor endpoint, production resource setting or proof of arbitrary
engine behaviour is claimed.

### Design closure trial

**2026-12-25 · combined disposable inventory, not a deployed reader.**
[Writer](calendar-read-scalability-2026-12-23/cost_design.py) ·
[Reader](calendar-read-scalability-2026-12-23/cost_design_read.py) ·
[Target and local transcripts](calendar-read-scalability-2026-12-23/design-evidence.txt).
Same 709-object trial plus ordinary refreshed stat1 on the linked target
(Python 3.12.3, SQLite 3.45.1, QPSG, no STAT4). Private synthetic WALs,
in-process HTTP with substituted v2 paths and injected writer checks;
local plain-layout run is a control. No service request or real data.

**Reads.** At ten years (2,400 older records), two tournament worlds
at fixed disclosure: one versus four pending starts, with private and
opaque links on the latter. For each, the selected adult completed month
limits 10/50/100, week 10 and day 1 (12 pages); second adult and player
completed month 10 (four and one). Compare complete monthly entries,
rights and D-02 to the fixture oracle; short-window IDs and sections to
the matching monthly slice. No hidden entries. A further five pages at
limit 24 returned the dense 98 entries from 80 items with all context.
39 successes; peak core 34,030 for tournament and 42,330 dense. Reuse
the earlier normal-month/history and negative controls; not a Cartesian
retest of every build, limit, history, subject and date combination.

**Privacy discriminator.** Use the [distributed starts](#distributed-starts-and-the-cost-of-a-proof)
fixture and full three-key point program. Trial allocation **within**
75,000: 11,000 for cold/prepare and callback excess, 34,000/19,000
for remaining assembly/release VM, 5,000 per phase for directory point
VM and 1,000 for unwind. This is an existence check for these shapes,
not five new limits. Enforce the point quote before its first seek
and a cumulative 74,000 work stop. Check the other subdivisions against
the completed trace; these retrospective assertions are **not** runtime
enforcement. No reprepare observed. Diagnostic comparator omits only
the tight point cut, retains the cumulative stop and supplies a valid
same-generation continuation even for the refusal control.

With 28 proofs already charged, the [program bound](../../specs/application-calendar-storage.md#72-remaining-proof-gate)
reserves for every pair and 74 possible current fetches including the
stopping witness, **not** the actual hit count. Both pages agreed across
each pair of worlds (no extra starts / one per added target per group).
Comparator and guarded runs together: 24 successes, 16 expected capacity
refusals before point execution.

| Non-self labels × groups | Quote per phase | Guarded decision, both worlds | Comparator core, both phases |
|---|---:|---|---:|
| 8 × 18 | 4,730 | serve | 63,249 / 63,533 |
| 9 × 18 | 5,090 | refuse | 63,739 / 64,167 |
| 10 or 11 × 18 | 5,450 or 5,810 | refuse | see transcript |
| 19 × 18 | 8,690 | refuse | 68,639 / 70,517 |

The previous **75,137 vs 74,711** was a bad *certificate*, not measured
execution. Here both 19-label diagnostics fit, but the conservative
profile admits neither. This costs potential larger-network availability;
it avoids selecting a threshold from private volume. No new label cap.
No proof or cursor rule changes to make the experiment pass.

**Margins and limits.** Peak non-pair VM 32,599 / 17,608 leaves
1,401 / 1,392 in the trial. Peak cold/prepare excess 8,014 leaves 2,986;
the earlier [synthetic 466-key cold stress](#setup-and-failure-paths)
added 1,920 over one real load. That is a sensitivity comparison, **not**
a worst-case sum. The protected tail exceeds the earlier interrupted
trace overrun of six; it cannot cover an in-step schema reload. Exclude
that path with generation custody and pinned programs. Manual statistics,
out-of-fence DDL and hostile file replacement are not supported states.
Requalification must reject a program that can walk undisclosed rows,
not choose a cheaper response for a particular file. Keep elapsed,
busy, bytes, optional, proof and cleanup guards independent. Program,
bound and adverse tests are design evidence, not a universal proof of
compiler cost or a future package's ability to interrupt every path.

**Writers.** Actual v4 membership swap, owner handoff, no-op, revoke and
add each refused a synthetic receipt allowance one byte below the
computed reservation, then committed once and replayed the same result
without a second write. Swap: **1,710 / 1,767 bytes** stored/reserved,
**758 / 815** response/reserved. Use the actual validated canonical
encoder and repeated fields, not the smaller planner payload. The
escaped 32-entry vector is a sizing stress, not a valid online batch.
The width and propagation checks complement the [existing active roster,
page-full and recovery checks](#writer-safety-and-recovery-trial):

- Source-rule walk: one indexed miss plus eight across two prefixes;
  nine visits stop an eight-credit walk against 1,000 matches. Raw
  eligible operator prefix 32 vs witness 33 with 1,000 ineligible rows.
  These are real-table-shape statement experiments, not integrated checks
  of every helper. Eight real relation propagations committed, a ninth
  rolled back on injected failure; title edit touched one item, no edges.
- Real competing lock with virtual clock: wait pool 5 exhausted, elapsed
  room 3 exhausted, success after 4; reserve 3 for unwind in all cases.
  These are injected units, not timing guarantees. Simulated one-byte
  storage shortage at locked recheck left no WAL write. On acceptance a
  pinned snapshot blocked checkpoint of 17 frames (70,072 bytes);
  checkpoint drained after release. Never count that space as available.
  Real interrupt at seal, disarmed for rollback, left peer and writer
  unchanged and allowed fresh writer entry. Neither the 256 KiB test
  reserve nor measured writes set a live allowance. No OS disk guarantee.

**Repeat.** Follow the [writer trial](#writer-safety-and-recovery-trial)
bundle instructions with builder gate `design`. Use the same ZIP and
digest for isolated modes `design` and `design-read`, separately.
In SPREAD: additional targets, world, continuation flag, point cut
(None = comparator), served, then (pairs, charged proofs, quote) per
attempted phase and (cold/prepare excess, other assembly, other release,
point assembly, point release, total). FAMILY peaks are component maxima,
not numbers to add. The last COMPLETE counter covers SPREAD only.
Both targets removed scratch. The unchanged-code regression selection
(calendar, preflight, trusted web, provisioning, people, transactions,
ownership and propagation) passed 275 tests and 830 subtests.

### Writer safety and recovery trial

**2026-12-25 · SPINE-112 · intermediate trial.** See the
[follow-up](#design-closure-trial) for the later disposition.
[Lab](calendar-read-scalability-2026-12-23/cost_safety.py) ·
[transcripts](calendar-read-scalability-2026-12-23/writer-safety-evidence.txt) ·
[writer protocol](../../specs/application-calendar-storage.md#writer-safety-and-recovery).
Disposable WAL only. Actual provisioning v4 plan/apply, event commands,
standalone link helper and group upsert with injected operation routing,
reference guards, triggers and finalizer. No deployed writer or alert.
The same 709-object trial inventory as the [cost checks](#parallel-cost-gates),
plus permitted statistics. The isolated target used Python 3.12.3 /
SQLite 3.45.1 without STAT4. Local STAT4 is a plain-layout proxy.

**Ordinary edit.** One owner, 98 other current members and one pending
start. A swap at 100 succeeded; net growth to 101 failed. Here are
SQLite progress callbacks at interval one, from fresh connection setup
through close. Each pair compares 0 / 1,000 additional ended rows.

| Target membership statistics | Plan | Locked apply |
|---|---:|---:|
| Stale | 73,966 / 73,966 | 76,125 / 76,125 |
| Refreshed | 73,968 / 73,968 | 76,127 / 76,127 |

The equality is specific to these cases, not a time guarantee. The
75,000-step calendar **read** ceiling does not govern writes. No writer
budget selected. The swap used one indexed active width prefix and
one narrow roster fetch, five point probes at plan and seven
point probes including the receipt miss at apply. One fewer byte than
the tested logical charge stopped both paths. An 8,192-byte key
elsewhere in that roster stopped both before fetching the roster body
at a synthetic 4,096-byte cut. Mixed requests cannot refill the pool
per group. No authority decision is cached. Owner handoff, direct revoke,
stale plan and reused identity with different inputs behaved as expected.
Attempted deactivation, unchanged-role first adoption, bulk and mixed edits
were refused online. Two retained roles across groups needed only
audit/receipt work after validation, not a membership change.

**Counterexample: an apply-sized replay allowance is insufficient.**
For the same swap the guarded payload was 1,585 bytes at planning,
1,642 on apply, but 1,710 on authorized replay. Treat the response as
lost after commit: both 1,642 and 1,709 refused receipt lookup;
1,710 returned the original replay without a second change or roster
read. Count text octets, eight per integer and zero for null here; this
is a selected reference/roster witness, not total encoding, storage
or memory. Reserve a receipt path capable of resolving every accepted
write, not a percentage uplift inferred from this sample. Preserve
unknown status when resolution fails. The simulated loss is outside
SQLite, not a crash during commit.

**Failure and visibility.** Holding a competing write lock prevented
entry. Interrupted before DML, during publication and at seal, no
partial commit; the latter two spilled 82,432 and 107,152 WAL bytes
respectively with zero commit markers. A separate page ceiling induced
real `SQLITE_FULL` at seal after the receipt and eligibility update;
the peer confirmed rollback. Exact retry applied once, then replayed.
Not an OS disk-full test. Event version and receipt rollback, existing
reader snapshot across commit, reschedule to an interval, both link
directions rolling back together, and four unregistered writes refused
by missing participation function were checked separately.

**Recovery.** In two separate corruptions, deleting the expected
posting alongside an invalid grant operation set or a head/history
mismatch fooled the posting comparison. Canonical checks caught both.
With good canonical facts, remove one item and its cover, one neighbor
direction and a membership posting, add an orphan and corrupt group
state. Readiness alone still looked clean. Simulate withdrawal before
rebuilding. Abort after item reconstruction and again after verification:
neither restored admission. One transaction regenerated 12 item rows,
12 cover rows, four directions and 156 eligibility postings, with no
pin rows in this fixture. Independent checks and fresh attachment passed;
the old handle failed. No inference about authorization of valid-shaped
forgeries, nonempty pin restoration or all canonical histories.

**Repeat.** From the root with the lab directory as `L`, include
`src:.:tests:$L` on PYTHONPATH for the bundle builder. Use
`reader_api_bundle.py --gate safety <new-private-file.zip>` then
`python -I -B -u "$L/reader_api_isolated.py" --linked --local safety <sha256>`
with that ZIP on stdin. The authorized isolated target replay used
`-I -S -B -u` and `--target` instead of `--local`. Both removed scratch.
The tests deliberately retain the earlier COMMAND column layout:
`rosterBytes` describes the superseded wide SELECT and status prefix;
see LOGICAL for the new guard. Command timing includes instrumentation
but excludes fixture setup, oracle and post-close checks.

### Combined direction household trial

**2026-12-25 · SPINE-112 · met the 80-item engineering target.**
[Probe](calendar-read-scalability-2026-12-23/cost_prefix.py) ·
[selected output](calendar-read-scalability-2026-12-23/prefix-evidence.txt) ·
[previous control](#household-density-comparison). Same ten-year
fixture, February request, six weekly series, 74 singles, three sections,
three non-self labels, overlapping grants on one event and 2,400 older
records. The real v1 Flask admission, pager and codec drive experimental
selection, permissions, projections and release. Synthetic private WAL
only, no deployed endpoint or new schema.

**Change the lookup, not the visibility test.** Both sides are already
contiguous under the complete authorized key `(root, opposite owner
kind, opposite owner ID)`. Read the side rather than probing separately
for it. Keep both directed postings, exact ordered pairs for G, canonical
relation, owner revision, role, field and independent release checks.
Do not scan a root and then filter by owner. For 80 × 4 owner keys and
one grant-only item, 640 + 160 becomes 320 + 160 driver tuples. No
discarded permission or refunded private miss. The index is unchanged.

**Linked target:** isolated Python 3.12.3 / SQLite 3.45.1, QPSG, no
STAT4, 709-object candidate plus stat1 after ANALYZE. For each of the
four worlds (one/four pending target memberships at the same deadline ×
without/with 48 private and 48 opaque edges), all five requests at limit
24 returned **98 entries with all three links**, including authorized
project/collection summaries. Page facts, splits, rights, D-02 evidence
and deadline agreed. Measurements below are per request, including
continuations. Core includes observed setup, preparation and cleanup.

| Authorized links in fixture | Proofs assembly / release | Distinct resources | Core measured | Optional assembly / release measured | Prior + link reservation | Result |
|---:|---:|---:|---:|---:|---:|---|
| 3 | 98 / 98 | 88 | 42,306–42,330 | 8,303 / 3,061 | 2,914 + 7,077 = 9,991 | Complete |
| 44 | 98 / 98 | 88 | 42,306–42,330 | 10,681 / 4,700 | 2,914 + 9,538 = 12,452 | Complete |
| 45 | 96 / 96 | 86 | 42,258–42,282 | 8,783 / 2,914 | 2,914 + 9,598 = 12,512 | Links unavailable |

Last two rows compare the two opposite pressure worlds, including one
actual grant-pair hit and many inbound links on one root. At 45, the
extra hit and verification work crosses the 12,500 reservation boundary
after matching, before verification. Both worlds retained all entries,
people and location, with generic `context_unavailable`, no link map
contents, and no two extra owner proofs. This is **not** a measured
execution overrun, a supported maximum degree or a reason to raise limits.

**Plan and accounting.** The previous 80-root control stopped at
2,914 + 11,193 **before** its first link seek. With combined directions
the initial reservation is 4,681 for owner and 1,888 for pairs (one
extra result each), then 36 for four matches, 190 for three verifications
and 282 for two summaries. Actual measured link work: 5,389. Retained
the trial's 48 per owner batch including 32 for preparation, 14 per
key and nine per hit. Owner prepare observed at most nine. Checked
EXPLAIN for 1, 20 and 100 drivers with LIMIT 1 and 1,001: primary-key
seek and end fence on the same three terms, no rejected-row loop.
Checked statement debits against the greater of callbacks and observed
prepare + VM steps, no reprepare or full scan on those link statements.
This is not a bound for untested compilers, plans or prior sections.

**Earlier failure replay on target.** At 67 items both plans returned
identical pages with complete links; optional assembly fell from 11,161
to 7,048. At 68 in the pressure world the old plan again withheld links;
the new one returned all three (7,143 measured optional assembly,
2,517 + 6,117 reserved). This does not explain the earlier isolated
`admission_unavailable` failure in the long combined process.

**Permission controls.** All three pre-transition cursors expired at
the precise membership start. After one or two new current directory
memberships, fresh first and continuation pages passed at 99/99 and
100/100, with D-02 and authority checked against canonical truth.
Three starts made assembly attempt 101: `capacity_exceeded`. A separate
**injected** two-row release debit at 99/99 produced 99/101 and the
same refusal despite totaling 200. This is a meter fault test, not
permission to proceed on changed authority. A real separate writer in
the disposable file revoked both grants between snapshots; release and
the prior cursor both returned `access_changed`. Denials emitted no
page and retained no new proof. A preliminary local run reused one
pager across different files with the same public family but different
private proofs: correctly refused. Isolate proof stores by synthetic
ledger, never reset them inside a scenario. Do not mask actual changes.

**Repeat** with [the isolation recipe](#repeat-the-readiness-trials),
bundle gate `prefix`, one process per mode: `prefix` (20 requests),
`prefix-edge` (20), `prefix-proof` (12), `prefix-revoke` (3) and
`prefix-compare` (16). All 71 requests per build met expectations,
including the intended denials. Use the authorized linked interpreter only for
target replays. The local STAT4 proxy runs without refresh. Recorded
digests distinguish lab snapshots: the second isolated private pager
state per file; the third added the old/new comparator and exact
per-page assertions for directed memberships, edge and endpoint unions.
The SQL and permission checks are common. The final proxy reran both
80-item series with those page assertions. Assertions on the target's
first two series covered the assembled unions and page equivalence
across pressure variants; do not credit them with later assertions.

**Remaining risk.** Only two proof slots remain per phase at this
density. Additional authorized facts can exhaust them even with SQL
room; 80 is not an entitlement. Retain the full §7.2 controls, including
fixed pre-spend headroom for prior sections and release, stale plans,
interruption and independent writer safety. These lab measurements do
not certify that admission or the whole package. No runtime, contract,
ledger or release change.

### Household density comparison

**2026-12-24 · SPINE-112 · diagnostic only.** Compare the request-wide
100-proof control with two bounded 100-proof phases, counting every
proof and reporting the sum. This changes only the stop and remaining
proof room used by lookup sentinels. Both arms recheck authority and
disclosure from scratch. SQL, clock, resource union, byte limits and
cursor rules remain request-wide. The split is **not** authorized by
the current shared contract. Deleting the stop alone is unsafe: the
lab's `101 - spent` grant and membership LIMITs could become negative.

Use the [household fixture](#household-acceptance-trial) at ten years,
six weekly series and the same two overlapping grants, three other
people and three links. Starting with the tournament peak, alternate
new household due tasks and one-offs. Compare the selected adult's
complete February, all launch sections, page size 24. Check every
page against permissions, directory evidence and transition set, every
expected item/occurrence and summary, and no new proof on denial.
Four worlds cross one vs four future pairs at the same deadline with
zero vs 48 private and 48 opaque edges. Compare page contents, splits,
proof counts and availability across worlds, never tokens across files.

**Results.** [Probe](calendar-read-scalability-2026-12-23/cost_density.py)
· [recorded output](calendar-read-scalability-2026-12-23/density-evidence.txt).
Cold in-process Flask requests, experimental v2 internals and v1 HTTP
adapter, synthetic WAL on the linked Cortext1 Python 3.12.3 / SQLite
3.45.1 build after ordinary ANALYZE. Entries include recurring dates.
Proofs and measured core steps are **per request**, not per month of
pages; both were stable across continuations within each world.

| Distinct items | Shared 100 | Diagnostic: entries / pages | Assembly + release proofs | Core steps | Linked context |
|---:|---|---:|---:|---:|---|
| 30 | Complete | 48 / 2 | 48 + 48 | 34,006 | Complete |
| 32 | Complete | 50 / 3 | 50 + 50 | 34,338 | Complete |
| 33 | Refused | 51 / 3 | 51 + 51 | 34,505 | Complete |
| 60 | Refused | 78 / 4 | 78 + 78 | 38,986–39,010 | Complete |
| 66 | Refused | 84 / 4 | 84 + 84 | 39,982–40,006 | Complete |
| 67 | Refused | 85 / 4 | 85 + 85 | 40,149–40,173 | Complete |
| 68 | Refused | 86 / 4 | 84 + 84 | 40,266–40,290 | Unavailable |
| 80 | Refused | 98 / 5 | 96 + 96 | 42,258–42,282 | Unavailable |

Shared refusals were HTTP 503 `capacity_exceeded`, no page or new
cursor proof. The first attempted overflow was 101; larger **attempted**
bulk debits in the transcript are not successful proof allocations.
At 60, split used 68 distinct resources and 10,050 / 2,399 optional
steps. At 80, 86 resources; 2,914 already charged plus 11,193 reserved
exceeded 12,500 before either neighbor query. Both linked owner
proofs disappear per phase because the section is withheld, not
because there were no relationships. All temporal entries, people
and primary location survived. None of these sizes is a product limit.

At 67 the optional estimate including prior work was 2,484 + 9,937 =
12,421. At 68 it was 2,517 + 10,069 = 12,586 **after four matches**;
the lab suppressed the section before further verification, reporting
generic `context_unavailable` without a partial map. This is a separate
planning boundary, not measured exhaustion. If dense months must include
links, improve this path and verify its estimate rather than increasing
the proof allowance again. Results matched across the four worlds at
60 and 80 and the two opposing worlds at 66–68. Target 30/32/33 used
the baseline world only. This is not a general privacy or timing proof.

**Reproduction and limits.** Use the [isolation recipe](#repeat-the-readiness-trials)
with bundle gate `density`. Run `--target density` (30/32/33/60),
`--target density-edge` (66–68), and `--target density-stretch` (80)
in separate bounded processes. We retained the first 34 completed checks
through 60 from the original combined run. That run later returned
unexpected `admission_unavailable` at 67 split; cause unconfirmed.
Do not count that run as a full pass. The partitioned bundle adds
runner diagnostics and 68, without changing request budgets. Both 67
worlds passed on replay (30 edge and 24 stretch requests including
expected refusals). Local STAT4 proxy without refresh: 100 checks
(`--local density`, includes 80) plus 30 (`--local density-edge`).
Same outcomes, not target cost evidence. The two bundle digests are
recorded separately. No inference about revocation during a request,
other shapes, exact packaged costs or the unexplained refusal.
Local regression selection: 202 tests and 504 subtests passed (calendar,
preflight, timezone provisioning, trusted web and people contracts).

**What the two stops protect.** Both bound proof-dependent work. With
`r` distinct roots, `k` caller keys (self plus groups) and `g` distinct
grant-only targets, the tested neighbor fan-out is at most `2r(k+g)`.
Before expansion, each root costs an owner proof, each key an identity
or membership and each grant-only target at least one grant. Thus
`r+k+g ≤ 100` in assembly under either rule and the product is at most
5,000 probe tuples (800 for the 80-item fixture). This does **not** bound
the work inside a probe, result bytes, or pre-proof enumeration. Deleting
the proof limit in favor of the 100-resource union would lose protection
against many grants on one item and memberships without results.

**Original recommendation (selected for the draft 2026-12-25):** test a calendar-specific
successor with 100 proofs for assembly and 100 independently for release,
no borrowing, at most 200 per request. Preserve all other counters,
including the 100-resource union. This allows more work than today;
it requires explicit alignment with [people §13.4](../../specs/people-and-responsibility.md#134-cursor-snapshot-and-resource-contract)
and its companion, not a local reset in shipping code. Retaining the
shared stop is simpler but shortening the **page** cannot rescue an
over-budget month; the whole range is proved again on every request.
Before accepting a replacement, test 99/100/101 in each phase, including
changed authority between phases, fixed-rights hidden pressure, clipped
lookups, mandatory refusal without page or new cursor and safe unwind.
Keep the [§7.2 gates](../../specs/application-calendar-storage.md#72-remaining-proof-gate)
for reader containment and writer safety. No change to roster capacity,
authorized results or the selected household acceptance target.

### Family release proposal

**SPINE-112 · 2026-12-24 · both recommendations selected by Caleb.**
The table contrasts the previous draft with the chosen direction.
[Range §8](../../specs/application-calendar-scalability.md#gates-before-activation)
and [storage §7.2](../../specs/application-calendar-storage.md#72-remaining-proof-gate)
still govern. No v2 activation; 0.17.0 and Kinflow adoption remain held.

| Decision | Previous draft | Selected first release |
|---|---|---|
| A. What to guarantee and when | Prove complete costs on one combined candidate **before** design ratification; repeat on the package. | Promise usable household browsing on one managed build. Require structural bounds and an executable safety test plan at design review; enforce operational guards and qualify the exact build **before activation**. |
| B. Which writes are online | Predict a safe allowance for group changes; route only proved excess to maintenance. | Classify by operation, not estimated size. Keep individual edits online; reserve group-wide and bulk changes for controlled maintenance even on small groups. |

A permits building after design and wire approval, at risk of rework
if qualification fails. It **does not** replace structural proof with a benchmark.
B avoids predicting roster-wide work online, at the price of operator
involvement at adoption and delayed shutdown of whole groups.

#### A household month to pass

Synthetic acceptance targets, **not** usage observations, entitlements
or admission inputs. Support one operator-managed SQLite WAL installation
on the pinned Cortext1 build with cooperating writers, not a hosted
network tier. Outside these cases apply the same admission and safety
rules, not a family-size filter. No promise that every combination of
independent maxima fits.

- In February 2027, Alex owns the four-person household group, administers
  an eight-person extended family and is a member of an 18-person hockey
  team. Each has one owner. Sam administers the household and belongs to
  the extended family; one child also belongs to the team. Test Alex,
  Sam and a team-only member against their own authorized results.
  No group role opens another person's private calendar.
- Alex sees six weekly event series (school, lessons and sport) × four
  dates, ten one-off events and ten due tasks: **44 entries, 26 roots**.
  Include a carry-in, a location, an assigned equipment task linked to
  practice, a deferred task and an unassigned task. Link a game to a
  season collection and tournament project as context only. One event
  owned outside Alex's scopes has overlapping direct and household
  grants; count both, return it once. Assignment grants no access.
  Give team-only members the games, not household tasks or private links.
  A tournament weekend adds two games and two tasks: **48 / 30**
  for the month. That tests four extra roots without changing authority.
- Add 240 disjoint readable one-offs per year (the same 20/month):
  **1,200 at five years, 2,400 at ten**, same owners and pin partitions,
  with local, UTC and civil history. Require unchanged ordered output,
  candidate/proof/neighbor counts and indexed misses versus no history
  at fixed authority. Separately exercise old still-current series,
  exceptions, follow-source tasks, lost pins and individual shares:
  these can require evaluation even off-range. No age-based exclusions.
- Illustrative peak proof bill per phase: 1 identity + 3 caller
  memberships + 30 root owners + 2 grants + 3 non-self labels (Sam and
  children) + 5 shared memberships (2+2+1) + 2 zone-directory rows +
  2 container owners = 48. Thus **88 normal / 96 peak** across both
  phases. Originally this left 12 / 4 proofs and needed 260 / 300
  assembly seeks. Under the split there are 56 / 52 proofs left **per
  phase** and 156 / 180 seeks (`roots × (4 + 2 × 1)`) before hits.
  Charge release seeks separately. Verify other support charges.
  This proves neither fit nor VM headroom. Keep the lean 40-root control;
  six roots in a pressure test were never a limit.

#### Acceptance and remaining gates

**Before design ratification.** Require the ownership
cutover, generation custody, all-writer and recovery designs, plus a
reviewed cost ledger for every permitted path. Bound drivers, indexed
visits, bind widths, misses, overflow witnesses and rollback obligations.
Show a feasible household reservation on the combined prototype and
safe refusals. Reject any known hidden-dependent admission cliff.
Reserve fixed cold setup before open, then price from public inputs and already
authorized facts only, protecting fresh release and unwind before spending.
Include rejected rows and a possible future witness per pair. No
refund for sparse private data, favorable statistics or small pages.

[Lab evidence](#parallel-cost-gates), **not the household fixture**:
the 30-root private-link pair held at 41,351 core. Distributed starts
split older plans at a diagnostic stop.
Compact reads at 19 labels **measured** 68,639 / 70,517, but partial
prices plus sampled overhead **projected** 75,137 / 74,711. Reject that
formula. Large networks need no success promise, but still require
indistinguishable safe handling. No certificate yet. The [targeted trial](#household-acceptance-trial)
uses the peak month with identical permissions and deadlines:
check the compact lookup on initial and continuation requests, varying
future-start distribution and private links independently. Require full
success including context in both worlds. A miss means redesign or
explicitly revisit the target, not quietly drop a section.

**Implementation exit.** Compare actual HTTP results to exhaustive
truth for both histories and personal/group controls, day/week/month,
limits 1/10/50/100. Require complete
reassembly including unplaced coverage, requested people, primary
location and links. Keep §8's placement, 30/40-root and overflow cases.
One assembly; fresh admission and whole-result disclosure check at
release. Test off-page edits, source/label loss, an opaque edge, grant
revocation with and without surviving rights, transition ties, expiry
and tampering. Preserve D-02's independent label and transition evidence.
Withhold the entire page on lost disclosure. On continuation reject
changed authority or results; allow unrelated edits with unchanged
fences. Stop at the first relevant transition or 900 seconds, whichever
comes first. Never renew or splice. Refresh must show all current rights.

**Before activation.** Exercise §7.2 on the exact packaged
inventory, not just the family fixtures. Include cold compile/reprepare,
all valid binds, fresh/stale ANALYZE, both snapshots, refusal, cancellation,
busy, rollback and physical close. Verify blind spots, early stops and
headroom; a sampled maximum is insufficient. Keep [all limits](../../specs/application-calendar-scalability.md#7-charge-work-not-inventory)
including 100 proofs per phase, 75k core, 12.5k optional per phase, 100k total and
5 s including ≤2 s busy. At the actual admission edge, pair initial and
continuation reads with equal authority, epoch, disclosure and deadlines:
empty/private/opaque, rejected grants, inactive groups, concentrated
and distributed starts. Any hidden-only change to success, errors,
availability, facts, boundaries or cursor acceptance blocks shipment.
Genuine mandatory capacity overflow: generic `capacity_exceeded`, no page or new
proof. Only independent optional exhaustion may yield `context_unavailable`;
never downgrade a failed release. No omitted rights or partial calendar.
Offer a narrower date range for genuine load, never a client join.

#### Online or maintenance

B replaces the **excess test** in [storage §4](../../specs/application-calendar-storage.md#group-changes-and-preflight).
It does not authorize actual maintenance or change permissions. Classify at plan and
again at locked apply. Check authority, references, revisions, uniqueness, last
owner, epochs and the net batch. Preserve committed replay without
reapplying. Keep **100 final active heads per affected group**, including
pending starts, independent of order. That's planner capacity, not a
read limit or maintenance trigger. Existing excess: separate authorized
offline review, no automatic trim, revocation or repair.

- **Immediate:** one membership add, role change or revoke (including
  while inactive where supported), no eligibility lane switch. Include a
  valid same-group one-out/one-in swap or authorized paired owner handoff
  as one atomic edit. True no-ops stay no-ops.
- **Maintenance only:** group activation/deactivation, first adoption
  (even an unchanged role), roster imports, other bulk or multi-group edits.
  Classify mixed requests as a whole; never split or queue them.
  Refused deactivation leaves access in force. Urgent individual removal
  needs its own authorized request; independent grants can survive.
- **Notice:** test [SPINE-112 notices](../../specs/application-calendar-storage.md#spine-112-group-maintenance-notice)
  at planning and safe apply refusal: authorized machine-readable reason,
  target and action. “The group is still active. Nothing changed.
  Ask the operator to schedule maintenance.” An actual unattended
  block requires a private durable
  Pulse-readable signal surviving rollback, retry and delivery failure
  without duplicates. Never alert on plans, normal edits or reads. Busy,
  invalid and denied are distinct. Unknown commit: reconcile the same ID
  before retry, never claim no change.

**Still blocking.** [One revoke](#whole-command-writer-check) encountered
a history-sensitive planner scan; the indexed comparator stayed flat.
An interrupted batch left 177,192 WAL bytes without committing. Bound
planner reads before fetching wide rows. Even individual edits and refusals
need structural limits and tested lock, storage and unwind protection
through close. No live allowance selected. The [targeted trial](#household-acceptance-trial)
checks roster reads, not the whole operation.
Test 99/100/101, pending swaps, stale plans, last owner,
revocation, contention, rollback and replay. Require atomic canonical,
eligibility, epoch, audit and receipt changes; prove exclusive maintenance,
independent canonical and posting checks, recovery and readmission before
use. In isolated staging verify package and migration, stale-writer
exclusion, restore and crash recovery, including interrupted maintenance.

Revisit scope for repeated household refusals, larger networks, frequent
bulk changes or urgent group shutdown needs. Keep existing clients on
independent reads pending packaging, staged verification and the separate
[Kinflow split-page check](../../specs/application-calendar-scalability.md#separate-client-adoption-check).

### Household acceptance trial

**2026-12-24 · SPINE-112 · targeted experiment passed, not design
ratification.** [Synthetic reader](calendar-read-scalability-2026-12-23/cost_family.py)
· [writer](calendar-read-scalability-2026-12-23/family_writer.py)
· [target and local transcripts](calendar-read-scalability-2026-12-23/family-evidence.txt).
Scope: [household success target](../../specs/application-calendar-scalability.md#household-acceptance-target)
and [operation rule](../../specs/application-calendar-storage.md#group-changes-and-preflight).
No ledger, service or client changes. Keep 0.17.0 held.

**Reads.** Same linked Cortext1 Python 3.12.3 / SQLite 3.45.1 with QPSG,
709-object trial plus stat1 after ordinary ANALYZE. 26 successful cold
requests at limit 24 (including continuations); 24 on the separate
3.53.2 local STAT4 proxy without WAL refresh. February 2027, Etc/UTC,
six weekly series, 20 or 24 singles, two zone-directory rows, all three
sections. The caller saw the following on target. Core = measured charge
across both transactions per request, including observed setup and
preparation; initial and next agreed.

| Older readable records | Normal: 44 entries / 26 roots | Peak: 48 / 30 | Proofs normal / peak | Assembly neighbor probes |
|---|---:|---:|---:|---:|
| 0 | 33,233 | 33,897 | 88 / 96 | 260 / 300 |
| 1,200 (5 years) | 33,342 | 34,006 | 88 / 96 | 260 / 300 |
| 2,400 (10 years) | 33,342 | 34,006 | 88 / 96 | 260 / 300 |

- Ordered entries, context, page splits, authorized evidence, candidate
  and lookup counts matched across history sizes. Older records use the
  same owner/pin partitions (UTC, local and civil); not 2,400 individually
  granted items or active series. At ten years the second adult saw
  32 / 34 entries, the team member 8 / 10. Separate expected identities,
  roles, occurrence dates, location, assignment/defer and one-hop links;
  two grants expose one event. Project and collection are not roots.
- Ten-year peak: crossed one vs four distinct pending target/group pairs
  at the same transition with zero vs 48 private + 48 opaque edges. Same
  epoch, current authority, D-02 proof, transition set and deadline
  (one minute after fixture time). Private edges did not change results
  or availability. Distributed starts raised pair execution from 528
  to 552 and total core from 34,006 to **34,030** with either edge set;
  assembly / release optional 5,328 / 1,407. Without statistics the
  combined pressure case cost 33,304 core. Five contributing memberships
  and three non-self labels were charged separately per phase. Four
  proof rows remain at peak; this is **not** a capacity promise for
  extra roots, support facts or people.
- Actual in-process v1 Flask checks and pager; experimental mixed-time
  selection, eligibility, point seeks, zone charges, container adapter,
  scoped proof and fresh release. Synthetic projections with fixture
  checks, not a general mixed writer or successor wire. Each continuation
  uses its own generation's cursor. Independent histories have different
  adoption epochs; compare logical content, not cross-ledger tokens.
  No extrapolation to stale cursors or concurrent edits from this trial.

**Writes.** With tiny stale statistics on the isolated target table,
adding 1,000 ended rows increased the old four-person roster scan from
78 to 5,078 callbacks. Indexed type/length preflight plus narrow fetch
stayed at 110; at 100 heads, 2,030 vs the old 1,518 → 6,518. The
managed WAL fixture **did not** reproduce the old scan: both paths
sought by index. The extra pass costs work on healthy catalogs. At
4/8/18/100 heads the two queries together cost 110/187/388/2,030
stale and 112/188/390/2,032 refreshed with either history. These are
roster SQL callbacks only, not a whole-command or live allowance.

The v4 harness compared plans, cut one byte short at plan and locked
apply, tested pending 100/101 growth, last owner, swap order, handoff,
stale plan, replay and individual revoke. The lab refused unchanged-role
first adoption, bulk and mixed-group edits at planning and repeated apply
without partial changes. No real status change, maintenance, signal or
Pulse. Refresh was moved to unpublished fixtures after a protected writer
correctly denied ANALYZE. The peak fixture reopens its copy through normal
connection initialization so writer hooks apply to the right file.

**Follow-up:** see the [density comparison](#household-density-comparison)
for the proof margin. Protect setup, valid bind families, admissions,
optional scopes, changed release and unwind from authorized drivers
**before spend**; cover the writer's other lookups, byte/page spill,
lock exposure and recovery. No certified edge follows from these
samples. Keep [§7.2](../../specs/application-calendar-storage.md#72-remaining-proof-gate)
and the full success matrix: other page sizes, day/week, denial, expiry,
revocation, all writers and package checks remain separate. No runtime
change, threshold or automatic repair.

**Repeat** using [the isolation recipe](#repeat-the-readiness-trials)
with gate and mode both `family`. Bundle SHA-256 and build identity
are in the transcript. Only previously authorized synthetic target
replays; no deployed process. Six unchanged HTTP tests at bundle build;
121 focused regressions locally. Scratch removed on both final runs.

### Latest target evidence

For current household results see [the family run](#household-acceptance-trial)
and [density comparison](#household-density-comparison).
The following historical readiness and generation results precede the
[fixed inventory cost trial](#fixed-inventory-cost-trial); retain them
for diagnosis, not as evidence of fitting the corrected proof debit.

[Target transcript](calendar-read-scalability-2026-12-23/readiness-target.txt)
and [local control](calendar-read-scalability-2026-12-23/readiness-local.txt).
Isolated checkout-based Flask requests via the
[service-interpreter method](#service-interpreter-http-experiment);
real v1 admission/codec with substituted v2 lab reads and proofs.
Synthetic private WAL, Python 3.12.3, SQLite 3.45.1 alt1, QPSG, no STAT4.
No deployed endpoint. Local 3.14.6 / 3.53.2 with STAT4 is a behavioral
control only; it skips the target statistics manipulations.

One trial inventory: 527 explicit objects + 182 autoindexes, 710 rows
including sqlite_stat1, 466 candidate statistics keys, 232,362 SQL bytes
(hash in transcripts). Adds the exact directory prefix to the prior
708-object experiment. Not the final release catalog. Fresh connection,
not a cold OS cache. Below, core = sum of per-statement maxima of
progress callbacks and prepare callbacks + VM steps, including recorded
unwind. Optional steps separate. No inferred bound on page I/O, elapsed
time, progress-silent work or arbitrary preparations.
Across the four target bundles, 104 HTTP observations (83 successes,
21 refusals, including intentional negative controls). These are not
104 independent workloads. Both 503 and 409 cases checked that no new
proof was installed; a refusal can still fail the cost or privacy test.

**R1: 50 requests.** The previous experimental shared-directory
lookup failed at 101 **raw** hits (503 on both pages) after 100 worked,
with unchanged rights, epoch, labels, D-02 proof and aggregate deadline.
This is **not** the provisioning bug. For each caller group × target,
seek at most two started rows and the first strictly future start,
not every tied row. With 111 pairs per transaction, 100 proof rows
and three current target hits, the same pages and cursors cost 39,407
then 39,413. Adding 1,000 tied/later rows to one non-adopted pair held
39,413 (44,936 after ANALYZE). Duplicate current evidence still refused;
an actual 101st proof returned capacity exceeded. No proof relaxation.

All reported proof counts use the lab's current caller-membership
charges and the [existing per-nonself-label debit](../../src/spine/web/calendar_people.py),
not another debit for every target row inside a label witness. Keep the
full evidence and SQL cost regardless. Reconcile this explicitly against
§7's active-membership wording in the final meter. R2's 94 plus all six
current target observations would still fit 100; R4's 100 plus 38 would
not. Do not treat the latter as guaranteed v2 admission.

| R1 roots / authority keys | Clean | Pressure | ANALYZE | Dense | Shadow only |
|---|---:|---:|---:|---:|---:|
| 30 / 9 | 43,964 | 43,964 | 44,885 | 46,143 | 60,401 |
| 20 / 14 | 55,232 | — | 56,311 | 57,471 | 74,044 |
| 20 / 15 | 57,808 | — | 58,935 | 60,047 | 77,129 |
| 20 / 18 | 65,634 | 65,634 | 67,181 | 67,873 | 86,512 |

First and next page, three overlapping grants, four labels. Pressure:
private edges both ways and opaque edges with 200 pending memberships
at nine keys; 1,000 rejected grants and 1,000 pending memberships at
18. Optional assembly at nine keys moved from 8,634 to 8,635, so
reserve independently of hidden occupancy there too. Refresh columns
use the resulting data: real 82-key statistics,
then **synthetic** 466-key unit vectors, not maximum-width values or a
substitute for paired refresh. Deadline refused the old cursor; fresh
read used 96 proofs. See earlier [paired controls](#precomputed-membership-eligibility)
for different layouts; don't transfer their costs.

**Do not use these as admission constants.** Lab `capA/capR` still use
the old manifest and observed visits and omit new directory costs.
The separate, unenforced `SHADOW` changes the catalog/statistics terms
to `13×710 + 5×466` and substitutes `100P` per phase for P directory
pairs in the earlier point estimate. It already rejects some successes
and is not a bound. The checked direct index programs have one forward
index step looping only up to the literal limits: straight-line opcodes
plus at most one extra current loop, **43 + 21 VM per pair** on these
plans. That excludes prepare. At 24 callbacks per prepare the naive
sum becomes 112, not 100; this defeats that derivation, not evidence
of actually spending 112. Reserve the full product including misses
before work, not the number of matches.

**R2: 24 requests.** At 102 pairs per phase, 94 proofs, real and
synthetic refresh, the new seeks kept pages equal at 100, 101 and 1,101
hits. Changing the transition *set* without changing current rights or
the earliest deadline invalidated the old cursor. The preserved v1
same-second proof-family collision also refused a new first page;
fresh issuance one second later passed. No change to proof semantics.

Forced create/drop **between** snapshots on the dense 18-key fixture
returned no page but incurred **75,007** in R1 (interrupt at 75,001,
three rollback callbacks plus VM accounting). A separate 30,000-step
injection reached 30,017. In R2, checking the schema cookie before
catalog reads in both snapshots cost 14 across a success (67,887);
both forced changes stopped before the second scan at **46,160**, no
new proof. Not protection against ABA, arbitrary reprepare or a
detached handle. Controls intentionally violate the proposed drain.

**R4: 20 requests, real refresh.** Prepare the two pair programs once
per directory pass, clear bindings and reset counters for each seek,
finalize before leaving that pass. No statements or rights shared
between snapshots. R3 was exploratory without an effective cookie
check; R4 asserts both checks. With 20 roots, 18 keys and five extra
caller groups, exactly 100 proofs and 69 pairs per phase, one versus
1,001 tied future rows cost **69,405 → 73,545** preparing per seek,
**66,685 → 67,017** with reuse. Both pages, same proof and deadline.
At 90 proofs, reuse gave 64,805 → 65,137. Expiry rejected the cursor;
ambiguous newly current evidence refused. No reprepare or pair scan.
Per-phase prepare at 100 proofs dropped from 138 calls to two, but
hidden occupancy still affected cost. Price a proved compiler allowance
once per program plus all executions, resets, possible invalidation and
cleanup. No evidence that the measured peak is that allowance.

### Locked write and recovery evidence

- `write-ready`: same ten active heads, one deactivation through the
  actual status handler with the experimental gate injected after replay.
  Add one group read, one indexed key-length probe plus overflow witness
  and N rows to the old `4 + 6N` posting model: **7 + 7N** structural
  credits, only for this shape. Read at most `floor((remaining-7)/7)+1`
  candidates when fixed work fits. The two tested group/status-prefix
  programs have warm VM bounds `15 + 15m` (lengths/types) and
  `15 + 6m` (IDs) for m visits including the witness. Not prepare, page
  reads, full validation or transaction bounds.
  In particular the local STAT4 control exceeded its own execution-only
  formulas by two callbacks on miss/end. Do not transfer a bound
  between library builds or from opcode counts to full statement cost.
- Cold connection, no preview: 36,751 setup callbacks; nonwaiting busy
  apply 3, injected prefix interrupt 147 (3 after stop), interrupted seal
  4,574. A second writer acquired before close; failed cases left no
  partial data. 76 vs 77 credits and 139 vs 140 key bytes refused vs
  fit. Ten heads plus 1,000 ended rows had identical apply callbacks.
  Successful apply: 4,749 and 53,592 WAL bytes. A prebuilt wide-ID control
  (16,510 summed key bytes, no claim of public authorability) also took
  4,749 but **90,672** WAL bytes. Key lengths help reject excess, not
  bound page splits, payloads, triggers, fsync, process stalls or close.
  Elapsed time and lock occupancy cannot be inferred from VM counts.
- `recovery-ready`: v3/v4 unchanged-role first adoption counted a real
  change after existing conflict checks. 79 refused, 80 posting credits
  fit the separate 10-head adoption shape. Injected rollback, retry,
  one epoch/head advance, ten lane moves, stale denial, replay and
  subsequent no-op passed. These credits are not the status formula.
- A **bad head plus missing posting**, or duplicate active subject with
  exact postings, fooled slot comparison alone. Independent canonical
  head/latest revision and adopted-group checks caught both. On derived
  drift, rebuild under synthetic withdrawal restored missing/surplus
  postings and wrong group state, preserving all 199 heads. Failure
  after verification stayed withdrawn; successful republish rejected a
  stale writer and admitted a fresh one. Not a repair of canonical
  facts, a general lineage/epoch proof or external file custody.

### Remaining proof and handoff

Historical checkpoint before the generation, resource-governance and
split-proof decisions. Use [current readiness](#ratification-readiness).

Before ratification: require the [§7.2 gates](../../specs/application-calendar-storage.md#72-remaining-proof-gate)
together. Prove generation exclusion and meter setup, prepare/reprepare,
complete admission, both snapshots, proof and failure tails. Cover
all owner/grant/membership misses and deadlines, mixed time and recurring
sources, dependencies, authorized null-detail containers, people and
private location (including 1,536/1,537) in the final plan. Re-run
occupancy controls at its **proved** boundary. Complete all-writer
participation, reference and epoch protection, independent canonical
and posting verification, cutover and recovery design. Price the whole
write including locked replan, mixed changes, rollback and ambiguous
commit; prove refusal without unsafe exposure. No broader conclusion
from the isolated samples.

Only after design approval: successor machine package and implementation.
Before activation, repeat proofs with the shipped inventory and routes,
all-page reassembly and revocation tests, actual writer/process fences,
migration, crash, restore, rollback and package qualification under the
[release matrix](../../specs/application-calendar-scalability.md#8-contract-transition-and-release-evidence).
No v2 route exists here.

### Repeat the readiness trials

From repo root use L = `docs/design-notes/calendar-read-scalability-2026-12-23`,
OUT a new file under private scratch, SHA its reported digest. Run each
MODE: `read-ready`, `write-ready`, `recovery-ready`, `read-fence`, `read-reuse`.

```sh
PYTHONPATH="src:.:tests:$L" .venv/bin/python -B "$L/reader_api_bundle.py" --gate readiness "$OUT"
.venv/bin/python -I -B "$L/reader_api_isolated.py" --linked --local "$MODE" "$SHA" < "$OUT"
```

Only for an authorized target replay, follow the isolated procedure
above using `--target`. R1–R4 bundle hashes identify successive lab
snapshots, not release pins; the bundle includes draft text. Verify
the combined inventory hash when comparing runs. All runs used private
scratch and confirmed removal. Replaying all five modes locally from a
single combined bundle reproduced the recorded local outputs from
`BUILD` onward (R4 for reuse). The local calendar, preflight, trusted
web, recurring reconciliation, ownership and timezone provisioning
selection passed (221 tests and 338 subtests).

### Generation integrity trial

2026-12-24 · **Pass for cooperating holders on this disposable layout;
no general custody or cost proof.** [Lab](calendar-read-scalability-2026-12-23/cost_generation.py)
· [target and local transcripts](calendar-read-scalability-2026-12-23/generation-evidence.txt).
Same 709-object candidate and [interpreter isolation](#service-interpreter-http-experiment)
as above. One private temporary directory, actual WAL, linked native
reader and two processes; checkout v1 HTTP test client with lab-only
substitutions. No service, deployed files or operational maintenance.

- A separate, stable file carries a nonblocking shared/exclusive
  advisory lock. Fork the contender **before** opening fixture
  connections or leases. Start timing and take shared access before
  resolving the synthetic publication, not inside the SQLite opener.
  Check the external ticket against the current slot, build/version,
  inventory and device/inode. Check SQLite's main filename and Unix
  VFS moved-file signal, the ticket and both snapshots including ledger,
  catalog, schema cookie and incarnation. This assumes trusted directory
  custody. The source fixture used by the independent oracle is not
  the certified database.
- The other process could take a shared lease and hold an actual read
  transaction past the first reader's exit. Exclusive refresh and
  replacement attempts refused before opening, between transactions,
  on rollback and around physical close while still leased. The second
  reader alone also prevented exclusive entry. A separate cooperating
  writer revoked two grants between snapshots; release returned 409.
  Permission can change inside a generation. No second assembly or
  transaction kept open across the gap.
- Unlike the earlier lab's end-of-test teardown, finish the native
  connection **before** recording a new continuation proof, keeping
  the lease through the HTTP result. Test an error after known close
  separately from an interrupted transaction. No new proof or page on
  a denied request. Exclusive acquisition worked after drain.
- After drain, withdraw the external record, refresh or replace the
  entire slot, verify the trial catalog, statistics profile, integrity,
  membership heads and derived state, then publish by atomic rename.
  A stale ticket failed even on same-file refresh. Terminating the
  exclusive holder just after withdrawal freed the lock but did not
  restore access. Independent recheck and republication restored
  admission with the revocation intact. This is process exit, not a
  power-loss, fsync, anti-rollback or all-writer guarantee.
- **Negative control:** a different slot deliberately repeated the
  synthetic ledger, internal incarnation and cookie. The old external
  ticket was rejected, but a new ticket with the unchanged v1 pager
  accepted the previous cursor. A fresh test codec and proof store
  rejected it before **and after** fresh issuance. This exercises a
  private generation boundary, not a proposed error code or wire change.
  Keep the fresh incarnation requirement on actual replacement. Do not
  invalidate pages for ordinary writes or encode private occupancy.
  Advisory locking cannot prevent a nonparticipant rewriting the DB,
  directory, lock, statistics, publication or WAL sidecars. Require
  protected local custody, participating openers and a durable handoff;
  no claim about network filesystems or arbitrary VFS implementations.

**Matching Cortext1 build.** 16 HTTP observations (including the negative
control), Python 3.12.3, SQLite 3.45.1 alt1, QPSG without STAT4. No
observed statement reprepare. Fresh handle per request, zero busy wait,
not a cold OS cache. Same definitions as the preceding readiness evidence:
sum max(callbacks, prepare callbacks + VM) per statement; cleanup
included. First and next after real ANALYZE. 20 roots, 18 keys, three
grants, four labels, five extra groups, 69 directory pairs per pass.
Same 100 **lab** proofs and the per-label accounting caveat above.

| Control | Assembly | Release | Core | Core prepare A + R (included) |
|---|---:|---:|---:|---:|
| Unanalyzed first page | 43,795 | 21,657 | 65,452 | 6,028 + 639 |
| Refreshed, one future row | 44,582 | 22,141 | 66,723 | 6,927 + 1,115 |
| Refreshed replacement, 1,001 tied rows | 44,748 | 22,307 | 67,055 | 7,093 + 1,281 |
| Interrupted in release's last pair | 44,748 | 22,307 | 67,055 | 7,093 + 1,281 |
| Grant revocation in gap | 44,748 | 5,939 | 50,687 | 7,093 + 81 |

Full successes used 10,663 + 687 optional. Pages agreed except for
intentionally rotated cursor bytes; exact authority, transitions and
D-02 agreed. As in the preceding same-file R4 control, **332 extra
prepare callbacks** remain after refresh. That leaves 8,277 vs 7,945
core steps: an additional identical 8,000 would straddle 75,000 if
admission spent actual slack. Arithmetic sensitivity, **not** an
observed new rejection or an allowance. Do not refund cheaper plans.
The counterfactual used two synthetic slots; no hidden-row-driven live
rotation is proposed.

**Refusal paths.** The independent lease contender lost even while
an intentionally outstanding statement caused real SQLITE_BUSY on
close. Finalization, confirmed close and refusal followed, as for the
separate post-close fault. Interruption inside the first catalog access
cost 237 total; inside the second, 238 in release. Late cancellation
counted 67,044 core progress callbacks but 67,055 with VM accounting,
including three rollback callbacks. Both reused statements drained;
retry before revocation passed. Do not subtract the buffered page,
assume all close errors recover, or bound cleanup by three. Failing
closed without proving native close requires continued exclusion or
process isolation, not unlocking in an unconditional finally block.

**What is bounded.** For these checked opcode shapes only, catalog
execution costs at most `6 + 6 × catalog rows` (one Next loop including
four columns); reserve 4,266 per snapshot at 710 rows. BEGIN, COMMIT
and ROLLBACK programs have at most four instructions each. Price the
rollback alternative even on a failed commit. Compilation, metadata
loading, callbacks, identity and access checks are additional: through
the statement **before** access-state lookup, both refreshed cases
cost 9,797 + 4,404 including the catalog executions. No uncharged
permission shortcut. The lease removes the cooperating in-gap DDL
reload case, not intrinsic recompilation, cold loads, contention or
failure tails. No credit for the absent reload until exclusion and
all openers are guaranteed. OS operations and probe IPC are outside
SQLite VM counts; wall checks include the lock and close, not a proof
of scheduling, fsync or busy bounds.

**Minimum next proof at this checkpoint** (subsequent
[cost trial](#fixed-inventory-cost-trial)). Freeze one candidate manifest, compiler and
statistics envelope, enumerate actual setup and admission statements
in both phases and prove prepare/reprepare and interrupt-to-close
allowances *before* admitting work. Include maximum legal statistics
widths, bind shapes and compiler paths, not only the row-count maximum.
Derive a single reservation per public driver shape with mandatory
release and unwind protected first. Reject an underestimate, not a
hidden-heavy instance. The existing diagnostic caps and the measured
9,797/4,404 cannot stand in for that proof. Larger-group validation
could add indexes and change the manifest; the live writer allowance
does not determine the read ceiling. Neither decision is made here.

Reproduce with the [readiness recipe](#repeat-the-readiness-trials)
using `--gate generation` and MODE `generation` in the same private
isolation. Only the approved target ran ANALYZE; local STAT4 reverified
without refresh. Final bundle digest and cleanup confirmations in the
transcripts. No production cursor keys, databases or host settings used.

### Fixed inventory cost trial

**2026-12-24 · SPINE-112 · design evidence, not clearance.** Keep the
[planner decision](#ratification-readiness), replace the directory
query shape under test, and keep §7.2 open. The isolated requests
use the v1 Flask harness, simulated v2 UTC queries and eligibility
postings, not a shipping API. [Transcripts](calendar-read-scalability-2026-12-23/cost-proof-evidence.txt)
include bundle hashes, build IDs, compiler flags digest, refusals and
scratch cleanup. The local STAT4 runs are controls only.

**Fixed envelope.** Reuse the generation trial's service interpreter
(Python 3.12.3, x86-64, SQLite 3.45.1 alt1, QPSG, no STAT4, 58 compile
options SHA-256 `198124932355f50de13dd67c8422c68c00ab18c9a39c148fb2047abea2e00acd`).
Single private WAL reader; same candidate main inventory SHA-256
`07ed2cef530fd293d86fbde9d1f6b708468bc835b026bbab65b675b83b2c0a7a`,
709 objects including 182 automatic, 232,362 SQL bytes. No additional
index for the 100-head guard. Permit no stats or the candidate standard
stat1 grammar (710 objects total; 466 distinct registered keys; up to
nine unsigned decimal words, 0 through signed-64 maximum, nonincreasing).
At full key occupancy: 25,464 ASCII key bytes, 23,914 stat bytes,
179 per widest field, excluding record headers and encoding overhead.
A syntactic outer envelope, not a claim every combination is realizable.
Real ANALYZE is tested separately; artificial zero, one, skew and maximum
fills are stress inputs, **not** authorized planner edits. Full width
exercised manifest refusal and isolated plans, not a successful full
read. Never accept or price a request from observed statistics occupancy.

**Proof correction.** [Original pricing replay](calendar-read-scalability-2026-12-23/cost_reservation.py)
keeps the debit per non-self directory proof, including nondisclosure,
and adds distinct current target memberships to identity, adopted and
additional caller memberships, contributing grants and owner rows **per
phase**. Future ties consume SQL, not current proofs. For these four-label
fixtures before transition, n roots including one shared root, k authority
keys including self and a additional directory-only groups give
`n + k + 7 + a + (k + 1)` per phase. Thus the generation trial's
20/18/5 needs 138, not 100; it refused on a bulk debit at 110.
6/2/32 fits 100; one additional current caller group refused at 101.
30/9 with **four** labels needs 112 and refused on both sides of the
private-link pair. No continuation can legitimately be issued there.
30/6 fit 100 and returned both pages at 36,336 after refresh with
and without 2,000 private edges and a dense opaque overlay. At 6/18, adding 1,000
rejected grants and 1,000 pending caller groups gave 62,527 → 62,803.
These last numbers use the **old** equality query, not its replacement.

**Rejected plan.** In an isolated table with the same DDL, ordinary
ANALYZE over 1,000 / 10,000 ended rows concentrated on one key followed
by 1,000 unrelated inserts left stale stats. The original missing
current lookup cost 8,019 / 44,019 progress callbacks; the future
lookup took 10,030, using a skip-scan and sort. INDEXED BY and a
selectivity hint did not secure a prefix seek. The planner guard on
active heads cannot constrain historical storage. These are SQL
counterexamples, not evidence that a specific deployed roster produced
them or that every synthetic history is provisionable.

**Candidate correction.** [Range experiment](calendar-read-scalability-2026-12-23/cost_priced.py)
uses the same index with both ends explicit. For non-null BINARY TEXT,
seek the four-component tuple starting at the active pair and empty
string through the pair and now, LIMIT 2. Seek strictly after now
(inclusive lower key with U+0000 appended in SQL, never a stored
timestamp) through the same three-component prefix, LIMIT 1. Order
by the full key. Verify SeekGE width 4, IdxGT width 4/3 and one forward
scan loop with exact residuals. Below, both initial and next requests
agreed with independent permissions, D-02 and deadline checks. Compare
fresh tokens on equivalent fixtures, **not** token validity across
replacement. Use new cursor state on replacement; retained tickets and
stale cursors cannot publish a page. An in-place refresh here is a lab
cost replay, not an operator procedure.

| Two-sided range, target after ANALYZE | Proofs total | Core A+R left → right |
|---|---:|---:|
| 6 roots, 18 keys, three active grants, one vs 1,001 concentrated future starts | 100 | 65,661 → 65,937 |
| 6 roots, 32 extra caller groups, 100 vs 101 raw directory memberships | 100 | 43,976 → 43,976 |
| 20 roots, 11 keys, zero vs 1,000 inactive groups | 100 | 49,072 → 49,072 |
| Original 30 roots, **one** label, nine keys, 200 pending groups, private/opaque links absent vs present | 96 | 42,203 → 42,203 |
| 40 roots, seven vs eight future grants | 88 | 26,567 → 26,567 |
| 46 roots, one vs two future grants | 100 | 27,240 → 27,353 |

The concentrated 1,001 starts are diagnostic overage, not a net batch
permitted by the chosen guard. Earlier 77/78 and deadline-transition
controls remain [separate evidence](#precomputed-membership-eligibility).
No privacy flip observed here; equal cost is not required. These are
actual **proof** boundaries, not a certified core admission threshold.
The lab enforces existing meters and uses an older shape diagnostic;
neither it nor the shadow prices authorize a v2 request.

**Partial, conditional arithmetic.** Before the measured open, take
the named fixture drivers as given. Let D be current caller groups,
T current distinct target membership hits, P the entire caller-group
× non-self target product, H contributing grants and B nonempty
membership check batches. Per transaction:

- Catalog at maximum plus BEGIN, COMMIT and rollback alternative:
  `6 + 6×710 + 3×4 = 4,278`.
- Pair seeks: `89P + 41(T+2)`. Charge 27 fixed for each seek and
  longest forward path to Next (41 current, 35 future), every future
  probe a hit, both current rows in a possible stopping duplicate.
  Exact range is essential: a residual discard loop breaks the proof.
- Two caller lanes `34 + 5(D+2)`, current checks `15B + 96D`;
  k+2 earliest transitions `22(k+2)`. Grant points
  `634k + 5(H+1)` (39 levels, all misses and overflow witness);
  one nonempty grant recheck batch `18 + 211H` including owner and
  up to five operation rows per header, zero if absent.

At 6/18, D=18, T=19, P=54, H=3 and B=2. This gives
**24,360 per phase**, leaving **26,280** for all unpriced core work.
[Program checks](calendar-read-scalability-2026-12-23/cost_vdbe.py)
were applied to the named grants/membership shapes with assertions on
each phase of both pages, not inferred from elapsed time. These are
conditional execution bounds for the counted programs, not a way to
predict k, D, T, H or B from page size. Current authority and dependent
labels are not all known before open. A shippable reservation must
cover permitted driver growth and changed authority at release *before*
each use; measuring their final count and admitting retrospectively is
invalid. A larger or unknown batch, different plan or hidden-dependent
shape cannot claim this certificate.

**Price still missing.** At 1,001 starts after refresh, execution
outside the subtotal cost 15,398 + 407. Preparation and any positive
callback excess cost 7,053 + 1,241 including cold schema loading.
That leaves **2,181** against the partial forecast plus these *samples*,
not certified slack. At the 466-key all-ones stress it leaves **1,489**.
Core observations use the per-statement maximum of progress callbacks
and prepare callbacks plus VM_STEP. The range probe replayed plans from 48 SQL shapes at the widest fill.
The preceding integrated matrix used up to 700 bindings; the
transcripts list setup PRAGMAs, BEGIN, cookie, catalog, incarnation,
readiness, version/ledger, epoch and account admission, permission,
placement, context, dependency and end checks. 46-root and 40-root
cases are single-label, not evidence for every shape.

The all-max synthetic plan inspection still found skip-scans on
`ob_slot` and scans on other lookups, including owner and neighbor
indexes. In particular, outer-envelope vectors setting **every** field
to the maximum need not be possible ANALYZE output for a unique key.
Do not mistake these for natural workloads or claim the grammar alone
certifies a plan. The isolated directory case also reproduced the
old bad plans with **distinct non-overlapping** ended intervals.

An [independent slot check](calendar-read-scalability-2026-12-23/cost_slot.py)
used ordinary ANALYZE at 1, 77, 78, 1,000 and 10,000 groups with
one/two subjects and subsequent hits. Both scalar slot queries kept
their seeks; at 10,000 groups 45/45 callbacks for misses, 50/48
for hits vs 31/34 and 62/60 for the tuple alternative. No basis
to switch those statements solely from this test. It does not cover
all grantee or statistic distributions.

**Refusal and setup.** The range matrix recorded 64 successes and 11
expected refusals including stale proofs, revocation between snapshots,
and two deliberate full-width manifest-only stops. Injected early
interrupts in assembly/release cost 237 / (43,370 + 238); interrupting
the final reused pair cost 43,370 + 22,547 including the observed
three-callback tail. Both real SQLITE_BUSY on close with a held statement
then drain, and simulated post-close refusal, withheld proof publication.
The generation lease covered physical close; neither probe proves
unrecoverable-close handling. No automatic reprepare in these read
samples. Not a guarantee for other binds, error paths or a missed
maintenance fence. Setup begins before open but callback counting
starts **after** open; filesystem work, busy time, finalize and physical
close require independent coverage. No free reprepare or assumed
three-step reserve. The [earlier 75,007 counterexample](#ratification-readiness)
still matters outside the cooperating envelope.

**Follow-up for this trial** (see [next results](#parallel-cost-gates)):
first certify the pinned compiler's cold
catalog/statistics loader and complete setup-to-rollback path for all
permitted bind families, or give a counterexample. Derive a build-specific
bound from the matching SQLite compiler/VM and plan constraints, including
interrupted prepare, in-step reprepare and cleanup, not percentiles.
Use authentic statistics invariants where demonstrable; keep refreshed
and stale states. If that still cannot fit, revise the affected statements
or the costed reader design, not limits, rights or data-dependent denial.
Then finish remaining selection/release and optional terms and rerun at the
actual reservation edge under [§7.2](../../specs/application-calendar-storage.md#72-remaining-proof-gate).
The [other design gates and later packaged checks](#remaining-proof-and-handoff)
remain separate. No larger-roster policy choice is pending. No live
writer allowance proposed from samples; recommend keeping automatic
classification disabled pending a safe multidimensional envelope.

**Writer check, not a budget.** [Synthetic status and adoption](calendar-read-scalability-2026-12-23/cost_writer_proof.py)
on the same layout: 99 and 100 active heads including a pending head
passed with their trial allowances, the pre-existing 101 overflow
witness refused without change. Target simple prefix and roster
execution bounds are `15+15N` and `15+6N` for N visits including the
witness (1,530 and 621 at 101); not planner, compiler or byte bounds.
The 100-head status trial used 707 structural credits. Cold setup
36,751 callbacks, apply 34,269, both unchanged with a 7 vs 8,192
byte synthetic key; WAL **74,192 → 107,152 bytes**. Width is a storage
stress, not necessarily a valid command input. Lock conflict and injected
prefix/seal interruption did not publish. In a separate warm v4 trial,
two first adoptions including a swap and role change shared one
allowance: 710+716=1,426 posting credits. 1,425 refused at plan and
locked apply; 1,426 succeeded and replay at zero worked. Shared subjects
did not reduce fan-out. Warm successful apply alone took 119,766
callbacks. This path does not include the status trial's byte gate.
Do not convert validation capacity, callback counts or credits to an
automatic maintenance rule; preserve incremental individual changes.

**Repeat** using the [isolation recipe](#repeat-the-readiness-trials)
with gate/mode pairs `reservation` / `reservation`, `priced` / `priced`,
`writer_proof` / `writer-proof` and `slot` / `slot`. Each captured run pins its own
input archive; later diagnostics, formatting or edits to bundled drafts
change the archive digest. Compare the inventory and build, not just
a matching release string. Use new private disposable output for each.
No service, live data, migration, deployment or live membership operation.

**Local checks:** 121 focused tests passed (`tests/test_calendar_*.py`,
database preflight, subject-timezone provisioning, trusted web runtime).
Ruff check and formatting passed on all nine affected lab scripts.
Diff hygiene and changed references passed; eight pre-existing ignored
Whetstone paths in the backlog were not available locally.

### Parallel cost gates

**SPINE-112 · 2026-12-24 · design hold.** No new service, v2 endpoint,
authority, supported deployment, live budget or release. Read and write
experiments used separate scratch; target runs serialized. Use the
[measured transcripts](calendar-read-scalability-2026-12-23/parallel-cost-evidence.txt)
and [fixed inventory](#fixed-inventory-cost-trial) together. Same
709-object combined prototype, 710 with stat1; Python 3.12.3, linked
SQLite 3.45.1 (source ending `ccalt1`, library SHA-256 `fa6d79b1…a59ba`),
QPSG for native reads and no STAT4. No compiler source matching that
package was located in the checkout or checked package/source locations
on target. No download. Local STAT4 runs are controls only. All data
are synthetic. Here **charged** core counts sum the larger of callbacks
and prepare callbacks plus VM_STEP per statement, across both snapshots;
they do not pay for non-VM execution, preparation internals invisible
to both counters, or promises about other plans. Reader limits remain
100 proofs, 75,000 core, 12,500 optional per phase / 25,000 total.

#### Setup and failure paths

[Cold test](calendar-read-scalability-2026-12-23/cost_cold_envelope.py):
for one prepared membership query the cold minus warm charge was 4,970
with no statistics, 5,393 with 82 real stat1 rows and 7,313 at 466 keys
under each syntactic fill. Observations fit `7N+7` or `7N+5S+13`
for N catalog / S stat1 rows, **not a proved maximum**. The public
profile callback saw the outer statements only. The grammar bounds
bytes and cardinality; it does not certify internal programs. Keep the
separate verified catalog comparison (at most 4,266 execution steps
per transaction on its checked plan), not just schema cookie or file
identity. A VM opcode allocation limit is not a preparation-work bound.

- The lab now owns a returned native handle even before successful
  registration. SQLITE_CANTOPEN with a handle and injected attachment
  failure each closed under the generation lease. Eighteen early,
  middle and late preparation cuts produced no rows; retain the
  stop-before-step test even if prepare returns success. A recoverable
  BUSY close must drain and close before release; quarantine any
  unresolved handle/generation, not a successful response.
- Rebinding short/missing, 128-byte and matching identifiers and LIMIT
  1/2/101 caused no reprepare in this program. Deliberate out-of-fence
  DDL on an unpublished synthetic source caused v2 prepare's next step
  to spend **7,342 callbacks vs VM_STEP 19**, one recompile under the
  final synthetic fill. The legacy prepare comparator failed at step,
  reported SQLITE_SCHEMA on finalize and used two callbacks with zero
  recompile. Investigate a non-retrying checked prepare/step/finalize
  path, including its **own** initial prepare and error handling. This
  is not a recommendation to change libraries or ignore other reloads.
  An after-the-fact reprepare counter cannot protect headroom.
- Under the cooperative fence the compact pilot's assembly and release
  cuts cost 237 and 40,947 + 238; late cancellation during reused pair
  execution 40,947 + 20,123. Three observed tail callbacks, **not**
  a reserve. Close-BUSY/drain, post-close refusal, stale proof after
  replacement and grant revocation between snapshots all withheld new
  proof publication. Revocation cut release at 5,939. Open, attach,
  time/busy, interrupt at arbitrary boundaries, irreversible close
  failure and directory custody still need independent guarantees.

#### Whole-command writer check

[Writer harness](calendar-read-scalability-2026-12-23/cost_write_envelope.py)
on the same layout: fresh Python ledger connection, actual v4 planner
and apply paths with experimental checks, synthetic group-status path,
through close return. All **callback samples**, not VM bounds or
reasons to copy a reader allowance. Setup measured after SQLite opens;
wall bracket includes connect and instrumentation. Peers remain open.
Checkpoint before and independent verification after are diagnostics,
not free production work. 7 versus 8,192-byte key controls stress stored
width, not claims about valid command lengths.

| Work on target | Callbacks | WAL bytes (narrow → wide) |
|---|---:|---:|
| Single revoke with 100 active heads | 74,181 | 82,432 → 82,432 |
| Status after revoke, 99 heads | 70,692 | 74,192 → 107,152 |
| Two first adoptions with swap and role change | 159,687 | 140,112 → 185,432 |
| Same narrow batch after ordinary ANALYZE | 159,052 | 140,112 |
| Same wide batch, small cache, interrupted at seal | 159,350 | 177,192, **zero commits** |

- Cold setup 36,751 (37,187 refreshed); narrow batch plan 105,258,
  locked apply 159,687 and receipt replay 55,181. One-case successful
  BEGIN-to-return upper bracket 57,718 µs, close 1,344 µs, elapsed
  91,791 µs. A busy peer at timeout zero vs four ms took 23 vs
  5,259 µs at BEGIN, both refusing cleanly. Timeout is not a hard
  wall bound. Stale apply, net growth past 100, short plan or locked
  allowance, byte-minus-one, and interruption did not commit. Successful
  same-size swap, role change, individual revoke and zero-posting
  replay passed. Failure after publication started left 90,672 bytes;
  leaf growth and 34 vs 45 distinct WAL pages disprove a fixed
  frames-per-credit assumption. Here bytes = 32 + frames × 4,120
  for nonempty WAL. With spill, repeated dirtying can revisit a page.
- Structural trial only: sum over groups `3+6D` for direct changes D,
  adding `4+(6+oldPosting+newPosting)×N` on a lane change (Boolean
  postings and preimage heads N; bound the limit+1 witness too).
  9 / 700 / 1,632 credits for these three operations; **1,631**
  refused both plan and apply. These are not earlier trials' units.
  The measured byte prefix covers preimage key pairs, not all input
  or DML. Existing SELECT * already materialized 1,400 vs 17,770 key
  bytes before the guard for **one** revoke. Fresh or stale index
  selection matters: real tiny ANALYZE followed by 1,000 ended rows
  made that query scan, 1,518 → 6,518 callbacks. Named group/status
  comparison gave the identical active roster at 1,315 → 1,315;
  refresh 1,316. This is separate from Calendar read privacy.
- [Recovery control](calendar-read-scalability-2026-12-23/cost_recovery_envelope.py):
  absent, edit-only and mixed operations plus corresponding missing
  postings passed posting comparison but failed independent operation
  validation. Read → read+edit can retain a legal shape **and** the
  same postings; need trusted lineage and write custody, not another
  recomputation of current facts. All four injections left deferred
  debt, no peer visibility and exact rollback. Not evidence of a
  successful online bypass or universal drift detection.
- **Rule to develop, not enable:** price bounded indexed projections
  and widths *before* planner materialization, including early denial.
  Compute one public command envelope and recheck under one nonwaiting
  lock. Keep direct edits incremental. Pool pre/post image, receipt,
  derived changes and failure work; require independently justified
  headroom for page depth, overflow/splits, cache spill, journal,
  checkpoint/last-close and contention through unwind. Refuse an
  otherwise valid exceptional lane change for controlled maintenance
  only at a known safe refusal point with a proved excess. Unknown
  commit requires receipt/state reconciliation, not a maintenance
  notice claiming no change. Neither lock contention nor missing
  proof justifies that notice. No allowance selected.

#### Same-inventory reader controls

[Point replay](calendar-read-scalability-2026-12-23/cost_point_envelope.py)
on the HTTP lab, with the cooperative lease and independent truth:
52 pages, 18 expected stops. Actual Flask transport and request checks,
substituted SQL, authority, pager and commitment hooks. First and next
agreed; old tickets and retired cursor state were not authorization
to page across replacement. The 100/101 provisioner question is
**not** this proof counter. No replacement of current-membership proofs
by labels. The 1,001 concentrated same-pair starts remain a deliberate
stress, not a way to provision past the selected guard.

| After ordinary ANALYZE; same pre-transition facts | Total proofs | Core including release |
|---|---:|---:|
| 6 roots, 18 keys, three current grants, 1 vs 1,001 future starts | 100 | 60,805 → 61,091 |
| 100 vs 101 raw directory memberships, unchanged D-02 | 100 | 30,694 → 30,694 |
| 20 roots, 0 vs 1,000 inactive groups | 100 | 46,104 → 46,104 |
| 0 vs 1,000 rejected grants plus 1,000 pending groups | 100 | 60,797 → 61,073 |
| 30 roots, one non-self label, nine keys, private/opaque links | 96 | 41,351 → 41,351 |
| 46 roots, one vs two future grants | 100 | 27,130 → 27,243 |

The 30-root fixture keeps 200 pending memberships; optional work differed
by one step, not availability. Retain prior 40-root controls separately;
this table does not reprice them. Four artificial 466-key states per
side stopped after manifest by design, **not** successes. The widest
vector chose a covering scan and temporary sort instead of the exact
point program. The all-maximum vector isn't ordinary ANALYZE evidence.
A hidden-dependent decision to switch or refuse on the observed plan
is not acceptable.

[Same-layout seam checks](calendar-read-scalability-2026-12-23/cost_seam_envelope.py):
isolated index with 1, 1,000 and 10,000 distinct nonoverlapping ended
intervals followed by 1,000 active rows across twenty other groups.
After 10,000, point miss/hit **26/35** callbacks at both stale and
refreshed stats, full three-column equality seek; the older scalar
current/future queries with a fourth range term did not have this
property. No single distribution certifies the optimizer.

The mixed controls used the same catalog, both admission checks, native
close and private HTTP lab; not a second cross-process exclusion proof.
Projection setup used a separate shape oracle, **not** evidence that the
point writer can rebuild all mixed projections. After refresh:

- Five roots plus authorized project and individually shared collection
  summaries, no root promotion, no further traversal. All, first and
  next: 20 proofs, 14,095 + 6,362 core, 708 + 146 optional,
  four matches / three verified / two missing summaries resolved,
  2,592 optional bytes including standalone. Private in-memory nullable
  detail adapter, not a wire change.
- UTC/civil spans, an unplaced task and three occurrences including
  primary location. At 1,536 vs 1,537 private items pinned continuations
  and proof counts matched; 13,823 + 5,346 core, 163 + 163 optional,
  ten proofs, no location scan. The unpinned comparator is diagnostic.
  Fallback and ordinary reads agreed. This does not certify every
  recurrence, dependency, share, all-page digest or mixed revocation
  path, nor an upper bound on the optional arms.

#### Distributed starts and the cost of a proof

[Distributed-start probe](calendar-read-scalability-2026-12-23/cost_read_envelope.py):
six visible roots, 18 authority keys, three active grants, j additional
non-self targets. Use a current non-target steward for j groups to hold
proofs at 100. At each j compare no additional future targets (a) with
j × 18 distinct pending heads (b), at an already witnessed date.
No group approaches the provisioning ceiling. Separate synthetic worlds
with equal access epoch; compare exhaustive pre-transition rights,
labels, D-02 proof, transition set and deadline before either request.
No mutation/permission bypass on a live file. Compare both pages within
each generation, compare content without opaque cursor bytes across
generations. Each program gets the same valid continuation from the
compact success **in that generation**, including when the comparator
cannot itself mint a cursor. No stale token reuse after replacement.

- **two**: prior two range seeks. **ordered**: one bounded range, then
  fetch by rowid for each current head. **point**: same protocol but
  equality on group/status/subject, ordered by the full index. One
  fresh pair of compiled statements per transaction, reset/rebind,
  no result cache. Only the earliest future date, never a future
  locator, leaves the ordered probe. Read current rows in the same
  snapshot; reject a second current contributor for a pair. This
  depends on canonical active heads with null end, non-null ordered
  timestamps, BINARY comparison, full prefix seek, exact checks
  and no discarded rows. It is not a generic interval algorithm.
- D-02 charges are unchanged. P = 18 × (3+j) pair drivers,
  T = 19−j contributing target memberships per phase; forecast
  no savings from undisclosed misses. The two-range conditional
  term was `89P + 41(T+2)`. Ordered costs at most
  `59P + 50(T+2)` on its checked program (25 fixed, 34 per
  visit and 16 for a current detail). Point costs at most
  **`20P + 25(T+2)`** on its checked program. Through the seek
  14 instructions, then at most two on terminal miss or six
  to return a future date and stop without stepping again.
  Each current hit adds at most nine including Next plus sixteen
  for the unique detail. Allow both rows of a stopping duplicate.
  These bounds are on VM execution, **not** compilation, callback
  overhead, fail paths outside the program or release driver growth.
- The other previously checked terms contribute 18,693 per phase
  in this fixture. At j=16, even the better point subtotal requires
  51,316 for two phases, leaving 23,684 for everything else. The
  less precise 25-per-driver estimate would cost 3,420 more. Keep
  a ceiling independent of the number of hidden hits. A price based
  on knowing j, T, or the exact final access set after spending
  would not meet §7.2.

Both pages agreed on target, real ANALYZE. Diagnostic stop **74,900**
to leave unwind room, not a new product budget, proved tail or a
run beyond 75,000. In 88 requests there were 64 successes and 24
guard stops. Stops include partial charges and cleanup, not forecast
totals.

| Non-self labels | two (a → b) | ordered (a → b) | point (a → b) |
|---|---:|---:|---:|
| 7 | 73,065 → stop 74,906 | 66,011 → 69,463 | 62,759 → 62,899 |
| 10 | both stop | 68,423 → 74,791 | 64,229 → 64,801 |
| 11 | both stop | 69,227 → stop 74,915 | 64,719 → 65,435 |
| 19 | not run | not run | 68,639 → 70,517 |

The stopped 7-label two-query and 11-label ordered cases had **2,168**
and **1,652** more VM steps in not-yet-started pair programs alone,
using the complete first-phase trace with identical arguments, matched
prefixes, same snapshot contents and no recompile. This is a replay
inference for those programs, not a measured overrun. Exclude the
interrupted statement from the suffix. Even ignoring remaining non-pair
release work those suffixes exceed the 100-step diagnostic margin.
These are real refreshed states, not fabricated optimizer estimates.

**Concrete blocker even for point.** At 19 labels and 342 pairs per
phase, 51,316 conditional execution + 15,807 measured other execution
+ measured load/prepare/excess 8,014 vs 7,588 = **75,137 vs 74,711**.
The formula would split otherwise equivalent worlds if it used the
observed residual. The larger value already misses by 137 *before*
bounding those residuals, changed release work and failure paths.
This rejects that certificate, **not** the ability to serve either
request, and is not an observed 75,137-step request. At 11 labels the
same diagnostic leaves 5,223 vs 5,659. Stop tuning counts as thresholds:
reduce fixed work or tighten the proven program terms, then price the
worst allowed residual for both worlds.

#### Disposition and reproduction

**Do not ratify on the parallel trials alone.** Historical follow-up
before the household and resource decisions; see [current readiness](#ratification-readiness):

1. **Reader.** Keep the compact ordered point candidate, not the
   two-query or unpriced range alternative. The smallest discriminator
   is a certificate for that exact program **and** the cold loader
   on this one linked build. Obtain matching packaged compiler source
   and build options under separate authority if not available offline,
   or establish an equivalent independently checkable bound. Prove the
   reachable statistics family under generation custody (including
   stale legitimate ANALYZE), or change the index/program so those
   states cannot introduce a scan. Do not select only databases with
   favorable statistics. Tighten the execution terms before attempting
   full admission; never grant a discount based on hidden occupancy.
2. **Writer.** Put an exact, bounded roster key/length projection in
   front of every planner path; prove the projection and dependent
   lookups under stale as well as refreshed statistics. Derive a
   pooled byte/page and lock/unwind envelope before asking Caleb to
   choose a live operating allowance. No product threshold is
   justified now. Keep the chosen net 100 active-head validation at
   plan and locked apply, including pending starts and valid swaps.
   Review old excess separately under explicit authority only.
3. **Both before design ratification.** Stage reservations by public
   request and already-authorized drivers, reserving overflow, independent
   changed-authority release, and cleanup before each spend. Cover
   every valid bind family and profile of §7.2, including optional
   denial/cancellation, owner/neighbor misses, complete dependency
   revalidation, mixed write commands, nonparticipants, canonical
   lineage, epoch bypass and recovery. No complete price exists yet,
   hence **no certified admission edge**; retest both pages there.
   Reuse the earlier [generation](#generation-integrity-trial) and
   [prior checks](#remaining-proof-and-handoff) as partial evidence,
   not substitutes. Only **after** design approval qualify the actual
   packaged routes, process isolation, upgrades, crash, restore,
   replay and release. Keep 0.17.0 held.

Repeat via [the isolation recipe](#repeat-the-readiness-trials) using
gate / mode pairs `cold_envelope` / `cold-envelope`,
`read_envelope` / `read-envelope`, `point_envelope` / `point-envelope`,
`seam_envelope` / `seam-envelope`, `write_envelope` / `write-envelope`
(includes recovery). Use one private scratch archive per run. Captured
digests pin that run, not the edited draft; compare catalog and library.
Verify with the same 121 focused tests as the fixed-inventory trial
(117 subtests), Ruff and format on the twelve touched lab scripts,
diff and relative-reference checks. No change to product behavior.
