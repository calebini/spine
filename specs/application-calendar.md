# Application API: Calendar Range v2 (Plain-SQLite Implementation)

Status: **Active specification · 2027-01-01.** Governed by
[Decision 0008](decisions/0008-application-api-boundary.md) and
[Decision 0009](decisions/0009-calendar-range-plain-sqlite.md).
Supersedes the §7.2 metering, native-SQLite, and host-custody sections of
[application-calendar-scalability.md](application-calendar-scalability.md) and
[application-calendar-storage.md](application-calendar-storage.md).

## 1. Purpose and Wire Surface

Provide one client-neutral range projection of Spine's schedule ledger so a webpage
(such as Kinflow) or other admitted client can render a day, week, or month without
catalog walks, client-side recurrence expansion, or follow-up joins.

Routes (exact paths and methods, registered in `src/spine/web/http.py`):

- `GET /api/application/calendar/v2/capabilities` — Returns selected identity metadata
  and the `calendar.range` capability descriptor (`spine.application-calendar-registry.v2`).
- `POST /api/application/calendar/v2/range` — Returns placed dated entries, unplaced
  items whose time cannot be established, temporal `coverage`, requested one-hop
  context sections (`primary_location`, `people`, `linked_items`), deduplicated
  `link_map`, and optional continuation (`spine.application-calendar-range.v2`).

Wire schemas live in `contracts/application-calendar.v2.json`,
`contracts/application-calendar-cursor.v2.json`, and
`contracts/schemas/application-calendar-v2/*.schema.json` (packaged into
`src/spine/contracts/web/`).

## 2. Derived Calendar Index (Schema 26)

Schema 26 adds four derived tables and three recurrence seed lookup indexes in
`src/spine/ledger/migrations/0026_calendar_v2_index.sql`:

- `calendar_item` (`calendar_start`, `calendar_evaluate`) — One row per owned
  coordination item recording its owner key `(owner_kind, owner_id, owner_revision)`,
  `lane` (`live`, `terminal`, `excluded`), `class` (`excluded`, `undated`, `evaluate`,
  `stable`), timezone `pin_key`, time `basis` (`utc` or `civil`), and integer bounds
  `[lo, hi]`.
- `calendar_zone_set` — Reference-counted distinct timezone evidence pins per
  `(owner_kind, owner_id, lane, pin_key)` so stale or unavailable tzdb pins fall back
  safely to canonical evaluation.
- `calendar_cover` (`calendar_cover_item`) — Maximal aligned power-of-two interval
  blocks covering `(lo + 1, hi)` so multi-day or long-running carry-in spans are found
  in $O(\log \text{domain})$ point probes without scanning historical items.
- `calendar_neighbor` — Two directed entries (`out`, `in`) per active bare
  `part_of`/`depends_on` relation (`metadata_json IS NULL OR '{}'`) between owned
  items, keyed by `(root_id, opposite_owner_kind, opposite_owner_id)`.
- Recurrence seed indexes: `calendar_seed_source`, `calendar_event_seed`,
  `calendar_task_seed`.

### Maintenance and Recovery

- `LedgerConnection` tracks touched `item_id`s and `relation_id`s via session-local
  `TEMP TRIGGER`s and updates the affected derived rows synchronously inside the same
  write transaction before `COMMIT`.
- Unowned items have no calendar index rows (they are not web-readable). Assigning an
  owner via `item_access_owners` automatically indexes the item and its incident bare
  relations in that transaction.
- `rebuild_calendar_index(db)` (exported from `spine.calendar` / `spine.calendar.postings`)
  rebuilds all derived calendar tables from canonical Spine tables inside one transaction.

## 3. Single-Snapshot Query and Placement

Each `POST /api/application/calendar/v2/range` request runs inside **one** read-only
SQLite transaction (`BEGIN DEFERRED`) using standard Python `sqlite3`:

1. **Admission & request validation:** Verify selected account/subject/binding headers,
   parse and schema-validate the closed request body (1–31 civil days, explicit IANA
   zone and concrete tzdb release, optional `include` subset of
   `["linked_items", "people", "primary_location"]`, string `limit` `"1"`–`"100"`),
   validate optional `expected_access_epoch` and optional `cal2` cursor.
2. **Authority expansion:** Resolve the caller's admitted owner keys (own subject +
   adopted groups where current active membership confers read) and active direct/group
   item grants (`G`).
3. **Indexed candidate discovery:**
   - Validate `calendar_zone_set` pins for each admitted `(owner_kind, owner_id, lane)`.
   - Query `calendar_evaluate` (recurrences, `follow_source` tasks, uncertified times).
   - For valid pin partitions, query `calendar_start` for `[lo, hi)` plus
     `calendar_cover` carry-in blocks at `lo`. For invalidated pin partitions, fall back
     to evaluating that partition's `stable` rows.
   - Merge with grant-only item IDs (`G`), enforcing the candidate cap (`1,000`).
4. **Canonical evaluation & placement:**
   - Load canonical item headers, current details, anchors, recurrence definitions, and
     `follow_source` bindings. Verify owner/version consistency.
   - Project singletons and bounded recurring occurrences (including distant exceptions
     and DST/gap/fold occupied-date spans, e.g. `America/St_Johns`, `Pacific/Apia`).
   - Items whose required time or upstream prerequisite is unavailable/unauthorized
     become `unplaced_items` with generic `unavailable` time and `coverage="incomplete"`.
   - Sort `entries` by canonical agenda order and `unplaced_items` by `item_id`.
5. **Authorized one-hop context:**
   - `primary_location`: Canonical current primary location with inline authorship check.
   - `people`: Complete managed role set (up to 100 role rows per item/version) with
     independent D-02 directory label authorization and task `responsibility_state`.
   - `linked_items`: Incident bare `part_of`/`depends_on` edges via `calendar_neighbor`
     (for admitted owner keys) + `calendar_bare_relation_endpoints_idx` (for grant-only
     items), verifying both edge disclosure and independent endpoint read authority.
     Projects and collections appear only as endpoint summaries with `detail_status: null`.
6. **Stateless HMAC pagination:**
   - Compute deterministic `source_snapshot_hash` over the full authorized logical result.
   - Pack the longest fitting prefix up to `limit` within response/section byte caps.
   - Sign `next_cursor` (`cal2.<base64url(payload)>.<base64url(mac)>`) with the service
     HMAC key, binding identity, `access_epoch`, `query_hash`, `evaluated_at_utc`,
     `source_snapshot_hash`, resume `(stream, last_key)`, and expiry (<= 900 s).
   - On continuation, verify MAC/binding/expiry, re-run the single-snapshot query at
     `evaluated_at_utc`, require matching identity/epoch/`source_snapshot_hash`, and
     resume strictly after `(stream, last_key)` — otherwise return `409 access_changed`.

## 4. Defensive Bounds (No VM-Step Proof Gate)

- Plain Python `sqlite3` in WAL mode with `busy_timeout` (2 s).
- Request body <= 64 KiB, response <= 4 MiB, section <= 64 KiB, optional total <= 1 MiB.
- Candidate items <= 1,000, logical result rows <= 1,000, recurrence definition rows <= 1,000,
  recurrence regular window <= 3,660 days, recurrence work units <= 100,000.
- Wall-clock deadline (5 s) and a runaway-query `set_progress_handler` guard (1,000,000
  SQLite VM steps) returning `503 capacity_exceeded` on timeout or runaway scans.
- Zero writes on read, zero `ctypes` SQLite bindings, zero `sqlite_stat1` pinning, and
  zero host-custody supervisor requirements.
