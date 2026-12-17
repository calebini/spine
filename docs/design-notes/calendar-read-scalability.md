# Calendar reads fail as accessible history grows

Measured 2026-12-13 · Recorded 2026-12-16 ·
[SPINE-112](../BACKLOG.md#spine-112--calendar-reads-fail-as-accessible-history-grows)

**Hold the 0.17.0 rollout.** A family can lose relationship details and
then the entire calendar by adding older activities, even when the month
being viewed has not changed. The failures affect the application calendar
read path. This assessment does not change the [calendar contract](../../specs/application-calendar-contracts.md)
or establish a limit on scheduling or delivery.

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
