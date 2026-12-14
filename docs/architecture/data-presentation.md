# Data presentation boundaries

The form definition controls input cardinality and validation. A table projection
controls how stored data is shown. These are separate contracts: a legacy single
recipient input must not cause a table to discard other current assignments.

## Backend

`views/workspace/task_table.py` parses the request, checks scope, filters and pages
the authorized queryset. `services/work_table_serialization.py` receives only that
page and prepares its presentation. It does not decide which records are visible.
Exports reuse the same page serializer and recipient source.

`services/work_recipients.py` reads ordered current assignments and supports the
existing primary receiver fallback for legacy records. It never writes an
assignment or chooses a workflow owner. `serializers/work_presentation.py` batches
shared presentation metadata. `serializers/personal_work.py` and
`serializers/workspace_task.py` expose project and standalone work consistently.
Serializers do not import HTTP views.

`services/entity_query.py` owns schema-aware projections, filters and field policy.
`services/entity_query_expressions.py` contains PostgreSQL expressions without
record or permission decisions. Scalar form/filter semantics remain separate from
complete table display values. Historical single-receiver table values retain
their scalar representation when there is one receiver; multiple receivers are
represented as a list. Form responses keep their original cardinality.

`services/table_reference_labels.py` resolves only references already present in
authorized source rows. Destination title-field ACLs, workspace and project
boundaries still apply. Resolving a title does not grant destination CRUD access.

## Frontend

The data path is:

```text
HTTP transport -> response mapping -> domain model -> presentation model -> UI
```

`api/member-mapper.ts` and `api/work-recipients.ts` are pure response/domain
conversions. `Issue.assignees` is the complete current list; `Issue.assignee`
remains the primary receiver for compatible existing consumers. An explicitly
empty complete list is authoritative and must not revive an old primary receiver.

`engine/surface-data.ts` owns query caching, cancellation and batched page reads.
`engine/surface-transport.tsx` owns form option/file transports.
`engine/table-values.ts` owns pure batching, merging and textual representation.
`engine/surface-field-value.tsx` renders those values and resolves references only
when a caller has not already supplied a page-level label batch.
`engine/surface.tsx` composes forms and tables and retains its previous exports as
a compatibility facade. New low-level consumers should import the dedicated module.

Tables preserve full text in the DOM and overflow tooltip. Column width controls
layout, not data loss. Rendering, grouping and CSV text must use the same value
representation. Batch or pagination limits must not truncate selected values.

## Changes and verification

- Change input requirements in the published form/schema path, not in table cells.
- Change authorization in the policy/query layer, not by filtering visible labels.
- Change recipient ownership through the existing referral/assignment service.
- Keep full list mapping separate from the primary receiver used by existing flows.
- Keep HTTP views out of serializers and PostgreSQL helpers out of business policy.
- Keep pure presentation helpers independent of network requests and browser storage.
- Verify project and standalone work, legacy and current forms, inactive/deleted
  references, row and field permissions, pagination, exports and query growth.

Behavioral contracts live in `test_table_completeness.py`,
`test_ticket_recipient_consistency.py`, `test_work_table_values.py`,
`test_work_table_export.py`, `mappers.test.ts`, `table-values.test.tsx` and
`surface.test.tsx`. Broader engine, access and workflow contracts cover shared
compiler and serializer consumers.

This document describes the established data-presentation boundary. It is not a
claim that every module in the repository has been rewritten or that future
changes can be guaranteed to have no regressions.
