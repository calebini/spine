# Spine Backlog

Last updated: 2027-01-01

This is the single work queue for Spine development. The
[implementation plan](IMPLEMENTATION_PLAN.md) explains roadmap direction and delivery
history; [specs](../specs/README.md) and [contracts](../contracts/) remain authoritative
for behavior. An entry here does not accept a draft contract or authorize deployment.

## How to use this backlog

Focus on concrete items the operator brings to the backlog. Do not prescribe or
start gap analyses, general evidence reviews, or qualification campaigns unless the
operator requests them. Existing roadmap-derived entries are retained as candidates,
not selected work or automatic priorities. Dependencies and relevant verification
requirements still apply when a concrete task is selected.

- **Ready:** the stated task is bounded and can begin; this can be a preparation or
  design task without implying its eventual runtime feature is ready.
- **Needs decision:** scope or contract choices must be settled before implementation.
- **In progress:** record the responsible person or agent and current evidence here.
- **Blocked:** record the unmet dependency or external condition and how to clear it.
- **Done:** acceptance criteria are met and completion evidence is linked.
- **Deferred:** retained for later; no work or review is scheduled until the operator
  explicitly reactivates it.
- **Closed — withdrawn:** removed from planned work by the operator; does not claim
  implementation or verification was completed.

Keep each task's status in its entry, not in duplicate roadmap checklists. Keep IDs
stable when reordering. Split near-term initiatives into independently verifiable
outcomes; leave later horizons coarse. Before promoting a horizon, define its scope,
dependencies, acceptance criteria, and required decisions. When finishing a task,
record evidence and move it to Completed. Update affected orientation and contract
status labels in the same change. Routine task updates do not change spec authority.

## Release blockers

### SPINE-112 — Calendar reads fail as accessible history grows

**Status:** Pivoted to plain-SQLite Calendar v2 Lite via
[ADR 0009](../specs/decisions/0009-calendar-range-plain-sqlite.md) (2027-01-01).
Implemented on branch `calendar-v2-lite`: Schema 26 derived calendar indexes
(`calendar_item`, `calendar_zone_set`, `calendar_cover`, `calendar_neighbor`),
synchronous `LedgerConnection` posting maintenance + `rebuild_calendar_index`,
single-snapshot plain-`sqlite3` `src/spine/calendar/` service with stateless HMAC
`cal2` pagination, and `/api/application/calendar/v2/{capabilities,range}` wired in
`src/spine/web/http.py` (unreleased v1 calendar routes retired). The prior native
`ctypes` SQLite and Stage Ops custody work is preserved at Git tag
`archive/spine-112-native-v2`. See [application-calendar.md](../specs/application-calendar.md).

**Successor machine contracts (2026-12-26):** Design ratification recorded in
`0a0f7f2`. [Calendar v2](../specs/application-calendar-v2-contracts.md)
and [mandatory ownership](../specs/mandatory-item-ownership-contracts.md)
are separate source-only candidates. Local checks cover wire validation,
placement, cross-page cursor and digest vectors, permission and capacity
witnesses, typed owner scope, replay identity and private cutover evidence.
Selected calendar, declaration, independent-read, timezone and ownership
regressions after corrections: 192 passed, 803 subtests passed. These are local results,
not an external verdict or evidence of successor runtime behavior.

**Review disposition:** Ready for human machine-contract ratification
together with the pending range and storage clarifications.
Three initial bounded reviews required revision (design 5 major; reads 7 major/2 minor;
ownership 4 major/2 minor). Patched all 20. Design buildability recheck
left one proof-vs-bytes ordering question. After optional work admission,
required disclosure proofs precede standalone byte refusal. The final read
consistency recheck included that residual F-04 and passed; the ownership
consistency recheck also passed. The final F-04-only buildability recheck
passed on 2026-12-26 (seven verified inputs, boundary preserved, zero
findings). Report: `whetstone_runs/calendar-v2-design-003/buildability/change_audit/change_audit_report.md`.
These are bounded checks, not convergence. Local Whetstone evidence:
`whetstone_runs/calendar-v2-{design,read,ownership}-{001,002}/`,
stable 0.4.0, configured GPT-6.2 Sol/medium.
No live allowance, migration, runtime change or release approval.

**[Current readiness assessment](design-notes/calendar-read-scalability.md#ratification-readiness)**
is the review entry point. The observations below are chronological;
later trials supersede earlier diagnoses only for the cases retested.

**[Design candidate 1](design-notes/calendar-read-scalability.md#design-closure-trial)
(2026-12-25): ready for human design ratification, not ratified.**
Combined disposable target: 39 household pages, including the dense
month at 42,330 core steps; paired hidden starts served or refused
identically at the experimental reservation edge. Five authorized
membership replays fit their reservations, with pooled refusal,
interruption and checkpoint controls. 275 tests and 830 subtests passed.
Review range, storage, mandatory ownership and managed inventory together.
No live budget, successor contracts, implementation or release approval.

**[Writer safety and recovery](design-notes/calendar-read-scalability.md#writer-safety-and-recovery-trial)
(2026-12-25, draft and disposable lab):** The isolated linked target
passed the 100-head swap with unchanged callback counts at +1,000 ended
rows, controlled refusals, busy/interrupt/page-full rollback, replay and
withdrawn reconstruction. A swap's receipt required 1,710 vs 1,642
guarded bytes for apply: reserve resolution separately. 220 tests and
517 subtests passed. The design closure trial above follows up on
helper, propagation, receipt, wait, unwind and disk guards. No live budget,
ratification, implementation or release.

**[Split proof and combined-direction trial](design-notes/calendar-read-scalability.md#combined-direction-household-trial)
(2026-12-25, draft only):** Adopt 100 proofs for each of assembly and
release, no borrowing. Keep the 100-resource union and other ceilings.
The existing authorized owner prefix covers both directions: 800 → 480
seeks, no new index. Ten-year synthetic Cortext1 trial: all 98 entries
from 80 items across five pages with complete context, 98 proofs per phase,
42,330 core steps at peak. Hidden pressure, 99/100/101 proof edges,
stale cursors, between-snapshot revocation and optional overflow checked.
202 tests and 504 subtests passed. No successor wire or runtime change.

**[Resource governance](../specs/architecture.md#resource-governance)
(2026-12-24, draft):** Require structural bounds, operational containment
and qualification on supported workloads, not universal SQLite forecasts.
The [ten-year density comparison](design-notes/calendar-read-scalability.md#household-density-comparison)
hit the shared 100-proof stop at 32 items and refused 33. Isolated
100-per-phase trial: complete at 60; all 98 entries at 80 but links
unavailable. The decision above retains both authorization checks. No change to
shared contracts, deployed limits or the [§7.2 hold](../specs/application-calendar-storage.md#72-remaining-proof-gate).

**[Family scope](design-notes/calendar-read-scalability.md#family-release-proposal)
(2026-12-24, both decisions selected for the draft):** Target five/ten
years of household history. Keep structural bounds and feasibility before
design approval; require exact packaged certification before activation.
Classify roster maintenance by operation. No ratification, runtime or budget change.

**[Targeted household trial](design-notes/calendar-read-scalability.md#household-acceptance-trial)
(2026-12-24):** 26 isolated Cortext1 requests and 24 local controls
passed. 44 / 48 entries with 0, 1,200 and 2,400 older records retained
88 / 96 proofs and 260 / 300 neighbor probes. Peak pressure: 34,030
measured core; hidden edges and tied starts did not change results or
availability. Stale roster projection stayed flat; individual, atomic
swap and forced maintenance checks passed in the v4 lab. Samples only,
not the complete matrix or §7.2 reservation. 121 focused tests passed.

**Evidence:** With the same 30 visible group activities and one link,
16 older items made links unavailable when people were also requested.
At 19 older items even the basic month returned HTTP 503. See the
[assessment and measurements](design-notes/calendar-read-scalability.md).

**Design progress (2026-12-20):** Supersession checkpoint `34dcca3`.
[Storage and indexing draft](../specs/application-calendar-storage.md)
covers range and neighbor seeks, writer obligations, adoption, recovery
and verification. No storage change or new performance result.

**Query experiment complete (2026-12-23):** [Probes, evidence and limits](design-notes/calendar-read-scalability.md#query-experiment-2026-12-23).
Reproduced v1 +16/+19. Fixed-month range/neighbor work stayed flat through
1,000 items on the tested paths. After ANALYZE, cold opens exposed a
private-only capacity difference. Two fresh transactions on one private
connection passed this control, not a general proof. Grant transitions
can exceed the core budget with no effective grants. Close the
[remaining SQL proof gate](../specs/application-calendar-storage.md#72-remaining-proof-gate)
before ratification. No runtime change or release clearance.

**Linked context selected (2026-12-23):** [Assessment](design-notes/calendar-read-scalability.md#projects-and-collections-calendar-v2-assessment)
incorporated into the [v2 draft](../specs/application-calendar-scalability.md#linked-endpoint-kinds).
Only events and tasks can be roots. Authorized project/collection endpoints
require explicit null detail status. Include the two-absent-detail summary
path in the SQL proof and successor fixtures. Integrated qualification remains open.

**Ownership direction selected (2026-12-23):** [Require an owner at creation](../specs/mandatory-item-ownership.md)
on every writer, including local CLI. [One offline cutover](../specs/application-calendar-storage.md#5-ownership-cutover)
assigns existing unowned items using explicit operator mappings before
building the indexes. No ongoing first-adoption job or publication key.
Draft only: no owner assignments, migration approval or runtime changes.

**Neighbor cost recheck complete (2026-12-23):** [Disposable evidence](design-notes/calendar-read-scalability.md#owned-neighbor-recheck).
The four-key owner seek fits 10 fixed + 14 per key + 9 per hit on the
checked SQLite programs. Forty fixed-calendar runs through 1,000 items,
6,000 native cases, pressure controls and 6,400 isolated summary cases
passed. Keep the two private status columns separate until validation;
the previous CASE masked stray detail. No release clearance.

**Read plan selected (2026-12-23):** [One private connection per request](../specs/application-calendar-storage.md#request-lifetime),
two independently admitted transactions. [Bound grant lookup work](../specs/application-calendar-storage.md#bounded-item-grants)
across the subject and direct groups. Proposed expiry indexes skip old
grants; count remaining rows before filtering, not just effective matches.
No new sharing quota or permission subsystem.
Draft only; prior measurements do not qualify the combined plan.

**Connection and grant validation (2026-12-23):** [Disposable results](design-notes/calendar-read-scalability.md#connection-and-grant-validation).
All 40 fixed-month requests passed through 1,000 items. **Privacy gate
failed:** five versus six future shares flipped the 40-root case from a
page to 503 without changing rights or deadline. Ordered per-grantee
starts moved the failure to 44 roots. Private links alone could also
exhaust the core budget after ANALYZE at nine owner keys. No ratification.

**Snapshot and disclosure draft rechecked (2026-12-24):** Apply the
[architectural doctrine](../specs/architecture.md#who-owns-each-guarantee):
one bounded assembly, fresh targeted release checks, result-scoped
continuation, no owner change stamps, and only primary location, people
and links as optional launch context. [Disposable results](design-notes/calendar-read-scalability.md#snapshot-and-disclosure-recheck)
held the fixed personal and group months through 1,000 items. **Privacy
gate still fails:** the proof boundary moved to seven/eight future shares
at 40 roots and one/two winners at 46. With nine keys and 200 pending
memberships, private links alone still tipped the core VM guard. No
ratification, runtime changes or release clearance.

**Consolidated logical draft (2026-12-24):** [Calendar v2](../specs/application-calendar-scalability.md)
now defines the range, wire requirements and acceptance cases without
inheriting v1. The [reuse inventory](IMPLEMENTATION_PLAN.md#calendar-v2-reuse-and-replacement)
separates reusable backend work from historical CAL1–5 instructions.
The two privacy failures above remain open; no new performance evidence.

**[Option B experiment](design-notes/calendar-read-scalability.md#option-b-permission-experiment)
(2026-12-24):** Disposable transactional eligibility postings separate
current rights from the next deadline. Reproduced both prior failures;
46/40-root pairs now hold at 98/86 proofs. Of 150 new requests, controls
still expose a D-02 cursor difference at a fixed aggregate deadline and
an 11-key statistics-dependent VM refusal without adding private links.
Candidate only; no change to limits, proof semantics or rollout hold.

**[Option B setup and paging](design-notes/calendar-read-scalability.md#setup-and-paging-follow-up)
(2026-12-24):** Offline controls reproduced the 11-key failure. A single
manifest scan per admission and pinned seeks moved the stock-build
failures to 18 keys (permissions) and 16 (private/opaque links).
A separate non-STAT4 reader with fixed reservations passed the tested
privacy pairs through 30 roots/19 keys, not a portable bound. First
pending membership changes D-02 evidence: stale refusal required;
unchanged evidence preserved paging. No proof change or release clearance.

**[Option B WAL reader and maintenance](design-notes/calendar-read-scalability.md#wal-reader-and-maintenance)
(2026-12-24):** With overlapping grants and four label identities the local
Python reader still refused after rejected grants (20 roots/18 keys) or
private links (20/16) alone changed statistics. The alternate build held
these pairs, not a target qualification. Synthetic atomic backfill and
seven drift checks passed; epoch alone misses bypasses and group writes
scale with fan-out. Cortext1 build not available offline. Hold remains.

**[Cortext1 system SQLite replay](design-notes/calendar-read-scalability.md#cortext1-system-sqlite-replay)
(2026-12-24):** 55 synthetic WAL SQL traces matched on system Python
3.12.3 / SQLite 3.45.1. Both pressure pairs fit; peak core 62,717.
The 20/19 diagnostic still exceeds the trial reservation. No service
access or full HTTP harness; no library change indicated. Hold remains.

**[Integrated HTTP experiment](design-notes/calendar-read-scalability.md#service-interpreter-http-experiment)
(2026-12-24):** Service Python/SQLite parity verified. Candidate v1 Flask
path with experimental Option B reads on private synthetic WAL: 154
POSTs, 132 successes and 22 expected refusals. Both pressure pairs held;
release denied revoked access and changed labels. Peak accepted core
59,747; tightest successful trial reservation 74,493/75,000. No deployed
requests, shipping v2 route or general bound. Hold remains.

**[Cost and maintenance disposition](design-notes/calendar-read-scalability.md#cost-and-maintenance-disposition)
(2026-12-24):** Offline checks complete; **both gates fail qualification**.
On the service interpreter the 450-object lab plus permission guards
fit sampled reloads (20 roots/18 keys: 63,556 core), not a final bound.
Directory and interrupt accounting, cold metadata and file replacement
need closure. Private location cliff reproduced; keyed alternative held.
Local writer probes found cross-connection and epoch bypasses; group
status still fans out by roster. No product limit, contract or runtime change.

**[Deployment compatibility check](design-notes/calendar-read-scalability.md#deployed-catalog-compatibility)
(2026-12-24):** Production 371/371 and staging 404/404 required objects
matched their respective installed manifests. No persistent extras or
observed dependency on them. Non-current files excluded; no rule change.

**[Managed schema and writer trial](design-notes/calendar-read-scalability.md#managed-schema-and-writer-experiment)
(2026-12-24):** [Successor-only inventory](../specs/STORAGE_ATOMICITY_SPEC.md#managed-operational-schema-spine-112-successor-only)
drafted; earlier compatibility preserved. Persistent lab guards caught
tested stale and absent writers. On isolated Cortext1 WAL with receipt
indexes, group deactivation held at 1,264 steps through 1,000 members
without roster updates. **Read gate fails:** 77 → 78 inactive groups for
one caller changed both pages from 74,814 core steps to 503 at unchanged
rights/deadline. Cleanup reached 75,019. No ratification or runtime change.

**[SPINE-112 group maintenance notice](../specs/application-calendar-storage.md#spine-112-group-maintenance-notice)
(2026-12-24):** Captured conditional requirements and acceptance cases:
immediate actionable plan/refusal feedback with apply recheck; a durable,
private, retry-safe operator signal usable by Pulse for an actual
unattended block. No plan or read alerts. The later family decision
selects operation classes, not a threshold. Format and activation remain
open; 78 inactive groups was a read regression.

**[Precomputed membership eligibility](design-notes/calendar-read-scalability.md#precomputed-membership-eligibility)
(2026-12-24):** Isolated target replay held both pages at 56,340 core
steps (57,510 after ANALYZE), 86 proofs, through 1,000 inactive groups.
Incremental member postings, atomic group updates and bounded refusal
passed the trial. Existing provisioning separately allowed 100 → 101
active heads then refused revoke. The trial considered a dynamic cutoff;
the later family decision uses operation classes instead. Hold remains.

**[Provisioning boundary and automatic work decision](design-notes/calendar-read-scalability.md#provisioning-boundary-and-automatic-work-decision)
(2026-12-24):** Isolated Cortext1 confirmed v1–v4 allowed 100 → 101 then
blocked even revoke; v1 reached 199. Net-batch prevention passed. Limited
reduction cannot repair every excess. v3/v4 unchanged-role first adoption
also passed plan but failed apply. One shared posting allowance worked
across two adoptions; status refusal stayed at 220 apply callbacks at
100 and 1,000 heads, excluding setup. No production cutoff or rollout.

**Readiness investigation (2026-12-24): not ready at that checkpoint.** On isolated
target WAL, exact pair seeks removed a second, independent 100/101
directory-row paging cliff. A schema-change control cost 75,007 even
on refusal; an early tripwire caught that case, not replacement in
general. Writer probes corrected first-adoption prediction in the lab
and exposed invalid canonical states that a posting audit alone missed.
Equal VM counts did not bound WAL. No approved cutoff or policy change.

**[Generation check](design-notes/calendar-read-scalability.md#generation-integrity-trial)
(2026-12-24):** Cooperating processes excluded maintenance through
rollback and physical close, including SQLITE_BUSY, on synthetic
Cortext1 WAL. Replacement needs a cursor fence as well as a new
ticket. Refreshed pressure pair: 66,723 / 67,055 core on both pages.
Partial opcode bounds only; no custody, policy or release clearance.

**Planner decision (Caleb, 2026-12-24; design only):** At plan and
locked apply, validate the net final set of each affected group against
the current 100 active-head capacity, including pending starts. Preserve
valid swaps, owner, authority and replay checks. Review existing excess
offline only with explicit authority, never automatically trim, revoke
or repair. Defer larger online rosters. Not a quota or maintenance trigger.

**[Fixed inventory cost check](design-notes/calendar-read-scalability.md#fixed-inventory-cost-trial)
(2026-12-24):** Count current directory memberships in addition to
label proofs. The earlier generation control needs 138, not 100.
Stale ANALYZE could turn a named index into a scan. Two-sided
directory seeks passed the isolated target trials (64 successful
pages, 11 expected refusals). At 100 proofs, 1 vs 1,001 concentrated
future starts cost 65,661 vs 65,937 core after refresh. Conditional
subtotals only; 48,720 reserved for the counted programs leaves
26,280 for all unproved terms in that fixture, not a full price.
Two full-group adoptions needed
one pooled allowance; identical callbacks did not bound WAL growth.
Keep design unratified and 0.17.0 held.

**[Parallel cost gates](design-notes/calendar-read-scalability.md#parallel-cost-gates)
(2026-12-24):** Same target inventory, separate synthetic WAL trials.
Distributed future starts split availability for the two-range reader
at the diagnostic guard. The compact point pilot served both pages
through 19 labels and 100 proofs (68,639 vs 70,517 core). Its partial
price plus measured residual still projects 75,137 vs 74,711: no safe
reservation. Stale roster reads scanned ended history; a 1,632-credit
paired adoption spent 140,112 vs 185,432 WAL bytes at identical callback
counts. Interrupted seal left 177,192 bytes but no commit. Both gates
were open then. No automatic maintenance cutoff, ratification or rollout.

**Next:** Define and review the machine package for the [ratified design](design-notes/calendar-read-scalability.md#ratification-readiness).
Prepare [successor machine contracts and
fixtures](../specs/application-calendar-scalability.md#8-contract-transition-and-release-evidence).
Before activation qualify the exact package under [§7.2](../specs/application-calendar-storage.md#72-remaining-proof-gate).
Do not treat a higher ceiling or smaller client pages as the fix.

**Clear when:** Permanent personal and group regressions pass with the same
30 visible items, assignment and link through 1,000 accessible items.
Demonstrate bounded work as unrelated history grows, including the private
history control. Prove atomic ownership across writers, complete offline
mapping, rollback and old-writer refusal. Verify overlap, recurrence, unplaced items, fresh access
checks, privacy and pagination against the
[v2 release criteria](../specs/application-calendar-scalability.md#gates-before-activation).
[Kinflow adoption](IMPLEMENTATION_PLAN.md#kinflow-adoption-gate) is a separate check.

## Selected internal architecture work

### SPINE-096 — Assess internal architecture before continuing recurring tasks

**Status:** Done — assessment and proposed refactoring sequence recorded (2026-11-11).
**Operator direction:** Pause further R2/R3 implementation. Preserve the uncommitted
R2 admission/read continuation and unrelated `AGENTS.md` edits; no runtime refactor,
commit, push, migration, deployment or Whetstone run is authorized by this task.
**Evidence:** [Internal architecture assessment](design-notes/internal-architecture-assessment-2026-11-11.md)
traces CLI/HTTP/worker, mutation/copy-forward, reconciliation, permissions, replay,
notification rendering/attempt and finalizer paths. Read-only AST inspection covered
162 Python modules and confirmed the existing 27-entry item-writer inventory and
single item-version SQL insertion owner. No runtime suite or ledger was invoked.
**Recommendation:** Scoped internal application-layer restructuring through targeted
extractions, retaining the ledger/domain/identity/transaction/attempt foundations.
The operator selected the near-term direction and authorized its focused specification
under SPINE-097; the report remains rationale, not an accepted runtime contract.
Deferred resilience work remains deferred; historical completion evidence below is
unchanged.
**Next:** The reviewed design is ratified; RF0/RF1 is selected under SPINE-099.
No automatic R2/R3 resumption.

### SPINE-097 — Specify shared internal operations and mutation boundaries

**Status:** Done — focused draft and local specification checks complete (2026-11-11).
The SPINE-098 bounded review passed; the operator ratified v1.0 on 2026-11-11.
Runtime conformance remains pending; RF0/RF1 is selected under SPINE-099.
**Operator direction:** Proceed with the near-term priorities through a focused internal
specification first. Preserve public contracts and the paused R2 work; later cleanup
remains demand-driven rather than an implementation prerequisite.
**Scope:** [Internal application operations](../specs/internal-application-operations.md)
defines shared scheduling/binding/notification operations, explicit authority/identity/
budget inputs, complete item-change ownership, SQL/Python rollback participation and
the synchronous propagation seam. Architecture/storage delegation and the normative
index are amended minimally; feature owners retain behavior and persistence authority.
**Acceptance:** Consistent draft with concrete preservation/verification gates, intact
links and diff hygiene; no runtime, test, machine-contract or schema changes and no
unrelated working-tree edits. This is drafting completion, not ratification or runtime
proof. RF0–RF2 precede explicit R2 resumption; RF3 precedes R3 integration. Original
recurring-task exit requirements and R4-only public activation remain intact.
**Verification:** Seven documentation tests pass. Local validation checked 488 link
targets and 37 heading fragments across the affected documents plus root README;
tracked and new-file diff hygiene pass. A SHA-256 comparison with the starting
worktree found only the five intended specification/index/tracking edits and the
new leaf. Existing R2 runtime/test/docs changes, the assessment and unrelated
`AGENTS.md` changes are byte-preserved. No runtime suite, ledger, external audit,
commit or push was invoked.
**Checkpoint:** Specification, assessment and related tracking committed as `60e025e`;
R2 continuation/runtime/test evidence and unrelated `AGENTS.md` edits were excluded.
**Ratification:** Accepted v1.0 changes status/delegation only, preserving the reviewed
requirements and existing public contracts. The operator requested a design commit
before RF0/RF1 implementation; RF2/RF3 and recurring R2/R3 remain separately gated.
**Next:** Execute the selected RF0/RF1 work under SPINE-099. Concrete operation/type
granularity remains an implementation design check, not a new product decision.

### SPINE-098 — Review internal operations for buildability and preservation

**Status:** Done — approved bounded review reports `pass`, `boundary_preserved=true`,
zero blockers, majors, minors or nits (2026-11-11). No Editor or source mutation.
**Scope:** One reviewer-only `audit-change` using the real built-in `buildability`
profile, explicit preservation objectives and Codex `gpt-6.1-sol` at medium reasoning.
Targets are the new internal-operation leaf and its architecture/storage delegations;
other features are preservation references, not whole-feature redesign targets.
**Package:** [Audit notes](../whetstone_runs/internal-application-operations-audit-001/audit-notes.md)
and [exact prepared inputs](../whetstone_runs/internal-application-operations-audit-001/prepared-inputs.json)
bind 18 full inputs: 15 current specifications, one explanatory assessment and two
exact pre-amendment parent baselines. Source checkpoint `60e025e`; baseline `e540a91`.
The rendered prompt is 678,398 characters / 678,624 UTF-8 bytes, including the notes
and built-in reviewer/profile guidance. The complete raw input package is hash-bound.
**Preparation evidence:** Stable Whetstone `0.1.0` at
`6e19fe3e72dedda50a372781a43c08e5d7e7480a`, Codex CLI `0.167.0-alpha.3.2`, the
medium-reasoning adapter and exact source/note/prompt hashes pass local verification.
The launcher defaults to verify-only and refuses live execution without approval
bound to the manifest/notes; no automatic retry or model fallback. JSON/launcher syntax
checks pass. This is neither preservation-enforced editing nor a convergence run.
**Authorization:** The operator approved the exact 18 inputs, notes, built-in context
and generated copies to the configured Codex Reviewer using GPT-6.1 Sol/medium.
Manifest/notes approval hashes are recorded in the run's authorization and status.
**Result:** [Persisted report](../whetstone_runs/internal-application-operations-audit-001/change_audit/change_audit_report.md)
and [feedback](../whetstone_runs/internal-application-operations-audit-001/change_audit/change_audit_feedback.json)
contain no in-scope or out-of-scope findings. The one approved pass exited zero.
Post-run verification confirms all source/note/prompt/runtime pins unchanged and
the persisted brief/manifest/feedback/report schema and hash correspondence.
Launch metadata selects GPT-6.1 Sol and the pinned adapter sets medium reasoning;
the reviewer's matching model label is self-description, not independent attestation.
This is a bounded design assessment, not convergence or proven runtime equivalence.
**Next:** No patch was requested by this review. The operator subsequently ratified
the design and selected RF0/RF1 under SPINE-099. Preserve all original feature gates;
R2/R3 remain paused. No runtime work, ledger access, migration, deployment, commit or
push was performed by the review itself.

### SPINE-099 — RF0/RF1: preserve baseline and extract shared operations

**Status:** Done — RF0 baseline and selected RF1 extraction verified (2026-11-11);
final response-sizing increment committed as `9e50c1c`. The operator subsequently
selected RF2 under SPINE-100; recurring R2/R3 remain paused.
**Scope:** Preserve and identify the exact dirty-tree baseline, characterize selected
ordinary schedule/binding and recurring callers, then extract shared helpers into
their domain/persistence/service owners. Keep exact family error/replay/receipt and
identity behavior; add a no-new reverse-dependency/private-command-call ratchet.
**Acceptance:** IO-01/02 and applicable IO-06/08: shared callers exercise the same
operations, extraction adds no child commands/commits/sends, touched behavior and
historical evidence remain equivalent, focused and full regression checks pass.
RF1 closes only when R2 services no longer call command internals; intermediate
checkpoints must name remaining dependencies rather than claim complete conformance.
**Checkpoint:** Ratification committed as `01d5fc9`, excluding the existing R2 and
`AGENTS.md` changes. [RF0/first RF1 evidence](design-notes/internal-operations-rf0-rf1.md)
records exact source hashes, 29 pre-extraction fixed-input witnesses, the original
82-test baseline and a counted helper/caller inventory. The first runtime increment
extracts shared route resolution, scalar checks, keyed catalog reads, current-item
hydration and binding revision/provenance facts; ordinary and recurring callers use
the same owners. Scheduler exports remain compatible without eager command loading.
**Verification:** Focused ordinary/binding/R2 selection passes 84 tests; eight new
RF0/RF1 tests pass. Strict typing of seven shared-boundary modules, focused Ruff,
20 documentation/declaration/frozen-web/boundary tests and diff hygiene pass.
Full regression passes **1,410 tests, OK (one skipped)** in 375.428 seconds using the
installed pinned Tickerd v1, without the incompatible sibling development override.
All 381 local documentation targets resolve. Public artifacts and the seven
pre-existing R2/AGENTS files are hash-preserved. The first increment was committed
as `02bfb03`, excluding those pre-existing changes and their tracking hunks.
**RF1 continuation:** Shared policy create/update/disable preparation and read-only
work classification now have lower owners; recurring callers no longer borrow those
command helpers. Four fixed-output policy witnesses from `02bfb03` cover creation,
copy-forward, explicit empty clear and disable, including IDs and preimages. The
dependency ratchet is reduced without permitting new reverse calls. Focused update/
binding/recurring/lineage checks pass 67 tests, nine operation tests pass, and the two
new owners pass strict typing. Full regression passes **1,410 tests, one skipped**
in 364.845 seconds; the newly added policy witness also passes in the separate
23-test documentation/frozen-contract/operation selection. All 382 local links and
diff hygiene pass. This continuation is
committed as `f9fd18a` and does not complete RF1.
**Materialization continuation:** Successor work composition now lives in a shared
service; target/range/time calculations are pure core helpers and SQL lookups stay
in the ledger layer. Timed binding resolution is shared without command imports.
Recurring child/reconcile services no longer import command-core or temporal-binding
command modules. The exact dependency ratchet shrinks again. Two new tests cover
no-op mode, deduplication and caller rollback. A disposable differential run against
`f9fd18a` matches complete results and SQL dumps. The selected 77-test suite and
strict typing of four shared modules pass; full regression passes **1,413 tests,
one skipped**, 369.823 seconds. The final 25-test documentation/frozen-contract/
operation selection, Ruff, diff hygiene and 383 link targets pass. This
continuation was committed as `25ebada`; public contracts and pre-existing R2 edits are preserved.
**Runtime/catalog continuation:** Shared recurring cursor/time/error primitives,
keyed receipt decoding and recurring catalog/read helpers now have lower owners.
Two previously dirty command modules use forwarding aliases; fixed witnesses confirm
all 36 original function/class bodies at their retained/extracted owners, including
unchanged R2 admission/read behavior. Five untouched pre-existing files remain
byte-identical. The corrected focused suite passes **91 tests**; final documentation/
declarations/frozen-web/operation selection passes **30 tests**, strict typing and
Ruff pass, and all 385 local links resolve. Full regression passes **1,418 tests,
OK (one skipped)** in 361.648 seconds with installed pinned Tickerd v1. Known
non-failing capacity-limit and timezone-compatibility diagnostics appeared.
The operator selected this continuation for checkpointing. The overlapping R2
admission/read changes remain excluded; their cursor-generation validation change
is preserved unstaged at its extracted core owner. The body witness records both
complete baselines so the refactor commit does not require the dirty R2 continuation.
The exact staged tree passed **78 focused tests**, 28.937 seconds, in a disposable
index export with no R2 dirty overlay; staged mixed-file lint and diff hygiene pass.
The sole remaining recurring command dependency is exact response-size projection
inside reconciliation. No R2 functional resumption or response-contract change.
**Response-sizing continuation:** Complete. The command now supplies a required,
typed sizing capability; final envelope/receipt ownership stays in commands.
All recurring-task services have zero command imports/calls. Four twice-captured
pre-change response/page/replay/ledger witnesses match. Exact byte boundaries,
failure rollback, required-capability and admission/replay guards have tests.
The 97-test focused suite, strict typing and lint pass. The refactor-only clean
snapshot passes 84 focused tests; final documentation/frozen-contract/operation
checks pass 36 tests and all 389 local links resolve. Full regression passes
**1,424 tests, OK (one skipped)** in 384.057 seconds. The known non-failing
capacity-limit trace and timezone-compatibility diagnostics appeared.
No RF2/RF3 or functional R2 resumption.
**RF1 exit:** IO-01/02 and applicable IO-06/08 evidence is complete for the selected
extraction. The dependency ratchet retains only explicitly unselected non-recurring
exceptions. This is not complete conformance to the RF2/RF3 portions of the spec.
**Next:** RF2 complete mutation/state ownership is explicitly selected under
SPINE-100. No functional recurring R2/R3 resumption is implied.
The [next-slice brief](design-notes/internal-operations-rf0-rf1.md#next-slice-response-sizing-capability)
is implemented and verified at operator direction: response assembly stays in commands;
a required, narrow sizing capability supplies exact normal/dry-run envelope bytes.
Boundary-sized pagination, rollback and the final recurring command-edge removal
are verified. That increment did not start RF2/RF3 or perform public activation,
migration, push or deployment; RF2 was selected separately below.

### SPINE-100 — RF2: complete item-change and transaction/page-state ownership

**Status:** Done — selected RF2 state/composition gates verified (2026-11-11).
Transaction-state ownership is committed as `7423052`; recurring-page ownership
as `07fc937`. Complete create/change/restore composition is verified and included
in this RF2 composition checkpoint.
Existing R2 admission/read and `AGENTS.md` edits remain preserved.
**Scope:** Implement §§5–6 of the accepted internal-operations contract in bounded
increments. First centralize the closed transaction mutation state and migrate its
consumers; then own recurring page checkpoints and complete item-change composition.
Keep feature enablement/allocation guards connection-owned, finalizers ordered
recurring → rendering → facets, and existing SQL, receipt and budget semantics intact.
**Acceptance:** IO-03–06 and IO-08: real fault/rollback/interrupt/finalizer tests,
complete supporting-set preservation, non-refundable proof accounting, protected
admission/replay, exact baseline witnesses, typed boundaries and full regression.
The first state-owner increment alone does not close RF2. No new public command,
schema migration, automatic recurring generation, RF3 or functional R2 resumption.
**First increment:** Implemented the typed, closed transaction-state owner and
migrated all thirteen former connection tracker fields and their runtime consumers.
Component registration drives checkpoint/restore/reset/finalization; deep rollback
keeps accepted prior units and clears interrupted/failed transactions. The same
95-test baseline passes before/after, and the isolated HEAD-plus-RF2 snapshot without
the older dirty R2 continuation passes **106 tests** (36.451 seconds). Eleven new
state tests plus twelve RF1 boundary/body checks pass; 24 documentation/declaration/
preservation checks, strict typing and lint pass. Full regression passes **1,435
tests, OK (one skipped)** in 392.707 seconds with installed pinned Tickerd v1.
Known non-failing capacity-limit/timezone diagnostics appeared. All 456 local link
targets and 36 cross-document heading fragments resolve; diff hygiene passes.
**Evidence/next:** [RF2 state/composition evidence and gate map](design-notes/internal-operations-rf2.md).
The final composition checkpoint is committed as `07e097d`. The operator then
explicitly resumed admission/read work under SPINE-093 on 2026-11-12; RF3
propagation and the original functional gates remain before R3.
No push or deployment.
**Page-state continuation:** Implemented one typed owner for rollbackable page data
and retained SQL/Python unit checkpoints. Final projections use the same paired
trial boundary; LIFO closure and recovery-path exceptions cannot strand entered
units. Proof/hop/time consumption remains outside rollback. The 51-test before/after
page selection and unchanged complete RF1 response/ledger witnesses pass. Twelve
new page regressions plus twelve boundary/body checks pass, as do strict typing,
lint, and 24 documentation/declaration/preservation tests. The clean HEAD-plus-page
snapshot excluding older R2 edits passes **61 tests**, 26.330 seconds. All 444
checked local links and 40 heading fragments resolve. Full regression passes
**1,447 tests, OK (one skipped)** in 373.476 seconds with installed pinned Tickerd v1;
known non-failing capacity-limit and timezone diagnostics appeared. The continuation
is committed as `07fc937`; by itself it did not close full RF2 composition.
**Complete composition:** Separate typed create/change/restore inputs and evidence
replace whole-page/request/context child inputs. Explicit local authority and the
owned transaction are required; private allocator assemblies preserve SQL order,
supporting sets, histories, policies/presentations and selected work. The page owns
the same source/assignment/generation unit and outer receipt. Restoration pins actual
predecessor choices; work overflow cannot become prefix success. The internal facet
producer inventory names the new private allocator callsite exactly.
The 80-test before/after baseline, 102-test focused continuation, 26-test final
child/page/witness selection and 104-test isolated refactor-only selection pass.
Seven new lifecycle envelope/SQL witnesses match committed `07fc937`; no RF0/RF1
goldens changed. Both real facet/people writer matrices pass (four tests locally
and in the isolated snapshot); 36 documentation/declaration/policy-lineage/permission
checks pass. Strict typing, focused lint, 454 local links/40 fragments, preserved
pre-existing hashes and diff hygiene pass. After correcting the sole first-run
inventory mismatch, full regression passes **1,461 tests, OK (one skipped)**,
366.240 seconds, with installed pinned Tickerd v1 and only the known non-failing
capacity-limit/timezone diagnostics. IO-03–06 and IO-08 are closed for the selected
RF2 scope. No public contracts, persistent schema, agent workflow or activation changed.

### SPINE-101 — RF3: synchronous mutation-effect propagation

**Status:** Done (2026-11-13) — all five RF3 increments implemented and verified;
the final item/policy increment is committed as `7e3983d`. R3 is now selected
separately under SPINE-094. Manual R2 was committed as `7f35d68` before RF3 selection.
**Scope:** Implement Section 7 of the accepted internal-application-operations
contract: closed writer/effect inventory, exact transaction-local effects and one
application propagation owner for existing consequences. Preserve trigger/finalizer
ownership, identities, receipts, work modes and public activation boundaries.
**First increment:** Establish the typed seam and required propagation for all
existing binding create/revision/retirement composers, including direct binding
commands and recurring child operations. Catalog increments stay once per existing
logical operation. Missing propagation must abort rather than defer repair.
Inventory the remaining item/recurrence/relation/owner/policy consequences explicitly;
do not claim this first increment closes RF3 or add R3 dirty queues.
**Acceptance:** IO-07/08: exact pre/post evidence, caller inventory and bypass
guards; no-op/replay add nothing, nested rollback restores SQL/Python state,
duplicate/missing propagation fails closed, existing freshness tests and full suite
pass. Preserve both unrelated edits. No push, public activation or deployment.
**Progress/evidence:** The first binding increment is implemented, verified and
committed as `0135a68`; see [writer inventory and verification](design-notes/internal-operations-rf3.md).
Thirteen new propagation regressions cover exact evidence, bypass/duplicate
rejection, budget-preserving capture, no-op/replay and transactional rollback.
Full regression passes **1,548 tests, OK (one skipped)**, 415.285 seconds. Focused
selections, seven-module typing, lint, frozen witnesses/web copies and links pass.
The legacy command-module typing check retains the same 37 diagnostics as HEAD;
it is not claimed clean. Both unrelated files remain unchanged.
**Second increment (committed as `a4b3790`):** Ownership propagation across recurring child creation, both
protected schedule-create paths and explicit item adoption. Preserve local
pre-reservation, configured post-history advancement and provisioning's existing
whole-batch epoch owner; no inferred access grants or new bootstrap behavior.
Eleven owner regressions plus one exact baseline witness pass; six response/ledger
digests match `0135a68`. Full regression passes **1,560 tests, OK (one skipped)**,
424.062 seconds. Focused checks, seven-module typing, changed-file lint, links and
diff hygiene pass. Both unrelated files remain unchanged.
**Third increment (committed as `5a212a6`):** Relation-create effects for the direct command, ordinary related
tasks and recurring children. Preserve the standalone ledger helper's existing
local transaction and the existing audit-trigger-owned conditional catalog bump.
No relation update/retirement API, new catalog consequence or R3 work is added.
Ten new regressions and one six-case exact baseline witness pass. Full regression:
**1,571 tests, OK (one skipped)**, 410.083 seconds. Six-module typing, changed-file
lint, 21 dependency/documentation/declaration/web-sync tests, 388 links and diff
hygiene pass. The existing bounded recurring cases and frozen witnesses remain
unchanged; unrelated edits are preserved.
**Fourth increment (committed as `5a212a6`):** Recurrence aggregate/lineage propagation across all six native
command composers. Preserve exact immutable revisions, prospective item ordering,
existing audit-trigger ownership and bounded recurring reconciliation. No R3 or
public behavior changes.
Seven new recurrence regressions, a 17-observation baseline witness and the owner
history mismatch regression pass. Full regression: **1,580 tests, OK (one skipped)**,
446.138 seconds. Seven-module typing, changed-file lint, 388 local links and diff
hygiene pass. Existing instruction-budget limits and unrelated edits are preserved.
**Observed pre-existing issue:** Direct `recurrence.instance.add` replay after a
successful add returns `semantic_conflict` at `command_id` on both `a4b3790` and
this working tree. Recorded in RF3 evidence; not repaired under preservation scope.
**Checkpoint:** Relation and recurrence increments committed as `5a212a6`.
**Fifth increment (committed as `7e3983d`):** Complete the selected
item/policy writer inventory and route ordinary, direct-command, facet, people and
recurring item composers through the application propagation owner. Capture exact
item/policy/supporting facts, preserve copied-policy replacement and standalone
helper behavior, and retain existing audit/continuity/finalizer consequences.
Fourteen new regressions plus a 15-observation pre-extraction envelope/SQL witness
pass, along with affected writer matrices, typing, lint and synchronization checks.
Final full regression passes **1,595 tests, OK (one skipped)**, 426.649 seconds.
Verification caught and corrected a missing-presentation error-mapping regression;
both inherited rendering tests and a new propagation-loss rollback test pass without
changing expected responses. Nine-module typing, changed-file Ruff, 32 synchronization/
boundary tests, 388 local links and diff hygiene pass. IO-07/08 and RF3 are closed.
The two unrelated edits are preserved. R3 was unselected at RF3 closure and is
now separately selected under SPINE-094. No push, migration, public activation or
deployment occurred.

## Selected feature design

### SPINE-113 — Allow trusted-agent scheduling in a person's timezone

**Status:** Done — logical amendment v1.0.0 ratified 2026-12-21.
[Chat scheduling amendment](../specs/trusted-agent-timezone-scheduling.md)
to SPINE-110. [Bounded consistency review 001](../whetstone_runs/trusted-agent-timezone-scheduling-consistency-audit-001/change_audit/change_audit_report.md)
on [11 frozen inputs](../whetstone_runs/trusted-agent-timezone-scheduling-consistency-audit-001/audit-notes.md)
returned `needs_revision` (boundary preserved: false; 0 blockers, 3 majors,
0 minors). Draft v0.1.1 addresses all three with corresponding §5 cases:
immutable message/sender association across overlapping requests (§§2, 4,
CONS-001), no authority switch on explicit-zone clarification (§§3–4,
CONS-002), and no replacement ID on redelivery after expiry (§4, CONS-003).
[Focused consistency recheck 002](../whetstone_runs/trusted-agent-timezone-scheduling-consistency-audit-002/change_audit/change_audit_report.md)
passed with the boundary preserved and zero findings. Same 11 specification
paths; only the amendment changed. No remaining issues in this review scope.

Offline manifest, hashes, local links and diff hygiene checked. All 13 existing
timezone contract and 7 agent documentation tests passed; these do not test
the proposed chat behavior. No runtime activation.

**Scope:** A named agent uses its own revocable grant for one approved chat
and owner scope. Separate unverified requester attribution from authority.
Preserve trusted-local commands, management, grant administration, protected
replay and the future verified delegation boundary.

**Acceptance:** The reviewed design covers preview, creation, disclosure,
loss of authority and cutover. Machine contracts and implementation are
separate work.

**Machine contracts — v1 ratified 2026-12-21, source only:** After the design
checkpoint `e4862f5`, defined the [private adapter contract](../specs/trusted-agent-timezone-contracts.md),
[descriptor and fixture inventory](../contracts/trusted-agent-timezones.v1.json)
and [source-only checks](../tests/test_trusted_agent_timezone_contracts.py).
The confirmed and immediate examples use explicitly requested reminder delivery;
no inferred recipient or reminder-free v6 variant. All 10 new checks, 13
released timezone contract, 7 agent documentation and 2 declaration tests
passed. Focused Ruff, link, hash and diff checks passed.
[Buildability audit 001](../whetstone_runs/trusted-agent-timezone-machine-buildability-audit-001/audit-notes.md)
on 34 frozen inputs [returned `needs_revision`](../whetstone_runs/trusted-agent-timezone-machine-buildability-audit-001/change_audit/change_audit_report.md)
(boundary preserved: false; 0 blockers, 4 majors, 1 minor).

**Manual patch:** [Ordered cases](../tests/fixtures/trusted_agent_timezones/sequences.json)
cover a definite-date answer as a new origin, not confirmation (F001),
future-dated overflow and recovery (F002), observed-account revocation
through commit and release (F003), and source correlation before authorized
intent conflict (F004). [Private result checks](../tests/test_trusted_agent_timezone_results.py)
join both v6 successes and immediate persistence to the proposal and safe
response (F005). All 17 candidate and 22 existing focused tests passed;
Ruff, formatting, links and diff hygiene passed.
[Focused buildability recheck 002](../whetstone_runs/trusted-agent-timezone-machine-buildability-audit-002/audit-notes.md)
on 32 verified inputs [passed](../whetstone_runs/trusted-agent-timezone-machine-buildability-audit-002/change_audit/change_audit_report.md)
with the boundary preserved and zero residual findings in scope (F001–F005
and direct regressions). This is contract review, not runtime verification.
Ratification changes no reviewed wire shape or fixture. No implementation,
migration allocation, provisioning or activation.

**Integration:** Design `e4862f5` and contracts `48731cb` integrated against
Spine 0.17.0/schema 25 (`c6e733f`). All 39 focused tests passed on that
baseline. No runtime or schema change.

**Next:** Coordinate migration numbering before implementation; SPINE-105
uses schema 26 provisionally. Verify OpenClaw conversation isolation before
enabling any chat.

### SPINE-111 — Define the application API boundary and calendar range query

**Status:** Logical design and [machine contracts](../specs/application-calendar-contracts.md)
ratified v1.0.0 on 2026-12-12. CAL1–5 implemented in Spine 0.17.0/schema 25.
The original local checks passed, but the subsequent catalog-growth test
[blocks rollout](#spine-112--calendar-reads-fail-as-accessible-history-grows).
Calendar v1 is now predecessor evidence only; Decision 0008 remains accepted.
[Decision 0008](../specs/decisions/0008-application-api-boundary.md) covers
queries and mutations. The [first view](../specs/application-calendar-view.md)
is read-only. Build on SPINE-015 and protected people reads; preserve current
contracts and the existing Kinflow integration.

**Done when:** The reviewed design identifies the minimum self-contained
calendar result, demonstrates a bounded way to include earlier-start overlaps
and defines [acceptance cases](../specs/application-calendar-view.md#6-acceptance-examples)
for authorization, coverage, pagination and elimination of per-item calls.

**Bounded reviews (2026-12-12):** On the same 14 inputs from `d753a99`,
[structural integrity](../whetstone_runs/application-calendar-contract-audit-001/structural_integrity/change_audit/change_audit_report.md)
(6 majors) and [buildability](../whetstone_runs/application-calendar-contract-audit-001/buildability/change_audit/change_audit_report.md)
(5 majors, 2 minors) both returned `needs_revision`, boundary preserved:
false, no blockers. Both flagged linked-context overflow across page sizes
(F03/06) and equal-bound due windows (F06/05).

**Manual follow-up (2026-12-12):** [Calendar draft v0.2](../specs/application-calendar-view.md)
addresses structural F01–F06 and buildability 01–07. It specifies the
authorized candidate set and existing capacity limits, overlap and exception
selection, recurring end and identity rules, disclosure and action checks,
and page-independent optional context. The acceptance cases now include the
minimum class/preparation flow and its no-follow-up-read requirement.

**Focused rechecks (2026-12-12):** On `06b2bc0`,
[structural integrity](../whetstone_runs/application-calendar-contract-audit-002/structural_integrity/change_audit/change_audit_report.md)
returned `needs_revision` (1 major, boundary not preserved):
F02 still needs an affirmative disclosure rule for a bare relationship
that also supports a separately governed temporal binding.
[Buildability](../whetstone_runs/application-calendar-contract-audit-002/buildability/change_audit/change_audit_report.md)
returned `pass_with_minor_clarification` (2 minors, boundary preserved):
06 concerns the longest fitting page when the final page needs no cursor;
07 requires assertions on the consumer's use of responsibility, defer and
link facts, including unavailable-section fallbacks. Neither pass found blockers.

**Manual follow-up (2026-12-12):** [Calendar draft v0.3](../specs/application-calendar-view.md)
separates bare relationship disclosure from temporal binding evidence (F02),
measures each prefix with its actual continuation state (06) and checks the
consumer's assignment, deferral and link output across page splits and
unavailable sections (07). Section 6 includes examples for all three.

**Final focused rechecks (2026-12-12):** On `ddf95b7`,
[structural integrity](../whetstone_runs/application-calendar-contract-audit-003/structural_integrity/change_audit/change_audit_report.md)
(F02, relationship disclosure) and
[buildability](../whetstone_runs/application-calendar-contract-audit-003/buildability/change_audit/change_audit_report.md)
(06–07, page sizing and consumer acceptance) both returned `pass` with
zero findings and the boundary preserved. These were design checks only.

**Design ratification (2026-12-12):** Decision 0008 and the calendar range design
were accepted at v1.0.0. Machine-contract ratification was a separate step.
No implementation, new write route or client cutover is selected here.

**Machine package (2026-12-12):** [Registry](../contracts/application-calendar.v1.json),
[cursor rules](../contracts/application-calendar-cursor.v1.json), seven
[schemas](../contracts/schemas/application-calendar/) and
[32 fixtures](../contracts/application-calendar-fixture-manifest.json).
The six calendar test modules plus the trusted-web, independent-read and
people contract suites passed offline (78 tests, 497 subtests). Includes
the signed page chain, privacy pairs, longest-fitting prefix and 40-activity
render-ready oracle. No route registration, SQL-cost qualification or live
consumer trace.

**Machine consistency review (2026-12-12):** On `a599064`, the
[58-input bounded pass](../whetstone_runs/application-calendar-machine-audit-001/consistency/change_audit/change_audit_report.md)
returned `needs_revision` (boundary preserved: false; 0 blockers, 6 majors,
2 minors). Local triage: F01 misreads the negative fixture. The occurrence
is cancelled but the placement remains actionable; setting both flags
false passes the schema and placement checks. Retain the negative and add
paired terminal-inclusion examples. Reproduced F03 (terminal parent) and
F04 (moved civil date across a skipped midnight) in the offline helpers.

**Machine patch (2026-12-12):** Retained F01's negative case and paired
legal cancelled placement with both terminal-selection settings. F02–F04
separate parent preconditions, occurrence actionability and effective-date
placement. F05–F06 preserve item-linked history and apply each budget's
aggregation rule. F07–F08 distinguish initial epoch mismatch, changed query
binding, lost identity and a valid switch before release or between pages.
Calendar, trusted-web, independent-read and people suites passed offline
(83 tests, 532 subtests); calendar Ruff passed. No change to Decision 0008,
the logical design, wire shapes or runtime.

**Focused machine recheck (2026-12-12):** The
[30-input F01–F08 pass](../whetstone_runs/application-calendar-machine-audit-002/consistency/change_audit/change_audit_report.md)
returned `needs_revision` (boundary preserved: false; 0 blockers, 1 major,
3 minors). Reproduced the major in the offline placement helper: for an
all-day span crossing Apia's skipped 2011-12-30 it rejects the correct
exclusive end of Dec 31 and accepts Dec 30. The three minors are missing
regression cases, not observed runtime failures.

**Recheck follow-up (2026-12-12):** Patched all four findings in offline
tests and fixtures. The Apia regression failed before the correction and
now accepts the Dec 31 exclusive end and rejects Dec 30. Date-only spans
clip by expressed civil dates; displayed instants still require valid view
midnights. Added cancelled singleton coverage, omission of a bound epoch
guard and evidence changes only at continuation release. Calendar,
trusted-web, independent-read and people suites passed (84 tests, 549
subtests); calendar Ruff and diff checks passed. No wire or runtime changes.

**Machine ratification (2026-12-12):** Accepted the v1 source package after
the four corrections and local verification, not a further external pass.
The registry, cursor and fixture manifest agree on source-only status.
All seven schemas retain their validation rules. The 84 contract tests
(549 subtests) and two runtime declaration tests passed after the status change.

**Backend preparation (2026-12-12):** [Five slices](IMPLEMENTATION_PLAN.md#calendar-backend-slices)
from `e98b4cf`: CAL1 private range read → CAL2 recurring overlaps → CAL3
authorized context → CAL4 pagination and fresh release checks → CAL5 packaged
HTTP activation. Keep CAL1–4 private. Kinflow adoption requires a separate
measured request and output trace.

**CAL1 (2026-12-12):** Added [private core reads](../src/spine/web/calendar_read.py)
and [singleton placement](../src/spine/web/calendar_placement.py) after plan
`ac793b3`. [Disposable-ledger tests](../tests/test_application_calendar_read.py)
cover admission, owner/group/grant visibility, intervals, points, civil dates,
defer, terminal states, protected sources, coverage and capacity. The broader
calendar, web, independent and people read checks passed (287 tests, 653
subtests); final calendar and declaration checks after cursor-input and
interruption handling changes passed (52 tests, 220 subtests). Ruff passed.

**CAL2 (2026-12-13):** After CAL1 `9531e1c`, added [recurring overlap
selection](../src/spine/web/calendar_series.py), batched active revision reads
and opt-in recurrence proof accounting. [Disposable-ledger cases](../tests/test_application_calendar_series.py)
cover all four frequencies, distant moves and end changes, canonical keys and
revision IDs, DST, COUNT, lifecycle, defer, whole-series suppression and
shared bounds. Calendar and declaration tests passed (63 tests, 220 subtests);
recurrence, scheduler, web, independent and people regressions passed
(297 tests, 462 subtests). No route, migration or consumer change.

**CAL3 (2026-12-13, private):** After CAL2 `06ecf5c`, added [per-parent
context](../src/spine/web/calendar_sections.py) for all seven requested
sections. [People](../src/spine/web/calendar_people.py) distinguish assignment
from label visibility; [evidence](../src/spine/web/calendar_evidence.py)
separates current policies from historical work and attempts.
[One-hop links](../src/spine/web/calendar_links.py) preserve direction,
independent endpoint authorization and canonical titles. Two reads with
people and links fit the normal 40-activity fixture. Calendar, trusted-web,
independent and people reads, and declaration checks passed (323 tests,
654 subtests). The two cost checks also passed after adding the unreadable
endpoint to the disposable index experiment. Scoped Ruff checks passed.

**CAL3 closure (2026-12-13):** Approved the [partial index](../specs/STORAGE_ATOMICITY_SPEC.md#calendar-relationship-index-spine-111)
and completed [cost and disclosure regressions](../tests/test_calendar_context.py).
The query requires the exact index and reserves work from readable
endpoint counts; adding 1,560 opaque edges no longer changes the visible
link or its section availability. [Storage tests](../tests/test_calendar_index_migration.py)
cover a populated predecessor, unchanged identity and rows, rollback,
retry and definition drift. Broader calendar, web, contract, preflight and
migration checks: 381 tests and 683 subtests passed. The one skipped wheel
test passed separately with a prepared offline build interpreter. The
global schema remains 23. Promote the index through the ordered migration
and packaged manifest before CAL5 activation.

**CAL4 (2026-12-13, private):** After CAL3 `8ca7e3b`, added a separate
[`cal1` codec](../src/spine/web/calendar_cursor.py), [page sizing](../src/spine/web/calendar_packing.py)
and [fresh release checks](../src/spine/web/calendar_pages.py). The
public hash covers both complete streams and their authorized link map.
The [private comparison](../src/spine/web/calendar_proof.py) also checks
off-page and out-of-range candidates, time, permissions and supporting
facts. Retain only bounded proofs in the existing shared pager, never a
response cache. [Pager regressions](../tests/test_calendar_pages.py) cover
both streams, changing permissions, equal-count races, expiry and quota
sharing. Broader calendar, web, people, independent-read and declaration
checks passed 363 tests and 693 subtests. Final focused rerun including two
additional cases passed 128 tests and 259 subtests (overlapping suites).
See [measurements](IMPLEMENTATION_PLAN.md#calendar-backend-slices).

**CAL5 (2026-12-13):** Merged timezone release `ded9c0e` with CAL4
`5ec49dc`. The [migration](../src/spine/ledger/migrations/0025_calendar_bare_links.sql)
adds only the calendar index after timezone storage at 24. Both selected-identity
[routes](../src/spine/web/http.py) use the [pinned family](../src/spine/web/calendar_contracts.py).
Combined qualification passed 622 tests and 1,530 subtests, including
the installed wheel, populated migrations, rollback, HTTP admission and
predecessor reads. See [exit evidence](IMPLEMENTATION_PLAN.md#calendar-backend-slices)
for the separate type-check baseline and client adoption gate.

### SPINE-110 — Specify subject home and temporary travel timezones

**Status:** TZ1 storage design v1.0.0 ratified 2026-12-12. Logical design v1.0.0 ratified 2026-12-08;
[machine contracts and fixtures](../specs/subject-timezone-contracts.md) ratified
2026-12-11. TZ1–TZ3 implemented and verified locally 2026-12-12;
trusted-local commands introduced in 0.16.0/schema 24 and retained in
0.17.0. No deployment implied.
The [subject timezone design](../specs/subject-timezones.md) covers effective-time
resolution for new requests and optional display. Existing items, recurrence,
reminder work and historical evidence never follow preference changes. V1 reuses
explicit grants for operator-provisioned, named-subject use only; preference
management stays with self and the trusted operator. WhatsApp grant administration
is deferred.
**Review follow-up (2026-12-08):** Bounded consistency pass 001 on `1e445af`
returned `needs_revision` (eight majors). The draft now addresses findings 01–08
with resolution, replay, disclosure and cross-owner acceptance cases.
Recheck 002 on `03c5c3d` closed seven findings; only 02 remained partial.
The follow-up patch requires a definite date if the subject's reference-time
zone is unknown and adds the clarification exchange. [Focused recheck 003](../whetstone_runs/subject-timezones-contract-audit-003/change_audit/change_audit_report.md)
on `9317901` passed with no findings, closing 02. That review covered the
logical design, not the subsequent machine package. [Machine consistency pass 001](../whetstone_runs/subject-timezones-machine-contract-audit-001/change_audit/change_audit_report.md)
on `f40fcda` returned two majors and four minors. The candidate companion,
fixtures, and offline checks now address F01–F06: unavailable-home exclusion,
dry-run disclosure, nested evidence, the period limit, release-specific display
offsets and command matching. [Machine recheck 002](../whetstone_runs/subject-timezones-machine-contract-audit-002/change_audit/change_audit_report.md)
on `d922c8c` closed F01 and F03–F06; F02 retained one minor wording ambiguity.
[F02-only machine recheck 003](../whetstone_runs/subject-timezones-machine-contract-audit-003/change_audit/change_audit_report.md)
on `f27ccbf` passed with zero findings and the boundary preserved. This closes
the last residual: only a create relying on a resolve result must echo its guard.
**TZ1 (2026-12-12):** [Storage amendment](../specs/subject-timezone-storage.md)
[bounded buildability pass 001](../whetstone_runs/subject-timezones-storage-buildability-audit-001/change_audit/change_audit_report.md)
returned `needs_revision` (boundary preserved: false; 0 blockers, 4 majors,
1 minor). The revised draft and §8 acceptance cases address original-family
disclosure before conflict (01), latest-period checks before fallback (02),
grant operation sealing (03), resource subject ID retention (04), and packaged
migration discovery and rollback with `verify=False` (05).
[Focused buildability recheck 002](../whetstone_runs/subject-timezones-storage-buildability-audit-002/change_audit/change_audit_report.md)
on `5a99ec1` returned `pass_with_minor_clarification` (boundary preserved;
0 blockers, 0 majors, 1 minor). F01 and F03–F05 closed. The remaining F02
clarification was applied manually before ratification: §8 now requires
checking a stale lookahead on a one-row page and failing before returning
any row or cursor. No further review claimed.

**TZ1 implementation (2026-12-12):** Following ratification in `ba0a0cd`,
schema 24 extends the existing grant vocabulary and installs immutable
preference history, indexed current periods and restricted evidence storage.
Internal management checks active person and self/operator authority, protects
global receipt conflicts, and validates every consulted period against its
latest history, including a discarded predecessor and pagination lookahead.
The [migration rehearsal](../tests/test_subject_timezone_migration.py),
[grant guards](../tests/test_subject_timezone_grants.py),
[history verification](../tests/test_subject_timezone_storage.py) and
[management tests](../tests/test_subject_timezone_management.py) use disposable
ledgers only. An offline, non-editable wheel passed all 54 focused timezone
tests and 118 subtests, including populated 23 → 24, failure rollback, backup
restore, concurrent writes and unchanged scheduling and delivery history.
The wider regression run used a clean snapshot plus TZ1. Seven historical
byte checks reproduced the predecessor's host-tzdb drift and passed with the
isolated checkpoint label `2026e-rearguard`; no frozen evidence was changed.
The schema-20 rendering upgrade check now requires five empty timezone tables
alongside the preserved predecessor rows and passed on rerun. 53 tests skipped.
Focused Ruff and strict typing passed. Whole-project mypy still reports 53
pre-existing errors (59 on the predecessor); no new diagnostics.

**TZ2 implementation (2026-12-12):** Built on TZ1 checkpoint `484e972`.
Internal v4 operator provisioning grants and revokes named-subject use;
neither shared membership nor use grants management. Resolution and selected
anchor display recheck live authority before release. Both keep preference
history private. No schedule mutation, public dispatch, schema change or
persisted resolution evidence in this slice.

All 84 timezone tests and 166 subtests passed from source and again from
an isolated non-editable wheel built from the checkpoint plus TZ2. The
15 ratified resolution cases and additional boundary, grant and race tests
passed. Related provisioning, web, scheduling, recurrence, timezone compatibility
and preflight regressions: 175 tests and 334 subtests passed. Focused Ruff
passed; strict typing reported only the six pre-existing diagnostics in
`web/provisioning.py`, reproduced on the checkpoint.

**TZ3 implementation (2026-12-12):** Built on TZ2 checkpoint `5adc64e`.
The [local command surface](SUBJECT_TIMEZONES.md) covers management,
operator-only grant plan/apply, resolve, v6 create and authorized display.
Tests cover key rotation, revoked access, dry runs, historical replay, two-leg
travel resolution, restricted evidence and rollback. Worker delivery and
the HTTP allowlist are unchanged. See the [slice exits](IMPLEMENTATION_PLAN.md#subject-timezones-spine-110).

Final source timezone, agent documentation and declaration checks: 153 tests
and 557 subtests passed. The isolated non-editable wheel, built from TZ2
plus the selected TZ3 changes, passed 150 tests and 334 subtests including
timezone commands, preflight and predecessor CLI paths. The broader regression
run passed 316 tests and 799 subtests. These suites overlap; counts are not
additive. Focused Ruff and strict typing of the seven new/updated boundary
modules passed.

Check runtime timezone labels before rollout: v1 instant evidence cannot
encode a suffixed label such as `2026f-rearguard`. Affected current-release
conversions are unavailable, never relabelled; an explicit representable pin
still requires the exact release or an admitted byte-identical substitute.

### SPINE-108 — Specify the group schedule projection to Google Calendar

**First slice implemented locally.** The [pilot command](GOOGLE_CALENDAR_PILOT.md) binds two selected group-owned items to an existing secondary calendar. CLI integration tests exercise initial publication, a lost create reply and restart, a pickup move, class cancellation, and withdrawal of a restricted class. Live Google verification on staging is pending. See the [shared-calendar first working slice](IMPLEMENTATION_PLAN.md#google-calendar-first-working-slice-spine-108). Use Whetstone findings to flag material gaps in this path and carry forward findings for later surfaces.

**Status:** Design in progress. The [draft high-level design](../specs/google-calendar-projection.md) captures the [product decisions](design-notes/google-calendar-projection.md), component boundaries, recovery and acceptance examples. The [draft adapter contract](../specs/google-calendar-projection-adapter.md) specifies per-copy writes, uncertain outcomes and the personal-to-shared handoff. Storage mapping and provider-specific recovery evidence remain open before runtime delivery. The [bounded consistency audit](../whetstone_runs/google-calendar-projection-consistency-audit-001/change_audit/change_audit_report.md) returned `needs_revision`. The drafts were revised for both findings on 2026-12-05. Clearing the time triggers shared retirement independently of personal delivery, and the reconnect cutoff uses publication history per assignee. The [bounded consistency recheck](../whetstone_runs/google-calendar-projection-consistency-audit-002/change_audit/change_audit_report.md) passed with zero in-scope findings, closing both issues. The [bounded buildability audit](../whetstone_runs/google-calendar-projection-buildability-audit-001/change_audit/change_audit_report.md) returned `needs_revision` with nine major and two minor findings on setup authority and recovery, publication windows, recurring-series transitions, and the handling of replaced destinations and deleted copies. The drafts now address first-sync selection and the incremental handoff (F03), and the fixed assignee-local catch-up date (F04). For F01 and F09, the group owner or an admin may connect or replace the shared calendar. Personal binding is self-service with admin invitation, verified Spine subject and Google consent. The first release uses a tailnet-only Google callback on `cortext1` for linking and reauthorization. A Cloudflare relay remains a future option. For F09, replacement cleanup retires upcoming Spine-owned entries after confirmation on the new calendar, preserves past and manual entries, and reports blocked cleanup. For F10, an active former assignee connection authorizes cleanup of the exact Spine-created task. Disconnected cleanup waits for same-account, same-list reconnect and a current assignment check. For F11, confirmed personal Task deletion suppresses recreation throughout the continuous assignment. A confirmed deletion of a shared entry is repaired on the next publish of that item if Spine still schedules it on the active calendar. For F08, an uncertain personal Task create stays flagged without a retry option across restart and reconnect. Uncertain group calendar and personal list setup also stays flagged across restart and repeated setup, with no retry option and publication held until exact confirmation. For F05, native-series eligibility uses one fidelity test across all four frequencies. Qualification of individual rule combinations remains open. For F06, window recovery skips missed occurrences that have ended, includes ongoing and upcoming occurrences, and preserves published history. The fallback window includes the current group-local date and the following 89 dates. For F07, both directions require confirmed cleanup of the obsolete portion before publishing replacements on the same calendar. Replacements become visible incrementally and the switch completes only after all required replacements are confirmed. For F02, the first authorized initial calendar setup claims the group across Google accounts. Competing requests return its status. Personal list setup is scoped to ledger and subject across groups. The subject explicitly enables each publishing group. Personal group opt-out preserves existing copies and stops all further writes for that subject and group. Other enabled groups continue syncing. Re-enabling a group applies same-list reconnect catch-up to that group and assignee. Verified WhatsApp is the first-release sign-in path for personal linking. Group invitations are persisted by subject and group. Assignees initiate their DMs and discover pending invites without cross-chat session context. A typed CONFIRM in the initiating private chat approves the displayed Google account before list creation. Implementation still requires a qualified messaging identity adapter and explicit subject enrollment. Start-only timed events use a 15-minute Free display interval in Google. Personal account replacement preserves old copies and switches enabled groups to first sync on the confirmed replacement list. An unavailable shared calendar pauses its own publication and resumes on verified access to the same active binding. A different calendar requires explicit owner or admin replacement. A missing personal Tasks list pauses only that subject’s delivery and retains group selections. Recovery uses same-list catch-up for enabled groups, and only the subject can choose replacement. A confirmed personal-list outage triggers one private WhatsApp pause alert per outage through the assignee’s bound direct target. Temporary timeouts do not trigger it. A private recovery message is eligible once per outage after successful catch-up and only with confirmed delivery of the corresponding pause alert. Verified private WhatsApp status is scoped to the caller’s personal list or a group calendar they own or administer. The [bounded buildability recheck](../whetstone_runs/google-calendar-projection-buildability-audit-002/change_audit/change_audit_report.md) returned `needs_revision` with 11 major and 3 minor findings. The recheck raised export authority, overlapping lifecycle and replacement cases, and alert delivery evidence. The revised spec addresses F01 export authority with a group-wide grant for eligible items, an approved-field boundary and item-level restrictions taking precedence. For the group-calendar part of F02 definitive setup failure, confirmed non-creation releases the group claim for a fresh authorized request. Uncertain creates retain the claim. For replacement serialization, the first authorized group claim wins and activation is conditional on the original active binding revision. Stale results cannot switch destinations or trigger cleanup. For the F04 cutoff-timezone residual, personal catch-up reads the subject’s saved Spine timezone and waits for private input when it is missing or unusable. The setting is shared across groups. For the F04 ordinary-overdue residual, fresh assignments and their normal retries retain the overdue due date. The cutoff applies during first sync and catch-up. For the F06 start-only residual, first sync and catch-up skip unpublished start-only events after their start instant and preserve published history. For the F07 moved-exception residual, compare the effective moved start with the cutover while retaining the original occurrence identity. For the F08/F10 residual, a flagged uncertain Task create blocks a second insert on the same personal list across reassignment away and back. These revisions await recheck.

**Scope:** Publish a selected Spine group's events and timed tasks to its dedicated Google calendar. Publish date-only and undated tasks to each assignee's personally connected Google Tasks list. Define identity, scope, lifecycle, time and recurrence fidelity, and retry behavior before runtime delivery. Build on existing projection records and the durable side-effect attempt boundary.

### SPINE-105 — Specify reminders that repeat until task completion

**Status** — The operator ratified the [logical successor](../specs/task-completion-reminders.md)
after the [focused final review](IMPLEMENTATION_PLAN.md#spine-105-focused-final-review).
[Implementation is in progress](IMPLEMENTATION_PLAN.md#spine-105-successor-implementation)
for trusted-local tasks. It covers route restoration, opt-in grace,
retries after confirmed temporary refusals and ledger-only readback.
Keep the [successor machine contract](../specs/task-completion-reminder-contracts.md#proposed-grace-contract),
retry ontology and storage decisions separate. Schema 26 remains provisional.
The first increment passed 315 offline tests and 456 subtests. The
released selectors and finite reminders are unchanged.

**Previous review.** Explicit opportunity selection clarified after the
[third Whetstone Next review](IMPLEMENTATION_PLAN.md#spine-105-route-restoration-review-candidate)
of 2026-12-20. Section 3, case 7 and the machine companion now cover
atomic rejection of missing IDs. The live review used a changed scope,
so its comparison leaves the earlier findings unverified.
The other three majors concern same-policy restoration on legacy ledgers, including mixed
updates and scheduler progress. The [design](../specs/task-completion-reminders.md)
now distinguishes schemas 23–25 from the offline schema-26 candidate and
specifies worker ownership, reversals and retries. The original v1.0.0
ratification stands. The replacement identity and storage change still
require successor review and operator ratification. Offline checks passed
with 170 tests and 268 subtests. No operator ledger, real send or release
was involved.

**Original review history.**
The [focused buildability recheck](../whetstone_runs/task-completion-reminders-buildability-audit-002/change_audit/change_audit_report.md)
of v0.1.1 closed eight of nine prior majors. Verdict: `needs_revision`. The
v0.1.2 draft addresses the two remaining findings: F04 preserves cancelled rows
when a future slot is restored; F10 excludes missed lifecycle slots before the
composite opportunity limit. The [F04/F10 recheck](../whetstone_runs/task-completion-reminders-buildability-audit-003/change_audit/change_audit_report.md)
closed both against acceptance cases 13–14: `pass_with_minor_clarification`,
boundary preserved; both entries record closure with no suggested change.
**Operator direction:** Reuse the rolling horizon, make the timed cutoff optional,
and skip missed reminders. Without a due date, create the task and policy only;
the scheduler queues work later. Spec only.
**Scope:** One standalone task and one lifecycle-targeted repeat policy, with
fixed elapsed cadence, terminal-state and disable stops, and no catch-up of
already-queued slots after recovery. Existing finite-window behavior is unchanged.
**Machine package:** [Contract companion](../specs/task-completion-reminder-contracts.md),
[schema and fixture manifest](../contracts/task-completion-reminder-fixture-manifest.json),
[offline checks](../tests/test_task_completion_reminder_contracts.py).
**Machine review (2026-11-27):** [Bounded consistency report](../whetstone_runs/task-completion-reminders-machine-contract-audit-001/change_audit/change_audit_report.md)
at `52c6f5a`: `needs_revision`, boundary not preserved; 0 blockers, 8 majors,
4 minors. The candidate cannot represent a selected slot protected by a prior
attempt with no new work. Other findings concern create eligibility, readback,
presentation, replay and fixture coverage. The logical design remains ratified.
**Follow-up:** Patched consistency-01–12 locally in the candidate package.
Protected selections now count without claiming replacement work; eligibility,
readback, presentation and replay are aligned. Added discriminating clock,
restoration, due-move and bounded paging examples. Offline candidate and adjacent
contract suites: 40 tests and 65 subtests passed; Ruff and diff checks passed.
**Focused recheck:** [Audit-002 report](../whetstone_runs/task-completion-reminders-machine-contract-audit-002/change_audit/change_audit_report.md)
at `efd1fb8`: `needs_revision`, boundary not preserved; 0 blockers, 2 majors
and 6 minors. Both majors concern protected-slot evidence: disjoint/current work
and counts, and proof that the old and new cadences share the nominated instant.
The report explicitly closes the original 04, 05 and 12 examples but records
adjacent residuals; 02, 08 and 11 remain partial. No residual reported for
01, 03, 06, 07, 09 or 10 (no explicit per-ID closure for these).
**Audit-002 follow-up:** Patched both majors and all six minors locally.
Mixed direct and composite receipts distinguish protected predecessors from
current work. The cadence-edit witness checks both phases and intent continuity;
paired examples check authored timing, limits and the exclusive range end.
The candidate schema constrains bounded expansion, zero-limit readback, terminal
reasons and dry-run versus replay. Offline candidate and adjacent contract
suites: 46 tests and 117 subtests passed; Ruff and diff checks passed.
**Audit-003 (2026-11-28):** [Focused consistency recheck](../whetstone_runs/task-completion-reminders-machine-contract-audit-003/change_audit/change_audit_report.md)
at `d8fd344`: `needs_revision`, boundary not preserved; 0 blockers, 1 major,
4 minors. The protected-slot classification and one-second cadence regressions
are recognized, but 02a/02b remain partial (direct range; fractional UTC floor).
08/11 remain partial (returned policy timing; complete eligible slot set), and
a new minor identifies the pure direct fixture's predecessor/successor version
mismatch. No residual was reported for 02c, 04a, 05a or 12a; the feedback did
not explicitly mark them closed.
**Audit-003 follow-up (2026-11-28):** Patched the five residuals locally in the
offline checks and pure direct fixture. The floor comparison preserves fractional
UTC precision; direct protection examples share the composite's successor item,
version and bounded range. The mixed-create oracle checks the returned lifecycle
timing by policy key, and the due-edit oracle checks the complete in-range cadence
against the limit and returned mappings. Candidate and adjacent contract suites:
48 tests and 127 subtests passed; Ruff and diff checks passed.
**Audit-004 (2026-11-28):** [Focused consistency report](../whetstone_runs/task-completion-reminders-machine-contract-audit-004/change_audit/change_audit_report.md)
on the hash-verified working-tree patch: `pass_with_minor_clarification`,
boundary preserved; 0 blockers, 0 majors, 1 minor. The reviewer explicitly
closed 02a, 02b-direct-version, 08 and 11. The 02b regressions reject late
samples down to a nanosecond, but the paired-clock assertion still rejects
equivalent timestamp spellings for the same instant.
**Audit-004 follow-up (2026-11-29):** Fixed the paired-clock comparison in the
offline tests only. Both equivalent timestamp spellings now pass for the trusted
sample and effective floor; a one-nanosecond difference still fails. Ordered
selection and protection evidence and exact replay checks remain unchanged.
The new regression reproduced the failure before the fix. Candidate and adjacent
contract suites: 49 tests and 129 subtests passed; Ruff and diff checks passed.
**Audit-005 (2026-11-29):** [Final focused 02b recheck](../whetstone_runs/task-completion-reminders-machine-contract-audit-005/change_audit/change_audit_report.md)
at `853a2f3`: `pass`, boundary preserved, zero findings. No further correction
was requested on paired-clock timestamp equivalence.
**Ratification (2026-12-01):** Operator accepted `spine.task-completion-reminders.v1`
as the source-only baseline for implementation. The reviewed wire shapes, fixture
expectations and identity derivations are unchanged. Audit-005 was a focused
02b recheck, not runtime qualification.
**Implementation handoff (2026-12-01):** [TC1–TC3 and exit tests](IMPLEMENTATION_PLAN.md#task-completion-reminders--implementation-sequence-spine-105)
record why a 21 → 22 migration is needed. TC1 is tracked separately from design ratification.

### SPINE-106 — TC1: task-completion reminder storage and identity

**Status:** Implemented locally; public behavior inactive. Schema 22 adds a
lifecycle-specific policy, elapsed schedule and slot lineage without creating
any policy, work or attempt during migration. The existing public authoring
contracts remain finite-only. Internal authoring, copy, edit and disable use
versioned intent ancestry; the rolling scheduler and attempt gate do not
process lifecycle slots in this increment.

**Evidence:** The [populated upgrade rehearsal](../tests/test_task_completion_reminder_migration.py)
compares every predecessor column and the fresh/migrated catalogs, checks finite
replay and pending work admission, and forces a late SQLite failure to prove a
usable schema-21 rollback and successful retry. [Policy tests](../tests/test_task_completion_policy_storage.py)
exercise eligibility, identity vectors, and read/copy/edit history.
[Slot storage tests](../tests/test_task_completion_slot_storage.py) cover cadence
and route reversal, protected history, and zero worker admissions. Disposable
ledgers only; no release or deployment.

**Verification:** The offline installed-wheel smoke passed with the schema-21
manifest and 22 migration packaged. All eight successor request fixtures were
rejected without writes or advertised contract versions. Historical byte
witnesses were checked separately with isolated checkpoint timezone inputs;
the host's newer tzdb changes their hashes. No frozen witness was regenerated.

**Next:** TC2 rolling planning, materialization, reconciliation and readback
under the [existing plan](IMPLEMENTATION_PLAN.md#task-completion-reminders--implementation-sequence-spine-105).
TC3 owns worker admission and public activation.

### SPINE-107 — TC2: rolling task-completion reminder planning and readback

**Status:** Checkpointed at `2842256`, following TC1 (`86bce45`). This
increment kept its entry points private, without worker dispatch.

**Evidence:** The [rolling planner tests](../tests/test_task_completion_horizon.py)
exercise an undated policy-only create followed by bounded, phase-aligned
sweeps, restart at an already-covered page, concurrent planners, terminal
cleanup, finite-sibling grace, and zero writes on an idle sweep.
[Opportunity reads](../tests/test_task_completion_opportunities.py) use the
requested evaluation and bind cursors to their query and version; new work
uses a separate trusted clock after acquiring the write lock.
[Materialization](../tests/test_task_completion_materialization.py),
[direct authoring](../tests/test_task_completion_direct_authoring.py), and
[composite commands](../tests/test_task_completion_composites.py) exercise
receipt replay, all-or-nothing limits, historical work protection and serialized
edits. [Readback](../tests/test_task_completion_readback.py) checks successor
wire responses and frozen-reader refusal before projection.

**Verification (2026-12-04):** 1,850 repository tests accounted for across
the sharded run and focused reruns. Historical timezone-sensitive byte tests
used their pinned version label in an isolated test process. Two test paths
were updated to follow unchanged receipt bodies and the moved target-snapshot
helper; no captured hashes or architecture exceptions were changed. The
focused TC2/storage/scheduler/worker and import-boundary run passed 100 tests
and 216 subtests. Scoped Ruff and diff hygiene passed.

### SPINE-109 — TC3: task-completion worker admission and trusted-local commands

**Status:** Implemented locally. Neither a release nor a deployment.

**Evidence:** The [admission tests](../tests/test_task_completion_admission.py)
exercise serialized starts, clock/deadline and restart boundaries, route and
lineage checks, and stop-versus-attempt ordering. The
[worker adapter tests](../tests/test_task_completion_worker_adapter.py) cover
mixed-policy planning and fake delivery. The
[end-to-end tests](../tests/test_task_completion_release.py) use disposable
timed and undated tasks and observe an attempt with its exact rendering before
the fake sender runs. The worker path was exercised before exposing the eight
successor selectors on the trusted-local command surface. No new web selectors.

**Storage:** Schema 23 adds immutable, attempt-linked title-only rendering
evidence. The nominal reminder slot is never projected as a due time; legacy
renderings remain readable under their original contracts. The worker's ordered
queue uses two index seeks so idle ticks do not scan future or expired
lifecycle reminders.

**Verification (2026-12-04):** Full repository: 1,866 tests and 3,318
subtests passed across five nonoverlapping groups. As in TC2, the historical
byte-witness group used its pinned timezone version label in an isolated
test process. The focused activation, compatibility and wheel check passed
117 tests and 265 subtests. The offline installed-wheel smoke migrated a
populated 21 → 22 → 23 ledger, deep-verified it, and validated actual CLI
responses for all eight selectors. Injected migration failure preserved
schema 22, ledger contents, and connection state. No live sends or deployment.

**0.15.0 qualification follow-up (2026-12-05):** The recurring-runtime body
witness now encodes its captured AST format independently of Python's debug
printer. The unchanged hashes match on Python 3.12 and 3.14; reversing operands
in a guarded function is still rejected. On Python 3.12 the exact release
wheel and pinned Tickerd passed the reminder and witness checks in a fresh
environment satisfying the declared dependencies. A private schema-21 staging
snapshot migrated through 22 and 23 and passed deep verification with the
same ledger identity and work, attempt and receipt counts. Not a deployment.

### SPINE-075 — Specify recurring-source per-occurrence related tasks

**Status:** Done — first design draft written (2026-11-07), machine-codified and
ratified under SPINE-091 (2026-11-09); not implemented. D-01–05 are approved.
The bounded consistency
review is complete under SPINE-076; SPINE-077's three additional lenses reported
one operability minor, now amended locally under SPINE-078 without an external
recheck. Detailed technical companions are now drafted under SPINE-079; their
SPINE-080 buildability review reported three majors, now amended locally under
SPINE-081 and passed the scoped SPINE-082 recheck before machine codification. No product
decision is reopened by recording or correcting those contract seams.
**Request:** A recurring class should generate one independently completable
pickup task per occurrence, due 90 elapsed minutes after the expressed class
start, following moves, with one reminder ten minutes before its own due time.
The operator approved automatic cancellation of still-open governed tasks on
confirmed source exclusion/cancellation. Preserve completed tasks, manual
cancellation/detach and attempted/delivered evidence.
**Approved reinstatement (2026-11-07):** D-01 selects automatic restoration without
confirmation when the same occurrence is proved restored and the latest pickup
was cancelled solely because of its source. Create one linked successor task
generation under the same assignment, preserving the cancelled task and all prior
work/attempt history. Active-rule, identity, manual-suppression, configuration and
generation/catch-up checks still apply; repeated scans cannot create another
successor. This is a specification amendment only.
**Approved generation policy (2026-11-07):** D-02 selects upcoming occurrences
from enrollment by default, an optional explicit starting occurrence, and a
configurable eight-week rolling horizon. Persist the chosen start/horizon; do
not reset enrollment on each scan or drop existing tasks outside the window.
Already-started-class and downtime catch-up are governed by D-03 below. This
changes no runtime.
**Approved catch-up (2026-11-07):** D-03 permits bounded missing-task creation
while the derived due is strictly future, including after the class starts.
Past reminders obey their existing late policy; no forced late send or new
overdue-task backfill. Existing overdue tasks remain unchanged. The same cutoff
applies to restoration successors, with current-time revalidation before commit.
**Approved configuration edits (2026-11-07):** D-04 requires an explicit scope:
normally upcoming open governed tasks plus future generation, with a newly-
generated-only alternative. Bounded adoption preserves individual exceptions,
terminal/overdue/detached tasks and attempted history; requested/applied revisions
and conflicts remain visible. Reusable-profile edits do not implicitly adopt a
new revision. This adds a draft update surface, not a registered runtime command.
**Approved retirement (2026-11-07):** D-05 requires explicit keep-following,
detach or cancel-outstanding-open disposition. All stop new assignments and
restoration successors. Keep-following preserves existing bindings/reminders;
detach keeps concrete due values independently; cancellation includes overdue
governed open tasks. Cleanup is bounded and preserves terminal/manual exceptions
and attempted history. No source event is changed.
**Design:** [Recurring related tasks](../specs/recurring-related-tasks.md) owns
series-rule enrollment, durable per-occurrence assignments/selector reservations,
explicit lineage continuity, bounded generation and lifecycle reconciliation.
It reuses ordinary nonrecurring tasks, `part_of`, selected-occurrence bindings,
notification policies/work and the existing scheduler. Minimal draft delegations
in the existing command, architecture, ontology, binding and notification owners
do not change implemented command lists, selectors, routes or v1 behavior.
**Open product decisions:** None among the selected D-01–05. SPINE-079 specifies
proposed storage, lineage, command and limit/clock rules; technical review and
machine schemas/computed fixtures remain pending. Draft family names are not
runtime declarations and no schema number is reserved.
**Verification:** Local consistency review tightened assignment-aware direct/sweep
reconciliation, positive novelty proof after source edits, and the per-rule scope
of duplicate prevention. The existing documentation, scaffold and implemented-
contract declaration suite passes **12 tests (0.352 seconds, final checkpoint check)**. All **378 local
Markdown link targets in ten changed documents** resolve; `git diff --check`
passes. The pre-existing `AGENTS.md` change is byte-for-byte preserved. No runtime,
machine-schema/fixture, migration or ledger changes; no external audit, commit or
push is part of this specification step.
**Checkpoint authorization (2026-11-07):** The operator requested a local
checkpoint of the draft with D-01–05 and its supporting specification/index/
tracking amendments. Exclude the pre-existing `AGENTS.md` edit. This does not
authorize a push, external review, ratification or implementation.
**Next:** Review the detailed technical companions, then codify machine contracts/
fixtures and write the implementation plan before runtime work. This is
selected feature design, not a restart of deferred resilience initiatives.

### SPINE-076 — Bounded review of recurring-related-task design

**Status:** Done — the authorized single reviewer-only pass returned **pass**,
boundary preserved, with zero blockers, majors, minors or nits. No source edits.
**Scope:** One reviewer-only consistency audit of SPINE-075 at checkpoint
`d9a8397fbf0bb82294ca2bdf47c014a72cd0949d`; preserve D-01–05 and existing owner
boundaries. Check source-slot continuity, cancellation/restoration, enrollment/
catch-up, scoped edits/retirement, bounded page/replay behavior and reminder safety.
Do not confuse deferred machine codification with a whole-bundle readiness review.
**Package:** [Audit notes](../whetstone_runs/recurring-related-tasks-contract-audit-001/audit-notes.md)
enumerate fourteen complete specification inputs; the
[prepared manifest](../whetstone_runs/recurring-related-tasks-contract-audit-001/prepared-inputs.json)
binds their hashes, notes and complete rendered built-in-context prompt. Source
payload is 694,706 bytes; rendered prompt is 709,654 UTF-8 bytes. No runtime code,
ledger, credentials or environment configuration is included.
**Runtime/destination:** Stable Whetstone `0.1.0` checkpoint
`6e19fe3e72dedda50a372781a43c08e5d7e7480a`; Codex Reviewer `gpt-6.1-sol`, explicit
medium reasoning, installed CLI `0.166.0-alpha.6`. This records the current CLI,
not the older version in retained people audits. No development-channel fallback.
**Guard:** The [launcher](../whetstone_runs/recurring-related-tasks-contract-audit-001/run-review.py)
verifies checkpoint, source/notes/prompt hashes and runtime/client versions locally.
Execution refuses until actual exact-payload approval is recorded in
[execution status](../whetstone_runs/recurring-related-tasks-contract-audit-001/execution-status.json).
The operator subsequently approved the exact prepared package in this thread;
the [authorization](../whetstone_runs/recurring-related-tasks-contract-audit-001/authorization.md)
records the payload/model boundary. No source-spec mutation, Editor, convergence,
ratification, implementation, commit or push is authorized by this audit.
**Local verification:** The guarded launcher passes `--verify-only` with fourteen
sources and the exact complete prompt; it reports `verified_not_sent`. Stable
selection and installed client version are checked without a reviewer/model call.
**Outcome:** The persisted
[report](../whetstone_runs/recurring-related-tasks-contract-audit-001/change_audit/change_audit_report.md)
contains no findings. The actual manifest/brief match the approved fourteen-source
package and complete prompt hash, and all source hashes are unchanged. The
[execution summary](../whetstone_runs/recurring-related-tasks-contract-audit-001/execution-summary.md)
records the supported runtime/model, checks and limits. No Editor, automatic
retry/correction loop or convergence claim; no source/runtime/ledger mutations,
ratification, implementation, commit or push.
**Next:** Report the bounded consistency pass. Technical storage/lineage/wire
closure, machine schemas/computed fixtures and ratification remain separate
operator-directed work before the implementation plan and runtime implementation.

### SPINE-077 — Structural, determinism and operability design evaluations

**Status:** Done — all three approved reviewer-only passes completed on unchanged
inputs. Structural integrity and determinism pass with zero findings; operability
passes with one minor clarification. Zero blockers/majors; all boundaries preserved.
**Scope:** Independent `structural_integrity`, `determinism` and `operability`
`audit-change` passes against the same fourteen-specification checkpoint
`d9a8397fbf0bb82294ca2bdf47c014a72cd0949d`. Preserve D-01–05, source recurrence
authority, ordinary tasks, per-rule assignment/generation identity and existing
notification/ownership boundaries. No edits or finding feedback between passes.
**Package:** [Shared audit notes](../whetstone_runs/recurring-related-tasks-design-evaluations-001/audit-notes.md)
list the exact fourteen full specifications and lens-specific questions. The
[prepared manifest](../whetstone_runs/recurring-related-tasks-design-evaluations-001/prepared-inputs.json)
binds unchanged source/notes bytes and all three complete prompts. Each pass
contains 694,706 source bytes; complete prompts total 2,131,221 UTF-8 bytes across
three separate calls. No prior feedback/report, runtime code, ledger or private
configuration is added to the transmitted package.
**Execution:** Stable Whetstone `0.1.0` checkpoint
`6e19fe3e72dedda50a372781a43c08e5d7e7480a`, external Codex `gpt-6.1-sol`, medium
reasoning, CLI `0.166.0-alpha.6`. One pass per profile, isolated output directories,
1200-second subprocess timeout each; no Editor, Phase 1/convergence, automatic
correction/new review loop, source mutation, ratification, runtime implementation,
commit or push. Detailed mechanical contracts remain deferred; real semantic
gaps are in scope under each selected lens.
**Guard:** The [launcher](../whetstone_runs/recurring-related-tasks-design-evaluations-001/run-review.py)
verifies the checkpoint, all sources/notes, each complete prompt, runtime and client
versions without sending. Execution requires actual approval recorded in
[execution status](../whetstone_runs/recurring-related-tasks-design-evaluations-001/execution-status.json),
one explicit profile and an unused profile output directory. Source/destination
drift requires renewed explanation/approval, not fallback.
**Verification:** The guarded launcher passes local `--verify-only` for all three
profiles and fourteen unchanged sources, reporting `verified_not_sent`. Diff
hygiene passes; no source specification or pre-existing guidance edit changed.
**Authorization:** The operator approved all fourteen specifications, shared notes,
each built-in reviewer/profile context and generated copies for all three passes;
the [authorization record](../whetstone_runs/recurring-related-tasks-design-evaluations-001/authorization.md)
binds the exact scope/model/prompt hashes.
**Outcome:** The [execution summary](../whetstone_runs/recurring-related-tasks-design-evaluations-001/execution-summary.md)
links each persisted report/feedback. Actual manifests and complete rendered
prompts match the approved package; all fourteen source hashes remain unchanged.
No Editor, source corrections, ratification or convergence claim.
**Reported minor:** Operability `OP-001` identifies no supported way to record
an individual restoration veto after source-only task cancellation: the binding
is retired and the task cannot be freshly cancelled again. The recommended
technical clarification is a replay-safe assignment-level suppression action,
explicit concurrent-successor precedence and visible veto readback, preserving
the terminal predecessor. This exercises an approved safeguard, not new policy.
**Subsequent action:** The operator authorized the narrow local specification patch
recorded under SPINE-078. Original reports/feedback and their counts are unchanged;
the amendment has not received an external recheck.

### SPINE-078 — Specify the individual restoration-suppression action

**Status:** Done — operator-authorized bounded specification amendment for
SPINE-077 operability `OP-001` applied and locally verified; not externally
rechecked. No runtime or machine-schema changes.
**Change:** [Recurring related tasks Section 8.3](../specs/recurring-related-tasks.md#83-individual-restoration-suppression-after-source-cancellation)
defines a supported assignment-level veto after source-only cancellation, even
when the task is terminal and the binding retired. Add a provisional command,
persistent evidence/readback and required fixture cases. Suppression-first blocks
restoration; restoration-first makes the stale veto fail without implicitly
cancelling a successor. Preserve D-01–05, other assignments and all terminal/
attempted history. Exact field/enum/preimage codification remains pending.
**Verification:** Existing documentation/scaffold/implemented-contract declaration
checks pass **12 tests (0.359 seconds)**. All **393 local Markdown link targets
in ten documents**, new-leaf section anchors and diff hygiene pass. The
[local follow-up](../whetstone_runs/recurring-related-tasks-design-evaluations-001/minor-patch-followup.md)
records the patch; original audit reports/feedback/counts and reviewed source
hashes are preserved. This is not runtime suppression/race test evidence.
**Boundary:** No audit rerun, source report rewrite, ratification, implementation,
ledger access, migration, delivery, commit or push is authorized by this patch.
**Checkpoint authorization (2026-11-08):** The operator subsequently requested a
local commit of the amended leaf and supporting review/patch tracking. Exclude
the pre-existing `AGENTS.md` edit. Generated Whetstone run artifacts remain local
under the repository's existing ignore rule; the recorded verdicts and local
patch status are retained here. No push or additional review is authorized.
**Next:** Report the applied clarification before separately directed checkpoint,
technical contract closure or a focused external recheck.

### SPINE-079 — Close recurring-task storage, identity and command contracts

**Status:** Done — detailed human-readable technical drafts written and locally
verified (2026-11-08), not ratified. Subsequent SPINE-080 review requires three
major boundary/dependency corrections; this entry is not review acceptance. Preserve approved
D-01–05 and the individual restoration veto. No runtime, machine schemas/fixtures,
migration, external review, commit, push or deployment is included.
**Scope:** Focused physical-storage/identity and command companions beneath the
logical recurring-related-task leaf: canonical configuration and source proofs,
constraints and indexes, bounded progress, edit/retirement intent, all-writer
freshness, replay, clock/cursor rules and verification oracles. Existing source
recurrence and ordinary child identities retain their owning contracts.
**Artifacts:** [Storage/identity/lineage](../specs/recurring-related-task-storage.md)
specifies a relational header/history layout with canonical immutable payloads,
per-rule slot reservations, linked task generations, source-only cancellation and
suppression evidence, bounded edit/retirement intents, indexed invalidation and
migration/rollback. [Commands](../specs/recurring-related-task-commands.md) specifies
the seven proposed local operations, exact configuration/read branches, complete-unit
budgets, commit-time future-due checks, closed effects/reasons/errors, replay and
purpose/ledger-bound HMAC continuation. The logical owner delegates minimally;
the Spine-wide storage owner, command authority and indexes retain their roles.
**Support boundary:** Exact selectors and validated one-to-one carry-forward proof
can retain a task. Arbitrary changed recurrence topology without authoritative
mapping remains decision-required; no ordinal/nearest-time pairing, inferred
novelty or client-authored mapping is introduced. Pending edits/retirement gate
obsolete work; no-op clocks/empty rolling horizons do not write progress.
**Preservation:** The pre-existing `AGENTS.md` amendment is unrelated and remains
untouched. Environment-specific release/deployment considerations stay outside
these specifications. Ambiguous source continuity is not inferred from timestamps
or occurrence ordinals.
**Verification:** Documentation/scaffold/implemented-contract declaration suite:
**12 tests pass**. All **413 local Markdown targets in nine changed documents**,
new-leaf anchors, untracked-leaf whitespace,
`git diff --check` and the unchanged AGENTS SHA-256 are checked. This is prose
verification, not runtime/migration/race or machine-fixture evidence.
**Next:** Separately authorize a bounded buildability review of this technical
closure, then machine-contract/fixture codification and the implementation plan.
**Checkpoint authorization (2026-11-08):** The operator requested committing the
detailed specification closure, excluding the unrelated `AGENTS.md` amendment,
then staging a reviewer-only bounded buildability package. Staging does not
authorize transmitting its new payload, launching a reviewer or pushing commits.

### SPINE-080 — Bounded buildability review of recurring-task technical closure

**Status:** Done — approved single reviewer pass completed (2026-11-08):
**needs_revision**, **boundary_preserved=false**, **0 blockers / 3 majors /
0 minors / 0 nits**. Review execution is complete; technical acceptance is not.
The operator requested staging after the SPINE-079 local
checkpoint `0a33da39d69da874b13b60273a019e09b03e42b0`; no push is authorized.
**Package:** [Audit notes](../whetstone_runs/recurring-related-task-technical-buildability-audit-001/audit-notes.md)
enumerate **18 complete specifications**, comprising the logical/storage/command
drafts and their preserved owners. The
[prepared manifest](../whetstone_runs/recurring-related-task-technical-buildability-audit-001/prepared-inputs.json)
binds all source bytes, notes, pinned adapter and complete built-in buildability
prompt. Source bytes: **878,001**; rendered prompt: **893,073 characters /
893,501 UTF-8 bytes**. No runtime, machine schemas or old review reports are inputs.
**Reviewer:** One `audit-change` pass, real built-in `buildability`, stable Whetstone
`0.1.0` checkpoint `6e19fe3e72dedda50a372781a43c08e5d7e7480a`, Codex CLI
`0.166.0-alpha.6`, `gpt-6.1-sol`, explicit medium reasoning, 1200-second timeout.
**Focus:** Physical keys/history, source proof/novelty, stable child generation,
command/projection closure, adoption/retirement progress, bounded pages/cursors,
clock/replay/races, all-writer attempt freshness, migration and no idle writes.
Preserve D-01–05 and the suppression action; no scope expansion or heuristic mapping.
**Guard:** [Launcher](../whetstone_runs/recurring-related-task-technical-buildability-audit-001/run-review.py)
defaults to local verification. Execution requires actual approval bound to the
manifest/notes hashes in the
[status record](../whetstone_runs/recurring-related-task-technical-buildability-audit-001/execution-status.json),
then normal tool permission for nested CLI state. It refuses changed source,
checkpoint/runtime/adapter/prompt/CLI or an existing attempt. The
[authorization record](../whetstone_runs/recurring-related-task-technical-buildability-audit-001/authorization.md)
records the actual operator approval and its exact manifest/notes hashes. Audit
artifacts remain local under the existing ignore rule.
**Boundary:** Reviewer-only; no source edits, Editor, convergence loop, ratification,
runtime implementation, ledger access, migration, delivery, deployment or push.
Subsequent machine schemas/computed fixtures are explicitly not delivered by this
review. Its result is not whole-feature runtime acceptance or convergence.
**Outcome:** The [persisted report](../whetstone_runs/recurring-related-task-technical-buildability-audit-001/change_audit/change_audit_report.md)
and [execution summary](../whetstone_runs/recurring-related-task-technical-buildability-audit-001/execution-summary.md)
record all three in-scope majors: BF-001 missing normative selector-table/key/
producer dependency; BF-002 unspecified distinct per-reminder intent creation
discriminator; BF-003 child owner domain/atomic ownership evidence inconsistent
with definition-rendering admission. The boundary flag describes the proposed
ownership contract, not an audit process violation or confirmed runtime defect.
**Integrity:** Process exit 0; all 18 source hashes, notes, complete prompt and
runtime/CLI/adapter remain unchanged. No source correction or further audit was
performed. Original report/feedback bytes are preserved; local run artifacts
remain ignored. The unrelated `AGENTS.md` amendment is unchanged.
**Next:** SPINE-081 records the subsequently authorized local manual amendment;
a focused external recheck still precedes machine schemas/computed fixtures.
Original finding counts/verdict are unchanged. No automatic patch/review loop.

### SPINE-081 — Bounded amendment for recurring-task buildability findings

**Status:** Done — operator-authorized manual specification patch applied and
locally verified (2026-11-08) for SPINE-080 BF-001–003; the subsequent focused
SPINE-082 recheck passed with zero findings and boundary preserved.
No runtime, schema/DDL, machine-fixture generation, new audit, commit, push or deployment.
**Assessment:** Agree with all three as normative gaps, not confirmed runtime
defects. Existing recurrence selector storage and per-policy authoring-token
machinery already exist; document/reuse them. Restrict generated item ownership
to subject/group, explicitly establish existing owner/header history atomically,
and preserve ordinary local create/rendering behavior outside this new family.
**Preservation:** Keep D-01–05, immutable identities/history, original audit reports,
and the pre-existing `AGENTS.md`/audit-tracking changes. No implicit ownership
transfer, creator entitlement, access grant or disclosure approval.
**Changes:** Recurrence/ontology/binding owners now identify existing selector
storage, exact FK and insert-versus-reuse validation. Notification/create/profile
owners register the already-implemented policy-key creation-token convention;
the new family closes generation-specific reminder mapping without rewriting
old IDs. Logical/storage/command drafts restrict child owners to subject/group,
create the existing owner/header history before presentation/work, record real
actor/receipt evidence and access-epoch change, and exclude ownership transfer.
Permissions/rendering owners preserve current ordinary local creation and grants.
**Evidence:** [Manual follow-up](../whetstone_runs/recurring-related-task-technical-buildability-audit-001/manual-patch-followup.md)
distinguishes verified gaps from runtime claims and preserves original reports.
Existing doc/declaration, create/profile and selected-binding checks pass
**39 tests**; pure no-ledger identity checks and static DDL dependency checks pass.
Local links/new anchors, diff hygiene and unchanged AGENTS bytes are verified.
This is not new-family runtime or migration test evidence.
**Next:** SPINE-082 records the separate clean focused recheck; machine schemas/
computed fixtures are the next separately selected step. No ratification or
change to the original audit's three-major/false-boundary report is claimed.
**Checkpoint/recheck request (2026-11-08):** The operator requested a local commit
of the bounded patch and related audit tracking, then a focused buildability
recheck. Exclude the unrelated `AGENTS.md` amendment. Prepare a new exact payload
and approval record; the earlier 18-file approval does not approve changed source
bytes or an additional reviewer request. No push is authorized.

### SPINE-082 — Focused buildability recheck of BF-001–003

**Status:** Done — approved focused pass completed (2026-11-08): **pass**,
**boundary_preserved=true**, **0 blockers / 0 majors / 0 minors / 0 nits**.
SPINE-081 patch checkpoint:
`d1631670eff8b718b5a6cff2c839885f884bb2b8`. No push is authorized.
**Package:** [Audit notes](../whetstone_runs/recurring-related-task-technical-buildability-audit-002/audit-notes.md)
list **13 inputs: 12 complete specifications plus original BF-001–003 feedback**.
The [prepared manifest](../whetstone_runs/recurring-related-task-technical-buildability-audit-002/prepared-inputs.json)
binds their ordered paths, bytes/hashes, notes, adapter and full built-in prompt.
Inputs: **609,337 bytes**; prompt: **623,658 characters / 624,065 UTF-8 bytes**.
Prior feedback is historical evidence, not normative authority or a file to rewrite.
**Focus:** Exact selector authority/producer/reuse; distinct reminder tokens and
real outer attribution; explicit subject/group child ownership/header/history/
epoch before disclosure/work. Recheck the three findings and patch-introduced
regressions only; preserve D-01–05, ordinary create behavior and frozen identities.
**Execution:** One reviewer-only `audit-change`, built-in `buildability`, stable
Whetstone `0.1.0` checkpoint `6e19fe3e72dedda50a372781a43c08e5d7e7480a`,
Codex CLI `0.166.0-alpha.6`, `gpt-6.1-sol`, explicit medium reasoning and
1200-second timeout. No Editor, convergence, automatic retry or source mutation.
**Guard:** The [launcher](../whetstone_runs/recurring-related-task-technical-buildability-audit-002/run-review.py)
defaults to local verification and refuses source/checkpoint/runtime/adapter/CLI/
prompt drift, missing approval hashes or an existing attempt. The
[authorization](../whetstone_runs/recurring-related-task-technical-buildability-audit-002/authorization.md)
and [status](../whetstone_runs/recurring-related-task-technical-buildability-audit-002/execution-status.json)
record the actual operator approval and manifest/notes hashes. Original run artifacts are unchanged; new artifacts
remain local under the existing ignore rule. The unrelated AGENTS edit is excluded.
**Outcome:** The [persisted report](../whetstone_runs/recurring-related-task-technical-buildability-audit-002/change_audit/change_audit_report.md)
and [execution summary](../whetstone_runs/recurring-related-task-technical-buildability-audit-002/execution-summary.md)
show empty feedback and no remaining findings within the BF-001–003/patch-regression
scope. No per-ID reviewer narrative was supplied; do not invent broader endorsement.
Process exit 0; all approved inputs, notes, prompt, runtime/adapter/CLI and AGENTS
bytes unchanged. Original audit-001 verdict/counts/reports are preserved.
**Next:** Separately select machine schemas/computed fixtures, then their review
and implementation plan. This scoped result is not convergence, ratification,
whole-feature runtime acceptance or permission to implement/deploy. No runtime,
ledger/migration, send, deployment, commit or push occurred during review.

### SPINE-083 — Codify recurring-task machine contracts and computed fixtures

**Status:** Done — source-only machine codification (2026-11-08) after the clean
SPINE-082 recheck. SPINE-084–090 records correction/review through clean residual
rechecks; SPINE-091 ratifies the source family (2026-11-09). Source-only schemas, capability/dependency manifest, computed
wire/identity/cursor/model fixtures and offline contract tests are present.
No runtime registration, handler/worker behavior or DDL/migration is implemented
by source codification. Later reviews/checkpoints are recorded in their own entries.
**Authority:** Preserve the reviewed logical/storage/command leaves and D-01–05.
Record mechanical wire-name/representation closure explicitly where prose used
descriptive tuples; do not invent product policy or treat offline model evidence
as runtime concurrency, transaction, migration or delivery proof.
**Preservation:** Keep existing AGENTS and review-tracking changes; do not alter
frozen schemas, installed HTTP registries/pins or packaged runtime declarations.
**Artifacts:** [Machine companion](../specs/recurring-related-task-machine-contract.md),
[capability/dependency manifest](../contracts/recurring-related-tasks.v1.json),
[fixture manifest](../contracts/recurring-related-task-fixture-manifest.json),
[21 source-only schemas](../contracts/schemas/recurring-related-tasks/), and
[offline contract tests](../tests/test_recurring_related_task_contracts.py).
The explicit offline closure binds 29 resources, including eight existing delegated
schemas. No frozen schema or runtime registry is changed. The corpus contains
70 wire fixtures (59 valid, 11 intentionally invalid), 85 canonical preimage/hash/ID
vectors, five purpose-specific cursor/HMAC vectors and 39 finite decision witnesses.
Mutually exclusive evidence branches are labelled as alternatives, not a single
ledger snapshot. Eighteen actual runtime proof obligations remain explicitly pending.
**Verification:** The new 14-test module plus existing documentation, declarations,
schedule-create, profile-command and relative-binding regressions pass **53 tests**.
The deterministic stdout-only builder's `--check` verifies all 76 generated
artifacts; focused Ruff and `git diff --check` pass. Existing AGENTS.md bytes are
unchanged; all **414 local Markdown targets** in seven affected documents resolve. Offline
examples do not prove SQL, migration, locking, scheduler or delivery races.
**Next:** Review this machine corpus before ratification and the selected runtime
implementation plan. No external review, commit or push was performed in this step.
**Checkpoint/review preparation (2026-11-08):** The operator requested a local
commit of the cohesive machine corpus and supporting review/codification tracking,
then preparation of a reviewer-only bounded machine-contract review. Exclude the
unrelated `AGENTS.md` edit. External transmission requires separate exact-payload
approval; no push, runtime implementation or migration is authorized.
**Checkpoint:** `9e8260d59b5a4b4949c48d9425979c9492889c12` —
`Define recurring-task machine contracts and computed fixtures`. The final selected
suite passed 53 tests before commit. No push; AGENTS.md was excluded.

### SPINE-084 — Bounded consistency review of recurring-task machine corpus

**Status:** Done — all three approved reviewer-only assessments completed
(2026-11-08), each `needs_revision` and `boundary_preserved=false`. Combined:
**0 blockers / 4 majors / 6 minors / 0 nits**, ten distinct in-scope findings.
Assessment completion does not close the findings, ratify the corpus or authorize implementation.
The original approved attempt remains `audit_failed` at client
`turn/start`: **1,402,443 characters** exceeded the **1,048,576-character** cap.
No semantic verdict exists for the oversized attempt; the valid replacement
assessments are recorded below. Its failure was setup recovery, not source feedback.
**Scope:** One reviewer-only `audit-change` of SPINE-083's source-only machine
codification: schema/spec/delegated-resource consistency, closed wire projections,
canonical preimages/digests, policy tokens/ownership, evidence equality, effects/
errors/replay/previews, bounded cursors and honest offline/runtime proof boundaries.
Preserve D-01–05 and BF-001–003 closure. No redesign, Editor, convergence, source
mutation, implementation, migration, ledger access, send or deployment.
**Checkpoint:** `9e8260d59b5a4b4949c48d9425979c9492889c12`.
**Original failed package:** [Audit notes](../whetstone_runs/recurring-related-task-machine-contract-audit-001/audit-notes.md)
enumerate **121 inputs**: four complete feature leaves, three machine manifests,
29 complete schema resources, 70 wire fixtures, four computed/evidence/model
corpora, the builder and offline tests, complete storage-atomicity context and
eight exact named-section authority extracts. The
[prepared manifest](../whetstone_runs/recurring-related-task-machine-contract-audit-001/prepared-inputs.json)
binds ordered input bytes/hashes, original context-source hashes/ranges, notes,
launcher, adapter and full built-in prompt. Omitted authority sections are outside
this audit; excerpts are exact text, not summaries. Inputs **1,357,788 bytes**;
prompt **1,402,443 characters / 1,402,845 UTF-8 bytes**. No AGENTS.md, ledger,
environment configuration or live credentials are included.
**Execution pins:** Stable Whetstone `0.1.0`, checkpoint
`6e19fe3e72dedda50a372781a43c08e5d7e7480a`; Codex Reviewer `gpt-6.1-sol`, explicit
medium reasoning, installed CLI `0.167.0-alpha.3.2`, built-in `consistency`,
1200-second timeout. CLI version differs from prior audit-002 and is recorded
explicitly; no model/runtime fallback.
**Guard:** [Launcher](../whetstone_runs/recurring-related-task-machine-contract-audit-001/run-review.py)
defaults to local verification; checks checkpoint, source/copy/section/prompt/
runtime/CLI/adapter/launcher hashes; refuses absent exact approval or an existing
attempt. [Authorization](../whetstone_runs/recurring-related-task-machine-contract-audit-001/authorization.md)
and [execution status](../whetstone_runs/recurring-related-task-machine-contract-audit-001/execution-status.json)
record the operator's explicit 121-input/notes/context/copies approval and exact
manifest/notes hashes. Run artifacts remain local under the existing ignore rule.
**Local verification:** `--verify-only` returns `verified_not_sent` for all 121
inputs and the exact rendered prompt. This is payload verification, not a model
review or readiness verdict. The original review roots remain unchanged.
**Attempt evidence:** The original
[report](../whetstone_runs/recurring-related-task-machine-contract-audit-001/change_audit/change_audit_report.json)
and [concise execution summary](../whetstone_runs/recurring-related-task-machine-contract-audit-001/execution-summary.md)
record `input_too_large`. Nested CLI exited 1; Whetstone/guard exited 0 while
persisting the failure. No feedback file exists. Zero report counts do not mean
a clean audit. Post-attempt hashes/runtime/CLI checks pass; all 121 inputs,
source specs/contracts and AGENTS bytes are unchanged. No automatic retry occurred.
**Replacement preparation:** The operator requested staging smaller overlapping
packages, not sending them. The [approval packet](../whetstone_runs/recurring-related-task-machine-split-review-001/README.md)
and [coverage map](../whetstone_runs/recurring-related-task-machine-split-review-001/review-map.json)
account for all 121 original exact inputs with no hidden additions or omissions:

- [A: storage/identity](../whetstone_runs/recurring-related-task-machine-audit-002-storage-identity/audit-notes.md)
  — 27 inputs, full prompt **908,478 characters / 908,675 UTF-8 bytes**, headroom 140,098 characters.
- [B: authoring/lifecycle](../whetstone_runs/recurring-related-task-machine-audit-003-authoring-lifecycle/audit-notes.md)
  — 96 inputs, full prompt **856,114 characters / 856,376 UTF-8 bytes**, headroom 192,462 characters.
- [C: reads/integration](../whetstone_runs/recurring-related-task-machine-audit-004-reads-integration/audit-notes.md)
  — 64 inputs, full prompt **916,046 characters / 916,306 UTF-8 bytes**, headroom 132,530 characters.

Every guarded launcher passes local `--verify-only`, enforcing complete source/
context/schema/prompt/runtime hashes and a **950,000-character** staging ceiling.
The 18 original failed-run files and all machine/source/AGENTS bytes remain unchanged.
Each replacement now has independent authorization/status recording the operator's
fresh approval of all three exact inventories, respective notes, built-in reviewer/
consistency-profile context and generated copies. Old approval was not inherited.
Source-only runtime/ledger boundaries and execution pins remain unchanged; all
pre-send guards pass. No review was launched during the earlier preparation.
**Results:** [A report](../whetstone_runs/recurring-related-task-machine-audit-002-storage-identity/change_audit/change_audit_report.md)
records 2 majors / 1 minor; [B report](../whetstone_runs/recurring-related-task-machine-audit-003-authoring-lifecycle/change_audit/change_audit_report.md)
1 major / 3 minors; [C report](../whetstone_runs/recurring-related-task-machine-audit-004-reads-integration/change_audit/change_audit_report.md)
1 major / 2 minors. The [reconciled summary](../whetstone_runs/recurring-related-task-machine-split-review-001/review-summary.md)
retains all ten findings and the manual next-step recommendation. Majors concern
recurrence-key encoding, independently verifiable source/lineage proof inputs,
the missing D=B adoption branch, and cursor rejection/error-ordering oracles.
Minors concern composed reminder witnesses, blocked-unit/page wording, assignee
deduplication, failure fields, read watermarks and blocked-child policy mappings.
**Integrity:** All three guarded processes exited 0 with valid feedback/reports;
actual manifests match approved ordered paths/hashes and client identity. The
entire 121-input union, frozen coverage map, 18 oversized-attempt files and AGENTS
bytes remain unchanged. No specification/contract/fixture/test/runtime patch,
Editor, automatic retry, ledger access, migration, send, deployment, commit or push.
**Follow-up:** The operator authorized bounded manual corrections under SPINE-085;
its local verification does not revise these original external verdicts.
**Next:** Stage fresh exact-hash rechecks of the corrected corpus when selected.
Preserve D-01–05 and all
existing ownership/identity/notification boundaries. No clean corpus-closure,
ratification, convergence or runtime-implementation claim is made.

### SPINE-085 — Correct recurring-task machine-review findings

**Status:** Done locally (2026-11-08) — all ten agreed A/B/C findings patched with
focused offline regression evidence. Not externally rechecked or ratified.
**Scope:** Source-only specs/schemas, deterministic computed fixtures and offline
oracles for occurrence-key bytes, positive source/lineage evidence, composed
multi-policy identities, three-way adoption, blocked-unit/page wording, raw versus
normalized assignee sets, exact failure fields, cursor rejection/precedence and
cross-surface catalog/policy mappings. Preserve D-01–05 and existing frozen owners.
**Boundary:** No runtime handler/worker/DDL/migration or registration changes,
live ledger, sends, new external audit, ratification, commit, push or deployment.
Keep all original review reports/manifests and pre-existing AGENTS/tracking edits.
Changed source will intentionally stale the old exact-payload guards; do not
rewrite their inventory or claim an external recheck.
**Changes:** Preserve recurrence's encoded occurrence key rather than substituting
a digest; regenerate dependent identities. Retain twelve normalized source
snapshots and nine bounded source-proof cases with independently checked hashes,
copy/COUNT/union/retarget/novelty evidence. Retain profile-plus-custom composition,
distinct intent tokens and replacement/copy-forward preimages. Correct D=B
adoption preservation, successful blocked selection versus failed-page wording,
raw duplicate-assignee normalization, exact failure fields, read watermarks and
blocked-task policy mappings. Add 29 cursor outcome cases, including invalid and
stale contexts and precedence over later expected-fact errors. The independent
source checker is explicitly limited to the finite WEEKLY fixture shapes and
64 candidate steps, not a runtime resolver. The standalone stdout-only builder
also has a direct-entrypoint regression.
**Verification:** **79 tests passed**: 62 selected machine/scaffold/documentation/
declaration/scheduling/profile/binding regressions and 17 existing recurrence/
occurrence/frozen-contract tests. All **80 generated artifacts** reproduce exactly
(72 wire fixtures, six computed/evidence/model corpora and two manifests); the
offline schema closure contains 30 resources. Focused Ruff, formatting and
`git diff --check` pass. Pre-existing AGENTS.md bytes and all 18 inventoried
oversized-attempt artifacts remain unchanged; original A/B/C reports are retained.
No runtime `src/`, installed/frozen schema, migration or registration changed.
**Next:** A focused fresh-payload external recheck is the next review gate when
authorized. Old payload approvals and their source hashes are not reused. This
local correction is not whole-corpus closure or implementation authorization.
**Checkpoint:** `183724882a6084932cfa2a520f710cbd1466aa5f` —
`Correct recurring-task machine contracts and regression evidence`. All 79 selected
tests and exact regeneration passed again before commit. The unrelated AGENTS.md
change was excluded; no push occurred. Focused recheck preparation is SPINE-086.

### SPINE-086 — Stage focused recurring-task machine-correction rechecks

**Status:** Done — preparation only (2026-11-08); all four packages verify locally
as `verified_not_sent`. Fresh exact-payload external approval remains pending.
**Scope:** Reviewer-only `audit-change`, built-in `consistency`, against correction
checkpoint `1837248`. The [approval packet](../whetstone_runs/recurring-related-task-machine-rechecks-001/README.md)
and [finding map](../whetstone_runs/recurring-related-task-machine-rechecks-001/review-map.json)
assign all ten prior findings exactly once, with overlapping complete schema/code/
authority context. This is focused finding coverage, not a repeat of every original
121-input review file or a whole-feature convergence run.

- [A: identity/composition](../whetstone_runs/recurring-related-task-machine-audit-005-identity-composition-recheck/audit-notes.md)
  — **32 inputs**, 943,477 full prompt characters; A/F-001 and A/F-003.
- [B: source proofs](../whetstone_runs/recurring-related-task-machine-audit-006-source-proof-recheck/audit-notes.md)
  — **26 inputs**, 850,516 characters; A/F-002.
- [C: authoring](../whetstone_runs/recurring-related-task-machine-audit-007-authoring-recheck/audit-notes.md)
  — **93 inputs**, 781,200 characters; B/FB-001–004.
- [D: reads/cursors](../whetstone_runs/recurring-related-task-machine-audit-008-read-cursor-recheck/audit-notes.md)
  — **68 inputs**, 908,100 characters; C/fb_001–003.

**Guards:** Each ordered payload, notes, exact source-hashed named-section context,
schema-reference closure, checkpoint, shared finding map, prior artifact hashes,
launcher/adapter/runtime/CLI and complete built-in prompt is bound and locally
verified. Prompt ceiling remains 950,000 characters below the observed 1,048,576
client cap; no unmeasured trimming or fallback. Explicit staged pins: stable
Whetstone 0.1.0 / `6e19fe3e72dedda50a372781a43c08e5d7e7480a`, Codex CLI
0.167.0-alpha.3.2, `gpt-6.1-sol`, medium reasoning, 1200 seconds. Exact inventories
are in each `prepared-inputs.json`; no AGENTS/environment/ledger/credentials.
**Authorization:** All four status files explicitly deny external-send approval;
no reviewer launched and no `change_audit` output exists. Old A/B/C approvals are
not inherited. Normal execution access is still required after affirmative new
approval. No Editor, source change, implementation, migration, send or deployment
is part of preparation. New artifacts remain local under the existing ignore rule;
these tracking additions follow the selected commit and are not yet committed.
**Next:** Obtain exact A/B/C/D payload approval, then execute and monitor each
bounded assessment separately and reconcile all findings/shared seams. No clean
machine-corpus closure, ratification or runtime implementation is claimed.
**Approval follow-up:** The operator explicitly approved the four exact packages,
notes, built-in context and generated copies. Fresh authorization records bind
each unchanged manifest/notes hash; execution is tracked separately below.

### SPINE-087 — Execute focused recurring-task machine-correction rechecks

**Status:** Done — all four explicitly approved reviewer-only assessments
completed (2026-11-08). Combined **0 blockers / 1 major / 1 minor / 0 nits**;
the machine corpus still needs correction and is not ratified.
**Scope:** Only SPINE-086's exact 32/26/93/68-input packages against `1837248`,
stable Whetstone, built-in consistency, GPT-6.1 Sol at medium reasoning. Verify
each payload, runtime, destination and full prompt before launch. Preserve source
bytes and all old review evidence; record persisted results independently of
process exit codes. No automatic retry, source patch, Editor, implementation,
ledger access, migration, send, deployment, commit or push.
**Results:** [Terminal reconciliation](../whetstone_runs/recurring-related-task-machine-rechecks-001/review-summary.md).
A passes with no findings; B returns needs-revision, boundary false, one major;
C passes with minor clarification, boundary true, one minor; D passes with no
findings. B/F-001 leaves original A/F-002 incomplete: successor fixture segment
ancestry still says `initial` rather than the producing/copying predecessor,
and hash checks do not independently reject that relationship. C/FB-001 leaves
original B/FB-004 incomplete: two authoring configuration failure fixtures still
name reconcile, and tests omit command from their code/field comparison.
**Verification:** All four processes exited 0 with valid reports/feedback, not
merely empty failure counts. Actual submitted manifests exactly match approved
ordered paths/hashes, notes and reviewer identity. All four post-review guards
pass; 44 inventoried prior artifacts and AGENTS bytes remain unchanged. There
were no source patches between reviews. Local authorization/status and tracking
changes are uncommitted; no push, runtime work or automatic retry occurred.
**Next:** Seek authorization for the two narrow source-only corrections and
regression tests, then freshly stage the affected rechecks. Original approval
does not authorize changed payloads or implementation. No whole-corpus closure
or convergence claim is made.

### SPINE-088 — Correct the two focused machine-recheck residuals

**Status:** Done — both SPINE-087 residuals patched locally (2026-11-08) with
independent regressions; the SPINE-090 focused rechecks passed (2026-11-09).
Not ratified or implemented.
**Scope:** Correct successor fixture segment ancestry without changing runtime
normalizers, regenerate affected identities/evidence, reject self-consistently
hashed invalid ancestry, and align authoring failure examples with matching
command/code/field branches. Preserve existing historical ancestry and all
working-tree changes; old review artifacts and approvals remain immutable.
**Boundary:** No runtime behavior, migrations, ledger access, new external audit,
ratification, commit, push or deployment.
**Changes:** Fixture construction explicitly supplies the producing/copying
predecessor revision for successor segments, including matching preview inputs
used for deterministic copy IDs. This is scoped to newly constructed fixture
facts, not a historical-row rewrite or runtime-normalizer change. Independent
snapshot checking now separates identity/hash verification from ancestry; the
new regression constructs successors with valid hashes but `initial` or an
unrelated stable source revision, proves their mathematical identities valid,
then rejects their ancestry. Regenerated seven affected artifacts, including
proof/lineage identities and suppression references. The two authoring failures
now model update of immutable `configuration.task_owner` and unavailable
`configuration.notification_plan` disclosure; independent tests assert all 13
command/code/field triples. Reconcile per-assignment decision-required semantics
remain unchanged. The machine companion is draft.3 with explicit oracle scope.
**Verification:** **80 selected tests passed**, including 24 source-only machine
tests and existing scheduling/profile/binding/recurrence regressions. All **80
generated artifacts** reproduce exactly; focused Ruff, formatting and
`git diff --check` pass. Original source owner specifications, public schemas,
runtime `src/`, old audit inputs/reports, all 44 inventoried prior artifacts and
AGENTS bytes are unchanged. Pre-existing tracking changes remain intact. No new
audit, ledger access, runtime work, commit or push occurred.
**Next:** Checkpoint and freshly stage focused rechecks of the affected proof and
failure branches when requested. The old source-bound guards are intentionally
stale after correction; do not refresh their frozen hashes or reuse old approval.
Local verification does not establish external closure or implementation readiness.
**Checkpoint:** `d5744bad53fa820eb9e6c132df427bf601871a78` —
`Correct recurring-task fixture ancestry and failure attribution` (2026-11-09).
All 80 selected tests, exact 80-artifact regeneration, focused Ruff and diff
hygiene passed again before commit. AGENTS.md was excluded; no push occurred.
Fresh focused recheck preparation follows under SPINE-089.

### SPINE-089 — Stage the two residual machine-contract rechecks

**Status:** Done — preparation only (2026-11-09). Both guarded launchers return
`verified_not_sent`; fresh exact-payload external approval remains pending.
**Scope:** Reviewer-only `audit-change`, built-in `consistency`, against corrected
checkpoint `d5744ba`, preserving the earlier clean A/D reports rather than rerunning
all four scopes. The [approval packet](../whetstone_runs/recurring-related-task-machine-residual-rechecks-001/README.md)
and [finding map](../whetstone_runs/recurring-related-task-machine-residual-rechecks-001/review-map.json)
bind the two residuals and all overlap/context explicitly:

- [B: successor ancestry](../whetstone_runs/recurring-related-task-machine-audit-009-source-ancestry-recheck/audit-notes.md)
  — **26 inputs**, **854,569** full prompt characters, B/F-001 from audit-006.
- [C: failure attribution](../whetstone_runs/recurring-related-task-machine-audit-010-failure-attribution-recheck/audit-notes.md)
  — **46 inputs**, **659,414** characters, C/FB-001 from audit-007.

**Verification:** Ordered input/notes/source-context/schema-reference hashes,
committed checkpoint, two-finding coverage, prior artifact preservation, launcher,
adapter/runtime/CLI and complete built-in prompts all verify locally. Complete
included schemas are transitively closed (11 and 17 documents); authority excerpts
are exact source-hashed named sections, never summaries. Both prompts are under
the 950,000-character staging ceiling and observed 1,048,576-character client cap.
**Pins:** Stable Whetstone 0.1.0 / `6e19fe3e72dedda50a372781a43c08e5d7e7480a`,
Codex CLI 0.167.0-alpha.3.2, `gpt-6.1-sol`, explicit medium reasoning and 1200 seconds.
Exact inventories and full prompt hashes are in each `prepared-inputs.json`.
**Authorization/boundary:** Both status files deny external-send approval; no
reviewer launched and no `change_audit` output exists. Old approvals and frozen
review inputs are not rewritten or reused. No Editor, source mutation, runtime
work, migration, ledger access, notification send, deployment, ratification or
convergence is part of staging. AGENTS.md remains unchanged and uncommitted;
only new preparation tracking follows the selected commit. No push occurred.
**Next:** Obtain approval of both exact payloads, notes, built-in consistency
context and generated copies, then run and monitor each independently through its
normal permission mechanism. Reconcile results with retained clean A/D evidence;
neither local staging nor an individual pass establishes whole-corpus closure.
**Approval follow-up:** The operator explicitly approved both exact packages,
notes, built-in review context and generated copies using GPT-6.1 Sol at medium
reasoning. Fresh package authorization records bind the unchanged manifest and
notes hashes; execution is recorded separately below.

### SPINE-090 — Execute the two residual machine-contract rechecks

**Status:** Done (2026-11-09) — both approved reviewer-only assessments completed
with `pass`, preserved boundaries and **0 blockers / 0 majors / 0 minors / 0 nits**.
**Scope:** SPINE-089's 26-input successor-ancestry and 46-input failure-attribution
packages at `d5744ba`, stable Whetstone, built-in consistency, GPT-6.1 Sol at medium
reasoning. Preserve all source bytes, old review evidence and working-tree edits.
No source patch, Editor, runtime work, migration, ledger access, notification send,
deployment, commit, push or automatic retry.
**Results:** [Terminal reconciliation](../whetstone_runs/recurring-related-task-machine-residual-rechecks-001/review-summary.md).
Audit-009 source ancestry and audit-010 failure attribution have empty structured
feedback arrays. The two residuals receive no remaining or introduced findings;
retained clean A/D evidence and unchanged composition/cursor/read fixtures are
reconciled without claiming a new full-corpus review.
**Verification:** Both processes exited 0 and produced valid reports; submitted
ordered paths/hashes, notes and configured reviewer pins match approval. All
post-review guards pass; 88 prior artifacts and AGENTS bytes remain unchanged.
**Metadata caveat:** Audit-010's generated reviewer.model says `gpt-6`; its approved
launcher/actual manifest and inspected pinned adapter request `gpt-6.1-sol` with
medium reasoning. Raw feedback is preserved. Generated self-description is not
runtime attestation; ephemeral CLI mode retains no independent session record.
No fallback is present in the inspected launch path. This caveat is recorded
separately from semantic findings and is not silently rewritten.
**Boundary:** No source edit, Editor, runtime work, ledger access, migration,
notification send, deployment, commit, push or retry occurred. Tracking and local
execution artifacts remain uncommitted. No convergence or automatic ratification.
**Next:** Seek explicit ratification, then prepare the implementation plan and its
pending runtime verification obligations. No reported in-scope machine findings
remain outstanding in the reviewed chain; passing offline review is not runtime proof.

### SPINE-091 — Ratify recurring-task contracts and prepare delivery plan

**Status:** Done (2026-11-09) — operator-authorized source contract ratification
and four-slice implementation plan complete; runtime implementation not started.
**Scope:** Accept the reviewed logical/storage/command/machine family as v1.0.0,
align source manifest/schema annotation/fixture status labels, preserve all wire
shapes and identity bytes, and allocate all 18 runtime obligations to substantial
implementation checkpoints. Preserve existing AGENTS/tracking changes and raw
audit evidence, including the generated model-label caveat.
**Boundary:** Runtime declarations, command/web registries, package/schema
versions and migration files remain unchanged. No ledger access, external review,
notification send, commit, push or deployment.
**Changes:** All four feature leaves accepted v1.0.0; descriptor and source-only
fixture/closure statuses ratified, five schema title annotations aligned and
closure hashes regenerated. Existing source-only boundary tests now require
ratified status while retaining unimplemented/undeclared/unregistered guards.
README/spec index and current backlog status reflect acceptance, not delivery.
The existing implementation plan now defines four substantial checkpoints for
one complete feature, R1–R4 below, with every RRT-01–18 obligation mapped once
to concrete real-test evidence and a final activation gate. Product D-01–05,
trusted-local exposure and all wire/normalization/identity/limit semantics are unchanged.
**Verification:** **80 selected tests passed**; all **80 deterministic artifacts**
reproduce; focused Ruff/formatting, local Markdown targets/added anchors and
`git diff --check` pass. Mechanical comparison confirms the 20 family schema
validation semantics and descriptor/fixture content are unchanged except status/
title metadata; closure resource paths are identical and all hashes current.
All 18 runtime obligations remain pending. Runtime/package/migration declarations,
AGENTS bytes, raw reviews and 88 inventoried prior audit artifacts are preserved.
No runtime work, external audit, commit or push occurred.
**Checkpoint:** Ratification and plan committed as `5ed85be`; AGENTS.md excluded.
The operator then authorized SPINE-092/R1. No push was requested.
**Next:** Follow SPINE-092's implementation evidence; retain the source-only
activation boundary until R4, rather than treating ratification as runtime support.

### SPINE-092 — R1: recurring-task persistence and source identity

**Status:** Done, internal checkpoint (2026-11-10) — operator authorized R1 after
ratification/plan commit `5ed85be`. R1 committed as `bc96a1d`; no push.
**Scope:** Exact physical records/constraints/indexes and ordered migration,
canonical decoders/identities, authentic bounded source proof and lineage.
Existing items/selectors/owners/bindings/notification tables retain authority;
no automatic enrollment or public command activation. Choose the next free
migration number during implementation, not in this plan.
**Acceptance:** Actual fresh/populated synthetic migration, rollback/FK/unique/
history rejection, reservation/predecessor races, source identity/COUNT/union/
retarget/novelty fail-closed cases and indexed access plans. Introduce RRT-01/04/
05/18 evidence; detailed work and exit gate are in the
[delivery plan](IMPLEMENTATION_PLAN.md#r1--persistence-and-source-identity-foundation-spine-092).
**Evidence:** Candidate migration 20 implements 15 tables, 27 guards and 11 explicit
indexes without changing normal schema-19 initialization/migration. New canonical
helpers exercise all 110 published vectors. Actual SQLite graph/rollback/drift,
reservation/CAS and physical predecessor races, indexed plans and actual source
membership/COUNT/union/move/exclusion/novelty tests pass. See the
[R1 checkpoint](design-notes/recurring-related-task-r1-checkpoint.md) for exact
test ownership, activation limits and the delegated producer seams; no historical
source facts were repaired. RRT-01/04/05/18 receive foundation evidence only.
**Verification:** Full regression run **1,305 passed / one skipped**; final selected
run **105 passed**, including **25 R1 tests**; focused Ruff, strict mypy on the four
new modules, documentation targets and `git diff --check` pass. See checkpoint
notes for the final-run sequence and non-fatal diagnostics.
**Next:** R1 committed as `bc96a1d`; continue the operator-selected R2 work below.
No public command, automatic generation, delivery or deployment is authorized.

### SPINE-093 — R2: recurring-task commands and manual reconciliation

**Status:** Done — internal manual-engine checkpoint verified (2026-11-13),
following explicit resumption after SPINE-100/RF2 completion. The consolidated
manual acceptance map and final verification appear below. Changes are
committed as `7f35d68`; RF3 is now selected under SPINE-101. R3 and public
activation are not selected or claimed complete.
Prior authorization/evidence remains: R1 checkpoint
and R2, including the narrow prospective producer fixes; R1 committed as `bc96a1d`.
**Scope:** All seven internal command handlers, configuration/enrollment,
read/history/cursors, atomic ordinary task/owner/binding/policy/work creation,
move/cancel/restore/suppress, both adoption scopes and all retirement dispositions.
No partial public family registration or automatic invocation before later gates.
**Acceptance:** Real outer transactions/replay/rollback and no child commits;
strict-future commit and whole-unit budgets; distinct reminder identities and
immutable ownership without grants; lifecycle/adoption/retirement and cursor
positive/negative/race tests. Primary RRT-03/06/07/08/09/10/11/12/15/16/17 proof.
See [R2](IMPLEMENTATION_PLAN.md#r2--command-engine-and-manual-reconciliation-spine-093).
**Progress:** First internal increment implements forward-only copied-segment
ancestry, positive following/COUNT-copy lineage and the exposed COUNT authoring
projection/counting fix. Actual public-command tests consume the new evidence;
retained offline fixtures still reproduce without rewriting history. Internal
create/update/retire/show/list handlers, immutable profile/archetype/route snapshots,
receipt replay, dry-run rollback and purpose-separated cursor/read projections are
implemented behind explicit source-contract injection. No public dispatch changed.
See [R2 foundation](design-notes/recurring-related-task-r2-foundation.md).
**Verification so far:** Full regression run **1,322 passed / one skipped**;
final focused run **88 passed**, including 17 new foundation tests. Focused Ruff,
changed pure-module mypy, documentation targets and diff hygiene pass. R2 changes
were committed as `250b4fa`; no push, live migration, deployment or external audit.
**Continued progress:** The subsequent increment executes internal manual
reconcile/suppression and real ordinary child/owner/binding/profile/policy/work
composition. Selected source move/exclusion/restoration, terminal veto, three-way
adoption, intent conflict resolution and retirement cases now have real transaction
tests. Whole-unit work boundaries restore SQLite and Python finalizer state together.
See [manual-engine evidence and precise exit gaps](design-notes/recurring-related-task-r2-manual-engine.md).
**Latest verification:** Full suite **1,344 tests, OK (one skipped)**; selected
R1/R2/contracts/transactions **91 tests, OK**; overlapping writer parity/lifecycle
selection **73 tests, OK**. All 80 offline artifacts reproduce. Focused Ruff,
nine-file strict typing, compilation, documentation links and diff hygiene pass.
New writer inventories have actual empty/eight-facet and people/rendering parity
coverage. No normal schema/package/public activation changed.
**Remaining:** Exact byte-driven continuation and combined-budget accounting,
complete restoration/custom-policy and managed-set matrices, intent/coverage and
error-precedence closure, replay evidence and physical concurrency tests. The local
ownership epoch/bootstrap direction was selected by the operator: define
realm-independent trusted-local initialization, not implicit web provisioning.
The [bootstrap leaf](../specs/local-ownership-bootstrap.md) is ratified as design
v1.0.0 on 2026-11-10 following the clean review below. The operator selected
machine/migration definition, not runtime activation, for the next increment.
The manual-engine/draft increment is committed as `313a79e` (no push).
Its [bounded bootstrap consistency audit](../whetstone_runs/local-ownership-bootstrap-contract-audit-001/audit-notes.md)
completed against that checkpoint: seven exact specifications plus notes and
built-in context, configured GPT-6.1 Sol/medium through pinned stable Whetstone.
The operator explicitly approved that exact package on 2026-11-10; all
payload/runtime pins were verified before and after launch. The persisted
[report](../whetstone_runs/local-ownership-bootstrap-contract-audit-001/change_audit/change_audit_report.md)
is **pass**, boundary preserved, zero blockers/majors/minors/nits. This is one
bounded consistency assessment, not convergence; the subsequent explicit operator
ratification is separate from that verdict.
The [candidate machine package](../contracts/local-ownership-bootstrap.v1.json)
and [fixture manifest](../contracts/local-ownership-bootstrap-fixture-manifest.json)
define the closed state union, v3 explicit promotion, failure mapping, migration
blueprint and offline witnesses. Package review and actual implementation evidence
remain pending; no package/schema/runtime registry or public dispatch changed.
**Bootstrap definition verification:** 47 selected contract tests pass, including
eight new tests for 28 fixtures, 13 finite transition witnesses, canonical
plan/apply digests, exact row-ID reuse, offline schema closure and non-activation.
Focused Ruff, frozen web-copy synchronization, new local links and diff hygiene
pass. No runtime code or ledger was changed; SQL/race/migration obligations remain
explicitly pending, not satisfied by those offline tests.
**Checkpoint/review staging (2026-11-10):** Bootstrap design and candidate machine
package committed as `46f444c` (52 files; no push). The unrelated `AGENTS.md` edit
was excluded. The [bounded machine consistency review](../whetstone_runs/local-ownership-bootstrap-machine-audit-001/audit-notes.md)
completed after exact-payload operator approval on 2026-11-10: 60 exact inputs
(59 complete source files plus one
source-hashed named command-contract context), notes and built-in context;
GPT-6.1 Sol/medium through stable `6e19fe3`. All 15 schema documents in the exact
closure and all 28 fixture files are included. Prepared hashes and a verify-only
launcher bind the source checkpoint, excerpts, notes, full prompt, adapter and
CLI. Pre/postlaunch verification passed; nested CLI process confirmed the requested
GPT-6.1 Sol/medium and read-only/no-web configuration. The persisted
[report](../whetstone_runs/local-ownership-bootstrap-machine-audit-001/change_audit/change_audit_report.md)
is **pass_with_minor_clarification**, boundary preserved, zero blockers/majors,
two minors. F001 asks to align or explicitly document SQL-versus-projection ID
validation and add a configured control-character negative witness. F002 corrects
Section 11's attribution: pending LOB-01–08 live in the descriptor, not the fixture
manifest. Neither is patched by this assessment. Machine ratification and actual
runtime proof remain pending; this is not convergence.
**Authorized minor follow-up (2026-11-10):** F001/F002 are now patched locally,
not externally re-reviewed. The candidate ID schema adds strict end-of-string
checking without modifying frozen v1/v2 definitions. Prose and the migration
blueprint explicitly require full identifier validation before copy, mutation and
projection; SQL CHECKs are intentionally only the storage/length/posture layer.
Three negative configured-state fixtures and a regression matrix cover all 33
control characters at each position in ledger/realm IDs, including final newline.
Section 11 now links pending LOB-01–08 to the descriptor's `runtime_obligations`,
with the fixture manifest retained as the offline witness index.
**Verification:** New regressions failed against the prior candidate, then all
49 selected contract tests passed with the patch (10 bootstrap tests; 31 fixture
files). Focused Ruff, frozen web-copy synchronization, local links and diff
hygiene pass. No runtime, DDL execution, migration, new review, commit or push;
the existing audit report remains evidence for its original exact payload.
**Minor-fix checkpoint/recheck staging (2026-11-10):** Committed as `c4977c5`
(nine files; no push; unrelated `AGENTS.md` change excluded). The
[focused bounded recheck](../whetstone_runs/local-ownership-bootstrap-machine-audit-002/audit-notes.md)
completed after explicit exact-payload operator approval on 2026-11-10:
18 exact inputs plus notes, built-in consistency context
and generated copies, GPT-6.1 Sol/medium through pinned stable Whetstone.
Its five-schema touched-view closure, six positive/negative fixtures, full patch
authorities and prior findings/report are included. Exact hashes, runtime/CLI and
the 99,287-byte rendered prompt verified before and after launch. The persisted
[report](../whetstone_runs/local-ownership-bootstrap-machine-audit-002/change_audit/change_audit_report.md)
is **pass**, boundary preserved, zero blockers/majors/minors/nits. No residual
F001/F002 finding was reported. This focused result closes that review debt; it
does not constitute whole-bundle convergence, machine ratification or actual
runtime/SQL/migration/admission proof. Source specifications and contracts were
not changed during the recheck; pending LOB-01–08 implementation gates remain.
**Machine ratification/implementation kickoff (2026-11-10):** The operator
explicitly ratified the reviewed machine package and authorized the ownership
bootstrap implementation within R2 after a separate ratification commit. Descriptor,
fixture and migration acceptance metadata now say ratified source-only; reviewed
wire shapes/preimages and all pending runtime obligations remain unchanged.
Implement the coherent unpublished candidate migration, transaction/savepoint-safe
primitive, internal v3 explicit promotion and actual fault/concurrency/admission
tests. Public package/schema/HTTP activation remains R4; no live ledger, deployment
or push is authorized. The unrelated `AGENTS.md` change remains excluded.
**Ownership bootstrap implementation checkpoint (2026-11-10):** Ratification
committed as `232944b`; the runtime increment was subsequently committed as
`3836bd9` at operator request (no push; unrelated `AGENTS.md` excluded). Internal
candidate 20 now rebuilds the existing access-state table atomically, preserves
configured rows/FK targets/trigger definitions, and restores FK enforcement on
every failure. The pre-owner primitive creates a local epoch without any realm,
account or grant and consumes one epoch per outer transaction; unit/outer rollback
restores its marker with SQL. The old page-end second increment is removed.
Explicitly injected v3 planning/apply implements state-bound promotion, replay,
freshness, no-lockout and bounded overflow handling; ordinary v1/v2/HTTP dispatch
does not load or advertise v3. See [implementation evidence and limits](design-notes/ownership-bootstrap-r2-checkpoint.md).
**Verification:** Final full regression: **1,370 tests, OK (one skipped)**,
328.648 seconds. Selected actual/bootstrap/frozen-contract run: **65 passed**;
final actual-bootstrap rerun: **16 passed**; final complete-tree selection including
strict rendering parity: **66 passed**. Four new modules pass focused typing
(uninstalled third-party JSON Schema stubs excluded); focused Ruff, frozen web
copy, documentation links and diff hygiene pass. Initial full run exposed one
rendering parity harness using the predecessor verifier on the new candidate;
it now selects the strict recurring candidate verifier, and the full rerun passes.
Standalone parity execution needs `PYTHONPATH=src:tests` for existing legacy test
imports; no unrelated imports or verifiers were weakened. Existing non-fatal
budget-trace/timezone-substitution diagnostics appeared. Wheel tooling is absent;
only the existing candidate SQL package-data rule was verified, not an actual wheel.
No public package/schema/declarations, old migration, live ledger, worker activation,
delivery or deployment changed. R2's remaining exit work below is not closed.
R2 is **not complete**; selected passing tests do not close an
entire RRT obligation or authorize R3/R4.
**R2 continuation (2026-11-11):** Exact full-envelope response-byte continuation
now rolls back whole suffix units, including intent/progress/catalog/cursor and
SQL/Python finalizer state. New regressions cover combined reminder/work budgets,
restoration/adoption cutoff equality, physical-connection restoration and
suppression interleavings, complete managed-set clears with independent policy
preservation, and restoration's original three-way baseline. Archetype attribution
and primary-location comparison are corrected to their owning contracts.
See [current evidence and remaining exit work](design-notes/recurring-related-task-r2-page-closure.md).
**Verification:** Full suite **1,380 tests, OK (one skipped)**, 348.468 seconds;
final command/page/bootstrap selection **60 tests, OK**, 23.138 seconds. Focused
four-module typing, touched runtime/test Ruff, frozen web-contract synchronization,
362 local documentation targets and diff hygiene pass. Known non-fatal read-budget
and timezone-substitution diagnostics appeared. The unrelated `AGENTS.md` SHA-256
is unchanged. The operator requested committing this verified continuation and
proceeding with R2; no push or public activation.
**Page/lifecycle checkpoint:** Committed as `fa16c98` on 2026-11-11, excluding the
unrelated `AGENTS.md` edit. The operator then selected continued R2 implementation.
**Restoration continuation (2026-11-11):** Successors now copy actual predecessor
roles/location/archetype/facet facts and active reminder choices rather than
silently resetting to the rule template. Family keys remain distinct from
independent reminder identity; disabled policies are not resurrected, active independent
policies receive new item-scoped intents and preserve their grace windows, and
newer rule/profile defaults are not reselected. Blocked existing units retain
their actual assignment/generation references. A narrow shared direct policy
edit/disable fix retargets only successor-version application links, preserving
historical policy/application rows. See [restoration evidence and remaining work](design-notes/recurring-related-task-r2-restoration.md).
**Verification:** 82 focused tests pass, plus shared writer/finalizer parity;
five touched modules pass focused typing and touched files pass Ruff. Initial full
run exposed one strict writer-inventory omission; the restoration caller/proof
module is now registered, and the unchanged inventory/parity recheck passes both
tests. Final full rerun: **1,389 tests, OK (one skipped)**, 337.050 seconds. Known
non-fatal read-budget/timezone diagnostics appeared. Frozen web copies, 361 local
documentation targets and diff hygiene pass; unrelated `AGENTS.md` hash preserved.
The operator requested committing this verified continuation before proceeding;
public activation, R3 and R4 remain separate gates.
**Restoration checkpoint:** Committed as `e540a91` on 2026-11-11, excluding
unrelated `AGENTS.md` changes. The operator authorized continued R2 implementation.
**Admission/read continuation (2026-11-11):** Explicit reference lookups now precede
stale expected facts, while semantic/disclosure owners and compatible replay retain
their phases. Syntax paths are ordered as specified; invalid Unicode and unsupported
source items have closed, non-environment classifications. Paged reads count the
exact success envelope rather than using a fixed byte reservation. Actual large
adoption histories, historical replay after retirement/source/cursor changes, and
mid-page proof/hop budget failures have new no-write/continuation tests.
See [admission/read evidence and remaining work](design-notes/recurring-related-task-r2-admission-reads.md).
**Verification:** Final focused command/page/restoration/bootstrap selection:
**80 tests, OK**, 51.973 seconds. Three touched admission modules pass focused
typing; Ruff/diff hygiene pass. Full regression: **1,402 tests, OK (one skipped)**,
367.386 seconds. Known non-fatal timezone-substitution diagnostics appeared.
Frozen web copies and 364 local documentation targets pass; unrelated `AGENTS.md`
hash is unchanged, and public activation files have no diff.
This continuation is uncommitted; no public capability, migration, R3 or R4 activation.
**Admission/read completion (2026-11-12):** Following RF2 checkpoint `07e097d`,
the explicitly resumed slice is complete and uncommitted. It preserves the prior
continuation, fixes multiple-missing-field/unknown-view precedence and closes
authenticated cursor overflow as `invalid_request:cursor`. Nine additional tests
cover internal admission, all expected facts/limit domains, every cursor purpose,
actual history pagination/membership, observed versus immutable truth, list filters
and exact single-read envelopes. See the linked admission/read evidence above.
**Verification:** Expanded focused selection **76 passed**, plus both subsequent
admission/expected-order tests; **41** boundary/contract/declaration tests passed.
Final full regression **1,470 tests, OK (one skipped)**, 377.265 seconds. The first
full run exposed a stale RF1 exact-body guard; a separate hash-pinned two-body R2
amendment preserves both original baselines and every unrelated function hash.
Ruff, four-module typing (unavailable third-party stubs excluded), frozen web copies,
local links and diff hygiene pass. Known non-fatal read-budget/timezone diagnostics
remain. Unrelated `AGENTS.md` and restoration-note hashes are unchanged.
**Next:** Remaining manual lifecycle/intent/coverage and wider concurrency obligations
are separate R2 exit work. This slice does not close all R2 or authorize RF3/R3.
No commit, push, deployment, live calls or public activation occurred.
**Checkpoint/continuation (2026-11-12):** Admission/read completion committed as
`002d24a` after 27 focused tests passed again, excluding the preserved `AGENTS.md`
and older restoration-note edits; no push. The operator selected continued R2
manual reconciliation/lifecycle work. Current focus is finite adoption/retirement
intent outcomes, independent lane coverage, cancellation/restoration eligibility
and races, under the existing command contract. The first continuation closes
same-page cancellation/adoption skips, restoration without implicit adoption,
final skip selection and independent finite intent/lane coverage. Seven new
regressions plus existing reconciliation/refactoring witnesses pass **38 tests**;
full regression passes **1,477 tests, OK (one skipped)**, 393.779 seconds. Focused
Ruff, two-module typing, frozen web copies, 244 local targets and diff hygiene pass;
unrelated edit hashes are unchanged. See [intent/lifecycle evidence and remaining
exit work](design-notes/recurring-related-task-r2-intent-lifecycle.md). This
continuation is uncommitted; no RF3/R3, public activation or live operations are
selected, and R2 remains in progress.
**Next checkpoint/continuation (2026-11-12):** Committed the verified intent/lifecycle
increment as `d61571e`, excluding the two unrelated preserved edits; no push.
Continued R2 work adds durable budgeted blocked-unit evidence, retirement conflict
classification/resolution, bounded immutable skip-resolution proofs across
restoration/following, and a real adoption-versus-retirement race. Profile-adoption
recovery also closes a multi-child application-policy-link identity collision,
preserving ordinary callers' derivation and real outer-command attribution.
Nine new regressions extend the lifecycle file to sixteen; **48** focused tests
and four-module typing/Ruff pass. Full regression passes **1,486 tests, OK
(one skipped)**, 394.880 seconds; frozen web copies, 244 local links and diff
hygiene pass, with preserved edit hashes unchanged. See the same
intent/lifecycle evidence note's continuation. No new public or automatic surface
is authorized; this continuation is uncommitted and R2 is not fully closed.
**Checkpoint/finite-source continuation (2026-11-12):** Committed the verified
blocked-intent continuation as `0f2aeec`, excluding the preserved unrelated edits;
no push. Continued R2 work is selected for bounded finite-source exhaustion
reporting. Calendar-day reminder leads remain a separate timezone-aware proof
obligation, not an elapsed-day approximation. The new read-only, budgeted proof
reuses COUNT/UNTIL/segment arithmetic and pinned timezone semantics; future rdates
and moved occurrences prevent premature exhaustion. Ten new tests cover sparse
calendars, local boundaries, future moves, proof budgets and repeated no-op progress.
Verification: **56** focused tests followed by the final **10-test** horizon file;
full regression **1,496 tests, OK (one skipped)**, 420.159 seconds. Three-module
typing, focused Ruff, frozen web copies, 244 local links and diff hygiene pass.
Known non-fatal read-budget/timezone diagnostics remain. Public activation files
and preserved unrelated hashes are unchanged. The finite-source increment is
uncommitted; R2 remains open, with no RF3/R3, push, live operations or deployment.
**Calendar-lead continuation (2026-11-12):** Finite-source reporting committed as
`e87c9d6`, excluding the two preserved unrelated edits. The operator selected
calendar-day reminder admission and remaining R2 work. The internal continuation
adds bounded pinned-TZif/all-clock lead proofs, strict provable repeat-window
ordering, current-source revalidation before new generation, and actual calendar
materialization/adoption/cancellation/restoration tests. Ordinary reminder
resolution, wire/configuration shapes and elapsed-only behavior are unchanged.
Short/unprovable horizons fail explicitly; no silent widening or historical scan.
Verification: **56** focused tests followed by the final **14-test** calendar file;
**39** timezone compatibility tests; full regression **1,510 tests, OK (one skipped)**,
406.749 seconds. Five-module typing, focused Ruff, frozen web copies, 245 local
links and diff hygiene pass. The known non-fatal read-budget/timezone diagnostics
remain. A separate hash-pinned two-body create/update amendment preserves the
original RF1 baselines and previous amendment; no other frozen witness changed.
Both unrelated working-tree hashes are unchanged. See the intent/lifecycle
evidence note's calendar section. This increment remains uncommitted. R2 stays
open for individual customization, source-continuity, combined-budget and
cross-connection exit evidence; no R3, public activation, push or deployment.
**Customization/continuity continuation (2026-11-12):** Calendar-lead work committed
as `09a2c8e`, excluding the two preserved unrelated edits. The operator selected
remaining R2 customization, continuity, budget and concurrency cases. Regressions
now prove actual task detail preservation/clears, delayed positive additions,
exact path and page-work budgets and competing first-generation pages. Confirmed
gaps are corrected: completion/defer restoration, immediate-parent implicit source
copies, historical positive-addition plus current-copy proofs, and per-proof rather
than page-cumulative lineage depth. Existing proof shapes and strict source checks
remain; incomplete lineage fails closed without partial child/proof writes.
The original RF2 witness remains frozen, with a separate exact amendment for the
prospective parent-identity correction. Focused edge/page/witness verification:
**24 tests, OK**, then **72** final focused tests and **10** repeated physical race
tests; Ruff, six-module typing, frozen web copies, 247 local links and diff hygiene
pass. Initial full regression identified two older budget-test expectations; these
now prove genuine one-/two-hop boundaries and retain mid-page rollback. The full
admission/read file passes **22 tests**; fresh full regression passes **1,520 tests,
OK (one skipped)**, 403.331 seconds, with only the known non-fatal read-budget and
timezone diagnostics. See the intent/lifecycle evidence note's new continuation
for the precise remaining individual-offset/disclosure/reference assessment and
consolidated R2 exit map. No public/R3
activation; this continuation is uncommitted and whole-R2 exit remains unclaimed.
**Final manual preservation/acceptance continuation (2026-11-13):** The operator
selected the remaining offset/disclosure/reference cases and consolidated exit
mapping. Canonical individual-offset tests reproduced and corrected two defects:
source changes overwrote the binding's offset with its rule default, and restored
generation validation incorrectly compared actual copied offset to that default.
Source changes now preserve the actual offset except explicit managed adoption;
restoration validates against immutable predecessor cancellation/binding evidence.
Fifteen new tests cover offsets, malformed-successor rollback, valid/revoked
disclosure, referenced-route immutability/inactivation, inactive participant and
non-queryable facet references, catch-up/enrollment, independent group ownership,
manual terminal/detach vetoes, whole-event cancellation and occurrence restoration.
The affected **102-test** selection and final **15-test** file pass. Full regression
passes **1,533 tests, OK (one skipped)**, 401.367 seconds. The final preservation
file includes two cancellation cases added after full-suite discovery; both pass
in that final 15-test run. Seven-module typing, focused Ruff, frozen web copies,
269 local documentation targets and diff hygiene pass. Only the known non-fatal
read-budget callback and expected timezone-substitution diagnostics appeared. The
[consolidated manual R2 map](design-notes/recurring-related-task-r2-intent-lifecycle.md#consolidated-manual-r2-acceptance-map)
records exact evidence and separates RF3/R3/R4 obligations. This closes the
selected manual R2 exit, not whole-family runtime conformance or release readiness.
Both unrelated file hashes and original frozen witnesses are unchanged. No commit,
push, public activation or RF3/R3 work occurred. Next is an operator-authorized
checkpoint, then selection of the existing RF3 propagation prerequisite before R3.

### SPINE-094 — R3: recurring-task all-writer safety and automatic scheduling

**Status:** Done — internal R3 verified on disposable ledgers (2026-11-14);
worker integration committed as `c90f27d`. Originally selected after RF3 `7e3983d`.
SPINE-093's manual R2 checkpoint and SPINE-101's RF3 propagation are complete.
The first R3 increment adds coalesced transaction-owned invalidation and
generation-checked queue acknowledgement through the established propagation seam.
**Scope:** All existing source/target/relation/binding/owner/policy writers,
atomic invalidation/catalog/dirty-CAS integration, per-attempt current-truth
admission and fair bounded read-only scheduler planning. Preserve ordinary v1
bindings/tasks, attempted history and Tickerd ownership/safety boundaries.
**Acceptance:** RRT-13/14 plus final RRT-04/05/07/10/11/12/16/17/18 evidence:
explicit writer/reconcile/attempt interleavings, suppression/restoration and
pending-intent races, protected-work matrix, rollover/catch-up, dense-root fairness
and repeated idle zero-write cycles. No real sends. See
[R3](IMPLEMENTATION_PLAN.md#r3--all-writer-safety-and-automatic-scheduling-spine-094).
**Current increment:** The private worker adapter now connects discovery, fair
continuation and transaction-fenced dispatch. Catch-up, restart, competing
roots, blocked/idle zero-write and ordinary scheduling are tested together.
Neither discovery nor a queue marker authorizes a mutation. Public activation
and deployment remain separate.
**Initial increment:** Indexed source/root and current-generation lookup now feeds
the existing RF3 propagation boundary into the coalescing dirty queue, with
transaction-local once-consumption and monotonic catalog-derived CAS tokens.
Standalone item/policy helpers retain equivalent invalidation. Thirteen new
regressions pass; the lifecycle differential preserves all domain rows and verifies
catalog-bound receipt/audit hashes. Final full regression passes **1,609 tests,
OK (one skipped)** in 474.773 seconds; 68 lifecycle/edge tests, 32 synchronization/
boundary tests, six-module typing, changed-file Ruff, 393 local links and diff
hygiene pass. This initial R3 increment is committed as `ffb9690`; unrelated edits are preserved.
At that checkpoint, acknowledgement integration and direct-binding guards remained
open; the continuation below closes those portions. See
[R3 evidence](design-notes/recurring-related-task-r3-invalidation.md).

**Verified continuation (2026-11-14, committed `8349a63`):** Proven page acknowledgement
and assignment-aware ordinary binding admission are implemented. Contiguous
assignment coverage and source-prefix checks preserve earlier blocked work; final
receipt sizing, preview and failure rollback cannot lose the dirty marker.
Compatible replay and legal explicit manual detach/cancel remain available;
unrelated v1 bindings retain their behavior. Twenty-one new tests pass. Full
regression: **1,630 tests in 476.271 seconds, OK (one skipped)**; 32 documentation/
declaration/boundary checks, three-module typing, changed-file Ruff, 391 local links
and diff hygiene pass. Existing legacy-command typing diagnostics are unchanged;
unrelated edits and original frozen fixtures are preserved. No scheduler/attempt
closure, public activation, push or deployment is claimed.

**Verified continuation (2026-11-14, committed `833ff94`):**
Generated work now rechecks assignment/generation, current task/source/binding/
relation/owner, veto, pending adoption/retirement and bounded source membership
at the shared durable attempt insertion boundary. The same transaction protects
both rendered and non-rendered attempts. Failed admission does not cancel work or
rewrite attempted history; completion of an admitted attempt remains independent.
Read-only automatic discovery uses bounded root keyset rotation, separate existing-
assignment/source candidate limits, and horizon rollover without durable polling
facts. The explicit page and discovery share the same source-window reader.
This is not scheduler activation: semantic page planning and transaction-local
revalidation before dispatch, continuation routing, and enrollment/intent queue
production still remain. R3 is open; R4/public activation remains blocked.
Verification: **1,662 tests in 492.392 seconds, OK (one skipped)**; 32 new tests,
72 selected admission/discovery/page/binding/witness tests and 26 boundary/
documentation checks pass. Seven-module Mypy, changed-file Ruff, 391 local links,
diff hygiene and preservation hashes pass. No push, deployment or real send.

**Rule-writer continuation (2026-11-14):** Enrollment, changed
configuration, adoption, retirement and restoration suppression queue the affected
root inside their existing command transaction. A new-only configuration does
not retarget existing children. An empty retirement can discharge its outstanding
marker once, then drops from discovery. Preview, rollback, compatible replay and
fresh no-ops do not advance the queue. See [verification and boundaries](design-notes/recurring-related-task-r3-invalidation.md#rule-writers-as-queue-producers).

**Semantic page continuation (2026-11-14):** A discovered rule can
now be evaluated without writing and its exact reconcile request rechecked under
the writer lock. An unchanged conflict is observable without issuing a command;
an eligible missing reminder can be repaired without regenerating the task.
See [dispatch fence and limits](design-notes/recurring-related-task-r3-invalidation.md#semantic-page-planning-and-dispatch).
Next: fair continuation routing and end-to-end scheduling through the worker,
including idle/blocked, catch-up and restart cases. R3 remains open.

**Worker integration (2026-11-14):** This increment completes that routing in
the existing Tickerd reconciler. The protected continuation and both root
positions are memory-only. Read-only pages can advance past retained or blocked
prefixes without minting receipts; stale plans cannot publish. See
[worker evidence and boundaries](design-notes/recurring-related-task-r3-invalidation.md#candidate-worker-routing).
Full serial discovery: **1,701 tests in 495.433 seconds, OK (one skipped)**.
Sixteen new worker tests, the targeted 124-test selection, architecture-boundary
checks, Ruff, focused typing, compilation, local link checks and diff hygiene pass.

### SPINE-095 — R4: recurring-task activation and release verification

**Status:** Done locally (2026-11-14) — full R4 lifecycle and release verification
completed; not pushed or deployed. All RRT-01–18 obligations have named executed
runtime evidence. The preexisting unrelated working-tree edits are preserved.
**History:** selected after committing R3 as `c90f27d`. The first increment added
exact offline package closure, bounded fail-closed loading and installed-wheel
resource tests; public activation and full qualification followed separately.
See [R4 package evidence](design-notes/recurring-related-task-r4-release.md).
Verification: 63 focused tests pass; all 33 assets match their source pins,
non-editable installed-wheel loading outside the checkout passes, as do lint,
loader typing, compilation, documentation links, sync and diff hygiene.
Packaging committed as `46da61f`. Migration increment (committed `62fe2ef`): ordered schema-20 migration
core and complete bounded expected-object manifest, preserving schema-19 default
admission until CLI and worker activation can move together. No public capability
or automatic migration is advertised by this intermediate checkpoint.
Migration-core verification: **1,717 tests in 510.142 seconds, OK (one skipped)**;
87 focused migration/preflight/ownership/preservation tests, isolated installed-
wheel migration, lint, typing, sync, compilation and diff/link checks pass.
**Activation checkpoint (`d69a4ae`):** runtime 0.12.0/schema 20, seven trusted-local
rule commands, native connection tracking, deep-verification snapshots and
protected worker actor/cursor/default-route wiring are implemented locally.
The ratified provisioning-v3 bridge is packaged separately from the frozen web
bundle, allowing explicit local-to-configured promotion. No HTTP allowlist or
authentication changes. Public installed-wheel CLI and unattended-worker canaries
pass with exact pinned Tickerd; no real sends. Full R4 release qualification and
the complete named acceptance matrix remain open after this increment.
Activation verification: **1,724 tests in 590.414 seconds, OK (one skipped)**;
39 final focused tests also pass, including the no-rule/shared-facet-key regression
added after full-suite discovery. Installed public CLI/worker canaries pass on the
final wheel. Lint, focused typing, compilation, package sync and link/diff checks pass.
**Scope:** Exact packaged closure, trusted-local public commands and dependencies,
implemented declarations, coherent migration/package metadata and generic operator
documentation. No web allowlist, authentication redesign or deployment procedure.
**Acceptance:** RRT-02 and all 18 obligations rerun with named real test evidence;
non-editable installed-wheel public CLI science-class scenario, exact pinned
dependencies, fresh/populated synthetic migrations, fake worker/attempts, full
documented suite and applicable lint/typing/compilation/sync/regeneration checks.
Change source-only assertions to implemented-behavior tests, not removed gates.
See [R4](IMPLEMENTATION_PLAN.md#r4--public-activation-and-release-verification-spine-095).
**Release qualification:** full serial discovery **1,727 tests in 620.482 seconds,
OK (one skipped)**; the skipped wheel test separately passed with the prepared
build interpreter. The installed-wheel RRT matrix passed **93 tests, zero skips**
across all 18 obligations. Complete public science-class move/exclude/restore,
completion, suppression, scoped-adoption conflict/resolution, all retirement
dispositions, zero/profile/custom reminders, fake attempt history and explicit
deep verification pass. Final focused checks, lint, applicable typing, compilation,
80-artifact regeneration, package/schema synchronization and link/diff checks pass.
See the [exact executed obligation report](design-notes/recurring-related-task-r4-runtime-evidence.json)
and [release record](design-notes/recurring-related-task-r4-release.md#final-verification-results).
**Next:** Operator review/checkpoint of this qualification increment, then any
separately requested release/push/deployment action. No R1–R4 runtime slice remains.
Any live deployment or real-send test requires a separate operator request.

## Post-release corrective work

### SPINE-065 — Materialize follow-source reminders against successor time

**Status:** Done locally (2026-10-28) — the narrow runtime fix is implemented and
verified as 0.11.2/schema 19, selected for the operator-authorized local checkpoint
below; not deployed.
The earlier SPINE-064 delivery remains test-only; its acceptance module and the
existing `AGENTS.md` edit are preserved without changes. Reproduced the reported
missing replacement on `233656c` before editing. Runtime 0.11.2 retains schema 19
and all public contract selectors/pins. Push and deployment remain separate.
**Problem:** A bounded `schedule.binding.reconcile` moves a follow-source task and
cancels old work, but computes the `item_relative` materialization window from the
old due time. Moving the source by a day can therefore produce no replacement
reminder. [Relative bindings §7.6](../specs/relative-temporal-bindings.md#76-notification-work-reconciliation)
requires bounded materialization against successor truth.
**Baseline checkout:** Inspected main checkpoint `233656c` (runtime 0.11.1/schema
19). The [acceptance module](../tests/test_coordination_acceptance.py) was uncommitted
at the original handoff and is absent from that baseline commit. The new authorized
checkpoint includes its unchanged bytes with the fix, so a fresh checkout can run
the reproducer. Preserve the unrelated `AGENTS.md` edit; do not reset or stage it.
**Reproduce from repository root:**

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest tests.test_coordination_acceptance.CoordinationAcceptanceTests.test_rescheduling_changes_followers_but_preserves_snapshots_and_delivery_history -v
```

The scenario creates an event at 2026-08-22 14:00 UTC, a follow-source task due one
hour earlier, and a snapshot task. It records one fake event delivery, moves the
event to the next day, and reconciles the follower with bounded `item_relative`
materialization. Event replacement reminders exist; snapshot work and prior
delivery evidence remain unchanged. The follower moves to 2026-08-23 13:00 UTC,
but the assertion expects its replacement work at 12:30 UTC and receives `[]`.
**Implementation starting point:**
`src/spine/commands/temporal_bindings.py:handle_binding_reconcile` normalizes
materialization using `_scheduled_for_target(target_current)` before the stale
branch derives `target_from_source(...)`. `_versioned_reconcile` then uses that
already-normalized window against successor policies. The same old-time
calculation is present in pre-integration main `75a4b95`; UTC reproduction does
not depend on the timezone compatibility change.
**Repair boundary:** Resolve the materialization window against the time belonging
to the selected reconciliation outcome. Preserve current/no-op, explicit detach,
terminal/unresolved, and snapshot semantics; keep command replay, atomic rollback,
policy lineage, and attempted-work history intact. Do not weaken the new assertion,
skip the scenario, widen its range to hide the defect, or introduce unconditional
extra materialization. Add focused coverage for affected branches, including dry
run/replay and relative versus explicit ranges where the fix changes resolution.
**Acceptance:** All five new stories pass, alongside the existing relative-binding
tests and complete documented unittest suite. Run full pytest with the existing
`PYTHONPATH=src:tests` workaround, Ruff, strict core/ledger mypy, and applicable
compilation/contract checks. Record exact results and any unrelated failures.
Use only disposable ledgers and fake delivery. No real sends, deployment, real
ledger access, unrelated refactoring, commit, or push is authorized by this handoff.
**Baseline evidence:** SPINE-064 records full-suite results: one failure in each
runner, both this regression; four other acceptance stories pass. No new test
dependency, running daemon, external service, or network access is required.
**Implementation (2026-10-28):** The stale-follow branch derives its target once
before materialization normalization; current/manual detach and other outcomes
retain their existing target basis. This also makes `local_range` use the resulting
timezone and pin. The corrected range exposed a second same-path defect: the
version writer copies policies before invoking the canonical extension, but updates
the current pointer afterward. Loading "current" policies in that extension chose
predecessor IDs, and the unchanged work-policy trigger correctly rejected successor
work. An exact-version ledger reader now supplies copied successor policies without
moving the pointer early or weakening constraints. Existing policy lineage,
transaction finalizers, work classifications and attempted history remain intact.
The unchanged acceptance story passes; 14 new regressions in
[successor materialization tests](../tests/test_binding_successor_materialization.py)
cover earlier/later moves, relative/local ranges, timezone changes, current repair/
no-op, equal-time refresh, dry run, replay, rollback, detach, snapshot refusal,
terminal targets and unresolved selected occurrences. The 27-test selected
acceptance/relative/new-regression run passes (3 subtests, 18.34 seconds); the final
14-test module passes independently (1.528 seconds).
**Verification:** Full documented unittest discovery passes **1,201 tests, one
skipped (289.244 seconds)**. Full pytest passes **1,239 tests and 1,892 subtests,
one skipped, one warning (292.53 seconds)**. All five existing acceptance stories
now pass without modifying their test file. The skip is the existing revision-
readback build harness without repository-local setuptools. The repeated warning
is the previously recorded synthetic serialization-deadline trace exception, not
a failed assertion; it remains outside this repair.

A fresh noneditable 0.11.2 wheel passes **72 installed binding/acceptance/timezone
tests and three subtests (28.80 seconds)** outside the checkout, plus the public
people verifier: eight HTTP routes, CLI, replay/history/dry-run, cursor paging,
frozen interfaces and deep disposable verification. `pip check` passes. The wheel
SHA-256 is `a70e8312f7389cc79d5121548a8d23f37100a279636df8f4d21e90f1a7a42aab`;
temporary artifacts are under `/tmp/spine-0112-hotfix.boz20i/`, not published or
durable external release storage. These checks use synthetic ledgers, TZif fixtures
and fake delivery only, not staging data or a provider-qualification claim.

Repository-wide Ruff, compilation (`src tests examples scripts`), all four package
sync checks, 277 local documentation link targets and diff hygiene pass. The final
documentation/declaration/scaffold check passes 12 tests (0.285 seconds). Strict
mypy is **not clean**: exact pre-fix `233656c` has the same 36 core/ledger errors in
10 files (52 checked), 37 focused temporal-binding errors, and one focused ledger-
notification `_rendering_pending` attribute error. Same-interpreter comparisons
match after line-shift normalization; neither addition introduces a diagnostic.
Unrelated typing/timeout repairs and the pre-existing bounded-terminal validation
discrepancy are not folded into this change. Legal `mode=none` branch controls pass.

No source schema, migration, machine contract, compiled family pin, Tickerd pin or
timezone-baseline policy changes. Existing receipts remain immutable: replaying an
older zero-work receipt does not repair it; fresh bounded current-state reconciliation
with a new command ID can repair eligible missing work. See the
[operator workflow](AGENT_OPERATOR_GUIDE.md#atomic-related-tasks-and-temporal-bindings).
The existing `AGENTS.md` and acceptance-module bytes are unchanged, and earlier
tracking is preserved. At verification, no staging/production ledger, external
send, Whetstone run, Git staging, commit, push or deployment had occurred.

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:tests .venv/bin/python \
  -m pytest -o addopts='' -p no:cacheprovider -q tests
```

**Checkpoint authorization (2026-10-28):** The operator requested the focused
0.11.2 commit. Include the runtime repair, unchanged coordination acceptance
module that exposed it, fourteen new regression cases, version assertions,
installed verifier and operator/backlog/plan documentation. Exclude `AGENTS.md`.
Final selected binding/acceptance/version verification passes 32 tests and three
subtests (17.92 seconds). This authorizes a local checkpoint only, not a push or
deployment.

### SPINE-062 — Preserve timezone resolution across compatible tzdb upgrades

**Status:** Done locally — combined runtime 0.11.1/schema 19 is verified for the
operator-authorized merge of the timezone branch into people-enabled main on
2026-10-25. No deployment or push is authorized. The independent
runtime fix was implemented and locally verified on 2026-10-22; production
acceptance is separate.
Operator authorized both runtime patches on 2026-10-22.
Mainline 0.10.1 retains schema 19; maintenance 0.6.0+tzdb.1 retains schema 15 and is
based on confirmed production commit `a28bdf0e20cdb671e4a3862572d85c952f354056`.
The shared resolver and closed baseline catalog implement automatic full-TZif byte
identity against the original trusted authored version/zone reference, with coherent
provider capture, immutable provisioning and substitution diagnostics. Pins, receipts,
identities and ledger schemas are preserved. Full suites pass (mainline: 1117 tests; maintenance: 689 tests); each isolated wheel
passes 42 focused checks. See [validation evidence](TZDB_COMPATIBILITY_VALIDATION.md).
See [runtime contract](../specs/timezone-compatibility.md) and
[operator setup](TZDB_COMPATIBILITY_OPERATIONS.md).
**Integration correction (2026-10-25):** Commit `160547d` was pushed on
`fix/spine-062-mainline`, but not merged into the people release `83d1a96`.
Their common ancestor `ca9ea72` contains the specification only. Do not deploy
`83d1a96` as a replacement for an environment depending on the runtime fix.
Merge onto main checkpoint `75a4b95`, retain people v4/protected filters and all
existing packaged family pins, add cross-feature regressions and installed-wheel
verification, and preserve the unrelated `AGENTS.md` amendment. No production
backport changes, new schema, operator ledgers, real sends or external audit.
**Combined verification:** Full pytest passes **1,220 tests and 1,889 subtests,
one skipped, one warning (259.82 seconds)**. Pytest is required here: the 39
timezone cases are function-based and do not run under unittest discovery.
The selected timezone/people group passes 107 tests/14 subtests; four new cross-feature
HTTP regressions pass. A fresh noneditable 0.11.1 wheel passes the installed people
verifier (all eight HTTP routes and public CLI) and 43 installed timezone/integration
cases; `pip check` passes. Focused Ruff, strict typing of eight owners, all four
contract sync checks, 344 local link targets and diff hygiene pass. The skip is
the existing revision-readback build harness without setuptools. The warning is
an unraisable deadline-guard exception in a passing synthetic serialization-timeout
test; it reproduces in the merged focused case but not the exported pre-merge
31-test module. That guard/test are unchanged by the merge; no warning suppression
or broader timeout refactor is included. See the
[combined evidence](TZDB_COMPATIBILITY_VALIDATION.md#combined-peopletimezone-integration--2026-10-25).
The source companion's first-implementation version and all frozen package pins
remain unchanged; only the combined application version advances. Preserve both
timezone baseline and people cursor configuration at the separately authorized
rollout. The existing `AGENTS.md` amendment and concurrently created, unrelated
`tests/test_coordination_acceptance.py` are excluded from the local merge. The
recorded full-suite collection predates that unrelated test's appearance.
**Remaining operational acceptance:** Provision authenticated original Ubuntu
fingerprints and verify both route agendas on a disposable production backup.
The external agenda wrapper location remains unknown. No production changes made.
This task does not activate the deferred resilience roadmap.

### SPINE-061 — Implement people and responsibility

**Status:** Done locally — complete runtime 0.11.0 family verified on schema 19
(2026-10-24); Slice 4 is selected for the operator-authorized local checkpoint
below and remains undeployed. Private Slice 1 through S1d committed (`e7c1a41`), followed
by the scoped directory/standalone foundation at `c937661` and Slice 2 integration
at `1e5abf9`. Slice 3's private work-state/race increment is locally verified
(2026-10-24) and committed at `17b3d3e`. Slice 4's cohesive public successor/package
implementation closes the bounded PR-01–16 runtime map below; no published release,
deployment or consumer adoption is claimed.
The operator accepted the completed A/B/C
reviews and verified corrections as sufficient to close the machine-contract
review prerequisite and move into implementation planning. This is a bounded
acceptance of the review evidence, not an independent whole-bundle re-audit,
convergence, runtime acceptance or permission for migration/deployment. No runtime
edits were started under that planning step. The operator subsequently explicitly
authorized S1a implementation; its evidence and limits are below. The earlier 2026-10-17 implementation
request and the subsequently imposed review hold remain recorded below.
**Baseline:** Source-only machine checkpoint `9ef74c5b10511b1d226dcddf6cbf80a64c288bdc`
(`Codify people and responsibility contracts`), committed locally; not pushed.
All 202 contract-focused tests and checkpoint diff hygiene passed again.
**Intended scope:** Implement the accepted participation/assignment, scoped directory,
successor authoring/read and role-only continuity contracts with PR-01–16 executable
evidence; preserve current interfaces and independent ownership/routing semantics.
No partial capability activation, operator-ledger access, send or deployment.
**Review preparation:** Operator requested the bounded review on 2026-10-17.
Staged [people-and-responsibility-machine-contract-audit-001
notes](../whetstone_runs/people-and-responsibility-machine-contract-audit-001/audit-notes.md)
against exact checkpoint `9ef74c5`, with 121 inventoried source files, built-in
consistency profile and proposed Codex `gpt-6.1-sol` reviewer. Includes all new
schemas, their manifest-declared closure, fixtures/models/test and necessary
logical/compatibility authorities. No source edit or reviewer invocation occurred.
**Review execution:** The operator explicitly approved the 121 listed sources,
notes, built-in reviewer/consistency-profile context and generated audit copies.
All hashes match checkpoint `9ef74c5`; one reviewer-only audit-change was attempted.
**Review outcome:** `audit_failed` before substantive review: nested client
`turn/start` rejected 1,501,016 characters against its 1,048,576-character input
limit (`input_too_large`, code -32602). No semantic feedback was produced and
boundary preservation was not assessed. All 121 sources and notes remained
unchanged. See the retained [execution summary](../whetstone_runs/people-and-responsibility-machine-contract-audit-001/execution-summary.md)
and original change_audit failure artifacts. No Editor, source correction, automatic
retry or runtime implementation occurred.
**Runtime prerequisite:** The operator-selected Whetstone stable installation is
available on 2026-10-17: checkpoint `6e19fe3e72dedda50a372781a43c08e5d7e7480a`,
reported version `0.1.0`. Spine verified stable resolution and the bounded-audit
CLI through `whetstone --channel stable`; actual machine paths remain outside Git.
This satisfies the earlier setup deferral, not the machine-contract review itself.
**Split review preparation:** Part A is staged locally in
`whetstone_runs/people-authoring-machine-audit-001/`: 69 unchanged source files plus
review notes, exact hash inventory and the selected stable runtime's complete prompt
preview. The prompt is 814,306 characters (814,379 UTF-8 bytes), below the prior
1,048,576-character limit with approximately 22% headroom. Scope is authoring,
replay/no-op and role-only continuity; its 25-schema closure and 25 mutation fixtures
are explicit. Model is `gpt-6.1-sol`, medium reasoning as set by the pinned adapter;
the machine-local guarded Codex launcher reports `0.163.0-alpha.10.2`.
**Part A follow-up (2026-10-17):** The authorized first review completed with no
blockers, one major and two minors (`needs_revision`). The local failure schema
now permits the required optional true-only dry-run marker; the pure continuity
witness preserves unmanaged roles; and the logical spec defines the complete v4
changed-dimension order. All 44 selected people/scheduling/continuity contract
tests pass. These remain source-only contracts and pure-model evidence, not
transactional runtime acceptance. The operator requested a full Part A recheck,
not a findings-only recheck. Its new package under
`whetstone_runs/people-authoring-machine-audit-002/` contains 71 sources plus
notes; the rendered prompt is 817,901 characters / 817,974 UTF-8 bytes.

The full Part A recheck completed `pass_with_minor_clarification`, boundary
preserved, zero blockers/majors and two minors. Both are patched locally: include
the inherited exclusive `policy_presentations` branch in the complete v4 order;
bind the continuity witness to one explicit replacement role, preserving the
opposite role even on clear. All 45 selected contract tests, focused lint and diff
checks pass. The two minor patches have no separate external recheck; the operator
requested proceeding to B. Reports and the initial local-access failure remain
unchanged as evidence.

**Part B preparation:** `whetstone_runs/people-read-machine-audit-001/` stages the
full discovery/disclosure/reads/cursors and protected-transport boundary: 86 inputs,
37-schema dependency closure, 25 wire fixtures plus notes. The rendered prompt is
964,877 characters / 964,922 UTF-8 bytes, below the known 1,048,576-character limit.
The large agent-command source is included as exact source-hashed named sections;
omitted write-family/registry-table sections are explicit, not silently reviewed.
Shared sources include the local A corrections. No B verdict is recorded yet.
The execution permission layer blocked launch pending explicit approval of the
exact 86-input package plus notes and its external Codex destination. No reviewer
was launched; staging remains intact. The operator subsequently explicitly
approved the exact manifest-bound 86 inputs plus hash-bound notes for external
Codex `gpt-6.1-sol` at medium reasoning. Pre-launch verification matched all input,
notes and preview hashes, stable checkpoint and CLI version. The reviewer-only
audit completed through the normal execution permission mechanism:
`needs_revision`, boundary not preserved, zero blockers, one major, zero minors.
The [report](../whetstone_runs/people-read-machine-audit-001/change_audit/change_audit_report.md)
identifies a confirmed contract mismatch: the people optional-section union omits
inherited `scope`/`coverage` fields and permits incompatible unavailable reasons.
All three inherited envelope states fail that schema, while the existing 16 people
contract tests pass; inherited-envelope regression coverage is missing. Sources
remain unchanged by this review. See the retained
[execution summary](../whetstone_runs/people-read-machine-audit-001/execution-summary.md).

**Part B correction:** Applied locally with operator approval. The people-section
union now requires `scope=authorized_only` in every branch, complete coverage for
available projections, and incomplete coverage with `context_unavailable` for
unavailable projections. Not-requested sections have no payload/coverage/reason.
Schedule/agenda fixtures are aligned; two manifest-declared section-state fixtures
and three regressions cover inherited-envelope parity, closed states, and nested
schedule/agenda/unplaced results. New regressions failed before the correction.
All 48 selected people/scheduling/facet-continuity tests plus 15 independent-read
contract tests, focused Ruff and diff hygiene pass. Existing A corrections remain
intact. The original B report is unchanged: this is a verified local patch, not a
new external pass. See the
[patch follow-up](../whetstone_runs/people-read-machine-audit-001/patch-followup.md).
No runtime code, schema migration, audit launch, commit or push.

**Checkpoint (2026-10-18):** A/B source corrections, fixtures/tests and tracking are
committed as `7260cbb90255d130883e5fa5fb10f0589510c775`
(`Align people contracts with authoring and read invariants`). All 63 selected
offline tests, focused Ruff and diff hygiene passed again. No push. The separate
pre-existing `AGENTS.md` stable-launcher amendment remains uncommitted and preserved.

**Part C preparation:** Staged the focused integration review in
`whetstone_runs/people-integration-machine-audit-001/` at that checkpoint. The
[notes](../whetstone_runs/people-integration-machine-audit-001/audit-notes.md) and
SHA-256-bound inventory enumerate 68 inputs: 36 complete schema documents/dependency
closure, 17 selected wire fixtures, exact source-hashed replay/protected-web section
context, logical authorities, witnesses/tests and the prior finding/follow-up evidence.
The rendered prompt is 762,773 characters / 762,814 UTF-8 bytes. Scope is written/read
role projections, current/history, replay/disclosure and mutation/cursor consistency,
including the two corrected A minors and B's corrected optional-section envelope.
This is not a full A/B re-audit. Stable checkpoint `6e19fe3`, Codex CLI
`0.163.0-alpha.10.2`, `gpt-6.1-sol`, medium reasoning and consistency profile are pinned.
The operator explicitly approved those 68 inputs, notes, consistency context and
generated copies on 2026-10-18. All payload/section-source hashes, prompt preview,
source checkpoint, stable runtime and CLI version matched. The reviewer-only audit
completed through the normal execution permission mechanism:
`pass_with_minor_clarification`, boundary preserved, zero blockers/majors, one minor.
The [report](../whetstone_runs/people-integration-machine-audit-001/change_audit/change_audit_report.md)
identifies a confirmed offline no-op identity mismatch: the positive no-op fixture
and shared success assertion require a row ID derived from the current command,
instead of retaining the prior persisted association ID at the unchanged version.
The narrow correction is a distinct prior-command vector/ID for no-op and separate
identity assertions for no-op versus changed success/replay. No source patch was
made; prior corrected A/B findings were not re-raised. See the
[execution summary](../whetstone_runs/people-integration-machine-audit-001/execution-summary.md).

**Part C correction (2026-10-19):** Applied locally with operator approval. Added
`existing_managed_row_id` with a distinct prior command and exact canonical bytes/
digest; the no-op fixture retains that association ID. The shared receipt check now
separates no-op retention from changed/replayed/preview replacement derivation.
A dedicated regression failed against the old fixture, then passed after correction.
All 64 selected people/scheduling/facet-continuity/independent-read contract tests,
focused Ruff and diff hygiene pass. See the
[patch follow-up](../whetstone_runs/people-integration-machine-audit-001/patch-followup.md).
Logical/schema/runtime semantics and original review artifacts remain unchanged.
This is local verification, not a new external review or implementation acceptance.
No runtime edit, migration, reviewer invocation, commit or push.

**Checkpoint authorization (2026-10-20):** The operator authorized a local commit
of the narrow no-op fixture/vector/test correction and its tracking evidence.
All 64 selected contract tests, focused Ruff and diff hygiene were rechecked
before staging. The unrelated stable-launcher `AGENTS.md` amendment is excluded;
no push or machine-review gate closure is authorized by this checkpoint.

**Review acceptance (2026-10-20):** After discussing the limits of the evidence,
the operator accepted proceeding into implementation planning. Correction checkpoint
`3399327` contains the no-op identity fixture/vector/test and tracking record.
A/B/C are behavioral partitions, not automatic whole-bundle closure or convergence;
the review prerequisite is now explicitly accepted by the operator. All PR-01–16
runtime obligations remain pending. No further audit, runtime edit, migration,
deployment or push is started by this acceptance.

**Implementation plan (2026-10-20):** The operator requested the concrete plan.
The existing implementation-plan document now maps storage, selected-role copy/
replacement, CAS version writer, transaction/receipt ownership, legacy task-role
compatibility, scheduling successors, permission owners and distinct people-only
continuity. It sequences private foundation, transactions/proof, local handlers/
scheduling and parity evidence, followed by reads/disclosure, full continuity,
public/installed qualification. S1a (normalization/identity plus bounded exact-version
reader) is the recommended first executable sub-slice. No migration is allocated;
every PR-01–16 runtime obligation remains pending. No runtime job has been started.

**S1a foundation implementation (2026-10-20):** Explicitly authorized by the
operator. `core/people.py` now implements closed role-patch normalization with
omit/create/clear distinctions, Unicode-scalar opaque IDs and array bounds,
complete active/inactive managed-set comparison/hash, fresh-add/reactivation
selection (not permission approval), and existing command-derived replacement IDs.
`ledger/people.py` adds one-statement bounded exact-version/current readback with
separate current version, sorted managed associations and an over-limit sentinel
counting all role kinds. It does not look up labels, change facts, resolve access,
or activate any public surface. New tests cover Unicode/duplicates/limits,
inactive and opposite-role semantics, the reviewed ID vector, read-only historical
identity, terminal/unscheduled items, safe failures and exact/over-limit snapshots.

**Verification:** 17 new tests and the related ledger/transaction plus reviewed
contract suites pass together: **112 tests, 3.925 seconds**. Focused Ruff and
`git diff --check` pass. Strict mypy passes both new source files. The broader
core/ledger mypy command reports 36 errors in ten unchanged files; excluding the
two new modules yields the same 36 errors (49 existing versus 51 total files).
No unrelated typing cleanup or full-repository passing claim is included. Public
registries, package/version declarations, frozen schemas and legacy helpers are
unchanged. All PR-01–16 whole-feature runtime obligations remain pending; this
is only private foundation evidence, not implemented public people commands.

**S1a checkpoint authorization (2026-10-20):** The operator requested a local
checkpoint of the private foundation, its tests and the review-acceptance/planning
records. All 112 selected tests pass again (3.980 seconds), with focused Ruff,
strict typing for the two new modules and diff hygiene clean. The separate
pre-existing `AGENTS.md` launcher guidance is excluded. This checkpoint does not
authorize a push, public activation, migration or the next implementation slice.

**S1b started (2026-10-21):** The operator authorized transactional implementation;
this is now actual source work, not a queued job. A private outer-transaction-only
role writer uses the existing CAS allocator, deterministic managed rows, no-op
detection and mandatory fresh-addition admission callback. A separate role-only
proof preserves strict facet equality and checks unchanged facets, policy meaning,
immediate policy bijection and presentations. The writer inventory and existing
empty/eight-facet producer tests include the new path. No public commands are wired.
Disposable-ledger tests exercise replacement/history, unmanaged-role retention,
ineligible retained references, lifecycle/stale refusal and rollback after policy,
audit and test-caller receipt writes. Repeated event role edits preserve stored
facets, eligible reminder work and attempt history. Full worker/scheduler edge
classification, command receipt/replay/admission integration and the remaining
continuity matrix are not yet complete. Changes remain local and uncommitted.

**S1b first-increment checks:** 185 selected tests pass (29.548 seconds), including
12 new private authoring tests and existing writer/rendering-storage regressions.
Focused Ruff and strict typing of the new module pass. No full-suite or public
acceptance claim is made.

**S1b resumed (2026-10-23):** Operator confirmed production is stable and selected
continuing people implementation. Finish the private transactional/continuity seam
and verify before checkpointing; keep timezone compatibility separate. No public
activation or deployment. Existing working-tree changes are preserved.

**S1b verification checkpoint (2026-10-23):** The private transaction/continuity
prerequisite is implemented and verified. The shared worker/
scheduler policy resolver now validates people-only edges and mixed facet/presentation
edges under distinct unchanged-fact proofs, with exact historical policy capture,
deterministic IDs, policy bijection and a 100-version ancestry bound. Unsafe/skipped
people edges or capacity failure refuse without cancellation or work/attempt rewrites.
Existing ordinary mutations keep their owning reconciliation rules. The tests now
include actual outer rollback/finalization, scheduler no-op/read-only behavior,
intermediate-history drift, mixed proofs, work states, route staleness and follow-source
freshness. No durable proof table/cache or schema change was introduced.
247 selected tests passed before a full-suite regression revealed needless facet
reads on revoked-rendering fallback. That classification read was removed; all 39
focused people/lineage/revocation tests pass, as do Ruff, new-module strict mypy
and diff hygiene. The corrected full suite passes: **1,102 tests, one skipped,
166.853 seconds**. The shared-module typing check has
one unchanged pre-existing `_rendering_pending` diagnostic; it is not hidden as a pass.
The original 12 authoring tests plus 12 added transaction/continuity checks are
included in that full run. Public command wiring, actual people receipt/replay/admission and dry-run handlers
remain S1c work; full protected disclosure and race matrices remain later slices.

**S1b checkpoint:** The operator selected finishing/checkpointing S1b before S1c.
Checkpoint the eight cohesive implementation/test/tracking files; preserve the
separate pre-existing `AGENTS.md` edit. No push or public activation.

**S1c started (2026-10-23):** The operator selected private local handlers,
canonical receipt/replay/dry-run integration and atomic scheduling-v4 people
authoring. Reuse the S1a/b shared normalization, writer and continuity proof; do
not expose a partial public family. Directory pagination, protected transport and
complete release/race evidence remain later slices. Preserve the existing
`AGENTS.md` edit. No audit, commit, push, migration or deployment is authorized.

**S1c local result:** The private candidate now supplies standalone show/update,
canonical changed/no-op/replay receipts, deterministic previews with real transaction
rollback and existing finalizers, and atomic scheduling-v4 people integration.
Mixed composites produce one version; selected-role replacement preserves unmanaged
roles and old interfaces. People-only v4 edges use indexed receipt evidence and
the distinct role proof, without cancellation/materialization. Current local labels
are read, never stored in receipts. Protected contexts cannot enter this local path;
owner-scoped protected admission, replay disclosure and shared label/release checks
are explicitly pending rather than bypassed. Public family/registries and schema
are unchanged. 26 new handler tests, 193 selected regressions, focused Ruff, strict
typing of the three people modules and diff hygiene pass. The full suite passes:
**1,128 tests, one skipped, 178.820 seconds**. The final defensive receipt-type
check also passes the focused 26-test rerun. This verifies the private local
increment, not protected admission or whole-family acceptance. The changes were
uncommitted at that verification; the authorized checkpoint is recorded below.
The separate pre-existing `AGENTS.md` change is preserved.

**S1c checkpoint / S1d started (2026-10-23):** Operator authorized committing S1c
and proceeding with S1d. Checkpoint `d050ca3` contains only the twelve cohesive
implementation/test/tracking files; the existing `AGENTS.md` edit remains outside
it. Rechecked 26 handler tests, focused Ruff and staged scope; no push. S1d now
reconciles actual role-copy/replacement identities, version producers, transaction
parity and per-PR remaining dependencies on disposable ledgers. Keep all successor
capability and package activation gated. No new external review or deployment.

**S1d current result:** A real-allocator observer exercises all 25 existing version
producers, checking complete role copy/replacement, immutable old rows and actual
transactions/finalizers. The same inventory now links those people-specific tests.
This exposed a canonical copy-ID mismatch in S1c; the exact regression failed
against the checkpoint, then passed with an explicit people-successor copy operand.
Legacy callers retain their copy IDs. No old data, schema or frozen contract changed;
one inaccurate "existing" word in the logical spec is clarified. New tests also
check all unmanaged roles, active agents/accountless people and nonempty adopted
ownership/routing/work preservation. See the
[PR-01–16 evidence map](PEOPLE_RUNTIME_EVIDENCE.md) for precise partial evidence
versus pending admission, disclosure, filtering/cursors, work/race and installed
public gates. **198 selected tests pass (41.860 seconds)**, as do focused Ruff,
strict typing of six runtime owners, 214 local link targets and diff hygiene.
The full suite passes: **1,133 tests, one skipped, 186.307 seconds**. This closes the private S1d
evidence increment, not protected admission, every Slice 1 acceptance item or
whole-family PR qualification. The pre-existing `AGENTS.md` edit is untouched.

**S1d checkpoint authorization (2026-10-24):** Operator requested the focused
commit. Rechecked all 31 people command/writer-parity tests, focused Ruff, strict
typing of six runtime owners and staged diff hygiene. Exclude the separate
`AGENTS.md` edit; no push or next-slice implementation is authorized by this request.

**Next:** Slice 2 scoped
discovery/admission/label/filter/cursor work under the selected sequence.
Keep capability/package activation gated on complete
applicable runtime evidence. No external review, push, migration, operator-ledger
access or deployment occurred.

**Slice 2 started (2026-10-24):** Operator explicitly authorized implementation
from S1d checkpoint `e7c1a41`. Build shared roster/reference/label authority and
bounded cursor-backed discovery, then integrate protected people projections and
person filtering with the existing independent-read owners. Preserve D-01/D-02,
legacy self-only views, private candidate gates and all existing worktree changes.
No public activation, audit, commit, push, migration, operator ledger or deployment
is authorized by this request. Verification uses disposable ledgers only.

**Slice 2 private foundation result (2026-10-24):** Shared scoped roster/reference
and current-label authority, local/protected `pc1` roster paging, and protected
standalone show/update/replay now execute on disposable ledgers. Item grants do not
grant roster/fresh-reference access; existing references can be retained/removed.
Historical role IDs and current directory labels remain separate. Protected reads
are query-only and use fresh source/authority/identity release fences; failed write
release rolls back version/role/audit/receipt/attribution-link facts. Cursor vectors,
canonical encoding, key generation, future membership transitions without epoch bumps,
resource limits and hidden-label noninterference are tested. No persistence/schema
change or public/packaged activation. The existing transaction inventory records the
new private protected outer entrypoint; no new allocator or parallel role registry.

**Verification:** 126 selected people tests passed (16.361 seconds); the full run
passed **1,167 tests, one skipped (202.126 seconds)**. After the last two added
key-rotation/actor tests and defensive refinements, the final focused run passes
**69 tests (29.042 seconds)**. Focused Ruff, strict typing of six runtime owners,
local documentation link targets and diff hygiene pass. This is partial runtime
evidence, not completion of Slice 2 or whole PR-05–08/12/16 acceptance. The unrelated
`AGENTS.md` edit is unchanged; no commit/push/audit/live ledger/deployment.

**Next within Slice 2:** Protected scheduling-v4 fresh/replay admission and the
independent-read integration: optional people sections, authorized person filtering
before temporal expansion, successor read cursors/source/authority proofs, optional
core-reserve degradation and complete cost/race matrices. Keep frozen/self-only
surfaces unchanged. [Evidence and remaining gates](PEOPLE_RUNTIME_EVIDENCE.md).

**Checkpoint / integration authorization (2026-10-24):** Operator authorized
committing this private directory/standalone increment and proceeding with remaining
Slice 2 integration. Exclude the pre-existing `AGENTS.md` edit. Recheck the focused
69-test group, lint and staged diff hygiene before checkpointing. Continue protected
scheduling admission and the independent-read integration without public activation,
external review, push, migration, deployment or operator-ledger access.

**Checkpoint result:** `c937661` contains the thirteen cohesive directory/standalone
implementation, test, inventory and tracking files. The focused 69 tests pass again
(28.962 seconds), with lint and staged diff hygiene; the pre-existing `AGENTS.md`
change is excluded. No push. Remaining Slice 2 integration began from this checkpoint.

**Slice 2 integration result:** Private protected scheduling-v4 now reuses the real
people/rendering hooks, version allocator, route/catalog/reference permission owners,
normal creation ownership/history and atomic receipt attribution. Event participants
and task assignees create, preserve, replace and clear in the composite transaction;
equal replacements keep original IDs. Owner scope is explicit on creation, and
fresh references use that scope, never model-authored identity or unrelated groups.
The exact prospective create owner is admitted internally and persisted after the
item exists but before presentation selection, so approved definition rendering can
compose without an unowned intermediate commit or implicit disclosure grant.

Private schedule/agenda/occurrence successors reuse existing temporal, optional
evidence and ordering owners. People labels are a separate complete optional section;
frozen self-only `subject_roles` is unchanged. Current active role predicates run
after item authority and before temporal expansion. Nonmatching/hidden person IDs
do not trigger identity lookup, nonmatching agenda roots do not enter source facts,
and unavailable-time matching tasks remain unplaced. Stateless `pc1` pages cover
existing section/occurrence and resolved/unplaced streams, with fresh identity,
authority/source/assembly fences and one request-global SQL/time/byte/resource budget.
Only the new private family selects the bounded candidate/projection seams; released
read defaults and public registries/assets are unchanged. No schema/migration.

**Integration verification:** 206 cross-feature tests passed (79.066 seconds), then
the full regression run passed **1,203 tests, one skipped (211.483 seconds)**. The
final focused run, including the subsequently added future label-roster membership
transition case, passed **35 tests (13.822 seconds)**. Focused lint/diff hygiene and
strict typing of six people owners pass. A structural check of both new orchestration modules passes
with untyped definitions/calls/globals allowed; broader strict web/rendering typing
is not clean and is not claimed. See [current evidence](PEOPLE_RUNTIME_EVIDENCE.md).
No whole-family PR qualification or public activation is inferred from these checks.
The integration remains uncommitted; checkpoint `c937661` is not pushed and the
pre-existing `AGENTS.md` edit remains preserved. Next planned slice: full work-state,
lease/mixed-lineage and temporal-source race coverage, retaining remaining read
cost/concurrency matrices and installed/public activation gates explicitly.

**Slice 2 checkpoint authorization (2026-10-24):** Operator requested this focused
commit followed by Slice 3. The final people read/scheduling/protected/contract
group passes **71 tests (17.328 seconds)**; focused Ruff and diff hygiene pass.
Exclude the preserved `AGENTS.md` change. No push or public activation. Slice 3
will exercise the shared work-state, lease/mixed-lineage and temporal-source
freshness contracts on disposable ledgers, preserving the remaining Slice 4 gates.

**Slice 3 started (2026-10-24):** Checkpoint `1e5abf9` includes fourteen cohesive
Slice 2 integration/test/tracking files; the unrelated `AGENTS.md` edit remains
excluded and nothing was pushed. Implement and verify PR-09–11/13/16 work-state,
mixed-edge, recurring/relative-source and writer/lease/attempt race cases through
the existing owners. Preserve exact work/attempt evidence under valid people-only
edges; independently stale or invalid continuity must fail closed, not silently
cancel/resend. No public family activation, new persistence, Whetstone, operator
ledger, send, migration, deployment, further commit or push is authorized.

**Slice 3 result:** Twenty-four new real-ledger regressions exercise exact
eligible/selected/in-progress/retry/started/terminal/absent work, same-intent
ordinary/definition siblings and disabled policy bijection, unchanged attempt
payload/history/provider identity, actual two-connection version/attempt/roster
writer exclusion, stale retries, and prepared-versus-started rendering fences.
Recurring provenance, actual recurrence replacement, item/selected-occurrence
follow-source invalidation and explicit unchanged-time refresh are covered;
snapshot bindings remain non-governing. Exact people-family permission races
cover external grant revoke, timed grant expiry/activation without epoch writes,
and initiating replay after edit/roster loss but not after read revocation.
No runtime defect was confirmed: the existing owners satisfy these exercised
contracts, so no production logic, persistence, schema or package change is made.

**Slice 3 verification:** The affected owner group passes **168 tests (30.921
seconds)**. Full discovery passes **1,224 tests, one skipped (221.161 seconds)**;
the final **86-test** group, including the four permission-race tests added after
full discovery began, passes in **29.380 seconds**. Focused Ruff, strict typing of
six unchanged people runtime owners, 223 local link targets and diff hygiene pass.
See the [per-PR evidence map](PEOPLE_RUNTIME_EVIDENCE.md). At verification the Slice 3
tests/tracking were uncommitted and `AGENTS.md` remained preserved. No push, audit, migration,
operator ledger, send or deployment. Slice 4 retains installed CLI/HTTP/frozen
qualification and every remaining cost/concurrency/complete-family gate before
activation; none is waived by this private verification.

**Slice 3 checkpoint authorization (2026-10-24):** Operator requested the focused
commit. All 24 new regressions pass again (7.442 seconds), with focused Ruff and
diff hygiene. Include only the three new test modules and their backlog/plan/
evidence updates; exclude the pre-existing `AGENTS.md` change. No push, Slice 4
implementation, public activation, migration or deployment is authorized here.

**Slice 4 started (2026-10-24):** Operator explicitly selected the cohesive final
implementation slice: remaining bounded/privacy/access evidence, exact local and
protected HTTP successors, complete installed schema/registry closure, public
CLI/HTTP parity, frozen compatibility and operator documentation. Preserve all
existing command versions, self-only read contracts and the `AGENTS.md` edit.
Implementation may declare the complete verified runtime family, but not advertise
partial capability or infer staging/Packs/UI adoption. No push, Whetstone, live
ledger, migration, external send, deployment or further commit is authorized.

**Slice 4 result (2026-10-24):** Runtime 0.11.0 activates the complete reviewed
family: three standalone local people commands, additive schedule create/update
v4, and exactly eight protected HTTP v3 operations. The independently pinned
39-asset package contains all 36 schema documents; missing/tampered assets or
required declarations fail closed without source fallback. The frozen web,
rendering and revision-readback bundles are unchanged. Schema 19, physical storage,
Tickerd requirements, existing command versions, compact receipts and self-only
read projections are preserved. `jsonschema` is now a declared base dependency
because local public commands validate the installed contracts.

The remaining capacity/privacy tests verify exact role/candidate/roster sentinels,
indexed owner/group/grant/role probes, shared snapshot budgets and filtering before
expansion/pagination. Adding 3,000 hidden roots and 3,000 unrelated grants leaves
the dense authorized response/cursor and measured 44,800 VM-step cost unchanged.
Transport coverage verifies all routes, selected identity, permission failures,
decoded inner-result parity, deadlines and serialization rollback. A real
noneditable installed wheel passes public CLI/HTTP, history/no-op/replay/dry-run,
roster/occurrence pagination, frozen interfaces and deep disposable verification.

**Slice 4 verification:** Final full discovery passes **1,263 tests, one skipped
(260.364 seconds)**. The skip is the pre-existing revision-readback wheel harness
without local setuptools; it is not represented as executed. The separate prepared
installed-wheel verification returns `PASS` with eight HTTP routes, 36 packaged
schemas and zero real sends; `pip check` passes. The final selected public/contract/
documentation group passes **67 tests (39.635 seconds)**. Focused Ruff, strict
typing of six people owners, all four package sync checks, 371 local documentation
link targets and diff hygiene pass. The final documentation/declaration/scaffold
check passes 12 tests (0.252 seconds).
The preceding full run had only two stale 0.10.0 version assertions; both were
corrected to 0.11.0 before the final full run. Exact hashes, commands and acceptance
limits are in [runtime evidence](PEOPLE_RUNTIME_EVIDENCE.md#slice-4--public-transport-package-and-bounded-read-completion).

[Operator instructions](PEOPLE_COMMANDS.md) are linked progressively from the
quickstart/guide. A separate protected people cursor file enables roster paging
and the whole v3 web family (`SPINE_PEOPLE_CURSOR_CONFIG` locally;
`--people-cursor-config` for web). Bad/missing web configuration disables v3, not
valid older families. This is not stronger authentication, a new grant, or routing.
The unrelated `AGENTS.md` edit is preserved. No Whetstone run, operator ledger,
migration, external send, commit, push or deployment occurred. The next operational
step is an explicitly authorized focused checkpoint, followed by a separately
authorized rollout and consumer adoption; no retained roadmap item is selected.

**Slice 4 checkpoint authorization (2026-10-24):** The operator requested the
focused local implementation commit after reviewing the Specification chat's
completion report. Include the cohesive 0.11.0 runtime, packaged contracts,
tests and operator/delivery records. Preserve the unrelated `AGENTS.md` change.
This authorization includes neither pushing nor deployment or consumer adoption.

### SPINE-060 — Ratify and codify people and responsibility

**Status:** Done — logical v1.0.0 ratified; source-only machine candidate v0.1.0
and offline evidence codified/verified, 2026-10-16. Machine review and all runtime
obligations remain pending; no implementation or exposure is claimed.
**Scope:** Accept logical v1.0.0; define closed standalone and successor authoring/read
schemas, planned registry, permission/error/cursor/budget and role-only continuity
rules, offline fixtures and tests. Preserve existing runtime and packaged web pins.
**Boundary:** No runtime, DDL/migration, live ledger, frontend/Packs, nested review,
commit, push or deployment. Machine codification requires its own review before
runtime activation. Approved D-01/D-02 are not reopened by technical encodings.
**Delivered:** [Accepted logical leaf](../specs/people-and-responsibility.md),
[planned registry](../contracts/people-and-responsibility.v1.json),
[fixture manifest](../contracts/people-and-responsibility-fixture-manifest.json),
12 closed source-only schemas and explicit 24-schema dependency closure. Covers
three standalone commands, additive scheduling v4 candidates and protected people/
independent-read successors; current selectors, web registries, compiled declarations,
physical schema and packaged contracts remain unchanged. Exact request/effect/replay,
permission/disclosure, identity, error, cursor, budget, proof and indexed-query
requirements are codified. Role-only continuity is separate from facet-only equality;
source-event edits retain existing follow_source invalidation semantics.
**Evidence:** 49 positive/negative wire fixtures; 44 declared pure-model cases;
four exact canonical preimage/hash vectors and two deterministic test-only cursor
MAC vectors. The 12 new offline tests and all 202 contract-focused tests passed;
Ruff, four contract synchronization checks, local links and diff hygiene passed.
No runtime, existing schema, packaged bundle or dependency change; no live ledger,
nested review, commit, push or deployment. Fixture/model evidence is explicitly not
transaction, authorization, query-plan, installed-transport or worker proof.
**Next:** Checkpoint and obtain approval for a bounded machine-contract review.
After that gate, plan/implement PR-01–16 with exact runtime declarations and executable
public CLI/HTTP, writer/finalizer, query/concurrency and work-state evidence. No
additional product decision is currently identified; D-01/D-02 remain unchanged.

### SPINE-059 — Draft people and responsibility contracts

**Status:** Done — first specification draft and consistency amendments verified
2026-10-16; product policies D-01/D-02 subsequently approved the same day and bounded
review passed. Ratification/codification is separately tracked by SPINE-060;
implementation remains pending.
**Baseline:** `8f3c50b6fd1b4aa534e50925b7417a7a80d19122`, runtime 0.10.0/schema 19.
**Scope:** One [logical leaf](../specs/people-and-responsibility.md) over existing
subjects, memberships and versioned subject roles. Specify participation versus
assignment, preserve access ownership and routing, outline scoped discovery,
authoring/read/filter successors, role-only work continuity and acceptance fixtures.
**Boundary:** No runtime/SQL/schema/package changes, machine-contract publication,
ratification, Whetstone execution, deployment, UI or Spine Packs edits. The operator
subsequently authorized a local checkpoint and bounded-audit preparation, not a push
or nested review.
Do not treat a subject role as a grant, recipient or account; do not relax existing
web checks or facet-only continuity to implement this feature implicitly.
**Product decisions:** D-01 approved current group-roster discovery for all active
member/admin/owner roles, with independent item-create/edit checks and fresh reference
eligibility restricted to the item's owner scope. Cross-scope assignment remains
deferred, including private tasks assigned to another shared-group member. D-02
approved item-read disclosure of association IDs/roles/statuses, with separate current
authority for directory labels and no private-record access. Both were confirmed on
2026-10-16; neither changes current runtime permissions. No additional
family/beneficiary/driver taxonomy is selected.
**Delivered:** Draft v0.1.1 defines the four independent dimensions; series-level
event participants and task assignees; replacement/history semantics; unscheduled
assignment; operator-approved roster/association disclosure policies;
standalone/composite/read successors; and a separate role-only continuity proof. It explicitly preserves
current self-only HTTP rules and facet-only equality. Ten acceptance families and
the physical/cursor/error/package codification gates remain explicit; no machine
artifacts or runtime readiness is claimed.
**Verification:** Reviewed existing role schema, task authoring, web reference and
projection restrictions, access policy and facet continuity. All 10 changed/new
files are Markdown; 283 local link targets, authority/status/tracking assertions
and `git diff --check` passed. No runtime tests run for this documentation-only
draft; no nested review, implementation or deployment occurred.
**Checkpoint:** `d12c16fa1dfad137390eebdeb3a54b73819021b7` (local; not pushed).
**Review preparation:** Staged [people-and-responsibility-contract-audit-001
notes](../whetstone_runs/people-and-responsibility-contract-audit-001/audit-notes.md)
with exactly 16 committed specification inputs, built-in consistency profile and
proposed Codex `gpt-6.1-sol` reviewer. Local hash inventory binds the checkpoint;
the operator subsequently approved sending the 16 specifications. The execution
safety check blocked launch because approval did not explicitly include notes,
built-in reviewer/profile context and generated audit copies. No reviewer started
or package was sent on that attempt. The operator then explicitly approved notes,
built-in reviewer/consistency context and generated copies alongside those sources;
one reviewer-only audit completed under that complete authorization.
**Review outcome:** Codex `gpt-6.1-sol`, built-in consistency profile: `pass`,
`boundary_preserved=true`, no blockers, majors, minors or nits. Inspected the
[report](../whetstone_runs/people-and-responsibility-contract-audit-001/change_audit/change_audit_report.md)
and feedback; verified the manifest's exact 16-file inventory/model/profile and
unchanged source/notes hashes after the run. No Editor, source correction, runtime
change, ratification or convergence claim. No product decision pressure returned.
**Next:** Operator authorized ratification and machine codification under SPINE-060.
Implementation remains a later gate; no additional review is prescribed by this
logical bounded result.

### SPINE-058 — Deliver trusted-local facet revision readback

**Status:** Done — operator-authorized ratification and local implementation verified
2026-10-15 after planning checkpoint `d8dbc24`. Leaf contract ratified as v1.0.0;
runtime 0.10.0/schema 19 implements RR-01–11. Committed and pushed as `8f3c50b`;
deployment is not verified by this task. Consumer adoption remains separate.
**Dependency:** SPINE-055–057 draft/contracts/fixtures and minor clarification are
pushed through `3968dfd2beeb08411468494b7cb465471bbc52fd`. The bounded review found
no blockers or majors; its single minor was manually corrected and verified, not
re-audited. Ratification accepts that corrected v0.1.1 design without changing its
wire shape or trusted-local boundary.
**Authority:** [Readback leaf](../specs/facet-schema-revision-readback.md), its
[machine companion](../contracts/facet-schema-revision-readback.v1.json) and
[fixture manifest](../contracts/facet-schema-revision-readback-fixture-manifest.json).
This task allocates implementation/proof; it does not change those contracts.
**Scope:** One cohesive additive trusted-local release of
`facet_schema.revision.show`, resolving an exact revision ID to its actual root and
complete immutable definition using existing storage.
**Sequence:**

1. Explicitly ratify the reviewed logical/machine contract, preserving pending
   runtime obligations and unimplemented status until executable proof exists.
2. On implementation authorization, add bounded snapshot lookup, public CLI dispatch,
   read-only compiled registry/prerequisite declarations and deliberate installed
   local schema dependency closure. Reuse stored versioned decoding and existing
   indexes. Add runtime tests alongside the command, not as a later project.
3. Complete RR-01–11, operator documentation and additive release declarations;
   record exact evidence before advertising the capability. Commit/push, deployment
   and Spine Packs adoption each require their own authorization.

**Acceptance/proof:** Map every RR-01–11 obligation to executable evidence:

- Public CLI current/historical/retired reads and the A2/B2/B1 cross-root witness
  preserve exact root identity, definition/hash/ordinal (RR-01–03).
- Missing versus corrupt/unsupported-history failures, combined-input precedence
  and dry-run markers match the closed contract (RR-04–06).
- Success/failure are mutation-free; indexed bounded lookup fails closed at all
  specified byte/resource/SQL/time/lock limits; concurrent publish/retire yields one
  coherent snapshot (RR-07–09).
- Existing commands, binding/rendering shapes and frozen web surfaces remain
  unchanged; an installed non-editable package exposes the intended local contracts
  with exact compiled prerequisite parity (RR-10–11).

Run focused command/contract/storage/preflight/package regressions first, then the
appropriate full repository suite, contract-sync and diff hygiene checks. Use only
disposable ledgers and test adapters; no operator-ledger or delivery activity.
**Boundary:** No HTTP/MCP exposure, new authorization model, batch/history enumeration,
root probing, database migration, schema/index changes, facet-value authoring,
notification behavior changes or Spine Packs edits. Do not revive deferred work.
**Handoff:** Supply Spine Packs the exact implemented release commit/runtime/schema,
selector/request/result/failure contract and schema closure, with RR evidence and
the A2/B2/B1 example. Packs must explicitly adopt that pin and qualify FR-2 planning;
neither this plan nor Spine's tests qualify its installer.
**Delivered:** Runtime 0.10.0/schema 19 adds the trusted-local command, bounded
snapshot lookup, stored versioned decoder/parity checks, exact error precedence,
read-only compiled registration and an eight-resource installed local contract
closure. No migration or existing wire shape changed. The full-suite run exposed
an existing coupling between the complete local command set and the frozen facet
HTTP set; the adapter now checks the reviewed eleven-command resolver set instead.
The new command remains denied at both HTTP paths and direct protected-service entry.
Frozen web bytes/pins remain unchanged. Operator guides include progressive-disclosure
examples and the stop-versus-not-found distinction.
**Executable evidence:** All following names are methods of
[`FacetSchemaRevisionReadbackTests`](../tests/test_facet_schema_revision_readback.py)
unless noted; fixtures/models remain offline examples, not substituted runtime proof.

| Obligation | Evidence |
| --- | --- |
| RR-01–03 | `test_public_cli_cross_root_history_retirement_and_zero_writes`: two roots, both advanced, real B1 binding and rendering pin, exact historical/current/retired output, frozen root-addressed show parity |
| RR-04/06 | `test_cli_combined_error_precedence_missing_opaque_and_dry_run`: all twelve combined-error vectors in both member orders, exact opaque IDs, invalid Unicode/types and dry-run envelope |
| RR-05 | `test_corrupt_historical_evidence_fails_closed_without_repair`: real damaged disposable definitions/hash/version markers/root links/current pointers and missing/drifted field projections |
| RR-07 | Public-CLI table snapshots plus `direct` no-write harness; `test_indexed_point_reads_no_deep_checks_no_reference_dereference` additionally denies SQL writes with an authorizer |
| RR-08 | `test_capacity_byte_sql_time_resource_and_lock_limits`, indexed EXPLAIN plans and LIMIT 33 check; oversized persisted definitions/field counts fail in the stored decoder |
| RR-09 | `test_concurrent_publish_retire_uses_one_snapshot_and_next_read_observes_change`: independent public-CLI writer connections interleaved with the selected read |
| RR-10 | Existing facet/rendering/web regressions plus `FacetWebTests.test_http_closed_routes_and_configuration`; unchanged web/schema/migration bytes and contract-sync checks |
| RR-11 | `test_installed_wheel_public_cli_and_exact_local_schema_closure` builds offline, installs non-editably into an isolated venv, verifies every package pin/dependency and invokes the installed CLI outside the source tree; `test_admission_registry_and_no_cursor_configuration` proves exact required-contract failure and cursor independence |

**Verification:** 119 focused tests, 68 targeted web regressions and three frozen-web
contract tests passed. Final full discovery: 1,041 tests passed in 167.858s after
the HTTP-set separation and contract-harness correction. Ruff, all four contract-
sync checks, schema manifest, compileall, packaged registry parity, 277 local Markdown
link targets and diff hygiene pass. The default venv lacks setuptools; the wheel test uses an
existing local prepared build interpreter through `SPINE_WHEEL_BUILD_PYTHON`, with
network access disabled for build/install. Runtime isolation does not borrow source
imports or the build environment's dependencies.
**Next:** Exact-release handoff supplied; downstream adoption and staging verification
belong to their separately authorized tasks. No automatic deployment, Packs adoption, further
Whetstone pass or convergence claim.

### SPINE-057 — Clarify revision-readback request error precedence

**Status:** Done — targeted manual draft-contract/model patch verified 2026-10-15;
committed and pushed as `3968dfd`; not ratified, implemented or re-audited.
**Source:** SPINE-056 audit `fb_001` (minor); pass_with_minor_clarification with
boundary preserved, no blocker or major finding.
**Scope:** Specify extra-before-missing shape validation and deterministic field
ordering, retain selector-before-ID validation, and add offline expected code/field/
exit vectors for combined malformed requests. Keep executable enforcement pending
under RR-06 and preserve all source-only/runtime/HTTP boundaries.
**Boundary:** No runtime implementation, old wire/schema change, migration, audit
rerun, ratification, push, deployment, send or changes to Spine Packs.
**Delivered:** Leaf draft v0.1.1 Section 5 defines extra-before-missing precedence,
case-sensitive Unicode code-point field order, key-existence presence, and selector-
before-ID validation. Machine contract/request-schema commentary mirror the rule.
The fixture manifest indexes 12 expected code/field/exit vectors; two added offline
tests verify the rule, reversed member ordering and the frozen failure envelope.
Executable enforcement remains a pending RR-06 gate; this is not runtime proof.
**Verification:** 47 focused contract tests passed, plus Ruff, all three contract
sync checks, schema-object manifest and diff hygiene checks. Runtime source and
frozen web bundles/pins are unchanged. Prior audit artifacts remain historical;
the patched bytes have not been reviewed by a second nested Reviewer.

### SPINE-056 — Bounded facet revision readback contract review

**Status:** Done — exact-package send approved and one reviewer-only pass completed
2026-10-15; pass_with_minor_clarification, boundary preserved.
**Baseline:** SPINE-055 committed as `a110ea2ae7601cbf0fe6084fa4b0e34fb5135a03`.
**Mode:** One reviewer-only Whetstone `audit-change`, built-in consistency profile,
planned GPT-6.1 Sol Reviewer; no Editor, source edits or convergence claim.
**Scope:** [Audit notes](../whetstone_runs/facet-schema-revision-readback-contract-audit-001/audit-notes.md)
list exactly 43 source files plus the notes, built-in reviewer/profile context and
generated audit copies. Local-only prepared-inputs.json pins byte lengths/hashes;
it is not a reviewer input. Check identity/history, deterministic errors, immutable
decoding, resource/transaction bounds, trusted-local-only exposure, frozen web
packaging, fixture/model limits and the historical-pin consumer handoff.
**Preparation evidence:** 45 focused contract tests, three contract sync checks and
diff hygiene passed. Every selected source matches the baseline; inventory size is
474,287 bytes excluding notes/context. Current CLI help and reviewer version checked.
**Boundary:** Only the approved nested Reviewer pass; no ratification, runtime proof, implementation,
extra payload, ledger/send, automatic rerun, source patch, commit, push or deployment.
**Outcome:** GPT-6.1 Sol / built-in consistency; 0 blockers, 0 major, 1 minor,
0 nits. `fb_001` asks for deterministic shape-validation precedence when multiple
required fields are missing, multiple extras exist, or missing/extra fields coexist,
plus offline expected-outcome vectors and retained RR-06 runtime enforcement.
**Evidence:** [Report](../whetstone_runs/facet-schema-revision-readback-contract-audit-001/change_audit/change_audit_report.md)
and [feedback](../whetstone_runs/facet-schema-revision-readback-contract-audit-001/change_audit/change_audit_feedback.json).
Post-run hashes confirm all 43 sources and approved notes unchanged; the actual
audit manifest exactly matches the approved input inventory. The notes' preparation-
time pending status is superseded by local authorization.md without changing notes bytes.
**Next:** The separately authorized manual patch is recorded under SPINE-057.
This audit itself ran no Editor or source patch; the corrected bytes have not been
re-audited. No convergence is claimed.

### SPINE-055 — Specify trusted-local facet revision readback

**Status:** Done — draft spec, source-only contracts and offline fixtures verified
2026-10-13; included in the authorized 2026-10-14 specification checkpoint.
Pushed through `3968dfd`; not ratified or implemented.
**Baseline:** `57cda1c2d5589360ee8efe7155fd20b503034c2a`, runtime 0.9.1/schema 19.
**Finding:** Current root lists cannot map an arbitrary historical revision pin to
its root; old show requires that unknown root. Static source and ten offline schema
checks confirmed the gap, not an implementation violation. Root probing cannot
distinguish a missing revision from a wrong root/revision pair by error code/field.
**Scope:** Draft `facet_schema.revision.show` with source-only closed contracts,
immutable current/historical/retired readback, bounds/failures, computed fixtures and
offline oracles. Keep the logical/storage owners and existing registries unchanged.
**Boundary:** No runtime dispatch/declaration, HTTP exposure, storage migration,
operator ledger, send, Whetstone run, push or changes to Spine Packs.
**Delivered:** [Readback leaf](../specs/facet-schema-revision-readback.md), separate
draft command/fixture manifests, three closed request/success/failure schemas,
18 structural fixtures, six synthetic historical-state witnesses and eight offline
contract/model tests. The A2/B2/B1 witness resolves B1 to actual root B without
following current pointers or desired keys. Current/retired success and corruption/
not-found distinctions preserve immutable hashes. Web generators explicitly exclude
these source-only schemas; existing bundles, pins and registries are unchanged.
**Verification:** 45 focused contract tests passed. Ruff, all three contract-sync
checks, schema-object manifest check, 243 local Markdown link targets and
`git diff --check` passed. These are offline contract/model checks, not runtime
qualification. RR-01–11 executable acceptance obligations remain pending.
**Next gate:** Bounded contract review, then explicit ratification/implementation
and exact-baseline consumer adoption; not an authorization to start those steps.

### SPINE-054 — Repair successor notification-profile listing

**Status:** Done — implemented and locally verified 2026-10-10; included in this
authorized corrective release checkpoint, not pushed or deployed.
**Baseline:** `01ebce7b0c5fb9234e0eab55daca96b01c5cb6a7`, runtime 0.9.0/schema 19.
**Evidence:** Exact-source public CLI reproduction on a disposable ledger confirmed
ordinary v2 create/show success but v2 list failure whenever a selected page contains
a v2 revision. Empty/v1-only pages, filtering and cursor invalidation still work.
**Scope:** Separate catalog page selection from version-specific profile projection;
preserve the legacy guard, snapshot/cursor semantics, historical hashes and read-only
behavior. Prepare runtime 0.9.1 with unchanged schema and public contract families.
**Acceptance:** Public CLI regressions for ordinary/definition-pinned v2, mixed catalogs,
pagination, v1-to-v2 histories, owner/status filters, cursor invalidation and schema
validation; focused and full suites plus packaging/manifest hygiene checks.
**Boundary:** No live ledger, migration change, notification send, deployment
or push. Spine Packs must separately approve and pin the repaired release.
**Delivered:** The shared catalog helper takes an internal projection callback with
the original legacy guard as its default. The v2 list handler supplies the exact
successor projection and no longer reloads every page entry. Selection, ordering,
snapshot hashes and cursor validation are unchanged; no stored facts are rewritten.
`tests/test_profile_v2_listing.py` provides six public-CLI regressions on disposable
ledgers. V2-list cases failed against the original handler and pass after repair;
legacy rejection, historical hashes and read-only ledger snapshots are retained.
**Verification:** Focused suite: 116 tests passed. Full unittest discovery: 1,023
tests passed (162.610s). Ruff, compileall, contract sync, schema manifest and diff
hygiene checks passed. A non-editable 0.9.1 wheel installed in the disposable test
runtime passed all six listing regressions and the release script, including mixed
v1/v2 public-CLI pagination, exact resource pins, migration and paired-backup checks,
and old-worker refusal. `pip check` passed. Wheel SHA-256:
`2be842511413a87a614a49d1b917498cc1323fcab9cc78b3d9ebd80dc1cecdfc`.
Temporary logs/artifacts are under `/private/tmp/spine-profile-v2-wheel.kJF3vy` and
`/private/tmp/spine-profile-v2-{focused,full}.log`; not published release assets.
**Next handoff:** Push this checkpoint when authorized; Spine Packs must approve
its exact repaired commit instead of qualifying `01ebce7` unchanged.

## Rendering delivery — implementation sequence

The operator approved implementation planning and then SPINE-051 implementation on
2026-10-05, then committed that checkpoint and authorized SPINE-052 on 2026-10-06.
SPINE-051 and SPINE-052 were committed as internal checkpoints (`653e135`, `b729346`).
SPINE-053 completes the cohesive local release in runtime 0.9.0/schema 19 and is
included in this release checkpoint. There was no intermediate staging deployment.
Specs/contracts retain authority. RI-01–RI-14 local release evidence is recorded below;
deployment, real sends, new HTTP exposure and pack adoption remain separate.
The [implementation plan](IMPLEMENTATION_PLAN.md#planned-delivery-facet-aware-notification-rendering-spine-051053)
owns sequencing rationale and the proof allocation. Do not activate successor command
families, the integration capability or production migration until all three slices
and end-to-end verification are complete. New HTTP exposure and pack adoption stay separate.

### SPINE-051 — Rendering persistence and authoring foundation

**Status:** Implemented — internal candidate checkpoint, 2026-10-05; committed as
`653e135` on 2026-10-06. Public activation remains off.
**Dependencies:** SPINE-038 schema-18 location protection; SPINE-049 ratified design;
SPINE-050 bounded review and locally verified fixture correction (`da128c5`).
**Scope:** Integration Sections 2–5, 7–9 and 11: candidate migration/fresh schema,
canonical storage/reference indexes/guards, historical ordinary backfill, all-policy-
writer inventory/finalization, shared exact-descendant resolver, definition/disclosure
catalog commands and permission/cursor rules, profile/schedule/direct-reminder
successor authoring, and original application evidence. Preserve replay/no-op/dry-run,
old decoders and old-request loss guards. Fresh local creation stays ordinary-only;
selected detail requires explicit ownership adoption and a later presentation edit.
**Acceptance:** Implement disposable-ledger proofs for RI-02/04/11/13 and the A portions
of RI-01/03/05/10/12. Demonstrate all writers copy valid supporting facts, atomic
rollback includes materialization/audit/receipts, read paths meet declared bounds,
and candidate migrations preserve history and fail without partial activation.
Test exact/ambiguous grants, role denials, profile duplicate semantics and all corrected
wire limits/evidence. Record concrete test mappings; unexecuted RI cases stay pending.
**Boundary:** No live ledger, deployment, adapter sends or public activation. Candidate
migrations/handlers are exercised internally. Do not add an owner input, implicit
adoption, scheduler hold, broader protected-location rights or schema number in this plan.
**Handoff:** Slice B receives working storage, authoring, writer/ancestry services and
their tests, not merely schema files. Actual schema/version assignment is coordinated
with final release activation, after checking the then-current migration baseline.
**Evidence:** Candidate DDL, an atomic schema-18 installer, compiled object-fingerprint
manifest and writer inventory; immutable catalog/profile/presentation decoding;
transaction-owned finalization over allocator- and SQL-tracked writes; private shared
profile/schedule/direct-reminder authoring hooks and catalog/admission/cursor handlers.
`tests/test_rendering_authoring_foundation.py` exercises catalog replay/no-op/dry-run,
computed v2 hash oracles, cursor/query bounds, missing support and interrupted migration.
`tests/test_rendering_successor_authoring.py` exercises profile pins, v1 loss guards,
ordinary creation → explicit adoption → presentation edit, exact/ambiguous disclosure,
application provenance, direct v2 edits, work preservation and rollback (RI-02/04 and
authoring portions of RI-03/05). `tests/test_rendering_permissions.py` covers roles,
spoofed actors, private catalog visibility, protected-location denial, cursor identity,
expiry and key rotation (authoring RI-10/11). `tests/test_rendering_storage_integrity.py`
executes all existing producer paths and shared-intent copy chains, validates manifests,
checks the fresh read-release fence, and preserves populated v1 profile/attempt bytes
(RI-13 and A portions of RI-01/05/12). Delivery races, operational exclusion, complete
restore/old-worker release checks and readback/activation remain assigned to B/C.
**Packaging note:** Candidate DDL is outside numbered migrations; package-data patterns
include it and both inventories. Local wheel building could not run because the
available Python environments lack `setuptools`; installed-wheel qualification remains
a release-checkpoint requirement, not a claim of completed packaging verification.
**Verification:** Full unittest discovery passed 894 tests; a subsequently added
candidate-storage run of the eight existing profile regressions also passed. Focused
candidate tests, Ruff, compileall, changed-document local links and diff hygiene pass.
Checkpoint committed as `653e135` after 104 focused tests, Ruff and diff checks.
No push, deployment or live-ledger change was performed.

### SPINE-052 — Integrate facet details into notification attempts

**Status:** Implemented — verified internal candidate checkpoint, 2026-10-06.
Public activation remains gated.
**Dependencies:** Complete candidate persistence/authoring and shared ancestry services.
**Scope:** Integration Sections 4/6 and attempt-time Section 7 rules: scheduler/worker
current-policy resolution, unchanged work/lease/retry/provider identity, deterministic
scalar/location-label suffixes, current facet/disclosure/access checks, ordinary fallback
and omission privacy, one immutable v2 rendering committed with its existing attempt.
Exercise recurring/follow-source and shared-intent cases, stored replay versus a fresh
retry, and edit/revoke/ownership/route races. Preserve v1 ordinary bytes and no-idle-write
behavior. Evidence corruption/size errors fail before adapter invocation.
**Acceptance:** Execute RI-06/07/08/09, complete delivery portions of RI-01/03/05/10,
and preserve Slice A regressions. Cover queued, leased, retry, started, terminal,
independently stale and absent work; prove presentation-only edits neither materialize
nor resend. Prove strict setup with verified operational exclusion and the possible
ordinary send between setup steps without it. Use deterministic adapters and fault
injection, no real recipients. Map evidence to each required oracle.
**Boundary:** No new send ledger, new provider identity, automatic service controls,
grace extension, advisory runtime or public activation.
**Handoff:** Slice C receives the tested authoring-to-attempt flow, including fallback,
replay, concurrency and failure-path evidence; readback/release gates remain outstanding.
**Evidence:** `tests/test_rendering_delivery.py` executes real disposable-ledger
authoring, scheduler/worker and attempt paths. The candidate renderer builds ordered
typed-scalar/approved-location-label suffixes over the unchanged v1 base. Selected
omissions stay v2; inactive disclosure and unapproved location cases avoid private
source lookups. Exact immutable definition/schema/presentation pins and bounded
canonical evidence are checked at insertion and by the SQL-tracked commit finalizer.
The existing attempt's `BEGIN IMMEDIATE` fence rechecks current item, policy, facet,
ownership, disclosure and route facts; same-attempt replay loads stored bytes, while
a new retry retains its provider identity and may render current values.

| Proof allocation | Executed evidence |
| --- | --- |
| RI-01/05 | Frozen unselected v1 body/hash/envelope comparison; shared-intent siblings with distinct presentations after facet copy-forward; existing ancestry and profile regressions rerun |
| RI-03 | Already-due within-grace ordinary start before adoption/edit; exclusion through explicit materialization; failed edit preserves separately committed item/adoption; expired opportunities receive no new grace; started ordinary history is retained |
| RI-06 | Complete queued, in-progress, retry, started and terminal work rows unchanged across facet/presentation edits; selected Tickerd work survives an intervening edit; absent work stays absent; independently stale/cancelled work is not rescued |
| RI-07 | Facet/revoke/ownership/route edits between preparation and commit fail before send; fresh attempts use current facts; real two-connection SQLite writer contention serializes revocation behind the attempt commit |
| RI-08 | Rendering insert and commit-finalizer interruption roll back both rows and invoke no adapter; corrupt supporting facts/raw evidence and byte-cap failures fail closed; scalar limits, missing/schema-mismatched facets and suffix overflow omit without private evidence |
| RI-09 | Started replay after edits/revocation/clock advance reuses immutable bytes; gateway timeout followed by new retry creates two attempt/rendering records but one simulated provider delivery under the unchanged provider key |
| RI-10 delivery portion | Only explicitly approved location labels appear, never addresses/other metadata; unapproved locations are not looked up; existing protected-location/role tests rerun |

Recurring work uses the current series facet snapshot and the occurrence's target;
follow-source tasks use their own facets and reject a stale source binding. No real
recipient or external gateway was contacted. The fixtures' source-only obligation labels remain
historical; this table records actual execution rather than asserting complete
RI-01–RI-14 release qualification. Readback, restore/old-worker and installed-wheel
release proofs remain assigned to C.
**Verification:** Final consolidated full unittest discovery passed 960 tests;
217 focused tests passed, including all 58 delivery-module tests (inherited authoring
regressions included). Ruff, compileall, both web-contract sync checks, 152 local
documentation link targets and diff hygiene passed. Runtime 0.8.3/schema 18, public
registry and current web contracts are unchanged; candidate support is not advertised.
No push or deployment. Installed-wheel verification remains a C release gate.

### SPINE-053 — Complete rendering readback and release verification

**Status:** Done — implemented and locally verified 2026-10-06 after SPINE-052 commit
`b729346`; included in this release checkpoint, not pushed or deployed.
**Dependencies:** End-to-end candidate storage, authoring and delivery behavior.
**Scope:** Schedule-show v2 and successor response/receipt projections; exact historical
v1/v2 decoding; safe old summary/redaction behavior; CLI discovery/help; generic operator
guidance with progressive disclosure; complete release proof and activation packaging.
Keep current compact/web families unchanged. Document explicit ownership/adoption,
definition/disclosure/presentation setup, retirement versus revocation, fallback versus
failure, and strict setup's external materializer-exclusion requirement.
**Acceptance:** Execute RI-14 and release RI-12 checks, rerun every RI-01–RI-14 family
together with focused/full regression suites, and record tests, results and any skipped
or blocked proof. Verify fresh/populated migration, all-writer coverage, concurrency,
paired backup/code rollback, old-worker refusal, exact capability/schema pins, bounded
preflight and installed package resources. Only then activate matching local command
families, integration capability and migration/runtime manifest as one coherent release.
**Boundary:** Planning/implementation completion does not authorize deployment, external
sends or new HTTP registry exposure. No fields added to frozen web schemas; a broader
web contract and pack installer support require separate work and approval.
**Handoff:** A version-pinned staging deployment prompt with backup, all-writer shutdown,
deliberate protected cursor configuration, health/readback checks, controlled canaries,
and restore instructions that retain the newer ledger. No live execution in this task.

**Delivered:** Exact `spine.schedule-show.v2` projections preserve stored v1/v2 attempt
renderings and expose current presentation/application pins; v1 full projections
reject unrepresentable successor evidence instead of mislabelling it. Frozen compact
and independent web summaries omit facet values and do not load rendering evidence.
The local dispatch/registry, schema-19 migration and manifest, runtime 0.9.0 capability
declarations, CLI help/configuration, packaged local schemas/pins and progressive
[operator guide](NOTIFICATION_RENDERING_GUIDE.md) activate together. Current HTTP
schemas/registries and their packaged bytes are unchanged. Web dependency validation
keeps exact frozen prerequisites and checks the full local runtime union.

**Release proof mapping:**

| Families | Executable evidence |
| --- | --- |
| RI-01/02/03/04/05 | `test_rendering_authoring_foundation`, `test_rendering_successor_authoring`, `test_rendering_storage_integrity`, plus the ordinary-byte/shared-intent/setup interleaving tests in `test_rendering_delivery` recorded under SPINE-052 |
| RI-06/07/08/09 | `test_rendering_delivery`: work-state matrix, actual two-connection writer contention, preparation/commit interruptions, immutable started replay, fresh retry and simulated provider deduplication |
| RI-10/11 | `test_rendering_permissions`: authoring roles/grants, protected-location denial, cursor/context/expiry/rotation and indexed bounded reads; `test_rendering_delivery` verifies attempt-time scope/label-only release |
| RI-12/13 | Existing storage finalizer/all-writer proofs rerun; `test_rendering_release.test_populated_migration_faults_and_backup_restore` checks five failure stages, populated migration, metadata parity and backup; `scripts/verify_rendering_wheel.py` checks the actual predecessor wheel/worker refusal and paired backup verification |
| RI-14 | Seven `RenderingReleaseTests`: stored v1/v2 attempts after edits/revocation, v1/v2 profile readback against schemas, public CLI/compact/dry-run, frozen web summaries with no rendering reads, and bounded metadata-only preflight; installed-wheel resource pin/registry validation |

**Verification:** Focused final contracts/readback: 41 tests passed. Full
`.venv/bin/python -m unittest discover -s tests -q`: 1,017 tests passed (163.140s).
Ruff, compileall, schema-manifest checks, all three contract sync checks, local links
and `git diff --check` passed. No skipped release proof or blocked dependency remains.
Non-editable 0.9.0 and predecessor 0.8.3 wheels were installed in separate disposable
virtual environments, outside the checkout without `PYTHONPATH`. Exact Tickerd source
`ffe613c65ea3d6fc70a1dc3603c32068f06350df` produced its required 0.2.0 descriptor
`215f9aa6b54e6c0e6186796a55d78e1c5a270adc9b3ccefb433df5a3bb87b58b`.
The installed wheel verifies all 35 pinned local resources, fresh initialization,
populated migration, preserved policies/receipts, bounded `system.info`, unchanged web
registries, predecessor worker DOWN/not-ready/nonzero with one diagnostic and zero
processing, and old-runtime deep verification of the independent backup. `pip check`
passed. Candidate wheel SHA-256:
`3e9fc688c8d08d5300e5ee97d99b67815c705e578a42ce70de64614e694cb5de`.
Build/validation files under `/private/tmp/spine-rendering-wheel.wXcluz` are temporary
local artifacts, not a published release. No live ledger, service or real adapter was used.

**Next handoff:** Use this coherent release checkpoint to select an exact deployment
revision after a separately authorized push. Follow the guide's all-writer shutdown, verified backup, schema-19 migration,
protected pagination configuration and paired-code/backup rollback steps. Any staging
or real-send canary remains separately authorized.

## Rendering design and review history

### SPINE-050 — Review rendering integration successor machine contracts

**Status:** Done — bounded review and manual fixture correction complete (2026-10-05).
Corrected bytes locally verified and committed; not re-audited.
**Dependencies:** SPINE-049 ratification and source-only contract codification.
**Scope:** One reviewer-only Whetstone audit-change with the built-in consistency
profile and GPT-6.1 Sol. Review successor schema/spec agreement, version/decoder
boundaries, computed evidence, cursor/config semantics, fixture coverage and exclusion
from runtime/web activation. Existing dependencies are read-only comparison context.
**Package:** [Audit notes](../whetstone_runs/notification-rendering-integration-machine-contract-audit-001/audit-notes.md)
enumerate 103 source/context files plus the notes. Local prepared-inputs.json pins the
current uncommitted source bytes and HEAD; no commit is implied by staging.
**Acceptance:** Verify exact model/profile/inventory, review findings and boundary
verdict, and prove source hashes unchanged. Known RI runtime obligations remain pending.
**Evidence:** One consistency audit with GPT-6.1 Sol returned `needs_revision`:
0 blocker, 3 major, 2 minor; `boundary_preserved=false` because the successor
application/readback projection drops required existing selection/composition evidence.
Other findings: profile-list request/response caps disagree (500 versus 100),
schedule-create failure schemas disagree, schedule-update dry-run marker is too broad,
and overflow-vector candidate inputs are disconnected from its omission decision.
[Report](../whetstone_runs/notification-rendering-integration-machine-contract-audit-001/change_audit/change_audit_report.md)
and [feedback](../whetstone_runs/notification-rendering-integration-machine-contract-audit-001/change_audit/change_audit_feedback.json).
At audit completion all 103 source hashes and approved notes remained unchanged;
manifest inventory, model/profile and report-to-brief hash verified. The original
audit artifacts remain immutable evidence of the pre-patch package.
**Manual correction:** Accepted all five findings. Restored the 500-entry profile-list
response cap, required application scope-chain/revision-hash/overlay evidence (also
embedded in readback), reused the shared schedule-create failure schema, restricted
schedule-update dry_run to optional true, and derived overflow suffix/outcomes from
explicit normalized candidate selections before stripping private values/sources.
Added default-profile overlay/readback, permission-denied and limit-101 fixtures;
tests cover 100/101/500/501 page limits, missing evidence, all shared failure codes,
success dry-run markers, and overflow versus fitting suffixes/preserved omissions.
Section 11 states the preserved evidence and wire domains; no product scope change.
**Verification:** 183 contract tests and 1,139 subtests passed; Ruff, web-contract
sync --check, 154 local Markdown links and git diff --check passed. All 20 existing
schema dependency/comparison files in the audited package remain byte-identical.
Runtime source, schema activation and pending RI-01–RI-14 obligations are unchanged.
**Checkpoint:** `78fc71a` commits the ratified successor contracts, fixtures and five
manual corrections. Rechecked 183 tests/1,139 subtests, Ruff, web sync and diff hygiene.
**Recheck package:** [Audit-002 notes](../whetstone_runs/notification-rendering-integration-machine-contract-audit-002/audit-notes.md)
enumerate 62 files plus notes, built-in consistency context and generated copies for
GPT-6.1 Sol. Scope: closure of the five findings and directly introduced regressions;
selected fixture family and its schema dependencies, not a new full-package audit.
Local preparation metadata pins the committed inputs. The operator explicitly
approved the 62-file package, notes, built-in context and generated copies on 2026-10-05.
**Recheck outcome:** Audit-002 returned `pass_with_minor_clarification`, zero
blockers/majors, one minor, `boundary_preserved=true`. Prior audit-001 findings
were not reissued; the sole new finding is an inadmissible overlay fixture revision:
the suppressed and day-before templates have identical ordinary scheduling semantics,
contrary to the preserved duplicate-policy prohibition. Give the suppressed template
distinct timing, recompute its hashes/fixtures, and assert semantic uniqueness.
[Recheck report](../whetstone_runs/notification-rendering-integration-machine-contract-audit-002/change_audit/change_audit_report.md)
and [feedback](../whetstone_runs/notification-rendering-integration-machine-contract-audit-002/change_audit/change_audit_feedback.json).
Verified exact 62-file inventory, source/notes hashes unchanged, GPT-6.1 Sol/consistency,
and report-to-brief binding. No Editor or automatic correction/rerun.
**Minor correction:** The operator authorized the fixture-only fix. The suppressed
template now uses elapsed offset -172800 (48 hours), distinct from day_before's
-86400 (24 hours). Regenerated the selected revision, application/readback pins and
computed vectors. A focused regression strips rendering/derived fields, validates
ordinary profile semantics through the existing normalizer, checks distinct timings,
and proves deliberately duplicated timing fails even with different template keys.
**Verification:** 22 focused tests/149 subtests and 184 broader contract tests/1,139
subtests passed; exact fixture regeneration, Ruff, web-contract sync --check and
git diff --check passed. Source specs, schemas and runtime are unchanged. Prior audit
artifacts and existing tracking changes were preserved. The fixture correction and
audit closeout are committed in `da128c5`; no new audit or push was performed.
**Next:** SPINE-051–053 allocate implementation and remaining stateful proofs. No
further routine audit is scheduled for the fixture-only residual. Runtime work remains
separately authorized; no convergence or post-patch external-review claim.
**Boundary:** The operator approved the exact 103-file package for the completed
review and subsequently authorized targeted manual fixes and checkpoint. No runtime
implementation, SQL migration, Editor/convergence, push or deployment.

### SPINE-049 — Ratify rendering integration and codify successors

**Status:** Done — ratified and source-only successor contracts codified on 2026-10-04.
**Dependencies:** SPINE-048 clean bounded buildability recheck; logical rendering family.
**Scope:** Ratify the reviewed integration design; add source-only successor wire,
cursor/config schemas, registry and computed reference fixtures with contract tests.
Preserve all deployed contracts, historical decoders and pending runtime obligations.
**Acceptance:** Closed schema validation, independently recomputed hashes/cursor vectors,
negative fixtures, source-only packaging/activation guards, links and diff hygiene.
No runtime feature implementation, SQL migration, Whetstone run, commit or push.

**Outcome:** Integration v1.0 accepted after SPINE-048; logical and persistence owners
unchanged. Added 18 successor schemas, an exact source-only registry and fixture
manifest, 44 positive/negative wire examples, 34 computed canonical-hash vectors,
two signed cursor vectors, and an independently checked overflow example. V1
historical profile decoding and ordinary rendering remain explicit. Closed the direct
reminder edit wrapper, profile application/readback projection, cursor config domains,
standard failures and dry-run markers without changing any deployed schema or command.
All 14 RI stateful families remain pending, not counted as executed reference proofs.

**Verification:** 180 contract/regression tests and 1,123 subtests passed. Exact fixture
regeneration, independent canonical hashes/HMACs, negative wire cases, reference cursor
fences, historical decoding, nested attempt evidence and nonactivation checks pass.
Ruff, packaged-web synchronization, 226 local Markdown targets and diff hygiene pass.
Only test/reference machinery and the build-time exclusion list changed outside
specification/contract/tracking artifacts. Existing SPINE-048 closeout edits preserved.

**Next:** Bounded review of this successor machine-contract package, then separately
authorized authoring/worker/readback implementation with migration and concurrency
oracles. No product decision remains open in this codification; runtime activation,
web exposure and deployment remain unperformed and separately controlled.

### SPINE-048 — Rendering setup ordering recheck

**Status:** Done — reviewer-only recheck passed on 2026-10-04; zero findings,
boundary preserved. Bounded evidence only; not ratification or runtime qualification.
**Dependencies:** SPINE-047 correction committed at `59f3a1e`.
**Scope:** One reviewer-only buildability audit with GPT-6.1 Sol, focused on audit-002
R1-01: command-local materialization, operational exclusion, failure/resumption and
interleaving oracles. No new scheduler behavior or reopening unrelated closed findings.
**Package:** [Exact seven-file scope and notes](../whetstone_runs/notification-rendering-integration-contract-audit-003/audit-notes.md).
**Acceptance:** Inspect verdict and preservation, verify hashes/model/profile, record
closure or remaining findings. No source edits or runtime changes authorized.
**Evidence:** [Report](../whetstone_runs/notification-rendering-integration-contract-audit-003/change_audit/change_audit_report.json)
and [feedback](../whetstone_runs/notification-rendering-integration-contract-audit-003/change_audit/change_audit_feedback.json).
Verified exact seven-file inventory, GPT-6.1 Sol/buildability, source/notes hashes and
report/brief binding; all sources unchanged. Audit-002's delivery-ordering residual
has no remaining finding in this focused recheck. No Editor, commit or push.
**Next:** Operator ratification of the integration draft, then successor wire/cursor
schemas and computed fixtures before runtime implementation; no further audit started.

### SPINE-047 — Qualify staged rendering setup ordering

**Status:** Done — manual spec-only correction on 2026-10-04; focused recheck passed
under SPINE-048. Ratification remains separate.
**Dependencies:** SPINE-046 residual R1-01.
**Scope:** Command-local materialization semantics, explicit operational exclusion
for strict setup ordering, and scheduler-interleaving verification obligations.
No new hold state, scheduler behavior, ownership mechanism or runtime implementation.
**Acceptance:** Align draft/matrix/source-only tests; focused checks, links and diff hygiene.
**Result:** Draft v0.3 states that materialization=none is command-local, not a hold.
Strict ordering requires verified exclusion of concurrent/in-flight materialization
from before creation through presentation commit (through designated materialization
when controlling readiness explicitly). No automatic service control or grace extension;
failed setup requires an operator choice before exclusion is released. RI-03 now
requires stateful interleaving oracles with and without exclusion, explicitly pending.
**Verification:** 31 focused tests and 335 subtests, Ruff, package sync, 146 local link
targets and diff hygiene passed. Existing SPINE-046 audit evidence retained. No runtime
code, deployment operations, reviewer invocation, commit or push.

### SPINE-046 — Rendering integration focused recheck

**Status:** Done — reviewer-only recheck completed on 2026-10-04; `needs_revision`
(0 blockers, 1 major, 0 minors); design boundary preservation reported false.
**Dependencies:** SPINE-045 corrections committed at `053ec93`.
**Scope:** One reviewer-only Whetstone buildability recheck with GPT-6.1 Sol of
R1-01–R1-03 and their immediate consequences, including staged setup versus automatic
materialization. No source editing or new ownership/permission mechanism.
**Package:** [Exact 16-file scope and audit notes](../whetstone_runs/notification-rendering-integration-contract-audit-002/audit-notes.md).
**Acceptance:** Inspect findings and boundary verdict, verify manifest/source hashes,
and record closed/residual findings. No implementation, ratification,
Editor/convergence run, commit, push or deployment.
**Evidence:** [Report](../whetstone_runs/notification-rendering-integration-contract-audit-002/change_audit/change_audit_report.json)
and [findings](../whetstone_runs/notification-rendering-integration-contract-audit-002/change_audit/change_audit_feedback.json).
Exact 16-file scope, source/notes hashes, report brief hash and GPT-6.1 Sol/buildability
verified. Reviewer confirms the ownership path, revision guard and required-status
corrections; one directly introduced delivery-ordering claim remains unsound.
**Follow-up:** Section 3.3/matrix/RI-03/tests manually qualified under SPINE-047.
The audit verdict remains evidence about the pre-patch draft; SPINE-048 subsequently
passed its focused recheck of the residual correction.

### SPINE-045 — Rendering integration audit corrections

**Status:** Done — targeted manual draft correction on 2026-10-04; not re-audited.
**Dependencies:** SPINE-044 findings R1-01–R1-03.
**Scope:** Explicit staged trusted-local creation/adoption/presentation flow; reject
fresh v1 profile revision against a v2 current revision; required-status cursor rules.
Update the draft, source-only matrix and consistency tests; preserve runtime behavior.
**Acceptance:** Focused tests, authority/link consistency and diff hygiene. No runtime
implementation, schema activation, Whetstone invocation, commit or push.
**Result:** Draft v0.2 and its matrix define ordinary-only fresh local creation followed
by explicit adoption/presentation editing, with separately committed steps and no
inferred ownership. Fresh v1 profile revise rejects v2 current revisions (including
all-ordinary/no-op) after replay/reference/freshness checks; required list status is
bound verbatim into cursors. RI-02/03/11 carry the future behavioral proof obligations.
**Verification:** 30 focused tests and 335 subtests passed; Ruff, affected local links,
web-contract sync and diff hygiene passed. Tests prove source-only consistency, not
the unimplemented runtime behaviors. Ratification and bounded recheck remain pending.

### SPINE-044 — Rendering integration buildability audit

**Status:** Done — reviewer-only audit completed on 2026-10-04; `needs_revision`
(0 blockers, 2 majors, 1 minor); design boundary preservation reported false.
**Dependencies:** SPINE-043 draft checkpoint `2dc3f05`; prior machine-contract
findings are closed within SPINE-042's narrower review scope.
**Scope:** One reviewer-only Whetstone `audit-change`, built-in buildability profile,
`gpt-6.1-sol`. Assess storage/migration, authoring/version boundaries, policy-specific
work continuity, attempt evidence, permissions and bounded catalog cursors before
ratification. Distinguish missing semantics from explicitly pending wire codification.
**Package:** [Audit notes and exact 30-file scope](../whetstone_runs/notification-rendering-integration-contract-audit-001/audit-notes.md)
include the draft/matrix, owning specifications, relevant schema fragments, draft test
and three historical SQL files as read-only layout evidence. No source mutation authorized.
**Acceptance:** Inspect the report, severity/decision and preservation outcomes;
verify input hashes and requested model. No source edits, runtime/migration execution,
Editor/convergence workflow, commit, push or deployment.
**Evidence:** [Report](../whetstone_runs/notification-rendering-integration-contract-audit-001/change_audit/change_audit_report.json)
and [findings](../whetstone_runs/notification-rendering-integration-contract-audit-001/change_audit/change_audit_feedback.json).
Exact 30-file manifest, source hashes, notes hash and GPT-6.1 Sol/buildability verified.
**Follow-up:** R1-01–R1-03 manually addressed under SPINE-045; no recheck yet.
The original verdict remains evidence about the pre-patch draft. Ratification
remains pending. Boundary verdict describes draft gaps, not an audit scope violation.

### SPINE-043 — Rendering integration amendment

**Status:** Done — draft amendment and source-only integration matrix authored on
2026-10-04; not ratified or implemented. Subsequent audit and correction are tracked
under SPINE-044/045.
**Dependencies:** Accepted rendering logical design, SPINE-042 clean machine-contract
recheck and implemented schema-18 facet-location freeze.
**Scope:** Draft persistence/migration, versioned authoring and evidence integration,
policy-specific work continuity, permission/release mappings and bounded catalog
cursors; align delegated authorities and source-only machine tracking.
**Acceptance:** Concrete integration contracts and verification obligations, preserved
ordinary behavior and working-tree changes, explicit remaining decisions/gates,
local link/contract checks and diff hygiene. No runtime code, migration execution,
Whetstone run, commit, push or deployment.
**Result:** [Rendering integration draft](../specs/notification-rendering-integration.md)
defines the hybrid table/constraint/index layout, historical ordinary backfill,
versioned profile/schedule/direct-reminder and rendering envelopes, presentation-only
edit branch, exact policy ancestry, one final rendering per attempt, permission
mapping and signed bounded catalog cursors. The companion
`contracts/notification-rendering-integration.v1.json` maps all existing integration
gates and RI-01–RI-14 acceptance obligations. No stateful fixture is claimed executed.
Minimal authority/delegation/index/plan amendments retain the accepted logical owner
and current source-only status. Existing SPINE-042 working-tree evidence is preserved.
**Verification:** 27 focused tests and 333 subtests passed; new checks cover draft
status, gate coverage, version/table/obligation consistency and absence of runtime/
packaged activation. Ruff, source-only web-contract synchronization, 237 local Markdown
links across the changed documents (before this result entry) and diff hygiene passed.
**Open decisions:** None required for the retained first-slice scope. Protected
shared-location authority, broader cross-owner release, web family activation and
pack adoption remain separate scope choices, not implicitly authorized by this draft.
**Next:** Review/ratify the amendment; codify complete successor wire/cursor schemas
and computed fixtures, then bounded buildability review before runtime work. No
schema number or release version is reserved and no implementation gate is waived.

### SPINE-042 — Focused rendering list-limit recheck

**Status:** Done — approved focused recheck completed cleanly on 2026-10-04.
**Dependencies:** SPINE-040 minor finding and SPINE-041 correction, committed as
`18146e6` after 21 tests / 333 subtests passed.
**Scope:** One reviewer-only `audit-change`, consistency profile, `gpt-6.1-sol`.
Check strict canonical limit rejection in all four request/response properties,
JSON Schema regex portability, valid 1–100 strings and preserved echo/count semantics.
**Package:** [Audit notes and exact 13-file scope](../whetstone_runs/notification-rendering-definitions-machine-contract-audit-003/audit-notes.md).
**Acceptance:** Inspect the bounded finding-closure/verdict and preservation result;
verify unchanged input hashes and requested model. No source edits, Editor,
convergence claim, runtime implementation, commit or push as part of this review.
Broader closed findings are not reopened.
**Result:** [Report](../whetstone_runs/notification-rendering-definitions-machine-contract-audit-003/change_audit/change_audit_report.md)
and [feedback](../whetstone_runs/notification-rendering-definitions-machine-contract-audit-003/change_audit/change_audit_feedback.json):
`pass`, `boundary_preserved=true`; zero blockers, majors, minors or nits. The remaining
list-limit clarification is closed for this bounded contract scope. Requested
`gpt-6.1-sol` confirmed in manifest and feedback; built-in consistency profile.
All 13 source hashes match the staged baseline and audit manifest; approved notes
match the manifest. No source edits, Editor, runtime changes, commit or push ran.
This is bounded consistency evidence, not convergence or rendering implementation
readiness; remaining integration contracts are not waived.

### SPINE-041 — Reject noncanonical rendering list limits

**Status:** Done — operator-authorized targeted patch verified on 2026-10-04.
**Scope:** Tighten the four rendering definition/disclosure list request/response
limit patterns and add request/response newline-rejection tests. Preserve canonical
1–100 values, required response echoes and the separate record-count oracle.
**Dependencies:** SPINE-040's single minor finding.
No runtime activation, migration, audit rerun, commit or push.
**Result:** Replaced the four `$` terminators with strict end-of-input assertions.
Both request and response validators reject LF, CRLF and other whitespace/suffixes;
all canonical decimal strings 1–100 remain accepted. Echo and record-count rules
are unchanged. The new regression test reproduced the trailing-LF failure before
the schema correction. Focused rendering/notification/packaging checks passed:
**21 tests, 333 subtests**; Ruff, web-contract synchronization and diff hygiene passed.
Source-only status and existing backlog changes are preserved. This is a locally
verified manual correction, not a new Whetstone verdict.

### SPINE-040 — Focused rendering machine-contract recheck

**Status:** Done — approved reviewer-only recheck completed on 2026-10-04;
one minor clarification remains for a separately authorized manual patch.
**Dependencies:** SPINE-036 findings, SPINE-037 manual patch, and SPINE-039's clean
location amendment review; checkpoint `866081c` includes the schema-18 prerequisite.
**Scope:** One reviewer-only `audit-change`, built-in consistency profile,
`gpt-6.1-sol`. Recheck dry-run response encoding, accepted list-limit echo and
facet-location source immutability, plus source-only activation preservation.
**Package:** [Exact 35-file inventory and audit notes](../whetstone_runs/notification-rendering-definitions-machine-contract-audit-002/audit-notes.md).
Prior findings and the clean location-spec report are context, not a replacement
for this machine-contract recheck. Storage implementation certification is excluded.
**Acceptance:** Classify each prior finding, inspect the bounded report/severities
and boundary result, verify unchanged inputs and report any remaining decisions.
No Editor, source patch, runtime change, convergence claim, commit or push.

**Result:** [Report](../whetstone_runs/notification-rendering-definitions-machine-contract-audit-002/change_audit/change_audit_report.md)
and [feedback](../whetstone_runs/notification-rendering-definitions-machine-contract-audit-002/change_audit/change_audit_feedback.json):
`pass_with_minor_clarification`, `boundary_preserved=true`; zero blockers/majors,
one minor, zero nits. Requested `gpt-6.1-sol` confirmed in manifest and feedback.
Prior dry-run and facet-location findings are closed at the contract level. The
list-limit finding is partially closed: required echoes and record-count semantics
are correct, but all four request/response limit regexes accept a trailing LF.
Local read-only JSON Schema probes reproduced acceptance of `"20\n"` in all four
properties. Recommended patch: strict end-of-input matching and LF/CRLF negative
cases; no product decision needed. No source patch was performed.
All 35 input hashes match the prepared baseline and run manifest; approved notes
match the run manifest. This closes the bounded review, not rendering integration
contracts or runtime implementation. No Editor, commit, push or deployment ran.

### SPINE-039 — Bounded facet-location freeze specification audit

**Status:** Done — approved reviewer-only audit completed on 2026-10-04.
**Scope:** One reviewer-only Whetstone `audit-change`, built-in consistency profile,
`gpt-6.1-sol`. Review the storage/ontology freeze amendment, historical cutover,
concurrency, migration/rollback and preservation of existing facet/rendering behavior.
**Package:** [Audit notes](../whetstone_runs/facet-location-freeze-contract-audit-001/audit-notes.md)
name seven specifications plus the notes and generated copies. No runtime source or
tests are sent; this is not implementation certification, an Editor workflow or a
convergence run. Existing uncommitted implementation and contract work stay intact.
**Acceptance:** Inspect the report, classify findings/decisions, verify unchanged input
hashes and report the bounded verdict and preservation status. No automatic patches,
runtime changes, commit, push or deployment.
**Result:** [Report](../whetstone_runs/facet-location-freeze-contract-audit-001/change_audit/change_audit_report.md)
and [feedback](../whetstone_runs/facet-location-freeze-contract-audit-001/change_audit/change_audit_feedback.json):
`pass`, `boundary_preserved=true`; zero blockers, majors, minors or nits. Reviewer
`gpt-6.1-sol` confirmed in manifest and feedback; built-in consistency profile.
No in-scope findings or product decisions were returned. All seven source hashes and
the approved notes hash match the prepared baseline and final audit manifest; source
bytes stayed unchanged. This is bounded specification evidence, not convergence,
runtime certification or deployment approval. Existing uncommitted implementation
and rendering contracts remain intact; no Editor, patch, commit or push ran.

### SPINE-038 — Enforce facet-referenced location immutability

**Status:** Done — implemented and locally verified; checkpointed with runtime 0.8.3,
not deployed. The operator requested this checkpoint on 2026-10-04 after the clean
SPINE-039 specification audit; rendering contracts remain source-only.
**Scope:** Schema-18 forward trigger migration, exact schema-object manifests,
fresh initialization, historical/non-queryable reference protection, migration
rollback and concurrency tests. Preserve existing data and rendering contract work.
No deployment, commit, push or activation of facet-aware rendering.
**Result:** Runtime 0.8.3/schema 18. Migration 0018 changes only the existing location
canonical-field trigger plus schema activation; all historical SQL migrations are
unchanged. The schema-17 manifest is retained, the current manifest changes exactly
one object fingerprint, and the writer inventory now pins schema 18. Schema-17
activation verification is explicitly versioned so older migration chains still work.
The existing reference index serves both historical and non-queryable facet protection.
Metadata updates remain permitted; corrections require new location/item versions.
No location/catalog tables, public command contracts, work rows or attempt bodies change.
**Verification:** FS-14 has six executable tests / eleven subtests for all canonical
fields, metadata, historical removal/correction, failed attachment rollback, populated
cutover/backup restore, interrupted DDL/activation, schema drift, indexed lookup and both
two-connection writer orders. Full pytest: **776 passed, 1104 subtests passed** with
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src .venv/bin/python -m pytest -o addopts='' -q`.
Ruff, strict mypy (43 source files), compileall, source-only contract synchronization,
212 local links across eleven documents and diff hygiene passed.
Installed non-editable wheel smoke outside the checkout passed fresh schema-18
initialization, real schema-17-to-18 migration, deep verification, packaged migration/
manifest presence and exclusion of the source-only rendering family. Wheel SHA-256:
`43b81445d157b1331ea955a7f08df8c5175fd5204831af92ad8b786219259f74`.
**Environment notes:** Initial worker verification using `../tickerd/src` correctly
failed closed because that checkout is now 0.3.0/capability v2. Final verification uses
the already installed compatible Tickerd 0.2.0/capability v1, with no compatibility
relaxation. The local venv lacked setuptools for a non-isolated wheel build; ordinary
isolated build-dependency provisioning succeeded without changing runtime dependencies.
**Handoff:** Preserve the existing uncommitted rendering contracts. Deployment requires
all writers stopped, a consistent verified backup, migration, then the new runtime.
Rollback restores the pre-migration backup with matching code; preserve any newer data
before restoration. No live ledger or service was touched; no audit rerun, commit or push.

### SPINE-037 — Align rendering contracts and facet-location immutability

**Status:** Done — operator-authorized targeted manual contract patch; not re-audited.
**Dependencies:** SPINE-036 findings and the implemented facet reference storage.
**Scope:** Shared dry-run response convention, accepted list-limit echo, and canonical
location freeze for all persisted facet references, including historical/non-queryable
fields. Check existing storage rules before extending them; preserve source-only
activation fences. No runtime implementation, migration, audit rerun, commit or push.
**Acceptance:** Consistent normative owners, matching schemas/fixtures and negative
tests; explicit future runtime proof for the additional location freeze.
**Result:** All success/failure response schemas accept only an optional true dry-run
marker, including reads; normal/replay/no-op fixtures omit it. Both list responses
require the accepted decimal-string limit. Added five preview fixtures (28 total),
all-command marker/limit tests and the separate record-count semantic oracle.
Storage inspection confirmed the existing immutable historical reference rows/FKs
protect deletion, while `locations_referenced_canonical_fields_update` checks only
`item_locations`. The ontology and facet-storage Section 7.1 now specify a freeze for
all persisted facet references, using the existing location-reference index. The
required forward migration/manifest update and FS-14 race/history/cutover proof remain
unimplemented; the stateful fixture is expressly not runtime evidence. No historical
label recovery, synthetic location association or new location lifecycle is implied.
**Verification:** Focused rendering contracts: 12 tests / 115 subtests passed. Two
non-overlapping regression selections covering rendering/notification/facet contracts,
facet storage/migration, supporting sets, declarations and packaging passed 101 tests
and 456 subtests in total. Ruff, source-only package synchronization, 158 local links
across seven affected documents and `git diff --check` passed. Runtime `src/` and the
index remain unchanged; prior working-tree edits and original audit artifacts preserved.
**Next:** A focused reviewer recheck would need an updated scope including the
facet-storage amendment; the previous audit verdict is not superseded by local tests.

### SPINE-036 — Bounded rendering-definition machine-contract review

**Status:** Done — operator-approved reviewer-only audit completed with `gpt-6.1-sol`.
Verdict `needs_revision`, `boundary_preserved=false`: zero blockers, two majors,
one minor and zero nits. This completes the review, not the findings or feature.
**Dependencies:** SPINE-035 initial codification in the current uncommitted worktree.
**Scope:** One reviewer-only `audit-change`, built-in consistency profile,
`gpt-6.1-sol` (operator-selected upgrade), app CLI 0.160.0. Review nine reserved commands, six schemas,
selection/evidence fragments, identities and receipt semantics, disclosure isolation,
23 fixtures/reference oracles and source-only packaging fences. Preserve the ratified
design and distinguish known remaining integration gates from new contradictions.
**Evidence:** [Audit notes and exact 43-file scope](../whetstone_runs/notification-rendering-definitions-machine-contract-audit-001/audit-notes.md).
Source byte/hash inventory is local-only in the same run root; verify unchanged inputs
before launch. Review is against working-tree bytes, not the earlier HEAD checkpoint.
**Acceptance:** Inspect one completed report, classify findings and product decisions,
verify unchanged source bytes and report boundary preservation. No Editor, convergence
claim, source edits, runtime, commit or push. Approval of prior design audits does not
authorize sending this newly codified family.
**Result:** [Audit report](../whetstone_runs/notification-rendering-definitions-machine-contract-audit-001/change_audit/change_audit_report.md)
and [structured feedback](../whetstone_runs/notification-rendering-definitions-machine-contract-audit-001/change_audit/change_audit_feedback.json).
Major findings: response shapes require/allow `dry_run=false` and cannot represent
dry-run read successes; facet-only location references assume immutability beyond the
ontology's stated `item_locations` freeze predicate. Minor: both list-response shapes
omit the accepted-limit echo. The reviewer confirms source-only packaging/activation
and the distinction between reference tests and unexecuted stateful obligations remain
preserved; the overall boundary verdict is false because of the identified contract
contradictions, not an observed runtime change.
**Verification:** The report and feedback both name the requested model. All 43 input
hashes match the prepared baseline and Whetstone manifest; the approved notes hash
also matches. No source specification, schema, fixture, test or build input changed
during review. No Editor or implementation ran.
**Follow-up:** Operator authorized SPINE-037 to patch the findings and inspect existing
facet storage. The selected amendment extends the location freeze to persisted facet
references; it introduces no location catalog or revision model. The audit verdict
above remains historical evidence, not a claim that the patch has been re-audited.

### SPINE-035 — Ratify rendering definitions and codify initial machine contracts

**Status:** Done — logical design ratified v1.0 and initial source-only machine
contracts/fixtures codified on 2026-10-03 following the clean SPINE-034 focused recheck.
**Scope:** Ratify the reviewed logical design; define source-only catalog/disclosure
command schemas, selection/evidence shapes, version registry and conformance fixtures.
Preserve existing authoring schemas, runtime declarations, ordinary rendering and work
identity. Physical storage, migration and final authoring/worker integration remain
explicit implementation gates, not silently invented in a schema-only step.
**Acceptance:** Closed schema fixtures and computed reference vectors pass; negative
fixtures cover disclosure isolation and preservation boundaries; existing contract and
documentation checks remain green. No runtime code, database migration, audit, commit
or push is included in this task.
**Delivered:** [Logical contract, Section 13](../specs/notification-rendering-definitions.md#13-initial-machine-contract-family),
[reserved registry](../contracts/notification-rendering-definition-contract-registry.v1.json),
six closed schemas, and [23 fixture files](../contracts/notification-rendering-definition-fixture-manifest.json).
Nine reserved catalog/disclosure commands do not enter the implemented registry.
Selection/evidence fragments are explicitly not fields accepted by current envelopes.
Reference coverage includes 16 rendering cases, 14 disclosure cases and nine canonical
preimage/digest vectors. Twelve stateful acceptance scenarios remain unexecuted runtime
obligations, not claimed implementation evidence.
The existing shared command-context dry-run and replay rules are preserved. A narrow
build-script exclusion prevents these six future schemas from entering the current web
wheel; packaging regressions cover accidental activation. The older notification family
test excludes this separate family without changing its expected existing schema set.
**Verification:** Contract/documentation regression suite passed 167 tests and 807
subtests; new negative cases cover revoked detail evidence, closed shapes, field limits,
wrong versions, invalid dates and omission privacy. Ruff, offline web-contract parity,
local Markdown links and diff hygiene pass. Existing `src/`, current contract schemas,
runtime version and ledger schema are unchanged. The pre-existing SPINE-034 completion
record in this working tree is preserved.
**Next gate:** Review the newly codified machine contracts, then close the explicitly
listed physical-storage/migration, enclosing authoring/evidence, policy-specific work
continuity, permission-resolver and authenticated-cursor integration contracts before
runtime work. No new product decision is required by this codification; no approval of
future web exposure or pack installation is inferred.

### SPINE-032 — Draft opt-in facet-aware notification rendering definitions

**Status:** Done — specification drafted and manually corrected after its first
bounded audit on 2026-10-03; not ratified, codified or implemented at that checkpoint. This completion
covers the requested design pass only, not feature delivery. The focused recheck is
now clean under SPINE-034; broader implementation contracts remain open.
**Evidence:** [Rendering definitions](../specs/notification-rendering-definitions.md)
owns proposed catalog/policy selection, scalar detail composition, exact schema
matching, attempt-time freshness, immutable evidence, fallback and pack boundaries.
Targeted delegation updates preserve current renderer/profile/facet contracts.
**Verification:** Seven agent-documentation tests, three current rendering-fixture
tests and two implemented-contract declaration tests pass. All 23 new/added local
Markdown link targets resolve; diff hygiene passes. These verify the draft's
integration/preservation, not executable behavior of the proposed extension.
**Operator directions incorporated:** Reusable scoped disclosure recorded per policy;
scalar detail plus existing location-reference labels; retirement blocks fresh use
without suppressing pinned existing reminders. Draft v0.1.2 records these directions;
exact authorization matching, location scope, permission and lifecycle mechanisms
remain reviewable design proposals, not a ratified machine contract.
**Follow-up:** SPINE-034 completed the focused recheck without findings; SPINE-035
subsequently records ratification and initial machine contracts/fixtures. Its remaining
integration gates precede implementation.
No runtime, schema, pack, web exposure or deployed-agent changes are authorized by
this entry. Deferred resilience initiatives are not reopened.

### SPINE-033 — Bounded audit of rendering definitions and scoped disclosure

**Status:** Done — bounded review completed 2026-10-03 with `needs_revision`:
zero blockers, one major, two minors; `boundary_preserved=false`. This closes the
review task, not the findings or the feature's implementation gates. No convergence claim.
**Dependencies:** SPINE-032 amended draft and operator-approved product directions.
**Scope:** Definition/profile/policy boundary, reusable destination-scoped disclosure,
single-hop existing location labels, retirement versus revocation, attempt freshness,
failure separation and preservation of current reminder behavior. Review the draft's
technical choices; do not assume the product discussion ratified them.
**Evidence:** [Audit notes and exact proposed send scope](../whetstone_runs/notification-rendering-definitions-contract-audit-001/audit-notes.md).
Local preparation verifies ten unique source paths, exact invocation/allowlist parity,
resolved added links and diff hygiene. The Whetstone CLI help was inspected; no live
reviewer was invoked during staging. The authorized live audit subsequently completed.
The shell-path Codex CLI 0.142.0 was rejected before semantic review because the selected
model requires a newer client. The failed output is preserved; the same approved bytes
and model were reviewed using already-installed app CLI 0.160.0 in an isolated recovery
root. No CLI upgrade or model substitution occurred.
**Result:** [Completed report](../whetstone_runs/notification-rendering-definitions-contract-audit-001/retry-cli-0160/change_audit/change_audit_report.md)
and [structured findings](../whetstone_runs/notification-rendering-definitions-contract-audit-001/retry-cli-0160/change_audit/change_audit_feedback.json).
The major is ambiguous authorization classification for custom additions inside a
profile-backed application. Minors concern unnecessary reapproval after timing-only
profile revisions and a pre-existing architecture reference to v1 instead of the
implemented v2 schedule contracts.
**Manual correction:** Authorized 2026-10-03; draft v0.1.2 now classifies templates
and replacements as profile-scoped, custom additions/direct reminders as direct-policy
scoped, and suppressed entries as producing no policy. Approval binds to the stable
profile root and disclosure facts, not its behavioral revision; exact profile revision
remains provenance. New verification oracles cover origin isolation and timing-only
approval reuse. Architecture v0.2.5 corrects the implemented v2 baseline without
changing current contracts. Local verification: 12 documentation/rendering-fixture/
implemented-declaration tests pass, all 23 added local links resolve and diff hygiene
passes. This patch step did not run a reviewer or change runtime; the subsequent
checkpoint is `48be7d4` and its reviewer recheck is recorded under SPINE-034.
At review completion, all ten specification hashes and the approved notes hash matched
the completed manifest; no source specification changed during that review. The manual
patch deliberately follows it and does not rewrite the preserved audit evidence.
**Acceptance:** One bounded reviewer-only report inspected, findings classified and
remaining decision/implementation gates stated; manual source changes only with
operator authorization. No Editor, Phase 1/2, machine contracts or runtime work.

### SPINE-034 — Focused rendering-definition manual-patch recheck

**Status:** Done — exact send scope approved and focused consistency recheck completed
2026-10-03 against checkpoint `48be7d4` using `gpt-5.6-sol` and app CLI 0.160.0.
Verdict `pass`, `boundary_preserved=true`; zero blockers, majors, minors or nits.
**Dependencies:** SPINE-033 completed feedback and the committed v0.1.2 manual fixes.
**Scope:** Custom-addition versus profile-derived disclosure scope, timing-only profile
revision approval reuse, and the corrected implemented v2 schedule baseline. No runtime
or broader specification rewrite. Four specifications plus prior feedback and the notes
form the exact proposed send scope.
**Evidence:** [Recheck notes](../whetstone_runs/notification-rendering-definitions-contract-audit-002/audit-notes.md).
**Result:** [Recheck report](../whetstone_runs/notification-rendering-definitions-contract-audit-002/change_audit/change_audit_report.md)
and [structured feedback](../whetstone_runs/notification-rendering-definitions-contract-audit-002/change_audit/change_audit_feedback.json).
The reviewer returned an empty feedback array on the explicitly scoped three-finding
closure/regression recheck. The five input hashes and approved notes hash match the
manifest; all four source specs remain byte-identical to the checkpoint. No source
mutation, Editor, implementation, further commit or push occurred during this review.
This is bounded consistency evidence, not convergence or implementation readiness.
Existing audit artifacts
remain local/ignored under the repository convention; the checkpoint contains the
specification and documentation changes, not generated reviewer payloads.
**Acceptance:** Inspect one completed report, account for closure of all three findings,
verify unchanged source hashes, and record residuals without claiming convergence or
implementation readiness. Any source patch requires separate operator direction.

## Recently completed backend work

### SPINE-031 — Accept notification-profile readback through CLI include flags

**Status:** Done — local implementation and verification, 2026-09-30; deployment pending.
Runtime 0.8.2 repairs `schedule.show --include notification_profile` preflight, help,
and validation text to match the existing handler and `spine.schedule-show.v1`
response contract. Schema 17 and public contract versions are unchanged.
**Evidence:** [CLI regression tests](../tests/test_schedule_show_command.py) reproduced
the rejection before the fix and now cover every contract include, the reported mixed
invocation, JSON-input response parity, help/error text, and unknown/empty/duplicate
rejection before opening the ledger. Focused tests: 10 tests + 17 subtests pass.
Full CI test command: 757 unittest tests pass. CI Ruff and strict mypy checks,
Ruff on changed tests, packaged web-contract parity, and diff hygiene pass.
No deployment or production data changes were performed.

### SPINE-030 — Restore policy-specific notification continuity

**Status:** Done — local implementation and verification, 2026-09-27; deployment pending.
Preserved schema-15 policies can share an intent while retaining distinct policy IDs.
The facet implementation incorrectly required intent uniqueness during reconciliation,
attempt-start validation, and facet continuity. Runtime 0.8.1 now resolves exact policy
ancestry across repeated copy-forwards and keys target snapshots by resolved policy;
the owning specifications and packaged integration contract/pins are aligned. Schema 17
is unchanged. The synthetic schema-15 fixture reproduces the failure before the patch
and verifies preservation through migration, reconciliation, facet edits, and fake sends.
**Evidence:** 755 tests + 961 subtests pass; installed-wheel focused run passes 84 tests
+ 182 subtests (one repository-only generator test deselected and verified separately).
Ruff, strict mypy, compileall, contract parity, and diff hygiene pass. See the
[hotfix report](NOTIFICATION_POLICY_LINEAGE_HOTFIX.md) for environment, artifact hashes,
and the remaining disposable-staging-backup deployment gate. No staging mutation,
deployment, commit, or push was performed.

### SPINE-015 — Read authorized activities independently of unavailable linked resources

**Completion checkpoint:** Spine 0.6.0 HTTP/package/capability integration is committed
and pushed at `ad1db8e1a4c7aa9a525612324d08824802a86351`. That exact commit passed
operator-reported clean-room backend validation. Kinflow has since added and exercised
the opt-in v2 client and calendar integration against staging. Manual usability
acceptance and promotion of that preview to the default connected view remain separate
Kinflow work and do not keep this backend item open.

**Status:** Done — backend delivery closed 2026-09-24. Initiative selected on
2026-09-15; specification and
machine-contract phases complete. Both focused rechecks passed without findings;
the manual machine-contract fixes and preceding checkpoints are pushed through
`4d16670`. Runtime delivery planning completed on 2026-09-18; the operator then
authorized the first implementation slice. Shared read-contract validation,
normalization, bounded read-only context, authorized selection and core/time
assembly are implemented and locally tested. The subsequent internal slice adds all
eleven detail-section projections, four agenda summaries, canonical occurrence and
resolved/unplaced agenda assembly, plus an index-only schema-15 migration. The
internal release-fence and authorized source-hashing slice is committed at
`629c7a4`; cursor/identity encoding and pagination at `141d995`. The subsequent
HTTP/package slice completes all four v2 routes, packaged admission and capability
advertisement in runtime 0.6.0. It is committed, pushed and clean-room validated as
recorded below. Schema 15 and v1 behavior remain unchanged. The backend defect and
delivery scope are closed. Any defect found during later Kinflow manual acceptance may
create a new bounded backend item; it does not leave SPINE-015 provisionally open.
**Dependencies:** Existing trusted web permissions, canonical recurrence/agenda and
temporal-binding engines, and the accepted read/machine contracts. No further broad
specification pass is scheduled. Query/index migration assessment and behavioral
verification are implementation tasks, not already satisfied by static fixtures.
This concrete item is independent of the withdrawn SPINE-001–003 review tasks and
the deferred resilience initiatives.

**Observed failure (operator report, not reproduced against staging):** A recurring
Science class has web ownership under `stage-whatsapp-group`. “Drive Callan to Science
class” follows one occurrence through an active `follow_source` binding, has Caleb
assigned, and has no web-access ownership. `schedule.show` of the authorized class
returns `resource_unavailable` because `bound_items` traverses the linked task.
Kinflow isolates the failed detail read and shows an explicitly incomplete calendar,
but the generic denial cannot safely identify the cause. Local code inspection
confirms this traversal also applies to `item.occurrences` and scoped agenda reads.

**Outcome:** Authorized event facts and canonical occurrences remain readable
independently of inaccessible followers. Related reads remain separately authorized;
public structured availability distinguishes usable activity facts from optional
context without revealing hidden resources or guessing temporal facts.

**Runtime delivery scope:** One cohesive backend slice implementing the complete
independent-read registry: v2 schedule detail, occurrences, agenda and capability
discovery. Shared authorized projection, own-time freshness, bounded queries,
source/release fences, cursor codec, packaged contract admission, runtime tests and
operator/consumer documentation ship together. See the
[delivery sequence](IMPLEMENTATION_PLAN.md#planned-fat-slice-independent-authorized-activity-reads-spine-015).
Deployment and Kinflow adoption follow separately with explicit evidence and approval;
this planning change performs neither.

**Non-goals:** Repairing ownership, granting access from assignment, weakening
cross-resource writes, changing v1/CLI semantics, v2 writes, client recurrence
calculation, family-facing copy in Spine, new authentication, facets, advisory
execution or reopening deferred resilience work. Atomic provisioning of intended
ownership at task creation is a separate companion requirement; this item must
also handle legitimate access differences after correct creation.

**Acceptance:** The accepted IR-01–IR-16 matrix in the supporting spec covers:
authorized events with unowned or inaccessible followers; normally visible authorized
relations; disclosure-safe empty/incomplete context; generic direct denial; unavailable
task time without a fabricated deadline; epoch/version/pagination races; unchanged
cross-resource write protection; and Kinflow rendering from public canonical facts.
The machine-contract review and IR-01–IR-15 backend behavioral gates are complete,
including exact packaged pins and registry, query/index migration assessment,
unchanged v1/CLI and write regression tests, and no durable read effects. IR-16 and
the consumer side of IR-15 require separate Kinflow integration evidence.
Documentation alone does not close the feature.

**Delivery checkpoints (in order):**

1. Shared bounded authorized selection, projection and own-time resolution — internal
   implementation complete.
2. All detail sections and resolved/unplaced agenda assembly — internal implementation
   complete.
3. Authorization/source fences, authorized source hashes, v2 cursor codec/identity
   encoding and actual first/next-page pagination — internal implementation complete,
   including retained private-proof revalidation.
4. Complete HTTP/packaging/capability integration and behavioral regression suite —
   implemented and locally verified in 0.6.0.
5. Host-neutral operator documentation and precise Kinflow release handoff — updated
   for 0.6.0, with consumer acceptance explicitly pending.
6. Kinflow adopted the contracts and exercised an opt-in v2 calendar against staging.
   Manual usability acceptance, remaining migration cases and default-view promotion
   are separately tracked consumer work. Backend completion does not claim consumer
   migration completion.

**Internal release-fence/source-hash checkpoint (2026-09-19):** Added
`web/read_release.py`, `read_authorization.py`, and `read_proof.py`. The internal
`read_authorized` path assembles in one read-only transaction, closes it, and opens
a fresh read-only transaction for mandatory identity/authorization/source checks.
A single outer clock/SQL/byte budget spans both; optional evidence and its rechecks
retain the optional SQL reserve. Unavailable sections discard their partial proof
and authorization fragments. Revalidation failure never silently downgrades an
already assembled result. These are unpaged internal objects, not HTTP responses.

Private checks include selected account/selection, account and account-subject
binding revisions, operator/subject state, ledger/realm/recovery/access epochs,
owner/catalog/route permissions, checked grants, active memberships, previously
denied necessary sources, and discovered candidate membership. Prospective grant
activation/expiry and membership activation bound validity without requiring an
epoch write; the deadline is also checked after fresh proof work. Subjects have no
numeric revision column: this slice fences the full canonical selected-subject row,
without inventing or exposing a cursor `subject_revision`. Its numeric wire mapping
must be implemented explicitly with cursor integration.

Public source digests use the exact `spine.trusted-web-read-snapshot.v1` preimage,
with unique `(kind,id)`-sorted records hashing closed authorized candidate cores,
canonical recurrence sets, required authorized temporal source cores/binding
revisions, and only requested projected section rows. Agenda summaries hash their
underlying authorized rows, not only counts; off-range candidates remain covered.
Unsupported/protected canonical proof references make time unavailable and never
enter the public digest as a substitute for authorization. Independent hidden
follower mutations leave the event proof unchanged. Canonical occurrence identities
and all v1/write/replay/worker/delivery behavior are reused unchanged.

Fresh direct source changes return `version_changed`; agenda or retained private
proof changes return `access_changed`. Root admission still precedes version guards;
invalid selected identity retains `identity_unavailable`. The internal retained-proof
path preserves the original authorization evaluation time and deadline. It is not a
wire cursor implementation and rejects cursor transport fields.

**Query/index evidence:** Actual `EXPLAIN QUERY PLAN` inspection on SQLite **3.53.2**
shows `SEARCH g USING INDEX access_grants_subject` for grantee/status/resource-kind
candidate transition scans, and `SEARCH g USING INDEX access_grants_group` with the
additional resource-ID equality for dependency probes. Correlated owner and operation
checks use `sqlite_autoindex_item_access_owners_1` and covering
`sqlite_autoindex_access_grant_operations_1`. Membership transition checks use
`subject_memberships_subject_status_idx`, with primary/covering group and adoption
lookups. The focused tests assert both grantee paths and the membership path. These
added paths need no index or schema migration; schema 15 remains unchanged.

**Verification:** Python **3.14.6**, pytest **9.1.1**, Ruff **0.16.2**. Test commands
used `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:../tickerd/src` and the existing local
Tickerd checkout; no dependency installation or Tickerd qualification was performed.

```sh
.venv/bin/python -m pytest -o addopts='' -q tests/test_independent_activity_read_release.py tests/test_independent_activity_read_foundation.py tests/test_independent_activity_read_assembly.py tests/test_independent_activity_read_contracts.py tests/test_web_contract_sync.py --tb=short
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m pytest -o addopts='' -q
```

Results: focused **95 tests and 160 subtests passed in 13.33s**; full unittest
**590 tests in 34.325s, OK**; full pytest **590 passed, 572 subtests passed in
34.77s**, with no skips. The 31 new release tests cover real-ledger identity/source
races, selected-occurrence proof hashes, timed grants/memberships, protected proof
references, requested section evidence, first-read agenda/off-range candidates,
retained-proof checks, optional-budget isolation, no durable read effects, and
indexed query plans. Hooks and clocks are deterministic; no timing sleeps are used.

All four strict commands passed **37 source files** with incremental caching disabled
(configured target Python 3.12):

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/spine-mypy-1.20.2-validation-20260918 .venv/bin/python -m mypy --strict --no-incremental --python-executable /opt/homebrew/bin/python3 --cache-dir /tmp/spine-read-release-120-source src/spine/core src/spine/ledger
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/spine-mypy-1.20.2-validation-20260918 .venv/bin/python -m mypy --strict --no-incremental --cache-dir /tmp/spine-read-release-120-editable src/spine/core src/spine/ledger
PYTHONDONTWRITEBYTECODE=1 .venv/bin/mypy --strict --no-incremental --python-executable /opt/homebrew/bin/python3 --cache-dir /tmp/spine-read-release-230-source src/spine/core src/spine/ledger
PYTHONDONTWRITEBYTECODE=1 .venv/bin/mypy --strict --no-incremental --cache-dir /tmp/spine-read-release-230-editable src/spine/core src/spine/ledger
```

The first pair uses mypy **1.20.2**, the second **2.3.0**; `--python-executable`
selects discovery without an installed Spine distribution. `.venv/bin/ruff check .`,
`git diff --check`, and
`PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/sync_web_contracts.py --check`
passed. `PYTHONPYCACHEPREFIX=/tmp/spine-read-release-compile-cache .venv/bin/python -m compileall -q src tests examples`
passed with bytecode outside the repository.

**Environment limitation:** An additional offline wheel smoke attempt used
`.venv/bin/python -m pip wheel --no-deps --no-build-isolation --no-index <temporary-source> --wheel-dir <temporary-dist>`
on a temporary copy. It exited **2**, `BackendUnavailable: Cannot import
'setuptools.build_meta'`: the local environment lacks the build backend. No wheel was
produced and the subsequent installed-wheel checks did not run. This is not a claim
of fresh cloud/package acceptance for this slice; the synchronization gate remains
passing with deferred v2 assets excluded.

**Next implementation at that checkpoint:** v2 cursor codec/computed vectors, identity encoding,
fixed-expiry transport continuation, and section/combined-stream pagination using
these fences. Then complete HTTP/package/capability activation and its behavioral
gates, followed by separate Kinflow acceptance and deployment authorization. No v2
route, packaged capability or runtime declaration was activated. The operator
subsequently authorized a local commit of this slice; no push, staging migration,
deployment, or real-ledger access is included in that authorization.

**Internal cursor/pagination checkpoint (2026-09-19):** Implemented from clean
`629c7a450e4f63d11edd1953b777cf51eb8f776f`. Added `web/read_cursor.py` and
`web/read_pages.py`, with trusted paging callbacks inside the existing shared
release path. Page projection, signing, schema validation and response-size checks
precede the fresh release fence and share its original request deadline and SQL
budget. Invalid selected identity is admitted before cursor decoding. Every page
reassembles authorized data and rechecks retained private authority/source proof;
there is no public route or cached-response shortcut.

The independent HMAC-SHA256 codec computes the exact published wire vector. It
rejects wrong versions/signatures, padding, noncanonical base64url/JSON, duplicate
keys, unknown fields, invalid calendars, oversized tokens, wrong stream/root/query,
and changed identity. MAC verification precedes JSON parsing. All child pages retain
original issuance, expiry, authorization evaluation time and transition deadline.
Expiry is checked again after fresh proof work, including at the exact boundary.

`subject_revision` now has a pinned, tested positive-decimal content-fingerprint
encoding for the selected subject's six canonical fields. It is an equality token,
not a chronological counter. Private fences still compare the full subject row.
The account-subject binding maps directly from persisted `binding_revision` and
remains distinct from canonical temporal-binding revisions. The cursor artifact,
computed vectors, schema pins, contract companion and consumer handoff document
these rules; no v1 pin or runtime capability declaration changed.

Private proofs remain only in service-local memory, bounded to at most **128
families / 8 MiB serialized proof bytes** (configurable downward). They expire at
the original deadline; continuation never renews retention. Missing proof returns
`access_changed`, a full store returns `capacity_exceeded`, and an existing family
cannot be overwritten with different private evidence. Only closed projected
responses escape the pager; private checks, grant references and full assemblies
never enter tokens. No ledger/session/cache tables or durable read effects exist.

Detail collections page independently, with common-family enforcement across
supplied section cursors and first-page behavior for other included collections.
Occurrence pages retain the canonical engine's ordering and identities for both
range bases. Agenda pages emit resolved entries followed by item-ID-ordered
unplaced cores under one limit; whole-query temporal coverage is retained even
on a resolved-only page. Empty/exhausted results have no continuation.

**Query/index evidence:** Paging adds no SQL selection or OFFSET scans; it pages
the existing bounded authorized assembly. Actual SQLite **3.53.2** plans for the
selected-identity reads are `SEARCH subjects USING INDEX sqlite_autoindex_subjects_1
(subject_id=?)` and `SEARCH web_operators USING INDEX sqlite_autoindex_web_operators_1
(account_id=?)`. New tests assert those plans; prior grantee/membership/endpoint
plan tests also pass. No migration is necessary; ledger schema remains **15**.

**Verification:** New suite **31 tests / 36 subtests passed in 14.90s**. Combined
focused suites **126 tests / 196 subtests passed in 28.20s**. Tests cover all 13
closed cursor shapes, computed vectors, malformed signed payloads, fixed expiry,
identity switches, real-ledger section/occurrence/agenda continuation, mixed section
families, lost/bounded proofs, off-page source changes, timed grant and membership
transitions without epoch changes, hidden followers, denied/stale temporal sources,
DST exclusions/overrides, terminal lifecycle, optional failure, shared deadlines,
and byte-identical ledger dumps before/after successful paging.

Focused commands used `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:../tickerd/src`:

```sh
.venv/bin/python -m pytest -o addopts='' -q tests/test_independent_activity_read_pages.py --tb=short
.venv/bin/python -m pytest -o addopts='' -q tests/test_independent_activity_read_pages.py tests/test_independent_activity_read_release.py tests/test_independent_activity_read_foundation.py tests/test_independent_activity_read_assembly.py tests/test_independent_activity_read_contracts.py tests/test_web_contract_sync.py --tb=short
```

Full unittest **621 tests in 47.980s, OK**; full pytest **621 passed / 608 subtests
passed in 48.48s**, without skips. Commands used the same bytecode/PYTHONPATH
environment above and the existing sibling Tickerd checkout; no Tickerd installation
or separate qualification was performed:

```sh
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m pytest -o addopts='' -q
```

Python **3.14.6**, pytest **9.1.1**, Ruff **0.16.2**. All four strict checks passed
**37 source files**, with target Python 3.12 and incremental caching disabled:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/mypy --strict --no-incremental --python-executable /opt/homebrew/bin/python3 --cache-dir /tmp/spine-read-pages-mypy-source src/spine/core src/spine/ledger
PYTHONDONTWRITEBYTECODE=1 .venv/bin/mypy --strict --no-incremental --cache-dir /tmp/spine-read-pages-mypy-editable src/spine/core src/spine/ledger
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/spine-mypy-1.20.2-validation-20260918 .venv/bin/python -m mypy --strict --no-incremental --python-executable /opt/homebrew/bin/python3 --cache-dir /tmp/spine-read-pages-120-source src/spine/core src/spine/ledger
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/spine-mypy-1.20.2-validation-20260918 .venv/bin/python -m mypy --strict --no-incremental --cache-dir /tmp/spine-read-pages-120-editable src/spine/core src/spine/ledger
```

The first pair uses mypy **2.3.0**, the second **1.20.2**. Metadata discovery under
`/opt/homebrew/bin/python3` confirms Spine is absent for source-only checks. Ruff,
contract synchronization, compilation and diff hygiene pass:

```sh
.venv/bin/ruff check .
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/sync_web_contracts.py --check
PYTHONPYCACHEPREFIX=/tmp/spine-read-pages-compile .venv/bin/python -m compileall -q src tests examples
git diff --check
```

All **71** local file links in the four changed documentation/specification files
resolve. The synchronization gate still excludes deferred v2 assets. A fresh
offline wheel attempt copied packaging inputs/source to a temporary directory and
ran `.venv/bin/python -m pip wheel --no-deps --no-build-isolation --no-index
<temporary-source> --wheel-dir <temporary-dist>`. Pip exited **2** with
`BackendUnavailable: Cannot import 'setuptools.build_meta'`; no wheel was produced
and installed-wheel checks could not run. Both local Python environments lack
setuptools. Temporary build inputs were removed; no dependency installation or
network access was attempted. This is an environment limitation, not fresh
packaging or cloud acceptance for this slice.

**Next implementation at that checkpoint:** Complete the four-route HTTP integration, packaged contract
admission and runtime capability declarations with the behavioral/compatibility
gates. Then finalize operator documentation and Kinflow release handoff, followed
by separately authorized deployment and consumer acceptance. Internal paged-read
tests are not HTTP or Kinflow acceptance. No commit, push, deployment, staging
change, v2 activation, real-ledger access or Whetstone audit occurred in this slice.

**HTTP/package/capability checkpoint (2026-09-19):** Runtime **0.6.0**, schema
**15**, completes the four-route independent-read registry in the existing backend.
`web/read_service.py` loads the exact packaged v2 manifest and transitive assets;
startup checks runtime declarations and complete route registration. Selected
capability discovery uses read-only identity admission and a fresh release fence.
All three read routes use the existing authorized pager/source fences. Actual HTTP
JSON serialization and byte limits run before the fresh fence, under the shared
budget. Existing Host/Origin/identity/body limits, bounded concurrency and no-store
responses remain; v2 errors have closed generic envelopes without private details.
V1 routes, command registry, pins, write authorization, CLI, replay, worker and
delivery behavior are preserved.

The complete v2 package family adds **18 assets** (11 schemas and seven registry/
artifact files), with six implemented runtime contract declarations. Source and
package status/pins match. The fixture manifest maps IR-01–IR-15 backend evidence
to executable real-ledger tests; IR-16 and the consumer portion of IR-15 remain
pending. Operator documentation and the Kinflow handoff cover exact versions,
public response examples, temporal/section availability, generic failures, cache
invalidation, process-local cursor continuity, migration and rollback boundaries.
No staged deployment or frontend adoption is claimed.

New HTTP tests exercise the reported recurring Science event with an inaccessible
occurrence-bound follower; independent detail/occurrence/agenda reads; visible
cross-owner grants; denied/stale temporal sources; optional-context isolation;
generic root denials; all eleven sections; recurrence exceptions/DST and terminal
series; resolved/unplaced pages; cursor/access/source races; actual-wire byte limits;
closed receipt projections; hostile transport inputs; capacity rejection; unchanged
write denials; and no durable effects. Package tests reject every missing/corrupt
required asset and incomplete runtime declarations.

**Query/migration assessment:** This integration reuses existing bounded read and
pager queries. Actual `EXPLAIN QUERY PLAN` on a synthetic schema-15 ledger for the
two selected-identity lookups used by discovery returns:

```text
SELECT * FROM subjects WHERE subject_id=?
SEARCH subjects USING INDEX sqlite_autoindex_subjects_1 (subject_id=?)
SELECT * FROM web_operators WHERE account_id=?
SEARCH web_operators USING INDEX sqlite_autoindex_web_operators_1 (account_id=?)
```

Discovery does not traverse item graphs. No additional index or migration is needed;
the earlier schema-15 migration and its existing migration tests remain authoritative.

**Verification:** Focused tests ran before full regression. Python **3.14.6**,
pytest **9.1.1**, Ruff **0.16.2**; synthetic ledgers only. With
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:../tickerd/src`:

```sh
.venv/bin/python -m pytest -o addopts='' -q tests/test_trusted_web_runtime.py tests/test_trusted_web_contracts.py tests/test_independent_activity_read_pages.py tests/test_web_contract_sync.py --tb=short
# Pre-edit baseline: 70 passed, 70 subtests passed (25.23s).
.venv/bin/python -m pytest -o addopts='' -q tests/test_independent_activity_read_http.py tests/test_independent_activity_read_pages.py tests/test_independent_activity_read_release.py tests/test_independent_activity_read_foundation.py tests/test_independent_activity_read_assembly.py tests/test_independent_activity_read_contracts.py tests/test_trusted_web_runtime.py tests/test_trusted_web_contracts.py tests/test_web_contract_sync.py --tb=short
# Completed focused suite: 190 passed, 269 subtests passed (59.39s).
.venv/bin/python -m unittest discover -s tests
# 650 tests, OK (68.250s).
.venv/bin/python -m pytest -o addopts='' -q
# 650 passed, 652 subtests passed (69.03s).
```

No skips; sibling Tickerd is available locally. Both mypy **2.3.0** and **1.20.2**
pass all **37 files**, source-only and editable-install, with strict rules, Python
3.12 target and incremental caching disabled:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/mypy --strict --no-incremental --python-executable /opt/homebrew/bin/python3 --cache-dir /tmp/spine-read-http-mypy-source src/spine/core src/spine/ledger
PYTHONDONTWRITEBYTECODE=1 .venv/bin/mypy --strict --no-incremental --cache-dir /tmp/spine-read-http-mypy-editable src/spine/core src/spine/ledger
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/spine-mypy-1.20.2-validation-20260918 .venv/bin/python -m mypy --strict --no-incremental --python-executable /opt/homebrew/bin/python3 --cache-dir /tmp/spine-read-http-120-source src/spine/core src/spine/ledger
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/spine-mypy-1.20.2-validation-20260918 .venv/bin/python -m mypy --strict --no-incremental --cache-dir /tmp/spine-read-http-120-editable src/spine/core src/spine/ledger
```

The source-only interpreter has neither a `spine-ledger` installed distribution nor
an importable `spine` module. Ruff, synchronization, compilation and diff hygiene
pass; all **125 local file links** in the eight changed Markdown files resolve:

```sh
.venv/bin/ruff check .
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/sync_web_contracts.py --check
PYTHONPYCACHEPREFIX=/tmp/spine-read-http-compile .venv/bin/python -m compileall -q src tests examples
git diff --check
```

**Fresh packaging evidence:** The previous missing-backend environment limitation
was resolved for this check by downloading setuptools **84.0.0**, wheel **0.48.0**
and packaging **26.3** to `/tmp/spine-http-build-tools`, then installing them only
under `/tmp/spine-http-build-backend`. Existing environments and repository files
were not changed by dependency installation. Network access was limited to obtaining
these build tools; the build/install and runtime checks were offline.

```sh
.venv/bin/python -m pip download --disable-pip-version-check --no-cache-dir --index-url https://pypi.org/simple --only-binary=:all: --no-deps --dest /tmp/spine-http-build-tools setuptools wheel packaging
.venv/bin/python -m pip install --disable-pip-version-check --no-index --find-links /tmp/spine-http-build-tools --target /tmp/spine-http-build-backend setuptools wheel packaging
# Build a temporary copy of src, pyproject.toml, README.md and LICENSE:
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp/spine-http-build-backend .venv/bin/python -m pip wheel --disable-pip-version-check --no-cache-dir --no-deps --no-build-isolation --no-index <temporary-source> --wheel-dir <temporary-dist>
.venv/bin/python -m pip install --disable-pip-version-check --no-cache-dir --no-index --no-deps --target <temporary-installed> <wheel>
```

Built `spine_ledger-0.6.0-py3-none-any.whl` (490827 bytes; SHA-256
`0147974bb9881b50c6013ef578175440e041cc632c490c717b2abe47f7932676`).
All **97 packaged web JSON files** match source bytes, including archetype-facet
schemas and the complete new family. With isolated `python -I`, the temporary
installation prepended to `sys.path`, and assertions that both imported code and
package metadata identify that wheel as 0.6.0, all **26 HTTP tests** pass (19.076s).
The repository supplies test fixtures, not the imported runtime. Installed migration
CLI checks `--initialize-if-empty` and `--verify-only` on a temporary synthetic ledger
pass at schema 15: integrity/invariants OK, zero foreign-key errors, 80 tables and
70 indexes. Installed `system info` reports 0.6.0/schema 15, all six v2 declarations,
compatible Tickerd 0.2.0 and timezone release 2026c-rearguard. Temporary build,
installation and ledger directories were removed.

**Operator-reported clean-room validation (2026-09-19):** Exact commit
`ad1db8e1a4c7aa9a525612324d08824802a86351` passed the available Python 3.12 cloud
backend gates with an unchanged checkout. The focused suite passed **190 tests and
269 subtests**; the isolated installed wheel passed all **26 HTTP tests**; all **97**
packaged web JSON assets matched source bytes, including the **18** v2 assets; and
synthetic schema-15 initialization and deep verification passed. Full discovery
remained **650 tests**: **617 passed + 33 Tickerd-dependent skips**, with **652
passing subtests**. Strict source-only and editable-install mypy 1.20.2, Ruff,
compilation, synchronization, documentation construction, migration regressions
and diff hygiene passed. The cloud-built 0.6.0 wheel had SHA-256
`8baf2dd4c6dee857635218eef21d823ae6ff7925aa7aa79c3218c3eaa0f0f4ee`.

Tickerd was unavailable in that environment, accounting for the 33 skips and
preventing an unpatched successful `system.info`; mypy 2.3.0 could not be provisioned
because the package proxy returned HTTP 403. These are environment limitations, not
actionable Spine failures; both paths passed locally. No cloud deployment, real-ledger
access, Kinflow acceptance or source modification occurred.

**Remaining work:** No backend implementation or validation blocker remains for this
release. Separately authorize and verify deployment/canaries, then Kinflow adoption,
IR-16 and the consumer side of IR-15. SPINE-015 remains in progress until those
end-to-end gates are complete.

**Specification evidence:** [Independent activity reads](../specs/independent-activity-reads.md)
defines read boundaries, completeness, availability, consistency, compatibility,
and proposed contract tests. [Kinflow handoff](INDEPENDENT_READS_KINFLOW_HANDOFF.md)
defines consumer migration and rendering behavior. Local Markdown link and consistency
checks cover this specification delivery; no staging verification is claimed.

**Audit evidence and next step:**
`whetstone_runs/independent-activity-reads-contract-audit-001/audit-notes.md` lists
the ten-file reviewer inventory and focused consistency questions. The approved review
returned `needs_revision` on 2026-09-15 (0 blockers, 1 major, 2 minors, 0 nits).
Findings: scope singular expected-version guards to direct reads versus multi-item
agenda; distinguish selected account-subject identity binding revisions from temporal
binding revisions; clarify the v2 authoring-receipt projection's source/include semantics
without silently adding a v1 include option. Cited passages were checked locally.
Recommended manual choices: direct-read singular guards, agenda snapshot/cursor fencing;
explicit identity-binding terminology; independently specified v2 receipt evidence.
The operator-approved manual patch was completed on 2026-09-15 in Draft v0.2 and the
Kinflow handoff. Direct reads accept singular expected item/recurrence guards; agenda
rejects them and uses candidate-snapshot/cursor fences. V2 explicitly distinguishes
`account_subject_binding_revision` from `temporal_binding_revision_id`. The requested
v2 authoring-receipt singleton projects authorized creation evidence; absent and
undisclosable evidence both yield null, without adding v1 includes or creating receipts.
IR-11/12/14 now include matching future behavioral oracles. Seven documentation and
two implemented-declaration tests passed; `git diff --check` passed. No v1 schema,
runtime, canonical spec, or other-repository edits. The subsequent focused re-audit
passed; it does not ratify the complete contract or authorize runtime work.

Report, feedback, brief and manifest are retained under that root's `change_audit/`.
Invocation/manifest pin Sol, bundled CLI `0.154.0-alpha.6.2`, consistency and launcher
medium reasoning. Returned model-authored reviewer metadata says `gpt-5`, inconsistent
with the invocation/manifest; it is not independent model attestation. All ten raw
input hashes remained unchanged and all normalized manifest hashes matched.
`boundary_preserved=false` is the findings-based major verdict, not independent proof
of a runtime leak; no staging verification or convergence claim. No source specs,
runtime, shared defaults, commits or pushes changed during this audit.

Follow review with targeted clarification/ratification, then machine schemas,
registry/cursor and field-authority mappings plus IR-01–IR-16 fixtures before runtime.
The focused recheck inventory and questions are in
`whetstone_runs/independent-activity-reads-contract-audit-002/audit-notes.md`.
It used Sol and bundled CLI `0.154.0-alpha.6.2`, consistency profile and launcher
medium reasoning. Report: `pass`, zero blocker/major/minor/nit findings,
`boundary_preserved=true`, next action `none`. The three prior findings were not
raised again; empty feedback provides no per-finding explanation or exhaustive
coverage proof. All seven raw input hashes remained unchanged and normalized
manifest hashes matched; source specs matched checkpoint `354ed7e` before review.
Report, feedback, manifest and brief are under that root's `change_audit/`.
No source edits, Editor, runtime changes, commit or push occurred during recheck.
Nine documentation/declaration checks passed before checkpointing. Next selected
step remains contract ratification/codification, not a claim of runtime conformance.
Local pickup inspection reconfirmed the read-side `bound_items` calls and existing
connected-item checks; no runtime or source-spec change was made for preparation.

**Machine-contract delivery (2026-09-16):** Read design ratified as v1. The
[companion](../specs/independent-activity-read-contracts.md) and separate
`spine.trusted-web-read-registry.v1` codify two v2 command projections, agenda,
capability discovery, explicit temporal/section unions, field-authority mappings,
route-specific guards, authorized-only summaries and creation-receipt selection.
Eleven JSON schemas, independent schema/artifact pins, fixed-expiry cursor protocol,
five computed normalization vectors, one MAC vector and 53 schema fixtures are
provided. The IR-01–IR-16 behavioral matrix remains explicitly `runtime_pending`.
Offline semantic tests do not certify privacy, domain expansion, races or deployment.
No v1 contract/pin, runtime module, installed registry or packaged capability changed.
Verification: 73 tests and 202 subtests passed across the new offline contracts,
existing trusted-web contracts/runtime, implemented declarations, agent documentation,
and recurrence/schedule-operation/temporal-binding fixtures. Ruff, Markdown file-target
checks and `git diff --check` passed. These are local checks, not staging or a new audit.
Next step: bounded machine-contract audit, then separately authorized implementation
and Kinflow migration. No audit, commit or push was performed in this delivery.

**Checkpoint and audit preparation (2026-09-16):** Committed the contract-only
codification as `f9a301b` (`Codify independent activity read contracts`); pre-commit
verification again passed 73 tests and 202 subtests. Staged reviewer-only bounded
`audit-change` at `whetstone_runs/independent-activity-read-machine-contract-audit-001/`.
Its `audit-notes.md` enumerates the exact 39-file approval inventory (including notes),
review boundaries and goals. `preparation.json` records the source checkpoint/hashes
and supported invocation: Sol, consistency profile, bundled CLI, 900-second timeout.
The included 14 fixture files are a declared representative subset, not all 53.
Five existing authority documents are supplied as one verbatim excerpt artifact
with checkpoint, line-range and hash provenance, rather than sending their unrelated
sections. All eleven new schemas and new rule/vector/pin artifacts remain in scope.
Source files matched the committed checkpoint. Preparation did not invoke a reviewer,
Editor, source rewrite, convergence workflow or push.

**Machine-contract audit 001 (2026-09-16):** The operator approved the exact 39-file
inventory, built-in consistency profile and generated copies. Reviewer-only
`audit-change` completed with Sol, bundled CLI `0.154.0-alpha.6.2`, 900-second timeout.
Verdict `needs_revision`: 0 blockers, 3 majors, 0 minors/nits; all findings in scope.
`boundary_preserved=false` is the report's contract-gap assessment, not a finding
of an implemented runtime leak. Findings: available agenda summaries incorrectly
allow null instead of zero buckets; impossible local Gregorian date-times pass
machine validation; end-only available events and defer-only agenda tasks pass
required-primary-anchor validation. Read-only counterexamples reproduced each gap
against the checked-in schemas/static oracles. Sources were not patched.
All 38 raw source hashes stayed unchanged; all 39 normalized input hashes matched
the manifest, including notes. The manifest confirms the exact approved inventory,
Sol and consistency; no convergence or exhaustive coverage is claimed. Report and
feedback are under the run root's `change_audit/`. Next step: targeted manual schema/
semantic-oracle fixes with negative fixtures, updated new-contract pins, then focused
recheck. Runtime implementation remains pending. No Editor, commit or push was run.

**Manual audit patch (2026-09-16):** Addressed all three audit-001 findings without
runtime or v1 changes. Available agenda summary values are now non-null objects;
location and creation-receipt singletons retain valid null absence. Shared local
date-times use mandatory `spine-local-date-time` format assertion, with a specified
Gregorian/leap-year/clock domain and an executable offline checker. The test checker
also explicitly asserts the existing UTC `date-time` format without relying on an
optional validator dependency. Calendar checks cover requests, response range and
occurrence facts, and cursor ordering facts. Available event cores/occurrences require
`event_start`; agenda requires its matching primary anchor, including `task_due` for
tasks. Defer-only task detail and unavailable/unscheduled states remain valid.
Added 15 positive/negative fixtures (68 total) and semantic regression checks; refreshed
only the new v2 shared-schema pin. This is a manual contract patch, not a clean audit
verdict or runtime conformance result. Focused re-audit remains pending.
Verification: 77 tests and 266 subtests passed across new contract checks and the
existing web/runtime/domain fixture suites. Ruff, companion Markdown links and
`git diff --check` passed. No new audit, commit or push was performed.

**Focused machine-contract recheck staged (2026-09-17):** At operator request,
prepared `whetstone_runs/independent-activity-read-machine-contract-audit-002/` for
reviewer-only Sol/consistency verification of the three audit-001 fixes and directly
introduced regressions. Notes enumerate 32 exact outgoing inputs, including prior
feedback, affected schemas, parent/companion authority, test/pin/manifest evidence,
all 15 new fixtures and one unchanged baseline response. The approved manual patch
remains uncommitted; preparation records its actual source hashes against base
`f9a301b`, not a clean-checkpoint claim. Local preflight: 15 focused tests and 144
subtests passed; diff hygiene passed; bundled CLI `0.154.0-alpha.6.2` verified.
At preparation, outgoing approval was pending; no nested reviewer, source patch,
commit or push was run during preparation.

**Focused machine-contract recheck completed (2026-09-17):** After explicit
approval of the exact inventory, ran reviewer-only `audit-change` with
`gpt-5.6-sol`, built-in consistency profile and bundled CLI `0.155.0-alpha.2.6`.
Audit-002 returned `pass`, `boundary_preserved=true`, with zero blockers, majors,
minors or nits. The three prior findings were not raised again; no further action
was recommended within the focused scope. Report:
`whetstone_runs/independent-activity-read-machine-contract-audit-002/change_audit/change_audit_report.json`.
All 31 source files remained byte-identical to preparation, and all 32 manifest
input hashes matched, including the approved notes. Local focused verification
again passed 15 tests and 144 subtests. Review assessed the supplied contract,
schemas and oracle evidence, not runtime implementation or unsupplied fixtures;
it is not a convergence or deployment claim. No Editor, source patch, commit or
push was performed. The manual fixes remain ready to checkpoint before runtime
implementation.

**Runtime planning checkpoint (2026-09-18):** Updated this live task and the existing
implementation plan against the ratified read spec, machine companion, registry,
projection/normalization/cursor/pin artifacts, IR matrix and Kinflow handoff. The plan
keeps one backend delivery, with explicit verification and later deployment/consumer
gates; it does not add a new normative contract. No runtime, schema or fixture changes,
staging action, commit or push were performed by this planning update.
Verification: agent-documentation and independent-read contract suites passed
22 tests and 223 subtests; both planning documents' local links/heading anchors
and `git diff --check` passed. README still points to the authoritative read spec
and companion and correctly labels runtime implementation as pending.

**First runtime foundation slice (2026-09-18):** Added internal
`src/spine/web/read_contracts.py`, `read_context.py` and `read_projection.py`.
They load an explicitly supplied offline pinned bundle, assert Gregorian formats,
match normalization vectors, open dedicated read-only SQLite assembly snapshots,
enforce separate core/optional budgets, select owner/grant-authorized candidates,
and assemble closed current core/time projections. Source time is authorized before
follow-binding resolution; stale or denied source facts expose only unavailable time.
Snapshot-mode tasks retain independently readable time. This is not a public response
boundary: fresh release authorization/source fences are intentionally still required.

**Query/index assessment for this slice:** Existing owner/grantee indexes support
candidate admission; detail primary keys, unique seed-anchor lookup and the recurrence
revision index support rooted recurrence-header selection. Factored the canonical
recurrence header loader to traverse only the requested item's indexed detail history
instead of scanning all recurrence sets. Canonical revision precedence is unchanged,
including after item-version edits; both new projection and existing canonical loads
use that shared reader. `EXPLAIN QUERY PLAN` and old/new selection comparisons cover
the lookup. No DDL, schema version or migration is needed for these primitives.
Optional-section and complete agenda/source-fence query paths still need their own
task-local query assessment as they are implemented; this is not a whole-slice
no-migration claim.

**Boundary:** No v1 permission, route, registry or schema-pin changes; no v2 routes or
implemented-version declarations; no new packaged contract advertisement. Tests use
the checked-in source bundle explicitly. No live data repair, deployment, commit or
push. Existing uncommitted planning updates are preserved.

**Second internal assembly slice (2026-09-18):** Added `read_sections.py` and
`read_assembly.py`. All eleven fixed detail states and all four agenda singleton
states now assemble authorized rows before sorting/counting. Available null/empty,
not-requested, and generic incomplete optional failures remain distinct. Collection
assembly retains the whole bounded authorized set for later pagination; it does not
issue cursors or pretend a truncated set is exhausted. Agenda summaries retain their
underlying authorized rows for subsequent source hashing. Optional permission traversal
uses a separate resource reserve and does not consume root admission capacity.

Relations probe authorized endpoint pairs, including mixed owners with explicit read
grants; opaque relation metadata is fail-closed. Bindings expose current revision
headers only after both endpoints and the relation are disclosable. Profiles require
catalog/pinned-revision/application authority. Policies, historical work and attempts
share recipient/route/catalog predicates; only attempt evidence counts toward attempt
status. Approved current targets, self subject roles, proven item-local inline places
(including replacements), and authorized creation receipts use closed allowlists.
Undefined shared-place/foreign-subject authority and unknown protected receipt
references yield null/empty authorized subsets, not inventories of hidden resources.
No provider, rendering, raw receipt, source provenance or owner payload is returned.

Canonical occurrence expansion and overlays reuse the existing engine and decorator;
IDs/keys remain byte-for-byte canonical. Agenda reuses canonical recurrence ranges,
anchor resolution and ordering, without the v1 helper's binding hydration. It prepares
resolved entries first and separately ordered unplaced cores with whole-candidate
coverage; no last-known deadline is used. Non-temporal filters precede expansion.
Read-only ledger snapshots remain the only execution context; reads create no receipts,
work, provenance, repairs or other durable effects.

**Query/index evidence:** Actual `EXPLAIN QUERY PLAN` showed an all-status relation
scan and broader target/route probes for bindings/work. Schema 15 adds four indexes:
`independent_read_relation_endpoints_idx`, `independent_read_binding_endpoints_idx`,
`independent_read_work_policy_idx`, and `independent_read_creation_receipt_idx`.
Fresh initialization, normal migration, version declaration and the generated DDL
manifest are updated. A schema-14 upgrade test preserves every domain/evidence row
and ledger identity. Actual optional and agenda/recurrence SQL plans are regression
checked. Agenda inspection also exposed SQLite selecting the resource-kind grant
index; candidate discovery now uses explicit subject/group grantee probes through
existing indexes. Canonical recurrence child reads remain revision-indexed.

**Unadvertised contract correction:** Real engine occurrence keys exceed the generic
256-character resource-ID limit. Added a dedicated opaque key type to the projection
and matching cursor ordering slots, and updated only the v2 schema pins. Canonical
identities are neither shortened nor re-derived; response/cursor byte ceilings remain.
V1 pins, registry, HTTP routes, CLI/write authorization, replay and delivery semantics
are unchanged. This checkout requires schema 15 locally; no staging database was
migrated, and no push, deployment or public capability activation was performed.
The operator subsequently authorized a local commit of this completed internal slice.

**Next implementation:** Add fresh source/authorization release fences and authorized
snapshot hashing, then integrate the v2 cursor protocol and combined stream/section
pagination. Full HTTP/package/capability activation and IR-01–IR-16 HTTP/Kinflow
acceptance remain subsequent work. Internal assembly tests do not close those gates.

**Second-slice verification:** The new assembly suite adds 26 real-ledger tests for
mixed ownership, hidden graph growth, the recurring-event/unowned selected-occurrence
follower, protected catalog/route/receipt evidence, all section states, independent
optional failures/budgets, stale/denied source time, resolved/unplaced candidates,
recurrence exceptions, canonical identities, DST, date/windows, terminal/archive
lifecycle, read-only behavior, actual query plans, and index-only migration. Combined
assembly/foundation/contracts/migration/identity command:
`PYTHONPATH=src:../tickerd/src .venv/bin/python -m pytest -o addopts='' -q tests/test_independent_activity_read_assembly.py tests/test_independent_activity_read_foundation.py tests/test_independent_activity_read_contracts.py tests/test_ledger_migrations.py tests/test_ledger_identity.py`
passed **80 tests and 158 subtests**. The final full command
`PYTHONPATH=src:../tickerd/src .venv/bin/python -m pytest -o addopts='' -q` passed
**552 tests and 567 subtests**. `.venv/bin/ruff check .`, `git diff --check`, and
changed-document local-link checks passed. No implementation blocker remains for
this internal slice; public release authorization and HTTP/Kinflow acceptance are
explicitly not claimed.

**Foundation verification:** `tests/test_independent_activity_read_foundation.py`
adds 19 tests covering exact vectors and calendar rejection, pin failure, budget
separation, read-only snapshots, root-first guards, the unowned-follower regression,
stale/denied source time, snapshot independence, unscheduled/defer-only tasks, grant
time boundaries, canonical recurrence lookup parity/query plans, DST/window projection,
v2 error mapping and non-advertisement. Full command
`PYTHONPATH=src:../tickerd/src .venv/bin/python -m pytest -o addopts='' -q` passed
526 tests and 567 subtests. `.venv/bin/ruff check .`, `git diff --check`, and planning
document link/heading checks passed. No new Whetstone run or staging claim.

## Facet delivery — implementation sequence

The operator selected delivery planning on 2026-09-26 after the clean integration
recheck and authorized SPINE-027 implementation on 2026-09-27. Slice A is complete;
SPINE-028 then SPINE-029 are the follow-ons. Design/review history remains below under
SPINE-008–009; live delivery status belongs to these entries.

### SPINE-027 — Implement facet persistence and all-writer foundation

**Status:** Done — internal persistence Slice A implemented and verified on 2026-09-27;
runtime 0.6.2 / ledger schema 16. The diagnostic's dry-run and all-writer activation findings
received a targeted amendment, local verification and a bounded buildability recheck
on 2026-09-26: pass, zero findings, boundary preserved. This delivers storage,
migration and all-writer proof only; public facet commands and web activation remain deferred.
**Dependencies:** SPINE-008 review complete, Decision 0004 ratified, storage v1.0
accepted, integration v0.7 focused recheck passed with zero findings. No unresolved
product decision is currently identified for this internal persistence slice.
The operator subsequently requested the feature-specific diagnostic sweep recorded
below; its concrete findings are manually addressed in logical v0.8 and storage
Section 5.1. This does not negate the
completed focused recheck or reopen deferred system-wide reviews.

**Scope:** Pure canonical validators/decoders; all eight accepted tables and exact
constraints/indexes/triggers; fresh-schema and migration/object-manifest parity;
historical empty-marker backfill; transaction-owned catalog/snapshot/reference/index
primitives; every existing item-version producer's marker/copy-forward participation;
explicit deep verification and fixture-only backup/restore proof. Choose the next
available schema number at implementation. No public facet command or web activation.

**Acceptance:** Persisted FS-01–05, storage portions of FS-06–09, FS-10–11; existing
commands preserve seeded nonempty facets and original evidence; atomic failure leaves
shell/support/index/audit/receipt facts coherent; immutable history remains decodable;
candidate-rooted query plans and budgets hold with unrelated history. Routine preflight
remains bounded. Publish the closed producer/call-site/finalizer/test inventory and
prove shared transaction-final enforcement, including negative bypass/missing-marker
tests, before activating the new schema even with public facet commands disabled.
Record a per-FS test/remaining-gate map, not a blanket completion claim.
The migration and all-version-writer support must ship together; no live DB changes.

**Completion evidence:** [storage implementation handoff and per-FS map](FACET_STORAGE_IMPLEMENTATION.md)
and [closed producer inventory](../src/spine/ledger/facet_writer_inventory.v1.json).
The eight-table schema/migration, pinned codecs, historical references/current typed
projections and shared transaction finalizer are implemented. Every inventoried
producer executes against both empty and eight-entry persisted snapshots. Missing
marker/finalizer/touch, stale projection and unregistered/early-commit paths roll back;
CLI and web mutations share the outer boundary through audit and receipt persistence.
Migration tests preserve predecessor rows/identities and extra audit objects, cover
all four item types/history, and prove rollback plus consistent backup restore.
Candidate-rooted text/integer probes stay bounded with 100000 unrelated items and
10000 unrelated versions. No public facet contract, CLI command or web route is enabled.

**Verification:** full suite `PYTHONPATH=src:../tickerd/src .venv/bin/pytest -o addopts='' -q --tb=short`
passed **701 tests and 930 subtests**; Ruff, compileall, focused strict typing on the
four new/extended facet transaction modules, 68 local document links and diff hygiene
passed. Repository-wide mypy is not clean outside those focused modules. Wheel-build
verification could not run because this venv lacks `setuptools.build_meta`; package
assets are explicitly declared but installed-wheel verification is not claimed.
No live DB mutation, Whetstone run, commit, push or deployment. Prior audit-tracking
working-tree edits were preserved.

### SPINE-028 — Implement facet commands and notification continuity

**Status:** Done — implemented and verified 2026-09-27; not committed or deployed.
SPINE-027 storage dependency is complete; its uncommitted implementation is preserved.
**Scope:** All eleven reserved commands through shared handlers/trusted-local CLI;
exact validation, identity, changed/no-op/replay and transaction semantics; bounded
reads and configured authenticated cursors; stable-intent notification lookup and
facet-only verified retention; operator docs, matching package/registry declarations.

**Acceptance:** Public-command FS-07–09 and FS-12–13, including real work/attempt races,
multiple facet copy-forwards, recurring/follow_source behavior, no duplicate sends,
and the trusted-local flight lifecycle. Verify first-page/continuation source races,
no durable read evidence and concrete item-type rejection. Do not expose item updates
before work-continuity proof, and do not add HTTP routes or frozen schedule fields.

**Completion evidence:** Runtime 0.7.0 / schema 16 implements all eleven commands,
six-write changed/no-op/replay/rollback previews, exact schema pins and explicit upgrades,
historical readback, owner-rooted indexed equality queries, and private-config signed
cursors with shared deadline/VM/resource bounds. The packaged writer inventory includes
the explicit facet producer. Facet-only equivalence is checked before commit; policy
resolution uses stable item/intent across successive copies while checking original
policy meaning. Existing work, attempts and rendering evidence are not rewritten.

`tests/test_facet_commands.py` proves the public flight/reference lifecycle, explicit
schema adoption, all six preview/replay branches, eight-entry retention, concrete-type
rejection, fresh no-op reference validation, atomic rollback, queued/in-progress/retry/
terminal work retention, recurring provenance, follow-source behavior and rendering/
attempt replay safety. `tests/test_facet_runtime_reads.py` proves real two-connection
source races and write contention, cursor/key/generation/expiry failures, candidate and
shared-budget failure without partial pages or durable evidence, protected CLI config,
and no whole-ledger preview copy. The large-ledger plan test now exercises the public
query against 100000 unrelated items and 10000 unrelated historical versions.

Verification: full pytest **721 tests and 941 subtests passed**; subsequent focused
command/integration/package-sync checks, including the added malformed-enum regression,
**32 tests and 158 subtests passed**. Ruff, compileall, strict focused mypy on all four
new runtime modules, packaged-schema synchronization, relative file-link checks and
`git diff --check` passed. Installed-wheel verification remains unavailable because
this venv lacks setuptools; the declared package assets and generated copies were
checked, but no installed-wheel result is claimed. See [operator handoff](FACET_COMMANDS.md).
No live database, Whetstone job, commit, push or deployment. No web route activation;
permission-sensitive resolver/disclosure proofs remain SPINE-029, not claimed here.

### SPINE-029 — Integrate permission-enforced facets and web admission

**Status:** Done — implemented and locally verified 2026-09-27; checkpointed with
the SPINE-029 implementation commit by operator request. Not deployed.
SPINE-028 is checkpointed in `335c973`; the working tree was clean at start.
**Scope:** Existing permission model's reviewed catalog extension, item/nested-reference
resolvers, six-write receipt-disclosure replay matrix, bounded protected cursors and
release fences. Codify/test exact web registry/admission/package declarations before
enabling routes; surface any unresolved interface decision in its owning spec.

**Acceptance:** Persisted permission portions of FS-06–09 and adversarial identity,
revocation, hidden-reference, replay, grant-transition and cursor-race tests. Retained
read access permits compatible receipt replay without fresh write rights; lost read
denies without leakage. No implicit shared-location resolver; reference-rich flight
authoring stays trusted-local. Existing web contracts/behavior remain unchanged unless
an explicit successor is required and codified. Kinflow adoption is separate work.

**Completion evidence:** Runtime **0.8.0 / ledger schema 17** adds all eleven
permission-enforced facet routes in the separate `spine.trusted-web-facets.v1`
family and exact `spine.trusted-web-facet-registry.v1` registry. Existing v1 command
and v2 independent-read registries, schemas and schedule projections are unchanged.
The [admission leaf](../specs/facet-web-admission.md), closed envelopes/discovery/error
schemas, wire fixtures, compiled resolver mappings and generated package digest pins
were codified before activation. The shared canonical handlers retain domain/audit/
idempotency semantics; the adapter owns protected receipt attribution and release checks.

Schema 17 extends only the existing grant vocabulary with `facet_schema`, retaining
root owner revision 1 and catalog.read/use semantics. Local provisioning `.v2`
coexists with frozen `.v1`; neither is a web endpoint. The pinned predecessor
manifest is byte-identical to the committed schema-16 manifest. Real upgrade tests
preserve grant revisions/operations, facet definitions, all unrelated rows, custom
indexes/triggers and FK mode; injected post-DDL failure restores schema/data atomically.

`tests/test_facet_web.py` covers all six writes' changed/no-op replay branches,
new-session replay, admin demotion and retired catalogs, current-read/lost-edit,
lost-read/foreign/local receipts, hidden references, inherited pinned-definition
readback, foreign catalog/item grants, system-mutation denial, complete access-proof
overflow, grant starts/expiry/revocation, fresh release/source races, cursor expiry/
key/generation/selection/ledger binding, actor/Origin/route boundaries and zero durable
read/replay effects. Proof/release share one VM/time/resource budget. Protected
references remain scalar/self-subject only; reference-rich flight authoring remains local.

Verification: **741 tests + 952 subtests passed** in the full pytest suite;
subsequent focused facet admission/contract/migration checks **19 passed** after the
final shared-budget refactor. Ruff, compileall, generated-contract/package parity,
changed Markdown file links and `git diff --check` passed. Configured strict mypy
and source-discovery strict mypy both passed **42 core/ledger files** (Python 3.14.6,
mypy 2.3.0, target 3.12). This included a behavior-neutral `policies`/`policy` variable
distinction fixing the prior facet-continuity branch's type inference.
Installed-wheel verification is still unavailable because this venv lacks setuptools;
source/package asset parity is verified, not an installed wheel.

[Consumer/operator handoff](FACET_WEB_API.md) covers migration/rollback, exact paths,
grants, retry and private cursor provisioning. No live ledger changes, Whetstone run,
commit, push, deployment, Kinflow UI changes or new authentication guarantees.

**Shared delivery guidance:** [Facet implementation sequence](IMPLEMENTATION_PLAN.md#planned-delivery-versioned-archetype-facets-spine-027029).
The owning [logical contract](../specs/archetype-facets.md),
[storage leaf and FS families](../specs/archetype-facet-storage.md), and
[integration companion](../contracts/archetype-facet-integration.v1.json) remain
authority for all three tasks. These checkpoints do not require separate staging
deployments or reopen deferred resilience, recipes, observations or pack-v2 work.

### SPINE-008 — Close the focused facet machine-contract recheck

**Status:** Done (2026-09-12; status records reconciled 2026-09-24).
**Dependencies:** None for the focused contract review.

**Outcome:** The focused reviewer-only recheck returned
`pass_with_minor_clarification` with `boundary_preserved=true`, zero blockers or
majors and one minor clarification confined to wording in the audit notes. Schema
creation correctly has one changed replay branch; the other five writes have changed
and no-op replay branches. The source schemas, fixture manifest, fixtures and focused
assertions were aligned, so no source-contract patch or additional model call was
required. This closes the recheck gate without claiming runtime conformance,
implementation readiness or convergence.

**Acceptance:** Recheck the manually patched replay-response alignment and
test-dependency scope findings against the current facet bundle; retain the result and
resolve any resulting concrete findings. Update the facet draft's recheck status
without representing static fixtures as runtime proof. This task does not start an
additional broad audit campaign or authorize facet implementation.

**Sources:** [Facet draft and machine-contract status](../specs/archetype-facets.md),
[facet roadmap](IMPLEMENTATION_PLAN.md#future-horizon-archetype-facets-and-workflow-recipes).

### SPINE-009 — Settle facet implementation gates

**Status:** Done (2026-09-27) — Decision 0004 logical architecture ratified 2026-09-24;
physical storage design accepted as v1.0 on 2026-09-25; permission/cursor/work contracts
codified and focused-recheck passed 2026-09-26. Contract review is closed; remaining
executable delivery gates were mapped to and completed through SPINE-027–029. The
subsequent operator-selected diagnostic reported one blocker and one major; the v0.8
manual amendment addresses
both with local spec/contract verification; the subsequent bounded buildability
recheck passed with zero findings and boundary preserved on 2026-09-26. SPINE-027
closed persistence, migration and all-writer proof; SPINE-028 closed commands, cursors
and notification continuity; SPINE-029 closed persisted authorization and web admission,
including the executable flight-details proof. This closes the gate tracker without
expanding the accepted facet boundary or claiming deployment.
**Dependencies:** SPINE-008 is complete. The deferred resilience campaign is not a
blanket prerequisite.

**Selected contract-closure pass (2026-09-26):** Completed specification/codification: specify the remaining
permission resolver, authenticated cursor and facet-only notification-work contracts;
align machine artifacts and test-only oracles. Preserve the uncommitted physical
ratification, accepted storage layout and current runtime/route advertisements. No
runtime implementation, new audit, commit or push is selected by this pass.

**Ratified boundary:** Spine owns a generic registry of immutable facet-schema
revisions, explicit archetype bindings and canonical versioned item-facet values.
Facets remain descriptive and cannot override core coordination semantics. The accepted
physical layout combines relational identity/history and references, canonical JSON
definitions/values and derived current-only typed indexes. Neither ratification
authorizes runtime implementation.

**Acceptance:** Decision 0004, physical storage and focused integration review are
resolved; delivery planning is complete. Close the remaining DDL/object-manifest,
migration, all-writer, persisted authorization, cursor concurrency and attempt-start
gates through SPINE-027–029 and record the executable flight-details proof. Keep
workflow recipes and external observations separate; do not advertise runtime facets
from draft schemas or static fixtures.

**Sources:** [Facet gates](../specs/archetype-facets.md),
[Accepted physical storage](../specs/archetype-facet-storage.md),
[Decision 0004](../specs/decisions/0004-versioned-item-facets.md).

**Physical-storage specification checkpoint (2026-09-24):** Added
[archetype-facet-storage.md](../specs/archetype-facet-storage.md) as the draft physical
leaf beneath the logical facet specification. Compared relational, JSON, EAV and
hybrid layouts; selected canonical definition/value JSON with relational history and
references plus current-only typed query rows. Defined table/constraint inventories,
all-version snapshot markers/copy-forward, historical decoding, atomic audit/receipt
and index maintenance, migration/rollback, bounded query plans, concurrency and FS-01–13
future verification oracles. The previously absent
[STORAGE_ATOMICITY_SPEC.md](../specs/STORAGE_ATOMICITY_SPEC.md) is a small Spine-wide
authority/delegation consolidation, not a new transaction model or resilience campaign.

**Initial decisions raised (resolved by the confirmation below):** Location reference activity lacks a current location-status
model; system query-owner semantics do not map to current item-access ownership;
logical Section 9's retained draft product-choice list needs explicit disposition.
Permission resolvers, authenticated cursors, notification-work freshness, physical
design review and executable migration/behavioral fixtures remain implementation gates.
No runtime/schema/machine-contract change, Whetstone run, commit, push or deployment
was performed. Existing SPINE-015 closure, facet recheck reconciliation and Decision
0004 ratification edits were preserved.

**Specification verification:** Focused facet structural/pure-vector and agent-documentation
checks (`PYTHONPATH=src:../tickerd/src .venv/bin/python -m pytest -o addopts='' -q
tests/test_archetype_facet_contract_fixtures.py tests/test_agent_documentation.py`)
passed 25 tests and 170 subtests. Checked all 62 local Markdown links/anchors across
the two new specifications and three amended documents; none were broken.
`git diff --check` passed. These checks do not prove the future FS storage fixtures.
The implementation-plan and Decision 0004 files remained byte-identical to their
pre-task uncommitted contents; the SPINE-015 closure and recheck status edits remain.

**Operator scope confirmation (2026-09-24):** Resolved all three questions above.
Locations require existence and applicable read permission, not a new retirement
lifecycle; active/inactive lifecycle checks remain specific to subject references.
Item-facet query owner is subject/subject_group only, independently of schema catalog
ownership (which still supports system). Confirmed scalar-only fields, same-owner
bindings, optional item/series-level facets and separate item creation/attachment.
Updated the logical/storage drafts and Decision 0004 consistently; physical storage
remains draft and the engineering gates remain open. Aligned the draft query and
reference-state schemas, example/vector expectations and structural tests, retaining
offline packaged schema parity without adding handlers or advertised capabilities.
No database-schema or runtime-code changes, Whetstone run, commit or push.

**Confirmation verification:** Facet contract, agent documentation, trusted-web contract
and implemented-declaration suites passed 42 tests and 207 subtests. Focused Ruff,
offline contract-copy parity, local documentation links and diff hygiene passed.
These are structural/consistency checks, not facet runtime or storage conformance proof.

**Storage audit preparation (2026-09-25):** Prepared
[archetype-facet-storage-contract-audit-001](../whetstone_runs/archetype-facet-storage-contract-audit-001/audit-notes.md)
as a single reviewer-only `audit-change` using the built-in buildability profile.
The exact outgoing inventory is the notes plus twenty source/reference/evidence files.
Objectives cover relational feasibility, immutable decoding/copy-forward, atomicity,
migration/rollback, indexed bounded queries and preservation of confirmed scope.
Awaiting explicit transmission approval; no reviewer call, source-spec change or
implementation occurred during preparation. Existing deferred engineering gates remain.

**Storage audit outcome (2026-09-25, supersedes preparation's pending approval):**
The operator explicitly approved the notes, all twenty sources, built-in buildability
profile and generated copies for `gpt-5.6-sol`. Completed one reviewer-only
`audit-change` using Codex CLI `0.155.0-alpha.16.3`: `pass_with_minor_clarification`,
`boundary_preserved=true`, zero blockers/majors and one minor. Finding
`fb_query_response_owner_scope` is verified: item.facets.query requests use itemOwner,
but responses still use broader owner and therefore admit impossible system-owner
results. Recommended next action is a manual response-schema correction plus a
negative contract fixture (and packaged-copy parity); it has not been applied.
All twenty sources and the approved notes were unchanged after review; manifest
input hashes match. No Editor, convergence claim, source patch, implementation,
commit or push. Physical ratification and the other facet engineering gates remain open.
Evidence: [report](../whetstone_runs/archetype-facet-storage-contract-audit-001/change_audit/change_audit_report.md)
and [feedback](../whetstone_runs/archetype-facet-storage-contract-audit-001/change_audit/change_audit_feedback.json).

**Storage audit minor manually patched (2026-09-25):** Corrected
`fb_query_response_owner_scope`: the query response now uses itemOwner, matching its
request and normative subject/group-only item ownership. Added the registered negative
`invalid_query_response_system_owner.json` fixture and extended owner-scope assertions
to cover both requests and responses while preserving system-owned schema catalogs.
Synced the packaged response schema. Focused facet/web contract and implemented-version
declaration checks passed 35 tests and 129 subtests; Ruff, package-copy parity and
`git diff --check` passed. No runtime/database changes, new audit, commit or push.
The original audit artifacts remain unchanged; local regression verification is not
a new reviewer verdict or closure of the remaining facet engineering gates.

**Physical design ratified (2026-09-25):** The operator accepted the hybrid storage
leaf as v1.0 after the bounded buildability audit and manual minor patch. Aligned the
logical owner's delegation, Decision 0004, specification index and implementation
roadmap. The original dated checkpoints above retain their historical status. The
Spine-wide persistence parent remains a draft authority consolidation; this acceptance
does not ratify it wholesale. Exact DDL/manifests/migration oracles, permission resolver
mappings, authenticated cursor/source-snapshot rules, facet-only work freshness and
all item-version writer proofs remain engineering gates. No runtime, schema-version,
advertised capability, new audit, commit or push is included in this ratification.

Ratification verification: focused facet/web contracts, implemented-version declarations
and agent-documentation tests passed (42 tests, 208 subtests). All 81 local Markdown
links/anchors across the six edited files resolved; `git diff --check` passed. These
are specification/structural checks, not proof of the unimplemented storage runtime.

**Integration contracts codified (2026-09-26):** Logical spec v0.6 closes the three
remaining contract definitions without changing accepted physical layout or advertising
runtime capabilities. Added `archetype-facet-integration.v1.json`, a closed cursor
payload schema, permission/cryptographic/work decision vectors and a retained-work
receipt fixture. Updated registry, fixture manifest, packaged schema copies and the
permission/notification/command owners. Cursor reads use bounded complete snapshots,
separately provisioned per-ledger signing configuration and no durable cache/receipts.
Schema publication does not migrate item values or work. Facet-only item edits verify
notification semantic continuity transactionally, preserving work and attempt evidence.

Implementation findings captured, not patched in runtime: current attempt-start policy
lookup uses only one copy-forward hop; it must resolve stable intent across successive
facet edits and retain all semantic checks. Existing follow_source source-version
invalidation is preserved: editing a source event can stale dependent bindings until
their ordinary reconciliation. No recursive task mutation is added. Existing-location
sharing authority is not defined for the permission-enforced web subset, so that path
remains fail-closed; reference-rich flight authoring is available to the trusted-local
slice. Broader reference sharing is separate product scope, not an invented permission.

Next: bounded review of this amendment, then executable migration/manifests and the
implementation plan/test matrix. Static oracles are not persisted behavior evidence;
SPINE-009 remains in progress until the remaining delivery gates are handled. No runtime
implementation, Whetstone run, commit or push was performed in this pass.

Contract-closure verification: focused facet integration/wire fixtures, trusted-web
contracts, implemented-version declarations and agent-documentation checks passed
50 tests and 255 subtests. Ruff on both facet test modules, packaged-schema parity,
all 94 local Markdown links/anchors across the nine changed documents, and
`git diff --check` passed. The 2026-09-25 uncommitted ratification edits were preserved.

**Checkpoint and bounded-audit preparation (2026-09-26):** Committed the cohesive
ratification/integration amendment as `28c7f1c` after repeating the 50-test/255-subtest
verification, Ruff, packaged-schema parity and diff checks. No push. Prepared
[archetype-facet-integration-contract-audit-001](../whetstone_runs/archetype-facet-integration-contract-audit-001/audit-notes.md)
as one reviewer-only audit-change using the built-in buildability profile and proposed
Codex model gpt-5.6-sol. The notes name thirty exact source inputs, focused reviewer
questions and preservation boundaries. Awaiting explicit authorization for those inputs,
the notes, built-in profile context and generated copies; no nested reviewer invoked.

**Integration amendment bounded audit completed (2026-09-26):** The operator explicitly
approved the thirty-file inventory, notes, built-in buildability profile and generated
copies for gpt-5.6-sol. Ran one reviewer-only audit-change with that requested model
(recorded in audit_manifest.json), Codex CLI 0.155.0-alpha.16.4, timeout 600 seconds.
Result: needs_revision, boundary_preserved=false, zero blockers, two majors, one minor.
Verified the findings against the supplied source: concrete item-type eligibility on
fresh set is implicit rather than closed; replay authority is not mapped per write
command; first-page source-change/release failure lacks an exact outcome. The authority
finding accounts for the boundary flag; no physical-layout redesign was requested.

Recommended next action is a targeted manual spec/companion/fixture patch, then focused
recheck; no patch was applied by this audit. All thirty sources and notes remained
byte-identical to the launch hashes; source files match commit 28c7f1c. Manifest input
hashes and audit-brief hash were verified. Feedback's model self-label says gpt-5; the
executed CLI selection and audit manifest record the approved gpt-5.6-sol. No Editor,
convergence claim, runtime change, commit or push. Evidence:
[report](../whetstone_runs/archetype-facet-integration-contract-audit-001/change_audit/change_audit_report.md)
and [feedback](../whetstone_runs/archetype-facet-integration-contract-audit-001/change_audit/change_audit_feedback.json).

**Targeted integration manual patch (2026-09-26):** Addressed all three verified
findings in logical spec v0.7, the existing integration companion and pure vectors.
`fb_item_type_compatibility` now requires concrete item type in both pinned revision
sets for every fresh set, including same-value no-ops; incompatibility is wrong_item_type
at item_id. Remove, retained copy-forward and compatible replay remain exempt.
`fb_replay_authority_matrix` now maps all six writes to current receipt read authority,
same initiating account/subject and explicit nested disclosure checks, without renewed
write/admin/use rights. Original create has only changed replay; the other five cover
changed and no-op receipts. Foreign identity, revoked read and release-time revocation
have closed safe outcomes. `fb_first_page_release_race` now permits one snapshot build
and no internal retry: source-only first-page races are environment_failure locally /
access_changed on web; continuation races remain stale_cursor. Neither returns partial
results/cursors or writes durable evidence; authority and capacity checks take precedence.

Added the incompatible-item failure fixture and manifest entry, plus decision vectors
and test-only oracles for all three closures. Focused facet, trusted-web, implemented
declaration and agent-documentation checks passed **53 tests and 354 subtests**. These
are machine-contract checks, not persisted authorization, concurrency or delivery proof.
Ruff, packaged web-contract parity, **87** local Markdown file links and diff hygiene
also passed.
The ratified physical storage design, notification-continuity rules, runtime files,
implemented registries and prior audit artifacts remain unchanged. The pre-existing
backlog audit record is preserved. No runtime implementation, new Whetstone run,
commit or push; the prior audit verdict remains historical, not upgraded to a pass.

**Integration focused recheck prepared (2026-09-26):** Staged
[archetype-facet-integration-contract-audit-002](../whetstone_runs/archetype-facet-integration-contract-audit-002/audit-notes.md)
against checkpoint 4060e89, including manual patch 2256a90 and the create-only-changed
replay clarification. One reviewer-only audit-change is proposed with buildability
and Codex gpt-5.6-sol. The exact twenty-one-file inventory narrows review to the prior
three findings and directly introduced regressions; no runtime sources or physical
storage redesign are included. Awaiting explicit authorization for those inputs,
notes, built-in profile and generated copies. No nested reviewer has been invoked.

**Integration focused recheck completed (2026-09-26):** The operator approved the
exact twenty-one files, notes, built-in buildability profile and generated copies.
Ran one reviewer-only audit-change using Codex gpt-5.6-sol, timeout 600 seconds.
The app update relocated the bundled executable to Resources/codex-cli/bin/codex;
recorded CLI version 0.158.0-alpha.2.1. Both manifest and feedback identify the
approved model. Result: **pass**, **boundary_preserved=true**, zero blockers,
majors, minors or nits. No residual or patch-induced issue was reported for the
concrete item-type, six-write replay-authority or first-page race closures. Feedback
contains no separate per-finding narrative; closure is the bounded pass against the
explicit recheck questions, not additional individual reviewer attestations.

Verified all twenty-one inputs and notes remained byte-identical to launch hashes,
the exact manifest inventory and normalized hashes, and report/feedback brief hashes.
No source specification, contract, fixture or runtime changes; no Editor, convergence
claim, commit or push. This closes the focused integration review gate, not the
remaining runtime/persistence/authorization/concurrency acceptance tests. Evidence:
[report](../whetstone_runs/archetype-facet-integration-contract-audit-002/change_audit/change_audit_report.md)
and [feedback](../whetstone_runs/archetype-facet-integration-contract-audit-002/change_audit/change_audit_feedback.json).

**Implementation planning checkpoint (2026-09-26):** Updated the existing delivery
plan and opened SPINE-027–029 with concrete scope, dependencies, release fences and
FS-family acceptance. Next is the cohesive persistence/all-writer slice; command/work
and protected web integration follow. Removed the stale roadmap statement making
facets subordinate to the deferred resilience campaign. Preserved prior audit evidence
and the distinction between a clean review and unimplemented runtime proofs. No source
spec/contract/runtime changes, migration, reviewer run, commit or push in this update.
Planning verification: agent-documentation and implemented-declaration tests passed
**9 tests and 79 subtests**; **117** local Markdown file/heading links and diff hygiene
passed. These checks verify documentation alignment, not facet implementation.

**Facet-family diagnostic sweep prepared (2026-09-26):** At explicit operator request,
staged [archetype-facets-diagnostic-sweep-001](../whetstone_runs/archetype-facets-diagnostic-sweep-001/sweep-notes.md)
against checkpoint ddbb96c. It will review structural integrity, determinism and
operability once each using Codex gpt-5.6-sol on the same logical-spec seed plus
accepted storage and explicit dependency/machine-contract references. This is a
reviewer-only diagnostic, not another targeted recheck, Editor workflow or convergence
run. Accepted product/architecture boundaries are fixed; concrete inconsistencies may
be reported for manual consideration. Deferred resilience and other horizons stay out.

Prepared an exact thirty-four-source inventory, five run-control/seed files, source
hashes and supported configuration. Local validation passed: source checkpoint/seed
parity, exact reference inventory, the three-profile scheduler, disabled convergence
and a fail-closed unused Editor executable. Advisory configured context is about
0.7 MB / 177000 estimated tokens per pass; not actual model usage. Awaiting explicit
approval of the listed files, built-in reviewer/profile/rubric context and generated
copies. No reviewer, runtime changes, source-spec edits, commit or push occurred.

**Facet-family diagnostic completed (2026-09-26):** The operator explicitly approved
the thirty-four sources, five controls/seed files, built-in reviewer/profile/rubric
context and generated copies. Three reviewer-only passes completed with Codex
gpt-5.6-sol: structural integrity zero findings; determinism one blocker
fb_dry_run_response_contract; operability one major fb_operability_r3_001; no minors
or nits. Aggregate advice is run_bounded_synthesis, not authorization for an Editor.

Verified the dry-run conflict with the inherited command contract and local read-only
schema probes: supplied success, replay and failure fixtures reject dry_run=true.
The all-writer finding concerns a closed inventory and activation/precommit proof;
the storage contract already requires checks on every writer and SPINE-027 already
requires call-site inventory/coverage. Tighten that gate without a global readiness
scan or a physical-layout redesign. Runtime enumeration remains implementation work.
Recommended next step: targeted manual contract/fixture amendment and explicit writer
activation acceptance, then focused verification. No source patch has been applied.

All 39 approved inputs remained byte-identical, and each round used the same seed.
No Editor, source mutation, implementation, commit or push. All three CLI headers and
invocation telemetry record gpt-5.6-sol; structural/operability feedback self-label
gpt-5, a retained metadata discrepancy. CLI-reported total usage: **411324 tokens**,
without a cost or input/output/cache breakdown. This is neither convergence nor
runtime proof. Evidence: [sweep report](../whetstone_runs/archetype-facets-diagnostic-sweep-001/rounds/profile_sweep_report.md)
and [manual assessment](../whetstone_runs/archetype-facets-diagnostic-sweep-001/manual-assessment.md).

**Facet diagnostic manual amendment (2026-09-26):** At operator direction, logical
v0.8 now defines all six writes' dry-run branches, deterministic would-be identities,
no durable writes/sends, handler-level response markers and item-update preview
reconciliation=false with equivalence validation still required. Response/failure
schemas, the integration companion, golden previews and negative fixtures agree.
Storage Section 5.1 now requires a closed implementation-produced writer inventory,
transaction-owned allocation/finalization and negative bypass/parity proofs before
new-schema activation. The physical v1.0 layout is unchanged. Synthetic gate vectors
are not the production inventory or proof of SQLite enforcement. SPINE-027/028 carry
the corresponding real-ledger acceptance work. Verification: the focused facet,
trusted-web, implemented-declaration and agent-documentation suite passed **57 tests
and 416 subtests**; Ruff on both changed test modules, packaged-contract sync check,
140 local Markdown links and `git diff --check` passed. No new audit, runtime code,
schema migration, commit or push occurred. Pre-existing diagnostic tracking was preserved.

**Facet diagnostic amendment bounded recheck staged (2026-09-26):** Prepared
[archetype-facet-diagnostic-amendment-audit-001](../whetstone_runs/archetype-facet-diagnostic-amendment-audit-001/audit-notes.md)
against `57ca486`. One reviewer-only audit-change with the buildability profile and
gpt-5.6-sol will target fb_dry_run_response_contract and fb_operability_r3_001 plus
amendment-induced regressions. Exact outgoing scope: thirty-two listed inputs,
the notes, built-in profile context and generated copies. Local staging verifies
file existence, unique inventory, JSON syntax, tracked-source/checkpoint parity,
hashes and supported CLI options. Input-manifest.json is local control data only.
Awaiting explicit outbound approval; no reviewer invoked, source specifications
changed, runtime work, commit or push. This does not reopen a diagnostic sweep or
make a convergence claim; SPINE-027 remains unstarted.

**Facet diagnostic amendment bounded recheck completed (2026-09-26):** Following
explicit approval of the thirty-two listed inputs, notes, built-in buildability
profile and generated copies, audit-change completed using gpt-5.6-sol. Verdict:
**pass**; **0 blockers, 0 majors, 0 minors, 0 nits**; **boundary_preserved=true**.
The focused scope covered both diagnostic finding closures and direct amendment
regressions. No residual finding was reported; the empty feedback artifact supplies
no separate per-finding closure narrative. Treat this as a clean bounded recheck,
not convergence or executable migration/finalizer/preview proof.

Verified all 33 approved raw input hashes unchanged, exact outgoing inventory,
Whetstone-normalized hashes, and manifest model/profile. Whetstone normalizes trailing
blank lines for its notes hash; the raw notes bytes were not modified. Source specs
and runtime remain unchanged. SPINE-027 is the next implementation target once
authorized; no Editor, commit, push or implementation occurred in this audit.
Evidence: [audit report](../whetstone_runs/archetype-facet-diagnostic-amendment-audit-001/change_audit/change_audit_report.md),
[feedback](../whetstone_runs/archetype-facet-diagnostic-amendment-audit-001/change_audit/change_audit_feedback.json)
and [manifest](../whetstone_runs/archetype-facet-diagnostic-amendment-audit-001/change_audit/audit_manifest.json).

## Later horizons

These entries preserve roadmap intent. Their acceptance criteria describe the next
planning outcome; each needs decomposition before executable work is selected.

### SPINE-102 — Recurring-task event-end anchoring and operator ergonomics

**Status:** Deferred (2026-11-14, operator direction). Retain post-deployment
feedback only; other priorities take precedence. No specification, review,
implementation or deployment is selected by this entry.

**Observed friction:** Creating a pickup per class occurrence required translating
a 90-minute class into `offset_seconds=5400`, then a reminder 80 minutes after
class start into a ten-minute lead relative to task due (`-600`). Source discovery
needed multiple reads, and command-specific `create --help` exposed generic help.

**Candidates for later evaluation:**

- Native per-occurrence **event-end** anchoring, preserving end-relative intent
  through source moves, duration changes and occurrence overrides rather than
  permanently encoding start plus a fixed duration.
- A read-only builder accepting readable task/reminder offsets and an exact
  source-item selector, resolving pinned item/recurrence facts and returning a
  canonical request with an understandable preview. Natural-language interpretation
  stays with the agent; the builder performs deterministic normalization/discovery.
- Command-specific CLI help with required fields, examples and lifecycle semantics.
- Lower priority: an explicitly requested rule-commit plus initial bounded reconcile
  workflow. If pursued, distinguish one atomic initial page from all future task
  generation, work materialization or delivery; current authoring/generation
  separation remains intact.

**Before promotion:** Specify missing-end, all-day and per-occurrence end semantics,
duration-change freshness and compatibility/versioning. Preserve existing
start-relative rules, replay, bounded generation, independent task lifecycle,
notification routing/disclosure and durable attempt history. No inferred end time,
automatic enrollment, general workflow engine or maintenance fork is implied.

**Sources:** Operator feedback after recurring-task deployment;
[current recurring-task guide](RECURRING_RELATED_TASKS.md),
[logical contract](../specs/recurring-related-tasks.md), and
[completed R4 evidence](design-notes/recurring-related-task-r4-release.md).
**Reactivation:** Explicit operator selection only; this is not the next scheduled slice.

### SPINE-011 — Prepare notification-activated contextual advisories

The separately selected direct experiment is documented by completed SPINE-066 and
[its rough design](../specs/contextual-notification-experiment.md). It explores useful
or personable additions without governance and does not implement or ratify this
governed horizon. The existing advisory profile's requirements remain unchanged.

The narrow protection-amendment drafting task is completed separately as SPINE-017.
Its proposed decision and manual checklist do not close this horizon's remaining
native mapping, machine-contract, or implementation decisions.

**Status:** Needs decision. **Dependencies:** Confirm the roadmap's Version 1 pack
publication/proof prerequisite with its owning component before the advisory delivery
slice. The deferred resilience campaign is not a blanket prerequisite; the advisory
contract's own bounds and acceptance requirements still apply.

**Acceptance:** Review the current activation/fallback direction and settle immutable
definitions, privacy/context bounds, configurable budgets, silence permission,
selection/recovery races, evidence ownership, and cross-system contracts. Define
timing/race/replay fixtures and a bounded read-only proof routed through ordinary
notification delivery. Split contract and runtime work only after those choices are
settled; record the external pack dependency rather than assuming it is complete.

**Sources:** [Current advisory draft](../specs/contextual-advisories.md),
[autonomy exploration](design-notes/scheduled-agent-autonomy.md),
[advisory roadmap](IMPLEMENTATION_PLAN.md#future-horizon-notification-activated-contextual-advisories).

### SPINE-012 — Define workflow recipes and external observations

**Status:** Needs decision. **Dependencies:** SPINE-009 for canonical facet integration;
explicit external runner and pack ownership.

**Acceptance:** Separate volatile provenance/expiry-bearing observations from canonical
facets; define declarative recipe versions, deterministic plan/apply/verify behavior,
owner activation preferences, and authorization boundaries. Produce separate bounded
tasks for observations and recipes before implementation.

**Source:** [Facets and recipes horizon](IMPLEMENTATION_PLAN.md#future-horizon-archetype-facets-and-workflow-recipes).

### SPINE-013 — Select the next protected identity and admission slice

**Status:** Needs decision. **Dependencies:** A selected product need and enforcement
scope beyond the trusted web delivery.

**Acceptance:** Choose and bound the next protected feature, such as verified web
sign-in, recovery, protected executor/chat admission, or delivery mandates. Reconcile
its preserved draft, cross-component ownership, and qualification oracles before
creating implementation tasks. These features do not gate the current trusted GUI.

**Sources:** [Identity architecture](../specs/identity-and-access.md),
[enforcement draft](../specs/permission-enforcement-and-web-admission.md),
[OpenClaw admission](../specs/openclaw-admission.md).

### SPINE-014 — Triage the remaining deferred roadmap ideas

**Status:** Needs decision. **Dependencies:** An explicit selected use case.

**Acceptance:** When calendar/vendor projections, broader dashboards, governance
integration, or freeze-manifest promotion become a priority, create a bounded task
with component ownership, dependencies, and acceptance evidence. Preserve Tickerd's
runtime ownership and structured canonical ingest; those boundaries are not features
to implement in Spine.

**Source:** [Deferred roadmap](IMPLEMENTATION_PLAN.md#deferred-beyond-this-delivery).

## Deferred resilience, containment, and storage work

Deferred on 2026-09-13 at the operator's request. The operator is satisfied with the
resilience and containment achieved when the event-emission issues were fixed.
SPINE-004–007 and the related storage-lifecycle horizon SPINE-010 are retained for
later, with no assessment, implementation, or qualification work scheduled. Reactivate
only on explicit operator request. This changes work priority, not implemented safety
behavior or the verification required for a separately selected concrete change.

### SPINE-004 — Reconcile and finish the remaining containment slice

**Status:** Deferred (2026-09-13, operator direction). **Dependencies if reactivated:** Operator selection of a concrete containment
task; any gap assessment requires an explicit request. Resolve relevant draft
requirements before implementing uncovered behavior.

**Acceptance if reactivated:** Map current code and tests to the resilience containment requirements,
credit already implemented Tickerd admission, event bounds, storage stops, and durability
latching, and identify exact remaining work. Confirm the status of retry-budget
validation, the transitional dry-run ceiling, and storage readback; define bounded
implementation tasks and their failure oracles. Close those tasks with matching tests
and declarations before marking this item done.

**Sources:** [Resilience spec](../specs/operational-resilience.md),
[compatibility](../specs/compatibility.md),
[resilience roadmap](IMPLEMENTATION_PLAN.md#next-initiative-operational-resilience-and-boundedness).

### SPINE-005 — Specify and implement bounded failure recovery

**Status:** Deferred (2026-09-13, operator direction). **Dependencies if reactivated:** SPINE-004 for delivery ordering;
accepted recovery semantics before runtime work.

**Acceptance if reactivated:** Settle poison-item isolation, bounded backoff/circuit breaking and
retry exhaustion, in-progress lease recovery, and ambiguous external outcomes. Add
the required decision, ontology/migration changes, readback, and operator workflow;
split implementation into bounded tasks with crash/replay/failure tests. Preserve
durable attempt evidence and prove recovery does not silently duplicate effects.

**Source:** [Resilience spec](../specs/operational-resilience.md).

### SPINE-006 — Deliver bounded traversal and continuation

**Status:** Deferred (2026-09-13, operator direction). **Dependencies if reactivated:** SPINE-004 and SPINE-005 for delivery
ordering; settle traversal and budget contracts before runtime work.

**Acceptance if reactivated:** Specify and implement fair keyset traversal for automatic discovery,
continuation-complete notification materialization, bounded agenda/readback, and core
request/text/collection/expansion budgets. Split by executable boundary and retain
large-ledger, continuation, fairness, and overflow evidence.

**Source:** [Resilience spec](../specs/operational-resilience.md).

### SPINE-007 — Qualify operational resilience

**Status:** Deferred (2026-09-13, operator direction). **Dependencies if reactivated:** SPINE-004–006.

**Acceptance if reactivated:** Run the required idle, persistent backlog, provider outage, crash,
timezone-data, WAL, disk-pressure, and large-ledger campaigns against exact release
versions. Record bounded resource behavior, recovery outcomes, and remaining gaps;
claim conformance only for requirements exercised by retained evidence.

**Source:** [Resilience qualification requirements](../specs/operational-resilience.md).

### SPINE-010 — Establish the ledger storage lifecycle

**Status:** Deferred (2026-09-13, operator direction). **Dependencies if reactivated:** SPINE-004 storage readback; post-fix
staging growth evidence before choosing retention behavior.

**Acceptance if reactivated:** Establish a measured growth baseline; classify durable fact families;
settle replay retention; specify verified archival/compaction, manifests, restore,
budgets, and stop conditions. Create bounded delivery tasks. Storage pressure alone
never authorizes deletion of canonical evidence.

**Source:** [Storage lifecycle horizon](IMPLEMENTATION_PLAN.md#future-horizon-bounded-ledger-storage-lifecycle).

## Completed

### SPINE-114 — Atomic trusted-local schedule ownership

**Done.** Runtime 0.18.0 on schema 26 adds the [owned local envelope](../specs/schedule-create.md#owned-local-schedules)
for v2–v6 and builder output, actor and ledger-bound owner admission, shared
epoch and calendar propagation, replay evidence and current owner readback.
[Disposable CLI and calendar checks](../tests/test_owned_schedule.py) and
[guarded timezone checks](../tests/test_subject_timezone_cli.py) cover two
scoped accounts, independent routing, rollback during indexing, retries and
deep verification. 246 focused tests passed with compatible Tickerd 0.2.0.
Five broader migration and query-plan failures reproduced on base 7168f68.
Anchor instructions and rollout checks prepared separately. Deployment pending.

### SPINE-104 — Preview and capture one staging reminder without delivery

**Status:** Included in Spine 0.14.0 (2026-11-21), schema 21 unchanged; staging
installation and actual capture are separate, not run. **Scope:** Trusted-local `spine-enrichment-pilot` only:
private exact-request preview, explicit digest approval and owner signoff,
once-only no-tools capture on an eligible subject-owned event reminder, and
local readback. No normal command/web/worker activation, ledger migration,
canonical writes or delivery change. **Contract and operations:**
[Trusted-local staging capture pilot](../specs/notification-enrichment-delivery.md#trusted-local-staging-capture-pilot)
and [operator steps](NOTIFICATION_ENRICHMENT_DELIVERY.md#trusted-local-staging-pilot).
**Evidence:** [Offline pilot tests](../tests/test_enrichment_pilot.py) use
disposable ledgers, an independent Impetus worker with mock transport, and
refusal/replay/isolation checks. The local wheel installs the entrypoint and
packaged schema without an editable checkout. **Activation gate:** Verify the
staging ledger and released build; obtain Impetus owner real-source/retention
signoff and the operator's exact private preview approval before any handoff.
**Local review follow-up (2026-11-22):** Implemented `preview-local` for
provider-independent disclosure review, verified with a disposable reminder.
It has no approval digest, never enters the capture store or starts Impetus,
and is not in the deployed 0.14.0 checkout. Existing capture gates are unchanged.

### SPINE-103 — Approve attached location fields without an airport allowlist

**Status:** Done locally (2026-11-19), runtime 0.13.0/schema 21; not deployed.
**Scope:** Exact item-owner, field, definition, use and destination approval with
the same trust in attached locations as the ordinary renderer. Preserve explicit
v1 grants and stored attempt history; allow shared profile/definition catalogs
without transferring item ownership. No implicit pack authorization.
**Contract:** [Attached-field disclosures](../specs/notification-rendering-integration.md#attached-field-disclosures).
**Evidence:** [Delivery regressions](../tests/test_rendering_delivery.py) exercise
shared default application, new airports, label-only output, scope denials,
missing detail, revocation, replay and versioned readback. [Release checks](../tests/test_rendering_release.py)
cover CLI and atomic upgrade of a populated schema-20 ledger with exact-location
grants and attempts, including fault rollback. Focused scheduler, package/wheel,
contract and migration verification passed. The broad regression matrix has seven
historical byte-witness fixture mismatches in this environment; an archive of
unchanged `3e65ef0` reproduced the exact observed witness hashes. The historical
fixtures were left unchanged. Verification used disposable ledgers only.
**Audit follow-up (2026-11-19):** Applied the four confirmed findings from
`attached-field-disclosure-release-audit-001` locally: version-specific
location rules, fresh lookup and revoked-grant error consistency, and the
v2 revocation record invariant. The shared-schema digest finding was not
reproduced; the audited artifacts and digest were left intact. The focused
`attached-field-disclosure-release-audit-002` recheck passed with boundary
preserved and no findings. The corrections are packaged as 0.13.1 on schema 21;
existing grants and historical evidence require no additional migration.

### SPINE-074 — Implement opt-in enriched reminder delivery offline

**Status:** Done locally — implemented and qualified offline, selected for the
operator-authorized local checkpoint (2026-11-06, Codex); not activated.
Operator-selected end-to-end implementation, treating useful
enrichment as the chosen capability. The [contract](../specs/notification-enrichment-delivery.md)
and [operations](NOTIFICATION_ENRICHMENT_DELIVERY.md) supersede SPINE-073's larger
capture-pilot architecture for this slice. Its standalone registry, format-3 and
seven-day purge are not prerequisites. Preserve that proposal as historical design.
**Implemented:** Exact owned timed/non-recurring event/work enrollment, whole-context
approval digest (including prose and derived reminder offset), read-only existing
source, explicitly initialized profile-marked format-2 capture store and existing
mandatory-count independent Impetus execution. Persist one immutable content choice
and private composed envelope, recheck consent/source/evidence at the canonical
attempt gate, and send at most one logical reminder with a validated suffix.
No-addition, unavailable/failed/uncertain/stale/late research, overlong composition,
revoked consent or unavailable private evidence use ordinary delivery. No late
upgrade or repeat research. Normal delivery retries keep the gateway key; actual
provider duplicate suppression remains gateway-owned.
**Evidence model:** New closed config/choice/outbound/evidence shapes and byte pins
match source/package resources. Additive `spine.openclaw.outbound.v3` separates the
ordinary rendering hash from composed-body hash. Ordinary canonical rendering rows
remain honest; private `delivery_evidence` recomputes the canonical attempt hash and
reports its actual status/provider reference. Unused prepared evidence after ordinary
fallback is not an attempted enriched message. Captures retain selected=false/sent=false.
No canonical migration, new registered CLI/HTTP capability, release or Tickerd pin;
optional library/worker injection is disabled by default.
**Unchanged owner boundary:** Verified independent Impetus HEAD
`5ff3c0c4530fe07e81cc9067eddadd967a90acc4`, complete corrected schema SHA-256
`bf3d132392c41ab21e9f7bf44f765aa79799a8dd41f8666d1d39ad646c442c4b`, interface
`contextual-notification-experiment` / `impetus.openai.v1`. Mandatory count ordinal
1, generation ordinal 2, zero tools; original insertion-order configuration encoding,
20-second and 512-byte bounds and all existing execution/usage/reference checks remain.
**Offline verification:** Python 3.14.6; disposable ledgers/stores, fake clocks,
independent mocked Impetus subprocess and fake notification senders only. Source
export/research leave canonical source unchanged and create zero send attempts;
fake delivery asserts the ordinary rendering and canonical started attempt exist
before its sender runs. Eighteen new tests cover addendum/no-addition/count failure,
late/first-late observation, ordinary choice blocking research, consent/source drift,
transaction-gate races, private-store/receipt loss, credential/config-free restart
readback, no late second message, stable retry keys, exact disclosure, oversized
composition, read-only/profile boundaries, immutable evidence and contract parity.
Final focused capture/delivery/reminder/worker regressions: **140 passed, 59 subtests
(27.41 seconds; 27.623 seconds wall)**. Full documented unittest: **1,257 tests,
no skips (292.102 seconds; 292.714 wall)**.
Full pytest: **1,296 passed, 1,933 subtests, no skips, one known warning
(293.85 seconds; 294.355 wall)**. Final exact-context preview refinement
and stronger config-free readback fixture were followed by the focused rerun above,
**18 targeted tests (5.63 seconds; 5.963 wall)** and installed checks below.
**Installed qualification:** Succeeded offline with existing sibling Threshold
setuptools, without downloading/installing dependencies. Built own wheel from an
isolated source copy, installed only that wheel into a fresh noneditable runtime,
exposed existing validation dependencies without their editable path hooks, and
ran from external copied tests under `python -I`. Asserted Spine module/resource
origins inside the installed prefix, all installed source/resource bytes matching
the reviewed copy, and checkout source absent from import paths. **56 tests,
no skips (17.681 seconds; build/install/test 20.319 wall)**, followed by **18 final
installed tests (5.268 seconds; 5.519 wall)** with the strengthened readback fixture.
Wheel SHA-256: `1734a3a6211accbc21a971512d5970cc0f51194886a0314582f0acda5148faf5`.
Artifacts/logs are disposable local scratch, not a published release or real-trial record.
**Repository checks:** Repository-wide Ruff, compilation of src/tests/examples/scripts,
all five contract sync checks plus two documentation build tests (0.597 seconds
combined), 360 local documentation link targets and tracked/untracked diff hygiene
pass. Final compilation took 0.203 seconds; repository-wide Ruff took 0.072 seconds
and passed again after final edits. Strict configured core/ledger
mypy remains **36 pre-existing errors in 10 files (52 checked; 1.100 seconds)**;
all ten files are byte-identical to HEAD. The known synthetic serialization-deadline
`capacity_exceeded` ignored trace also recurred in full unittest; it is not a new
failed assertion or part of this change. No typing/timeout repair is included.
The build harness and connected tests were enabled with existing tooling and the
independent sibling, so these checks have no missing-setuptools or missing-owner skip.
**Development corrections, separate from repository issues:** Initial new-test
fixtures used a float where delivery requires a datetime; corrected before passing
runs. An unclosed scratch-store initializer was fixed; warning-free targeted reruns
pass. The initial focused command named a nonexistent test file and ran no tests;
the corrected/final 140-test commands above pass. A scratch preservation script
initially assumed every source fixture was packaged; corrected to compare the
actual packaged closure. No test weakening or pre-existing issue repair is included.
**Commands** (from repository root; `$RUN` is disposable validation scratch):

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:tests \
  IMPETUS_SRC="$PWD/../impetus/src" \
  SPINE_WHEEL_BUILD_PYTHON="$PWD/../threshold/.venv/bin/python" \
  .venv/bin/python -m unittest discover -s tests
# Same environment for pytest; existing provider credential variables removed.
.venv/bin/python -m pytest -o addopts='' -p no:cacheprovider -q tests
.venv/bin/python -m pytest -o addopts='' -p no:cacheprovider -q \
  tests/test_enrichment_delivery.py tests/test_contextual_live.py \
  tests/test_contextual_live_contract.py tests/test_contextual_experiment.py \
  tests/test_contextual_experiment_contract.py tests/test_rendering_delivery.py \
  tests/test_openclaw_adapter.py tests/test_openclaw_gateway_sender.py \
  tests/test_side_effects_adapter.py tests/test_worker.py
.venv/bin/ruff check . --no-cache
.venv/bin/mypy --cache-dir "$RUN/mypy-cache"
PYTHONPYCACHEPREFIX="$RUN/pycache" .venv/bin/python -m compileall -q src tests examples scripts
# Each script run with --check: sync_web_contracts.py, sync_facet_web_contracts.py,
# sync_rendering_contracts.py, sync_revision_readback_contracts.py, sync_people_contracts.py.
node --test docs/site/build-pages.test.mjs
# Isolated source copy at $RUN/wheel-final/wheel-source; no checkout editable install:
../threshold/.venv/bin/python -m pip --isolated wheel --no-index --no-deps \
  --no-build-isolation --no-cache-dir --disable-pip-version-check \
  --wheel-dir "$RUN/wheel-final/wheels" "$RUN/wheel-final/wheel-source"
# Fresh venv --without-pip, own wheel only: existing pip --python <runtime/python>
# install --no-index --no-deps; runtime python -I runs 56 copied contextual/enrichment
# tests, then the 18 final enrichment tests; all independent worker providers mocked.
git diff --check
```

**Preservation/remaining boundary:** The initial AGENTS.md guidance edit is unchanged;
SPINE-073 design/tracking is retained with explicit supersession labels. Existing
Impetus tracked/untracked files are byte-identical; no Impetus edit. At completion
of validation, HEAD/index were unchanged, with no staging/commit/push/cleanup.
The operator subsequently authorized this bounded local checkpoint, including the
supporting superseded SPINE-073 design/history and excluding AGENTS.md guidance.
Source/package bytes still match the qualified wheel; reuse the completed checks
and verify the staged diff/hygiene without repeating unchanged runtime tests.
No real ledger, credential, provider,
network, actual notification, feature activation or deployment was accessed.
Next: agree the actual reminder/owner,
exact disclosure, continuous private state/retention, provider account/configuration
and one-message authorization before a real invocation/send. No additional usefulness
pilot or broad deferred resilience campaign is required by this slice.

### SPINE-073 — Design one real-reminder capture pilot

**Subsequent selection:** SPINE-074 supersedes this architecture for the implemented
enriched-delivery slice. The draft and evidence below remain historical; registry,
format-3 and seven-day purge proposals are not selected implementation requirements.

**Status:** Done — draft design delivered (2026-11-06, Codex), selected on
2026-11-05 after checkpoint `726b14a`; not ratified, implemented or activated.
Define one explicitly opted-in non-sensitive event/reminder
on an existing ledger, minimized reviewed disclosure, opportunity/store continuity,
retention and credential-free capture/readback. Ordinary delivery stays independent;
generated output remains selected=false/sent=false.
**Scope:** Draft specification and review/implementation plan only. Inspect source,
contracts and owner documentation, not real ledger contents. Preserve AGENTS.md
and Impetus edits. No runtime/schema implementation, actual pilot enrollment,
credential access, provider call, notification, deployment, dependency installation,
external handoff/review, commit or push is authorized.
**Acceptance:** Explicit first-pilot eligibility, consent/egress and ordinary-prose
rules, stable identity and launch-once state transitions, source/freshness and
normal-delivery independence, retention/access assumptions, existing-wire assessment,
offline acceptance oracles and prerequisites for a separately authorized real trial.
**Delivery and decisions:** [Draft specification](../specs/contextual-notification-real-capture-pilot.md)
and [operator/implementation plan with prepared owner handoff](CONTEXTUAL_NOTIFICATION_REAL_CAPTURE_PILOT.md).
One owned non-sensitive non-recurring timed event, one exact materialized
opportunity and local exact-byte consent. Default empty facets; optional at most
four approved primitive fields from one revision, including model-visible facet
revision IDs. Refuse primary-location/detail-bearing ordinary prose rather than
leaking excluded fields through rendering. Use a separate read-only source adapter,
persistent enrollment registry/authoritative one-way launch marker and proposed
format-3 private content; preserve synthetic formats 1/2 and work-ID derivation.
Separate content freshness, ordinary eligibility and retained execution: normal
delivery may proceed/write its own attempts without pilot writes or generated text.
Readback is credential-free and payload display requires retained-review consent.
Propose seven days for source-bearing content copies, then owner-agreed retirement
with longer-lived continuity/accounting metadata and no released unknown liability.
These are proposed choices for review; actual source/actor/provider/payload approval
and the future closed machine contracts are not supplied by this design.
**Owner boundary:** The complete existing wire appears reusable. Real-data scope,
retention/closeout and surviving owner accounting need explicit Impetus confirmation
even if its schema/version do not change. The plan contains the exact bounded owner
questions; nothing has been sent and no owner agreement is claimed. This corrects
the earlier suggestion that a handoff would only be needed for a wire change.
No general deferred resilience/storage campaign is selected.
**Design verification:** Complete corrected owner schema, Spine source copy and
package resource match SHA-256
`bf3d132392c41ab21e9f7bf44f765aa79799a8dd41f8666d1d39ad646c442c4b`, owner HEAD
`5ff3c0c4530fe07e81cc9067eddadd967a90acc4`. A wholly fictional existing-wire request
with a non-synthetic-prefixed namespace and primitive facet context passes the
complete Draft 2020-12 request schema plus independent owner semantic validation
(0.076s); this establishes shape compatibility only, not authority or real-data
qualification. Prepared 16 explicitly unexecuted implementation oracles covering
consent, prose/fields, identity, continuity, concurrency/crash prefixes, count/late
facts, microsecond timing, source/revocation drift, credential-free readback,
ordinary delivery, retention and format compatibility. Reviewed state transitions
have no path from closed/unresolved work back to provider entry.
Documentation packaging passes both existing tests (114.284ms runner, 0.270s wall),
local file links and diff whitespace pass. Runtime/full regression/installed-wheel
checks were not rerun for this design-only change; no executable or machine
contract bytes changed. Exact fictional assessment and preservation evidence are
retained in external scratch storage, not runtime/source-data artifacts in Git.
**Preservation and next action:** Seven Markdown files are new/updated, with
README/spec index and the existing synthetic contract pointing at the separate
draft. AGENTS.md, source/tests/contracts/resources, HEAD/index and the entire
Impetus checkout including its pre-existing edits are unchanged. No real ledger,
credential, provider, notification, dependency acquisition, staging, commit, push,
deployment or external review/handoff was accessed/performed. Next review the
Spine choices and take the prepared scope/retention questions to Impetus, then
separately select machine-contract/vector codification and offline implementation.
Real enrollment/preview/disclosure and any invocation remain separately authorized.

### SPINE-072 — Preserve live capture observation precision

**Status:** Done locally (2026-11-05, Codex), selected for the operator-authorized
checkpoint below; operator-selected fix for the
SPINE-071 same-second capture issue. Preserve subsecond precision for live
invoke/readback clock observations; do not change deterministic formatting,
original request bytes, launch-once semantics, historical trial records or
cutoff/freshness requirements. Add offline same-second and cutoff-edge
regressions with fake clocks/providers and disposable ledgers only.
**Scope:** Narrow Spine consumer correction, specifications/operations and
recorded verification. Preserve all existing edits and Impetus. No credentials,
network, paid trial, real source ledger, notification, dependency acquisition,
commit, push, deployment or feature activation.
**Implementation and compatibility:** The live service has a private observation
formatter that normalizes the injected/default datetime to UTC without dropping
fractions. Only post-invoke and implicit readback observations use it; explicit
caller-supplied strings retain their exact precision. The existing completion,
cutoff and freshness comparisons are unchanged, with no tolerance added. Whole-
second observations retain their old encoding. The deterministic formatter,
export/prelaunch formatting, original bytes, format-2 storage, schema/resources,
wire/capture v1 declarations, canonical schema 19 and package 0.11.2 are unchanged.
No migration, re-export or rewriting of historical captures is required.
**Regression evidence:** Both new test methods fail against the old consumer
(five failures in 1.057s / 1.239s wall). Fake provider completion at `.278Z` and
observation at `.278123Z` then pass on original invoke and reopened credential-free
readback after the correction. Tests preserve source data, request bytes and the
launch marker, with no selected/sent capture or repeated generation. Boundary
subtests check one microsecond before completion, exact completion, one microsecond
before cutoff, exact cutoff and one microsecond after cutoff. Explicit coarse
caller observations remain conservative rather than being reinterpreted.
**Verification:** Full documented unittest completes 1,239 tests in 284.561s
(285.336s wall): 1,238 passed and one environment-related wheel check skipped.
The harness had resolved the prepared builder's Python symlink to its base
interpreter, losing the existing setuptools environment. The single skipped
revision-readback wheel/CLI/schema check then passes independently with the
unresolved prepared-venv interpreter path (3.562s / 3.773s wall); no coverage
remains blocked. No dependency installation was needed. The existing ignored
serialization-deadline trace exception appears in its passing timeout test.
Focused live/deterministic/reminder pytest passes 99 tests
and 85 subtests (20.26s / 20.551s wall). Isolated installed-wheel capture/contracts
pass all 38 tests with no skips (12.393s / 12.565s wall), including both new methods.
Repository Ruff passes (0.318s), compilation of `src tests examples scripts` passes
with external bytecode (0.774s), docs packaging passes both tests (0.344s wall),
and all five contract sync checks pass (web 0.126s, facet-web 0.158s, rendering
0.088s, revision-readback 0.068s, people 0.104s). All 311 affected local documentation
file targets resolve. Full pytest was not repeated: the documented full unittest
run plus the focused pytest and installed capture checks exercise this correction.
**Known issues:** Strict configured core/ledger mypy still reports the same
36 pre-existing errors in ten files, 52 checked (1.381s wall). All ten diagnostic
owners are byte-identical to HEAD; no repair or suppression is included. The
previous synthetic deadline-trace warning is outside this correction.
**Installed package:** Built the own noneditable 0.11.2 wheel offline with the
existing prepared Threshold setuptools environment (1.322s); installed only that
wheel into a fresh venv with `--no-index --no-deps` (1.026s). Existing validation
dependencies are exposed through a plain dependency-directory `.pth`; editable
loader files are not loaded. `python -I` asserts installed-prefix modules/resources,
with checkout `src` absent, then runs unchanged copied tests from the external
test directory against the independent mocked Impetus subprocess. Package code/
resources are byte-compared with the reviewed source. Wheel SHA-256:
`66ddf099d4972faa3520c898dd35ed612040f7254c1aed239772ae4665260c37`.
Initial scratch preparation incorrectly expected a LICENSE file, leaving the
first scratch build without `src`; another harness pass lacked a source resource
comparison mirror (one installed-test error). Both were external harness setup
errors, corrected only in scratch storage. Final build and all 38 installed checks
pass; failed logs are retained separately and no repository build fix was needed.
**Commands and preservation:** All tests used disposable stores, fake clocks/
providers and a credential-stripped environment with `PYTHONDONTWRITEBYTECODE=1`,
`TMPDIR="$RUN/tmp"`, `PYTHONPATH=src:tests` and `IMPETUS_SRC="$PWD/../impetus/src"`.
`RUN` is fresh external scratch storage holding exact command/exit/duration logs,
reviewed source/test hashes, wheel, isolated runtime and preservation manifests.
The focused command is listed in the operations note; it now includes the two
new test methods. The full run originally saw the resolved base interpreter;
the single-check rerun below uses the corrected builder setting, preserving its
venv path:

```sh
.venv/bin/python -m unittest discover -s tests -v
SPINE_WHEEL_BUILD_PYTHON="$PWD/../threshold/.venv/bin/python" \
.venv/bin/python -m unittest \
  tests.test_facet_schema_revision_readback.FacetSchemaRevisionReadbackTests.test_installed_wheel_public_cli_and_exact_local_schema_closure -v
.venv/bin/ruff check . --no-cache
.venv/bin/mypy --strict --no-incremental --cache-dir "$RUN/mypy-cache" src/spine/core src/spine/ledger
for family in web facet_web rendering revision_readback people; do
  .venv/bin/python "scripts/sync_${family}_contracts.py" --check
done
PYTHONPYCACHEPREFIX="$RUN/bytecode" .venv/bin/python -m compileall -q src tests examples scripts
node --test docs/site/build-pages.test.mjs
../threshold/.venv/bin/python -m pip --isolated wheel --no-index --no-deps \
  --no-build-isolation --no-cache-dir --disable-pip-version-check \
  -w "$RUN/wheels-reviewed" "$RUN/wheel-source-reviewed"
.venv/bin/python -m venv --without-pip "$RUN/runtime"
.venv/bin/python -m pip --isolated --python "$RUN/runtime/bin/python" install \
  --no-index --no-deps --no-cache-dir --disable-pip-version-check \
  "$RUN/wheels-reviewed/spine_ledger-0.11.2-py3-none-any.whl"
"$RUN/runtime/bin/python" -I "$RUN/installed-checks/qualify.py"
git diff --check
```

Only the live consumer and its existing test module change executable bytes.
Pre-existing documentation edits are preserved with scoped follow-up updates.
AGENTS.md, the entire Impetus checkout and all retained SPINE-071 trial-evidence
bytes remain unchanged. No original trial read/recovery/invocation was performed,
and no credentials or live provider were accessed. At fix verification, the index
and HEAD remained unchanged and no commit or push had been made.

**Checkpoint authorization (2026-11-05):** The operator requested the local
checkpoint after completed validation. Include the SPINE-072 precision correction,
two offline regressions and supporting specification; SPINE-070 preparation and
SPINE-071 trial review; and their directly supporting README, operations, delivery
history and backlog evidence. All executable/test bytes match the validated
snapshot, so reuse completed regression/installed-wheel evidence and perform
staged scope/content/whitespace checks. Exclude the unrelated AGENTS.md guidance,
preserve all retained external trial/scratch artifacts, and leave Impetus unchanged.
This authorizes only the focused local commit, not a push, deployment, further
provider invocation, notification or feature activation.

### SPINE-071 — Run one synthetic provider capture through Spine

**Status:** Done locally with the observation-precision limitation below
(2026-11-04, Codex). The operator's “OK proceed” after
the completed SPINE-070 plan authorizes its one original synthetic invocation:
one count, at most one generation, zero tools/retries/notifications, retained
credential-free readback. Candidate revision and USD 0.004584 local admission
remain exactly as reviewed; the counting allowance is not a verified fee or
guaranteed upstream billing cap. No second opportunity follows uncertain work.
**Preflight:** Current official model/pricing pages were opened on 2026-11-04;
published Standard short-input base rates remain USD 0.10 input / USD 0.50
output per million, below configured conservative USD 0.40 / USD 0.60. The
counting guide does not establish a fee. Prior owner trial supplies historical
access evidence; current account access/final charges are not inferred from it.
The documented worker-owned credential file passes metadata-only ownership/
permissions checks; the worker alone may read its contents on original entry.
Exact reviewed recipe and all owner/source/package schema pins match. Runtime,
tests, contracts and both checkpoints are unchanged; existing edits are preserved.
**Scope:** Execute the [single-trial plan](CONTEXTUAL_NOTIFICATION_SINGLE_TRIAL_PLAN.md),
retain original bytes/bindings/marker, classify the actual result, read it without
credentials, verify unchanged source and zero notification attempts. No source
repair, Impetus edits, dependency acquisition, commit, push or deployment.
**Outcome:** [Trial review](CONTEXTUAL_NOTIFICATION_SINGLE_TRIAL_REVIEW.md).
One actual count and one generation succeeded with no_addition in **4.422s**
(**4.935s** including fresh preparation, invocation and immediate readback).
Count and generation input tokens match at **244**; output **92**, total **336**,
including **48** reasoning tokens within output. At configured conservative rates,
generation usage is **USD 0.0001528**; remaining generation reserve **USD 0.0034312**
plus unknown counting contingency **USD 0.001** retains the original **USD 0.004584**
admission. Computed usage is not an invoice. One owner run and the launch marker
remain retained; no counting, generation or notification was repeated.
**Newly observed limitation:** Invoke capture and immediate readback both observed
`2026-11-03T23:58:39Z`, while owner completion was `23:58:39.278Z`. Spine's
seconds-only observation formatter conservatively made usability=false. An actual
credential-free read at `23:58:56Z`, before cutoff `2026-11-04T00:00:34Z`, retained
the same execution and correctly made usability=true. All three original records
remain selected=false/sent=false. This is a same-second timestamp precision issue
in the checkpointed code, distinct from provider failure, stale source and the
previously recorded mypy/deadline-test issues. No source fix was made.
**Post-run verification:** Passed complete request/read/response schema and
consumer semantic checks, both stores' exact request bytes/digest, immutable
bindings/marker, one run/two operations, count/body ordinal and digest linkage,
config/prompt/model identity, token arithmetic, usage/reserve conservation, unchanged
canonical-source logical dump and zero `side_effect_attempts` (0.194s wall).
An additional independent credential-free CLI read matched the execution and
left owner state unchanged. The later Spine readback took 0.206s wall and did
not reopen provider configuration or credentials. Original request SHA-256:
`105081cf36f52503d679756d12b1bc4a330f4260e8873f67e252d4b9074c3980`.
Exact recipe, single-entry wrapper, authorization/prelaunch manifests, source/
sidecar/worker stores, all capture JSON, independent readback and verification
report are preserved together outside both checkouts. The wrapper refuses any
new invocation when its trial directory exists; reruns can only read.
**Commands:** The reviewed plan's `prepare`, `invoke` and `read` operations were
orchestrated once by the external single-entry wrapper using the existing Spine
interpreter and actual independent Impetus CLI. The original invocation received
ordinary sandbox network approval; only Impetus opened its existing credential
file. Later reads used the plan's `env -i ... trial_driver.py read` command and
an independent `python -m impetus --state <trial>/worker read` with the stored
`read.json`, no credential/live/configuration flags. No secret or resolved locator
was printed or retained in capture/report evidence.
Documentation packaging passed both tests (107.861ms runner); 311 local
documentation file targets, exact recipe parity, diff hygiene and final
preservation checks passed. The external single-entry wrapper passed Ruff before
execution. All six changed files are documentation; AGENTS.md and all Impetus
files remain byte-identical to the pre-trial snapshots, with HEAD unchanged and
the index empty.
**Qualification limit and next action:** The authorized one-case trial is
complete; general immediate-capture qualification retains the precision issue.
This proves neither live addendum usefulness, live failure/restart behavior,
real-reminder disclosure, final billing nor generated delivery. Next consider a
separately selected observation-precision fix with an offline same-second
completion regression; no additional paid trial is needed to reproduce it.
Executable bytes are unchanged, so full regression/wheel suites were not repeated;
SPINE-069 retains that evidence. No commit, push, deployment, dependency acquisition,
real-ledger access or notification occurred. Prior documentation and AGENTS.md
edits are preserved; Impetus checkout is unchanged.

### SPINE-070 — Prepare one synthetic real-provider capture trial

**Status:** Done locally (2026-11-04, Codex), offline preparation only. The
operator selected this concrete preparation following the SPINE-069 checkpoint
`1f7947d`; at preparation completion provider execution and account/tariff
qualification awaited separate resolution and authorization. The later selected
single trial is recorded separately in SPINE-071 above.
**Scope:** Review the carried-forward Impetus candidate, exact synthetic export,
fresh store/namespace layout, launcher and credential-free readback recipe,
admission arithmetic, acceptance criteria and remaining account/tariff assumptions.
Use existing tooling, disposable synthetic stores and mocked transports only.
Preserve AGENTS.md and all Impetus edits. No source/contract changes, credential
access, network, dependency acquisition, notification, commit or deployment.
**Acceptance:** A concrete reviewable trial plan with checked offline recipes,
exact pins and exposure, explicit limits and the separate authorization needed
before a single count plus at most one generation. Preparation completion does
not claim that the live trial or account qualification succeeded.
**Delivery:** [Single-trial plan](CONTEXTUAL_NOTIFICATION_SINGLE_TRIAL_PLAN.md)
includes the exact synthetic review request/digest, non-secret candidate bytes
and insertion-order revision, all pins, local admission arithmetic, checked
preparation/invocation/readback recipe, fresh store/namespace layout, evidence and
acceptance criteria, and the precise separate execution authorization. Operations
and delivery history link it. Source specifications/contracts remain unchanged.
**Candidate and limitations:** Carry forward the exact Impetus checkpoint
candidate `examples/openai-gpt-6-luna.candidate.json`, raw SHA-256
`6e93379ed73a5dafccafdd7286e6aed126203eb01ee466c1b6ffa051bdaba2be`;
configuration revision
`openai.responses.v1:88ad7139cd591f01ceb017b46b491525554aa377be257aa2c64434dd6cdb8e12`.
One count plus at most one generation, gpt-6-luna/low, 8,192 input/512 output
tokens, zero tools/retries. Generation reserves 3,584,000 nanodollars plus an
unknown counting contingency of 1,000,000: **USD 0.004584 local admission**.
This is conditional accounting, not a guaranteed upstream billing cap. The
owner's locally edited prior-trial notes are dated evidence, not new verification
of account access/terms, current prices or counting charges. No network refresh
or private prior-trial store inspection was performed. The mutable alias and
counting allowance remain explicit operator decisions before execution.

**Offline verification:**

| Check | Result | Duration |
| --- | --- | --- |
| Unmodified preparation recipe, clean environment | Fresh synthetic ledger/format-2 export/independent worker initialization; marker remains zero; zero attempts | 0.470s |
| Final reviewed recipe: context addendum | Mocked invoke, actual owner CLI readback, repeated Spine run reads only | 0.602s |
| Final reviewed recipe: no_addition | Same retained two-call execution across read/replay | 0.568s |
| Final reviewed recipe: late generation | Failed/unusable; schema-valid observation references generation ordinal 2 | 0.517s |
| Final reviewed recipe: lost response | Missing invoke execution recovered by readback; repeated run reads only | 0.508s |
| Complete live contract/resource/vector suite | All 4 test methods passed; no skips | 0.032s / 0.194s wall |
| Documentation packaging | Both tests passed; no skips | 112.068ms runner |
| Extracted recipe AST/Ruff, 248 local documentation file targets and diff hygiene | Passed | Routine checks |

The four recipe rehearsals use fake clocks, the existing independent mocked
Impetus subprocess fixture and disposable stores. Parent and fixture socket
creation are forbidden. An explicit fake locator is never opened; the fixture
uses its fixed fake key. Read/replay uses the unmodified independent owner CLI
with an allowlisted environment and no credentials/live/configuration flags.
Each rehearsal retains three captures and exactly two operation records; source
dump checks and zero notification attempts pass. Guarded parent reads prove that
read/replay never open the provider configuration file. An additional owner-only
offline projection check uses a fake key and forbidden transport to construct
the review count/generation bodies, confirming exact input projection, matching
configuration revision and 4,584,000-nanodollar reservation with zero provider I/O.
Body byte counts/digests and the exact request are recorded in the plan. External
temporary evidence retains the extracted final recipe, request/bindings/stores,
projection bytes and rehearsal outcome JSON; none is staged as runtime state.

**Commands:** Recipe preparation uses the plan's clean-environment command.
Rehearsal extracts its Python block and substitutes only fake clocks, the existing
`tests/fixtures/contextual_live_worker.py` command and simulated lost stdout;
read/replay then switches to the actual sibling `python -m impetus` CLI.

```sh
env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:tests \
  IMPETUS_SRC="$PWD/../impetus/src" .venv/bin/python \
  -m unittest tests.test_contextual_live_contract -v
.venv/bin/ruff check --no-cache "$EVIDENCE/trial_driver-reviewed.py"
node --test docs/site/build-pages.test.mjs
git diff --check
```

**Preservation and next action at preparation completion:** All runtime, tests, contracts, package resources
and pre-existing AGENTS.md bytes remain unchanged. Impetus HEAD and all its
pre-existing local edits are preserved. No staging/commit or provider execution.
Full regressions and installed-wheel qualification were not repeated for these
documentation-only changes: SPINE-069 records the validated identical executable
snapshot, including 1,237 final unittest cases and 36 installed-wheel capture
checks. Its 36 pre-existing mypy errors and deadline warning remain documented;
this preparation claims no repair. Final live stores have not been created; the
expired review specimen must never be invoked. Next resolve account/charge/data
assumptions, obtain the stated single-trial authorization, then prepare one new
time-sensitive original export and invoke/read it without retries or sends.

### SPINE-069 — Implement offline live-profile synthetic capture

**Status:** Done locally (2026-11-03, Codex), reviewed offline implementation;
selected for the operator-authorized local checkpoint below. SPINE-068's design
is adopted for this slice; provider execution and deployment remain separate.
**Scope and decisions:** Separate live-profile service/launcher and fresh format-2
sidecar with exact request bytes, source/disclosure/config fingerprints, complete
owner schema pin, insertion-order configuration encoding/revision and prompt pin.
Count is mandatory, generation is one, tools are zero. Marker commit precedes
invocation; lost responses, restart and absent/unavailable reads never re-invoke.
Credential-free/config-file-free readback uses the original stored bindings.
Expected configuration drift makes the proposal unusable without erasing the
original execution. All captures are selected=false/sent=false. Sidecar triggers
preserve original exports/markers and append-only captures. Source/store namespace
must match. Format 1, deterministic work, ordinary reminders and canonical schema
19/release 0.11.2 remain unchanged. No registered public command is added.
**Delivery:** [Implemented contract](../specs/contextual-notification-live-capture.md),
[Spine decision 0007](../specs/decisions/0007-offline-live-capture-profile.md),
[operations](CONTEXTUAL_NOTIFICATION_LIVE_CAPTURE.md), exact source/package schema
closure, independent request/read/late-response byte vectors, and independent
mock-worker subprocess tests. The earlier handoff is retained as design history
with an explicit owner-correction/adoption update.
**Adopted owner inputs:** Impetus checkpoint
`5ff3c0c4530fe07e81cc9067eddadd967a90acc4`, interface
`contextual-notification-experiment`, unchanged wire version `impetus.openai.v1`.
The complete corrected schema is byte-identical to that commit, SHA-256
`bf3d132392c41ab21e9f7bf44f765aa79799a8dd41f8666d1d39ad646c442c4b`.
Installed resource/fixture closure is pinned by
`contracts/contextual_notification/live-pins.v1.json`. Spine requires counting;
the complete owner schema still supports non-counting work for other consumers.

**Verification** (test-runner duration followed by wall time where available):

| Check | Result | Duration |
| --- | --- | --- |
| Full Spine pytest | 1,275 passed; 1,928 subtests passed; one known skip and warning | 287.41s / 288.020s |
| Final reviewed full unittest | 1,237 passed; no skips | 286.347s / 287.006s |
| Focused live/deterministic/reminder regression | 97 passed; 80 subtests passed | 20.55s / 20.820s |
| Reviewed installed-wheel capture/contracts | All 36 passed, no skips, outside checkout | 11.320s / 11.474s |
| Independent Impetus suite | All 57 passed, no skips | 2.800s / 2.987s |
| Repository Ruff / compilation / documentation packaging | Passed; two packaging tests | 0.318s / 0.713s / 0.401s wall |
| Five package contract sync checks | All passed: web, facet-web, rendering, revision-readback, people | 0.147 / 0.269 / 0.123 / 0.094 / 0.130s wall |
| Configured strict core/ledger mypy | 36 pre-existing errors in 10 unchanged files, 52 checked | 1.384s wall |

Connected proofs cover context-only addendum/no-addition, uncertain count,
over-limit count, count/generation mismatch, unknown generation usage, schema-valid
late generation at ordinal 2 and retained readback, negative observation references,
malformed execution/configuration/prompt/model/token/reserve facts, lost response,
actual worker death during count, after completed count and during generation,
readback without credentials/config file/live flags, config/source drift and late
capture. Source dumps remain unchanged during capture and notification attempts
remain zero. Fake clocks/transport and disposable ledgers/stores were used throughout.

**Check limits and pre-existing issues:** Pytest's one skip is the existing
revision-readback wheel harness because Spine's interpreter lacks setuptools.
That check passes in final unittest using the existing prepared Threshold build
interpreter. The existing synthetic serialization-deadline trace exception appears
as one pytest warning and a unittest ignored exception; it is not a failed assertion.
Strict mypy remains red with the documented 36 diagnostics; all 10 files are
byte-identical to HEAD. No typing repair or suppression is included. Initial
implementation tests exposed and fixed a new timedelta comparison error. Full pytest
preceded final command-option/namespace guard review; the full unittest and installed
capture checks validate the final reviewed code snapshot, including those guards.

**Installed package:** An offline scratch source copy built a noneditable 0.11.2
wheel with existing setuptools 80.9.0 (1.303s); only that wheel was installed with
`--no-index --no-deps` into a fresh venv (0.898s). Existing validation dependencies
were exposed through a plain dependency-directory `.pth`, without downloading or
installing dependencies. `python -I` asserted module/resource paths under the fresh
runtime prefix with checkout `src` absent, then ran unchanged copied tests against
the independent Impetus source worker. Wheel SHA-256:
`ee752914fc195f26dea6488201b7db4a4506d825f02943b5954f583cfd922d9f`.
This qualifies the capture boundary with existing dependencies, not a whole-release
or independent Impetus installed-wheel qualification.

**Commands:** All test commands used `PYTHONDONTWRITEBYTECODE=1`, disposable
`TMPDIR`, `IMPETUS_SRC="$PWD/../impetus/src"` and, for Spine tests,
`PYTHONPATH=src:tests`. Exact command/exit/duration logs, wheel and reviewed byte
manifests are retained in external temporary validation storage; no runtime state
or host-specific scratch path is added to the repository.

```sh
.venv/bin/python -m pytest -o addopts='' -p no:cacheprovider -q -ra tests
SPINE_WHEEL_BUILD_PYTHON="$PWD/../threshold/.venv/bin/python" \
  .venv/bin/python -m unittest discover -s tests -v
# Focused command is listed in CONTEXTUAL_NOTIFICATION_LIVE_CAPTURE.md.
.venv/bin/ruff check . --no-cache
.venv/bin/mypy --strict --no-incremental --cache-dir "$RUN/mypy-cache" src/spine/core src/spine/ledger
for family in web facet_web rendering revision_readback people; do
  PYTHONPATH=src .venv/bin/python "scripts/sync_${family}_contracts.py" --check
done
PYTHONPYCACHEPREFIX="$RUN/bytecode" .venv/bin/python -m compileall -q src tests examples scripts
node --test docs/site/build-pages.test.mjs
# From the Impetus checkout, using the existing Spine interpreter:
(
  cd ../impetus
  PYTHONPATH=src ../spine/.venv/bin/python -m unittest discover -s tests
)
# RUN is the selected external scratch directory; source/tests were copied there:
../threshold/.venv/bin/python -m pip --isolated wheel --no-index --no-deps \
  --no-build-isolation --no-cache-dir --disable-pip-version-check -w "$RUN/wheels-reviewed" "$RUN/wheel-source"
.venv/bin/python -m venv --without-pip "$RUN/runtime-reviewed"
.venv/bin/python -m pip --isolated --python "$RUN/runtime-reviewed/bin/python" install \
  --no-index --no-deps --no-cache-dir --disable-pip-version-check "$RUN/wheels-reviewed/spine_ledger-0.11.2-py3-none-any.whl"
env -u PYTHONPATH -u PYTHONHOME "$RUN/runtime-reviewed/bin/python" -I "$RUN/installed-checks/qualify.py"
git diff --check
```

**Preservation and remaining action:** Pre-existing AGENTS.md guidance and all
pre-existing runtime/test/contract/example bytes, including deterministic profile
and package declarations, are unchanged. The selected design documents are promoted
with their historical handoff/backlog evidence retained. All Impetus files, its
existing local edits and checkpoint remain unchanged. At implementation verification,
nothing had been staged or committed.
A separately authorized single synthetic real-provider trial still needs its exact
request, qualified non-secret model/rate/counting configuration, admitted exposure,
source cutoff, fresh stores/namespace and explicit trusted launcher opt-in. Credentials
remain worker-owned outside the checkout/captures. No real provider/credential access,
network request, user-ledger write, notification, deployment or dependency acquisition
occurred. Real reminders and generated delivery remain separate work.

**Checkpoint authorization (2026-11-03):** The operator selected the focused local
SPINE-069 checkpoint after completed validation. Include the implementation,
corrected schema/resource closure, synthetic vectors, connected tests, supporting
SPINE-068 design history, decision, operations and recorded evidence. Exclude and
preserve `AGENTS.md`; leave Impetus untouched. The current tree matches the validated
snapshot apart from this checkpoint note, so reuse completed regression/wheel
evidence and perform staged scope/content/whitespace checks. This authorizes a
local commit only; no push, deployment, provider call, notification or activation.

### SPINE-068 — Define Spine adoption of the live Impetus capture profile

**Status:** Done locally (2026-11-02, Codex), proposed consumer contract and owner
handoff only. Runtime adoption and bilateral compatibility are not claimed.
**Selected scope:** Following SPINE-067 checkpoint `c0a7b13`, define the first live
consumer as a fresh synthetic ledger, count plus one generation, zero tools and
non-sending capture. Specify durable execution pins, a separate new sidecar format,
exact-byte identity/readback, source freshness, deadlines and honest USD usage and
reserves. Existing deterministic opportunities cannot become replacement live work.
**Delivery:** [Consumer proposal](../specs/contextual-notification-live-capture.md)
and [owner/implementation handoff](CONTEXTUAL_NOTIFICATION_LIVE_CAPTURE_HANDOFF.md),
linked from orientation, spec index, compatibility and delivery rationale. No runtime,
machine-schema copy, public registry or package-version declaration changes.
**Owner finding:** At Impetus `eba6578`, the inspected live schema is identical to
the committed file, SHA-256
`5de8e9de0a4052e91091e3f641215daae1dae8b087cc51adfc02865cf76b6b57`.
A fake-transport/fake-clock reproduction produces a failed/deadline execution with
late generation at ordinal 2 after count ordinal 1; the owner's schema rejects its
late observation because that field is fixed to 1. An in-memory range-only control
validates the same envelope. Impetus must correct the owner schema and add invoke/
readback coverage, then provide an exact corrected checkpoint/hash before Spine
declares adoption. No owner files were changed or compatibility inferred by proxy.
**Verification:** Offline reproduction passed its mismatch/control assertions in
0.013 seconds, with one fake count and one fake generation, zero real requests and
a disposable worker store. New/changed documentation file links and the exact
owner schema pin were checked; internal review distinguishes the proposal from
implemented deterministic contracts and separates count from generation/usage.
Byte comparisons preserve all runtime, tests, contracts, examples, `pyproject.toml`,
the pre-existing `AGENTS.md` edit and the entire Impetus working tree. Diff whitespace
checks pass. Full behavioral suites were not rerun for this documentation-only
task; SPINE-067's earlier regression/wheel evidence remains historical evidence
for its implemented boundary, not validation of a live consumer.
**Next concrete action:** Impetus-owned late-observation schema correction and
regression, followed by selection of its exact pin and the scoped offline Spine
implementation in the handoff. A real trial, real-reminder opt-in/disclosure,
commit, push, deployment and feature activation remain separate actions. No
provider calls, notifications, credential access or user-ledger writes occurred.

### SPINE-067 — Connect synthetic Spine export to deterministic Impetus capture

**Status:** Done locally (2026-10-29, Codex), synthetic connected proof.
**Scope:** Adopt the smallest local schema/byte binding with Impetus; export a real
synthetic event, explicitly permitted context and ordinary preview; invoke an
independent worker once and retain non-sending capture/readback. Preserve the
pre-existing AGENTS.md and design edits, existing schema/runtime pins and reminders.
**Delivery:** [Contract](../specs/contextual-notification-capture.md),
[operations/demo](CONTEXTUAL_NOTIFICATION_CAPTURE.md), independent process/contract
fixtures and source/capture tests. Separate owner stores; no live provider, source
ledger migration, real-send path or staging change.
**Verification:** 74 scoped pytest cases and 49 subtests pass, including 12 connected
capture tests, one standalone shared-contract test and existing ordinary-rendering,
scheduling and delivery regressions. The independent Impetus suite passes 20 cases
with schema validation enabled. Ruff on all new Python modules passes; both working
trees pass diff whitespace checks; Impetus's scaffold verifier passes. A real demo
in a disposable local directory created a source event and captured a context-only
proposal with selected/sent false. Source export/capture tests assert
no canonical ledger writes or side-effect attempts. Wheel qualification was attempted
but the local environment lacks the setuptools build backend; installed-wheel behavior
is not claimed. Full Spine regression, live providers, real data, staging, release,
commit and push were outside this task. SPINE-066 remains design-only history.

**Regression follow-up (2026-10-31):** Completed operator-authorized validation
of the local synthetic capture boundary on Spine `b376d97` plus the pre-existing
local slice. Independent Impetus `eba6578` was available; its pre-existing
documentation edits were preserved. Python 3.14.6, pytest 9.1.1, Ruff 0.16.2,
mypy 2.3.0 and jsonschema 4.26.0. No implementation, test or contract changes.

**Results** (wall durations unless a runner duration is stated):

| Check | Outcome | Duration |
| --- | --- | --- |
| Full Spine pytest | 1,252 passed; 1,897 subtests passed; one skip; one existing warning | 306.58s runner / 307.289s wall |
| Full documented unittest discovery | All 1,214 tests passed; no skips | 303.069s runner / 303.912s wall |
| Installed capture/contract boundary | All 13 unchanged tests passed; no skips | 5.415s runner / 5.590s wall |
| Independent Impetus unittest, including mocked provider tests | All 55 passed; no skips | 4.006s runner / 4.327s wall |
| Repository-wide Ruff | Passed | 0.347s |
| Strict core/ledger mypy | Failed: 36 existing errors in 10 files, 52 files checked | 2.925s |
| Same mypy command against exported committed HEAD | Same 36 diagnostics, exactly equal | 1.262s |
| Contract sync: web / facet-web / rendering / revision-readback / people | All five passed | 0.129 / 0.197 / 0.099 / 0.074 / 0.109s |
| Shared contextual schema/request/vector byte parity | All copies identical, including independent Impetus | 0.002s |
| Compile src/tests/examples/scripts | Passed; bytecode outside checkout | 0.761s |
| Documentation packaging tests | Both passed; no skips | 0.547s |
| Impetus scaffold verifier | Passed (structure only) | 0.094s |

The full suites include all 12 connected capture tests and the standalone
schema/vector test; no Impetus-dependent test was skipped. Pytest's sole skip was
`test_installed_wheel_public_cli_and_exact_local_schema_closure`: Spine's own
interpreter lacks setuptools. It passed in full unittest with
`SPINE_WHEEL_BUILD_PYTHON` set to the existing prepared Threshold interpreter.

**Pre-existing issues:** Strict mypy remains red. All 10 diagnostic files are
byte-identical to HEAD and a separate committed-source export produced exactly
the same 36 diagnostic lines. Pytest repeated the already-recorded
`PytestUnraisableExceptionWarning` in
`IndependentReadPageTests.test_page_serialization_is_inside_the_shared_deadline`
(`WebError: capacity_exceeded` from the synthetic deadline trace). Neither is a
new capture regression; neither was fixed or suppressed. Unittest emitted the
same existing deadline-trace exception. No failed Spine test assertions were observed.

**Installed-wheel qualification succeeded for this boundary.** An offline scratch
copy built `spine_ledger-0.11.2-py3-none-any.whl` using the existing sibling
Threshold setuptools 80.9.0 backend (1.724s); installation of only this wheel into
a fresh venv used `--no-index --no-deps` (1.013s). Existing validation dependencies
were exposed by a plain dependency-directory `.pth`, without downloading or
installing dependencies. From outside the checkout, `python -I` asserted that
Spine, all three capture modules and the packaged schema resolve under the fresh
runtime prefix, with checkout `src` absent, then ran the 13 unchanged tests against
the independent deterministic worker. Wheel SHA-256:
`d9426e71097a255b0badf5ffdaac5fd5876fd734495f5d38357eaf77de604d6a`.
This is local capture-boundary qualification, not a whole-package release claim.
The first scratch harness run had 12 passes and one missing-fixture error
(5.447s wall): the source-layout JSON copy used by a parity assertion was absent.
Copying only that JSON fixture into scratch resolved it; source/tests were unchanged.
The initial error and successful rerun logs are both retained.

**Commands and local evidence:** Logs, exact argv, durations, wheel, copied tests,
qualification bootstrap and before/after byte manifests were retained outside the
checkout as temporary local evidence, not published release storage. Session-specific
scratch locations are omitted from this checkpoint. The `run.py` wrapper writes stdout/stderr and JSON
exit/duration records, sets `PYTHONDONTWRITEBYTECODE=1`, and puts `TMPDIR` under
that directory. The equivalent check commands from the Spine root were:

```sh
RUN=/path/to/disposable-validation-workspace
export PYTHONDONTWRITEBYTECODE=1 TMPDIR="$RUN/tmp"
export IMPETUS_SRC="$PWD/../impetus/src"
PYTHONPATH=src:tests .venv/bin/python -m pytest -o addopts='' -p no:cacheprovider -q -ra tests
PYTHONPATH=src:tests SPINE_WHEEL_BUILD_PYTHON="$PWD/../threshold/.venv/bin/python" \
  .venv/bin/python -m unittest discover -s tests -v
.venv/bin/ruff check . --no-cache
.venv/bin/mypy --strict --no-incremental --cache-dir "$RUN/mypy-cache" src/spine/core src/spine/ledger
for family in web facet_web rendering revision_readback people; do
  PYTHONPATH=src .venv/bin/python "scripts/sync_${family}_contracts.py" --check
done
PYTHONPYCACHEPREFIX="$RUN/bytecode" .venv/bin/python -m compileall -q src tests examples scripts
node --test docs/site/build-pages.test.mjs
# Run the sibling checks from its checkout:
(
  cd ../impetus
  PYTHONPATH=src ../spine/.venv/bin/python -W error::ResourceWarning -m unittest discover -s tests -v
  ../spine/.venv/bin/python scripts/verify_repo.py
)
# Build from the scratch source copy, then install only the resulting Spine wheel:
../threshold/.venv/bin/python -m pip --isolated wheel --no-index --no-deps \
  --no-build-isolation --no-cache-dir --disable-pip-version-check -w "$RUN/wheels" "$RUN/wheel-source"
.venv/bin/python -m venv --without-pip "$RUN/runtime"
.venv/bin/python -m pip --isolated --python "$RUN/runtime/bin/python" install \
  --no-index --no-deps --no-cache-dir --disable-pip-version-check "$RUN/wheels/spine_ledger-0.11.2-py3-none-any.whl"
env -u PYTHONPATH -u PYTHONHOME "$RUN/runtime/bin/python" -I "$RUN/installed-checks/qualify.py"
git diff --check
```

Final byte comparison: only `docs/BACKLOG.md` changed during validation; all
pre-existing Spine and Impetus edits retained. Final `git diff --check` passes.
All tests used disposable ledgers and deterministic/fake or mocked providers. No network/dependency acquisition, real
provider calls, notifications, user-ledger writes, staging/production access,
feature activation, external review, commit, push or deployment occurred.

**Local checkpoint selection (2026-10-31):** The operator approved a bounded local
commit of SPINE-067, directly supporting design/operations documentation, fixtures
and this validation evidence. All mixed-file hunks were inspected. The unrelated
`AGENTS.md` guidance and the independent Impetus working tree are excluded and
preserved. Validation code/contracts match the checked snapshot; only documentation
was adjusted to omit session-specific scratch locations and record this selection.
Existing typing/deadline issues remain separate work. No push, deployment, live
provider, notification or feature activation is authorized by this checkpoint.


### SPINE-066 — Draft a direct advisory experiment and Impetus handoff

**Status:** Done (2026-10-29, Codex), rough design and examples only.
**Selected scope:** The operator requested a small Spine-owned design and Impetus
handoff, then selected a broader experiment across frequent opted-in event reminders.
Archetype, permitted facets, ordinary reminder text and relative timing inform a
useful or personable addition. No addition is valid and tools are optional. The
first milestone captures proposals for review without changing delivered content.
**Delivery:** [Versioned rough design](../specs/contextual-notification-experiment.md),
[Impetus owner handoff](CONTEXTUAL_NOTIFICATION_EXPERIMENT_HANDOFF.md), and concrete
[request](../examples/contextual-notification-experiment.request.json)/
[result](../examples/contextual-notification-experiment.result.json) examples.
The flight example demonstrates a context-only personable line, not a mandatory
travel workflow or provider capability. The design covers original-byte binding,
claim/readback, no automatic research retries, cutoff/fallback, source freshness,
capture evaluation and later one-notification selection/delivery. README, spec
index, compatibility notes and roadmap rationale link the proposed boundary.
**Owner boundary:** No governance service in this experiment; the existing governed
advisory profile and Impetus Light-first decision remain separate. Experimental-mode
adoption, exact schemas, disclosure/storage mappings, process/provider/tool limits
and timing configuration remain explicit owner decisions before runtime. Existing
source specifications, runtime, ledger schema and sibling repositories are unchanged.
**Verification:** Both JSON examples parse and their work/version binding, raw-byte
SHA-256, call/output limits, relative event/notification timing and execution/cutoff
ordering agree. All 10 local links in the new design/handoff resolve, including
anchors; `git diff --check` passes. Manually reviewed the proposal against the
existing source/disclosure, fallback, replay and attempt-ownership requirements.
These checks validate design/example consistency, not runtime conformance. No runtime
tests, external audit, provider calls, real sends, staging changes, commit or push
were performed. The pre-existing `AGENTS.md` edit is preserved.

### SPINE-064 — Add coordination-level acceptance stories

**Status:** Done — test-only delivery (2026-10-25). The operator selected a separate
implementation handoff for the exposed defect, tracked as SPINE-065. At the
test-only delivery, four stories passed and one intentionally remained a failing
regression, without a skip or expected-failure marker. The subsequent SPINE-065
runtime repair makes all five pass without editing this module; the original
failure evidence below is retained rather than relabeled as a green baseline.
**Scope:** Public-command stories for fresh-process plan handoff, coherent
rescheduling, independent people/access/delivery, lost-response replay, and honest
delivery history. Disposable SQLite ledgers, explicit clocks, and fake transport;
no external services, daemon, real ledger, or new dependency. Preserve concurrent
timezone integration and all existing staged work. Generated sequence testing and
the deferred resilience qualification campaign are outside this slice.
**Acceptance:** Independent expected outcomes across the composed capabilities;
standalone unittest/pytest execution, full regression runs, Ruff verification,
and an actionable defect handoff. Operator decision keeps runtime repair separate.
**Evidence:** [Acceptance module](../tests/test_coordination_acceptance.py) runs
without importing other test classes. It uses real CLI subprocesses for handoff
and replay, public commands for authoring, protected people reads for access,
and a second SQLite connection to verify committed evidence before fake transport.
**Defect found:** Move an event from 2026-08-22 14:00 UTC to the next day, then
reconcile its follow-source task with bounded `item_relative` materialization.
The task moves to 2026-08-23 13:00 UTC and its old reminder is cancelled, but the
expected replacement at 12:30 UTC is absent. In
`src/spine/commands/temporal_bindings.py`, `handle_binding_reconcile` normalizes the
materialization window against the old target before deriving the successor time.
The same calculation exists in committed pre-integration HEAD. Section 7.6 of
[relative bindings](../specs/relative-temporal-bindings.md#76-notification-work-reconciliation)
requires bounded materialization against successor truth. No runtime repair made.
**Verification:** With `PYTHONDONTWRITEBYTECODE=1`, documented unittest discovery
ran **1,187 tests in 284.972s: one failure, one skip**. Full pytest with
`PYTHONPATH=src:tests .venv/bin/python -m pytest -o addopts='' -q -p no:cacheprovider`
reported **1,224 passed, one failed, one skipped, 1,889 subtests passed in 287.60s**.
Both fail only the new rescheduling story. Pytest also reports one existing
deadline-test unraisable-exception warning; pytest-only timezone tests account
for the discovery-count difference. The other four new stories passed standalone
pytest in 12.06s. Repository-wide Ruff and diff checks pass. The unrelated pytest
import-path limitation remains unchanged. The concurrent timezone integration was
committed as `233656c` during validation; this task performed no staging or commit.

### SPINE-063 — Remove duplicate test discovery from imported test classes

**Status:** Done locally (2026-10-25), operator-selected cleanup.
**Change:** Replaced six direct test-class imports in five rendering test modules
with module imports and qualified references. Preserved every test body, fixture,
and inherited variant; no runtime, contract, or test-selection policy changes.
**Verification:** Compared discovery before/after by defining class source file,
class name, and method name: 1,263 executions became 1,178, preserving all 1,178
distinct cases exactly once. Removed 44 delivery, 21 foundation, 14 successor, and
6 schedule-operation repetitions. Python 3.14.6: documented
`.venv/bin/python -m unittest discover -s tests` passed **1,178 tests in 253.027s,
one skipped**. With `PYTHONPATH=src:tests`, `.venv/bin/python -m pytest -o addopts='' -q
-p no:cacheprovider` passed **1,177 tests and 1,889 subtests, one skipped, in
254.35s**. Both used `PYTHONDONTWRITEBYTECODE=1`; the existing skip requires a
prepared wheel-build interpreter. Repository-wide Ruff and `git diff --check`
passed. Pre-existing local `AGENTS.md` changes were preserved byte-for-byte.
**Separate harness limitation:** Without the explicit test import path, pytest
has five collection errors in the people authoring, commands, cursors, directory,
and public CLI modules due to top-level test-module imports. Reproduced the same
errors with unmodified HEAD test files; left this separate repair out of scope.

### SPINE-026 — Keep OpenClaw delivery idempotency stable across retries

**Status:** Done (2026-09-22, Codex; implementation and local verification only).
Prepared runtime **0.6.1**, still schema **15**. No commit, push, deployment, service
restart, real gateway call or real-ledger change was performed.

**Root cause:** An OpenClaw send could reach WhatsApp before its CLI timed out.
Spine then retried with a different attempt-scoped key because `dedupe_key` was used
both for ledger uniqueness and gateway `idempotencyKey`. The timeout regression
reproduced two distinct visible deliveries under the old implementation.

**Repair:** Preserve attempt IDs and ledger keys (`openclaw:{work_instance_id}:N`).
The immutable outbound model now derives a separate provider key,
`openclaw-delivery:{work_instance_id}`, used only for gateway delivery idempotency.
The outbound v2 envelope includes both keys in request-hash evidence. Its closed
schema and generated package mirror are added. Existing attempt/rendering atomicity,
same-attempt replay suppression, freshness and result handling remain intact. Old v1
envelope replay fails closed without rewriting evidence or calling the gateway.
No migration is needed: existing work IDs derive the key and the existing request
hash covers it. The unique `(adapter_name, idempotency_key)` constraint, all ledger
code, timeout values and retry timing are unchanged.

**Regression evidence:** The gateway double remembers provider keys and returns the
original receipt after an initial delivery followed by a simulated CLI timeout.
The integration test records two attempts, two distinct ledger keys, and two valid
renderings/request hashes while observing one visible delivery. It reopens a persisted
synthetic ledger and reconstructs the second request in a fresh Python process.
It also verifies same-attempt replay does not call transport, ledger uniqueness still
rejects a duplicate attempt key, and the final work succeeds with attempt count two.
Additional cases cover different work with the same target/body, missing delivery
identity, old-envelope replay, and the canary's two-key preview.

**Files:** `src/spine/adapters/openclaw.py`; `tests/test_openclaw_adapter.py`,
`tests/test_openclaw_gateway_sender.py`, `tests/openclaw_helpers.py`,
`tests/test_seed_canary_runtime.py`; `contracts/schemas/openclaw-outbound-v2.schema.json`
and its `src/spine/contracts/web/schemas/` mirror; version declarations in
`src/spine/__init__.py`, `pyproject.toml` and `tests/test_stage1_scaffold.py`; README,
this backlog, implementation plan, OpenClaw deployment runbook, compatibility spec
and notification-rendering spec.

**Verification:** Python **3.14.6**, pytest **9.1.1**, mypy **2.3.0**, Ruff **0.16.2**.
Test commands used `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:../tickerd/src`:

```sh
.venv/bin/python -m pytest -o addopts='' -q tests/test_openclaw_adapter.py tests/test_openclaw_gateway_sender.py tests/test_side_effects_adapter.py tests/test_worker.py tests/test_notification_rendering.py --tb=short
# Before repair: 42 passed, 23 subtests passed (1.02s).
.venv/bin/python -m pytest -o addopts='' -q tests/test_openclaw_adapter.py tests/test_openclaw_gateway_sender.py tests/test_side_effects_adapter.py tests/test_worker.py tests/test_notification_rendering.py tests/test_notification_rendering_contract_fixtures.py tests/test_seed_canary_runtime.py tests/test_web_contract_sync.py tests/test_stage1_scaffold.py --tb=short
# Completed focused verification: 65 passed, 27 subtests passed (2.01s).
.venv/bin/python -m unittest discover -s tests
# Final run: 656 tests, OK (70.488s).
.venv/bin/python -m pytest -o addopts='' -q
# 656 passed, 654 subtests passed (70.88s), no skips.
```

The first full unittest run had one failure in the pre-existing
`StorageSafetyTests.test_critical_pressure_maps_to_bounded_tickerd_stop`: live free
space was no longer under the test's one-byte threshold margin, returning `allow`.
That test passed immediately alone (**1 passed**, 0.16s), and both subsequent full
runs passed without changing the test or storage runtime. The initial failure is
retained as evidence of sensitivity to live filesystem measurements.

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/mypy --strict --no-incremental --cache-dir /tmp/spine-openclaw-idempotency-mypy src/spine/core src/spine/ledger
# Success: no issues found in 37 source files.
.venv/bin/ruff check .
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/sync_web_contracts.py --check
PYTHONPYCACHEPREFIX=/tmp/spine-openclaw-idempotency-compile .venv/bin/python -m compileall -q src tests examples
git diff --check
# All passed; 97 local links in six changed Markdown files also resolve.
```

**Remaining limitation:** The real OpenClaw build's key scope, retention across the
entire retry horizon, restart persistence and treatment of changed retry prose need
separate runtime verification. Spine sends each attempt's exact persisted body;
the double models a gateway returning the earlier receipt for the repeated key.
This is not provider exactly-once qualification. Already-ambiguous deliveries sent
with pre-0.6.1 keys cannot be retroactively deduplicated by this change; deployment
and incident reconciliation remain separate actions.

### SPINE-024 — Seed the Impetus HLD from the shared architecture

**Status:** Done (2026-09-15; proposed HLD drafting, not audited or implemented).
**Dependencies:** Shared checkpoint `082dc7f`, SPINE-019–023.
**Outcome:** Wrote `../impetus/specs/architecture.md`, `0.1.0-draft.1`, directly
in the operator-selected repository. It references shared architecture
`cortext.cross-system-execution` at exact Spine commit
`082dc7fbed4895d93314d0d331ea3874c74dc640`. It defines execution/controller/backend/
capability boundaries, native evidence and governance ownership, limits and uncertain
call recovery, source-freshness and advisory preservation, and future-profile boundaries.
Provider/backend, transport, native mappings, storage and numeric budgets remain open.

**Handoff:** Updated Impetus overview and README and added the HLD to its existing
scaffold verifier's required files. Preserved the otherwise uncommitted seed scaffold;
no runtime folders or machine-contract placeholders were created. The Impetus project
thread can refine/review the HLD and select the bounded first-slice choices before
machine contracts. No automatic adoption or runtime compatibility is claimed.

**Verification:** Impetus `python3 scripts/verify_repo.py` passed (structure/local
links/template checks only). New/edited Impetus files have no trailing whitespace;
all five pinned Spine source paths exist at the stated local commit. Remote availability
was not tested or implied. Spine `git diff --check` passed. No nested audit, external
execution, deployment, commit or push; Spine source specifications were unchanged.

### SPINE-023 — Focused re-audit of advisory authority/freshness clarifications

**Status:** Done (2026-09-15, reviewer-only focused recheck).
**Dependencies:** SPINE-021 findings and SPINE-022 manual patch.
**Outcome:** `cross-system-execution-contract-audit-003` returned `pass`, zero
blocker/major/minor/nit findings, `boundary_preserved=true`, next action `none`.
The two prior findings were not raised again; the manual patch addresses their
specific passages. Empty feedback supplies no per-finding closure explanation or
exhaustive coverage proof. This is bounded consistency evidence, not convergence,
cross-repo adoption or runtime-readiness certification.

**Evidence:** Local ignored artifacts under
`whetstone_runs/cross-system-execution-contract-audit-003/change_audit/` include
the report, feedback, manifest and brief. Explicit invocation and manifest pin
`gpt-5.6-sol`, bundled CLI `0.154.0-alpha.6.2`, profile `consistency`; launcher
reasoning remains `medium`. Returned model metadata also identifies Sol this time.
All four raw hashes remained unchanged and all four normalized manifest hashes
matched; `git diff --check` passed. No source spec edits, Editor, additional model
calls, shared-default changes, commit or push were performed.

### SPINE-022 — Clarify advisory consumption and staged freshness checks

**Status:** Done (2026-09-15, manual specification patch; subsequent re-audit passed in SPINE-023).
**Dependencies:** Operator-approved findings from SPINE-021 retry 002.
**Outcome:** [Contextual advisories](../specs/contextual-advisories.md) Draft v0.3.4
reserves native evidence acceptance for governance; Spine refuses local consumption
when stale. Initial stale work creates/sends no submission; a later failed dispatch
recheck preserves the immutable submission/native references and blocks execution.
Replay resolves that preserved state without new execution or snapshot replacement,
including an incomplete native handoff. Lifecycle, failure distinctions and future
fixture obligations align with those rules; exact native mappings remain deferred.

**Verification:** 7 agent-documentation tests and 2 implemented-contract-declaration
tests passed; `git diff --check` passed. Acceptance-reference §7.5, fallback/branch
selection §8.1, explicit recovery §8.2 and idempotency/attempt accounting §10 remained
byte-identical to their pre-patch contents. README still routes to the authoritative
spec index. Only the advisory source spec and this tracker were edited for this task;
earlier uncommitted work was preserved. No runtime, machine-contract, other-repository,
editor workflow, nested audit, commit or push changes.

### SPINE-021 — Bounded audit of the shared execution architecture

**Status:** Done (2026-09-15, reviewer-only audit; findings patched in SPINE-022 and rechecked in SPINE-023).
**Dependencies:** SPINE-020 draft; no downstream adoption or runtime implementation implied.

**Outcome:** Retry 002 completed with `needs_revision`: 0 blockers, 2 majors,
0 minors, 0 nits. Both findings are in `specs/contextual-advisories.md`:
`fb_acceptance_consumption_terms` separates governance evidence acceptance from
Spine consumption/freshness checks (§3 invariant 7 and §9);
`fb_freshness_submission_sequence` separates initial pre-submission refusal from
post-submission dispatch prevention, preserving immutable submission/replay evidence (§§8–9).
The cited passages were checked locally. No source-spec patch was made.

**Evidence:** `whetstone_runs/cross-system-execution-contract-audit-002/change_audit/`
contains the report, feedback, brief and manifest (local ignored artifacts).
Invocation and manifest pin `gpt-5.6-sol`, bundled CLI `0.154.0-alpha.6.2`,
consistency profile and launcher reasoning `medium`. The feedback's model-authored
reviewer metadata incorrectly says `gpt-5`; it is inconsistent with the explicit
invocation/manifest and is not independent model attestation.

**Verification and limits:** All ten raw input hashes remained unchanged and all ten
normalized manifest hashes matched. `git diff --check` passed. Report
`boundary_preserved=false` follows the major-finding verdict; this is not an
independent preservation/coverage test or a convergence claim. No Editor, native
repository source expansion, shared default change, commit or push occurred.
Attempt 001 is retained separately as `audit_failed`: CLI `0.142.0` was rejected
before semantic review. No installation upgrade was needed for retry 002.

### SPINE-020 — Draft the versioned shared execution architecture

**Status:** Done (2026-09-15, Codex; proposed specification drafting only).
**Dependencies:** SPINE-017–019 protection and native-handoff findings.

**Outcome:** Added [Cross-System Execution Architecture](../specs/cross-system-execution.md),
ID `cortext.cross-system-execution`, document version `0.1.0-draft.1`. It separates
coordination, governance, execution, capabilities and result consumption, with explicit
budget/evidence/freshness and retry boundaries. Downstream exact references identify
the version, source repository/path and containing Git commit; design reference,
adoption and runtime conformance remain distinct. Checkpointed revisions are immutable;
further drafts increment the draft revision. No freeze manifest or hash gate was added.

**Preservation:** Added links in orientation, architecture and advisory specs and
recorded the Impetus handoff sequence in the roadmap. Original architecture/advisory
body lines remain verbatim and in order; only declared status/date headers changed.
The full advisory profile remains authoritative for its required behavior. No other
repository, runtime, machine schema, registry, package version or migration changed.
The separate native-handoff report from SPINE-019 is included in the same checkpoint.

**Verification:** Seven agent-documentation tests and two implemented-contract
declaration tests passed; 87 local links resolved, whitespace and diff checks passed.
These checks do not establish semantic preservation or cross-system conformance.
At drafting completion the shared document was not yet audited; see SPINE-021–023
for the subsequent audit, patch and passing focused recheck. It remains proposed,
not ratified. Other components have not
adopted it; exact downstream checkpoint references can be made after its commit exists.
The Impetus HLD, native contracts, backend selection and runtime work remain separate.

### SPINE-019 — Investigate native advisory execution handoff

**Status:** Done (2026-09-15, Codex; operator-selected investigation).
**Dependencies:** Protection amendment and bounded review, SPINE-017–018.

**Outcome:** The [native handoff investigation](design-notes/advisory-native-handoff-investigation.md)
maps Spine's first advisory profile to native drafts, actual code and focused tests.
Intent admission, pinned policy, evidence persistence, approvals and replay are real;
the current dispatch path records local success without research execution. Native
scoped authorization, a bounded runner, advisory evidence validation and Spine freshness
handoff still need contract/runtime work. A field-only adapter cannot close that gap.
The note recommends a bounded native execution extension paired with the Spine bridge,
not completion of a general workflow platform. Runner and transport choices remain open.

**Evidence:** Spine base `560ecc4`, native base `8afa61f`; 55 focused native tests
passed using temporary databases, covering runtime API, evidence, replay, arbitration
and intake. All 19 report links and diff hygiene passed. Native pre-existing dirty
files remained untouched. No normative specifications, runtime code, deployments,
provider calls, or audits changed. This is not native full-spec or live integration
qualification; see the report's evidence boundary and declared Tickerd-version mismatch.

### SPINE-018 — Bounded review of the advisory protection amendment

**Status:** Done — reviewer-only audit completed on 2026-09-14 (Codex); the operator-
authorized minor wording clarification was applied on 2026-09-15.
**Dependencies:** SPINE-017 draft and explicit approval of the eleven-file inventory.

**Outcome:** `pass_with_minor_clarification`: zero blockers, zero majors, one minor,
zero nits. Finding `fb_0001` identifies the ambiguous architecture §9.1 phrase
“general workflow support does not.” Recommendation: explicitly say that general
workflow support remains outside this slice and is not a prerequisite for advisory v1.
No source specs were patched during the audit; no Editor, convergence, or
implementation run occurred.

**Manual follow-up:** Addressed `fb_0001` in architecture §9.1 using the recommended
wording, consistent with Decision 0005 and contextual advisories §15. This is a
specification-only clarification, not new workflow capability. The original audit
artifacts remain unchanged and describe the pre-patch inputs; no re-audit is claimed.
Verification: all seven agent-documentation tests and `git diff --check` passed;
README links still point to the authoritative spec index and architecture document.

**Evidence:** Local ignored run `whetstone_runs/advisory-protection-contract-audit-001/`:
`change_audit/change_audit_feedback.json`, `change_audit/change_audit_report.json`,
and `input-verification.md`. All eleven inputs retained their pre-run hashes and
match the manifest; all three baseline copies match git objects at `706b499`.
Feedback and report bind to the generated audit brief hash. The approved review
compared the baseline with candidate `6077bf3`, using P-01–P-20 and E-01–E-06.

**Limit:** Whetstone reports `boundary_preserved=true`, derived from severity counts,
not independent objective assessments. The report does not establish complete
checklist coverage, semantic equivalence, convergence, decision ratification, or
advisory implementation readiness. Its objective-assessment enhancement remains
unimplemented. Further manual changes or review runs require operator authorization.

### SPINE-017 — Draft the advisory architectural protection amendment

**Status:** Done (2026-09-13, Codex; specification drafting only, selected by the operator).
**Dependencies:** Existing advisory draft and the completed three-case extensibility
analysis; no outstanding product decision blocked this narrow amendment.

**Outcome:** Added proposed [Decision 0005](../specs/decisions/0005-profile-scoped-advisory-execution.md),
additive advisory/architecture/ontology clarifications, and the baseline-bound
[preservation checklist](design-notes/advisory-protection-preservation-checklist.md).
The amendment separates advisory-specific requirements from future execution scope,
dependencies, native run/evidence, and result-consumption boundaries. It adds no
general automation support and leaves the broader SPINE-011 horizon unselected.

**Preservation evidence:** Against baseline `706b499665add9e15a041f2c26dd20c2446f5139`,
all original body lines of the three amended specs remain verbatim and in order;
only the advisory status line changes. P-01–P-20 record manual obligation correspondence
and E-01–E-06 identify future review objectives. No runtime, machine schema, migration,
fixture, package version, registry, native governance spec, or deferred initiative was
changed. Local link and diff-hygiene checks passed. Relevant unittest suites passed:
agent documentation (7), implemented contract declarations (2), and notification
rendering fixtures (3). HEAD and index stayed unchanged.

**Limit:** Manual comparison and tests are not independent semantic preservation proof.
Decision ratification and a later approved bounded reviewer audit remain separate;
no audit was run and no advisory implementation-readiness claim is made.

### SPINE-000 — Establish work tracking and reconcile orientation

**Status:** Done (2026-09-13). **Dependencies:** None.

**Outcome and evidence:** Added this ordered backlog with stable IDs, statuses,
dependencies, and acceptance criteria. Linked it from the
[README](../README.md), [agent instructions](../AGENTS.md), and
[implementation plan](IMPLEMENTATION_PLAN.md); separated live task status from roadmap
snapshots. Reconciled the seed-spec label, README schema boundary, and specs index's
web implementation label against [package metadata](../pyproject.toml),
[ledger identity](../specs/ledger-instance-identity.md), and
[web implementation status](../specs/trusted-multi-operator-web-api.md).
Documentation links and diff whitespace were checked; runtime behavior is unchanged.

Earlier delivered slices remain in the implementation plan's delivery history;
they are not recreated as retrospective tasks here.

## Closed — withdrawn

### SPINE-001 — Reconcile existing web staging evidence and remaining gaps

**Status:** Closed — withdrawn (2026-09-13). **Dependencies:** None; no follow-up required.

**Closure:** Withdrawn at the operator's request. This assistant-created evidence
review was not tied to a confirmed defect. The frontend and staging deployment already
exist; no gap analysis is requested. No qualification or verification completion is
claimed. SPINE-015 separately tracks the reported linked-resource read failure.

### SPINE-002 — Close evidenced gaps in the existing staging setup

**Status:** Closed — withdrawn (2026-09-13). **Dependencies:** None; no follow-up required.

**Closure:** Withdrawn at the operator's request with SPINE-001. No specific remaining
staging work had been established for this placeholder. This closure neither schedules
new staging checks nor claims all possible deployment checks have passed.

### SPINE-003 — Reconcile existing Kinflow frontend coverage and follow-ons

**Status:** Closed — withdrawn (2026-09-13). **Dependencies:** None; no follow-up required.

**Closure:** Withdrawn at the operator's request. Kinflow's connected frontend is
already under operator testing; no general frontend gap analysis is requested.
Future work will follow concrete operator-supplied items, not this broad review.

## Completed — cloud validation repair

### SPINE-016 — Reconcile clean cloud validation findings

**Status:** Done (2026-09-13, Codex). **Dependencies:** None.

**Scope:** Restore the five packaged archetype-facet schema copies through the
existing synchronization script and enforce its check in CI; repair strict core/ledger
typing without semantic changes; correct the trusted-web test helper import for both
pytest and documented unittest discovery. Keep unrelated specification work intact.

**Confirmed locally:** The sync check reports exactly five missing copies; strict
mypy reports 26 errors in notification rendering and ledger transactions; pytest
collection fails on the top-level `test_schedule_create_command` import.

**Acceptance:** Complete documented unittest discovery, pytest, repository-wide Ruff,
strict core/ledger mypy, compileall with bytecode outside the repository, and the
packaged-contract sync check. Preserve pre-existing local work; no deployment, real
ledger access, runtime internet changes, commits, or pushes.

**Outcome and evidence:** Regenerated only the five missing packaged schemas with
[sync_web_contracts.py](../scripts/sync_web_contracts.py); added its `--check` invocation
to [CI](../.github/workflows/ci.yml). Corrected renderer non-returning validation and
timezone annotations, and matched the SQLite context-manager type signature; executable
logic and public contract versions are unchanged. The web test now imports its helper
through the existing `tests` package. Added renderer rejection cases and isolated
in-memory transaction commit/rollback/exception tests.

Verified with the existing virtual environment (Python 3.14.6, mypy 2.3.0, Ruff 0.16.2,
pytest 9.1.1): `python -m unittest discover -s tests` ran 492 tests in 20.474s, OK;
`pytest -q` completed successfully with 492 passing test result markers;
`ruff check .` passed; `mypy --strict src/spine/core src/spine/ledger` reported no
issues in 35 source files; `python -m compileall -q src tests examples` passed with
`PYTHONPYCACHEPREFIX` in a cleaned temporary directory and repository bytecode unchanged;
`python scripts/sync_web_contracts.py --check` and `git diff --check` passed. Unittest
remains the documented and CI validation path. CI's Python 3.12 job was not run remotely.

The final preservation check confirms HEAD/index unchanged, all ten other pre-existing
modified/untracked files byte-for-byte intact, and the entire prior backlog preserved
before this separately appended entry. No out-of-scope work was performed.

## SPINE-015 cloud validation repair

### SPINE-025 — Reconcile deferred packaging and source-only strict typing

**Status:** Done (2026-09-19). Local verification and the subsequent operator-reported
Python 3.12 cloud validation passed. Synchronization repair preserved; bounded
shared-helper dependency repair passes source-only and editable-install strict
checking with both locally tested mypy versions, plus the full regression suites.
**Dependencies:** Existing SPINE-015 package-activation boundary; no new spec decision
or v2 activation. The operator subsequently supplied clean Python 3.12 cloud evidence;
public v2 activation, HTTP/Kinflow acceptance and deployment remain separate.

**Confirmed baseline:** Clean checkout `f575af5c059c6a9cdeed4de7319a713ea7a17760`.
The synchronization gate expected 17 deferred read-family mirrors. Both mypy 1.20.2
and 2.3.0 pass in the editable-install environment but fail with 308 diagnostics in
seven transitive modules when using an interpreter without an installed Spine package
for import discovery (the cloud reported 307 with its installed dependencies). The
ledger imports the command layer through both a pure ID helper and late temporal
binding/occurrence helpers. Moving only the ID helper did not resolve the gate; that
experiment was fully reverted before the handoff. The earlier core renderer repair
is separate from the service renderer errors in this report.

**Completed synchronization repair:** Exclude the source-only `trusted-web-read-*`
family until the already-planned HTTP/package/capability activation checkpoint;
retain the existing v1 registry and current schema synchronization. The checker still
rejects missing, changed, unexpected and prematurely packaged assets. Four focused
regressions include future non-read schemas, read-only check behavior and deferred
registry/schema rejection. No canonical or packaged JSON, runtime declarations,
dependency versions, or strict typing settings changed.

**Synchronization-stage verification (2026-09-18):** Python 3.14.6;
`python -m unittest discover -s tests` passed **556 tests in 29.217s**; `pytest -o addopts='' -q` passed **556 tests and 572 subtests
in 29.63s**. All test invocations used the existing `.venv` and disabled repository
bytecode writes. `ruff check .`, `python scripts/sync_web_contracts.py --check`, and
`git diff --check` passed. `python -m compileall -q src tests examples` passed with
bytecode redirected to a cleaned temporary directory; existing repository bytecode
was unchanged. At that checkpoint, these passes did not supersede the unresolved
source-only mypy failure; the completed typing repair follows below.

**Typing repair (2026-09-19):** Reproduced the source-only failure before editing
with the handoff's mypy 1.20.2 command: **308 errors in seven transitive modules,
35 explicitly checked files**. Moved the unchanged command-ID derivation to
`core/hashing.py`, six pure occurrence-detail/scheduled-fact helpers to
`core/occurrence_details.py`, and historical item/detail/anchor hydration to
`ledger/item_reads.py`. Notification profiles and temporal bindings now depend on
these shared lower-layer implementations rather than importing the command package.
The command module retains aliases for all nine moved private helpers, and both
public command-ID import paths remain available. An AST comparison against HEAD
confirmed that all ten extracted helper bodies are identical apart from renamed
shared-helper references. Canonical identities, SQL, validation errors, recurrence
and binding behavior are unchanged. No mypy configuration, tool pin, ignore,
import-skipping rule, contract, schema version, or activation declaration changed.
This repairs the strict core/ledger dependency boundary; it does not claim full
strict typing of the command/service/web modules outside that target.

Regression coverage adds a fixed command-ID preimage/public-export check, historical
hydration and stable-error checks, and extends the selected-occurrence binding test
with a fresh subprocess that rejects command-layer imports. The subprocess restores
only a synthetic fixture, checks foreign keys, resolves the binding under SQLite
query-only mode, compares canonical source/provenance evidence, and verifies no writes.
The pre-existing synchronization repair, its four tests, and the
[historical handoff](SPINE_015_CLOUD_TYPING_HANDOFF.md) remain byte-for-byte intact.

**Strict verification:** Python **3.14.6**, configured mypy target **3.12**;
mypy **1.20.2** and **2.3.0**. The alternate discovery interpreter
`/opt/homebrew/bin/python3` was verified to have no installed `spine-ledger`
distribution. All four commands below exited 0 with **“Success: no issues found
in 37 source files”**; incremental caching was disabled in every run:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/spine-mypy-1.20.2-validation-20260918 .venv/bin/python -m mypy --strict --no-incremental --python-executable /opt/homebrew/bin/python3 --cache-dir /tmp/spine-typing-repair-120-source src/spine/core src/spine/ledger
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/spine-mypy-1.20.2-validation-20260918 .venv/bin/python -m mypy --strict --no-incremental --cache-dir /tmp/spine-typing-repair-120-editable src/spine/core src/spine/ledger
PYTHONDONTWRITEBYTECODE=1 .venv/bin/mypy --strict --no-incremental --python-executable /opt/homebrew/bin/python3 --cache-dir /tmp/spine-typing-repair-230-source src/spine/core src/spine/ledger
PYTHONDONTWRITEBYTECODE=1 .venv/bin/mypy --strict --no-incremental --cache-dir /tmp/spine-typing-repair-230-editable src/spine/core src/spine/ledger
```

**Regression verification:** pytest **9.1.1**, Ruff **0.16.2**. All test commands
used `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:../tickerd/src` with the existing
local environment; no Tickerd installation or qualification was performed.

```sh
.venv/bin/python -m pytest -o addopts='' -q tests/test_hashing.py tests/test_ledger_item_workflows.py tests/test_relative_temporal_bindings_command.py tests/test_recurrence_commands.py tests/test_agent_command_contract_mvp.py tests/test_command_response_fixtures.py tests/test_independent_activity_read_assembly.py tests/test_independent_activity_read_foundation.py tests/test_web_contract_sync.py
```

The focused selection passed **135 tests and 150 subtests in 10.22s**. After making
the child process explicitly select checkout source, the temporal-binding file
was rerun: `.venv/bin/python -m pytest -o addopts='' -q tests/test_relative_temporal_bindings_command.py`
passed **10 tests in 0.62s**.

Final full checks (all exited 0, no tests skipped):

- `.venv/bin/python -m unittest discover -s tests`: **559 tests in 30.141s, OK**.
- `.venv/bin/python -m pytest -o addopts='' -q`: **559 passed, 572 subtests passed
  in 30.65s**.
- `.venv/bin/ruff check .`: **All checks passed**.
- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/sync_web_contracts.py --check`:
  **passed**; deferred read-family packaging remains excluded.
- `PYTHONPYCACHEPREFIX=/tmp/spine-025-compile-cache .venv/bin/python -m compileall -q src tests examples`:
  **passed**, bytecode directed outside the repository.
- `git diff --check`: **passed**.

Final preservation checks confirmed the pre-existing sync script, sync tests and
handoff hashes unchanged, and all backlog content preceding SPINE-025 unchanged.
HEAD remains `f575af5c059c6a9cdeed4de7319a713ea7a17760`; the index remains empty.
There are no local validation blockers. This is not a fresh Linux/Python 3.12 cloud
run or completed SPINE-015 HTTP/Kinflow acceptance. Release fences, cursor integration
and HTTP/package/capability activation remain subsequent SPINE-015 work.

No commits, pushes, runtime internet enablement, deployment, real-ledger access,
Tickerd work or subsequent SPINE-015 feature implementation occurred.

**Operator-reported cloud follow-up (2026-09-19):** Both SPINE-025 failures are
resolved. Source-only mypy 1.20.2 passed all 37 files on Python 3.12 with Spine
uninstalled and strict rules unchanged. Contract synchronization and wheel inspection
passed, with deferred v2 assets excluded. The cloud run reported **526 passed + 33
Tickerd skips = 559 tests**, plus **572 passing subtests**; packaging, installed-wheel,
migration, lint, compilation and documentation checks passed and the checkout stayed
unchanged. No actionable Spine failures were reported. Unavailable Tickerd coverage
and inability to provision a second mypy version in cloud are environment limitations;
both mypy versions were already verified locally. This is supplied operator evidence,
not a cloud run performed by the implementation agent, and precedes the subsequent
SPINE-015 release-fence slice recorded above.
