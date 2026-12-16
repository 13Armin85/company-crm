# Performance verification — 2026-12-16

## Latest production and test publication

The user's explicit dual-publication request was completed with runtime revision
`b628f4777e7e5a9f6f4ed5851ae044bb0f0624d9` on both existing origins. This was a
deployment of the tested code, with no new product-code edits or database sync.
Both candidates and both live environments passed:

- 1069 API content hashes, executable entrypoint/LF/syntax checks, no pending
  migrations and Django system checks.
- Exact organizational roster and workload verification; no outside-chart cards.
- Ticket-type columns in both work scopes, no workflow-decision suggestions and
  all three visible legacy administrative project labels in each environment.
- Healthy API/web, matching source revision across API/workers/web, and one
  Celery worker reply per environment.
- Public index hashes, instances endpoint and unauthenticated current-user 401.
- Independent real-browser login/CSRF checks on main and test, same-origin API,
  immutable scripts, missing-asset 404, no page errors and no document overflow
  at 1280/390/320 px.
- Preserved per-environment URLs, settings, database/broker/storage connections,
  secrets and worker counts; unrelated container identities/start times and all
  proxy port bindings unchanged. No secret values were copied to GitHub.

The first production attempt failed before starting the new API because the
Windows-generated tar omitted executable modes. Automatic rollback was verified
healthy on both prior application pairs. The packager now uses Git's recorded
file modes; strengthened preflight and the subsequent full activation passed.
A browser probe during rollback timed out waiting for CSRF; both final steady
state browser probes passed. These interrupted checks are not claimed as passes.

Earlier broad-suite/environment limitations below remain historical evidence;
this deployment does not claim that every unrelated test or P95 target passes.

## Completed checks

- Full monorepo `pnpm check:lint`: passed with the repository's existing warning
  budgets. Changed frontend files also passed a separate zero-warning lint run.
- Full monorepo `pnpm check:types`: 28 tasks passed.
- Full monorepo `pnpm build`: 16 tasks passed, including web/admin/space/live.
- The targeted telephone/category/monitoring regression initially passed ten of
  eleven cases; the remaining synthetic fixture's update timestamp was corrected
  to match the controlled test day and passed in the broader follow-up.
- All four descriptor/read-only POST/10,000-record benchmark cases passed after
  the optimization, without increasing the existing query/time limits.
- The initial focused frontend run passed 28 cases covering daily-report times
  and the table's column/filter behavior. Broader results are recorded below.

## Known baseline and environment issues

- `pnpm check` stops at pre-existing formatting differences in seven files in
  `packages/hooks`. That package was not changed by this work. Its unrelated
  formatting was not rewritten to manufacture a clean repository-wide result.
- A daily-report test assumes that removing current assignment revokes all
  historical ticket participation. The identical failure was reproduced with
  the original `HEAD` draft implementation. The actual ticket access policy is
  preserved; this existing expectation is not silently weakened.
- The initial large API run reached the 10k CSV exercise after recording several
  old access expectations; it was interrupted to fix the measured export
  bottleneck and replaced by a fresh-database final run. An interrupted run is
  not counted as a passing suite.
- Frontend tests were initially affected by overlapping dependency builds.
  The builds were completed before restarting tests. The standalone Vitest
  configuration avoids running route-generation/HMR/PWA-build plugins in unit
  workers. Interrupted runs are not reported as passing.
- The first Caddy probe accidentally included healthcheck requests in the same
  loopback page bucket; final isolated probes disable healthchecks only in the
  temporary test containers, not in the deployed services.

## Final completed runs

- The broad API regression completed with **249 passed and four failures**.
  Two magic-registration checks need the absent Redis service. The invited-user
  check reaches a Redis-specific `cache.keys()` operation unavailable in the
  isolated LocMemCache substitute. The fourth failure is the historical ticket
  participation expectation reproduced with the original implementation above.
  These failures are not represented as a clean authentication integration run.
- The complete frontend run executed **3928 cases in 134 files**: 3925 passed and
  three failed. One exposed a real loss of report calculation help when native
  headings became dynamic table headings; that help is now retained. Two used
  obsolete selection labels or invoked a mutation callback without its required
  variables/query-client catalog. Their assertions were updated to exercise the
  real callback and verify both deadline invalidation and retained form metadata.
- The follow-up run passed **93 cases across 12 files**, including all three
  failures, work-table/category rendering, telephone times, session/cache
  isolation, record synchronization, report invalidation and settings performance.
- Changed frontend files passed final zero-warning lint and formatting. The web
  typecheck and production build were repeated successfully after the heading fix.
- Browser interaction checks passed at 1280, 390 (dark) and 320 px: category
  filtering produced 13/25 synthetic rows and clearing restored 25; selection and
  status controls worked without horizontal document overflow or page errors.
  Twenty widget layout changes retained one data request; changing its filter
  caused the second request.
- The stricter load run passed with 1000 synthetic records, populated 25-row
  pages for every role and zero failed responses at 10/25/50/100 virtual users.
  Its latency remains above the proposed budgets under saturation; see the full
  percentile table in `PERFORMANCE_BENCHMARKS.md`.
- Isolated Caddy runtime probes completed within two seconds per scenario: the
  baseline served all 320 asset requests because its limiter ran too late; the
  corrected candidate served all 320 assets and returned 429 on page request 301.
  No production rate-limit stress test was performed.
- A read-only target consistency check found 73 tickets, 61 with a native type,
  and **zero stored subtypes missing their native type**. The remaining untyped
  tickets have no stored subtype to invent or backfill.

## Organization and merge follow-up

The subsequent active-roster regression completed with **20 passed**. It covers
chart-only people and role choices, inactive memberships/units/workspace users,
managers, multiple units, descendants, project intersection, no-workload execution
for an empty chart, current assignment authority and detail permissions. Two old
company-wide detail expectations were revised for the explicit chart-only
requirement: an out-of-chart person must be excluded, and a manager's readable
subordinate still does not grant management actions. The existing member scope
was not broadened. Python formatting and critical static checks passed.

- New organization-filter cases passed, including empty units, stable options,
  multi-unit membership, managers and descendant filtering. With existing card
  count/detail tests the run had 10 passes and two failures in older expectations
  that an employee granted card-view permission can see unrelated company users.
  Existing `team_scope` restrictions are retained.
- The team-widget frontend test passed; web lint, typecheck and production build
  passed after removing card-derived fallback choices.
- Ten merge/identity unit tests and an integration run against two disposable PostgreSQL
  databases passed: independent JSON edits, source inserts, sequence safety,
  conflicting edits, deletion retention and atomic rollback on unique collisions.
  Numeric bridge IDs, native identity matching, pinned snapshots and test-only
  renumbering also have regression coverage.
- The preceding combined unit/workflow process stopped after 29 successful batch
  scenarios; it is not reported as a completed suite. The completion run passed
  the remaining three scenarios, all ticket-operation, role-condition and
  administrative-status cases, and completed with **3531 passed / one failed**.
  Its storage filename assertion expects `/` while Windows returns `\` in that
  unchanged implementation. This platform-specific failure is not counted as a
  pass. Across the two runs all 32 batch scenarios emitted their success marker
  (256 instances and 1920 successful mutations).
- Server merge attempts stopped and rolled back on independently generated daily
  reminder receipts and then duplicate reserved record numbers. Reminder receipts
  are now excluded as environment runtime state. With the authorized `TEST-`
  policy and identity matching, a complete merge passed. It preserved 1311
  differing field values. A later repeat exposed numeric bridge-row identity
  handling, which was fixed and covered by the disposable PostgreSQL test.
  The next manual run passed: zero inserts, 33 updates and zero conflicts.
  Physical removals are never propagated through independent test data.
  The user selected manual operation only; no automatic timer/service is installed.
  The final tool revision also preserved independently pinned form schemas; its
  manual run imported 13 additional rows, retained three conflicting field values,
  and completed successfully. Missing prior snapshot keys include remapped
  identities; their reported count is not evidence of physical source deletions.

## Published target verification

The later chart-only roster revision `a617101a9c1e36510d728b1ad94bb4d41c6abc61`
passed Django checks and exact-set verification after activation on port 2026:
12 eligible idle cards, eight active units, 24 chart people among 25 active
company users, zero outside-chart cards, and aggregate counts equal to the full
workload calculation for every displayed person. The focused suite passed all
20 cases. Main API/web and target web/proxy start times and images were unchanged.
All 1068 candidate API files matched their packaged source hashes.
The public Edge browser smoke check was repeated successfully against this
revision: working CSRF/login form, API/auth on port 2026, immutable scripts,
missing-asset 404, and no page errors or document overflow at 1280/390/320 px.

Application revision `d402f76628baa31490566dde43c17bf5d2fe5e19` was activated on
`http://192.168.10.20:2026` only. All 1068 packaged API files and the served web
index matched their source/artifact hashes. API and web are healthy; worker and
beat-worker use the same API image. Django system checks passed.

Read-only checks on the actual target returned 25 work rows with ticket types,
the category column in both surfaces, no workflow-decision suggestions, and all
eight active organization units with correct unit-membership filtering across
12 current idle cards. Main API/web image IDs and start timestamps remained
identical. No automatic synchronization units exist on the server.

The real login page passed headless Edge checks at 1280/390/320 px, obtained its
CSRF token, kept API/auth requests on port 2026, served hashed scripts with
immutable caching, returned 404 for a missing asset, and had no page errors or
document overflow. The first browser probe assumed a `script[src]` loader while
the SPA uses imports; the corrected probe checks an actual downloaded script.
