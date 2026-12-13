import {HeaderChain} from "../header-chain.mjs";
import {nextLedger} from "../ledger.mjs";
import {onlineWalletPolicy} from "../online-wallet-policy.mjs";
import {requestGateway,readGatewayJSON} from "../gateways.mjs";
import {openCache} from "../block-cache.mjs";
import {chainstateCache} from "../chainstate-cache.mjs";
import {PROOF_REVISION} from "../proof-revision.mjs";
import {createProofWorker} from "../proof-worker-client.mjs";
import {acceptArchiveRow, summarizeMining, summarizeMiningPeriod, estimateNetworkHashrate} from "./mining-stats.mjs";
import {createTimelineChart, formatMSV} from "./timeline-chart.mjs";
import {localWalletClaims} from "../public-device-local.mjs";
import {summarizeDeviceClaims,groupDeviceHistory,renderDeviceHistory} from "../public-monitor-model.mjs";

const primary = "/api/v2/";
const backup = "/backup/api/v2/";
const lastRelayKey = "maxsave-monitor-last-relay";
const el = id => document.getElementById(id);
const number = new Intl.NumberFormat("id-ID");
const networkStatus = el("network-status");
const progress = el("network-progress");
const networkChart = createTimelineChart(el("network-figure"), "network");
const walletChart = createTimelineChart(el("wallet-figure"), "wallet");

const archives = new Map();
let snapshot, address, refresh, ready;
const refreshInterval = 300000;
let summaryCache;
let lastRefresh = -Infinity;
let renderedTip, renderedAddress, renderedPeriod;
let period = "all";
const walletKey = "maxsave-monitor-public-wallet";
const displayKey = "maxsave-monitor-display-v1:" + PROOF_REVISION;
const displayFields = ["global-blocks", "global-reward", "global-hashrate", "hashrate-sample", "snapshot-tip"];
// Display-only cache: never used for chain, wallet, or proof validation.
function restoreDisplay() {
  try {
    const raw = localStorage.getItem(displayKey);
    if (!raw || raw.length > 8192) return;
    const saved = JSON.parse(raw);
    if (!Number.isSafeInteger(saved?.at) || saved.at < 0 || saved.at > Date.now() ||
        displayFields.some(key => typeof saved.fields?.[key] !== "string" || saved.fields[key].length > 512)) return;
    for (const key of displayFields) el(key).textContent = saved.fields[key];
    el("snapshot-tip").textContent = "Cache tampilan (belum diverifikasi ulang) · " +
      dateTime.format(saved.at) + " WIB. " + saved.fields["snapshot-tip"];
    networkStatus.textContent = "Memperbarui statistik…";
  } catch { /* Storage is optional; cache is never authoritative. */ }
}
function saveDisplay() {
  try {
    const fields = Object.fromEntries(displayFields.map(key => [key, el(key).textContent]));
    localStorage.setItem(displayKey, JSON.stringify({at: Date.now(), fields}));
  } catch { /* Storage is optional. */ }
}

const dateTime = new Intl.DateTimeFormat("id-ID", {dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Jakarta"});

async function read(archive, path, signal, announceBackup) {
  const deadline = new AbortController();
  const abort = () => deadline.abort();
  const timer = setTimeout(abort, 15000);
  if (signal.aborted) abort();
  signal.addEventListener("abort", abort, {once: true});
  try {
    return await requestGateway(archive.gateway, path, {
      genesis: archive.chain.id, signal: deadline.signal, verified: archive.statusVerified,
      markVerified() { archive.statusVerified = true; }, announceBackup,
    });
  } finally {
    clearTimeout(timer);
    signal.removeEventListener("abort", abort);
  }
}

function proofSession(signal) {
  let handle, id = 0;
  return {
    async hash(key, raw) {
      if (!handle) handle = await createProofWorker(false);
      if (signal.aborted) throw new Error("Verifikasi dijeda.");
      const sequence = ++id;
      return new Promise((resolve, reject) => {
        const fail = () => finish(reject, new Error("Verifikasi RandomX terhenti."));
        const timer = setTimeout(fail, 120000);
        function finish(callback, value) {
          clearTimeout(timer);
          signal.removeEventListener("abort", fail);
          callback(value);
        }
        signal.addEventListener("abort", fail, {once: true});
        handle.worker.onmessage = ({data}) => {
          if (data?.id !== sequence || !(data.digest instanceof Uint8Array)) fail();
          else finish(resolve, data.digest);
        };
        handle.worker.onerror = fail;
        handle.worker.onmessageerror = fail;
        try { handle.post({id: sequence, key, raw}); }
        catch { fail(); }
      });
    },
    close() { handle?.close(); },
  };
}

// Only an explicitly selected localhost trial may read an exported device bundle.
const localDeviceTrial=location.hostname==="127.0.0.1"&&new URLSearchParams(location.search).get("trial")==="local";
async function trialClaims(wallet){
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),5000);
  try{
    const response=await fetch("/trial-device-claims.json",{cache:"no-store",credentials:"omit",redirect:"error",signal:controller.signal});
    if(!response.ok)throw Error("Trial claims unavailable");
    const bundle=await readGatewayJSON(response,2000000);
    if(bundle?.schema!==1||bundle.genesis!=="c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389"||
      !Array.isArray(bundle.claims)||bundle.claims.length>2048)throw Error("Invalid trial bundle");
    if(bundle.address!==wallet)return [];
    return bundle.claims;
  }finally{clearTimeout(timer);}
}

let deviceRenderGeneration=0;
async function refreshDeviceHistory(archive,wallet){
  const generation=++deviceRenderGeneration;
  const panel=el("worker-panel");
  // Clear stale wallet rows immediately on change; never show a prior wallet's results.
  if(panel.dataset.wallet!==wallet){
    panel.dataset.wallet=wallet||"";
    const title=document.createElement("h2");title.id="workers-title";title.textContent="Riwayat perangkat";
    const waiting=document.createElement("p");waiting.className="details";waiting.textContent="Memuat riwayat perangkat…";
    panel.replaceChildren(title,waiting);
  }
  if(!wallet||!hasSnapshot(archive)||!/^[a-f0-9]{64}$/.test(wallet)){
    panel.hidden=true;return;
  }
  panel.hidden=false;
  const tip=archive.chain.tip;
  let claims=[],truncated=false,storageUnavailable=false;
  try{({claims,truncated}=await localWalletClaims(wallet));}
  catch{storageUnavailable=true;}
  if(localDeviceTrial){
    try{
      const imported=await trialClaims(wallet);
      const merged=new Map();
      for(const envelope of [...claims,...imported]){
        const report=envelope?.report;
        if(!report||typeof report.block_id!=="string"||typeof report.identity!=="string"||typeof envelope.signature!=="string")continue;
        // Preserve distinct signatures until verification; never let a corrupt
        // duplicate replace a valid signed claim.
        merged.set(report.block_id+":"+report.identity+":"+envelope.signature,envelope);
      }
      truncated||=merged.size>2048;
      claims=[...merged.values()].slice(0,2048);
    }catch{storageUnavailable=true;}
  }
  try{
    const rows=await summarizeDeviceClaims(archive.chain,wallet,claims);
    if(generation!==deviceRenderGeneration||snapshot!==archive||archive.chain.tip!==tip||address!==wallet)return;
    renderDeviceHistory(panel,groupDeviceHistory(rows),{truncated,storageUnavailable,formatReward:formatMSV});
  }catch{
    if(generation!==deviceRenderGeneration)return;
    panel.hidden=true;
  }
}

function render() {
  const available = hasSnapshot(snapshot);
  el("wallet-figure").hidden = !address || !available;
  el("wallet-totals").hidden = !address || !available;
  el("wallet-period").hidden = !address || !available || period === "all";
  void refreshDeviceHistory(snapshot,address);
  el("global-period").hidden = !available || period === "all";
  if (!available) return;
  if (renderedTip === snapshot.chain.tip && renderedAddress === address && renderedPeriod === period && period === 'all') return;
  renderedTip = snapshot.chain.tip;
  renderedAddress = address;
  renderedPeriod = period;
  if (!summaryCache || summaryCache.tip !== snapshot.chain.tip || summaryCache.address !== address) {
    summaryCache = {tip: snapshot.chain.tip, address, ...summarizeMining(snapshot.chain, address)};
  }
  const {timeline, yearEnd} = summaryCache;
  const totals = timeline.at(-1);
  el("global-blocks").textContent = number.format(totals.network.blocks);
  el("global-reward").textContent = formatMSV(totals.network.reward);
  const estimate = estimateNetworkHashrate(snapshot.chain);
  el("global-hashrate").textContent = estimate ? number.format(Math.round(estimate.rate)) + " H/s" : "—";
  el("hashrate-sample").textContent = estimate ? number.format(estimate.blocks) + " blok · " + number.format(Math.round(estimate.seconds / 60)) + " menit hingga tip terverifikasi. Estimasi PoW, bukan telemetry miner." : "Sampel blok belum cukup untuk estimasi.";
  const tip = snapshot.chain.entries.get(snapshot.chain.tip);
  el("snapshot-tip").textContent = "Blok terakhir terverifikasi: " + number.format(tip.height) + " · " +
    dateTime.format(Number(tip.timestamp) * 1000) + " WIB. Cakupan mengikuti arsip relay terverifikasi.";
  saveDisplay();
  if (address) {
    el("wallet-blocks").textContent = number.format(totals.wallet.blocks);
    el("wallet-reward").textContent = formatMSV(totals.wallet.reward);
  }
  const isPeriod = period !== "all";
  const points = isPeriod ? summarizeMiningPeriod(snapshot.chain, address, period, Math.floor(Date.now() / 1000)) : timeline;
  if (isPeriod) {
    const latest = points.at(-1);
    el("period-blocks").textContent = number.format(latest.network.blocks);
    el("period-reward").textContent = formatMSV(latest.network.reward);
    if (address) {
      el("wallet-period-blocks").textContent = number.format(latest.wallet.blocks);
      el("wallet-period-reward").textContent = formatMSV(latest.wallet.reward);
    }
  }
  el("network-figure").hidden = false;
  networkChart(points, isPeriod ? null : yearEnd, isPeriod);
  if (address) walletChart(points, null, isPeriod);
}

function hasSnapshot(archive) {
  return archive && (archive.cursor > 0 || archive.size === 0);
}

async function localCheckpoint(databaseId, chain, gateway) {
  const storage = await openCache(databaseId).catch(() => null);
  if (!storage) return null;
  try {
    const secret = await storage.proofSecret();
    return {storage, cache: chainstateCache(storage, secret, chain.id, PROOF_REVISION, gateway)};
  } catch {
    storage.close();
    return null;
  }
}

async function archiveFor(gateway) {
  if (archives.has(gateway)) return archives.get(gateway);
  const chain = await HeaderChain.create(
    () => { throw new Error("Verifikasi belum dimulai."); },
    (view, parent, payload, id) => nextLedger(view, parent, payload, id, onlineWalletPolicy),
  );
  // A cursor belongs to one relay journal, even when both share a genesis.
  const monitor = await localCheckpoint(chain.id + (gateway === primary ? "-monitor" : "-monitor-backup"), chain, gateway);
  const checkpoint = monitor?.cache;
  const savedCursor = await checkpoint?.restore(chain).catch(() => null) ?? 0;
  let cursor = savedCursor;
  if (!cursor && gateway === primary) {
    const miner = await localCheckpoint(chain.id, chain, gateway);
    try { cursor = await miner?.cache.restore(chain).catch(() => null) ?? 0; }
    finally { miner?.storage.close(); }
  }
  const archive = {gateway, chain, checkpoint, cursor, savedCursor, size: undefined, statusVerified: false};
  archives.set(gateway, archive);
  return archive;
}

async function initialize() {
  snapshot = await archiveFor(primary);
  let preferred;
  try { preferred = localStorage.getItem(lastRelayKey); } catch { /* Local storage is optional. */ }
  if (preferred === backup) {
    const cached = await archiveFor(backup);
    if (hasSnapshot(cached)) snapshot = cached;
  }
  render();
  networkStatus.textContent = hasSnapshot(snapshot) ? "Statistik terakhir dari blockchain terverifikasi." :
    "Menyiapkan statistik blockchain…"
}

async function save(archive) {
  const {checkpoint, chain, cursor, savedCursor} = archive;
  if (!checkpoint || cursor <= savedCursor) return;
  try { if (await checkpoint.save(chain, cursor)) archive.savedCursor = cursor; }
  catch { /* A storage failure cannot replace verified in-memory state. */ }
}

function showVerificationProgress(archive) {
  networkStatus.textContent = "Memuat dan memverifikasi arsip · " + number.format(archive.cursor) +
    " dari " + number.format(archive.size) + " frame.";
}

function syncError(error, signal) {
  if (signal.aborted) return "Pembaruan dijeda. Pilih Perbarui untuk melanjutkan.";
  let reason = "Arsip jaringan belum dapat diverifikasi.";
  if (!navigator.onLine) reason = "Perangkat sedang offline.";
  else if (error.status) reason = "Relay sementara tidak tersedia (HTTP " + error.status + ").";
  else if (error.name === "AbortError") reason = "Waktu tunggu relay habis.";
  return reason + (hasSnapshot(snapshot) ? " Menampilkan snapshot terverifikasi." : " Pilih Perbarui untuk mencoba lagi.");
}

function relayUnavailable(error) {
  return error instanceof TypeError || error instanceof SyntaxError || error.name === "AbortError";
}

async function refreshArchive(archive, proof, signal, announceBackup) {
  archive.statusVerified = false;
  archive.chain.hash = proof.hash;
  networkStatus.textContent = archive.gateway === primary ? "Memperbarui data jaringan…" :
    "Memperbarui data melalui jaringan cadangan…";
  progress.removeAttribute("value");
  progress.hidden = false;
  const status = await read(archive, "status", signal, announceBackup);
  const limit = archive.gateway === primary ? status.cached_blocks : status.journal_sequence;
  if (!Number.isSafeInteger(limit) || limit < archive.cursor || limit > 10000) {
    throw new Error("Arsip relay di luar batas yang dapat diverifikasi.");
  }
  archive.size = limit;
  if (archive.cursor < limit) {
    progress.max = limit;
    progress.value = archive.cursor;
    showVerificationProgress(archive);
  }
  while (archive.cursor < limit) {
    const result = await read(archive, "blocks?after=" + archive.cursor, signal, announceBackup);
    if (!Array.isArray(result.blocks) || !result.blocks.length || result.blocks.length > 8) {
      throw new Error("Halaman arsip belum lengkap.");
    }
    for (const row of result.blocks.slice(0, limit - archive.cursor)) {
      if (signal.aborted) throw new Error("Verifikasi dijeda.");
      await acceptArchiveRow(archive.chain, row, archive.cursor, BigInt(Math.floor(Date.now() / 1000)));
      archive.cursor = row.seq;
      progress.value = archive.cursor;
    }
    showVerificationProgress(archive);
    if (archive.cursor - archive.savedCursor >= 64) await save(archive);
  }
}

async function sync(force = false) {
  if (refresh || document.hidden || (!force && performance.now() - lastRefresh < refreshInterval)) return;
  lastRefresh = performance.now();
  const controller = new AbortController();
  refresh = controller;
  const proof = proofSession(controller.signal);
  el("refresh").disabled = true;
  try {
    await ready;
    if (!snapshot) return;
    const sources = [primary];
    const announceBackup = () => { if (sources.length === 1) sources.push(backup); };
    for (const gateway of sources) {
      const archive = await archiveFor(gateway);
      try {
        await refreshArchive(archive, proof, controller.signal, announceBackup);
        snapshot = archive;
        try { localStorage.setItem(lastRelayKey, gateway); } catch { /* Local storage is optional. */ }
        networkStatus.textContent = gateway === primary ? "Data blockchain terverifikasi." :
          "Data blockchain terverifikasi.";
        break;
      } catch (error) {
        if (!hasSnapshot(snapshot) && hasSnapshot(archive)) snapshot = archive;
        if (gateway !== primary || sources.length === 1 || controller.signal.aborted || !relayUnavailable(error)) throw error;
      } finally { await save(archive); }
    }
  } catch (error) {
    networkStatus.textContent = syncError(error, controller.signal);
  } finally {
    progress.hidden = true;
    proof.close();
    render();
    lastRefresh = performance.now();
    refresh = null;
    el("refresh").disabled = false;
  }
}

// Explicit lightweight mode never opens chainstate or creates a proof worker.
function startLightweight() {
  const cacheKey = "maxsave-monitor-light-v1";
  const expectedGenesis = "c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389";
  const integer = value => Number.isSafeInteger(value) && value >= 0;
  const decimal = value => typeof value === "string" && /^[0-9]{1,40}$/.test(value);
  function valid(v) {
    return v?.schema === 1 && v.genesis === expectedGenesis &&
      v.source === "node-reported" && v.ledger_authority === false &&
      typeof v.tip === "string" && /^[a-f0-9]{64}$/.test(v.tip) &&
      integer(v.height) && integer(v.timestamp) && v.timestamp <= 8640000000000 &&
      decimal(v.issued_atoms) && BigInt(v.issued_atoms) <= 9900000000000000n &&
      decimal(v.cumulative_work) && decimal(v.sample_work) &&
      integer(v.sample_blocks) && v.sample_blocks <= Math.min(256,v.height) &&
      integer(v.sample_seconds) &&
      (v.sample_blocks >= 2 && v.sample_seconds > 0
        ? typeof v.hashrate_hs === "number" && Number.isFinite(v.hashrate_hs) && v.hashrate_hs >= 0
        : v.hashrate_hs === null);
  }
  const validTag = tag => typeof tag === "string" && /^"[a-f0-9]{64}"$/.test(tag);
  let data, etag, controller, last = -Infinity, checkedAt;
  function show(v, cached) {
    el("global-blocks").textContent = number.format(v.height);
    el("global-reward").textContent = formatMSV(BigInt(v.issued_atoms));
    el("global-hashrate").textContent = v.hashrate_hs === null ? "—" : number.format(Math.round(v.hashrate_hs)) + " H/s";
    el("hashrate-sample").textContent = number.format(v.sample_blocks) + " blok · " +
      number.format(Math.round(v.sample_seconds / 60)) + " menit. Estimasi PoW, bukan telemetry.";
    el("snapshot-tip").textContent = (cached ? "Cache · " : "") + "Tip dilaporkan node: " +
      number.format(v.height) + " · " + dateTime.format(v.timestamp * 1000) +
      " WIB. Bukan verifikasi independen.";
  }
  document.querySelector(".periods").hidden = true;
  el("wallet-title").closest("section").hidden = true;
  el("light-note").hidden = false;
  try {
    const raw = localStorage.getItem(cacheKey);
    if (raw && raw.length <= 8192) {
      const saved = JSON.parse(raw);
      if (valid(saved.data) && integer(saved.at) && saved.at <= Date.now()) {
        data = saved.data; etag = validTag(saved.etag) ? saved.etag : undefined;
        checkedAt = saved.at; show(data,true);
      }
    }
  } catch {}
  async function poll(force = false) {
    if (controller || document.hidden || (!force && performance.now()-last < refreshInterval)) return;
    if (!navigator.onLine) {
      networkStatus.textContent = "Offline. " + (data ? "Cache statistik terakhir, belum diperbarui." : "Statistik belum tersedia.");
      return;
    }
    controller = new AbortController();
    const timer = setTimeout(()=>controller.abort(),15000);
    el("refresh").disabled = true;
    try {
      const headers = etag && data ? {"If-None-Match":etag} : {};
      const response = await fetch(backup+"monitor-stats",{headers,cache:"no-store",credentials:"omit",redirect:"error",signal:controller.signal});
      if (response.status === 304) {
        if (!data || !etag || response.headers.get("ETag") !== etag) throw Error("Invalid conditional response");
      } else {
        if (!response.ok) throw Error("HTTP "+response.status);
        const raw = await response.text();
        if (raw.length > 8192) throw Error("Oversized statistics");
        const value = JSON.parse(raw);
        if (!valid(value)) throw Error("Invalid statistics");
        data = value;
        const tag = response.headers.get("ETag");
        etag = validTag(tag) ? tag : undefined;
      }
      checkedAt = Date.now();
      show(data,false);
      networkStatus.textContent = "Statistik dilaporkan node · diperiksa " + dateTime.format(checkedAt) + " WIB.";
      try { localStorage.setItem(cacheKey,JSON.stringify({data,etag,at:checkedAt})); } catch {}
    } catch {
      if (data) show(data,true);
      networkStatus.textContent = "Statistik node belum tersedia. " + (data ? "Menampilkan cache terakhir." : "Pilih Perbarui untuk mencoba lagi.");
    } finally {
      clearTimeout(timer); controller = null; last = performance.now(); el("refresh").disabled = false;
    }
  }
  el("refresh").addEventListener("click",()=>void poll(true));
  setInterval(()=>void poll(),refreshInterval);
  window.addEventListener("online",()=>void poll());
  document.addEventListener("visibilitychange",()=>{
    if(document.hidden) controller?.abort(); else void poll();
  });
  void poll();
}
if (new URLSearchParams(location.search).get("mode") === "light") {
  startLightweight();
} else {
restoreDisplay();
ready = initialize().catch(() => {
  networkStatus.textContent = "Verifier belum siap. Gunakan browser dengan Web Crypto.";
});
el("refresh").addEventListener("click", () => void sync(true));
function parseAddress(value) {
  const trimmed = value.trim();
  return /^[a-fA-F0-9]{64}$/.test(trimmed) ? trimmed.toLowerCase() :
    (onlineWalletPolicy?.validOwner(trimmed) ? trimmed : null);
}
function rememberAddress() {
  try {
    if (address && el("remember-wallet").checked) localStorage.setItem(walletKey, address);
    else localStorage.removeItem(walletKey);
  } catch { /* Optional local storage. */ }
}
try {
  const saved = localStorage.getItem(walletKey);
  if (saved && (address = parseAddress(saved))) el("address").value = address;
} catch { /* Optional local storage. */ }
el("wallet-form").addEventListener("submit", event => {
  event.preventDefault();
  const input = el("address");
  address = parseAddress(input.value);
  input.setAttribute("aria-invalid", String(!address));
  el("wallet-status").hidden = !!address;
  el("wallet-status").textContent = address ? "" : "Masukkan alamat publik MAXSAVE yang valid.";
  rememberAddress();
  render();
  if (address) void sync();
});
el("remember-wallet").addEventListener("change", rememberAddress);
el("forget-wallet").addEventListener("click", () => {
  address = null;
  el("address").value = "";
  el("address").removeAttribute("aria-invalid");
  el("wallet-status").hidden = true;
  rememberAddress();
  render();
  el("address").focus();
});
for (const button of document.querySelectorAll("[data-period]")) {
  button.addEventListener("click", () => {
    period = button.dataset.period;
    for (const candidate of document.querySelectorAll("[data-period]")) {
      candidate.setAttribute("aria-pressed", String(candidate === button));
    }
    render();
  });
}
// One foreground refresh at startup, then every five minutes. Keep the verified cache
// during outages; never replace it with sample data or a fake zero.
void ready.then(sync);
setInterval(() => { if (!document.hidden && navigator.onLine) void sync(); }, refreshInterval);
window.addEventListener("online", () => { void sync(); });
document.addEventListener("visibilitychange", () => {
  if (document.hidden) refresh?.abort();
  else if (navigator.onLine) void sync();
});
}
if (navigator.serviceWorker) navigator.serviceWorker.register("../offline-sw.js").catch(() => {});


// Private telemetry is independent of both verified and lightweight statistics.
function startPrivateTelemetry() {
  let token="", imacToken="", pending=null, last=-Infinity;
  const status=el("telemetry-status"), results=el("telemetry-results"), list=el("telemetry-workers");
  const safeCount=v=>Number.isSafeInteger(v)&&v>=0;
  const safeRate=v=>v===null||(typeof v==="number"&&Number.isFinite(v)&&v>=0&&v<=1e12);
  const formatRate=v=>v===null?"—":number.format(Math.round(v))+" H/s";
  function clear() {
    results.hidden=true;list.replaceChildren();
    el("telemetry-count").textContent=el("telemetry-rate").textContent="—";
  }
  async function poll(force=false) {
    if((!token&&!imacToken)||pending||document.hidden||!navigator.onLine||(!force&&performance.now()-last<refreshInterval))return;
    const controller=new AbortController();pending=controller;
    try {
      const sources=[];
      if(token)sources.push(["Cloudflare",primary+"monitor-telemetry",token]);
      if(imacToken)sources.push(["iMac","https://imac.tail676c17.ts.net:8443/api/v2/monitor-telemetry",imacToken]);
      const settled=await Promise.allSettled(sources.map(async ([name,url,credential])=>{
        const individual=new AbortController();
        const cancel=()=>individual.abort();
        controller.signal.addEventListener("abort",cancel,{once:true});
        const deadline=setTimeout(cancel,10000);
        try {
        const response=await fetch(url,{headers:{Authorization:"Bearer "+credential},
          cache:"no-store",credentials:"omit",redirect:"error",signal:individual.signal});
      if(!response.ok)throw Error("HTTP "+response.status);
      const raw=await response.text();
      if(raw.length>32768)throw Error("Response too large");
      const data=JSON.parse(raw);
      if(data?.schema!==1||data.source!=="miner-reported"||data.ledger_authority!==false||
        data.ttl_seconds!==900||!Array.isArray(data.workers)||data.workers.length>32)throw Error("Invalid telemetry");
      const now=Math.floor(Date.now()/1000);
      if(!data.workers.every(w=>w&&typeof w.worker==="string"&&/^[a-zA-Z0-9_-]{1,32}$/.test(w.worker)&&
        typeof w.address==="string"&&/^[a-f0-9]{64}$/.test(w.address)&&safeCount(w.total_hashes)&&
        safeCount(w.timestamp)&&safeCount(w.received_at)&&[w.rate_10s,w.rate_60s,w.rate_15m,w.peak_hs].every(safeRate)))throw Error("Invalid worker");

        return data.workers.filter(w=>now-w.received_at<900&&w.received_at<=now+300);
        }finally{clearTimeout(deadline);controller.signal.removeEventListener("abort",cancel);}
      }));
      if(controller.signal.aborted||pending!==controller)return;
      if(!settled.some(v=>v.status==="fulfilled"))throw Error("No relay");
      const merged=new Map();
      for(const result of settled){
        if(result.status!=="fulfilled")continue;
        for(const w of result.value){
          const key=w.address+":"+w.worker, previous=merged.get(key);
          if(!previous||w.timestamp>previous.timestamp||
             w.timestamp===previous.timestamp&&w.received_at>previous.received_at)merged.set(key,w);
        }
      }
      const rows=[...merged.values()];
      const rated=rows.filter(w=>w.rate_60s!==null);
      el("telemetry-count").textContent=number.format(rows.length);
      el("telemetry-rate").textContent=rated.length?formatRate(rated.reduce((sum,w)=>sum+w.rate_60s,0))+" ("+rated.length+"/"+rows.length+")":"—";
      const totalRate=rated.reduce((sum,w)=>sum+w.rate_60s,0);
      list.replaceChildren();
      for(const w of rows){
        const item=document.createElement("li");
        item.textContent=w.worker+" · "+w.address.slice(0,8)+"… · 10s "+formatRate(w.rate_10s)+
          " · 60s "+formatRate(w.rate_60s)+" · 15m "+formatRate(w.rate_15m)+" · "+number.format(w.total_hashes)+
          " hashes · laporan "+dateTime.format(w.received_at*1000)+" WIB";
        if(w.rate_60s!==null&&totalRate>0){
          const share=document.createElement("progress");
          share.className="worker-rate-share";
          share.max=totalRate;
          share.value=w.rate_60s;
          share.setAttribute("aria-label",w.worker+" · proporsi hashrate 60 detik dari worker yang melapor");
          const label=document.createElement("span");
          label.className="worker-share-label details";
          label.textContent=new Intl.NumberFormat("id-ID",{style:"percent",maximumFractionDigits:1}).format(w.rate_60s/totalRate)+" dari total hashrate 60s yang dilaporkan";
          item.append(share,label);
        }
        list.append(item);
      }
      results.hidden=false;
      status.textContent="Telemetry dilaporkan miner · "+sources.map(([name],i)=>name+": "+(settled[i].status==="fulfilled"?"Online":"Tidak tersedia")).join(" · ")+" · "+dateTime.format(Date.now())+" WIB.";
    }catch{
      if((token||imacToken)&&pending===controller){clear();status.textContent="Telemetry tidak tersedia. Periksa token atau koneksi.";}
    }finally{
      if(pending===controller){pending=null;last=performance.now();}
    }
  }
  el("telemetry-connect").addEventListener("click",()=>{
    const input=el("telemetry-read-token"),other=el("telemetry-imac-token"),value=input.value.trim(),iv=other.value.trim();input.value=other.value="";
    if((!value&&!iv)||[value,iv].some(v=>v&&!/^[a-f0-9]{64}$/.test(v))||(value&&value===iv)){status.textContent="Gunakan token baca 64 karakter hex yang berbeda untuk tiap relay.";return;}
    pending?.abort();pending=null;clear();token=value;imacToken=iv;last=-Infinity;
    el("telemetry-disconnect").disabled=false;void poll(true);
  });
  el("telemetry-disconnect").addEventListener("click",()=>{
    token="";imacToken="";pending?.abort();pending=null;clear();status.textContent="Telemetry diputuskan.";
    el("telemetry-disconnect").disabled=true;el("telemetry-read-token").value=el("telemetry-imac-token").value="";
  });
  el("refresh").addEventListener("click",()=>void poll(true));
  setInterval(()=>void poll(),refreshInterval);
  document.addEventListener("visibilitychange",()=>{
    if(document.hidden){pending?.abort();clear();}
    else {last=-Infinity;void poll();}
  });
  window.addEventListener("offline",()=>{pending?.abort();clear();if(token||imacToken)status.textContent="Offline; telemetry tidak terkini.";});
  window.addEventListener("online",()=>{last=-Infinity;void poll();});
}
startPrivateTelemetry();
