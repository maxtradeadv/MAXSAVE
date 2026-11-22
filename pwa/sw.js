"use strict";

const scope = self.registration.scope;
const prefix = "maxsave-guide:" + scope + ":";
const cacheName = prefix + "v26";
const files = ["./", "./index.html", "./styles.css?v=25", "./guide-v25.js", "./languages-v25.js", "./manifest.webmanifest",
  "./icon-192.png?v=26", "./icon-512.png?v=26", "./coin.png?v=26"];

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
self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET" || !event.request.url.startsWith(scope)) return;
  const url = new URL(event.request.url);
  if (event.request.mode === "navigate") {
    event.respondWith(fetch(event.request).catch(() =>
      caches.open(cacheName).then((cache) => cache.match("./index.html"))));
  } else if (files.some((file) => new URL(file, scope).href === url.href)) {
    event.respondWith(caches.open(cacheName).then(async (cache) =>
      (await cache.match(event.request)) || fetch(event.request)));
  }
});
