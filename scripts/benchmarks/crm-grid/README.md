# CRM grid browser regressions and benchmarks

Run from the repository root after installing the locked workspace dependencies and building `@plane/ui`. These fixtures render the real grid, table query hooks, mutation hooks and work page against synthetic data. Every URL is intercepted in the browser; they do not start a CRM server or contact a business database. They are never imported by the application.

Use a separately installed Playwright/Playwright Core and its Chromium, or specify an existing Chromium/Edge executable. No browser dependency is added to the application:

```powershell
$env:CRM_PLAYWRIGHT_MODULE = (Resolve-Path 'tmp/browser-check/node_modules/playwright-core').Path
$env:CRM_BROWSER_EXECUTABLE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
pnpm --filter @plane/ui build
node apps/web/node_modules/typescript/bin/tsc --noEmit -p scripts/benchmarks/crm-grid/tsconfig.json
node scripts/benchmarks/crm-grid/build.mjs grid
node scripts/benchmarks/crm-grid/grid-correctness-browser.cjs
node scripts/benchmarks/crm-grid/grid-performance-browser.cjs after
node scripts/benchmarks/crm-grid/build.mjs cache
node scripts/benchmarks/crm-grid/table-cache-browser.cjs
node scripts/benchmarks/crm-grid/build.mjs status
node scripts/benchmarks/crm-grid/work-status-browser.cjs
```

On Linux/macOS, set the corresponding environment variables with the shell's native syntax. Without `CRM_BROWSER_EXECUTABLE`, Playwright uses its installed Chromium. `CRM_GRID_ARTIFACTS` optionally overrides the ignored default `tmp/crm-grid-browser` output directory. Builders clear only their own output subdirectory. Run builds before timing and run benchmarks serially on an idle machine.

For focused comparisons, `CRM_GRID_ROWS=100` and `CRM_GRID_COLUMNS=20,100` restrict the performance matrix without changing the fixtures or timing method. Omit them to run the complete matrix.

The performance runner executes three first-paint samples for each of 25/50/100 rows × 10/20/50/100 columns and 60 scripted scroll frames per case. It records mounted rows/cells, DOM count, render/text-access counts, first-row delay, long-task blocking, frame P95 and Chromium's approximate JS heap. This is received-data rendering time, not network/API latency. Heap snapshots are not a leak test. Frame times under a headless, rapid jump workload are not a hardware-independent FPS guarantee.

For a before/after comparison, build the old revision's matching grid fixture and UI package in a separate checkout and retain that bundle as `grid-performance-baseline` under the same artifacts directory. The performance runner accepts `baseline` as its argument. Use identical browser, dimensions, data, CSS and timing method. The December 24 report's original baseline was captured before editing revision `9420a4b`.

Correctness coverage includes both shared adapters, real bottom-row reachability, two-axis windowing, selection persistence, pinned columns, focus, pointer/keyboard resize, saved sizing, drag order, hidden columns, density, full-page CSV including offscreen rows, group collapse, RTL, light/dark and mobile widths. Cache coverage includes warm next-page reuse, obsolete fetch/prefetch aborts, envelope optimism/rollback, account/permission changes and logout. Status coverage exercises every configured state for project and standalone tickets and verifies lazy editors and revoked permissions.

Backend synthetic load tests are separate, opt-in and require a disposable PostgreSQL test database:

```text
pytest plane/tests/contract/app/test_table_dto_profile.py plane/tests/contract/app/test_work_table_optimization.py
CRM_RUN_TABLE_LOAD=1 CRM_TABLE_BASELINE=9420a4b pytest -s plane/tests/contract/app/test_work_table_load.py
```

Use the test environment described in `apps/api/tests/RUNNING_TESTS.md`. Check the load test's environment switches before invoking it. Never point it at production. The candidate-index experiment is also opt-in, test-only and rolled back; the rejected index is not part of application migrations. Machine-readable measured results and limitations are in `docs/benchmarks/crm-grid-20261224.json` and the linked Persian report.
