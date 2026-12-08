/* Compares the real widget and My Work tab. Only the dashboard layout is a browser-local fixture. */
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
assert.equal(new URL(base).host, "192.168.10.20", "Use the authorized CRM host for this production session");
const referred = (response) => {
  const url = new URL(response.url());
  return (
    url.pathname.endsWith("/tasks/table/") &&
    url.searchParams.get("tab") === "referred" &&
    url.searchParams.get("counts_only") !== "true"
  );
};
const query = (response) => {
  const params = new URL(response.url()).searchParams;
  params.delete("page");
  params.delete("page_size");
  return Object.fromEntries(params);
};
const browser = await chromium.launch({
  executablePath: process.env.CRM_BROWSER_EXECUTABLE || "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
let page;
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  await context.addCookies([{ name: session.name, value: session.value, url: base, httpOnly: true, sameSite: "Lax" }]);
  await context.addInitScript(() => {
    localStorage.setItem("crm-page-size:issues", "25");
  });
  const path = `/api/workspaces/${session.slug}/dashboard/`;
  const original = await context.request.get(base + path);
  assert(original.ok());
  const layout = await original.json();
  layout.tabs = [
    {
      id: "parity",
      title: "داشبورد",
      widgets: [
        {
          id: "referral-parity",
          type: "referred-by-me",
          title: "ارجاع شده توسط من",
          x: 0,
          y: 0,
          w: 12,
          h: 5,
          config: { rows: 8 },
        },
      ],
    },
  ];
  page = await context.newPage();
  page.setDefaultTimeout(45000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.route("**/api/**", async (route) => {
    assert(["GET", "HEAD", "OPTIONS"].includes(route.request().method()), "This test must not save data or layout");
    if (new URL(route.request().url()).pathname === path) await route.fulfill({ json: layout });
    else await route.continue();
  });
  const widgetReady = page.waitForResponse(referred);
  await page.goto(base + "/");
  const widgetResponse = await widgetReady;
  assert(widgetResponse.ok());
  const widgetData = await widgetResponse.json();
  const widget = page.locator(".dashboard-referred-widget");
  await widget.waitFor();
  await page.locator(".access-loading").waitFor({ state: "hidden" });
  const previewIds = widgetData.results.slice(0, 8).map((row) => row.item.id);
  const allLink = widget.getByRole("link", {
    name: `مشاهده همه (${widgetData.count.toLocaleString("fa-IR")})`,
    exact: true,
  });
  await allLink.waitFor();
  if (previewIds.length) {
    await widget.locator(".dashboard-referred-list > li > a").last().waitFor();
    const actual = await widget
      .locator(".dashboard-referred-list > li > a")
      .evaluateAll((nodes) => nodes.map((node) => node.getAttribute("href").split("/").at(-1)));
    assert.deepEqual(actual, previewIds);
  } else await widget.getByText("هنوز تیکتی ارجاع نداده‌اید.", { exact: true }).waitFor();
  const tabReady = page.waitForResponse(referred);
  await allLink.click();
  const tabResponse = await tabReady;
  assert(tabResponse.ok());
  const tabData = await tabResponse.json();
  assert.deepEqual(query(widgetResponse), query(tabResponse), "Widget and tab must use identical server filters");
  assert.equal(widgetData.count, tabData.count);
  assert.deepEqual(
    widgetData.results.map((row) => row.item.id),
    tabData.results.slice(0, widgetData.results.length).map((row) => row.item.id)
  );
  assert.equal(query(widgetResponse).view, "mine");
  assert.equal(query(widgetResponse).tabs, "unified");
  assert.deepEqual(errors, []);
  console.log(
    `REFERRED_PARITY_BROWSER_OK total=${tabData.count} preview=${previewIds.length} identical_filters=true identical_order=true personal_scope=true writes=0 js_errors=0`
  );
} finally {
  await page?.unrouteAll({ behavior: "ignoreErrors" });
  await browser.close();
}
