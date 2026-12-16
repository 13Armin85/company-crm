import path from "node:path";
import { defineConfig } from "vitest/config";
import tsconfigPaths from "vite-tsconfig-paths";

// Unit tests do not need route generation, HMR or service-worker build plugins.
// Keep runtime module aliases identical to the web build.
export default defineConfig({
  plugins: [tsconfigPaths({ projects: [path.resolve(__dirname, "tsconfig.json")] })],
  resolve: {
    alias: {
      "next/link": path.resolve(__dirname, "app/compat/next/link.tsx"),
      "next/navigation": path.resolve(__dirname, "app/compat/next/navigation.ts"),
      "next/script": path.resolve(__dirname, "app/compat/next/script.tsx"),
    },
    dedupe: ["react", "react-dom", "@headlessui/react"],
  },
  test: {
    include: ["app/crm/**/*.test.{ts,tsx}", "app/portal/**/*.test.{ts,tsx}", "app/pwa/**/*.test.{ts,tsx}"],
    pool: "threads",
    maxWorkers: 2,
  },
});
