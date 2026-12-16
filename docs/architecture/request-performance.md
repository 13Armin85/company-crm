# CRM request, query and storage boundaries

## Page loading

React Router owns route loading. Project sections enable their data queries only
while visible: members, settings, cycles, calendar, work and activity do not load
one another's datasets. Project work uses the same server-paginated task endpoint
as the main work list; overview loads ten recent rows and a separate aggregate
count. Pagination retains previous rows only inside the same workspace, personal
visibility, work category and selected project scope.

Opening the command palette with an empty search does not load work, people,
roles, units or routing rules. A debounced work search requests one ten-row page
instead of requesting every project's issues and statuses.

Shared identity, workspace membership and project states use shared React Query
keys. Concurrent initial mutations share one CSRF handshake. Session changes
cancel old requests, clear memory data and reject late responses/tokens. The
authentication boundary still validates navigation and focus; permission polling
and denied-refresh handling remain enabled.

## Cache and refresh policy

- Business query results are held in memory, without a new persistent cache.
- The default stale window is 30 seconds; inactive queries are collected after
  60 seconds. Page, schema, permission and live-widget hooks can use shorter
  explicit windows.
- Hidden-tab polling is disabled by default. Configuration does not poll just
  because it contains widgets; live widget data and notifications keep their own
  refresh policies.
- Canceled requests and HTTP 4xx responses are not retried by the shared default.
  Transient network/server failures receive at most one retry.
- Ordinary record writes refresh dependent records, reports and work/project
  statistics. They do not reload navigation, form definitions or organization
  permissions. Unknown adapters and organization/configuration writes retain
  broad invalidation so authorization changes remain visible.
- Backend authorization reuse belongs to one GET/HEAD request's ContextVar.
  Entity/user/action and workspace/page keys are separate. The dispatch `finally`
  clears the scope; mutations and subsequent requests recompute authorization.

Public PWA assets and saved user interface preferences are separate concerns;
this change does not erase user preferences or disable static offline assets.

## Reference filters

Canonical recipient columns use native recipient options. Configured user, role
and unit columns resolve readable names in SQL within the authorized source row
and workspace scope. Scalar and multiple values are supported; opaque filter
tokens still represent the original stored value. Options are searched and
paginated on the server, without downloading a complete user directory.

## Database growth and diagnosis

Run the read-only management command in the API environment:

```sh
python manage.py database_health --limit 20
```

The JSON report contains database bytes, the largest tables and indexes,
estimated live/dead rows, scan counters and last automatic vacuum/analyze times.
It executes three SELECT statements and accepts a bounded limit (1–100).
Statistics are estimates and index counters depend on the last statistics reset;
an unused index in a short measurement window is not a reason to delete it.

Existing Celery cleanup jobs already bound API logs to 14 days, webhook delivery
logs to 14 days and email delivery logs to seven days by default. They preserve
the existing migration-log exclusion and retain 20 page/description versions.
These are configured in `plane/settings/common.py` and scheduled in
`plane/celery.py`; deployment operators must monitor Beat/worker execution.
Reducing reads does not shrink existing database files. Actual server sizes,
vacuum execution and retention-job health require a separate server measurement.
This work does not delete or archive tickets, attachments or access/audit history,
change retention settings, rebuild indexes or run VACUUM on an existing database.

## Local regression evidence (2026-12-15)

The database comparison used the same isolated PostgreSQL 15.20 instance, Django
5.2.15 and a frozen `cbd60b7` source snapshot. It did not use a deployed database.

| Scenario                                                 |               Before |                     After |
| -------------------------------------------------------- | -------------------: | ------------------------: |
| Generic record list, one row                             |       25 SQL queries |            20 SQL queries |
| Same list, 25 rows                                       |      217 SQL queries |            20 SQL queries |
| 25 repeated checks of one page permission in a GET scope | 75 extra SQL queries |       0 extra SQL queries |
| Sequential mounting of 100 identity consumers            |      Regression test | 1 shared identity request |
| 20 concurrent initial writes                             |      Regression test |   1 shared CSRF handshake |

Tests cover reference option names/search/filter tokens, single/multiple values,
permission revocation and isolation, project paging, scoped placeholders,
unchanged-permission renders, CSRF/session races, report invalidation and log
retention. These measurements describe the tested paths, not a latency guarantee
for every page or the production dataset. No server publication was performed.

The subsequent workflow release on 2026-12-15 included these changes on the main
and test server ports. See [ticket handoff verification](workflow-ticket-handoffs.md)
for the release scope, backups and server acceptance evidence.

Validation completed: 63 distinct targeted API tests (62 existing/added tests plus
the additional real-page query budget), 61 frontend tests, TypeScript, frontend
lint/format, Python lint for the new command/helper/tests, and a production web
build. Docker Desktop could not start reliably on this workstation, so API tests
used an isolated native PostgreSQL instance bound to localhost instead of the
Docker test stack. The temporary database process was stopped afterward.
