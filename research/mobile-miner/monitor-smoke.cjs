const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const os = require("node:os");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {execFileSync} = require("node:child_process");
const {chromium, webkit} = require("playwright");

const mime = {
  ".html": "text/html", ".mjs": "application/javascript", ".js": "application/javascript",
  ".css": "text/css", ".webmanifest": "application/manifest+json", ".png": "image/png",
  ".wasm": "application/wasm",
};
const publicAddress = "a".repeat(64);
const otherAddress = "b".repeat(64);

async function archiveFixture(root) {
  const from = name => import(pathToFileURL(path.join(root, name)).href);
  const {HeaderChain, GENESIS_TIME, sha, concat, bytes, unhex} = await from("header-chain.mjs");
  const {nextLedger} = await from("ledger.mjs");
  const {onlineWalletPolicy} = await from("online-wallet-policy.mjs");
  const {summarizeMining} = await from("monitor/mining-stats.mjs");
  const chain = await HeaderChain.create(
    async () => new Uint8Array(32),
    (view, parent, payload, id) => nextLedger(view, parent, payload, id, onlineWalletPolicy),
  );
  const rows = [];
  async function add(parent, address, timestamp) {
    const payload = Buffer.from(JSON.stringify([address, 0, []]));
    const {target} = await chain.context(parent);
    const raw = concat(
      Buffer.from("MSVPOW02"), unhex(parent), await sha(payload), bytes(target, 32),
      bytes(timestamp, 8), bytes(1n, 8),
    );
    const entry = await chain.accept(raw, payload, timestamp);
    rows.push({
      seq: rows.length + 1, id: entry.id, parent,
      data: Buffer.from(concat(raw, payload)).toString("base64"),
    });
    return entry.id;
  }
  const time = GENESIS_TIME + 6000n;
  const first = await add(chain.id, publicAddress, time);
  const second = await add(first, otherAddress, time + 60n);
  await add(first, publicAddress, time + 61n); // A side branch at equal work.
  await add(second, publicAddress, time + 120n);
  const totals = summarizeMining(chain, publicAddress);
  assert.equal(totals.tip.height, 3);
  assert.equal(totals.blocks, 2);
  assert.equal(totals.recent[0].reward, null);
  assert.equal(totals.earned, chain.entries.get(second).state.coins.get(second + ":reward")?.atoms ?? 0n);
  assert.deepEqual(totals.networkRecent.map(block => block.height), [3, 2, 1]);
  assert.equal(totals.networkHashrate, Number(totals.tip.work - chain.entries.get(first).work) / 120);
  assert.deepEqual(summarizeMining(chain).networkRecent, totals.networkRecent);
  return {genesis: chain.id, tip: totals.tip.id, rows, reward: totals.earned, networkReward: totals.networkReward};
}

function formatMSV(value) {
  const fraction = (value % 100000000n).toString().padStart(8, "0").replace(/0+$/, "");
  return (value / 100000000n).toString() + (fraction ? "," + fraction : "") + " MSV";
}

async function run() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "maxsave-monitor-"));
  let server;
  try {
    fs.cpSync(path.resolve(process.argv[2]), root, {recursive: true});
    // The fixture uses actual header and ledger code. RandomX itself is tested in offline-smoke.cjs.
    fs.writeFileSync(path.join(root, "proof-worker.js"),
      "self.onmessage=({data})=>self.postMessage({id:data.id,digest:new Uint8Array(32)});");
    execFileSync("python3", [process.argv[3], root]);
    const fixture = await archiveFixture(root);
    let apiUnavailable = true, originUnavailable = false;
    const apiRequests = [];
    server = http.createServer((request, response) => {
      const url = new URL(request.url, "http://localhost");
      if (url.pathname.startsWith("/api/")) {
        apiRequests.push([request.method, request.url]);
        if (apiUnavailable) { response.writeHead(502).end(); return; }
        const result = url.pathname === "/api/v2/status"
          ? {genesis: fixture.genesis, database_ok: true, emission_version: 4, cached_blocks: fixture.rows.length}
          : {blocks: fixture.rows.filter(row => row.seq > Number(url.searchParams.get("after")))};
        response.writeHead(200, {"Content-Type": "application/json"}).end(JSON.stringify(result));
        return;
      }
      if (originUnavailable) { response.writeHead(503).end(); return; }
      const route = url.pathname;
      const filename = (route === "/" || route === "/monitor/" ? route + "index.html" : route).slice(1);
      if (!/^(?:monitor\/)?[a-zA-Z0-9_.-]+$/.test(filename) || !fs.existsSync(path.join(root, filename))) {
        response.writeHead(404).end(); return;
      }
      const headers = {"Content-Type": mime[path.extname(filename)] || "application/octet-stream"};
      if (route.startsWith("/monitor/")) {
        headers["Content-Security-Policy"] = "default-src 'self'; worker-src 'self'; form-action 'none'";
      }
      response.writeHead(200, headers).end(fs.readFileSync(path.join(root, filename)));
    });
    await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
    const url = "http://127.0.0.1:" + server.address().port;
    const engines = process.env.MAXSAVE_CHROMIUM_PATH ? [chromium] : [chromium, webkit];
    for (const engine of engines) {
      apiUnavailable = true;
      originUnavailable = false;
      apiRequests.length = 0;
      const browser = await engine.launch({executablePath: process.env.MAXSAVE_CHROMIUM_PATH});
      try {
        const page = await browser.newPage({viewport: {width: 390, height: 844}});
        const errors = [];
        page.on("pageerror", error => errors.push(error.message));
        await page.goto(url + "/monitor/");
        await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
        await page.locator("#address").fill(publicAddress);
        await page.getByRole("button", {name: "Pantau"}).click();
        await page.getByText("Arsip jaringan belum dapat diverifikasi.", {exact: false}).waitFor();
        assert.equal(await page.locator("#network-blocks").textContent(), "—");
        apiUnavailable = false;
        await page.getByRole("button", {name: "Perbarui"}).click();
        await page.getByText("Snapshot relay terverifikasi", {exact: false}).waitFor();
        assert.equal(await page.locator("#network-blocks").textContent(), "3");
        assert.equal(await page.locator("#network-reward").textContent(), formatMSV(fixture.networkReward));
        assert.equal(await page.locator("#wallet-blocks").textContent(), "2");
        assert.equal(await page.locator("#wallet-reward").textContent(), formatMSV(fixture.reward));
        assert.equal(await page.locator("#network-point").textContent(), "Blok 3 · Menunggu payout");
        assert.equal(await page.locator("#wallet-point").textContent(), "Blok 3 · Menunggu payout");
        await page.locator("#network-chart").press("ArrowLeft");
        assert.match(await page.locator("#network-point").textContent(), /^Blok 2 · .* MSV$/);
        await page.locator("#wallet-chart").press("Home");
        assert.equal(await page.locator("#wallet-point").textContent(), "Blok 1 · " + formatMSV(fixture.reward));
        assert.equal(await page.locator("#history:not([open])").count(), 1);
        assert.equal(await page.locator("#network-details:not([open])").count(), 1);
        await page.locator("#network-details summary").click();
        assert.equal(await page.locator("#network-hash").textContent(), fixture.tip);
        assert.match(await page.locator("#network-hashrate").textContent(), / H\/s$/);
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));
        await page.locator("#network-details summary").click();
        assert.equal(await page.locator("#wallet-history").getByText("Menunggu payout").count(), 1);
        assert.equal(await page.locator("#wallet-history tr").count(), 2);
        assert.ok(apiRequests.some(([, route]) => route === "/api/v2/blocks?after=0"));
        assert.ok(apiRequests.every(([method, route]) => method === "GET" && !route.includes(publicAddress)));
        await page.waitForFunction(() => !document.getElementById("refresh").disabled);
        originUnavailable = true;
        apiUnavailable = true;
        await page.goto(url + "/monitor");
        await page.getByText("Snapshot terverifikasi dari perangkat ini.").waitFor();
        assert.equal(page.url(), url + "/monitor/");
        assert.equal(await page.locator("#network-blocks").textContent(), "3");
        assert.ok(await page.locator("#network-chart").isVisible());
        assert.equal(await page.locator("#network-point").textContent(), "Blok 3 · Menunggu payout");
        await page.locator("#address").fill("invalid");
        await page.getByRole("button", {name: "Pantau"}).click();
        await page.getByText("Masukkan alamat publik MAXSAVE yang valid.").waitFor();
        assert.deepEqual(errors, []);
        console.log(engine.name(), "PASS: monitor charts, hash, ledger, privacy, cached outage and address validation");
      } finally {
        await browser.close();
      }
    }
  } finally {
    server?.close();
    fs.rmSync(root, {recursive: true, force: true});
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
