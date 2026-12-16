# Administrative ticket project labels

Some existing administrative tickets have a selected project in the entity
sidecar's `data.project` while their native ticket remains workspace-scoped.
The fixed project column previously read only the native relation and displayed
“خارج از پروژه” for these records.

Work-table serialization now adds optional `item.project_context` for these
administrative tickets. The selected project must be valid, belong to the same
workspace and pass the current viewer's project visibility policy. Hidden native
project fields remove the context through the same response mask. Projects are
resolved in one batch for the authorized page, not once per ticket.

Both work-row presentations and CSV use the selected project's name. A real
native project takes precedence. The mapper preserves workspace scope and the
existing mutation routes, identifiers, numbering, workflow and access rules.
Records with no valid visible project retain their existing fallback. No stored
ticket or access boundary is rewritten to repair a display label.

Validation: 11 backend cases passed, including existing initial-project attach
and ticket-category regressions. Frontend mapper/filter/action tests passed all
32 cases. Changed-file lint, web typecheck and production build passed. Existing
native project selection and attachment behavior remains covered by its tests.
Four additional table-render/status cases passed, including a direct assertion
that the selected project replaces the outside-project label and that an
unselected ticket retains its fallback.

Application revision `3220d56cfd56d51387ada92b90676d56787fae09` was published to
`http://192.168.10.20:2026`. Candidate API hashes (1069 files), web index hash,
Django checks and the post-release read-only check passed: all three existing
administrative tickets with a stored project now expose the selected name while
their native scopes remain unchanged. Main API/web and target proxy IDs/start
times were unchanged. Private backup and exact preceding Compose configuration:
`/home/plane/crm-admin-project-20261216`. Application rollback restores that saved
configuration and recreates only `api worker beat-worker web` with `--no-build
--no-deps`; it does not restore an old database over later work.
