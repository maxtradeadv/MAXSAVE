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
let snapshot, address, refresh;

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

function render() {
  if (!hasSnapshot(snapshot)) return;
  const {timeline, yearEnd} = summarizeMining(snapshot.chain, address);
  el("network-figure").hidden = false;
  networkChart(timeline, yearEnd);
  el("wallet-figure").hidden = !address;
  if (address) walletChart(timeline);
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
  networkStatus.textContent = hasSnapshot(snapshot) ? "Snapshot terverifikasi dari perangkat ini." :
    "Perbarui statistik untuk memverifikasi arsip jaringan.";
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
  if (signal.aborted) return "Verifikasi dijeda. Pilih Perbarui untuk melanjutkan.";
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
  networkStatus.textContent = archive.gateway === primary ? "Menghubungi relay untuk memuat arsip…" :
    "Menghubungi relay cadangan untuk memuat arsip…";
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

async function sync() {
  if (refresh || document.hidden) return;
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
        networkStatus.textContent = gateway === primary ? "Snapshot relay terverifikasi." :
          "Snapshot relay cadangan terverifikasi.";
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
    render();
    void sync();
  }
});
document.addEventListener("visibilitychange", () => { if (document.hidden) refresh?.abort(); });
if (navigator.serviceWorker) navigator.serviceWorker.register("../offline-sw.js").catch(() => {});
