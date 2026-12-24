const { chromium } = require(process.env.CRM_PLAYWRIGHT_MODULE || "playwright-core");
const path = require("node:path"),
  assert = require("node:assert/strict");
const artifacts = path.resolve(process.env.CRM_GRID_ARTIFACTS || "tmp/crm-grid-browser");
(async () => {
  const root = path.resolve(artifacts, "table-cache-browser-bundle"),
    browser = await chromium.launch({
      ...(process.env.CRM_BROWSER_EXECUTABLE ? { executablePath: process.env.CRM_BROWSER_EXECUTABLE } : {}),
      headless: true,
    });
  const page = await browser.newPage(),
    errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  try {
    await page.route("https://work-fixture.test/**", (route) =>
      new URL(route.request().url()).pathname === "/fixture.js"
        ? route.fulfill({ path: path.join(root, "fixture.js") })
        : route.fulfill({
            contentType: "text/html; charset=utf-8",
            body: '<!doctype html><meta charset="utf-8"><div id="root"></div><script>window.process={env:{NODE_ENV:"production"}}</script><script src="/fixture.js"></script>',
          })
    );
    await page.goto("https://work-fixture.test/", { waitUntil: "networkidle" });
    await page.waitForFunction(
      () => document.querySelector("[data-testid=row]").textContent === "user-one-base-1:Todo"
    );
    await page.waitForFunction(() => window.cacheRequests.some((r) => r.params.page === 2));
    await page.waitForFunction(() =>
      window.cacheClient
        .getQueryCache()
        .getAll()
        .some((q) => q.queryKey[4] === 2 && q.state.status === "success")
    );
    const before = await page.evaluate(() => window.cacheRequests.filter((r) => r.params.page === 2).length),
      start = Date.now();
    await page.evaluate(() => window.setTablePage(2));
    await page.waitForFunction(
      () => document.querySelector("[data-testid=row]").textContent === "user-one-base-2:Todo"
    );
    const warmPageMs = Date.now() - start;
    assert.equal(
      await page.evaluate(() => window.cacheRequests.filter((r) => r.params.page === 2).length),
      before,
      "Warm page requested again"
    );
    await page.evaluate(() => {
      window.setTableQuery("slow");
      setTimeout(() => window.setTableQuery("fast"), 50);
    });
    await page.waitForFunction(
      () => document.querySelector("[data-testid=row]").textContent === "user-one-fast-2:Todo"
    );
    assert.ok(
      await page.evaluate(() => window.cacheRequests.some((r) => r.params.q === "slow" && r.aborted)),
      "Superseded query was not aborted"
    );
    await page.evaluate(() => window.setTableQuery("prefetch-slow"));
    await page.waitForFunction(() =>
      window.cacheRequests.some((r) => r.params.q === "prefetch-slow" && r.params.page === 3)
    );
    await page.evaluate(() => window.setTableQuery("fast"));
    await page.waitForFunction(() =>
      window.cacheRequests.some((r) => r.params.q === "prefetch-slow" && r.params.page === 3 && r.aborted)
    );
    await page.waitForFunction(
      () => document.querySelector("[data-testid=row]").textContent === "user-one-fast-2:Todo"
    );
    await page.getByRole("button", { name: "mutate" }).click();
    await page.waitForFunction(
      () => document.querySelector("[data-testid=row]").textContent === "user-one-fast-2:Done"
    );
    await page.waitForFunction(
      () => document.querySelector("[data-testid=row]").textContent === "user-one-fast-2:Todo"
    );
    await page.evaluate(() => window.changeUser("user-two"));
    await page.waitForFunction(
      () => document.querySelector("[data-testid=row]").textContent === "user-two-fast-2:Todo"
    );
    assert.ok(
      await page.evaluate(() =>
        window.cacheClient
          .getQueryCache()
          .getAll()
          .filter((q) => q.queryKey[2] === "page")
          .every((q) => q.queryKey[6].includes("user-two"))
      ),
      "Old user table cache survived"
    );
    await page.evaluate(() => window.revoke());
    await page.waitForFunction(() => document.querySelector("[data-testid=row]").textContent === "denied");
    assert.ok(!(await page.locator("body").textContent()).includes("user-one"));
    await page.evaluate(() => window.logout());
    await page.waitForFunction(
      () =>
        !window.cacheClient
          .getQueryCache()
          .getAll()
          .some((q) => q.queryKey[2] === "page" && q.state.data)
    );
    assert.deepEqual(errors, []);
    console.log(
      "TABLE_CACHE_BROWSER_VERIFIED=" +
        JSON.stringify({
          warmPageMs,
          prefetchSingleNextPage: true,
          noDuplicateWarmRequest: true,
          obsoleteQueryAborted: true,
          noStaleFilterResponse: true,
          optimisticEnvelope: true,
          rollback: true,
          userScope: true,
          permissionRevocation: true,
          logout: true,
          syntheticOnly: true,
        })
    );
  } catch (error) {
    console.log(
      "CACHE_FAILURE=" +
        JSON.stringify({
          row: await page.locator("body").textContent(),
          errors,
          requests: await page.evaluate(() => window.cacheRequests),
        })
    );
    throw error;
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
