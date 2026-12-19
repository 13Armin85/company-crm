# Performance benchmarks — 2026-12-16

## Work-table follow-up — 2026-12-19

The completed synthetic before/after matrix covers 1,000, 10,000, 50,000 and
100,000 tickets with 10, 25, 50 and 100 concurrent connections. Responses,
ordering and totals matched. At 100,000 tickets, one measured page-ID query fell
from 1239.40ms to 351.06ms; at 100 connections the observed request P95 fell from
55594.3ms to 26054.0ms. Saturated latency remains above the 500ms objective.
These are in-process native PostgreSQL/Django samples, not production HTTP SLAs.
The 100,000-record comparison was repeated with a 30-second test connection
timeout after the first exercise hit its five-second connection limit.
Full metrics, caveats, warm role samples and plans are in
[`docs/work-table-performance-20261219.fa.md`](docs/work-table-performance-20261219.fa.md)
and [`docs/benchmarks/work-table-20261219.json`](docs/benchmarks/work-table-20261219.json).

## Active chart roster follow-up

Fresh read-only profiles used the same target database, one CPU, three roles and
three samples per role. Means below exclude the first sample. This small database
already had all 12 displayed idle people in the chart, so card counts stayed 12.

| Role            | Queries before / after | Warm ms before / after | HTTP status |
| --------------- | ---------------------- | ---------------------- | ----------- |
| Administrator   | 76 / 76                | 592.04 / 607.61        | 200         |
| Manager         | 77 / 77                | 652.03 / 624.07        | 200         |
| Ordinary member | 13 / 13                | 93.83 / 98.28          | 403         |

This follow-up establishes chart-only roster correctness and bounds workload
aggregation by the authorized chart people. It does **not** establish a latency
improvement in this small sample; timing changes can reflect shared-host noise.
The focused regression suite verifies that scoped aggregate results equal the
original counts and that unrelated assignment rows do not enable legacy fallback.

## Server comparison

The installed target and candidate used the same `plane-test` database, network,
one-CPU limit and three representative existing roles. Each endpoint was called
three times in read-only transactions; the first sample is excluded below. Times
are means of two warm samples, **not P95, browser navigation times or load-test
SLAs**. Parallel machine activity can affect elapsed time.

| Role / request              | Queries before → after | Warm ms before → after |
| --------------------------- | ---------------------- | ---------------------- |
| Administrator / work rows   | 46 → 38                | 524.74 → 518.76        |
| Administrator / counters    | 28 → 8                 | 193.61 → 90.31         |
| Administrator / team cards  | 99 → 73                | 683.34 → 583.04        |
| Unit manager / work rows    | 61 → 51                | 650.94 → 592.61        |
| Unit manager / counters     | 49 → 21                | 437.50 → 305.58        |
| Unit manager / team cards   | 98 → 74                | 694.16 → 613.21        |
| Ordinary member / work rows | 53 → 48                | 773.57 → 490.46        |
| Ordinary member / counters  | 43 → 18                | 643.26 → 215.58        |

The member team endpoint returned the same 403 before and after. Current-user
responses remained around 8–11 ms warm in this in-process sample. Work-row payloads
grew slightly because the requested ticket subtype is now included; payload
reduction is not claimed for those rows. This initial comparison preceded the
additional relation/export optimization, which is measured separately below.

## 10,000 synthetic records and 100 related companies

Native isolated PostgreSQL, Windows, four CPU threads, Python 3.14.7. Existing
performance-test limits were retained: fewer than 80 queries per scenario, less
than 10 seconds per API sample, exactly 100 returned rows per page and an exact
10,000-row export. The final observed samples were:

| Scenario                       | API seconds | Queries | Matching rows |
| ------------------------------ | ----------: | ------: | ------------: |
| Indexed numeric range          |      0.0990 |      19 |           400 |
| Compound filter/sort/aggregate |      0.2036 |      20 |          5520 |
| Relation path filter/sort      |      0.3718 |      30 |          3400 |
| Deterministic pagination       |      0.0910 |      19 |         10000 |

The CSV build completed with 10,000 rows in 1.9551 seconds. Before the relation
descriptor/request-read fixes, the relation API sample used 289 queries; an
intermediate per-query descriptor change reduced it to 153, and explicit
read-only POST reuse reduced it to 30. The original full CSV exercise was
interrupted during repeated child-schema work and has no completed baseline
export time; no invented speed multiplier is reported for it.

## Interpretation

These are reproducible request and query-count improvements. They do not prove
that every screen meets a 300ms P95 target, that browser memory/CPU fell by a
particular percentage, or that every account on every client computer becomes
equally fast. Capacity, cache-cold behavior, large custom fields and the remaining
one-CPU target limit require separate measurements.

## Synthetic concurrency

The disposable native test database contains 1000 synthetic records split between
the manager and member. Every role returned a populated 25-row page. These are
in-process Django request timings on a shared four-thread Windows test host;
they include connection/authentication work and are not production HTTP SLAs.
100 virtual users use at most 50 simultaneous database connections.

| Role          | Virtual users | In flight |  P50 ms |  P95 ms |  P99 ms | Requests/s | Error rate |
| ------------- | ------------: | --------: | ------: | ------: | ------: | ---------: | ---------: |
| administrator |            10 |        10 |  766.57 |  1227.1 |  1227.1 |        7.1 |        0.0 |
| administrator |            25 |        25 | 1852.54 | 3143.23 | 3166.68 |       6.47 |        0.0 |
| administrator |            50 |        50 | 2774.23 | 4290.65 | 5448.53 |       6.88 |        0.0 |
| administrator |           100 |        50 | 4621.45 | 7309.23 | 9282.66 |       6.64 |        0.0 |
| manager       |            10 |        10 |  1442.4 | 2128.22 | 2128.22 |       3.96 |        0.0 |
| manager       |            25 |        25 | 2447.83 | 3269.02 | 3329.16 |       6.09 |        0.0 |
| manager       |            50 |        50 | 3774.01 | 5021.98 |  5438.6 |       6.48 |        0.0 |
| manager       |           100 |        50 | 4899.64 | 8641.83 | 10064.4 |       7.02 |        0.0 |
| member        |            10 |        10 | 1184.87 | 1420.16 | 1420.16 |       6.84 |        0.0 |
| member        |            25 |        25 | 2064.24 | 2890.42 | 3106.56 |       6.45 |        0.0 |
| member        |            50 |        50 | 3412.07 | 5163.23 | 5578.21 |       6.37 |        0.0 |
| member        |           100 |        50 | 5728.37 |  8662.0 | 9928.77 |       6.52 |        0.0 |

The latency targets were **not** met under this synthetic saturation. This matrix
is capacity evidence and a regression workload, not a claim that the system can
serve 100 concurrent users with sub-500ms latency. No CPU/RAM reduction percentage
is claimed from it. The initial matrix with an empty manager page was discarded
in favor of this stricter populated-page run.
