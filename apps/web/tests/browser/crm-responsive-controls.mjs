/* eslint-disable no-await-in-loop -- A sequence of interactions shares the same browser page. */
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
const browser = await chromium.launch({
  executablePath: process.env.CRM_BROWSER_EXECUTABLE || "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const base = process.env.CRM_BROWSER_URL || "http://localhost:3000";
const css = process.env.RESPONSIVE_CSS ? await readFile(process.env.RESPONSIVE_CSS, "utf8") : "";
try {
  const context = await browser.newContext();
  await context.addCookies([{ name: session.name, value: session.value, url: base, httpOnly: true, sameSite: "Lax" }]);
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  for (const [width, height, theme] of [
    [320, 480, "light"],
    [390, 844, "dark"],
    [768, 600, "light"],
    [1024, 768, "dark"],
    [1440, 1000, "light"],
  ]) {
    await page.setViewportSize({ width, height });
    await page.goto(base + "/settings/engine?page=ticket&tab=layout", { waitUntil: "domcontentloaded" });
    await page.locator(".designer-field-card").first().waitFor({ timeout: 60000 });
    if (css) await page.addStyleTag({ content: css });
    await page.evaluate((nextTheme) => (document.documentElement.dataset.theme = nextTheme), theme);
    const titles = page.locator(".designer-field-title > .crm-truncate");
    assert(
      await titles.evaluateAll((nodes) =>
        nodes.every((node) => node.scrollWidth <= node.clientWidth + 1 && node.scrollHeight <= node.clientHeight + 1)
      ),
      `Field titles fit at ${width}px`
    );
    if (width <= 600) {
      assert.equal(
        await page
          .locator(".engine-studio-field-grid")
          .first()
          .evaluate((node) => getComputedStyle(node).gridTemplateColumns.split(" ").length),
        1
      );
    }
    await page.locator(".designer-field-card").first().click();
    const panel = page.locator(".engine-binding-settings");
    await panel.waitFor();
    const panelBox = await panel.boundingBox();
    assert(
      panelBox.x >= 0 &&
        panelBox.y >= 0 &&
        panelBox.x + panelBox.width <= width + 1 &&
        panelBox.y + panelBox.height <= height + 1,
      JSON.stringify({ width, height, panelBox })
    );
    assert(await page.locator(".designer-inspector-close").isVisible());
    assert(
      await page.locator(".designer-modal-footer").evaluate((node) => {
        const box = node.getBoundingClientRect();
        return box.top >= 0 && box.bottom <= innerHeight + 1;
      })
    );
    await page.locator(".designer-inspector-controls .engine-binding-advanced > summary").click();
    await page.locator(".designer-inspector-scroll").evaluate((node) => (node.scrollTop = node.scrollHeight));
    assert(
      await page
        .locator(".designer-modal-footer")
        .evaluate((node) => node.getBoundingClientRect().bottom <= innerHeight + 1)
    );
    await page.getByRole("button", { name: "بستن تنظیمات ورودی", exact: true }).click();
    await page.getByRole("button", { name: "پیش‌نمایش فرم", exact: true }).click();
    const grid = page.locator(".engine-live-preview .schema-grid").first();
    await grid.waitFor();
    if (width <= 600)
      assert.equal(await grid.evaluate((node) => getComputedStyle(node).gridTemplateColumns.split(" ").length), 1);
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  }
  await context.close();
  const publicContext = await browser.newContext();
  const publicPage = await publicContext.newPage();
  publicPage.on("pageerror", (error) => errors.push(error.message));
  // Customer data is a browser fixture; no portal account or request is created.
  await publicPage.route("**/api/portal/v1/**", async (route) => {
    const url = new URL(route.request().url());
    let response = {};
    if (url.pathname.endsWith("/session/"))
      response = {
        account: {
          display_name: "کاربر آزمایشی درگاه",
          username: "test",
          customer: "شرکت نمونه با عنوان طولانی برای آزمون نمایش",
          notify: { portal: true, email: false, sms: false },
          channels_available: { email: false, sms: false },
          idle_minutes: 30,
        },
        csrf_token: "browser-fixture",
      };
    else if (url.pathname.endsWith("/requests/"))
      response = {
        results: [
          {
            id: "sample",
            number: "تیکت ۱۲۳",
            subject: "عنوان درخواست پشتیبانی برای آزمون نمایش در موبایل",
            status: { code: "open", title: "باز" },
            created_at: "2026-12-06T09:00:00Z",
            updated_at: "2026-12-06T09:00:00Z",
            unread: true,
          },
        ],
        count: 1,
        page: 1,
        pages: 1,
        statuses: [{ code: "open", title: "باز" }],
        unread: 1,
      };
    else if (url.pathname.endsWith("/requests/sample/"))
      response = {
        id: "sample",
        number: "تیکت ۱۲۳",
        subject: "عنوان درخواست پشتیبانی",
        status: { code: "open", title: "باز" },
        messages: [],
        quotes: [],
        feedback: null,
        can_feedback: false,
        can_message: true,
        files: { max_count: 5, max_size: 10485760, extensions: ["pdf"] },
      };
    await route.fulfill({ json: response });
  });
  for (const path of [
    "/login",
    "/portal/login",
    "/portal",
    "/portal/new",
    "/portal/settings",
    "/portal/requests/sample",
  ]) {
    await publicPage.goto(base + path, { waitUntil: "domcontentloaded" });
    await publicPage.waitForLoadState("networkidle", { timeout: 10000 }).catch(() => {});
    if (css) await publicPage.addStyleTag({ content: css });
    for (const width of [320, 390, 768, 1440]) {
      await publicPage.setViewportSize({ width, height: 900 });
      await publicPage.waitForTimeout(100);
      assert(
        await publicPage.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
        `${path} at ${width}px`
      );
    }
  }
  assert.deepEqual(errors, []);
  console.log(
    "RESPONSIVE_CONTROLS_OK designer_sizes=5 inspector_footer=reachable titles=complete preview=responsive public_portal_pages=6 portal_sizes=4 js_errors=0"
  );
} finally {
  await browser.close();
}
