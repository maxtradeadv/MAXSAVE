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
const hashrate = new Intl.NumberFormat("id-ID", {maximumFractionDigits: 2});
const date = new Intl.DateTimeFormat("id-ID", {dateStyle: "medium", timeStyle: "short"});
const formatMSV = value => {
  const fraction = (value % 100000000n).toString().padStart(8, "0").replace(/0+$/, "");
  return number.format(value / 100000000n) + (fraction ? "," + fraction : "") + " MSV";
};
const pointDate = new Intl.DateTimeFormat("id-ID", {dateStyle: "medium", timeStyle: "medium"});
function describePoint(timestamp, metric, value) {
  const text = metric === "reward" ? formatMSV(value) :
    number.format(value) + (metric === "work" ? " hash (estimasi)" : " blok");
  return pointDate.format(Number(timestamp) * 1000) + " · " + text;
}
const networkChart = createTimelineChart(el("network-figure"), "network", describePoint, "#59cd88");
const walletChart = createTimelineChart(el("wallet-figure"), "wallet", describePoint, "#efd191");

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
  const result = summarizeMining(chain, address);
  const {network, wallet} = result.timeline.at(-1);
  el("network-blocks").textContent = number.format(network.blocks);
  el("network-reward").textContent = formatMSV(network.reward);
  el("network-figure").hidden = !network.blocks;
  networkChart(result.timeline);
  el("network-details").hidden = false;
  el("network-hashrate").textContent = result.networkHashrate === null ? "—" :
    hashrate.format(result.networkHashrate) + " H/s";
  el("network-hash").textContent = result.tip.id;
  el("network-tip").textContent = "Blok terakhir · " +
    date.format(Number(result.tip.timestamp) * 1000);
  el("wallet-results").hidden = !address;
  if (!address) return;
  el("wallet-blocks").textContent = number.format(wallet.blocks);
  el("wallet-reward").textContent = formatMSV(wallet.reward);
  el("wallet-figure").hidden = !wallet.blocks;
  el("wallet-empty").hidden = Boolean(wallet.blocks);
  walletChart(result.timeline);
  el("history").hidden = !result.recent.length;
  const rows = result.recent.map(block => {
    const row = document.createElement("tr");
    const values = [
      number.format(block.height),
      date.format(Number(block.timestamp) * 1000),
      block.reward === null ? "Menunggu payout" : formatMSV(block.reward),
    ];
    for (const value of values) row.insertCell().textContent = value;
    return row;
  });
  el("wallet-history").replaceChildren(...rows);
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
  el("network-status").textContent = cursor ? "Snapshot terverifikasi dari perangkat ini." :
    "Perbarui statistik untuk memverifikasi arsip jaringan.";
}

async function save() {
  if (!checkpoint || cursor <= savedCursor) return;
  try { if (await checkpoint.save(chain, cursor)) savedCursor = cursor; }
  catch { /* A storage failure cannot replace verified in-memory state. */ }
}

async function sync() {
  if (refresh || document.hidden) return;
  const controller = new AbortController();
  refresh = controller;
  const proof = proofSession(controller.signal);
  el("refresh").disabled = true;
  try {
    await ready;
    statusVerified = false;
    chain.hash = proof.hash;
    el("network-status").textContent = "Menghubungi arsip jaringan…";
    const status = await read("status", controller.signal);
    const limit = status.cached_blocks;
    if (!Number.isSafeInteger(limit) || limit < cursor || limit > 10000) {
      throw new Error("Arsip relay di luar batas yang dapat diverifikasi.");
    }
    archiveSize = limit;
    while (cursor < limit) {
      const result = await read("blocks?after=" + cursor, controller.signal);
      if (!Array.isArray(result.blocks) || !result.blocks.length || result.blocks.length > 8) {
        throw new Error("Halaman arsip belum lengkap.");
      }
      for (const row of result.blocks.slice(0, limit - cursor)) {
        if (controller.signal.aborted) throw new Error("Verifikasi dijeda.");
        await acceptArchiveRow(chain, row, cursor, BigInt(Math.floor(Date.now() / 1000)));
        cursor = row.seq;
      }
      el("network-status").textContent = "Memverifikasi frame " + number.format(cursor) +
        " dari " + number.format(limit) + "…";
      if (cursor - savedCursor >= 64) await save();
    }
    el("network-status").textContent = "Snapshot relay terverifikasi · " + date.format(new Date());
  } catch {
    el("network-status").textContent = controller.signal.aborted ? "Verifikasi dijeda. Pilih Perbarui untuk melanjutkan." :
      (cursor ? "Pembaruan terhenti. Menampilkan data yang sudah terverifikasi." :
        "Arsip jaringan belum dapat diverifikasi. Coba perbarui lagi.");
  } finally {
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
  el("network-status").textContent = "Verifier belum siap. Gunakan browser dengan Web Crypto.";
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
  el("wallet-results").hidden = !address;
  if (address) {
    if (chain) render();
    void sync();
  }
});
document.addEventListener("visibilitychange", () => { if (document.hidden) refresh?.abort(); });
if (navigator.serviceWorker) navigator.serviceWorker.register("../offline-sw.js").catch(() => {});
