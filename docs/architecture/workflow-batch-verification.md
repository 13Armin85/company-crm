# Workflow regression matrix — 2026-12-15

The batch suite completed 256 workflow instances in 32 combinations: eight work
subtypes × project/standalone scope × recipient input present/removed. Each case
keeps eight instances live together, alternates creators and developers, and
checks that advancing one instance leaves the others at their own stage.

| Check                                          | Completed |
| ---------------------------------------------- | --------: |
| Workflows reaching the configured end          |       256 |
| Successful referral/status mutations           |     1,920 |
| Testing-failure correction and retest loops    |       128 |
| Stale-revision requests rejected               |       256 |
| Unauthorized workflow-action attempts rejected |        64 |

The subtypes were support solved, bug, feature, update, IT service, other, phone
and administrative. Each uses its published form; removing the recipient input
does not create an invisible requirement. Phone interval inputs are absent in
this matrix's custom form; the separate regressions cover the dedicated phone
form. Both the native API and the engine API are exercised.

Each group publishes a new workflow version while one instance retains the old
version. Tests verify version pinning, role candidate groups, exact native
recipient sets, creator-owned testing stages, final closure and one end-step run
per instance. Pending instances must remain unchanged after each completed
record. True same-record concurrency is covered by the separate approval test
in the existing workflow suite; the batch suite itself sends mutations serially.

The separate broad regression run also passed 117 cases covering approval,
rejection, delegation, absence, calendar deadlines, pause/resume, extension,
inbox, project routing, missing fields, configuration validation and real session
cookies. The frontend default-choice fix passed 37 cases plus browser checks in
the actual settings-dialog component at three viewport widths and both themes.

These tests used an isolated native PostgreSQL database on localhost and synthetic
accounts. They did not create or alter production tickets and are not a server
throughput benchmark. No local Docker deployment was used. The municipality
default fix was published to the main and 2026 test ports, with exact web asset
hashes verified and backend/database/worker containers retained unchanged.
