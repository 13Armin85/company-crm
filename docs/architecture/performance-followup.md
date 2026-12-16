# Performance follow-up — 2026-12-16

## Scope and invariants

This change reduces repeated reads and formatting work. It does not remove any
columns, recipients, filters, workflow actions, widgets, deadline behavior or
authorization checks. It adds no persistent record cache, retention deletion,
database schema migration or new index. Permission and organization reuse is
limited to the existing GET/HEAD request ContextVar; writes and later requests
recompute their authorization state.

## Server baseline

The installed production API was profiled under a PostgreSQL read-only
transaction. The following are warm, second-request observations, not end-to-end
browser timings or throughput guarantees.

| Request               | Role          | SQL queries | Elapsed ms |
| --------------------- | ------------- | ----------: | ---------: |
| Work page             | Administrator |          44 |        521 |
| Work page             | Unit manager  |          61 |        619 |
| Work counters         | Administrator |          28 |        178 |
| Work counters         | Unit manager  |          49 |        458 |
| Team cards            | Administrator |          99 |        701 |
| Team cards            | Unit manager  |          98 |        692 |
| Work value projection | Unit manager  |          81 |      1,290 |

Only aggregate numeric results and code call-site names were retained locally.
The complete SQL log was not transferred: automatic approval review rejected
that transfer, and a server-side numeric summary was used instead. A subsequent
attempt to profile the candidate in a separate read-only server container was
also rejected for lack of current explicit server authorization. Consequently,
there is no candidate-on-production performance claim in this report.

## Changes

- Share immutable permission catalog inputs, request time, delegation context and
  organizational task scope within a read request. Cache keys retain workspace,
  actor and explicit time boundaries; effective custom/direct grants and DENY
  handling remain in the existing evaluator.
- Return immediately from native response masking when the response contains no
  UUID-bearing records, and collect candidate objects only once for mixed native
  envelopes. Record-bearing responses retain their field policy masking.
- Find built-in administrator membership in the administrator-list query itself;
  custom/direct permission holders still pass the effective permission evaluator.
- Compute team workload as two SQL aggregates per recipient, instead of loading
  every open work item and assignment into Python. Current assignment relations
  remain authoritative; direct legacy assignment is only a fallback. Project,
  archive, draft, status and real deadline scopes remain unchanged.
- Count distinct table models through their primary keys without carrying rich
  descriptions through a DISTINCT wrapper. Grouped and DISTINCT ON queries retain
  their existing counting path. Table serializers defer unused description JSON
  and fetch recipient/creator avatars with their related rows.
- Reuse at most 32 Intl configurations for zoned dates and at most 32 Persian
  clock configurations. Every call still formats its supplied instant; no record,
  date result or account value is stored. Static conditions no longer calculate
  today's date when their comparison does not use it.
- Plain text without markup/entity delimiters avoids repeated HTML sanitization;
  encoded and actual markup still follow the existing sanitization path.
- Server-filtered table headers no longer derive unused local filter choices from
  every row. Local-only table filters retain their page-derived choices.
- Widget data keys depend on workspace, widget ID, type and config. Moving,
  resizing or renaming a widget does not restart its data query. Actual config
  changes still fetch data; requests now receive their query AbortSignal.

## Isolated before/after evidence

Both query samples used synthetic records in the same native PostgreSQL test
environment. These are local regression budgets, not the server timings above.

| Scenario                                                  |                         Before |            After |
| --------------------------------------------------------- | -----------------------------: | ---------------: |
| Ten repeated organizational scope reads, manager          |                     50 queries |        0 queries |
| Ten repeated organizational scope reads, member           |                     20 queries |        0 queries |
| Masking a count-only envelope                             |                     19 queries |        0 queries |
| Administrator candidate listing with custom/direct grants |                     59 queries |       45 queries |
| Work page, manager                                        |                     57 queries |       49 queries |
| Work page, member                                         |                     51 queries |       46 queries |
| Formatter construction in 250 date-row iterations         |                          1,750 |                2 |
| Same date-row microbenchmark                              |                         298 ms |            52 ms |
| Twenty widget layout changes                              | Previously different data keys | One data request |

The date microbenchmark includes assertions and formatting only. It does not mean
that the whole application loads six times faster. The grouped workload test
also checks 40 multi-recipient items plus direct-assignment and project items:
counts are exact and the implementation issues two grouped SQL reads.

## Verification and limits

- Twelve frontend suites passed: 3,118 cases covering shared condition semantics,
  dates, table rendering, filters, requests, session cancellation and countdowns.
- The targeted API regression run passed 119 cases, including roles, immediate
  revocation, project visibility, table values, workflow handoffs and team counts.
- Two old team-detail expectations were excluded from that final run: they expect
  a non-manager with a widget grant to see unrelated company members. Both were
  reproduced as failures using the original pre-change team functions; the
  existing organizational/project read scope was preserved.
- An initially attempted broader authentication suite needs a separate Redis
  service for magic-login tokens; that local service was not available. Its
  failure is not counted as a passing authentication test.
- An old team-count fixture assumed a duration clock keeps running in review.
  The fixture now tests an overdue legacy date, and an additional test verifies
  the current rule: duration is overdue only while explicitly in progress.
- Edge interactions passed with 25 rendered rows at desktop, 390px dark mode and
  320px widths: multi-selection, status, remote filtering, clearing, column
  resizing and an advancing countdown. Twenty widget layout updates kept one
  data request; changing its filter produced the second. No uncaught browser
  errors or horizontal document overflow occurred in those scenarios.
- TypeScript, frontend lint/format and the production frontend build passed.
  The newly formatted small Python modules and new query-budget test pass Ruff;
  unchanged legacy formatting warnings elsewhere were not presented as clean.

The reviewable build artifacts are prepared locally. No candidate code from this
follow-up has been installed on either server port. Server comparison, backups
and publication require the explicit authorization requested after the automatic
review rejection.
