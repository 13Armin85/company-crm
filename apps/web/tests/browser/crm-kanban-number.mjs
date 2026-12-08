/* Read-only production acceptance; clearing a number is simulated in this browser's GET response only. */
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
const base = process.env.CRM_BROWSER_URL || "http://192.168.10.20";
assert.equal(new URL(base).host, "192.168.10.20", "Use the authorized CRM host for this session");
const browser = await chromium.launch({
  executablePath: process.env.CRM_BROWSER_EXECUTABLE || "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
let page;
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  await context.addCookies([{ name: session.name, value: session.value, url: base, httpOnly: true, sameSite: "Lax" }]);
  const response = await context.request.get(
    `${base}/api/workspaces/${session.slug}/tasks/table/?view=all&tab=all&tabs=unified&page_size=100&include_counts=false`
  );
  assert(response.ok());
  const table = await response.json();
  const item = table.results.find((row) => row.kind === "issue" && row.item.work_number);
  assert(item, "API must provide the saved project ticket number");
  let showNumber = true;
  page = await context.newPage();
  page.setDefaultTimeout(45000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.route("**/api/**", async (route) => {
    assert(
      ["GET", "HEAD", "OPTIONS"].includes(route.request().method()),
      "Kanban verification must not change tickets"
    );
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/tasks/table/") && url.searchParams.get("counts_only") !== "true") {
      const current = structuredClone(item);
      if (!showNumber) current.item.work_number = null;
      await route.fulfill({ json: { ...table, results: [current], count: 1, pages: 1, page: 1 } });
    } else await route.continue();
  });
  const card = page.locator(".kanban-board .kanban-card").first();
  const overlay = page.locator(".kanban-card-overlay");
  const openBoard = async () => {
    await page.goto(base + "/issues?tab=all");
    const button = page.getByRole("button", { name: "برد کانبان", exact: true });
    await button.waitFor();
    await page.locator(".access-loading").waitFor({ state: "hidden" });
    await button.click();
    await card.waitFor();
  };
  const dragReference = async (expected) => {
    await card.scrollIntoViewIfNeeded();
    assert.equal(await card.locator(".kanban-card-top > span").innerText(), expected);
    assert.equal(await card.getAttribute("aria-disabled"), "false");
    const box = await card.locator("h3").boundingBox();
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width / 2 + 12, box.y + box.height / 2 + 4, { steps: 4 });
    await overlay.waitFor();
    assert.equal(await overlay.locator(".kanban-card-top > span").innerText(), expected);
    await page.keyboard.press("Escape");
    await page.mouse.up();
    await overlay.waitFor({ state: "hidden" });
  };
  await openBoard();
  assert.equal(await card.locator(".kanban-card-top > span").getAttribute("title"), "شماره تیکت");
  await dragReference(item.item.work_number);
  showNumber = false;
  await openBoard();
  const sequence = String(item.item.sequence_id).replace(/\d/g, (digit) => "۰۱۲۳۴۵۶۷۸۹"[Number(digit)]);
  const fallback = `${item.item.project_detail.identifier}-${sequence}`;
  assert.equal(await card.locator(".kanban-card-top > span").getAttribute("title"), "شناسه کار");
  await dragReference(fallback);
  assert.deepEqual(errors, []);
  console.log(
    "KANBAN_NUMBER_BROWSER_OK saved_number=true cleared_number_fallback=true drag_overlay_consistent=true writes=0 js_errors=0"
  );
} finally {
  await page?.unrouteAll({ behavior: "ignoreErrors" });
  await browser.close();
}
