import {HeaderChain} from "../header-chain.mjs";
import {nextLedger} from "../ledger.mjs";
import {onlineWalletPolicy} from "../online-wallet-policy.mjs";
import {requestGateway} from "../gateways.mjs";
import {openCache} from "../block-cache.mjs";
import {chainstateCache} from "../chainstate-cache.mjs";
import {PROOF_REVISION} from "../proof-revision.mjs";
import {createProofWorker} from "../proof-worker-client.mjs";
import {acceptArchiveRow, summarizeMining} from "./mining-stats.mjs";
import {createTimelineChart} from "./timeline-chart.mjs";

const gateway = "/api/v2/";
const el = id => document.getElementById(id);
const number = new Intl.NumberFormat("id-ID");
const networkStatus = el("network-status");
const progress = el("network-progress");
const networkChart = createTimelineChart(el("network-figure"), "network");
const walletChart = createTimelineChart(el("wallet-figure"), "wallet");

let chain, checkpoint, archiveSize, address, refresh;
let cursor = 0, savedCursor = 0;
let statusVerified = false;

async function read(path, signal) {
  const deadline = new AbortController();
  const abort = () => deadline.abort();
  const timer = setTimeout(abort, 15000);
  if (signal.aborted) abort();
  signal.addEventListener("abort", abort, {once: true});
  try {
    return await requestGateway(gateway, path, {
      genesis: chain.id, signal: deadline.signal, verified: statusVerified,
      markVerified() { statusVerified = true; },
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

function render() {
  if (!cursor && archiveSize !== 0) return;
  const {timeline, yearEnd} = summarizeMining(chain, address);
  el("network-figure").hidden = false;
  networkChart(timeline, yearEnd);
  el("wallet-figure").hidden = !address;
  if (address) walletChart(timeline);
}

async function localCheckpoint(databaseId) {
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

async function initialize() {
  chain = await HeaderChain.create(
    () => { throw new Error("Verifikasi belum dimulai."); },
    (view, parent, payload, id) => nextLedger(view, parent, payload, id, onlineWalletPolicy),
  );
  const monitor = await localCheckpoint(chain.id + "-monitor");
  checkpoint = monitor?.cache;
  cursor = await checkpoint?.restore(chain).catch(() => null) ?? 0;
  savedCursor = cursor;
  if (!cursor) {
    const miner = await localCheckpoint(chain.id);
    try { cursor = await miner?.cache.restore(chain).catch(() => null) ?? 0; }
    finally { miner?.storage.close(); }
  }
  render();
  networkStatus.textContent = cursor ? "Snapshot terverifikasi dari perangkat ini." :
    "Perbarui statistik untuk memverifikasi arsip jaringan.";
}

async function save() {
  if (!checkpoint || cursor <= savedCursor) return;
  try { if (await checkpoint.save(chain, cursor)) savedCursor = cursor; }
  catch { /* A storage failure cannot replace verified in-memory state. */ }
}

function showVerificationProgress(limit) {
  networkStatus.textContent = "Memuat dan memverifikasi arsip · " + number.format(cursor) +
    " dari " + number.format(limit) + " frame.";
}

function syncError(error, signal) {
  if (signal.aborted) return "Verifikasi dijeda. Pilih Perbarui untuk melanjutkan.";
  let reason = "Arsip jaringan belum dapat diverifikasi.";
  if (!navigator.onLine) reason = "Perangkat sedang offline.";
  else if (error.status) reason = "Relay sementara tidak tersedia (HTTP " + error.status + ").";
  else if (error.name === "AbortError") reason = "Waktu tunggu relay habis.";
  return reason + (cursor || archiveSize === 0 ? " Menampilkan snapshot terverifikasi." : " Pilih Perbarui untuk mencoba lagi.");
}

async function sync() {
  if (refresh || document.hidden) return;
  const controller = new AbortController();
  refresh = controller;
  const proof = proofSession(controller.signal);
  el("refresh").disabled = true;
  try {
    await ready;
    if (!chain) return;
    statusVerified = false;
    chain.hash = proof.hash;
    networkStatus.textContent = "Menghubungi relay untuk memuat arsip…";
    progress.removeAttribute("value");
    progress.hidden = false;
    const status = await read("status", controller.signal);
    const limit = status.cached_blocks;
    if (!Number.isSafeInteger(limit) || limit < cursor || limit > 10000) {
      throw new Error("Arsip relay di luar batas yang dapat diverifikasi.");
    }
    archiveSize = limit;
    if (cursor < limit) {
      progress.max = limit;
      progress.value = cursor;
      showVerificationProgress(limit);
    }
    while (cursor < limit) {
      const result = await read("blocks?after=" + cursor, controller.signal);
      if (!Array.isArray(result.blocks) || !result.blocks.length || result.blocks.length > 8) {
        throw new Error("Halaman arsip belum lengkap.");
      }
      for (const row of result.blocks.slice(0, limit - cursor)) {
        if (controller.signal.aborted) throw new Error("Verifikasi dijeda.");
        await acceptArchiveRow(chain, row, cursor, BigInt(Math.floor(Date.now() / 1000)));
        cursor = row.seq;
        progress.value = cursor;
      }
      showVerificationProgress(limit);
      if (cursor - savedCursor >= 64) await save();
    }
    networkStatus.textContent = "Snapshot relay terverifikasi.";
  } catch (error) {
    networkStatus.textContent = syncError(error, controller.signal);
  } finally {
    progress.hidden = true;
    proof.close();
    if (chain) {
      render();
      await save();
    }
    refresh = null;
    el("refresh").disabled = false;
  }
}

const ready = initialize().catch(() => {
  networkStatus.textContent = "Verifier belum siap. Gunakan browser dengan Web Crypto.";
});
el("refresh").addEventListener("click", sync);
el("wallet-form").addEventListener("submit", event => {
  event.preventDefault();
  const input = el("address");
  const value = input.value.trim();
  const legacy = /^[a-fA-F0-9]{64}$/.test(value);
  address = legacy ? value.toLowerCase() : (onlineWalletPolicy?.validOwner(value) ? value : null);
  input.setAttribute("aria-invalid", String(!address));
  el("wallet-status").hidden = !!address;
  el("wallet-status").textContent = address ? "" : "Masukkan alamat publik MAXSAVE yang valid.";
  if (!address) el("wallet-figure").hidden = true;
  if (address) {
    if (chain) render();
    void sync();
  }
});
document.addEventListener("visibilitychange", () => { if (document.hidden) refresh?.abort(); });
if (navigator.serviceWorker) navigator.serviceWorker.register("../offline-sw.js").catch(() => {});
