# 0009 — Serve Calendar v2 on plain SQLite without VM-step proof or host custody

Status: Accepted — 2027-01-01. Supersedes the execution, metering, and host-custody
architecture of [application-calendar-scalability.md](../application-calendar-scalability.md)
and [application-calendar-storage.md](../application-calendar-storage.md).
[Decision 0008](0008-application-api-boundary.md) remains accepted and governs the
Spine-vs-client application boundary.

Provenance: The full native-SQLite and Stage Ops custody implementation from SPINE-112
is preserved in Git at annotated tag `archive/spine-112-native-v2`.

## Context

Calendar v1 enumerated the entire readable item catalog twice and reserved all possible
neighbor pairs, causing a 30-event household month to fail once ~19 older events were
added. SPINE-112 designed a sound indexing solution to fix that failure: owner-partitioned
time/interval tables (`calendar_item`, `calendar_cover`, `calendar_zone_set`) plus
opposite-owner adjacency (`calendar_neighbor`).

However, SPINE-112 also imposed a strict §7.2 requirement: hidden/private rows in the same
SQLite file must never shift a request across a tight 75,000-step SQLite VM ceiling. To
enforce that invariant, the design accumulated:

- Direct `ctypes` bindings to `libsqlite3.so` pinned to one exact Linux `x86_64` /
  Python `3.12.3` / Ubuntu `libsqlite3-0` ELF SHA-256, breaking on routine OS security
  updates and blocking macOS development.
- Exact pinning of 917 schema objects, 399 `sqlite_stat1` targets, runtime `EXPLAIN` VDBE
  opcode checks, and 55+ reverse foreign-key indexes across unrelated Spine tables —
  effectively freezing Spine's general-purpose schema.
- Two-phase assembly + targeted release re-verification on every HTTP request and
  volatile server-side cursor proof families.
- A root-privileged `CAP_SYS_ADMIN` systemd supervisor, mount namespaces, `fallocate`
  file reserves, `/proc/self/fd` scanning, and single-opener custody lockouts — all to
  serve a read-only calendar view behind self-selected trusted household identities.

That operational weight is disproportionate to projecting Spine's schedule ledger to a
webpage (such as Kinflow) and undermines Spine's role as an evolving, client-neutral
coordination ledger.

## Decision

Keep the **Calendar v2 wire contract** (`GET /api/application/calendar/v2/capabilities`,
`POST /api/application/calendar/v2/range`, `spine.application-calendar-api.v2`) and the
**core derived calendar indexes**, and implement them cleanly on **standard Python
`sqlite3`** inside Spine's existing web service:

1. **Derived indexes only (Schema 26):** Maintain `calendar_item`, `calendar_zone_set`,
   `calendar_cover`, `calendar_neighbor`, and the three recurrence seed indexes
   synchronously inside `LedgerConnection` write transactions (for owned items) with an
   explicit `rebuild_calendar_index()` command for backfill or repair.
2. **Single read-only snapshot per request:** Execute each range query inside one
   read-only SQLite transaction (`BEGIN DEFERRED`) using standard Python `sqlite3` in WAL
   mode. Enforce authorization strictly on admitted owner scopes, active grants,
   prerequisites, primary locations, managed roles/directory labels, and bare edges.
3. **Stateless HMAC-signed pagination:** Retain the `cal2.<payload>.<mac>` continuation
   wire format and `source_snapshot_hash` consistency check without a volatile
   server-side proof store or a second release transaction. A continuation recomputes the
   indexed snapshot at the original `evaluated_at_utc` and returns `409 access_changed`
   if the epoch, identity, or `source_snapshot_hash` changed.
4. **Ordinary defensive bounds:** Enforce request/response byte limits, 1–31 civil day
   spans, page limits (`1`–`100`), bounded candidate/result caps (`1,000`), a generous
   `set_progress_handler` runaway-query safety valve, and wall-clock timeouts.
5. **Standard deployment:** Serve Calendar v2 directly from Spine's existing Flask/Waitress
   HTTP adapter (`src/spine/web/http.py`) under standard WAL concurrency and backups.

## Explicit Non-Goals (Guardrails)

Future Calendar changes MUST NOT reintroduce:

- `ctypes` / direct `libsqlite3` symbol loading, ELF SHA-256 pinning, or exact OS/Python/SQLite
  patch locks.
- VM-step side-channel non-interference proofs (§7.2), `EXPLAIN` VDBE opcode assertions,
  or `sqlite_stat1` digest locks.
- Reverse foreign-key indexes bolted onto unrelated Spine tables solely to price SQLite
  deletion/allocation paths.
- Two-phase assembly-plus-release re-verification transactions or stateful server-side
  cursor proof caches.
- Dedicated root supervisors, mount namespaces, `fallocate` reserves, or exclusive
  single-opener database custody.

## Tradeoffs Accepted

Removing the native `ctypes` SQLite reader gives up formal proof that undisclosed rows or
a concurrent `ANALYZE`/DDL `sqlite3_prepare_v2` recompile cannot affect whether an edge-case
query hits a tight VM-step limit, as well as C-level `SQLITE_DBCONFIG_ENABLE_QPSG` and
`SQLITE_FCNTL_HAS_MOVED` controls. **Authorization correctness is unchanged**: no
unauthorized item, label, location, or relationship is ever disclosed, and every write
continues to re-validate permissions and version preconditions in its own transaction.
In return, Spine regains cross-platform portability (macOS + Linux), routine OS patching,
unblocked schema evolution, and a ~10x reduction in Calendar code and operational surface.
