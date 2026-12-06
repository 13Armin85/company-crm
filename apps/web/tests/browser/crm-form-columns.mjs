/* eslint-disable no-await-in-loop -- Each saved setting is checked in its preview and runtime form before continuing. */
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const { chromium } = await import(
  pathToFileURL(resolve(process.env.CRM_BROWSER_DRIVER || ".cache/browser/node_modules/playwright/index.mjs")).href
);
const session = JSON.parse(
  await readFile(process.env.CRM_BROWSER_SESSION || "tmp/flat-work-browser-session.json", "utf8")
);
const base = process.env.CRM_BROWSER_URL || "http://localhost:3000";
const uniform = (layout, columns) => ({
  ...layout,
  columns,
  sections: layout.sections.map((section) => ({ ...section, columns })),
});
const browser = await chromium.launch({
  executablePath: process.env.CRM_BROWSER_EXECUTABLE || "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
try {
  const context = await browser.newContext();
  await context.addCookies([{ name: session.name, value: session.value, url: base, httpOnly: true, sameSite: "Lax" }]);
  const api = `${base}/api/workspaces/${session.slug}/engine/`;
  const read = async (path) => {
    const response = await context.request.get(api + path);
    assert(response.ok(), path);
    return response.json();
  };
  const [nativeOriginal, formOriginal, schemaOriginal] = await Promise.all([
    read("surfaces/roles/"),
    read("forms/ticket/"),
    read("entities/ticket/schema/"),
  ]);
  let native = structuredClone(nativeOriginal);
  native.definition.form_columns = 2;
  native.form_columns = 2;
  native.schema.layout = uniform(native.schema.layout, 2);
  let form = {
    ...formOriginal,
    draft: uniform(formOriginal.published || formOriginal.draft, 2),
    published: uniform(formOriginal.published || formOriginal.draft, 2),
  };
  let entityColumns = 2;
  const page = await context.newPage();
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("dialog", (dialog) => dialog.accept());
  // Settings writes are kept inside this browser fixture. Company configuration is never changed.
  await page.route("**/api/**", async (route) => {
    const request = route.request(),
      path = new URL(request.url()).pathname,
      method = request.method();
    if (path.endsWith("/engine/surfaces/roles/")) {
      if (method === "PUT") {
        const change = request.postDataJSON();
        native = {
          ...native,
          revision: native.revision + 1,
          definition: change.definition,
          form_columns: change.definition.form_columns,
        };
        native.schema.layout = uniform(native.schema.layout, native.form_columns);
      }
      await route.fulfill({ json: native });
    } else if (path.endsWith("/engine/forms/ticket/")) {
      if (method === "PUT") form = { ...form, draft: request.postDataJSON().draft, revision: form.revision + 1 };
      if (method === "POST") {
        form = { ...form, published: structuredClone(form.draft), revision: form.revision + 1 };
        entityColumns = form.published.columns;
      }
      await route.fulfill({ json: form });
    } else if (path.endsWith("/engine/entities/ticket/schema/")) {
      await route.fulfill({ json: { ...schemaOriginal, layout: uniform(schemaOriginal.layout, entityColumns) } });
    } else if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
      await route.fulfill({ status: 405, json: { detail: "Browser acceptance blocks non-fixture writes" } });
    } else await route.continue();
  });
  const checkGrid = async (locator, columns) => {
    await locator.first().waitFor();
    await page.waitForTimeout(100);
    await page.waitForFunction(
      ({ selector, value }) => document.querySelector(selector)?.getAttribute("data-columns") === String(value),
      {
        selector: await locator.first().evaluate((node) => {
          node.dataset.columnProbe = "active";
          return '[data-column-probe="active"]';
        }),
        value: columns,
      }
    );
    await page.locator(".access-loading").waitFor({ state: "hidden" });
    await locator.first().waitFor({ state: "visible" });
    const grids = await locator.evaluateAll((nodes) =>
      nodes
        .filter((node) => node.getBoundingClientRect().width > 0 && node.getBoundingClientRect().height > 0)
        .map((node) => {
          const container = node.closest(".schema-form, .surface-form-layout, .engine-design-section");
          const style = getComputedStyle(container);
          const width = container.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
          const configured = Number(node.dataset.columns);
          return {
            cls: node.className,
            width,
            configured,
            actual: getComputedStyle(node).gridTemplateColumns.split(" ").length,
            expected: width <= 420 ? 1 : width <= 620 ? Math.min(configured, 2) : configured,
          };
        })
    );
    if (!grids.length) {
      console.log(
        "EMPTY_GRID",
        await locator.evaluateAll((nodes) =>
          nodes.map((node) => ({
            cls: node.className,
            width: node.clientWidth,
            height: node.clientHeight,
            fields: node.children.length,
            display: getComputedStyle(node).display,
          }))
        )
      );
      await page.screenshot({ path: "tmp/form-columns-browser-empty.png", fullPage: true });
    }
    assert(grids.length);
    for (const grid of grids) {
      if (grid.actual !== grid.expected)
        await page.screenshot({ path: "tmp/form-columns-browser-failure.png", fullPage: true });
      assert.equal(grid.configured, columns);
      assert.equal(grid.actual, grid.expected, JSON.stringify(grid));
    }
    await locator.evaluateAll((nodes) => nodes.forEach((node) => delete node.dataset.columnProbe));
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  };
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 1000 });
    for (const columns of [1, 2, 3]) {
      console.log("CHECK_COLUMNS", width, columns);
      await page.goto(base + "/settings/engine?page=roles", { waitUntil: "domcontentloaded" });
      const picker = page.getByRole("group", { name: "تعداد ستون‌های فرم", exact: true });
      await picker
        .getByRole("button")
        .nth(columns - 1)
        .click();
      await page.getByRole("button", { name: "پیش‌نمایش فرم", exact: true }).click();
      await checkGrid(page.locator(".native-form-preview .schema-grid"), columns);
      await page.getByRole("button", { name: "بستن پیش‌نمایش فرم", exact: true }).click();
      const save = page.getByRole("button", { name: "ذخیرهٔ تغییرات صفحه", exact: true });
      if (await save.isEnabled()) {
        const saved = page.waitForResponse(
          (response) => response.url().includes("/engine/surfaces/roles/") && response.request().method() === "PUT"
        );
        await save.click();
        await saved;
        await page.waitForFunction(() => document.querySelector(".studio-save-actions button:last-child")?.disabled);
      }
      assert.equal(native.definition.form_columns, columns);
      await page.goto(base + "/roles", { waitUntil: "domcontentloaded" });
      await page.getByRole("button", { name: "نقش جدید", exact: true }).click();
      await checkGrid(page.locator(".access-modal .surface-layout-grid"), columns);
      console.log("NATIVE_COLUMNS_OK", width, columns);
      await page.getByRole("button", { name: "بستن", exact: true }).click();

      await page.goto(base + "/settings/engine?page=ticket&tab=layout", { waitUntil: "domcontentloaded" });
      await page
        .getByRole("group", { name: "تعداد ستون‌های فرم", exact: true })
        .getByRole("button")
        .nth(columns - 1)
        .click();
      await checkGrid(page.locator(".engine-studio-field-grid"), columns);
      console.log("CANVAS_COLUMNS_OK", width, columns);
      const publish = page.getByRole("button", { name: "اعمال روی فرم", exact: true });
      if (await publish.isEnabled()) {
        const published = page.waitForResponse(
          (response) => response.url().includes("/engine/forms/ticket/") && response.request().method() === "POST"
        );
        await publish.click();
        await published;
        await page.locator(".engine-status").filter({ hasText: "روی فرم اعمال شد" }).waitFor();
      }
      assert.equal(entityColumns, columns);
      await page.getByRole("button", { name: "پیش‌نمایش فرم", exact: true }).click();
      await checkGrid(page.locator(".engine-live-preview .schema-grid"), columns);
      await page.getByRole("button", { name: "ایجاد کار جدید", exact: true }).click();
      if (await page.locator(".engine-subtype select").count())
        await page.locator(".engine-subtype select").selectOption({ index: 1 });
      await checkGrid(page.locator(".engine-record-form .schema-grid"), columns);
      await page.locator('.access-modal button[aria-label="بستن"]').click();
      console.log("ENTITY_COLUMNS_OK", width, columns);
    }
  }
  assert.deepEqual(errors, []);
  console.log(
    "FORM_COLUMNS_BROWSER_OK selected=1,2,3 widths=1440,390 native_preview=true native_runtime=true entity_canvas=true entity_preview=true entity_runtime=true settings_writes=browser_fixture_only"
  );
} finally {
  await browser.close();
}
