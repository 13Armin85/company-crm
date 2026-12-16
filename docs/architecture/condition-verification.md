# Condition verification — 2026-12-16

## Shared evaluation contract

The API and browser evaluate the same JSON fixture at
`apps/api/plane/tests/fixtures/entity_condition_cases.json`: 1,006 cases in each
of Asia/Tehran, UTC and America/New_York (3,018 evaluations per implementation).
The clock is fixed near Tehran midnight to distinguish local dates from UTC.

Coverage includes all 26 field kinds, supported comparison operators, empty
and missing values, zero and false, exact decimals beyond JavaScript integer
precision, scientific notation, same-instant datetimes in different offsets,
dynamic today, single/multiple values, project/person identifiers and nested
AND/OR truth tables. Invalid numeric values are also included. Group shape,
maximum group length and depth-limit validation are checked separately.

The expanded checks found one runtime defect: Decimal accepts NaN and infinity,
but comparing NaN could raise `InvalidOperation`, and `ne` could match where the
browser rejected the value. The evaluator now returns false for non-finite
operands before comparing them. Valid numeric comparisons retain their behavior.

## Persisted workflows and authorization

The API matrix completes 112 synthetic work items: eight work subtypes ×
project/standalone scope × seven actor categories (administrator, upper manager,
unit manager, employee, colleague, unrelated member and delegate account).
Configured project statuses exist in each test project. The forms and routes
are published through the same APIs used by the application.

Each item checks its conditional automatic branch, creator-derived stage owner,
rejection of a false manual condition, resistance to spoofed values in the
transition payload, rejection of an unrelated actor and successful completion
when the actual stored values match. Failed actions must preserve the instance
revision, stage and decision count. Optional recipient values may be omitted.

Separate checks grant, revoke and restore the real `FormDesigner.Access` gate,
compare two users with a shared role, and verify project isolation in both
listing and selected-value resolution. Anonymous users cannot obtain choices.

## Installed-account inspection

Both running environments were inspected under PostgreSQL `SET TRANSACTION READ
ONLY`; no tickets, permissions, forms or workflows were written by this audit.

| Environment | Active accounts | Presented form schemas | Choice API requests |
| ----------- | --------------: | ---------------------: | ------------------: |
| Main        |              25 |                    225 |                 100 |
| Test (2026) |              24 |                    216 |                  96 |

No execution errors or published-workflow validation issues were found. There
was one published workflow in each environment. Permission-denied results for
accounts without design/field access were expected (80 main, 76 test).
This inspection reads each account's schemas and condition choices; it does not
create or advance live tickets as those accounts.

## Results

- 3,048 API unit cases passed, including the shared contract and malformed rules.
- 3,066 frontend cases passed across six focused suites.
- 26 final API integration cases passed, including the 112-item matrix.
- The broader existing API run passed 125 of 126 cases initially. Its sole
  failure was an omitted test-environment `WEB_URL`, not condition behavior; the
  failed case passed after configuring `http://testserver` and was included in
  the final integration run.
- Edge interactions passed at 1280×900, 390×844 (dark) and 320×568: text, Persian
  numbers, booleans, date/datetime, project, status, receiver, unit, role,
  multiple values, creator, file/range presence, nested group editing and reset.
  No uncaught browser errors or horizontal document overflow occurred.
- TypeScript, OxLint and Ruff checks passed for the added test code.

Mutation tests used an isolated native PostgreSQL database and synthetic users.
No local Docker deployment was used. This is explicit scenario coverage rather
than a guarantee over every possible custom configuration or simultaneous edit.
