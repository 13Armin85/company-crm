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

## Scope and evidence

The requested deployment target is **192.168.10.20:2026**, Compose project
`plane-test`. Port 80/443 belongs to `plane-production` and is outside this
release. No local application deployment or container-registry push is required.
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
