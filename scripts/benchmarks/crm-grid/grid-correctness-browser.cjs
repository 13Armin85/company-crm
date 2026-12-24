/* eslint-disable no-await-in-loop -- Browser navigation and benchmark samples must run serially. */
const { chromium } = require(process.env.CRM_PLAYWRIGHT_MODULE || "playwright-core");
const fs = require("node:fs"),
  path = require("node:path"),
  assert = require("node:assert/strict");
const artifacts = path.resolve(process.env.CRM_GRID_ARTIFACTS || "tmp/crm-grid-browser");
(async () => {
  const root = path.resolve(artifacts, "grid-performance-after");
  const browser = await chromium.launch({
    ...(process.env.CRM_BROWSER_EXECUTABLE ? { executablePath: process.env.CRM_BROWSER_EXECUTABLE } : {}),
    headless: true,
  });
  const page = await browser.newPage({ viewport: { width: 1280, height: 950 } }),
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
    for (const schema of [false, true]) {
      await page.goto(`https://work-fixture.test/?rows=100&cols=20${schema ? "&schema=1" : ""}`, {
        waitUntil: "networkidle",
      });
      const scroller = page.locator(schema ? ".schema-data-grid" : ".main-table-scroll");
      await page.locator("tbody tr[data-entry-key]").first().waitFor();
      assert.ok((await page.locator("tbody tr[data-entry-key]").count()) < 100);
      const firstId = await page.locator("tbody tr[data-entry-key]").first().getAttribute("data-entry-key");
      await page.locator(`tbody tr[data-entry-key="${firstId}"] input[type=checkbox]`).check();
      await page.locator("body").click({ position: { x: 1, y: 1 } });
      await page.locator(`tbody tr[data-entry-key="${firstId}"] input[type=checkbox]`).evaluate((node) => node.blur());
      await scroller.evaluate((node) => {
        node.scrollTop = node.scrollHeight;
        node.scrollLeft = -node.scrollWidth;
      });
      await page.waitForFunction(() => !!document.querySelector('tbody tr[data-entry-key$="row-99"]'));
      assert.equal(
        await page.locator(`tbody tr[data-entry-key="${firstId}"]`).count(),
        0,
        "Unfocused offscreen row remained mounted"
      );
      const aligned = await page.evaluate(() =>
        [...document.querySelectorAll("thead th[data-column]")].every((th) => {
          const td = document.querySelector(`tbody td[data-column="${th.dataset.column}"]`);
          return !td || Math.abs(th.getBoundingClientRect().width - td.getBoundingClientRect().width) < 2;
        })
      );
      assert.ok(aligned, "Headers and cells diverged");
      assert.ok((await page.locator('[data-column="column-19"]').count()) > 0, "Pinned column absent");
      await scroller.evaluate((node) => {
        node.scrollTop = 0;
        node.scrollLeft = 0;
      });
      await page.waitForFunction(() => !!document.querySelector('tbody tr[data-entry-key$="row-0"]'));
      assert.equal(await page.locator(`tbody tr[data-entry-key="${firstId}"] input[type=checkbox]`).isChecked(), true);
      const focused = page.locator(`tbody tr[data-entry-key="${firstId}"] input[type=checkbox]`);
      await focused.focus();
      await scroller.evaluate((node) => {
        node.scrollTop = node.scrollHeight;
        node.scrollLeft = -node.scrollWidth;
      });
      await page.waitForFunction(() => !!document.querySelector('tbody tr[data-entry-key$="row-99"]'));
      assert.equal(
        await focused.evaluate((node) => document.activeElement === node),
        true,
        "Scroll lost focused record"
      );
      await focused.evaluate((node) => node.blur());
      await scroller.evaluate((node) => {
        node.scrollTop = 0;
        node.scrollLeft = 0;
      });
      await page.waitForFunction(() => !!document.querySelector('tbody tr[data-entry-key$="row-0"]'));
      if (!schema) {
        await page.getByRole("button", { name: "تغییر عرض ستون 0", exact: true }).press("ArrowLeft");
        await page.waitForFunction(() =>
          JSON.parse(localStorage.getItem("grid-benchmark")).columns.some(
            (c) => c.field === "column-0" && c.width === 200
          )
        );
        const resize = page.getByRole("button", { name: "تغییر عرض ستون 0", exact: true });
        const bounds = await resize.boundingBox();
        await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
        await page.mouse.down();
        await page.mouse.move(bounds.x - 40, bounds.y + bounds.height / 2, { steps: 8 });
        await page.mouse.up();
        await page.waitForFunction(() =>
          JSON.parse(localStorage.getItem("grid-benchmark")).columns.some(
            (c) => c.field === "column-0" && c.width > 220
          )
        );
        await page.reload({ waitUntil: "networkidle" });
        assert.ok(
          (await page
            .locator('thead th[data-column="column-0"]')
            .evaluate((node) => node.getBoundingClientRect().width)) > 220,
          "Column width was not restored"
        );
        await page
          .getByRole("button", { name: "جابجایی ستون ستون 0", exact: true })
          .dragTo(page.getByRole("button", { name: "جابجایی ستون ستون 2", exact: true }));
        await page.waitForFunction(
          () => JSON.parse(localStorage.getItem("grid-benchmark")).columns[0].field !== "column-0"
        );
        await page.locator("body").click({ position: { x: 1, y: 1 } });
        const renders = await page.evaluate(() => window.cellRenders);
        await page.evaluate(() => window.updateRow());
        await page.getByText("edited-value / ستون 0", { exact: true }).waitFor();
        const delta = (await page.evaluate(() => window.cellRenders)) - renders;
        assert.ok(delta <= 12, `One record edit rebuilt ${delta} visible cells`);
        await page.getByRole("button", { name: "تنظیم جدول", exact: true }).click();
        await page.getByRole("checkbox", { name: "نمایش ستون 1", exact: true }).uncheck();
        assert.equal(await page.locator('[data-column="column-1"]').count(), 0, "Hidden column still mounted");
        await page.getByRole("checkbox", { name: "نمایش ستون 1", exact: true }).check();
        await page.getByRole("combobox", { name: "فاصلهٔ ردیف‌ها", exact: true }).selectOption("88");
        await page.waitForFunction(
          () => document.querySelector("tbody tr[data-entry-key]").getBoundingClientRect().height >= 87
        );
        await page.getByRole("combobox", { name: "فاصلهٔ ردیف‌ها", exact: true }).selectOption("48");
        const download = page.waitForEvent("download");
        await page.getByRole("button", { name: "خروجی CSV این صفحه", exact: true }).click();
        const file = await (await download).path(),
          csv = fs.readFileSync(file, "utf8");
        assert.match(csv, /ردیف 99/);
        assert.match(csv, /ستون 19/);
        assert.equal(csv.trim().split(/\r?\n/).length, 101, "Export was restricted to virtual rows");
        await page.locator(".main-table-group-settings summary").click();
        await page.getByRole("combobox", { name: "گروه‌بندی ردیف‌های این صفحه" }).selectOption("column-0");
        await page.getByRole("button", { name: "بستن گروه‌ها", exact: true }).click();
        assert.equal(await page.locator("tbody tr[data-entry-key]").count(), 0, "Collapsed rows were mounted");
        await page.getByRole("button", { name: "بازکردن گروه‌ها", exact: true }).click();
        await page.locator("tbody tr[data-entry-key]").first().waitFor();
      }
      for (const width of [1280, 760, 390, 320]) {
        await page.setViewportSize({ width, height: 950 });
        for (const theme of ["light", "dark"]) {
          await page.evaluate((value) => (document.documentElement.dataset.theme = value), theme);
          assert.ok(await scroller.evaluate((node) => node.clientWidth <= innerWidth), "Grid exceeded viewport");
        }
      }
    }
    assert.deepEqual(errors, []);
    console.log(
      "GRID_CORRECTNESS_VERIFIED=" +
        JSON.stringify({
          mainAndSchema: true,
          realTwoAxisWindow: true,
          selectionSurvivesScroll: true,
          lastRecordReachable: true,
          headerAlignment: true,
          pinnedColumn: true,
          keyboardAndPointerResize: true,
          savedWidthRestored: true,
          columnDrag: true,
          hiddenColumnsUnmounted: true,
          rowDensity: true,
          localizedEdit: true,
          completeCsv: true,
          collapsedRowsUnmounted: true,
          rtl: true,
          lightDarkAndMobile: true,
          syntheticOnly: true,
        })
    );
  } catch (error) {
    console.log(
      "GRID_FAILURE=" +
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
