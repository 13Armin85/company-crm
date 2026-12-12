/* Only public assets: no API, authentication, user uploads or application HTML. */
const RELEASE = "__CRM_PWA_RELEASE__";
const CACHE = `amard-pwa-${RELEASE}`;
const OFFLINE = "/offline.html";
const MAX_ASSETS = 140;
const SHELL = [OFFLINE, "/branding/amard-icon-192.png", "/branding/amard-icon-512.png"];
self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)));
});
self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const names = await caches.keys();
      await Promise.all(
        names
          .filter((name) => name !== CACHE && (name.startsWith("amard-pwa-") || ["start-url", "dev"].includes(name)))
          .map((name) => caches.delete(name))
      );
      await self.clients.claim();
    })()
  );
});
self.addEventListener("message", (event) => {
  if (event.data?.type === "SKIP_WAITING") self.skipWaiting();
});
async function cacheAsset(request, event) {
  const cache = await caches.open(CACHE);
  const found = await cache.match(request);
  if (found) return found;
  const response = await fetch(request);
  if (response.ok && !response.redirected && !(response.headers.get("Content-Type") || "").includes("text/html")) {
    const copy = response.clone();
    event.waitUntil(
      (async () => {
        await cache.put(request, copy);
        const keys = await cache.keys();
        await Promise.all(
          keys
            .filter((key) => !SHELL.includes(new URL(key.url).pathname))
            .slice(0, Math.max(0, keys.length - MAX_ASSETS))
            .map((key) => cache.delete(key))
        );
      })()
    );
  }
  return response;
}
self.addEventListener("fetch", (event) => {
  const request = event.request,
    url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (/^\/(?:api|auth|uploads|static|live|god-mode|spaces)(?:\/|$)/.test(url.pathname)) return;
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(async () => {
        const cache = await caches.open(CACHE);
        return (await cache.match(OFFLINE)) || new Response("اتصال به سامانه برقرار نیست.", { status: 503 });
      })
    );
  } else if (
    !url.search &&
    (SHELL.includes(url.pathname) ||
      /^\/assets\/[^/]+-[\w-]{8,}\.(?:js|css|woff2?|png|svg|ico|webp)$/.test(url.pathname))
  ) {
    event.respondWith(cacheAsset(request, event));
  }
});
