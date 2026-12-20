/* Tandem Tutor — service worker.
 * Стратегії:
 *  - навігація: network-first, офлайн — кеш shell або offline.html;
 *  - статика: network-first, офлайн — кеш поточної версії;
 *  - API: network-only (свіжість важливіша за офлайн-читання).
 */

const VERSION = "tandem-v0.18.0";
const SHELL = [
  "/",
  "/offline.html",
  "/manifest.webmanifest",
  "/static/css/app.css",
  "/static/js/app.js",
  "/static/js/pwa.js",
  "/static/js/api.js",
  "/static/js/clipboard.js",
  "/static/js/labels.js",
  "/static/js/ui-copy.js",
  "/static/js/offline.js",
  "/static/js/lesson-copy.js",
  "/static/js/screens/auth.js",
  "/static/js/screens/home.js",
  "/static/js/screens/lesson.js",
  "/static/js/screens/lesson-help.js",
  "/static/js/screens/profile.js",
  "/static/js/screens/survey.js",
  "/static/js/screens/topic-requests.js",
  "/static/js/screens/vocabulary.js",
  "/static/js/screens/calibration.js",
  "/static/js/screens/result.js",
  "/static/icons/favicon-32.png",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/static/icons/maskable-512.png",
  "/static/icons/apple-touch-icon-180.png",
];

async function precacheShell() {
  const cache = await caches.open(VERSION);
  await cache.addAll(SHELL.map((path) => new Request(path, { cache: "reload" })));
  const html = await (await cache.match("/")).text();
  const importMap = html.match(/<script type="importmap">([\s\S]*?)<\/script>/);
  const modulePaths = importMap ? Object.values(JSON.parse(importMap[1]).imports) : [];
  const appAssets = [...html.matchAll(/(?:src|href)="(\/static\/[^"]+)"/g)]
    .map((match) => match[1]);
  const versionedAssets = [...new Set([...modulePaths, ...appAssets])]
    .filter((path) => !SHELL.includes(path));
  await cache.addAll(versionedAssets.map((path) => new Request(path, { cache: "reload" })));
  await self.skipWaiting();
}

self.addEventListener("install", (event) => {
  event.waitUntil(precacheShell());
});

self.addEventListener("message", (event) => {
  if (event.data === "activate") event.waitUntil(self.skipWaiting());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((key) => key.startsWith("tandem-") && key !== VERSION).map((key) => caches.delete(key)))
      )
      .then(() => self.clients.claim())
  );
});

async function networkFirst(request, fallbacks = []) {
  const cache = await caches.open(VERSION);
  let response;
  try {
    response = await fetch(request, { cache: "no-cache" });
    if (response.ok) {
      await cache.put(request, response.clone()).catch(() => {});
      return response;
    }
  } catch {
    // The app shell and the assets in this worker's cache can serve offline.
  }

  const cached = await cache.match(request);
  if (cached) return cached;
  for (const path of fallbacks) {
    const fallback = await cache.match(path);
    if (fallback) return fallback;
  }
  return response || Response.error();
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  const appPage = ["/", "/profile/", "/vocabulary/"].includes(url.pathname) || /^\/lesson\/[0-9a-f-]{36}\/$/i.test(url.pathname);
  if (request.mode === "navigate" && appPage) {
    event.respondWith(networkFirst(request, ["/", "/offline.html"]));
  } else if (url.pathname.startsWith("/static/") || SHELL.includes(url.pathname)) {
    event.respondWith(networkFirst(request));
  }
});
