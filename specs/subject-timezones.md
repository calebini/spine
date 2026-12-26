# Subject home timezone and temporary travel overrides

Status: Ratified logical design v1.0.0, 2026-12-08. The separate
[machine contracts and fixtures](subject-timezone-contracts.md) were ratified
2026-12-11. Implemented for explicit trusted-local requests on schema 24.
No existing request acquires an implicit timezone default.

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
  home zone for a definite date and time when it unambiguously covers the target.
  A subject-local relative day also needs the subject's effective zone at the
  request's reference instant (§3).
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
   captured timezone-data selection under [timezone compatibility](timezone-compatibility.md).
   Resolve each potentially effective zone using its exact selected release or
   an admitted byte-identical substitute for that release **and zone**. Missing
   data is not a DST gap: if the zone cannot independently be ruled out by the
   stored interval bounds, stop unresolved rather than counting a partial result.
3. For each evaluated zone, find all instants representing the wall time **before**
   testing which zone is effective at each instant:
   - A gap contributes no instant. Do not shift the clock forward.
   - A fold with **any** mapping in that zone's effective period makes the
     request ambiguous, even if its other mapping lies outside the period.
     If neither mapping is effective, the fold is irrelevant.
   - An ordinary (unique) mapping contributes its zone/instant pair only if
     that zone is effective then. Deduplicate identical pairs.

   Accept only one pair with no unresolved or ambiguous competitor. A gap in
   one zone does not invalidate a unique effective answer in another. With no
   answer or multiple answers, ask for a different or explicitly zoned time or
   an exact instant; explicit local anchors still obey [scheduling](schedule-create.md)
   gap/fold rejection. Never fall back to host or group time. An unresolved
   request creates nothing; a denied lookup reveals no private preference.
4. For “tomorrow at 09:00 her time”, first interpret “tomorrow” using the
   subject's effective zone at an explicit request reference instant, then
   resolve 09:00 on that date under steps 2–3. Both conversions use the same
   preference snapshot and timezone-data selection. If the subject's zone at
   the reference instant is unknown or unusable, ask “Which calendar date?”
   and create nothing. V1 does not accept a separate reference zone to interpret
   “tomorrow” while keeping the target in the subject's local time. Once the
   caller supplies a definite date, skip the relative-day calculation and resolve
   09:00 on that date under steps 2–3; the subject's zone at request time is no
   longer needed. For “in 20 minutes”, use the existing elapsed-time contract.
5. Commit through the ordinary scheduling path with concrete schedule facts,
   including the applicable named zone, instant and pinned tzdb facts under
   [timezone compatibility](timezone-compatibility.md). Retain as restricted
   authoring evidence the subject, home/override source and exact revision,
   requested local time, and reference instant if used. Verify the selected
   preference snapshot and current use authority at commit; if either check
   fails, do not write. Public item readback must not expose private trip
   history merely because it exposes the item zone.

**Retry of an existing command ID:** Before any fresh resolution, apply the
protected replay order in [people and responsibility §13.2](people-and-responsibility.md#132-authoring-identity-and-receipts):
check the original initiating identity and current item and receipt disclosure
authority before revealing an outcome or compatibility conflict. Compare the
ordinary normalized request facts **and** the original time basis, exact subject,
normalized local expression (including relative vs definite date), and explicit
reference instant when applicable. Different intent is a command-ID conflict
even if the computed UTC instants would coincide. The resolved instant, concrete
zone and preference revision are results, not substitutes for those inputs.
A compatible, authorized replay returns the original permitted item/receipt
facts without consulting current preferences, timezone data or a fresh use grant;
it never reauthors work or returns the restricted preference evidence.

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
repeated wall times. For this optional current display, capture the Spine
resolver's current concrete timezone-data release once per read and resolve
the **display zone** against it under [timezone compatibility](timezone-compatibility.md).
Identify that release with the conversion. Do not reuse the item's authored
pin for this purpose or replace it with the display release.

Check item-read and preference-use authority at admission and again at release
under [Spine permissions §6](permissions.md). This also applies to a preview
that reveals a conversion: check use and the preview's own required item/scope
authority before releasing it. If use expires or conversion is unavailable,
withhold the conversion; return an ordinary item view only if independently
readable at release. Do not label the original time as Lynn's local time.

A date-only/all-day item remains a calendar date, not a synthetic midnight to
convert. An undated task remains undated. A display conversion does not change
agenda membership, cursor semantics, delivery destination, notification wording,
or recorded rendering evidence. Current displays may reflect corrected preferences;
historical scheduling/attempt evidence must not. The proposed
Google Tasks catch-up flow is a distinct consumer:
if using effective local time for “today”, look up the zone at the run's fixed
start instant and retain its cutoff date for every page and retry. This design
does not activate or change that adapter.

## 5. Authority and preservation

Treat each subject's home zone and travel periods as **one subject-owned
timezone-preferences resource**. Extend the explicit grant framework in
[Spine permissions](permissions.md); do not introduce a separate timezone ACL
or a grant per trip, item or reminder. Reuse its grantee identity, effective
interval, status, revisions, revocation and granting evidence. The grant's
interval controls when the caller can use it, not which travel period applies:
check authority at admission and at commit or disclosure as applicable; resolve
the zone at the target time, not the authorization instant.

| Action | V1 authority | Boundary |
|---|---|---|
| Use the effective timezone to resolve a new request or display an instant | The subject, the trusted operator, or a named subject with an active operator-provisioned `use` grant on this resource | Returns the requested conversion, not the itinerary. Permission to create or read the item is checked separately. |
| Manage preferences: set/clear home; inspect, add, correct or withdraw travel periods | The subject acting as self under existing admission, or the trusted operator | Inherent authority only. No delegable `manage` grant in v1. |
| Issue or revoke delegated `use` | Trusted operator through the trusted-local provisioning path only | Neither self-management nor `use` permits re-sharing. No group-wide grants or WhatsApp grant administration in v1. |

A roster entry, assignment, group-admin role, shared chat or agent speaking
on someone's behalf confers none of these rights. An exact known subject ID
may be used solely as a time basis across item-owner scopes with independent
preference-use and item authority. This is not a people association: it does
not add a participant or assignee, discover people or disclose directory labels.
People policy D-01 still applies to discovery and to any separately requested
participant or assignee, even in the same command. A WhatsApp request to add
or revoke a grant must not be executed under the agent's local privileges.
Timezone use can reveal the effective offset or zone for a requested time;
it does not disclose override boundaries, trip history, IDs or private audit
facts. Do not expose those facts through item projections, shared receipts,
notification bodies or replay. Expiry or revocation removes that grant as a
source of authority for subsequent use; it does not retract a committed item
or deny an independently authorized ordinary read. No new chat identity or
web admission mechanism is implied.

The [confirmed travel amendment](trusted-agent-travel-periods.md) defines
a separate agent-only exception for one confirmed period change within a
bound group. It does not extend this v1 management interface or grant access
to home settings, period lists or a person's general preference resource.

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
| Shorten the trip to end Dec 14 after scheduling the 14:00Z item. | Prior item and authorized compatible replay still identify 14:00Z. A fresh request for Dec 15 at 09:00 her time resolves to 08:00Z. |
| Paris home switches to Toronto at 2026-12-10 15:00Z. Request Dec 10 at 11:00 her time. | Both 10:00Z (Paris) and 16:00Z (Toronto) fit. Ask which zone; no item or receipt of success. DST gaps/folds at initial authoring also fail closed. |
| No home; one covering trip; later request outside the trip. | First request can resolve; later one needs a zone. An explicitly zoned request works without reading private preferences. |
| Two writers submit overlapping periods; a preview races a correction. | At most one overlapping write commits. Stale authoring cannot silently pick a new instant. Withdrawing a period does not erase the old resolution evidence. |
| Existing daily series, all-day event, or open task with ten-minute elapsed reminders; change home. | Same series and work identities, same all-day date, same cadence; no durable scheduler activity caused by the preference change. |
| A group member can see Lynn on the roster and read a shared appointment but has no preference grant. | Ordinary item read is unchanged; no travel periods, subject-local answer or private provenance are disclosed. |
| The operator grants Caleb use of Lynn's timezone. | With independent item authority Caleb can schedule or display in Lynn's local time; he cannot list her trips, change home, or grant access to someone else. Lynn and the trusted operator can still edit her preferences. |
| The grant expires or is revoked between preview and commit, with no other use authority. | Commit is denied without writing. Previously scheduled items and queued reminders stay unchanged. |
| Lynn asks Anchor in WhatsApp to grant or revoke Caleb's access. | No grant mutation, even when Lynn can manage her own preferences or Anchor can invoke a local CLI. Direct her to the trusted operator. |
| Paris home, Etc/UTC override on Oct 25, 2026 from 01:00Z to 02:00Z; request 02:30 local. | Paris 02:30 maps to 00:30Z and 01:30Z. Only the former lies in home time, but the fold still bars authoring. |
| Paris home, Etc/UTC override on Mar 29, 2026 from 02:00Z to 03:00Z; request 02:30 local. | Paris has a gap, not missing data. The override supplies the only valid instant, 02:30Z. Without that override there is no answer. |
| Lynn has no home zone and a Toronto override from Dec 10 to Dec 17, 2026, both at 12:00Z. At 01:00Z on Dec 10, Caleb asks for “tomorrow at 09:00 her time.” | Ask “Which calendar date?” and create nothing. “Tomorrow by the Paris calendar” is still not a definite date; do not use Paris or the future Toronto override to pick the day. |
| Caleb replies “December 11, 2026,” keeping 09:00 in Lynn's local time. | Resolve the definite date under the Toronto override: Dec 11 at 09:00 America/Toronto is Dec 11 at 14:00Z. No home or reference-time zone is required for this request. |
| Repeat the Dec 10 11:00 Paris/Toronto case with no admitted Toronto data. | Toronto cannot be ruled out. Do not silently schedule the known Paris answer at 10:00Z. |
| Retry the same command after only Caleb's use grant expires; then retry after his item or receipt access is lost. | First: original permitted canonical result, no new conversion. Second: deny disclosure, even with an otherwise identical request. A different initiator cannot retrieve it either. |
| Reuse a command ID for “09:00 Caleb's time” instead of “09:00 Lynn's time”; both resolve to Paris. | For the authorized initiator, different subject means semantic conflict before conversion. An unchanged retry after a trip correction remains compatible. |
| Revoke the sole use grant after computing a display or preview but before release. | No converted result is released. Loss of item-read authority also withholds the ordinary item view. |
| Caleb creates his own item using Lynn's exact ID solely as a time basis, with a use grant but no shared roster. | Allowed with independent create authority. No people association or directory label is returned; adding Lynn as an assignee would need its own D-01 checks. |
| Existing Paris item pinned to release A; current display release B gives a different offset than A in the display zone. | Convert the stored instant using B for the display zone and label it accordingly. The canonical instant and pin A stay unchanged. Unsupported B conversion: ordinary authorized read only. |

The [wire contracts](subject-timezone-contracts.md) define shapes, bounds and
fixtures. See [storage and atomicity](subject-timezone-storage.md) and the
[trusted-local operator procedure](../docs/SUBJECT_TIMEZONES.md).
