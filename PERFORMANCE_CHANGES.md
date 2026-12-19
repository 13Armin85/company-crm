# Performance changes — 2026-12-16

## Work tables and workflow follow-up — 2026-12-19

The work table selects authorized page IDs before projecting assignment-history
flags. Correlated assignment/activity/notification probes therefore run while
hydrating the page, rather than inside the DISTINCT query before LIMIT. The
original visibility predicates, deduplication, ordering and total counts remain.
Already hydrated native rows supply categories, type defaults and deadline
badges; rich descriptions remain deferred. Managed-person sets are reused only
within a read request, with copies returned to callers and no persistent cache.
Sampled monitoring adds fixed technical stage timings without SQL or user data.

Separate correctness changes use a full company workday for day budgets, keep
Thursday's actual four-hour capacity, repair imported numbering counters without
renumbering saved records, and let published workflows resolve active recipients
without granting general project membership. Their current ticket scope is
explicitly bounded by the active workflow assignment. Administrative project
context inputs retain the native ticket's status scope. See the release report
in `docs/work-table-performance-20261219.fa.md` for final measurements and limits.

## Organization filter follow-up

The subsequent roster correction also limits cards and role options to people
actually recorded as active unit members or managers in this workspace. The
same roster is used by detail lookups and daily idle summaries. Project and
manager scopes remain an intersection, never a way to include non-chart users.
Workload aggregates now accept an optional people queryset, keeping unrelated
assignments out of their results without adding a separate roster query.

Team-card unit choices now come from the active organization chart, including
empty units and parent paths. Scoped viewers see the units of authorized people
and their ancestors. Role choices come from active assignments of scoped people,
independent of the idle-card result. Members may belong to multiple units, and
unit managers are included in their units. Descendant filtering follows the
stored parent links. The frontend no longer invents filter options from cards.

The requested one-way data merge is implemented in `scripts/crm_sync/` with
read-only source snapshots, recursive JSON-field merging, test-side conflict
preservation, private baselines and one-way attachment copying. The first merge
inserted 5871 rows; the successful follow-up inserted none and applied 33 updates.
One test-only reserved number received the authorized `TEST-` prefix. Shared
native identifiers and independent test records remain intact. Immutable source
workflow/form snapshots retain separate identities when test snapshots differ.
The user explicitly selected **manual operation only**: no timer or persistent
service is installed, and main changes do not propagate until the next manual run.
Earlier failed merge attempts rolled back their database transaction.

## Product fixes

Daily-report suggestions now contain real tickets, confirmed calendar events and
confirmed ticket support intervals. Workflow decisions are not suggested, and
ticket status/referral/comment audit phrases are not proposed as report content.
Historical saved reports are preserved.

Saved telephone intervals are carried into suggestions, ticket selection and the
server's report save path. A call entered on another date is suggested on its
actual call day. Future calls are not offered as completed work. Explicit report
times take precedence. A confirmed support interval replaces the duplicate
generic suggestion for its ticket. Customer-less telephone tickets retain their
times through their existing entity sidecar; no customer or activity is invented.

Both work tables display **دسته‌بندی تیکت** with the existing server-filter UI.
Options and filters use authorized rows across pages. Empty categories, CSV
export, existing saved layouts, project/standalone work and hidden native field
policies are accounted for. The existing status category (`todo/in_progress/done`)
is kept separate from the ticket subtype.

## Performance and monitoring

- Reuse resolved field descriptions per query/capability and export operation.
  Mutable relation querysets are never shared. Each download creates a fresh
  authorized query and verifies the fingerprint.
- Enable the existing request-local caches explicitly for read-only query and
  table POST handlers. All record/permission mutations retain their uncached path.
- Integrate the existing request-local RBAC/organization reuse, grouped team
  workload, lighter distinct counts, deferred rich descriptions, avatar preloads,
  stable widget keys, bounded date formatter caches and bounded remote options.
- Keep session validation on navigation while sharing current-user data among
  row controls. Deduplicate CSRF handshakes and preserve abort/listener cleanup.
- Add opt-in sampled API timings: duration, SQL duration/count, status, response
  bytes, endpoint name and generated request ID. SQL text, parameters, cookies,
  customer data and actual path/query strings are never logged by this monitor.
  `CRM_PERFORMANCE_SAMPLE_RATE=0` disables SQL wrapping; optional timing headers
  require the separate `CRM_PERFORMANCE_HEADERS=1` setting.
- Correct Caddy rate-limit ordering and separate content-hashed asset downloads
  from page requests. The existing headers and compression remain in place.
- Add an isolated Vitest configuration without route-generation, HMR or PWA-build
  plugins, plus an opt-in synthetic three-role load exercise.

## Schema and compatibility

No Django migration, new production index, persistent record cache, service
removal or data rewrite is introduced. Existing settings and table definitions
are not overwritten to add the new column; the read representation is upgraded.
New response fields are additive.

The release manifest is generated from the reviewed source paths, excluding
environment files, credentials, scratch databases and build/deployment caches.
Detailed earlier work is also recorded in `docs/architecture/request-performance.md`,
`docs/architecture/performance-followup.md`, `docs/architecture/condition-verification.md`
and the workflow verification documents. Their historical results must not be
mistaken for this release's final test run.

## Source references

| File                                                      | Line |
| --------------------------------------------------------- | ---: |
| `apps/api/plane/app/services/daily_report_draft.py`       |   83 |
| `apps/api/plane/app/services/daily_reports.py`            |  634 |
| `apps/api/plane/app/services/entity_issue_types.py`       |  170 |
| `apps/api/plane/app/services/work_table_columns.py`       |  129 |
| `apps/api/plane/app/services/work_table_serialization.py` |   13 |
| `apps/api/plane/app/services/surface_config.py`           |  349 |
| `apps/api/plane/app/services/entity_legacy.py`            |  607 |
| `apps/api/plane/app/services/entity_query.py`             |  267 |
| `apps/api/plane/app/services/entity_view_export.py`       |   89 |
| `apps/api/plane/middleware/performance.py`                |   15 |
| `apps/web/app/crm/daily-report/model.ts`                  |   54 |
| `apps/web/app/crm/engine/work-table.tsx`                  |  163 |
| `apps/web/caddy/Caddyfile`                                |    6 |

## Reviewed release file manifest

- `PERFORMANCE_AUDIT.md`
- `PERFORMANCE_BENCHMARKS.md`
- `PERFORMANCE_CHANGES.md`
- `PERFORMANCE_DEPLOYMENT.md`
- `PERFORMANCE_ROLLBACK.md`
- `PERFORMANCE_TEST_RESULTS.md`
- `apps/api/plane/app/services/access_control.py`
- `apps/api/plane/app/services/daily_report_draft.py`
- `apps/api/plane/app/services/daily_reports.py`
- `apps/api/plane/app/services/dashboard_team.py`
- `apps/api/plane/app/services/entity_issue_types.py`
- `apps/api/plane/app/services/entity_legacy.py`
- `apps/api/plane/app/services/entity_query.py`
- `apps/api/plane/app/services/entity_records.py`
- `apps/api/plane/app/services/entity_rules.py`
- `apps/api/plane/app/services/entity_view_export.py`
- `apps/api/plane/app/services/organizational_tasks.py`
- `apps/api/plane/app/services/surface_config.py`
- `apps/api/plane/app/services/table_page.py`
- `apps/api/plane/app/services/ticket_core.py`
- `apps/api/plane/app/services/user_labels.py`
- `apps/api/plane/app/services/work_recipients.py`
- `apps/api/plane/app/services/work_table_columns.py`
- `apps/api/plane/app/services/work_table_export.py`
- `apps/api/plane/app/services/work_table_serialization.py`
- `apps/api/plane/app/services/workflow_actions.py`
- `apps/api/plane/app/services/workflow_engine.py`
- `apps/api/plane/app/services/workflow_ticket_assignment.py`
- `apps/api/plane/app/views/workspace/entity.py`
- `apps/api/plane/app/views/workspace/entity_views.py`
- `apps/api/plane/app/views/workspace/task_table.py`
- `apps/api/plane/db/management/commands/database_health.py`
- `apps/api/plane/middleware/performance.py`
- `apps/api/plane/settings/common.py`
- `apps/api/plane/tests/contract/app/test_administrative_status.py`
- `apps/api/plane/tests/contract/app/test_condition_role_matrix.py`
- `apps/api/plane/tests/contract/app/test_crm_load_performance.py`
- `apps/api/plane/tests/contract/app/test_daily_report_work_sources.py`
- `apps/api/plane/tests/contract/app/test_export_descriptor_performance.py`
- `apps/api/plane/tests/contract/app/test_performance_monitoring.py`
- `apps/api/plane/tests/contract/app/test_render_query_budget.py`
- `apps/api/plane/tests/contract/app/test_request_performance.py`
- `apps/api/plane/tests/contract/app/test_team_card_counts.py`
- `apps/api/plane/tests/contract/app/test_ticket_eight.py`
- `apps/api/plane/tests/contract/app/test_ticket_type_work_column.py`
- `apps/api/plane/tests/contract/app/test_workflow_batch.py`
- `apps/api/plane/tests/contract/app/test_workflow_ticket_operations.py`
- `apps/api/plane/tests/fixtures/entity_condition_cases.json`
- `apps/api/plane/tests/unit/utils/test_condition_conformance.py`
- `apps/web/app/crm/access/api.ts`
- `apps/web/app/crm/api/client.ts`
- `apps/web/app/crm/api/csrf-performance.test.ts`
- `apps/web/app/crm/api/issues.ts`
- `apps/web/app/crm/api/projects.ts`
- `apps/web/app/crm/api/reports.ts`
- `apps/web/app/crm/api/ticket.ts`
- `apps/web/app/crm/api/user.ts`
- `apps/web/app/crm/api/workflow.ts`
- `apps/web/app/crm/api/workspace.ts`
- `apps/web/app/crm/assistant/assistant.test.tsx`
- `apps/web/app/crm/assistant/composer.tsx`
- `apps/web/app/crm/assistant/widget.tsx`
- `apps/web/app/crm/components/command-palette.tsx`
- `apps/web/app/crm/components/header-tools.tsx`
- `apps/web/app/crm/components/issue-row.tsx`
- `apps/web/app/crm/daily-report/components.tsx`
- `apps/web/app/crm/daily-report/daily-report-page.tsx`
- `apps/web/app/crm/daily-report/daily-report.test.tsx`
- `apps/web/app/crm/daily-report/model.ts`
- `apps/web/app/crm/dashboard/api.ts`
- `apps/web/app/crm/engine/api.ts`
- `apps/web/app/crm/engine/choice-transports.test.tsx`
- `apps/web/app/crm/engine/conditions/condition-conformance.test.ts`
- `apps/web/app/crm/engine/default-value-editor.tsx`
- `apps/web/app/crm/engine/main-table-grid.test.tsx`
- `apps/web/app/crm/engine/main-table-grid.tsx`
- `apps/web/app/crm/engine/referral-cache.test.ts`
- `apps/web/app/crm/engine/surface.tsx`
- `apps/web/app/crm/engine/table-column-filter.tsx`
- `apps/web/app/crm/engine/table-tab-picker.tsx`
- `apps/web/app/crm/engine/ticket-actions.test.tsx`
- `apps/web/app/crm/engine/ticket-refresh.test.ts`
- `apps/web/app/crm/engine/work-table-status.test.tsx`
- `apps/web/app/crm/engine/work-table.tsx`
- `apps/web/app/crm/pages/issues.tsx`
- `apps/web/app/crm/pages/project-detail.tsx`
- `apps/web/app/crm/pages/roles.tsx`
- `apps/web/app/crm/project-task-menus.test.tsx`
- `apps/web/app/crm/render-performance.test.ts`
- `apps/web/app/crm/report-cache.test.ts`
- `apps/web/app/crm/report-cache.ts`
- `apps/web/app/crm/request-performance.test.ts`
- `apps/web/app/crm/table-hooks.ts`
- `apps/web/app/crm/table-page-scope.test.ts`
- `apps/web/app/crm/table-query.ts`
- `apps/web/app/crm/task-pages.test.tsx`
- `apps/web/app/crm/ticket/referral-policy.test.tsx`
- `apps/web/app/crm/ticket/ticket-five.test.tsx`
- `apps/web/app/crm/ticket/ticket-header.tsx`
- `apps/web/app/crm/ticket/ticket-panel.tsx`
- `apps/web/app/crm/types.ts`
- `apps/web/app/crm/utils.ts`
- `apps/web/caddy/Caddyfile`
- `apps/web/styles/assistant.css`
- `apps/web/styles/engine.css`
- `apps/web/vitest.config.ts`
- `docs/architecture/condition-verification.md`
- `docs/architecture/default-choice-inputs.md`
- `docs/architecture/dropdown-stability.md`
- `docs/architecture/performance-followup.md`
- `docs/architecture/request-performance.md`
- `docs/architecture/workflow-batch-verification.md`
- `docs/architecture/workflow-ticket-handoffs.md`
- `packages/tailwind-config/crm-theme.css`
- `packages/ui/src/form-fields/compact-multi-selector.tsx`
- `packages/ui/src/form-fields/member-select.tsx`
- `packages/ui/src/form-fields/persian-date-picker.tsx`
- `packages/ui/src/form-fields/persian-date-utils.ts`
- `packages/ui/src/form-fields/searchable-select.tsx`
- `packages/ui/src/hooks/use-stable-options-panel.ts`
- `packages/ui/src/index.ts`
- `packages/ui/src/schema-form/rules.ts`
- `packages/ui/src/schema-form/schema-form.tsx`
