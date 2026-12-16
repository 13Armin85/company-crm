# Ticket handoffs and status-driven workflows

Native ticket operations and workflow operations share the same assignment and
transition services. A referral that matches one available manual handoff advances
that published transition. Multiple eligible routes require an explicit choice;
fixed or role-based destinations still validate the selected recipient. A referral
without an eligible handoff reassigns the current stage instead of bypassing its
conditions. Project membership, ownership, deadlines and required reasons remain
enforced by the existing ticket policy.

Authorized record updates reevaluate automatic transitions in the pinned workflow
version, inside the original transaction. Project state UUIDs are translated to
catalog status codes only in the workflow condition projection. Normal form
controls continue using their original values. Status fields are editable only
where the published stage has a status-driven outgoing condition; terminal and
approval changes cannot skip a configured stage. Explicit correction routes can
pass through normal review stages before returning to a previously visited stage.

Workflow assignment updates the native ticket recipients and the active step
together. Role candidates are restricted to active members of the ticket's
project. A single candidate becomes the concrete stage assignee; a group remains
a candidate group. Native referrals retain one referral history entry. Client
mutations refresh ticket details, lists and workflow inbox/state together.

Recipient inputs, status bindings, required fields and assignment rules are read
from the published form and workflow. No named account or organization role is
embedded in the application changes. Removing the progress input does not delete
historical database values.

## Project scope when a form input is removed

An existing ticket retains its native project when the designer removes the
project input from its subtype form. Status reference validation receives that
native record on both engine saves and legacy writes. When the configured parent
is absent from the form values, validation uses the stored project; an explicit
form parent still takes precedence. Project visibility and State membership
checks remain mandatory, so a status from another project cannot be substituted.
Editing-form option queries also use the existing project when its input is no
longer in the published form. New and existing standalone work continues using
workspace status codes.

The administrative-status regression suite covers administrator and recipient
writes through both API transports, missing-project form choices, rejection of
foreign-project statuses and standalone work. These eight new cases and fifteen
existing kanban/workflow cases passed together (23 cases).

## Verification on 2026-12-15

- 90 API workflow regression cases passed, including project and standalone
  tickets, two subtypes, native and engine status updates, missing form inputs,
  role assignment, invalid destination rollback and correction routes.
- 125 frontend cases passed; TypeScript, lint, formatting and the production web
  build passed. API tests used an isolated native PostgreSQL instance; no local
  Docker publication was performed.
- The configured feature workflow passed with real account permissions on both
  server environments: محمد جواد بهشتیان → اوشیدر سیفی (در صف انجام) → محمد الهی
  (انجام شده), then testing, final review and closure. The testing-failure return,
  correction, retest and closure path also passed on both environments.
- Server acceptance tickets and their history were rolled back atomically, with
  external task delivery suppressed. They are intentionally absent from the UI.
- The test environment received only the explicitly approved published feature
  form/workflow and its missing PM role dependency. PM has no permission grants;
  محمد الهی's 18 effective permissions and existing active roles were preserved.
  Production's published version 1 and draft version 2 were retained.
- Both databases were backed up on the server before publication, using custom
  format dumps whose archive lists were verified. Release artifacts and checks
  are under `/home/plane/workflow-routing-20261215`; user/project data volumes and
  unrelated service containers were retained.

These checks cover the tested routes and accounts; they do not prove every
possible future workflow definition valid.
