import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const playwright = process.env.CRM_BROWSER_PLAYWRIGHT ?? ".cache/browser/node_modules/playwright/index.mjs";
const { chromium } = await import(pathToFileURL(resolve(playwright)).href);
const env = Object.fromEntries(
  (await readFile(".env.dev", "utf8"))
    .split(/\r?\n/)
    .filter((line) => /^[A-Z_]+=/.test(line))
    .map((line) => {
      const separator = line.indexOf("=");
      return [line.slice(0, separator), line.slice(separator + 1).replace(/^(['"])(.*)\1$/, "$2")];
    })
);
const origin = process.env.CRM_BROWSER_URL ?? "http://localhost:3000";
const browser = await chromium.launch({
  executablePath: process.env.CRM_BROWSER_EXECUTABLE ?? "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.setDefaultTimeout(40_000);
  await page.goto(`${origin}/login`);
  await page.locator('input[name="email"]').fill(env.DEV_ADMIN_EMAIL);
  await page.locator('input[name="password"]').fill(env.DEV_ADMIN_PASSWORD);
  await page.locator(".auth-submit").click();
  await page.locator(".custom-dashboard").waitFor();

  const assistantEntry = page.locator(".shell-rail").getByRole("button", { name: "جست و جوی هوشمند", exact: true });
  await assistantEntry.click();
  await page.getByRole("heading", { name: "جست و جوی هوشمند", exact: true }).waitFor();
  const analysis = page.waitForResponse(
    (response) => response.request().method() === "POST" && response.url().endsWith("/assistant/ask/")
  );
  await page.getByLabel("پرسش شما").fill("کل کارها به تفکیک اولویت");
  await page.getByRole("button", { name: "ارسال پرسش" }).click();
  const reportResponse = await analysis;
  assert.equal(reportResponse.status(), 200);
  const answer = await reportResponse.json();
  assert.equal(answer.intent, "tickets.count");
  assert.ok(answer.table.total > 0);
  assert.ok(answer.chart.length > 0);
  await page.getByRole("region", { name: "جدول نتیجه" }).waitFor();
  await page.getByRole("button", { name: "ذخیرهٔ تحلیل" }).click();
  await page.getByText("تحلیل برای هفت روز ذخیره شد.").waitFor();
  await page.getByText("تحلیل‌های ذخیره‌شده", { exact: true }).click();
  await page.locator(".assistant-saved-list li").first().waitFor();

  await page.goto(origin);
  await page.locator(".custom-dashboard").waitFor();
  if (!(await page.locator(".assistant-widget").count())) {
    await page.getByRole("button", { name: "ویرایش چیدمان" }).click();
    await page.locator(".dashboard-editbar").getByRole("button", { name: "افزودن ویجت" }).click();
    await page
      .locator(".dashboard-gallery")
      .getByRole("button", { name: /جست و جوی هوشمند/ })
      .click();
  }
  await page.locator(".assistant-widget").getByRole("link", { name: "گفت‌وگو با جست و جوی هوشمند" }).waitFor();
  console.log(
    `Verified login, assistant, live report, saved analysis, and dashboard widget (${answer.table.total} visible tickets).`
  );
} finally {
  await browser.close();
}
