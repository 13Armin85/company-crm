/* eslint-disable no-await-in-loop -- Each resize is measured before proceeding to the next viewport. */
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const { chromium } = await import(
  pathToFileURL(resolve(process.env.CRM_BROWSER_DRIVER || ".cache/browser/node_modules/playwright/index.mjs")).href
);
const browser = await chromium.launch({
  executablePath: process.env.CRM_BROWSER_EXECUTABLE || "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
try {
  const page = await browser.newPage();
  const css = await readFile("packages/ui/styles/schema-form.css", "utf8");
  for (const width of [320, 390, 600, 768, 1024, 1440, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    for (const columns of [1, 2, 3]) {
      await page.setContent(
        `<style>*{box-sizing:border-box}body{margin:0;direction:rtl;font-family:Tahoma}main{padding:16px}input{max-width:100%}</style><main><div class="schema-form"><section class="schema-section"><h3>اطلاعات اصلی</h3><div class="schema-grid" data-columns="${columns}" style="--schema-columns:${columns}">${Array.from({ length: 6 }, (_, index) => `<div class="schema-field"><label>عنوان ورودی ${index + 1} و مشخصات تکمیلی</label><input value="متن فارسی" /></div>`).join("")}</div></section></div></main>`
      );
      await page.addStyleTag({ content: css });
      const result = await page.evaluate(() => {
        const grid = document.querySelector(".schema-grid");
        return {
          columns: getComputedStyle(grid).gridTemplateColumns.split(" ").length,
          overflow: document.documentElement.scrollWidth > innerWidth,
          controls: Array.from(document.querySelectorAll("input")).every((node) => {
            const box = node.getBoundingClientRect();
            return box.width >= 130 && box.right <= innerWidth && box.left >= 0;
          }),
        };
      });
      assert.equal(
        result.columns,
        width - 32 <= 420 ? 1 : width - 32 <= 620 ? Math.min(columns, 2) : columns,
        `${width}px, ${columns} configured columns`
      );
      assert(!result.overflow);
      assert(result.controls);
    }
  }
  console.log(
    "RESPONSIVE_FORM_LAYOUT_OK widths=7 configured_columns=1,2,3 mobile=single_column desktop=preserved controls=visible"
  );
} finally {
  await browser.close();
}
