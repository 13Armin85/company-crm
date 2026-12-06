/* eslint-disable no-await-in-loop -- Navigation checks share a browser page. */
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
const browser = await chromium.launch({
  executablePath: process.env.CRM_BROWSER_EXECUTABLE || "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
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
    [1440, 900, "light"],
    [1920, 1080, "dark"],
  ]) {
    await page.setViewportSize({ width, height });
    await page.goto(base + "/settings/engine?page=ticket&tab=layout", { waitUntil: "domcontentloaded" });
    await page.locator(".design-studio .designer-field-card").first().waitFor({ timeout: 60000 });
    await page.evaluate((nextTheme) => (document.documentElement.dataset.theme = nextTheme), theme);
    if (width <= 1100) {
      assert(
        await page.locator(".engine-workspace-sidebar").evaluate((node) => node.getBoundingClientRect().height < 110),
        "Mobile page picker leaves space for the editor"
      );
    }
    if (width === 390) {
      await page.getByRole("button", { name: "ساخت صفحهٔ جدید", exact: true }).click();
      const createPage = page.getByRole("dialog", { name: "ساخت صفحهٔ جدید", exact: true });
      await createPage.locator(".sidebar-new-page").waitFor();
      await createPage.getByRole("button", { name: "بستن", exact: true }).click();
      await createPage.locator(".sidebar-new-page").waitFor({ state: "hidden" });
    }
    const nav = page.getByRole("navigation", { name: "انتخاب فرم یا جدول", exact: true });
    assert(await nav.getByRole("button", { name: "فرم", exact: true }).getAttribute("aria-current"));
    assert(
      await nav.evaluate((node) => node.getBoundingClientRect().height <= 115),
      "Primary navigation stays compact"
    );
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    await page.getByRole("button", { name: "افزودن ورودی", exact: true }).click();
    const library = page.getByRole("dialog", { name: "افزودن ورودی به فرم", exact: true });
    await library.waitFor();
    assert(
      await library.evaluate((node) => {
        const box = node.getBoundingClientRect();
        return box.left >= 0 && box.top >= 0 && box.right <= innerWidth + 1 && box.bottom <= innerHeight + 1;
      }),
      "Field library fits the viewport"
    );
    await library
      .getByRole("textbox", { name: "جستجوی ورودی‌های آماده", exact: true })
      .fill("no-field-matches-this-search");
    await library.locator(".designer-library-empty").waitFor();
    assert(
      await library
        .locator(".designer-library-footer")
        .evaluate((node) => node.getBoundingClientRect().bottom <= innerHeight + 1)
    );
    await library.getByRole("textbox", { name: "جستجوی ورودی‌های آماده", exact: true }).fill("");
    await library.getByRole("button", { name: "بستن فهرست ورودی‌ها", exact: true }).click();
    await library.waitFor({ state: "hidden" });
    await nav.getByRole("button", { name: "جدول", exact: true }).click();
    await page.locator(".studio-columns").waitFor();
    assert.equal(await nav.getByRole("button", { name: "جدول", exact: true }).getAttribute("aria-current"), "page");
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    await nav.getByRole("button", { name: "فرم", exact: true }).click();
    await page.locator(".engine-layout-scroll").waitFor();
    await page.getByRole("button", { name: "پیش‌نمایش فرم", exact: true }).click();
    await page.locator(".engine-live-preview .schema-grid").first().waitFor();
    await page.getByRole("button", { name: "طراحی فرم", exact: true }).click();
    await page.locator(".engine-layout-scroll").waitFor();
    await page.locator(".engine-workspace-advanced > summary").click();
    assert(await page.getByRole("navigation", { name: "تنظیمات پیشرفته طراحی", exact: true }).isVisible());
    await page.locator(".engine-workspace-advanced > summary").click();
    if (width <= 1100) await page.getByRole("button", { name: "انتخاب صفحه", exact: true }).click();
    const search = page.getByRole("searchbox", { name: "جستجوی بخش", exact: true });
    await search.fill("no-matching-page-for-browser-test");
    await page.locator(".engine-search-empty").waitFor();
    await page.getByRole("button", { name: "پاک کردن جستجو", exact: true }).first().click();
    await page.locator(".engine-design-category button[aria-current=page]").waitFor();
    if (width <= 1100) await page.getByRole("button", { name: "انتخاب صفحه", exact: true }).click();
    if (width === 1440) {
      await page.screenshot({ path: "tmp/design-studio-desktop.png", fullPage: true });
      await page.getByRole("button", { name: "مدیریت صفحات سایدبار", exact: true }).click();
      await page.locator(".engine-sidebar-manager").waitFor();
      assert(await page.getByRole("searchbox", { name: "جستجوی همهٔ صفحات قابل طراحی", exact: true }).isVisible());
    }
    if (width === 390) await page.screenshot({ path: "tmp/design-studio-mobile-dark.png", fullPage: true });
  }
  assert.deepEqual(errors, []);
  console.log(
    "DESIGN_STUDIO_OK sizes=5 themes=2 navigation=true tables=true preview=true advanced=true search=true sidebar_management=true"
  );
} finally {
  await browser.close();
}
