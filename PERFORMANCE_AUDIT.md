# Performance audit — 2026-12-16

## Active organization roster follow-up

The repeated performance attachment has the same normalized text as the prior
35-section guide. Existing performance/security changes remain in the release.
The additional roster requirement is explicit: team cards now intersect active
workspace membership with active organization-unit membership or unit management.
A role alone, project membership alone or membership in a disabled unit does not
create a card. Existing administrator/busy-user exclusions and viewer scope remain.

Workload aggregates use that same people queryset as a SQL subquery. They no
longer return counts for unrelated users. The authoritative assignment check
still considers all assignments before applying the direct-assignee fallback.
An empty chart skips workload and presence queries. Organization edits are read
again on the next request, without a shared or long-lived roster cache.

## Coverage of the 35-section instruction

This maps the supplied instruction to concrete release evidence. A measured
improvement is not treated as proof that every module or numerical target passes.

| Section                         | Implementation, evidence, or explicit limit                                                                                                                                                    |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1 — Preserve behavior           | Authorization boundaries retained; the requested chart-only roster is an explicit product correction, covered by 20 passing cases.                                                             |
| 2 — Diagnose delays             | Target-side read-only role profiles, database snapshot and synthetic export/concurrency measurements recorded.                                                                                 |
| 3 — Performance goals           | Query-count/export improvements measured; universal latency, CPU and RAM reduction targets are not claimed.                                                                                    |
| 4 — Source/dependencies         | Monorepo builds and affected hot paths reviewed on isolated branches; a manual review of every line of every module is not claimed.                                                            |
| 5 — Differences between users   | Administrator, manager and ordinary-member profiles; permission/exception/session regressions covered in the earlier runs. Different physical client machines were not tested.                 |
| 6 — Authentication/session      | Current-user/CSRF deduplication retains navigation verification, cancellation, account switching and BFCache isolation.                                                                        |
| 7 — RBAC                        | Request-local permission and organization reuse; no account-specific shared cache and no permission relaxation.                                                                                |
| 8 — Ticket queries              | Scoped visibility, authoritative assignments, lean counters and SQL-scoped chart workload.                                                                                                     |
| 9 — PostgreSQL                  | Read-only EXPLAIN and query counts; relation descriptors/exports avoid repeated schema construction.                                                                                           |
| 10 — Indexes                    | Existing target index inventory reviewed; no speculative index or migration justified for the measured small database.                                                                         |
| 11 — Persian search/filters     | Existing Persian search and identifier semantics retained; ticket-category filtering uses authorized server rows. No unmeasured search-engine replacement.                                     |
| 12 — Table APIs                 | Category values/options/exports and field masking covered; pagination limits retained.                                                                                                         |
| 13 — Separate rows/counts       | Existing count envelopes and row requests stay separate; irrelevant field-policy work skipped for count-only responses.                                                                        |
| 14 — Client cache               | Stable query keys, private cancellation, targeted invalidation and session isolation tests.                                                                                                    |
| 15 — Prefetch                   | Existing bounded loading and route splitting retained; no speculative private-data or full-database preload.                                                                                   |
| 16 — Rendering                  | Bounded date formatters/stable options and widget layout request tests; actual browser checks at 1280/390/320 px.                                                                              |
| 17 — State                      | Existing state providers retained; cache identity/invalidation changes tested without replacing state-management dependencies.                                                                 |
| 18 — Dashboard                  | Two workload aggregates, stable widget requests, chart-derived filters and chart-only card roster.                                                                                             |
| 19 — Application shell          | Route/session safety retained; no navigation-verification removal without an equivalent security proof.                                                                                        |
| 20 — Bundles                    | Full monorepo production build passed previously; the roster follow-up changes backend code only. No unmeasured bundle-size reduction percentage.                                              |
| 21 — Redis/Valkey               | Existing persistence, capacity, session and eviction configuration preserved; absent native-test Redis integration remains documented.                                                         |
| 22 — Payloads                   | Lean field selection retained; the requested category adds a small payload rather than an invented response-size reduction.                                                                    |
| 23 — Caddy/network              | Limiter ordering corrected; assets/pages have separate budgets; compression, security headers, immutable assets and missing-asset 404 verified.                                                |
| 24 — PWA                        | Private API/session safety preserved; browser asset/cache checks and prior PWA regressions retained.                                                                                           |
| 25 — Linux/containers           | Existing resource budgets, networks, volumes and port mappings preserved; target-only images with backup/rollback.                                                                             |
| 26 — Real time                  | Existing websocket/notification protocols retained; a separate room/concurrent-connection benchmark has not been completed.                                                                    |
| 27 — Monitoring                 | Opt-in sampled numeric API/SQL timings; no SQL text, customer values, cookies or actual request paths logged by the monitor.                                                                   |
| 28 — Load testing               | Populated 1000-record/10–100-user matrix and 10k export benchmark completed. A 100k matrix and physical-client lab are not completed.                                                          |
| 29 — Existing performance tests | Existing 10k query/time/export assertions retained and passed; no threshold inflation.                                                                                                         |
| 30 — Numerical targets          | Saturated synthetic P95 targets remain unmet; exact observed percentiles are published in the benchmark report.                                                                                |
| 31 — Feature regression         | Broad previous API/frontend runs and their remaining failures are recorded; the new roster suite passes all 20 cases.                                                                          |
| 32 — Quality checks             | Full lint/types/build evidence retained; pre-existing unrelated formatting and environment/platform test failures remain explicit.                                                             |
| 33 — Order of changes           | Evidence before changes, isolated branches, focused tests, source hashes and target-only deployment.                                                                                           |
| 34 — Documentation              | Six root performance reports contain changes, measurements, tests, deployment and rollback evidence.                                                                                           |
| 35 — Final constraints          | Production and test publication is explicitly authorized by the latest request. No registry push, destructive cleanup, permission bypass or automatic data sync; manual sync remains selected. |

## Scope and evidence

The initial deployment target was **192.168.10.20:2026**, Compose project
`plane-test`. The user's subsequent explicit instruction extends publication to
both `plane-production` (80/443) and `plane-test` (2026/2027). Each environment
retains its own configuration and database; this is not a data synchronization.
No local application deployment or container-registry push is required.
The working tree already contained unpublished performance, workflow, condition,
dropdown and assistant changes. They were preserved and included in regression
review; this work does not claim to have originated all those changes.

The hot paths reviewed include authentication/session isolation, permissions,
organizational/project visibility, work-table paging/filter/options/export,
entity queries and relational exports, daily reports, telephone intervals,
dashboard aggregation, frontend query cancellation, rendering/date formatting,
route splitting, PWA caching, Caddy and deployment resource limits. A complete
manual examination of every line of every Plane module is **not** claimed.

## Confirmed findings

| Priority | Finding                                                                           | Source and correction                                                                                                                                                |
| -------- | --------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| High     | Internal workflow decisions were offered as daily work                            | `daily_report_draft.suggestions`: remove decision suggestions; audit operations may identify a relevant ticket but are not its report text                           |
| High     | Telephone dates/times were stored but omitted from ticket suggestions and pickers | `entity_issue_types.report_phone_interval`, `daily_reports`, daily-report model/components: reuse the saved interval on its actual day; preserve explicit user times |
| Medium   | Ticket subtypes were absent from work-table presentation/options/export           | `work_table_serialization`, `work_table_columns`, `surface_config`, `WorkTable`: native type label and server-side scoped dropdown                                   |
| High     | Every relational CSV cell rebuilt the related schema/authorization context        | `entity_view_export.export_field`: operation-local metadata reuse; fresh query/access/fingerprint at download                                                        |
| High     | Read-only query POSTs missed request-local reuse                                  | `EntityPolicyMixin.read_only_post`, query/table endpoints: explicit opt-in; record mutations remain uncached                                                         |
| Medium   | Repeated structural relation descriptions rebuilt child queries                   | `EntityQuery.describe`: per-query and per-capability metadata cache, independent mutable child querysets                                                             |
| High     | Count-only envelopes loaded irrelevant field policies                             | Existing `entity_legacy` optimization returns before native-policy reads for envelopes without record IDs                                                            |
| Medium   | Permissions/organizational scope were repeatedly calculated                       | Existing request-local reuse retains actor/workspace/time keys and does not survive later requests                                                                   |
| Medium   | Team workload loaded individual open assignments                                  | Existing `company_workload` uses two grouped aggregates, preserving multi-recipient and legacy fallback semantics                                                    |
| Medium   | Static rate-limit handler ran after terminal `handle` routes                      | Caddy ordering corrected; HTML retains its intended 300/minute cap, hashed assets use a separate configurable 3000/minute budget                                     |
| Medium   | Rendering rebuilt date formatters and local choices                               | Existing bounded formatter caches and server-filtered header changes preserve values and controls                                                                    |

## Database and infrastructure

The target database audit found 172 tables, 1183 indexes, approximately 23.7 MB
of relations including 15.7 MB of indexes, seven connections against a limit of
60, and no lock waiters in that snapshot. These are aggregate measurements, not
customer or account data. A bounded read-only visibility plan returned 25 rows
in 3.184 ms with 52 shared-hit blocks and zero shared-read blocks.

No additional production index, schema migration, data retention deletion,
Valkey eviction/persistence change or worker-count increase was justified by
that snapshot. Sequential scans on very small relations are not by themselves
evidence that another index is needed. PostgreSQL statistics on the copied test
database are estimates and are not an inventory of production records.

The server has eight CPU threads and about 7.4 GB RAM. The target API was limited
to one worker, one CPU and 768 MB; the main stack shares the machine. Worker and
database limits are preserved instead of increasing them without a capacity test.

## Requirements retained and limits

- Navigation authentication, logout/account switching, BFCache protection,
  CSRF, private-query cancellation and permission revocation remain enforced.
- No shared cache contains CRM rows or account-specific field descriptions.
  Authorization reuse is limited to one read operation/request.
- Pagination, filters, counts, grouping, CSV safety, record IDs, assignment
  history, dynamic forms, workflow versioning, Persian/RTL and PWA behavior are
  retained. Existing reports and historical decision items are not deleted.
- Counts remain separate from work-row requests. Required dynamic totals are
  still computed; callers that depend on them are not silently changed.
- Existing route splitting, background widget queries, cancellation and targeted
  invalidation are retained. The change does not add an eager preload of private
  CRM data or introduce unrestricted speculative requests.
- Compression and immutable hashed-asset caching remain enabled. Private API
  responses remain outside shared/PWA asset caches.
- No heavy load test targets the production stack. Synthetic concurrency runs
  use a disposable native PostgreSQL test database; 100 virtual users are capped
  at 50 simultaneous connections for database headroom.
- Per-account tests on different physical client computers, a 100k-record load
  matrix and laboratory LCP/INP/CLS measurements have not been completed. No
  universal sub-100ms navigation or whole-system speed multiplier is claimed.

See the companion changes, benchmarks, test-results, deployment and rollback
documents for concrete evidence and remaining limits.
