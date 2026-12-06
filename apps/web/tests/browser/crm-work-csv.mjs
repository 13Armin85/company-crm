/* Read-only work export acceptance. CRM_CSV_FIXTURE=1 stubs only the export response for a local web preview. */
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

const quoteCsvCell = (value) => '"' + String(value).replaceAll('"', '""') + '"';

function parseCsv(input) {
  const rows = [],
    text = input.replace(/^\ufeff/, "");
  let row = [],
    cell = "",
    quoted = false;
  for (let index = 0; index < text.length; index++) {
    const character = text[index];
    if (character === '"') {
      if (quoted && text[index + 1] === '"') {
        cell += '"';
        index++;
      } else quoted = !quoted;
    } else if (!quoted && character === ",") {
      row.push(cell);
      cell = "";
    } else if (!quoted && (character === "\r" || character === "\n")) {
      if (character === "\r" && text[index + 1] === "\n") index++;
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else cell += character;
  }
  if (row.length || cell) {
    row.push(cell);
    rows.push(row);
  }
  assert(!quoted, "CSV quotes close correctly");
  return rows;
}
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  await context.addCookies([{ name: session.name, value: session.value, url: base, httpOnly: true, sameSite: "Lax" }]);
  const response = await context.request.get(
    `${base}/api/workspaces/${session.slug}/tasks/table/?view=all&tabs=unified&tab=all&page=1&page_size=10&include_counts=false`
  );
  assert(response.ok());
  const expected = await response.json();
  const userResponse = await context.request.get(base + "/api/users/me/");
  const user = await userResponse.json();
  const metadataResponse = await context.request.get(`${base}/api/workspaces/${session.slug}/engine/surfaces/ticket/`);
  const metadata = await metadataResponse.json();
  const configured = metadata.definition.columns.filter((field) => field !== "native:عملیات");
  assert(configured.length >= 2);
  const preferredColumns = [configured[1], configured[0]];
  await context.addInitScript(
    ({ key, reordered }) => {
      localStorage.setItem("crm-page-size:issues", "10");
      localStorage.setItem(
        key,
        JSON.stringify({
          columns: reordered.map((field) => ({ field, width: 240, pin: "" })),
          hidden: [],
        })
      );
    },
    { key: `crm-main-grid:${session.slug}:${user.id}:ticket:__main__`, reordered: preferredColumns }
  );
  const page = await context.newPage();
  page.setDefaultTimeout(60000);
  const errors = [];
  let submitted,
    reject = false,
    downloads = 0;
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("download", () => downloads++);
  await page.route("**/tasks/table/", async (route) => {
    if (route.request().method() !== "POST") {
      await route.continue();
      return;
    }
    submitted = route.request().postDataJSON();
    assert.equal(submitted.export, "csv");
    if (reject) {
      await route.fulfill({ status: 403, json: { detail: "مجوز دریافت خروجی ندارید." } });
      return;
    }
    if (process.env.CRM_CSV_FIXTURE === "1") {
      const columns = JSON.parse(submitted.export_columns);
      const rows = [
        columns.map((column) => column.title),
        ...Array.from({ length: expected.count }, (_row, index) =>
          columns.map((_column, column) => `ردیف ${index + 1} ستون ${column + 1}, "متن کامل"`)
        ),
      ];
      await route.fulfill({
        status: 200,
        body: "\ufeff" + rows.map((row) => row.map(quoteCsvCell).join(",")).join("\r\n") + "\r\n",
        headers: { "content-type": "text/csv; charset=utf-8" },
      });
    } else await route.continue();
  });
  await page.goto(base + "/issues?tab=all", { waitUntil: "domcontentloaded" });
  await page.locator(".main-native-table tbody tr[data-entry-key]").first().waitFor();
  await page.locator(".access-loading").waitFor({ state: "hidden" });
  if (expected.count > 10) {
    const next = page.waitForResponse(
      (result) => result.url().includes("/tasks/table/") && new URL(result.url()).searchParams.get("page") === "2"
    );
    await page.getByRole("button", { name: "صفحه بعد", exact: true }).click();
    await next;
  }
  await page.getByRole("button", { name: "تنظیم جدول", exact: true }).click();
  const button = page.getByRole("button", { name: "خروجی CSV جدول", exact: true });
  await button.waitFor();
  await page.waitForFunction(() =>
    Array.from(document.querySelectorAll("button")).some(
      (node) => node.textContent.includes("خروجی CSV جدول") && !node.disabled
    )
  );
  const ready = page.waitForEvent("download");
  await button.click();
  const download = await ready;
  const file = process.env.CRM_CSV_OUTPUT || "tmp/work-table-complete.csv";
  await download.saveAs(file);
  const contents = await readFile(file, "utf8");
  assert(contents.startsWith("\ufeff"));
  const rows = parseCsv(contents),
    columns = JSON.parse(submitted.export_columns);
  assert.equal(rows.length - 1, expected.count, "Export includes every matching row across pages");
  assert.deepEqual(
    rows[0],
    columns.map((column) => column.title)
  );
  assert.equal(columns[0].field, preferredColumns[0]);
  assert.equal(columns[1].field, preferredColumns[1]);
  assert(!columns.some((column) => column.field === "native:عملیات"));
  assert(rows.every((row) => row.length === columns.length));
  assert.equal(submitted.tab, "all");
  assert(!("page" in submitted) && !("page_size" in submitted));
  reject = true;
  await button.click();
  await page.locator(".main-table-simple-panel [role=alert]").waitFor();
  assert.equal(downloads, 1, "A denied export does not download an incomplete file");
  assert.deepEqual(errors, []);
  console.log(
    `WORK_CSV_BROWSER_OK rows=${expected.count} columns=${columns.length} all_pages=true reordered_headers=true bom=true denied_download_blocked=true js_errors=0`
  );
} finally {
  await browser.close();
}
