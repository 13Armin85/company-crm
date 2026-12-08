/* Synthetic note/status payloads. Fixture mode serves static assets only, without production data or cookies. */
/* oxlint-disable no-await-in-loop -- Responsive checks operate sequentially on the same editor. */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { resolve, extname, sep } from "node:path";
import { pathToFileURL } from "node:url";

const fixture = process.env.CRM_UI_FIXTURE === "1";
let server, page;
let base = process.env.CRM_BROWSER_URL || "http://192.168.10.20";
if (fixture) {
  const root = resolve("apps/web/build/client");
  const mime = {
    ".html": "text/html",
    ".js": "application/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".png": "image/png",
    ".ico": "image/x-icon",
  };
  server = createServer(async (request, response) => {
    try {
      const url = new URL(request.url, "http://127.0.0.1");
      const file = extname(url.pathname)
        ? resolve(root, "." + decodeURIComponent(url.pathname))
        : resolve(root, "index.html");
      assert(file.startsWith(root + sep));
      response.setHeader("content-type", mime[extname(file)] || "application/octet-stream");
      response.end(await readFile(file));
    } catch {
      response.writeHead(404);
      response.end();
    }
  });
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  base = `http://127.0.0.1:${server.address().port}`;
} else assert.equal(new URL(base).host, "192.168.10.20", "Use the authorized CRM host for the production session");

const { chromium } = await import(
  pathToFileURL(resolve(process.env.CRM_BROWSER_DRIVER || ".cache/browser/node_modules/playwright/index.mjs")).href
);
const browser = await chromium.launch({
  executablePath: process.env.CRM_BROWSER_EXECUTABLE || "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const projectId = "11111111-1111-4111-8111-111111111111",
  issueId = "22222222-2222-4222-8222-222222222222";
const titles = [
  "باز",
  "در صف انجام",
  "در دست بررسی",
  "در انتظار تحلیل",
  "در حال انجام",
  "انجام شده",
  "در حال تست",
  "تست شده با خطا",
  "تست شده نهایی",
  "عدم اشکال برنامه",
  "منتظر جواب",
  "تکراری",
  "غیر قابل انجام",
  "بسته",
];
const states = titles.map((name, index) => ({
  id: `33333333-3333-4333-8333-${String(index).padStart(12, "0")}`,
  name,
  group: [5, 8, 9, 11, 12, 13].includes(index) ? "completed" : index === 4 ? "started" : "unstarted",
  color: "#5865d9",
}));
const permissions = [
  "Dashboard.Personal.Manage",
  "Issue.View",
  "Issue.ViewAll",
  "Issue.Edit",
  "Issue.Status.Edit",
  "Issue.Create",
  "Routing.Route",
  "Project.View",
  "User.View",
];
const navigation = {
  categories: [
    {
      id: "home",
      label: "داشبورد",
      title: "داشبورد",
      icon: "Home",
      to: "/sections/home",
      items: [{ code: "home", path: "/", to: "/sections/home", label: "داشبورد", icon: "Home", end: true }],
    },
    {
      id: "work",
      label: "کارها",
      title: "کارها",
      icon: "CheckSquare2",
      to: "/sections/work",
      items: [
        {
          code: "issues",
          path: "/issues",
          to: "/sections/work/issues",
          label: "کارها",
          icon: "CheckSquare2",
          end: true,
        },
      ],
    },
  ],
  routes: [],
  entities: [],
  design_pages: [],
  design_tabs: [],
  preferences: { design_sidebar: null },
};
navigation.routes = navigation.categories.flatMap((category) =>
  category.items.map((item) => ({ ...item, category: category.id }))
);
let layout = {
  revision: 1,
  gallery: [],
  tabs: [
    {
      id: "notes",
      title: "داشبورد",
      widgets: [
        {
          id: "note-fixture",
          type: "note",
          title: "یادداشت‌ها",
          x: 0,
          y: 0,
          w: 6,
          h: 5,
          config: { notes: [{ id: "old", title: "پیگیری روزانه", text: "متن نمونه برای بررسی نمایش یادداشت" }] },
        },
      ],
    },
  ],
};
let noteSaves = 0,
  statusSaves = 0,
  statusId = states[0].id;
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  if (!fixture) {
    const session = JSON.parse(
      await readFile(process.env.CRM_BROWSER_SESSION || "tmp/flat-work-browser-session.json", "utf8")
    );
    await context.addCookies([
      { name: session.name, value: session.value, url: base, httpOnly: true, sameSite: "Lax" },
    ]);
  }
  page = await context.newPage();
  page.setDefaultTimeout(30000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  if (fixture)
    await context.route("**/*", async (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== base) await route.abort();
      else await route.continue();
    });
  await page.route("**/auth/**", async (route) => {
    if (fixture) await route.fulfill({ json: { csrf_token: "synthetic-test-token" } });
    else await route.continue();
  });
  await page.route("**/api/**", async (route) => {
    const request = route.request(),
      url = new URL(request.url()),
      path = url.pathname,
      method = request.method();
    let data = {};
    if (method === "PUT" && path.endsWith("/dashboard/")) {
      const body = request.postDataJSON();
      layout = { ...layout, tabs: body.tabs, revision: layout.revision + 1 };
      noteSaves++;
      data = layout;
    } else if (method === "PATCH" && path.endsWith(`/projects/${projectId}/issues/${issueId}/`)) {
      const body = request.postDataJSON();
      assert.deepEqual(body, { state_id: states[4].id });
      statusId = body.state_id;
      statusSaves++;
    } else if (!["GET", "HEAD", "OPTIONS"].includes(method)) throw new Error("Unexpected write in fixture acceptance");
    else if (path.endsWith("/dashboard/")) data = layout;
    else if (path.endsWith("/navigation/")) data = navigation;
    else if (path.endsWith("/access/me/")) {
      if (!fixture) {
        await route.continue();
        return;
      }
      data = { permissions, is_admin: true, roles: [] };
    } else if (path === "/api/users/me/") {
      if (!fixture) {
        await route.continue();
        return;
      }
      data = { id: "fixture-user", display_name: "کاربر آزمایشی", timezone: "Asia/Tehran" };
    } else if (path.endsWith("/users/me/workspaces/")) {
      if (!fixture) {
        await route.continue();
        return;
      }
      data = [{ id: "fixture-workspace", slug: "fixture", name: "محیط آزمایشی" }];
    } else if (path.endsWith("/appearance/")) data = { theme: "light", density: "comfortable", accent: "#5865d9" };
    else if (path.endsWith("/engine/catalog/")) data = { entities: [] };
    else if (/\/engine\/surfaces\/(ticket|task)\/$/.test(path))
      data = {
        code: "ticket",
        definition: { columns: ["native:عنوان کار", "native:وضعیت", "native:عملیات"] },
        native_fields: [],
        engine_fields: [],
        schema: { fields: [], layout: { tabs: [], sections: [] } },
      };
    else if (path.endsWith("/projects/details/")) data = [{ id: projectId, name: "پروژه آزمایشی", identifier: "DEMO" }];
    else if (path.endsWith(`/projects/${projectId}/states/`)) data = states;
    else if (path.endsWith("/tasks/table/"))
      data = {
        results:
          url.searchParams.get("counts_only") === "true"
            ? []
            : [
                {
                  kind: "issue",
                  item: {
                    id: issueId,
                    name: "تیکت آزمایشی",
                    project_id: projectId,
                    work_number: "TT000123",
                    sequence_id: 1,
                    state_detail: states.find((state) => state.id === statusId),
                    project_detail: { id: projectId, name: "پروژه آزمایشی", identifier: "DEMO" },
                    assignee_details: [{ id: "fixture-user", display_name: "کاربر آزمایشی" }],
                    priority: "medium",
                    created_at: "2026-12-08T08:00:00Z",
                  },
                },
              ],
        count: 1,
        page: 1,
        pages: 1,
        page_size: 25,
        tab_counts: { all: 1, in_progress: 1 },
        project_states: { [projectId]: states },
      };
    else if (/\/(members|roles)\/$/.test(path)) data = [];
    await route.fulfill({ json: data });
  });
  await page.goto(base + "/");
  const widget = page.locator(".dashboard-widget-note");
  await widget.waitFor();
  await page.locator(".access-loading").waitFor({ state: "hidden" });
  await widget.getByRole("button", { name: "یادداشت جدید", exact: true }).click();
  await widget.getByLabel("عنوان یادداشت", { exact: true }).fill("یادداشت نمونه");
  await widget.getByLabel("یادداشت شخصی", { exact: true }).fill("متن نوشته‌شده هنگام بزرگ کردن پنجره حفظ می‌شود.");
  await widget.hover();
  await widget.locator(":scope > header").getByRole("button", { name: "تمام‌صفحه", exact: true }).click();
  await page.locator(".dashboard-widget-note.dashboard-widget-full").waitFor();
  assert.equal(await widget.getByLabel("عنوان یادداشت", { exact: true }).inputValue(), "یادداشت نمونه");
  const size = await widget.boundingBox();
  assert(size.width <= 722 && size.height < 850, "Expanded note stays compact on desktop");
  const dimensions = async () => {
    const save = await widget.locator(".dashboard-note-save").boundingBox(),
      cancel = await widget.locator(".dashboard-note-cancel").boundingBox();
    assert(
      Math.abs(save.width - cancel.width) < 1 && Math.abs(save.height - cancel.height) < 1,
      "Save and cancel must have identical dimensions"
    );
    assert(save.height === 36 && save.width === 108);
    assert(Math.abs(save.y - cancel.y) < 1, "Actions stay on one row on mobile");
  };
  await dimensions();
  await page.screenshot({ path: "tmp/compact-notes-desktop.png" });
  await widget.locator(".dashboard-note-save").click();
  await widget.locator(".dashboard-note-editor").waitFor({ state: "hidden" });
  assert.equal(noteSaves, 1);
  await widget.getByRole("button", { name: "یادداشت نمونه", exact: true }).click();
  const reading = page.locator(".dashboard-note-dialog");
  await reading.waitFor();
  assert(await reading.evaluate((node) => Number(getComputedStyle(node.closest('[role="dialog"]')).zIndex) > 1001));
  await page.keyboard.press("Escape");
  await reading.waitFor({ state: "hidden" });
  assert(await widget.evaluate((node) => node.classList.contains("dashboard-widget-full")));
  await widget.getByRole("button", { name: "یادداشت جدید", exact: true }).click();
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForTimeout(100);
    const box = await widget.boundingBox();
    assert(box.x >= 0 && box.x + box.width <= width + 1 && box.y >= 0 && box.height <= 900);
    await dimensions();
  }
  await page.evaluate(() => {
    document.documentElement.dataset.theme = "dark";
  });
  await page.screenshot({ path: "tmp/compact-notes-mobile-dark.png" });
  await widget.locator(".dashboard-note-cancel").click();
  assert.equal(noteSaves, 1, "Cancel does not persist notes");
  await widget
    .locator(":scope > header")
    .getByRole("button", { name: "بستن نمای بزرگ یادداشت‌ها", exact: true })
    .click();
  await page.goto(base + "/issues?tab=all");
  const board = page.getByRole("button", { name: "برد کانبان", exact: true });
  await board.waitFor();
  await page.locator(".access-loading").waitFor({ state: "hidden" });
  await board.click();
  const card = page.locator(".kanban-board .kanban-card").first();
  await card.waitFor();
  await card.getByRole("button", { name: "عملیات کار", exact: true }).click();
  const menu = page.locator(".issue-action-menu");
  await menu.waitFor();
  assert.equal(await menu.getByRole("menuitemradio").count(), 0);
  const picker = menu.getByRole("combobox", { name: "وضعیت تیکت", exact: true });
  assert.equal(await picker.count(), 1);
  assert((await menu.boundingBox()).height < 420);
  await page.screenshot({ path: "tmp/compact-kanban-menu.png" });
  await menu.getByRole("button", { name: "باز کردن وضعیت تیکت", exact: true }).click();
  const list = page.getByRole("listbox");
  await list.waitFor();
  await page.screenshot({ path: "tmp/compact-kanban-status-options.png" });
  await picker.fill("در حال انجام");
  const saved = page.waitForResponse(
    (response) => response.request().method() === "PATCH" && response.url().endsWith(`/issues/${issueId}/`)
  );
  await list.getByRole("option", { name: "در حال انجام", exact: true }).click();
  assert((await saved).ok());
  await menu.waitFor({ state: "hidden" });
  assert.equal(statusSaves, 1);
  assert.deepEqual(errors, []);
  console.log(
    "NOTES_MENU_BROWSER_OK compact_notes=true equal_buttons=108x36 draft_retained=true save_cancel=true nested_note_visible=true widths=1440,390,320 dark=true status_dropdown=true status_patch=true writes=fixture_only"
  );
} catch (error) {
  await page?.screenshot({ path: "tmp/notes-menu-failure.png" });
  throw error;
} finally {
  await page?.unrouteAll({ behavior: "ignoreErrors" });
  await browser.close();
  if (server) await new Promise((done) => server.close(done));
}
