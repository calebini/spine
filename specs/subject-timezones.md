# Subject home timezone and temporary travel overrides

Status: Draft for review, 2026-12-06. Proposed behavior only; not an implemented
command, permission, migration, or change to existing request defaults.

## 1. Purpose and boundary

A person can say “09:00 my time next Tuesday” before leaving on a trip. Spine
should resolve that request for **next Tuesday**, not for the moment they spoke.
Once scheduled, the item owns its time. A subject preference is an input to a
new scheduling decision or an explicitly requested display conversion; it is
never a live dependency of an event, task, recurrence, or reminder.

This is not location tracking, a new property of a delivery route, or a schedule
that follows a traveler. Assignment, participation, ownership and routing remain
separate under [people and responsibility](people-and-responsibility.md).

## 2. Preferences and travel periods

- A person subject may have one current home timezone or none. It is a named
  IANA zone, not an abbreviation, fixed UTC offset, address, or device setting.
  Setting or clearing home does not require an account, change the subject's
  identity, or delete travel periods. No implicit home is assigned to existing
  subjects. Ordinary subject upserts must not clear these facts.
- A travel override belongs to exactly one subject and has a stable ID, named
  zone, inclusive start instant and exclusive end instant. Both endpoints are
  required, with start before end. Author endpoints as UTC instants or as
  unambiguous local datetimes with explicit endpoint zones; retain the resolved
  UTC boundaries and the conversion evidence. Never resolve a boundary using
  the override being created. “Next week” needs a definite interval; if the
  dates, boundary times or zones aren't clear, ask before writing.
- Non-withdrawn periods for a subject must not overlap, including concurrent
  writes. Adjacent periods are allowed. At a shared boundary the later period
  wins; at the last end instant, home applies, or the timezone is unknown.
  No timer, reset write, or worker is needed. A trip can be used without a
  home zone when it unambiguously covers the request.
- Support deliberate set/clear of home and create/correct/withdraw of a period.
  Mutations must be authorized, atomic, version-checked, idempotent and
  auditable. Corrections change current answers, not historical receipts. Reads
  must use a consistent preference revision, bounded point/range lookups and
  bounded pagination if listing periods. No ledger-wide item scan or fan-out.

## 3. Resolving a new request

1. Keep existing explicitly zoned and UTC request paths unchanged. “09:00 Paris
   time for Lynn” needs no access to Lynn's preferences. Only use subject-local
   resolution when the request actually selects a person as its time basis.
   Never infer that person from the assignee, requester, group, route or venue.
2. With a known instant, select the override covering that instant, otherwise
   home. For a requested **wall date and time** there is no instant yet. Consider
   home and the distinct override zones that can cover that wall time, using one
   captured, supported timezone-data version. For each possible conversion,
   retain it only if the resulting instant lies in the interval where that zone
   is effective. Deduplicate identical zone/instant answers. Do not select the
   zone at noon or at request time as a shortcut.
3. Accept exactly one valid answer. Reject an ambiguous/nonexistent initial
   local time under the existing [scheduling](schedule-create.md) rules; do not
   use a trip boundary to pick one side of a DST fold. A travel transition can
   itself give two plausible answers or none. Ask for an explicit zone or
   instant; never guess one. Missing usable preferences or timezone data also
   cannot silently fall back to host or group time. A denied lookup must not
   reveal a private preference. An unresolved request creates nothing.
4. For “tomorrow at 09:00 her time”, first interpret “tomorrow” using the
   subject's effective zone at an explicit request reference instant, then
   resolve 09:00 on that date under steps 2–3. For elapsed language such as
   “in 20 minutes”, use the existing elapsed-time contract instead.
5. Commit through the ordinary scheduling path with concrete schedule facts,
   including the applicable named zone, instant and pinned tzdb facts under
   [timezone compatibility](timezone-compatibility.md). Retain as restricted
   authoring evidence the subject, home/override source and exact revision,
   requested local time, and reference instant if used. Verify the selected
   preference snapshot and current use authority at commit; if either check
   fails, do not write. Successful
   same-command replay returns the original authorized outcome without
   resolving against today's preferences. Public item readback need not and
   must not expose private trip history merely because it exposes the item zone.

A new recurring schedule can use this rule to resolve its **seed**. Its accepted
zone and [recurrence rules](recurrence.md) then govern the series, including
occurrences beyond the override. “Every day at 09:00 wherever Lynn is” is a
different, deferred scheduling mode; do not silently create a fixed-zone series
for that request.

## 4. Display is a projection

For an authorized request such as “what time is my Paris appointment in Lynn's
local time?”, convert the stored instant using Lynn's effective zone **at the
appointment instant**. Label the converted time and zone separately from the
canonical scheduled time and zone; expose the offset where needed to distinguish
repeated wall times. Enforce both item-read and preference-use authority.
If conversion is unavailable, an authorized ordinary read can still show the
original time. Do not relabel it as Lynn's local time.

A date-only/all-day item remains a calendar date, not a synthetic midnight to
convert. An undated task remains undated. A display conversion does not change
agenda membership, cursor semantics, delivery destination, notification wording,
or recorded rendering evidence. Current displays may reflect corrected preferences;
historical scheduling/attempt evidence must not. The proposed
Google Tasks catch-up flow is a distinct consumer:
if using effective local time for “today”, look up the zone at the run's fixed
start instant and retain its cutoff date for every page and retry. This draft
does not activate or change that adapter.

## 5. Authority and preservation

Treat each subject's home zone and travel periods as **one subject-owned
timezone-preferences resource**. Extend the explicit grant framework in
[Spine permissions](permissions.md); do not introduce a separate timezone ACL
or a grant per trip, item or reminder. Reuse its grantee identity, effective
interval, status, revisions, revocation and granting evidence. The grant's
interval controls when the caller can use it, not which travel period applies:
check authority at request time and resolve the zone at the target time.

| Action | V1 authority | Boundary |
|---|---|---|
| Use the effective timezone to resolve a new request or display an instant | The subject, the trusted operator, or a named subject with an active operator-provisioned `use` grant on this resource | Returns the requested conversion, not the itinerary. Permission to create or read the item is checked separately. |
| Manage preferences: set/clear home; inspect, add, correct or withdraw travel periods | The subject acting as self under existing admission, or the trusted operator | Inherent authority only. No delegable `manage` grant in v1. |
| Issue or revoke delegated `use` | Trusted operator through the trusted-local provisioning path only | Neither self-management nor `use` permits re-sharing. No group-wide grants or WhatsApp grant administration in v1. |

A roster entry, assignment, group-admin role, shared chat or agent speaking
on someone's behalf confers none of these rights. A WhatsApp request to add
or revoke a grant must not be executed under the agent's local privileges.
Timezone use can reveal the effective offset or zone for a requested time;
it does not disclose override boundaries, trip history, IDs or private audit
facts. Do not expose those facts through item projections, shared receipts,
notification bodies or replay. Expiry or revocation removes that grant as a
source of authority for subsequent use; it does not retract a committed item
or deny an independently authorized ordinary read. No new chat identity or
web admission mechanism is implied.

**No retroactive action:** setting, clearing, correcting, withdrawing, starting
or ending a preference must not version an existing item, shift its UTC instant,
change a recurrence or related-task binding, regenerate opportunities, cancel
or requeue work, reset a reminder cadence, or rewrite attempts. Moving an item
requires a separate authorized scheduling mutation. No automatic travel detection,
trip import, batch rescheduling or worker-side preference lookup in this slice.

## 6. Acceptance examples for successor contracts

| Case | Expected result |
|---|---|
| Lynn's home is Europe/Paris; America/Toronto override is active from 2026-12-10 15:00Z to 2026-12-17 15:00Z. On Dec 6 request Dec 15 at 09:00 her time. | Schedule 14:00Z in America/Toronto. At the exact end, instant lookup returns Europe/Paris. |
| An existing Dec 15 appointment is at 09:00 Paris (08:00Z). Add the trip. | Optional display: 03:00 Toronto. Appointment, reminder instants, queued/leased work and attempt evidence unchanged. |
| Shorten the trip to end Dec 14 after scheduling the 14:00Z item. | Prior item and command replay still identify 14:00Z. A fresh request for Dec 15 at 09:00 her time resolves to 08:00Z. |
| Paris home switches to Toronto at 2026-12-10 15:00Z. Request Dec 10 at 11:00 her time. | Both 10:00Z (Paris) and 16:00Z (Toronto) fit. Ask which zone; no item or receipt of success. DST gaps/folds at initial authoring also fail closed. |
| No home; one covering trip; later request outside the trip. | First request can resolve; later one needs a zone. An explicitly zoned request works without reading private preferences. |
| Two writers submit overlapping periods; a preview races a correction. | At most one overlapping write commits. Stale authoring cannot silently pick a new instant. Withdrawing a period does not erase the old resolution evidence. |
| Existing daily series, all-day event, or open task with ten-minute elapsed reminders; change home. | Same series and work identities, same all-day date, same cadence; no durable scheduler activity caused by the preference change. |
| A group member can see Lynn on the roster and read a shared appointment but has no preference grant. | Ordinary item read is unchanged; no travel periods, subject-local answer or private provenance are disclosed. |
| The operator grants Caleb use of Lynn's timezone. | With independent item authority Caleb can schedule or display in Lynn's local time; he cannot list her trips, change home, or grant access to someone else. Lynn and the trusted operator can still edit her preferences. |
| The grant expires or is revoked between preview and commit, with no other use authority. | Commit is denied without writing. Previously scheduled items and queued reminders stay unchanged. |
| Lynn asks Anchor in WhatsApp to grant or revoke Caleb's access. | No grant mutation, even when Lynn can manage her own preferences or Anchor can invoke a local CLI. Direct her to the trusted operator. |

Before implementation: define the versioned provisioning, command and read
shapes, resource validation, durable storage, bounds and wire fixtures for
this policy. No existing command acquires new implicit behavior from this draft.
