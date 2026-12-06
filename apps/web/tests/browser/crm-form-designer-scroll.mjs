/* eslint-disable no-await-in-loop -- Viewport and input checks run sequentially on each page. */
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
  for (const [width, height, touch] of [
    [320, 480, true],
    [390, 844, true],
    [768, 600, false],
    [1440, 900, false],
    [1920, 1080, false],
  ]) {
    const context = await browser.newContext({ viewport: { width, height }, hasTouch: touch, isMobile: touch });
    await context.addCookies([
      { name: session.name, value: session.value, url: base, httpOnly: true, sameSite: "Lax" },
    ]);
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(base + "/settings/engine?page=ticket&tab=layout", { waitUntil: "domcontentloaded" });
    await page.locator(".designer-field-card").first().waitFor({ timeout: 60000 });
    const region = page.locator(".engine-layout-scroll");
    await region.waitFor();
    assert(
      await region.evaluate((node) => node.scrollHeight > node.clientHeight && node.clientHeight < innerHeight),
      `Long form has its own bounded scroll area at ${width}px`
    );
    const first = region.locator(".designer-field-card").first();
    await first.scrollIntoViewIfNeeded();
    await first.hover();
    const before = await region.evaluate((node) => ({ inner: node.scrollTop, outer: scrollY }));
    await page.mouse.wheel(0, 200);
    await page.waitForFunction(
      (previous) => document.querySelector(".engine-layout-scroll").scrollTop > previous,
      before.inner
    );
    assert.equal(await page.evaluate(() => scrollY), before.outer, "Wheel scroll stays within the form layout");

    await region.focus();
    await region.evaluate((node) => (node.scrollTop = 0));
    await page.keyboard.press("PageDown");
    await page.waitForFunction(() => document.querySelector(".engine-layout-scroll").scrollTop > 0);

    if (touch) {
      await first.scrollIntoViewIfNeeded();
      const box = await first.boundingBox();
      const previous = await region.evaluate((node) => node.scrollTop);
      const cdp = await context.newCDPSession(page);
      const x = box.x + box.width / 2;
      const y = Math.min(height - 35, box.y + box.height / 2);
      await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] });
      for (let distance = 25; distance <= 125; distance += 25) {
        await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x, y: y - distance }] });
        await page.waitForTimeout(20);
      }
      await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
      await page.waitForFunction(
        (value) => document.querySelector(".engine-layout-scroll").scrollTop > value,
        previous
      );
      await cdp.detach();
    }

    const last = region.locator(".designer-field-card").last();
    await last.scrollIntoViewIfNeeded();
    assert(
      await last.evaluate((node) => {
        const box = node.getBoundingClientRect();
        const frame = node.closest(".engine-layout-scroll").getBoundingClientRect();
        return box.top >= Math.max(0, frame.top) - 1 && box.bottom <= Math.min(innerHeight, frame.bottom) + 1;
      }),
      "The final field is fully reachable"
    );
    await last.click();
    await page.locator(".designer-inspector-layer .engine-binding-settings").waitFor();
    assert(
      await page
        .locator(".designer-modal-footer")
        .evaluate((node) => node.getBoundingClientRect().bottom <= innerHeight + 1),
      "Inspector actions stay outside the canvas scroll clipping"
    );
    assert.deepEqual(errors, []);
    await context.close();
  }
  console.log(
    "FORM_DESIGNER_SCROLL_OK sizes=5 wheel=isolated keyboard=true touch=true last_field=reachable inspector=visible"
  );
} finally {
  await browser.close();
}
