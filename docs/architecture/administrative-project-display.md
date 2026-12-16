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
