/* eslint-disable no-await-in-loop -- Browser navigation and benchmark samples must run serially. */
const { chromium } = require(process.env.CRM_PLAYWRIGHT_MODULE || "playwright-core");
const path = require("node:path"),
  assert = require("node:assert/strict");
const artifacts = path.resolve(process.env.CRM_GRID_ARTIFACTS || "tmp/crm-grid-browser");
(async () => {
  const root = path.resolve(artifacts, "work-status-browser-bundle"),
    browser = await chromium.launch({
      ...(process.env.CRM_BROWSER_EXECUTABLE ? { executablePath: process.env.CRM_BROWSER_EXECUTABLE } : {}),
      headless: true,
    });
  const page = await browser.newPage({ viewport: { width: 1440, height: 950 } }),
    errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  try {
    await page.route("https://work-fixture.test/**", (route) => {
      const url = new URL(route.request().url());
      if (url.pathname === "/fixture.js" || url.pathname === "/web.css")
        return route.fulfill({ path: path.join(root, url.pathname.slice(1)) });
      return route.fulfill({
        contentType: "text/html; charset=utf-8",
        body: '<!doctype html><html lang="fa"><head><meta charset="utf-8"><link rel="stylesheet" href="/web.css"></head><body><div id="root"></div><script>window.process={env:{NODE_ENV:"production"}}</script><script src="/fixture.js"></script></body></html>',
      });
    });
    for (const project of [false, true]) {
      await page.goto("https://work-fixture.test/issues" + (project ? "?project=1" : ""), { waitUntil: "networkidle" });
      await page.locator(".work-status-lazy-trigger").first().waitFor();
      assert.equal(await page.locator("[role=combobox]").count(), 0, "Editors mounted before interaction");
      const states = await page.evaluate(() => window.fixtureStates);
      for (const state of states.filter((s) => s.id !== "state-todo")) {
        await page.locator(".work-status-lazy-trigger").first().click();
        const input = page.getByRole("combobox").first();
        await input.fill(state.name);
        await page.getByRole("option", { name: state.name, exact: true }).click();
        await page.waitForFunction(() => !document.querySelector("[role=combobox]"));
      }
      const writes = await page.evaluate(() => window.fixturePatches);
      assert.equal(writes.length, states.length - 1, "A status selection was lost");
      if (project)
        assert.equal(
          await page.evaluate(() => window.fixtureStateFetches),
          0,
          "Page-provided states triggered redundant requests"
        );
      await page.evaluate(() => window.fixtureRevoke());
      await page.waitForFunction(() => !document.querySelector(".work-status-lazy-trigger"));
    }
    assert.deepEqual(errors, []);
    console.log(
      "WORK_STATUS_BROWSER_VERIFIED=" +
        JSON.stringify({
          projectAndStandalone: true,
          allConfiguredStatuses: true,
          lazyEditorMount: true,
          keyboardSearch: true,
          unmountAfterSave: true,
          noExtraProjectStateRequest: true,
          revokedPermissionRemovesEditor: true,
          syntheticOnly: true,
        })
    );
  } catch (error) {
    console.log(
      "STATUS_FAILURE=" +
        JSON.stringify({ url: page.url(), errors, body: (await page.locator("body").textContent()).slice(0, 600) })
    );
    throw error;
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
