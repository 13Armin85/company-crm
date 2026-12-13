import { describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { renderToStaticMarkup } from "react-dom/server";
import { canApplyUpdate, isAppleMobile, secureAppUrl, visibleViewport } from "./capabilities";
import { PwaProvider, PwaInstallPanel, PwaInstallAction } from "./provider";

const origin = "https://192.168.10.20";
function worker() {
  const handlers: Record<string, (event: unknown) => void> = {};
  const store = new Map<string, Response>();
  const cache = {
    addAll: vi.fn(async () => {}),
    match: vi.fn(async (key: string | Request) => store.get(typeof key === "string" ? key : key.url)),
    put: vi.fn(async (key: Request, response: Response) => {
      store.set(key.url, response);
    }),
    keys: vi.fn(async () => [...store.keys()].map((key) => new Request(key))),
    delete: vi.fn(async (key: Request) => store.delete(key.url)),
  };
  const caches = {
    open: vi.fn(async () => cache),
    keys: vi.fn(async () => ["unrelated-cache", "amard-pwa-old", "start-url"]),
    delete: vi.fn(async () => true),
  };
  const self = {
    location: { origin },
    addEventListener: (key: string, handler: (event: unknown) => void) => {
      handlers[key] = handler;
    },
    clients: { claim: vi.fn() },
    skipWaiting: vi.fn(),
  };
  const fetch = vi.fn(async () => new Response("public script", { headers: { "Content-Type": "text/javascript" } }));
  runInNewContext(readFileSync(new URL("../../pwa/service-worker.js", import.meta.url), "utf8"), {
    self,
    caches,
    fetch,
    URL,
    Response,
  });
  return { handlers, store, cache, caches, self, fetch };
}
describe("PWA", () => {
  it("groups the insecure installation hint controls for equal sizing", () => {
    const html = renderToStaticMarkup(
      <PwaProvider>
        <span>application</span>
      </PwaProvider>
    );
    expect(html).toContain('class="pwa-notice-actions"');
    expect(html).toContain("باز کردن راهنما");
    expect(html).toContain('aria-label="بستن راهنمای نصب"');
  });
  it("fits the keyboard's visible area while preserving pinch zoom", () => {
    expect(visibleViewport({ height: 310.2, offsetTop: 44.1, scale: 1 })).toEqual({ height: "310px", top: "44px" });
    expect(visibleViewport({ height: 200, offsetTop: 0, scale: 2 })).toBeNull();
    expect(visibleViewport({ height: Number.NaN, offsetTop: 0, scale: 1 })).toBeNull();
  });
  it("keeps installation on the correct HTTPS environment", () => {
    expect(secureAppUrl("http://192.168.10.20:2026/settings?section=application")).toBe(
      "https://192.168.10.20:2027/settings?section=application"
    );
    expect(secureAppUrl("http://192.168.10.20/my-work")).toBe("https://192.168.10.20/my-work");
    expect(isAppleMobile("iPhone", "iPhone", 1)).toBe(true);
    expect(isAppleMobile("Safari", "MacIntel", 5)).toBe(true);
    expect(isAppleMobile("Safari", "MacIntel", 0)).toBe(false);
  });
  it("does not replace a page with unsaved forms", () => {
    expect(canApplyUpdate(["create:ticket"], false)).toBe(false);
    expect(canApplyUpdate([], true)).toBe(false);
    expect(canApplyUpdate([], false)).toBe(true);
  });
  it("renders installation guidance without browser APIs", () => {
    const html = renderToStaticMarkup(<PwaInstallPanel />);
    expect(html).toContain("HTTPS");
    expect(html).toContain("نصب");
    expect(html).toContain("/pwa-setup.html");
    expect(renderToStaticMarkup(<PwaInstallAction />)).toContain('aria-label="نصب برنامه"');
  });
  it("offers a safely opened HTML guide and separate downloadable guide and public certificate", () => {
    const html = renderToStaticMarkup(<PwaInstallPanel />);
    expect(html).toMatch(/href="\/pwa-setup\.html" target="_blank" rel="noopener noreferrer"/);
    expect(html).toMatch(/href="\/pwa-setup\.html" download="hamkar-pwa-guide\.html"/);
    expect(html).toMatch(/href="\/pwa-ca\.cer" download="hamkar-pwa-ca\.cer"/);
    expect(html).toContain('aria-label="راهنمای نصب برنامه"');
  });
  it("has valid self-contained manifest icons and an unrestricted orientation", () => {
    const manifest = JSON.parse(readFileSync(new URL("../../public/site.webmanifest.json", import.meta.url), "utf8"));
    expect(manifest).toMatchObject({
      id: "/",
      lang: "fa",
      dir: "rtl",
      scope: "/",
      start_url: "/",
      display: "standalone",
      orientation: "any",
    });
    for (const icon of manifest.icons) {
      const image = readFileSync(new URL(`../../public${icon.src}`, import.meta.url));
      expect(`${image.readUInt32BE(16)}x${image.readUInt32BE(20)}`).toBe(icon.sizes);
    }
  });
  it.each([
    "/api/users/me/",
    "/api/workspaces/private/tasks/",
    "/auth/sign-in/",
    "/uploads/report.pdf",
    "/live/socket",
    "/god-mode/",
    "/spaces/",
    "https://outside.test/assets/main-12345678.js",
  ])("never caches or intercepts %s", (path) => {
    const w = worker(),
      respondWith = vi.fn();
    w.handlers.fetch({
      request: { url: path.startsWith("https:") ? path : origin + path, method: "GET", mode: "navigate" },
      respondWith,
    });
    expect(respondWith).not.toHaveBeenCalled();
    expect(w.fetch).not.toHaveBeenCalled();
  });
  it("does not intercept writes", () => {
    const w = worker(),
      respondWith = vi.fn();
    w.handlers.fetch({ request: { url: origin + "/assets/main-12345678.js", method: "POST" }, respondWith });
    expect(respondWith).not.toHaveBeenCalled();
  });
  it("serves a public offline page instead of cached ticket HTML", async () => {
    const w = worker();
    w.fetch.mockRejectedValueOnce(new Error("Offline"));
    w.store.set("/offline.html", new Response("offline guidance"));
    let response: Promise<Response> | undefined;
    w.handlers.fetch({
      request: { url: origin + "/entities/ticket/private", method: "GET", mode: "navigate" },
      respondWith: (value: Promise<Response>) => {
        response = value;
      },
    });
    expect(await (await response!).text()).toBe("offline guidance");
    expect(w.cache.put).not.toHaveBeenCalled();
  });
  it("installs only public shell files and preserves unrelated caches", async () => {
    const w = worker();
    let pending: Promise<unknown> | undefined;
    const event = {
      waitUntil: (value: Promise<unknown>) => {
        pending = value;
      },
    };
    w.handlers.install(event);
    await pending;
    expect(w.cache.addAll).toHaveBeenCalledWith([
      "/offline.html",
      "/branding/amard-icon-192.png",
      "/branding/amard-icon-512.png",
    ]);
    expect(w.self.skipWaiting).not.toHaveBeenCalled();
    w.handlers.activate(event);
    await pending;
    expect(w.caches.delete).toHaveBeenCalledWith("amard-pwa-old");
    expect(w.caches.delete).not.toHaveBeenCalledWith("unrelated-cache");
    w.handlers.message({ data: { type: "SKIP_WAITING" } });
    expect(w.self.skipWaiting).toHaveBeenCalledOnce();
  });
  it("reuses immutable public assets and bounds the asset cache", async () => {
    const w = worker();
    for (let index = 0; index < 150; index++)
      w.store.set(`${origin}/assets/old-${String(index).padStart(8, "0")}.js`, new Response("old"));
    let response: Promise<Response> | undefined;
    const pending: Promise<unknown>[] = [];
    const event = {
      request: new Request(origin + "/assets/main-12345678.js"),
      respondWith: (value: Promise<Response>) => {
        response = value;
      },
      waitUntil: (value: Promise<unknown>) => pending.push(value),
    };
    w.handlers.fetch(event);
    expect(await (await response!).text()).toBe("public script");
    await Promise.all(pending);
    expect(w.store.size).toBeLessThanOrEqual(140);
    w.handlers.fetch(event);
    expect(await (await response!).text()).toBe("public script");
    expect(w.fetch).toHaveBeenCalledOnce();
  });
  it("does not cache HTML returned under a script URL", async () => {
    const w = worker();
    w.fetch.mockResolvedValueOnce(new Response("private HTML", { headers: { "Content-Type": "text/html" } }));
    let response: Promise<Response> | undefined;
    w.handlers.fetch({
      request: new Request(origin + "/assets/main-12345678.js"),
      respondWith: (value: Promise<Response>) => {
        response = value;
      },
      waitUntil: vi.fn(),
    });
    await response;
    expect(w.cache.put).not.toHaveBeenCalled();
  });
});
