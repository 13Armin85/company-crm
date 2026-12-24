import path from "node:path";
import { pathToFileURL } from "node:url";
const root = process.cwd(),
  web = path.join(root, "apps/web");
const mode = process.argv[2] || "grid";
const fixtures = {
  grid: ["grid-performance-fixture", "grid-performance-after"],
  cache: ["table-cache-browser-fixture", "table-cache-browser-bundle"],
  status: ["work-status-browser-fixture", "work-status-browser-bundle"],
};
if (!fixtures[mode]) throw new Error("Expected grid, cache or status");
const [entry, directory] = fixtures[mode];
const artifacts = path.resolve(process.env.CRM_GRID_ARTIFACTS || "tmp/crm-grid-browser");
const { build } = await import(pathToFileURL(path.join(web, "node_modules/vite/dist/node/index.js")));
await build({
  configFile: false,
  root: web,
  define: {
    "process.env": JSON.stringify({ NODE_ENV: "production" }),
    "process.platform": JSON.stringify("win32"),
    "import.meta.env.VITE_API_BASE_URL": JSON.stringify("https://work-fixture.test"),
  },
  resolve: {
    alias: [
      { find: /^@plane\/ui$/, replacement: path.join(root, "packages/ui/dist/index.js") },
      ...["react", "react-dom", "react-router", "@tanstack/react-query"].map((find) => ({
        find,
        replacement: path.join(web, "node_modules", find),
      })),
    ],
    dedupe: ["react", "react-dom", "@headlessui/react"],
  },
  build: {
    outDir: path.join(artifacts, directory),
    emptyOutDir: true,
    lib: {
      entry: path.join(root, "scripts/benchmarks/crm-grid", entry + ".tsx"),
      name: "EventPrivacyFixture",
      formats: ["iife"],
      fileName: () => "fixture.js",
    },
    cssCodeSplit: false,
  },
});
