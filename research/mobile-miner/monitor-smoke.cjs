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
  const {CAP, YEAR, schedule} = await from("emission.mjs");
  const {onlineWalletPolicy} = await from("online-wallet-policy.mjs");
  const {summarizeMining, summarizeMiningPeriod, estimateNetworkHashrate} = await from("monitor/mining-stats.mjs");
  const chain = await HeaderChain.create(
    async () => new Uint8Array(32),
    (view, parent, payload, id) => nextLedger(view, parent, payload, id, onlineWalletPolicy),
  );
  assert.equal(estimateNetworkHashrate(chain), null);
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
  const time = GENESIS_TIME + 3n * 86400n + 17n * 3600n + 30n;
  const first = await add(chain.id, otherAddress, time);
  const second = await add(first, publicAddress, time + 60n);
  const estimate = estimateNetworkHashrate(chain);
  assert.equal(estimate.blocks, 2);
  assert.equal(estimate.rate, Number(chain.entries.get(second).work) / Number(chain.entries.get(second).timestamp - GENESIS_TIME));
  assert.equal(estimateNetworkHashrate(chain, 60), null);
  const beforeAppend = summarizeMining(chain, publicAddress);
  assert.equal(beforeAppend.timeline.at(-1).wallet.blocks, 1);
  await add(first, publicAddress, time + 61n); // A side branch at equal work.
  const tip = await add(second, publicAddress, time + 7n * 86400n);
  const totals = summarizeMining(chain, publicAddress);
  assert.equal(beforeAppend.timeline.at(-1).wallet.blocks, 1); // Cached snapshots are not mutated by append.
  const fresh = Object.assign(Object.create(Object.getPrototypeOf(chain)), chain);
  assert.deepEqual(totals, summarizeMining(fresh, publicAddress));
  // Exercise rollback/reorg fallback without changing fixture consensus or archive rows.
  chain.tip = first;
  assert.deepEqual(summarizeMining(chain, publicAddress), summarizeMining(Object.assign(Object.create(Object.getPrototypeOf(chain)), chain), publicAddress));
  chain.tip = tip;
  assert.deepEqual(summarizeMining(chain, publicAddress), totals);
  const timeline = totals.timeline;
  const reward = chain.entries.get(tip).state.coins.get(tip + ":reward")?.atoms ?? 0n;
  assert.ok(reward > 0n);
  const originDay = Number(GENESIS_TIME / 86400n);
  assert.deepEqual(timeline.map(point => point.day), [originDay, originDay + 4, originDay + 11]);
  assert.deepEqual(timeline.map(point => point.network.blocks), [0, 2, 3]);
  assert.deepEqual(timeline.map(point => point.wallet.blocks), [0, 1, 2]);
  assert.deepEqual(timeline.map(point => point.wallet.reward), [0n, 0n, reward]);
  const latest = timeline.at(-1);
  assert.deepEqual(totals.yearEnd, {
    year: 1, blocks: Number(YEAR / 60n) - 3, reward: schedule(CAP)[0].budget - latest.network.reward,
  });
  assert.deepEqual(summarizeMining(chain).timeline.map(point => point.network), timeline.map(point => point.network));
  const tipTime = Number(time + 7n * 86400n);
  const recent = summarizeMiningPeriod(chain, publicAddress, "1h", tipTime);
  assert.equal(recent.length, 25);
  assert.deepEqual(recent[0].network, {blocks: 0, reward: 0n});
  assert.equal(recent.at(-1).network.blocks, 1);
  assert.equal(recent.at(-1).wallet.blocks, 1);
  assert.equal(recent.at(-1).wallet.reward, reward);
  const seven = summarizeMiningPeriod(chain, publicAddress, "7d", tipTime);
  assert.equal(seven.at(-1).network.blocks, 2); // Excludes the block exactly on the boundary.
  assert.equal(seven.at(-1).wallet.blocks, 2); // Excludes the side branch.
  const month = summarizeMiningPeriod(chain, publicAddress, "30d", tipTime);
  assert.deepEqual(month.at(-1).network, latest.network);
  assert.deepEqual(month.at(-1).wallet, latest.wallet);
  assert.equal(summarizeMiningPeriod(chain, publicAddress, "1h", tipTime + 3601).at(-1).network.blocks, 0);
  return {genesis: chain.id, rows, reward, network: latest.network};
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
    let apiUnavailable = true, originUnavailable = false, announceBackup = false, failAfterFirst = false;
    let statusGate, secondPageGate;
    let lightUnavailable=false, lightConditional=0;
    const apiRequests = [];
    server = http.createServer(async (request, response) => {
      const url = new URL(request.url, "http://localhost");
      if(url.pathname==="/api/v2/monitor-telemetry"){
        apiRequests.push([request.method,request.url]);
        if(request.headers.authorization!=="Bearer "+"e".repeat(64)){
          response.writeHead(401).end();return;
        }
        const now=Math.floor(Date.now()/1000);
        const row=(worker,rate)=>({worker,address:publicAddress,timestamp:now,received_at:now,
          rate_10s:rate,rate_60s:rate,rate_15m:null,peak_hs:rate,total_hashes:1000});
        response.writeHead(200,{"Content-Type":"application/json","Cache-Control":"no-store"}).end(JSON.stringify({
          schema:1,source:"miner-reported",ledger_authority:false,ttl_seconds:900,workers:[row("iMac",650),row("MacBook",300)]
        }));return;
      }
      if (url.pathname === "/backup/api/v2/monitor-stats") {
        apiRequests.push([request.method,request.url]);
        const tag='"'+"a".repeat(64)+'"';
        if(lightUnavailable){response.writeHead(503).end();return;}
        if(request.headers["if-none-match"]===tag){lightConditional++;response.writeHead(304,{ETag:tag}).end();return;}
        response.writeHead(200,{"Content-Type":"application/json",ETag:tag}).end(JSON.stringify({
          schema:1,genesis:fixture.genesis,tip:"b".repeat(64),height:3,timestamp:1700000000,
          issued_atoms:"100000000",cumulative_work:"30",sample_blocks:3,sample_seconds:180,
          sample_work:"30",hashrate_hs:30/180,source:"node-reported",ledger_authority:false
        }));return;
      }
      const endpoint = /^(\/backup)?\/api\/v2\/(status|blocks)$/.exec(url.pathname);
      if (endpoint) {
        apiRequests.push([request.method, request.url]);
        const backup = !!endpoint[1];
        const statusRequest = endpoint[2] === "status";
        const after = Number(url.searchParams.get("after"));
        const headers = {"Content-Type": "application/json"};
        if (!backup && announceBackup) headers["X-MAXSAVE-Backup-Route"] = "/backup/api/v2/";
        if (statusRequest && statusGate) await statusGate.promise;
        if (!statusRequest && after === 1 && secondPageGate) await secondPageGate.promise;
        if (!backup && (apiUnavailable || failAfterFirst && !statusRequest && after > 0)) {
          response.writeHead(502, headers).end(); return;
        }
        const result = statusRequest
          ? {genesis: fixture.genesis, database_ok: true, emission_version: 4,
            [backup ? "journal_sequence" : "cached_blocks"]: fixture.rows.length}
          : {blocks: fixture.rows.filter(row => row.seq > after).slice(0, 1)};
        response.writeHead(200, headers).end(JSON.stringify(result));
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
      announceBackup = false;
      failAfterFirst = false;
      apiRequests.length = 0;
      const browser = await engine.launch({executablePath: process.env.MAXSAVE_CHROMIUM_PATH});
      try {
        const page = await browser.newPage({viewport: {width: 390, height: 844}});
        const errors = [];
        page.on("pageerror", error => errors.push(error.message));
        statusGate = Promise.withResolvers();
        await page.goto(url + "/monitor/");
        await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
        // Test persistent device metadata separately from the mining/ledger cache.
        const localClaims=await page.evaluate(async()=>{
          const {recordLocalBlock,localBlockClaim}=await import("/public-device-local.mjs");
          const address="a".repeat(64),first="b".repeat(64),second="c".repeat(64);
          try{await crypto.subtle.generateKey("Ed25519",false,["sign","verify"]);}
          catch(error){if(error.name==="NotSupportedError")return {unsupported:true};throw error;}
          if(!await recordLocalBlock(first,address)||!await recordLocalBlock(second,address))throw Error("local claim write failed");
          const a=await localBlockClaim(first),b=await localBlockClaim(second);
          const bytes=s=>Uint8Array.from(s.match(/../g),v=>parseInt(v,16));
          const key=await crypto.subtle.importKey("raw",bytes(a.report.identity),"Ed25519",false,["verify"]);
          const payload=new TextEncoder().encode("MAXSAVE/device-block-claim/v1\0"+JSON.stringify(a.report,Object.keys(a.report).sort()));
          // The domain separator is an actual NUL, not a printable escape.
          const valid=await crypto.subtle.verify("Ed25519",key,bytes(a.signature),payload);
          return {same:a.report.identity===b.report.identity,valid,repeat:await recordLocalBlock(first,address)};
        });
        if(localClaims.unsupported)console.log("Device metadata: Ed25519 unsupported on this browser");
        else assert.deepEqual(localClaims,{same:true,valid:true,repeat:true});
        const progress = page.getByRole("progressbar", {name: "Progres verifikasi arsip"});
        await page.locator("#address").fill(publicAddress);
        await page.getByRole("button", {name: "Pantau"}).click();
        await progress.waitFor();
        assert.equal(await progress.getAttribute("value"), null);
        assert.match(await page.locator("#network-status").textContent(), /Memperbarui data jaringan/);
        statusGate.resolve();
        await page.getByText("Relay sementara tidak tersedia (HTTP 502).", {exact: false}).waitFor();
        await progress.waitFor({state:"hidden"});
        await page.waitForFunction(() => !document.getElementById("refresh").disabled);
        assert.equal(await progress.count(), 0);
        assert.ok(await page.locator("#network-figure").isHidden());
        apiUnavailable = false;
        secondPageGate = Promise.withResolvers();
        await page.getByRole("button", {name: "Perbarui"}).click();
        await page.getByText("Memuat dan memverifikasi arsip · 1 dari 4 frame.").waitFor();
        assert.equal(await progress.getAttribute("value"), "1");
        assert.equal(await progress.getAttribute("max"), "4");
        secondPageGate.resolve();
        await page.locator("#network-status").filter({hasText:/^Data blockchain terverifikasi\.$/}).waitFor();
        assert.equal(await page.locator('a[href="?mode=light"]').count(),0);
        assert.equal(await page.locator("#network-title").textContent(),"Jaringan global");
        assert.ok(await page.locator("#telemetry-read-token").isHidden());
        await progress.waitFor({state:"hidden"});
        await page.waitForFunction(() => !document.getElementById("refresh").disabled);
        assert.equal(await progress.count(), 0);
        assert.equal(await page.locator(".chart-legend").count(), 2);
        assert.equal(await page.locator(".chart-legend .blocks-key").first().textContent(), "Blok kumulatif");
        assert.equal(await page.locator(".chart-legend .reward-key").first().textContent(), "Reward kumulatif (MSV)");
        assert.ok(await page.locator("#network-point").isHidden());
        assert.ok(await page.locator("#wallet-point").isHidden());
        await page.locator("#network-chart").click({position: {x: 150, y: 95}});
        assert.match(await page.locator("#network-point").textContent(), /^\d{1,2} \p{L}+ \d{4}\n2 blok · .* MSV$/u);
        await page.locator("#network-chart").press("End");
        const networkPoint = await page.locator("#network-point").textContent();
        assert.ok(networkPoint.includes("\n3 blok · " + formatMSV(fixture.network.reward)));
        assert.match(networkPoint, /Sisa tahun emisi 1 · target 525\.946 blok · kuota .* MSV$/);
        await page.locator("#network-chart").press("Escape");
        assert.ok(await page.locator("#network-point").isHidden());
        await page.locator("#wallet-chart").press("End");
        assert.ok((await page.locator("#wallet-point").textContent()).endsWith("\n2 blok · " + formatMSV(fixture.reward)));
        await page.locator("#wallet-chart").press("Escape");
        assert.equal(await page.locator("#global-blocks").textContent(), "3");
        const display = await page.evaluate(() => {
          const key = Object.keys(localStorage).find(key => key.startsWith("maxsave-monitor-display-v1:"));
          return key ? JSON.parse(localStorage.getItem(key)) : null;
        });
        assert.equal(display.fields["global-blocks"], "3");
        assert.ok(Number.isSafeInteger(display.at));
        assert.equal(Object.hasOwn(display.fields, "wallet-blocks"), false);

        assert.equal(await page.locator("#global-reward").textContent(), formatMSV(fixture.network.reward));
        assert.equal(await page.locator("#wallet-blocks").textContent(), "2");
        assert.equal(await page.locator("#wallet-reward").textContent(), formatMSV(fixture.reward));
        await page.getByRole("button", {name: "1H", exact: true}).click();
        assert.equal(await page.locator('[data-period="1h"]').getAttribute("aria-pressed"), "true");
        assert.ok(await page.locator("#global-period").isVisible());
        assert.ok(await page.locator("#wallet-period").isVisible());
        assert.equal(await page.locator("#global-blocks").textContent(), "3");
        await page.getByRole("button", {name: "ALL", exact: true}).click();
        assert.ok(await page.locator("#global-period").isHidden());
        assert.ok(await page.locator("#wallet-period").isHidden());
        await page.locator("#worker-panel table").waitFor({state:"visible"});
        const unknown=page.locator("#worker-panel tbody tr").filter({hasText:"Unknown"});
        assert.equal(await unknown.locator("td").nth(1).textContent(),"2");
        assert.match(await unknown.locator("td").nth(2).textContent(),/pending/);
        if(!localClaims.unsupported){
          await page.evaluate(async({id,address})=>{
            const {recordLocalBlock}=await import("/public-device-local.mjs");
            if(!await recordLocalBlock(id,address))throw Error("Unable to record fixture block");
          },{id:fixture.rows[1].id,address:publicAddress});
          await page.getByRole("button",{name:"Perbarui"}).click();
          await page.locator("#worker-panel tbody tr").filter({hasText:/Perangkat [a-f0-9]{12}/}).waitFor();
          assert.equal(await unknown.locator("td").nth(1).textContent(),"1");
          assert.equal(await page.locator("#worker-panel tbody tr").filter({hasText:/Perangkat [a-f0-9]{12}/}).locator("td").nth(2).textContent(),formatMSV(fixture.reward));
        }
        assert.equal(await page.evaluate(() => localStorage.getItem("maxsave-monitor-public-wallet")), publicAddress);
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));
        assert.ok(apiRequests.some(([, route]) => route === "/api/v2/blocks?after=0"));
        assert.ok(apiRequests.every(([method, route]) => method === "GET" && !route.includes(publicAddress)));
        await page.waitForFunction(() => !document.getElementById("refresh").disabled);
        apiUnavailable = true;
        await page.getByRole("button", {name: "Perbarui"}).click();
        await page.getByText("Relay sementara tidak tersedia (HTTP 502). Menampilkan snapshot terverifikasi.").waitFor();
        assert.ok(await page.locator("#network-chart").isVisible());
        await page.waitForFunction(() => !document.getElementById("refresh").disabled);
        announceBackup = true;
        const backupStart = apiRequests.length;
        await page.getByRole("button", {name: "Perbarui"}).click();
        await page.locator("#network-status").filter({hasText:/^Data blockchain terverifikasi\.$/}).waitFor();
        await page.waitForFunction(() => !document.getElementById("refresh").disabled);
        assert.deepEqual(apiRequests.slice(backupStart, backupStart + 3), [
          ["GET", "/api/v2/status"], ["GET", "/backup/api/v2/status"], ["GET", "/backup/api/v2/blocks?after=0"],
        ]);
        await page.locator("#network-chart").press("End");
        assert.equal(await page.locator("#network-point").textContent(), networkPoint);
        await page.evaluate(async () => {
          // Only the alternate checkpoint is available during offline reopen.
          const {genesis} = await import("/header-chain.mjs");
          const {openCache} = await import("/block-cache.mjs");
          const storage = await openCache(await genesis() + "-monitor");
          try { await storage.clear(); } finally { storage.close(); }
        });
        originUnavailable = true;
        await page.goto(url + "/monitor");
        await page.locator("#network-chart").waitFor({state: "visible"});
        assert.equal(page.url(), url + "/monitor/");
        assert.equal(await page.locator("#address").inputValue(), publicAddress);
        await page.getByRole("button", {name: "Ganti / hapus wallet"}).click();
        assert.equal(await page.locator("#address").inputValue(), "");
        assert.equal(await page.evaluate(() => localStorage.getItem("maxsave-monitor-public-wallet")), null);
        assert.ok(await page.locator("#wallet-totals").isHidden());
        assert.ok(await page.locator("#network-chart").isVisible());
        await page.locator("#network-chart").press("End");
        assert.equal(await page.locator("#network-point").textContent(), networkPoint);
        await page.locator("#address").fill("invalid");
        await page.getByRole("button", {name: "Pantau"}).click();
        await page.getByText("Masukkan alamat publik MAXSAVE yang valid.").waitFor();
        assert.deepEqual(errors, []);
        await page.close();

        apiUnavailable = false;
        originUnavailable = false;
        failAfterFirst = true;
        const partial = await browser.newPage();
        const partialStart = apiRequests.length;
        await partial.goto(url + "/monitor/");
        await partial.locator("#network-status").filter({hasText:/^Data blockchain terverifikasi\.$/}).waitFor();
        await partial.waitForFunction(() => !document.getElementById("refresh").disabled);
        assert.deepEqual(apiRequests.slice(partialStart, partialStart + 5), [
          ["GET", "/api/v2/status"], ["GET", "/api/v2/blocks?after=0"], ["GET", "/api/v2/blocks?after=1"],
          ["GET", "/backup/api/v2/status"], ["GET", "/backup/api/v2/blocks?after=0"],
        ]);
        assert.ok(apiRequests.every(([method, route]) => method === "GET" && !route.includes(publicAddress)));
        await partial.close();
        lightUnavailable=false;lightConditional=0;
        const light=await browser.newPage();
        const lightStart=apiRequests.length;
        let workers=0;
        light.on("worker",()=>workers++);
        await light.goto(url+"/monitor/?mode=light");
        await light.getByText("Statistik dilaporkan node", {exact:false}).waitFor();
        assert.equal(await light.locator("#global-blocks").textContent(),"3");
        assert.ok(await light.locator("#wallet-form").isHidden());
        assert.ok(await light.locator("#network-figure").isHidden());
        await light.getByRole("button",{name:"Perbarui"}).click();
        await light.waitForFunction(()=>!document.getElementById("refresh").disabled);
        assert.equal(lightConditional,1);
        lightUnavailable=true;
        await light.getByRole("button",{name:"Perbarui"}).click();
        await light.getByText("Menampilkan cache terakhir.",{exact:false}).waitFor();
        assert.equal(await light.locator("#global-blocks").textContent(),"3");
        assert.equal(workers,0);
        assert.ok(apiRequests.slice(lightStart).every(([method,route])=>method==="GET"&&route==="/backup/api/v2/monitor-stats"));
        const telemetryStart=apiRequests.length;
        assert.ok(await light.locator("#telemetry-read-token").isHidden());
        await light.locator("#private-worker-settings summary").click();
        await light.locator("#telemetry-read-token").fill("f".repeat(64));
        await light.locator("#telemetry-connect").click();
        await light.getByText("Telemetry tidak tersedia.",{exact:false}).waitFor();
        assert.ok(await light.locator("#telemetry-results").isHidden());
        await light.locator("#telemetry-read-token").fill("e".repeat(64));
        await light.locator("#telemetry-connect").click();
        await light.locator("#telemetry-results").waitFor({state:"visible"});
        assert.equal(await light.locator("#telemetry-count").textContent(),"2");
        assert.equal(await light.locator("#telemetry-rate").textContent(),"950 H/s (2/2)");
        assert.equal(await light.locator("#telemetry-workers li").count(),2);
        const shares=await light.locator("#telemetry-workers progress").evaluateAll(elements=>elements.map(e=>({value:e.value,max:e.max})));
        assert.deepEqual(shares.sort((a,b)=>a.value-b.value),[{value:300,max:950},{value:650,max:950}]);
        assert.equal(await light.locator("#telemetry-workers .worker-share-label").count(),2);
        assert.equal(await light.locator("#telemetry-read-token").inputValue(),"");
        assert.equal(await light.evaluate(()=>JSON.stringify({...localStorage,...sessionStorage}).includes("e".repeat(64))),false);
        assert.equal(workers,0);
        assert.deepEqual(apiRequests.slice(telemetryStart),[
          ["GET","/api/v2/monitor-telemetry"],["GET","/api/v2/monitor-telemetry"]
        ]);
        await light.locator("#telemetry-disconnect").click();
        assert.ok(await light.locator("#telemetry-results").isHidden());
        await light.close();
        console.log(engine.name(), "PASS: relay failover during status and archive replay, cached backup, daily charts and privacy");
      } finally {
        statusGate?.resolve();
        secondPageGate?.resolve();
        await browser.close();
      }
    }
  } finally {
    server?.close();
    fs.rmSync(root, {recursive: true, force: true});
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
