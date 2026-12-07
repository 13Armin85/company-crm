/* Real deployed UI and read-only production data; mutations are intercepted in this browser only. */
/* oxlint-disable no-await-in-loop -- Search each status sequentially in the same virtualized dropdown. */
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
let page;
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  await context.addCookies([{ name: session.name, value: session.value, url: base, httpOnly: true, sameSite: "Lax" }]);
  const api = `${base}/api/workspaces/${session.slug}`;
  const response = await context.request.get(api + "/tasks/table/?view=all&tab=all&tabs=unified&page_size=10");
  assert(response.ok());
  const table = await response.json();
  const row = table.results.find(
    (item) => item.kind === "issue" && (table.project_states[item.item.project_id]?.length || 0) >= 14
  );
  assert(row, "A project ticket with the complete workflow is available");
  const id = row.item.id,
    project = row.item.project_id;
  const coreResponse = await context.request.get(api + `/tickets/${id}/core/`);
  assert(coreResponse.ok());
  const originalCard = await coreResponse.json();
  const states = table.project_states[project];
  const next = states.find(
    (state) => state.group === "started" && state.id !== row.item.state_id && state.id !== row.item.state_detail?.id
  );
  assert(next);
  page = await context.newPage();
  page.setDefaultTimeout(45000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  let statusRequest, targetRequest, createRequest;
  await page.route("**/api/**", async (route) => {
    const request = route.request(),
      url = new URL(request.url()),
      method = request.method();
    if (method === "PATCH" && url.pathname.endsWith(`/projects/${project}/issues/${id}/`)) {
      statusRequest = request.postDataJSON();
      await route.fulfill({ json: row.item });
    } else if (method === "POST" && url.pathname.endsWith(`/tickets/${id}/target/`)) {
      targetRequest = request.postDataJSON();
      await route.fulfill({ json: {} });
    } else if (method === "POST" && url.pathname.endsWith("/engine/entities/ticket/records/")) {
      createRequest = request.postDataJSON();
      await route.fulfill({
        json: { id: "11111111-1111-4111-8111-111111111111", revision: 1, values: createRequest.values, warnings: [] },
      });
    } else if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
      throw new Error("Unexpected mutation in read-only acceptance: " + method + " " + url.pathname);
    } else if (url.pathname.endsWith("/tasks/table/") && url.searchParams.get("counts_only") !== "true") {
      const current = structuredClone(row);
      if (statusRequest) {
        current.item.state_id = next.id;
        current.item.state_detail = next;
      }
      await route.fulfill({ json: { ...table, results: [current], count: 1, page: 1, pages: 1 } });
    } else if (url.pathname.endsWith(`/tickets/${id}/core/`)) {
      const card = structuredClone(originalCard);
      card.read_only = false;
      Object.assign(card.deadline, {
        target_minutes: targetRequest ? 300 : 4500,
        total_minutes: targetRequest ? 300 : 4500,
        started_at: null,
        target_at: null,
        state: "not_started",
        pending_extension: null,
      });
      card.deadline.can.set_target = true;
      await route.fulfill({ json: card });
    } else if (url.pathname.endsWith("/engine/entities/ticket/schema/") && !url.searchParams.has("record")) {
      // Isolate submission of the duration from organization-specific required relation fields.
      await route.fulfill({
        json: {
          entity: "ticket",
          title: "تیکت",
          schema_version: 1,
          defaults: {},
          layout: {
            columns: 2,
            tabs: [],
            sections: [{ id: "main", title: "اطلاعات اصلی", columns: 2, bindings: [{ field: "title" }] }],
          },
          fields: [
            {
              id: "title",
              code: "title",
              title: "عنوان آزمایشی",
              kind: "short_text",
              is_active: true,
              config: { required: true },
              binding: { field: "title", source: "name" },
            },
          ],
        },
      });
    } else await route.continue();
  });
  await page.goto(base + "/issues?tab=all");
  const status = page.locator(`tr[data-entry-key="${id}"] .issue-status-control`);
  await status.waitFor();
  await page.locator(".access-loading").waitFor({ state: "hidden" });
  await page.waitForTimeout(500);
  await status.getByRole("combobox").focus();
  if ((await status.getByRole("combobox").getAttribute("aria-expanded")) !== "true")
    await status.getByRole("button").click();
  const list = page.getByRole("listbox");
  await list.waitFor();
  for (const state of states) {
    await status.getByRole("combobox").fill(state.name);
    await list.getByRole("option", { name: state.name, exact: true }).waitFor();
  }
  await status.getByRole("combobox").fill(next.name);
  const savedStatus = page.waitForResponse(
    (result) => result.request().method() === "PATCH" && result.url().endsWith(`/issues/${id}/`)
  );
  await list.getByRole("option", { name: next.name, exact: true }).click();
  assert((await savedStatus).ok());
  assert.deepEqual(statusRequest, { state_id: next.id });
  console.log("STATUS_INLINE_OK choices=14 patch=true");
  await page.getByRole("button", { name: "ایجاد کار جدید", exact: true }).click();
  const createPanel = page.locator(".create-modal");
  await createPanel.locator("form, .engine-subtype select").first().waitFor();
  const subtype = createPanel.locator(".engine-subtype select");
  if (await subtype.count())
    await subtype.selectOption(
      await subtype.locator("option").evaluateAll((options) => options.find((option) => option.value).value)
    );
  await createPanel.getByLabel("عنوان آزمایشی", { exact: false }).fill("آزمون مهلت روز و ساعت");
  await createPanel.getByLabel("مدت انجام — روز", { exact: true }).fill("2");
  await createPanel.getByLabel("مدت انجام — ساعت", { exact: true }).fill("3");
  await createPanel.locator('button[type="submit"]').click();
  await createPanel.waitFor({ state: "hidden" });
  assert.deepEqual(createRequest.target_duration, { days: 2, hours: 3 });
  console.log("CREATE_HOURS_OK days=2 hours=3");
  await page.goto(base + `/entities/ticket/${id}`);
  const target = page.locator(".ticket-target");
  await target.waitFor();
  await page.locator(".access-loading").waitFor({ state: "hidden" });
  assert((await target.locator(".ticket-target-budget").innerText()).includes("۳ روز و ۳ ساعت"));
  await target.getByRole("button", { name: "تعیین مهلت و مدت انجام", exact: true }).click();
  const edit = page.locator(".ticket-modal");
  await edit.waitFor();
  assert.equal(await edit.getByLabel("مدت انجام — روز", { exact: true }).inputValue(), "3");
  assert.equal(await edit.getByLabel("مدت انجام — ساعت", { exact: true }).inputValue(), "3");
  await edit.getByLabel("مدت انجام — روز", { exact: true }).fill("0");
  await edit.getByLabel("مدت انجام — ساعت", { exact: true }).fill("5");
  await edit.getByLabel("دلیل تغییر", { exact: true }).fill("بررسی ساعت بدون روز");
  await edit.locator('button[type="submit"]').click();
  await edit.waitFor({ state: "hidden" });
  assert.deepEqual(targetRequest.duration, { days: 0, hours: 5 });
  await target.locator(".ticket-target-budget strong").filter({ hasText: "۵ ساعت" }).waitFor();
  await page.setViewportSize({ width: 320, height: 900 });
  await page.waitForTimeout(200);
  assert(await target.locator(".ticket-target-budget").evaluate((node) => node.scrollWidth <= node.clientWidth + 1));
  assert.deepEqual(errors, []);
  console.log(
    "HOURS_STATUS_BROWSER_OK create=2d3h edit_preserved=3d3h hours_only=5h statuses=14 inline_patch=true mobile=320 writes=browser_intercepted js_errors=0"
  );
} catch (error) {
  await page?.screenshot({ path: "tmp/hours-status-failure.png" });
  throw error;
} finally {
  await page?.unrouteAll({ behavior: "ignoreErrors" });
  await browser.close();
}
