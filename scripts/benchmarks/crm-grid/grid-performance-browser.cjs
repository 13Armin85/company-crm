/* eslint-disable no-await-in-loop -- Browser navigation and benchmark samples must run serially. */
const { chromium } = require(process.env.CRM_PLAYWRIGHT_MODULE || "playwright-core");
const fs = require("node:fs"),
  path = require("node:path"),
  assert = require("node:assert/strict");
const artifacts = path.resolve(process.env.CRM_GRID_ARTIFACTS || "tmp/crm-grid-browser");
const variant = process.argv[2] || "baseline";
(async () => {
  const root = path.resolve(artifacts, "grid-performance-" + variant);
  const browser = await chromium.launch({
    ...(process.env.CRM_BROWSER_EXECUTABLE ? { executablePath: process.env.CRM_BROWSER_EXECUTABLE } : {}),
    headless: true,
  });
  const results = [];
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 950 } }),
      errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.addInitScript(() => {
      window.longTasks = [];
      new PerformanceObserver((list) => window.longTasks.push(...list.getEntries().map((e) => e.duration))).observe({
        type: "longtask",
        buffered: true,
      });
      window.firstRow = 0;
      new MutationObserver(() => {
        if (!window.firstRow && document.querySelector("[data-entry-key]")) window.firstRow = performance.now();
      }).observe(document, { subtree: true, childList: true });
    });
    await page.route("https://work-fixture.test/**", (route) => {
      const url = new URL(route.request().url());
      if (url.pathname === "/fixture.js" || url.pathname === "/web.css")
        return route.fulfill({ path: path.join(root, url.pathname.slice(1)) });
      return route.fulfill({
        contentType: "text/html; charset=utf-8",
        body: '<!doctype html><html lang="fa"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/web.css"></head><body><div id="root"></div><script>window.process={env:{NODE_ENV:"production"}}</script><script src="/fixture.js"></script></body></html>',
      });
    });
    for (const rows of (process.env.CRM_GRID_ROWS || "25,50,100").split(",").map(Number))
      for (const cols of (process.env.CRM_GRID_COLUMNS || "10,20,50,100").split(",").map(Number)) {
        const samples = [];
        for (let repeat = 0; repeat < 3; repeat++) {
          await page.goto(`https://work-fixture.test/?rows=${rows}&cols=${cols}`, { waitUntil: "networkidle" });
          await page.locator("[data-entry-key]").first().waitFor();
          const metrics = await page.evaluate(() => ({
            firstRowMs: window.firstRow - window.benchmarkStarted,
            domNodes: document.querySelectorAll("*").length,
            mountedRows: document.querySelectorAll("tbody tr[data-entry-key]").length,
            mountedCells: document.querySelectorAll("tbody td[data-column]").length,
            cellRenders: window.cellRenders,
            textReads: window.textReads,
            longTasks: window.longTasks.length,
            blockingMs: window.longTasks.reduce((s, n) => s + Math.max(0, n - 50), 0),
            heapBytes: performance.memory?.usedJSHeapSize,
          }));
          samples.push(metrics);
        }
        const scroll = await page.evaluate(async () => {
          const node = document.querySelector(".main-table-scroll");
          let last = performance.now(),
            frames = [];
          for (let i = 0; i < 60; i++)
            await new Promise((resolve) =>
              requestAnimationFrame((time) => {
                frames.push(time - last);
                last = time;
                node.scrollTop = ((i % 30) * (node.scrollHeight - node.clientHeight)) / 29;
                node.scrollLeft = ((-i % 30) * (node.scrollWidth - node.clientWidth)) / 29;
                resolve();
              })
            );
          return {
            p95FrameMs: frames.toSorted((a, b) => a - b)[Math.floor(frames.length * 0.95)],
            frames: frames.length,
            mountedCells: document.querySelectorAll("tbody td[data-column]").length,
          };
        });
        if (variant !== "baseline") {
          assert.ok(
            samples.every((s) => s.mountedRows < rows),
            `Rows not windowed ${rows}/${cols}`
          );
          if (cols > 12)
            assert.ok(
              samples.every((s) => s.mountedCells < s.mountedRows * cols),
              `Columns not windowed ${rows}/${cols}`
            );
        }
        results.push({ rows, columns: cols, samples, scroll });
      }
    assert.deepEqual(errors, []);
    fs.writeFileSync(
      path.join(artifacts, `grid-performance-${variant}.json`),
      JSON.stringify({ variant, viewport: { width: 1280, height: 950 }, syntheticOnly: true, results }, null, 2)
    );
    console.log(
      "GRID_BENCHMARK_COMPLETE=" + JSON.stringify({ variant, cases: results.length, largest: results.at(-1), errors })
    );
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
