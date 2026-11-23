"use strict";

const token = document.querySelector('meta[name="maxsave-session"]').content;
const status = document.querySelector("#status");
const forms = document.querySelectorAll("form");
const language = document.querySelector("#language");
const labels = Array.from(document.querySelectorAll("[data-en]"), element => ({
  element,
  english: element.dataset.en,
  original: Array.from(element.childNodes).filter(node => node.nodeName !== "INPUT").map(node => node.cloneNode(true))
}));
const codeTag = /<code>(.*?)<\/code>/g;
const t = (id, en) => language.value === "id" ? id :
  translations[en]?.[languageCodes.indexOf(language.value)] ?? en;

function setLanguage(value) {
  language.value = ["en", ...languageCodes].includes(value) ? value : "id";
  document.documentElement.lang = language.value;
  document.documentElement.dir = language.value === "ar" ? "rtl" : "ltr";
  for (const {element, english, original} of labels) {
    const input = element.querySelector("input");
    const localized = t("", english);
    const nodes = language.value === "id" ? original.map(node => node.cloneNode(true)) :
      localized.split(codeTag).map((text, index) => {
        if (index % 2 === 0) return document.createTextNode(text);
        const code = document.createElement("code");
        code.textContent = text;
        return code;
      });
    for (const child of Array.from(element.childNodes)) {
      if (child !== input) child.remove();
    }
    element.prepend(...nodes);
  }
  document.querySelector('#send input[name="msv"]').placeholder = t("0,00000001", "0.00000001");
}

try {
  setLanguage(localStorage.getItem("maxsave.wallet.language"));
} catch {
  setLanguage("id");
}

function formatMsv(value) {
  const digits = value.padStart(9, "0");
  const whole = digits.slice(0, -8).replace(/\B(?=(\d{3})+(?!\d))/g, t(".", ","));
  const fraction = digits.slice(-8).replace(/0+$/, "");
  return whole + (fraction ? t(",", ".") + fraction : "") + " MSV";
}

function insufficientBalance(available, requested) {
  return t("Saldo siap kirim tidak cukup. Tersedia ", "Insufficient spendable balance. Available: ") +
    formatMsv(available) + t(". Kamu mencoba mengirim ", ". You tried to send ") +
    formatMsv(requested) + ".";
}

function msvToAtoms(value) {
  const match = /^(\d{1,8})(?:[,.](\d{1,8}))?$/.exec(value.trim());
  if (!match) throw new Error(t("Masukkan jumlah MSV dengan maksimal 8 angka desimal.", "Enter an MSV amount with up to 8 decimal places."));
  const amount = (match[1] + (match[2] || "").padEnd(8, "0")).replace(/^0+/, "");
  if (!amount) throw new Error(t("Jumlah transfer harus lebih dari 0 MSV.", "The transfer amount must be greater than 0 MSV."));
  return amount;
}

let receiveOnly = false;
let walletOpen = false;
let spendableAtoms = null;
let relaying = false;

function showRelay(sync) {
  const element = document.querySelector("#relay-status");
  relaying = Boolean(sync);
  element.hidden = !relaying;
  const message = sync ? {
    waiting: t("Sinkronisasi otomatis aktif. Menunggu blok lokal.", "Automatic sync is on. Waiting for local blocks."),
    retrying: t("Sinkronisasi tertunda. Pengiriman akan dicoba lagi otomatis.", "Sync is delayed. The wallet will retry automatically."),
    delivered: t("Peer sudah mengenal blok hingga tinggi ", "Peer knows blocks through height ") + sync.height + "."
  }[sync.state] : "";
  if (element.textContent !== message) element.textContent = message;
}
let busy = false;
let refreshing = false;
let revision = 0;

async function copyValue(value, message) {
  try {
    await navigator.clipboard.writeText(value);
    status.textContent = message;
  } catch {
    status.textContent = t("Salin langsung dari layar.", "Copy the text directly from the screen.");
  }
}

let renderedHistory = "";

function formatTransactionTime(value) {
  if (!value) return "";
  // Python may store microseconds. Older browsers expect three fractional digits.
  const date = new Date(value.replace(/(\.\d{3})\d+/, "$1"));
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(language.value, {
    day: "numeric", month: "short", year: "numeric",
    hour: "2-digit", minute: "2-digit", second: "2-digit",
    hour12: false, timeZoneName: "short"
  });
}

function transferDetails(job) {
  if (!job.recipient || !job.atoms) return "";
  const date = formatTransactionTime(job.submitted_at) ||
    t("Waktu pengiriman tidak tercatat", "Submission time unavailable");
  return date + " · " + formatMsv(job.atoms) +
    t(" ke ", " to ") + job.recipient;
}

function showHistory(data) {
  const own = data.address;
  const rows = [
    ...(data.recent_outputs || []).map(row => ({ ...row, recipient: own, state: "succeeded", incoming: true })),
    ...(data.payment_receipts || []),
    ...(data.failed_payments || [])
  ];
  rows.sort((a, b) => {
    const aTime = a.submitted_at || a.received_at || "";
    const bTime = b.submitted_at || b.received_at || "";
    return bTime.localeCompare(aTime) || (b.height || 0) - (a.height || 0);
  });
  const snapshot = language.value + JSON.stringify(rows);
  if (snapshot === renderedHistory) return;
  renderedHistory = snapshot;

  document.querySelector("#history-table").hidden = rows.length === 0;
  document.querySelector("#no-transactions").hidden = rows.length > 0;
  const table = document.querySelector("#transactions");
  table.textContent = "";
  for (const entry of rows) {
    const row = table.insertRow();
    const date = entry.submitted_at || entry.received_at;
    row.insertCell().textContent = formatTransactionTime(date) || "—";
    row.insertCell().textContent = entry.incoming ? t("Masuk", "Incoming") : t("Keluar", "Outgoing");
    const address = row.insertCell();
    address.dir = "ltr";
    address.translate = false;
    address.title = entry.recipient;
    address.textContent = entry.recipient.slice(0, 10) + "…" + entry.recipient.slice(-8);
    row.insertCell().textContent = formatMsv(entry.atoms);
    const state = row.insertCell();
    state.dataset.state = entry.state;
    if (entry.state === "failed") {
      state.textContent = t("Gagal", "Failed");
      state.title = entry.error || "";
    } else {
      state.textContent = t("Berhasil", "Succeeded");
    }
    const proof = row.insertCell();
    proof.dir = "ltr";
    if (entry.state === "succeeded" && entry.block) {
      proof.append(entry.height + " / " + entry.block.slice(0, 12) + "… ");
      const copy = document.createElement("button");
      copy.type = "button";
      copy.title = entry.block;
      copy.textContent = t("Salin hash", "Copy hash");
      copy.addEventListener("click", () => copyValue(entry.block, t("Hash blok disalin.", "Block hash copied.")));
      proof.append(copy);
    } else {
      proof.textContent = "—";
    }
  }
}

function show(data) {
  if (data.sync !== undefined) showRelay(data.sync);
  document.querySelector("#network-label").textContent = data.network === "discovery-testnet" ?
    t("Testnet Discovery · MSV uji", "Discovery testnet · Test MSV") :
    data.network === "isolated-testnet" ? t("Testnet terpisah · MSV uji", "Isolated testnet · Test MSV") : t("Jaringan lokal · MSV uji", "Local network · Test MSV");
  receiveOnly = data.receive_only === true;
  walletOpen = Boolean(data.address);
  spendableAtoms = data.address ?
    (data.available_after_reservation_atoms ?? data.spendable_next_block_atoms) : null;
  const network = {"isolated-testnet": " --network testnet",
                   "discovery-testnet": " --network discovery"}[data.network] || "";
  const python = navigator.platform.startsWith("Win") ? ".\\.venv\\Scripts\\python.exe" : ".venv/bin/python";
  document.querySelector("#receiver-mode").hidden = !receiveOnly;
  for (const section of document.querySelectorAll("[data-local-writer]")) {
    section.hidden = receiveOnly;
  }
  document.querySelector("#setup").hidden = data.wallet_exists;
  document.querySelector("#restore").hidden = !data.needs_open;
  document.querySelector("#account").hidden = !data.address;
  if (!data.address) return;
  document.querySelector("#address").textContent = data.address;
  document.querySelector("#miner-command").textContent =
    python + " -m maxsave.local" + network + " mine-cpu " + data.address;
  document.querySelector("#spendable").textContent =
    formatMsv(spendableAtoms);
  document.querySelector("#transfer-reserve-row").hidden = !data.reserved_transfer_atoms;
  document.querySelector("#transfer-reserve").textContent = formatMsv(data.reserved_transfer_atoms || "0");
  document.querySelector("#immature").textContent = formatMsv(data.immature_atoms);
  document.querySelector("#height").textContent = data.height;
  showHistory(data);
  const block = document.querySelector("#block");
  if (data.last_block) {
    block.textContent = t("Blok terakhir ", "Latest block ") + data.last_block;
    block.hidden = false;
  }
  const pending = data.pending_transfer;
  document.querySelector("#pending").hidden = !pending;
  document.querySelector("#send").hidden = Boolean(pending);
  if (pending) {
    document.querySelector("#pending-text").textContent =
      transferDetails(pending) + " · " +
      t("Menunggu miner memasukkannya ke blok.", "Waiting for the miner to include it in a block.");
  }
  const receipt = document.querySelector("#receipt");
  if (pending) receipt.hidden = true;
  if (data.recipient_balance) {
    receipt.textContent = "Transfer " + formatMsv(data.confirmed_transfer.atoms) + t(" masuk ke blok ", " was recorded in block ") + data.confirmed_transfer.height +
      t(". Saldo penerima yang tersedia: ", ". Available recipient balance: ") + formatMsv(data.recipient_balance.spendable_next_block_atoms) + ".";
    receipt.hidden = false;
  }
}

let sessionExpired = false;

function showExpiredSession() {
  sessionExpired = true;
  if (sendProgress.dataset.state === "checking") sendProgress.hidden = true;
  status.textContent = t("Sesi wallet sudah berakhir. Muat ulang halaman sebelum mengirim.",
                         "The wallet session has ended. Reload the page before sending.");
  document.querySelector("#session-recovery").hidden = false;
}

async function request(action, body, signal) {
  const response = await fetch("/api/" + action, {
    method: "POST",
    signal,
    headers: {"Content-Type": "application/json", "X-MAXSAVE-Session": token},
    body: JSON.stringify(body)
  });
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || t("Operasi gagal.", "Operation failed."));
    if (data.code === "insufficient_spendable_balance") {
      error.insufficientBalance = true;
      error.message = insufficientBalance(data.available_atoms, data.requested_atoms);
    }
    error.invalidPassword = response.status === 400 && data.code === "invalid_wallet_password";
    error.sessionExpired = response.status === 403 && data.code === "session_expired";
    throw error;
  }
  return data;
}

let sendQueued = false;
let checkingSend = false;
let lastSendJob;
const sendForm = document.querySelector("#send");
const sendButton = sendForm.querySelector("button");
const sendProgress = document.querySelector("#send-progress");
const passwordStatus = document.querySelector("#password-status");

function showSendNotice(state, message) {
  sendProgress.dataset.state = state;
  sendProgress.textContent = message;
  sendProgress.hidden = false;
}

function showSendJob(job, force = false) {
  const fingerprint = language.value + JSON.stringify(job || null);
  if (!force && fingerprint === lastSendJob) return;
  lastSendJob = fingerprint;
  sendQueued = job?.state === "queued";
  sendButton.disabled = sendQueued || busy || sessionExpired;
  sendProgress.hidden = !job;
  if (!job) return;

  let message;
  if (sendQueued) {
    message = job.stage === "miner" ?
      t("Transaksi sudah ditandatangani. Menunggu miner memasukkannya ke blok.",
        "Transaction signed. Waiting for the miner to include it in a block.") :
      t("Transfer masuk antrean. Wallet sedang menyiapkan tanda tangan.",
        "Transfer queued. The wallet is preparing the signature.");
  } else if (job.state === "succeeded") {
    message = t("Transfer berhasil disimpan di blok ", "Transfer saved in block ") + job.height + ".";
  } else {
    message = t("Transfer gagal. ", "Transfer failed. ") + job.error;
  }
  const details = transferDetails(job);
  showSendNotice(job.state, details ? details + " · " + message : message);
}

async function submitTransfer(body) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 12000);
  try {
    return await request("send-queue", body, controller.signal);
  } finally {
    clearTimeout(timer);
  }
}

async function call(action, body) {
  if (busy || sessionExpired || (action === "send" && sendQueued)) return;
  busy = true;
  revision++;
  language.disabled = true;
  for (const button of document.querySelectorAll("button")) button.disabled = true;
  if (action === "send") {
    passwordStatus.hidden = true;
    showSendNotice("checking", t("Memeriksa kata sandi sebelum mengantrekan transfer…",
                                 "Checking the password before queuing the transfer…"));
  }
  if (action === "password") {
    passwordStatus.textContent = t("Memeriksa kata sandi…", "Checking the password…");
    passwordStatus.hidden = false;
  }
  status.textContent = action === "send" ? "" : t("Memproses…", "Working…");
  try {
    const data = action === "send" ? await submitTransfer(body) : await request(action, body);
    if (action === "password") {
      passwordStatus.textContent = t(
        "Kata sandi berhasil diganti. Gunakan kata sandi baru untuk transfer berikutnya.",
        "Password changed. Use the new password for your next transfer.");
    } else if (action !== "send") {
      show(data);
    }
    if (action === "send") sendForm.reset();
    if (action === "status" || action === "send") showSendJob(data.send_job, action === "send");
    status.textContent = {
      status: "", create: t("Wallet tersimpan.", "Wallet saved."), open: t("Alamat wallet dipulihkan.", "Wallet address restored."),
      mine: data.blocks_mined + t(" blok tersimpan.", " blocks saved."), send: "",
      cancel: t("Transfer dikeluarkan dari antrean.", "Transfer removed from the queue."),
      password: ""
    }[action];
  } catch (error) {
    if (action === "send" && !error.sessionExpired) {
      const message = error.insufficientBalance ? error.message :
        error.invalidPassword ?
        t("Kata sandi salah. Transfer tidak masuk antrean.",
          "Incorrect password. The transfer was not queued.") :
        error.name === "AbortError" ?
        t("Wallet belum menjawab. Periksa status atau riwayat sebelum mengirim ulang.",
          "The wallet has not answered. Check the status or history before sending again.") :
        t("Permintaan transfer gagal. ", "Transfer request failed. ") + error.message;
      showSendNotice("failed", message);
    }
    if (error.sessionExpired) {
      showExpiredSession();
      return;
    }
    if (action === "password") passwordStatus.textContent = error.message;
    else if (action !== "send") status.textContent = error.message;
    if (action === "send" && !error.invalidPassword) {
      try {
        const snapshot = await request("send-status", {});
        if (snapshot.send_job?.state === "queued") {
          sendForm.reset();
          showSendJob(snapshot.send_job);
        }
      } catch (statusError) {
        if (statusError.sessionExpired) showExpiredSession();
      }
    } else if (action !== "status" && action !== "send") {
      // A multi-block mining request may have committed a prefix before failing.
      try {
        const snapshot = await request("status", {});
        show(snapshot);
        showSendJob(snapshot.send_job);
      } catch (refreshError) {
        if (refreshError.sessionExpired) showExpiredSession();
        // Otherwise keep the original diagnostic visible.
      }
    }
  } finally {
    busy = false;
    language.disabled = false;
    for (const button of document.querySelectorAll("button")) button.disabled = sessionExpired;
    if (sendQueued) sendButton.disabled = true;
  }
}

for (const form of forms) {
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (sessionExpired || busy || (form.id === "send" && sendQueued)) return;
    const data = Object.fromEntries(new FormData(form));
    if (form.id === "send") {
      try {
        data.recipient = data.recipient.trim().toLowerCase();
        if (!/^[0-9a-f]{64}$/.test(data.recipient)) {
          throw new Error(t("Masukkan alamat wallet penerima yang benar (64 karakter).",
                            "Enter a valid recipient wallet address (64 characters)."));
        }
        data.atoms = msvToAtoms(data.msv);
        if (spendableAtoms !== null && BigInt(data.atoms) > BigInt(spendableAtoms)) {
          throw new Error(insufficientBalance(spendableAtoms, data.atoms));
        }
        if (!data.password) {
          throw new Error(t("Masukkan kata sandi wallet pengirim.",
                            "Enter the sender wallet password."));
        }
        delete data.msv;
      } catch (error) {
        showSendNotice("failed", error.message);
        return;
      }
    }
    for (const field of form.querySelectorAll('input[type="password"]')) field.value = "";
    call(form.id, data);
  });
}
document.querySelector("#cancel-transfer").addEventListener("click", () => call("cancel", {}));
document.querySelector("#copy").addEventListener("click", () => {
  copyValue(document.querySelector("#address").textContent, t("Alamat disalin.", "Address copied."));
});
document.querySelector("#copy-miner").addEventListener("click", () => {
  copyValue(document.querySelector("#miner-command").textContent, t("Perintah miner disalin.", "Miner command copied."));
});
language.addEventListener("change", () => {
  setLanguage(language.value);
  try {
    localStorage.setItem("maxsave.wallet.language", language.value);
  } catch {
    // The choice still applies to the current tab.
  }
  renderedHistory = "";
  if (sessionExpired) showExpiredSession();
  else call("status", {});
});
call("status", {});
setInterval(async () => {
  if (!sendQueued || checkingSend || sessionExpired) return;
  checkingSend = true;
  try {
    const data = await request("send-status", {});
    if (data.send_job) {
      if (data.send_job.state !== "queued") revision++;
      showSendJob(data.send_job);
    } else {
      sendQueued = false;
      sendButton.disabled = sessionExpired;
      sendProgress.dataset.state = "failed";
      sendProgress.textContent = t("Status antrean hilang. Periksa riwayat sebelum mengirim ulang.",
                                  "Queue status is unavailable. Check history before sending again.");
    }
  } catch (error) {
    if (error.sessionExpired) showExpiredSession();
  } finally {
    checkingSend = false;
  }
}, 400);
setInterval(async () => {
  if ((!receiveOnly && !relaying && !walletOpen) || busy || refreshing || sessionExpired) return;
  refreshing = true;
  const version = revision;
  try {
    const refreshWallet = receiveOnly || walletOpen;
    const data = await request(refreshWallet ? "status" : "sync", {});
    if (version === revision && !busy) {
      if (refreshWallet) {
        show(data);
        if (!sendQueued) showSendJob(data.send_job);
      } else {
        showRelay(data.sync);
      }
    }
  } catch (error) {
    if (error.sessionExpired) {
      showExpiredSession();
      for (const button of document.querySelectorAll("button")) button.disabled = true;
    }
    // Other failures retry on the next poll.
  } finally {
    refreshing = false;
  }
}, 2000);
