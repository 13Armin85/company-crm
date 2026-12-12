import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import type { Plugin } from "vite";

export function pwaPlugin(release: string): Plugin {
  return {
    name: "crm-pwa",
    apply: "build",
    generateBundle(options) {
      if (!options.dir?.replaceAll("\\", "/").endsWith("/client")) return;
      const template = readFileSync(new URL("./pwa/service-worker.js", import.meta.url), "utf8");
      const version = createHash("sha256")
        .update(release + template)
        .digest("hex")
        .slice(0, 16);
      this.emitFile({ type: "asset", fileName: "sw.js", source: template.replaceAll("__CRM_PWA_RELEASE__", version) });
    },
  };
}
