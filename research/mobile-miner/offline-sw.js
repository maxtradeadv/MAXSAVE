// The package build replaces this token with a digest of the dashboard assets.
const CACHE_PREFIX = "maxsave-mobile-shell-";
const CACHE = CACHE_PREFIX + "__MAXSAVE_ASSET_REVISION__";
const INTEGRITY = __MAXSAVE_ASSET_INTEGRITY__;
const root = new URL(self.registration.scope);
const index = new URL("index.html", root);
const monitor = new URL("monitor/", root);
const ASSETS = [
 "./", "browser.css", "offline-register.js", "manifest.webmanifest", "coin.png",
 "icon-180.png", "icon-192.png", "icon-512.png", "online-miner.mjs",
 "public-device-local.mjs", "public-telemetry-mobile.mjs", "public-monitor-model.mjs",
 "header-chain.mjs", "ledger.mjs", "emission.mjs", "online-wallet-policy.mjs", "block-cache.mjs",
 "worker-policy.mjs", "parallel-replay.mjs", "gateways.mjs",
 "chainstate-cache.mjs", "proof-cache.mjs", "proof-revision.mjs", "proof-worker-client.mjs",
 "proof-worker.js", "mobile-probe.js", "mobile-probe.wasm",
 "monitor/", "monitor/monitor.css", "monitor/manifest.webmanifest",
 "monitor/monitor.mjs", "monitor/mining-stats.mjs", "monitor/timeline-chart.mjs",
].map(path => new URL(path, root).href);

function assetRequest(url, cache) {
 // The origin redirects explicit index.html requests to the canonical scope URL.
 const path = url.slice(root.href.length);
 const name = url.endsWith("/") ? path + "index.html" : path;
 const integrity = INTEGRITY[name];
 if (!integrity) throw new Error("Missing offline asset digest");
 return new Request(url, {cache,redirect:"error",integrity});
}

self.addEventListener("install", event => {
 event.waitUntil(caches.open(CACHE).then(cache =>
  cache.addAll(ASSETS.map(url => assetRequest(url, "reload")))
 ));
});

self.addEventListener("activate", event => {
 event.waitUntil((async()=>{
  const names=await caches.keys();
  await Promise.all(names.filter(name=>name.startsWith(CACHE_PREFIX)&&name!==CACHE)
   .map(name=>caches.delete(name)));
  await self.clients.claim();
 })());
});

self.addEventListener("fetch", event => {
 const request=event.request;
 if(request.method!=="GET")return;
 const url=new URL(request.url);
 if(url.origin!==root.origin)return;
 let canonical = url.href;
 if (request.mode === "navigate") {
  if (url.pathname === root.pathname || url.pathname === index.pathname) canonical = root.href;
  if (url.pathname === monitor.pathname.slice(0, -1)) {
   event.respondWith(Response.redirect(monitor.href, 308));
   return;
  }
  if (url.pathname === monitor.pathname || url.pathname === monitor.pathname + "index.html") {
   canonical = monitor.href;
  }
 }
 if(!ASSETS.includes(canonical))return;
 event.respondWith(caches.open(CACHE).then(cache=>
  cache.match(canonical).then(response=>{
   if(response)return response;
   return fetch(assetRequest(canonical));
  })
 ));
});
