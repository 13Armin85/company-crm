/* Opens real forms without saving; checks desktop/mobile navigation, scrolling, focus and dropdown portals. */
/* oxlint-disable no-await-in-loop -- Viewport checks share one browser page and must run sequentially. */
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
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await context.addCookies([{ name: session.name, value: session.value, url: base, httpOnly: true, sameSite: "Lax" }]);
  const page = await context.newPage();
  page.setDefaultTimeout(45000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  // This acceptance test must never submit a record or change saved preferences.
  await page.route("**/api/**", async (route) => {
    assert(["GET", "HEAD", "OPTIONS"].includes(route.request().method()), "Forms must not save during this test");
    await route.continue();
  });

  async function checkForm(label, width) {
    const panel = page.locator(".create-modal");
    await panel.waitFor();
    await page.locator(".access-loading").waitFor({ state: "hidden" });
    await panel.locator("form, .engine-subtype select").first().waitFor();
    const subtype = panel.locator(".engine-subtype select");
    if (await subtype.count()) {
      const value = await subtype
        .locator("option")
        .evaluateAll((options) => options.find((option) => option.value)?.value);
      assert(value, "Configured ticket type exists");
      await subtype.selectOption(value);
    }
    await panel.locator("form").waitFor();
    await page.waitForTimeout(350);
    await page.keyboard.press("Tab");
    const layers = await panel.evaluate((node) => {
      const dialog = node.closest('[role="dialog"]');
      const sidebarLayers = Array.from(
        document.querySelectorAll(".shell-panel, .shell-rail, .shell-header, .shell-backdrop")
      ).map((element) => Number.parseInt(getComputedStyle(element).zIndex, 10) || 0);
      const box = node.getBoundingClientRect();
      return {
        modal: Number.parseInt(getComputedStyle(dialog).zIndex, 10),
        sidebar: Math.max(...sidebarLayers),
        left: box.left,
        right: box.right,
        focused: dialog.contains(document.activeElement),
      };
    });
    assert(
      layers.modal > layers.sidebar,
      `${label} ${width}: dialog ${layers.modal} must cover navigation ${layers.sidebar}`
    );
    assert(layers.left >= -1 && layers.right <= width + 1, `${label} ${width}: form fits viewport`);
    assert(layers.focused, `${label} ${width}: keyboard focus stays in form`);
    const submit = panel.locator('button[type="submit"]').last();
    await submit.scrollIntoViewIfNeeded();
    await submit.waitFor({ state: "visible" });
    const hit = await submit.evaluate((node) => {
      const box = node.getBoundingClientRect();
      const top = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
      return node.contains(top);
    });
    assert(hit, `${label} ${width}: submit is reachable above navigation`);
    const choice = panel.locator('.searchable-select input[role="combobox"]:enabled').first();
    if (await choice.count()) {
      await choice.scrollIntoViewIfNeeded();
      if ((await choice.getAttribute("aria-expanded")) !== "true")
        await choice.locator("..").getByRole("button").click();
      const list = page.getByRole("listbox").last();
      await list.waitFor({ timeout: 10000 });
      const unobscured = await list.evaluate((node) => {
        const box = node.getBoundingClientRect();
        const top = document.elementFromPoint(
          box.left + box.width / 2,
          Math.max(0, box.top) + Math.min(box.height / 2, 20)
        );
        return node.contains(top);
      });
      assert(unobscured, `${label} ${width}: dropdown stays above form`);
      await page.keyboard.press("Escape");
    }
    if (width === 1024 || width === 320) await page.screenshot({ path: `tmp/form-layer-${label}-${width}.png` });
    await panel.locator(":scope > header").getByRole("button", { name: "بستن", exact: true }).click();
    await panel.waitFor({ state: "hidden" });
    console.log(
      `FORM_LAYER_OK form=${label} width=${width} modal=${layers.modal} navigation=${layers.sidebar} scroll=true focus=true`
    );
  }

  for (const width of [1440, 1024, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(base + "/issues?tab=all");
    const create = page.getByRole("button", { name: "ایجاد کار جدید", exact: true });
    await create.waitFor();
    await page.locator(".access-loading").waitFor({ state: "hidden" });
    await create.click();
    await checkForm("ticket", width);
    if (width <= 980) {
      if (width > 760) await page.locator(".shell-rail-toggle").click();
      else await page.getByRole("button", { name: "بازکردن منوی اصلی", exact: true }).click();
      await page.locator(".app-shell.is-mobile-nav-open").waitFor();
    }
    await page.locator(".shell-panel").getByRole("button", { name: "پروژهٔ جدید", exact: true }).click();
    await checkForm("project", width);
    if (width <= 980) {
      await page.getByRole("button", { name: "بستن منو", exact: true }).click();
    }
  }
  await page.evaluate(() => {
    document.documentElement.dataset.theme = "dark";
  });
  await page.getByRole("button", { name: "ایجاد کار جدید", exact: true }).click();
  await checkForm("ticket-dark", 320);
  assert.deepEqual(errors, []);
  console.log(
    "FORM_LAYERS_BROWSER_OK widths=1440,1024,768,390,320 forms=11 mobile_navigation_open=true dark=true writes=0 js_errors=0"
  );
} finally {
  await browser.close();
}
