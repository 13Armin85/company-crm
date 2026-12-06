/* eslint-disable no-await-in-loop -- Navigations and viewport checks share one browser page. */
/* Read-only responsive checks against a running CRM. CRM_BROWSER_SESSION points to a
 * private JSON file with {name, value, slug}; never commit this session file.
 * Set CRM_BROWSER_DRIVER to a Playwright module if using a custom browser install.
 */
import assert from "node:assert/strict";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { readFile, writeFile } from "node:fs/promises";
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
const paths = [
  "/settings/engine?page=ticket&tab=layout",
  "/settings/engine?page=ticket&tab=preview",
  "/settings/engine?page=ticket&tab=table",
  "/",
  "/projects",
  "/issues",
  "/my-work",
  "/team",
  "/organization",
  "/roles",
  "/routing",
  "/inbox",
  "/daily-report",
  "/daily-report/team",
  "/support-activities",
  "/reports",
  "/calendar",
  "/leave-requests",
  "/leave-templates",
  "/settings",
  "/settings?section=profile",
  "/settings?section=notifications",
  "/settings?section=security",
  "/settings?section=members",
  "/entities",
  "/workflow-inbox",
  "/correspondence",
  "/help",
  "/absences",
  "/signatures",
  "/portal-settings",
  "/daily-report/settings",
  "/reports/source/my_work",
  "/reports/source/ticket_deadlines",
  "/reports/source/daily_reports",
  "/entities/ticket",
  "/entities/project",
];
const widths = [320, 390, 600, 768, 1024, 1440, 1920];
const results = [];
const errors = [];
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  await context.addCookies([{ name: session.name, value: session.value, url: base, httpOnly: true, sameSite: "Lax" }]);
  for (const [path, key] of [
    ["projects/table/", "project"],
    ["members/", "member"],
    ["organization/roles/", "role"],
    ["tasks/table/?tab=all&view=all&tabs=unified", "ticket"],
  ]) {
    const response = await context.request.get(
      base + "/api/workspaces/" + session.slug + "/" + path + (path.includes("?") ? "&" : "?") + "page=1&page_size=10"
    );
    if (response.ok()) {
      const body = await response.json();
      const rows = body.results || [];
      if (rows[0]) {
        const row = rows[0];
        if (key === "project")
          paths.push(
            "/projects/" + row.id,
            "/projects/" + row.id + "?tab=issues",
            "/projects/" + row.id + "?tab=settings"
          );
        if (key === "member") paths.push("/team/" + (row.member?.id || row.id));
        if (key === "role") paths.push("/roles/" + row.id + "/permissions");
        if (key === "ticket") paths.push("/edit/" + (row.kind === "task" ? "task" : "ticket") + "/" + row.item.id);
      }
    }
  }
  const page = await context.newPage();
  page.on("pageerror", (error) => errors.push({ path: new URL(page.url()).pathname, message: error.message }));
  for (const path of paths) {
    await page.goto(base + path, { waitUntil: "domcontentloaded" });
    await page.locator(".page-content").waitFor({ timeout: 60000 });
    await page.waitForLoadState("networkidle", { timeout: 15000 }).catch(() => {});
    if (process.env.RESPONSIVE_CSS)
      await page.addStyleTag({ content: await readFile(process.env.RESPONSIVE_CSS, "utf8") });
    for (const width of widths) {
      await page.setViewportSize({ width, height: width === 600 ? 480 : 1000 });
      await page.waitForTimeout(100);
      const result = await page.evaluate(() => {
        const viewport = innerWidth;
        // Tables, calendars and code editors can scroll within their own bounded frame.
        // eslint-disable-next-line unicorn/consistent-function-scoping -- This function must execute inside the browser.
        const outside = (node) => {
          for (let parent = node.parentElement; parent && parent !== document.body; parent = parent.parentElement) {
            const style = getComputedStyle(parent);
            if (["auto", "scroll", "hidden", "clip"].includes(style.overflowX) && parent.clientWidth > 0) return false;
          }
          return true;
        };
        const nodes = Array.from(document.querySelectorAll(".page-content *")).filter((node) => {
          const box = node.getBoundingClientRect(),
            style = getComputedStyle(node);
          return (
            box.width > 0 &&
            box.height > 0 &&
            style.position !== "fixed" &&
            style.visibility !== "hidden" &&
            style.display !== "none" &&
            (box.right > viewport + 1 || box.left < -1) &&
            outside(node)
          );
        });
        return {
          overflow: document.documentElement.scrollWidth > viewport + 1,
          scrollWidth: document.documentElement.scrollWidth,
          offenders: nodes.slice(0, 8).map((node) => ({
            tag: node.tagName,
            cls: typeof node.className === "string" ? node.className : "svg",
            width: Math.round(node.getBoundingClientRect().width),
            left: Math.round(node.getBoundingClientRect().left),
          })),
        };
      });
      if (result.overflow || result.offenders.length) results.push({ path, width, ...result });
    }
    await writeFile(
      process.env.CRM_BROWSER_OUTPUT || "tmp/responsive-acceptance.json",
      JSON.stringify({ results, errors }, null, 2)
    );
    console.log("AUDITED", path);
  }
  await writeFile(
    process.env.CRM_BROWSER_OUTPUT || "tmp/responsive-acceptance.json",
    JSON.stringify({ results, errors }, null, 2)
  );
  console.log(
    "RESPONSIVE_ACCEPTANCE",
    JSON.stringify({ pages: paths.length, widths: widths.length, issues: results.length, js_errors: errors.length })
  );
  assert.deepEqual(results, [], "Pages must stay within the viewport; wide tables must scroll inside their own frame");
  assert.deepEqual(errors, [], "Responsive navigation must not cause JavaScript errors");
} finally {
  await browser.close();
}
