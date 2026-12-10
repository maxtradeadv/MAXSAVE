"use strict";

const scope = self.registration.scope;
const prefix = "maxsave-guide:" + scope + ":";
const cacheName = prefix + "v45";
const navigationTimeout = 2500;
const cachedHome = new URL("./", scope).href;
const guidePaths = [new URL(cachedHome).pathname, new URL("index.html", scope).pathname];
const walletGuide = new URL("./#wallet-app", scope);
const retiredWalletPaths = ["wallet", "wallet/", "wallet.html"].map(path => new URL(path, scope).pathname);
const files = ["./", "./styles.css", "./guide-v38.js", "./languages-v34.js",
  "./connection-v29.js", "./manifest.webmanifest",
  "./icon-192.png", "./icon-512.png", "./coin.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(cacheName)
    .then((cache) => cache.addAll(files.map((file) => new Request(new URL(file, scope), {cache: "reload"}))))
    .then(() => self.skipWaiting()));
});
self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) =>
    Promise.all(keys.filter((key) => key.startsWith(prefix) && key !== cacheName)
      .map((key) => caches.delete(key)))
  ).then(() => self.clients.claim()));
});
async function loadPage(request) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), navigationTimeout);
  try {
    const response = await fetch(request, {signal: controller.signal});
    if (response.status >= 500 && guidePaths.includes(new URL(request.url).pathname)) {
      return (await caches.match(cachedHome, {cacheName})) || response;
    }
    // Keep the deadline active if the server sends headers but stalls the HTML.
    await response.clone().arrayBuffer();
    return response;
  } catch {
    // Cloudflare redirects /index.html to /. Use the canonical response for navigations.
    return (await caches.match(cachedHome, {cacheName})) || Response.error();
  } finally {
    clearTimeout(timeout);
  }
}

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET" || !event.request.url.startsWith(scope)) return;
  const url = new URL(event.request.url);
  if (event.request.mode === "navigate") {
    if (retiredWalletPaths.includes(url.pathname)) {
      event.respondWith(Response.redirect(walletGuide.href, 302));
      return;
    }
    event.respondWith(loadPage(event.request));
  } else if (files.some((file) => new URL(file, scope).href === url.href)) {
    event.respondWith(caches.open(cacheName).then(async (cache) =>
      (await cache.match(event.request)) || fetch(event.request)));
  }
});
