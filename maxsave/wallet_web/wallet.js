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
const formatMessage = (id, en, ...values) => t(id, en).replace(/\{(\d+)\}/g, (_, index) => values[Number(index)]);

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

function formatAmount(value) {
  const digits = value.padStart(9, "0");
  const whole = digits.slice(0, -8).replace(/\B(?=(\d{3})+(?!\d))/g, t(".", ","));
  const fraction = digits.slice(-8).replace(/0+$/, "");
  return whole + (fraction ? t(",", ".") + fraction : "");
}

function formatMsv(value) {
  return formatAmount(value) + " MSV";
}

function insufficientBalance(available, requested) {
  return t("Saldo siap kirim tidak cukup. Tersedia ", "Insufficient spendable balance. Available: ") +
    formatMsv(available) + t(". Kamu mencoba mengirim ", ". You tried to send ") +
    formatMsv(requested) + ".";
}

function msvToAtoms(value, locale = language.value) {
  const pattern = locale === "id" ?
    /^(\d{1,8}|[1-9]\d{0,2}(?:\.\d{3})+)(?:,(\d{1,8}))?$/ :
    /^(\d{1,8}|[1-9]\d{0,2}(?:,\d{3})+)(?:\.(\d{1,8}))?$/;
  const match = pattern.exec(value.trim());
  const whole = match?.[1].replace(/[.,]/g, "") || "";
  if (!whole || whole.length > 8) throw new Error(t(
    "Periksa format nominal MSV. Gunakan koma untuk desimal, maksimal 8 angka desimal.",
    "Check the MSV amount format. Use a period for up to 8 decimal places."));
  const amount = (whole + (match[2] || "").padEnd(8, "0")).replace(/^0+/, "");
  if (!amount) throw new Error(t("Jumlah transfer harus lebih dari 0 MSV.", "The transfer amount must be greater than 0 MSV."));
  return amount;
}

function minerCommand(data) {
  const windows = data.miner_platform ? data.miner_platform === "windows" : navigator.platform.startsWith("Win");
  const python = windows ? ".\\.venv\\Scripts\\python.exe" : ".venv/bin/python";
  const network = {"isolated-testnet": " --network testnet",
                   "discovery-testnet": " --network discovery"}[data.network] || "";
  let directory = "";
  if (data.miner_data_dir) {
    // PowerShell and POSIX shells both accept single-quoted arguments, with different escaping.
    const quoted = windows ? data.miner_data_dir.replace(/['‘’]/g, "$&$&") :
      data.miner_data_dir.replace(/'/g, "'\\''");
    directory = " --data-dir '" + quoted + "'";
  }
  document.querySelector("#miner-powershell").hidden = !windows;
  if (data.network === "online" && data.desktop_launcher) {
    const path = windows ? data.desktop_launcher.replace(/['‘’]/g, "$&$&") :
      data.desktop_launcher.replace(/'/g, "'\\''");
    return (windows ? "& " : "") + "'" + path + "'" + directory + " --mine " + data.address;
  }
  if (data.network === "online") return python + " -m maxsave.online" + directory + " --mine " + data.address;
  return python + " -m maxsave.local" + network + directory + " mine-cpu " + data.address;
}

let receiveOnly = false;
let walletOpen = false;
let transferReady = false;
let hashedRecipientsEnabled = false;
let spendableAtoms = null;
let relaying = false;
let legacyPending = false;

function showRelay(sync) {
  const element = document.querySelector("#relay-status");
  relaying = Boolean(sync);
  element.hidden = !relaying;
  let message = sync ? {
    waiting: t("Sinkronisasi otomatis aktif. Menunggu blok lokal.", "Automatic sync is on. Waiting for local blocks."),
    retrying: t("Sinkronisasi tertunda. Pengiriman akan dicoba lagi otomatis.", "Sync is delayed. The wallet will retry automatically.")
  }[sync.state] || "" : "";
  if (sync?.state === "delivered") {
    const status = {
      active: t("Peer mengonfirmasi blok ini berada di rantai aktifnya.", "The peer confirms this block is on its active chain."),
      inactive: t("Blok ini berada di luar rantai aktif peer.", "This block is outside the peer's active chain."),
      unknown: t("Status rantai aktif peer belum diketahui.", "The peer's active-chain status is unknown.")
    };
    message = t("Peer sudah mengenal blok di tinggi ", "The peer knows the block at height ") + sync.height +
      ". " + (status[sync.confirmation] || status.unknown);
  }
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
  return formatMessage("{0} · {1} ke {2}", "{0} · {1} to {2}", date, formatMsv(job.atoms), job.recipient);
}

function showHistory(data) {
  const rows = [
    ...(data.recent_outputs || []).map(row => ({ ...row, state: "succeeded", incoming: true })),
    ...(data.payment_receipts || []),
    ...(data.reorged_payments || []),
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
    const counterparties = entry.incoming ? (entry.senders || []) : [entry.recipient];
    address.title = counterparties.join("\n");
    address.textContent = counterparties.map(value => value.slice(0, 10) + "…" + value.slice(-8)).join(", ") || "—";
    row.insertCell().textContent = formatMsv(entry.atoms);
    const state = row.insertCell();
    state.dataset.state = entry.state;
    if (entry.state === "reorged") {
      state.textContent = t("Keluar dari rantai aktif", "Removed from the active chain");
    } else if (entry.state === "failed") {
      state.textContent = t("Gagal", "Failed");
      state.title = entry.error || "";
    } else {
      state.textContent = t("Berhasil", "Succeeded");
    }
    const proof = row.insertCell();
    proof.dir = "ltr";
    if ((entry.state === "succeeded" || entry.state === "reorged") && entry.block) {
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

let visibleWallet;
function show(data) {
  visibleWallet = data;
  if (data.sync !== undefined) showRelay(data.sync);
  document.querySelector("#network-label").textContent = data.network === "online" ? "MAXSAVE · MSV" : data.network === "discovery-testnet" ?
    t("Testnet Discovery · MSV uji", "Discovery testnet · Test MSV") :
    data.network === "isolated-testnet" ? t("Testnet terpisah · MSV uji", "Isolated testnet · Test MSV") : t("Jaringan lokal · MSV uji", "Local network · Test MSV");
  receiveOnly = data.receive_only === true;
  walletOpen = Boolean(data.address);
  transferReady = walletOpen && data.transfer_available !== false;
  hashedRecipientsEnabled = data.network === "online" && data.hashed_recipients_enabled === true;
  document.querySelector("#transfer-wait").hidden = data.network !== "online" || transferReady;
  updateTransferButtons();
  spendableAtoms = data.address ?
    (data.available_after_reservation_atoms ?? data.spendable_next_block_atoms) : null;
  document.querySelector("#receiver-mode").hidden = !receiveOnly;
  for (const section of document.querySelectorAll("[data-local-writer]")) {
    section.hidden = receiveOnly;
  }
  const pqWallet = data.pq_wallet === true;
  const activation = document.querySelector("#wallet-upgrade-status");
  activation.hidden = !pqWallet || hashedRecipientsEnabled;
  if (!activation.hidden) {
    activation.textContent = t("Penerimaan ML-DSA-65 menunggu aktivasi di rantai terverifikasi.",
      "ML-DSA-65 receiving is pending activation on the verified chain.");
  }
  document.querySelector("#copy").hidden = pqWallet && !hashedRecipientsEnabled;
  document.querySelector("#wallet-miner").hidden = receiveOnly || pqWallet;
  for (const code of document.querySelectorAll("#setup p code, #account section p code")) {
    if (code.textContent === "wallet.pem" || code.textContent === "wallet-mldsa65.key") {
      code.textContent = data.wallet_file || "wallet.pem";
    }
  }
  document.querySelector("#setup").hidden = data.wallet_exists;
  document.querySelector("#restore").hidden = !data.needs_open;
  document.querySelector("#account").hidden = !data.address;
  legacyPending = Boolean(data.pending_transfer);
  if (!walletOpen || receiveOnly || legacyPending || (reviewedTransfer && reviewedTransfer.sender !== data.address)) {
    closeTransferReview();
  } else {
    renderTransferReview();
  }
  const progress = document.querySelector("#online-sync-progress");
  progress.hidden = data.network !== "online" || !data.address;
  if (!progress.hidden) {
    const height = data.sync_height ?? 0;
    const counts = data.sync_total == null ? "" : " · " + (data.sync_cursor ?? 0) + "/" + data.sync_total;
    const phase = {
      waiting: t("Menyiapkan sinkronisasi", "Preparing sync"),
      replaying: t("Memeriksa riwayat lokal", "Checking local history"),
      syncing: t("Sinkronisasi blok", "Synchronizing blocks"),
      retrying: t("Sinkronisasi tertunda; mencoba lagi otomatis", "Sync delayed; retrying automatically"),
      connected: t("Saldo diperbarui", "Balance updated")
    }[data.sync_state] || t("Menyiapkan sinkronisasi", "Preparing sync");
    progress.textContent = phase + " · " + t("tinggi ", "height ") + height + counts +
      (data.balance_verified === false && data.spendable_next_block_atoms != null ?
        " · " + t("Saldo terakhir tersimpan, sedang diperbarui", "Last saved balance; updating") : "");
  }
  if (!data.address) return;
  document.querySelector("#address").textContent = data.address;
  if (!pqWallet) document.querySelector("#miner-command").textContent = minerCommand(data);
  document.querySelector("#spendable").textContent =
    data.network === "online" ? (spendableAtoms == null ? t("Menghitung saldo pertama…", "Calculating initial balance…") : formatMsv(spendableAtoms)) : data.balance_verified === false ? "—" : formatMsv(spendableAtoms);
  document.querySelector("#transfer-reserve-row").hidden = !data.reserved_transfer_atoms;
  document.querySelector("#transfer-reserve").textContent = formatMsv(data.reserved_transfer_atoms || "0");
  document.querySelector("#immature").textContent = data.network === "online" ? (data.immature_atoms == null ? t("Menghitung…", "Calculating…") : formatMsv(data.immature_atoms)) : data.balance_verified === false ? "—" : formatMsv(data.immature_atoms);
  document.querySelector("#height").textContent = data.height ?? "—";
  showHistory(data);
  const block = document.querySelector("#block");
  if (data.last_block) {
    block.textContent = t("Blok terakhir ", "Latest block ") + data.last_block;
    block.hidden = false;
  }
  const pending = data.pending_transfer;
  document.querySelector("#pending").hidden = !pending;
  if (pending) {
    document.querySelector("#pending-text").textContent =
      transferDetails(pending) + " · " +
      t("Menunggu miner memasukkannya ke blok.", "Waiting for the miner to include it in a block.");
  }
  const receipt = document.querySelector("#receipt");
  if (pending) receipt.hidden = true;
  if (data.recipient_balance) {
    receipt.textContent = formatMessage(
      "Transfer {0} masuk ke blok {1}. Saldo penerima yang tersedia: {2}.",
      "Transfer of {0} recorded in block {1}. Available recipient balance: {2}.",
      formatMsv(data.confirmed_transfer.atoms), data.confirmed_transfer.height,
      formatMsv(data.recipient_balance.spendable_next_block_atoms)
    );
    receipt.hidden = false;
  }
}

let sessionExpired = false;

function showExpiredSession() {
  sessionExpired = true;
  updateTransferButtons();
  closeTransferReview();
  if (sendProgress.dataset.state === "checking") sendProgress.hidden = true;
  status.textContent = t("Sesi wallet sudah berakhir. Muat ulang halaman sebelum mengirim.",
                         "The wallet session has ended. Reload the page before sending.");
  document.querySelector("#session-recovery").hidden = false;
}

function walletError(message) {
  switch (message) {
    case "Wallet tidak bisa dibuka. Periksa kata sandi.":
      return t("Wallet tidak bisa dibuka. Periksa kata sandi.", "The wallet could not be opened. Check the password.");
    case "Wallet ML-DSA-65 tidak bisa dibuka. Periksa kata sandi dan dukungan cryptography.":
      return t("Wallet ML-DSA-65 tidak bisa dibuka. Periksa kata sandi dan dukungan cryptography.",
               "The ML-DSA-65 wallet could not be opened. Check the password and cryptography support.");
    case "Wallet sudah ada.":
      return t("Wallet sudah ada.", "The wallet already exists.");
    case "Data lokal tidak dapat dibaca atau disimpan.":
      return t("Data lokal tidak dapat dibaca atau disimpan.", "Local data could not be read or saved.");
    default:
      return message || t("Operasi gagal.", "Operation failed.");
  }
}

async function request(action, body, signal) {
  let response, data;
  try {
    response = await fetch("/api/" + action, {
      method: "POST",
      signal,
      headers: {"Content-Type": "application/json", "X-MAXSAVE-Session": token},
      body: JSON.stringify(body)
    });
    data = await response.json();
  } catch (cause) {
    const error = new Error(cause.message);
    error.responseUnavailable = true;
    throw error;
  }
  if (!response.ok) {
    const error = new Error(walletError(data.error));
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
let visibleSendJob = null;
let activeRequestId;
let reviewedTransfer = null;
const sendForm = document.querySelector("#send");
const sendButton = sendForm.querySelector("button");
const transferEntry = document.querySelector("#transfer-entry");
const confirmationForm = document.querySelector("#confirm-send");
const confirmationButton = confirmationForm.querySelector('button[type="submit"]');
const confirmationPassword = confirmationForm.elements.namedItem("password");
const sendProgress = document.querySelector("#send-progress");
const passwordStatus = document.querySelector("#password-status");
let passwordChanged = false;

function showPasswordChanged() {
  passwordStatus.textContent = t(
    "Kata sandi berhasil diganti. Gunakan kata sandi baru untuk transfer berikutnya.",
    "Password changed. Use the new password for your next transfer."
  );
}

function updateTransferButtons() {
  sendButton.disabled = confirmationButton.disabled = !transferReady || sendQueued || busy || sessionExpired;
}

function renderTransferReview() {
  transferEntry.hidden = legacyPending || Boolean(reviewedTransfer);
  confirmationForm.hidden = !reviewedTransfer;
  if (!reviewedTransfer) return;
  document.querySelector("#confirm-amount").textContent = formatMsv(reviewedTransfer.atoms);
  document.querySelector("#confirm-recipient").textContent = reviewedTransfer.recipient;
  document.querySelector("#confirm-network").textContent = document.querySelector("#network-label").textContent;
}

function closeTransferReview() {
  reviewedTransfer = null;
  confirmationForm.reset();
  renderTransferReview();
}

function requestId() {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}

function showSendNotice(state, message) {
  visibleSendJob = null;
  sendProgress.dataset.state = state;
  sendProgress.textContent = message;
  sendProgress.hidden = false;
}

function showSendJob(job, force = false) {
  const fingerprint = language.value + JSON.stringify(job || null);
  if (!force && fingerprint === lastSendJob) return;
  lastSendJob = fingerprint;
  sendQueued = job?.state === "queued";
  activeRequestId = sendQueued ? job.request_id : undefined;
  const reviewedRequest = reviewedTransfer?.requestId;
  const reviewWasAccepted = reviewedRequest && reviewedRequest === job?.request_id;
  if (reviewWasAccepted) sendForm.reset();
  if (reviewedTransfer && (sendQueued || reviewWasAccepted)) closeTransferReview();
  updateTransferButtons();
  sendProgress.hidden = !job;
  if (!job) {
    visibleSendJob = null;
    return;
  }

  let message;
  if (sendQueued) {
    message = job.stage === "miner" ?
      t("Transaksi sudah ditandatangani. Menunggu miner memasukkannya ke blok.",
        "Transaction signed. Waiting for the miner to include it in a block.") :
      t("Transfer masuk antrean. Wallet sedang menyiapkan tanda tangan.",
        "Transfer queued. The wallet is preparing the signature.");
  } else if (job.state === "succeeded") {
    message = t("Transfer berhasil disimpan di blok ", "Transfer saved in block ") + job.height + ".";
  } else if (job.state === "reorged") {
    message = t("Blok transfer keluar dari rantai aktif. Periksa riwayat sebelum mengirim ulang.",
                "The transfer block was removed from the active chain. Check the history before resending.");
  } else {
    message = t("Transfer gagal. ", "Transfer failed. ") + job.error;
  }
  const details = transferDetails(job);
  showSendNotice(job.state, details ? details + " · " + message : message);
  visibleSendJob = job;
}

async function requestWithDeadline(action, body, timeout) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    return await request(action, body, controller.signal);
  } finally {
    clearTimeout(timer);
  }
}

async function call(action, body) {
  if (busy || sessionExpired || (action === "send" && (sendQueued || !transferReady))) return;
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
    passwordChanged = false;
    passwordStatus.textContent = t("Memeriksa kata sandi…", "Checking the password…");
    passwordStatus.hidden = false;
  }
  status.textContent = action === "send" ? "" : t("Memproses…", "Working…");
  try {
    const data = action === "send" ? await requestWithDeadline("send-queue", body, 12000) : await request(action, body);
    if (action === "password") {
      passwordChanged = true;
      showPasswordChanged();
    } else if (action !== "send") {
      show(data);
    }
    if (action === "send") {
      if (data.wallet_status) show(data.wallet_status);
      sendForm.reset();
      closeTransferReview();
    }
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
        error.responseUnavailable ?
        t("Respons wallet terputus. Memeriksa antrean transfer…",
          "The wallet response was interrupted. Checking the transfer queue…") :
        t("Permintaan transfer gagal. ", "Transfer request failed. ") + error.message;
      showSendNotice(error.responseUnavailable ? "checking" : "failed", message);
    }
    if (error.sessionExpired) {
      showExpiredSession();
      return;
    }
    if (action === "password") passwordStatus.textContent = error.message;
    else if (action !== "send") status.textContent = error.message;
    if (action === "send" && !error.invalidPassword && !error.insufficientBalance) {
      try {
        const snapshot = await requestWithDeadline("send-status", {request_id: body.request_id}, 4000);
        if (snapshot.send_job?.request_id === body.request_id) {
          if (snapshot.wallet_status) show(snapshot.wallet_status);
          sendForm.reset();
          closeTransferReview();
          showSendJob(snapshot.send_job, true);
          return;
        }
      } catch (statusError) {
        if (statusError.sessionExpired) showExpiredSession();
      }
      if (error.responseUnavailable && !sessionExpired) {
        showSendNotice("unknown", t("Status transfer belum terkonfirmasi. Periksa antrean dan riwayat sebelum mencoba lagi.",
                                    "Transfer status is unconfirmed. Check the queue and history before trying again."));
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
    updateTransferButtons();
  }
}

function checkAmount(value) {
  if (spendableAtoms !== null && BigInt(value) > BigInt(spendableAtoms)) {
    throw new Error(insufficientBalance(spendableAtoms, value));
  }
}

sendForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (sessionExpired || busy || sendQueued || legacyPending || receiveOnly || !transferReady) return;
  const data = new FormData(sendForm);
  try {
    const recipient = data.get("recipient").trim().toLowerCase();
    const legacyAddress = /^[0-9a-f]{64}$/.test(recipient);
    const hashedAddress = hashedRecipientsEnabled && /^msv1[pz][qpzry9x8gf2tvdw0s3jn54khce6mua7l]{58}$/.test(recipient);
    if (!legacyAddress && !hashedAddress) {
      throw new Error(hashedRecipientsEnabled
        ? t("Masukkan alamat wallet penerima yang benar.", "Enter a valid recipient wallet address.")
        : t("Masukkan alamat wallet penerima yang benar (64 karakter).",
            "Enter a valid recipient wallet address (64 characters)."));
    }
    const atoms = msvToAtoms(data.get("msv"));
    checkAmount(atoms);
    reviewedTransfer = {recipient, atoms, sender: document.querySelector("#address").textContent};
  } catch (error) {
    showSendNotice("failed", error.message);
    return;
  }
  sendProgress.hidden = true;
  renderTransferReview();
  confirmationPassword.focus();
});

confirmationForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (sessionExpired || busy || sendQueued || !transferReady || !reviewedTransfer) return;
  const {recipient, atoms} = reviewedTransfer;
  const password = confirmationPassword.value;
  confirmationPassword.value = "";
  try {
    checkAmount(atoms);
    if (!password) {
      throw new Error(t("Masukkan kata sandi wallet pengirim.", "Enter the sender wallet password."));
    }
    reviewedTransfer.requestId = reviewedTransfer.requestId || requestId();
  } catch (error) {
    showSendNotice("failed", error.message);
    return;
  }
  call("send", {recipient, atoms, password, request_id: reviewedTransfer.requestId});
});

document.querySelector("#edit-transfer").addEventListener("click", () => {
  if (!reviewedTransfer) return;
  sendForm.elements.namedItem("recipient").value = reviewedTransfer.recipient;
  sendForm.elements.namedItem("msv").value = formatAmount(reviewedTransfer.atoms);
  closeTransferReview();
  sendForm.elements.namedItem("recipient").focus();
});

for (const form of forms) {
  if (form === sendForm || form === confirmationForm) continue;
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (sessionExpired || busy) return;
    const data = Object.fromEntries(new FormData(form));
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
  const amount = sendForm.elements.namedItem("msv");
  let atoms;
  if (amount.value) {
    try {
      atoms = msvToAtoms(amount.value, document.documentElement.lang);
    } catch {
      // Keep an unfinished amount available for editing.
    }
  }
  setLanguage(language.value);
  if (atoms) amount.value = formatAmount(atoms);
  if (visibleWallet) show(visibleWallet);
  if (visibleSendJob) showSendJob(visibleSendJob);
  if (passwordChanged) showPasswordChanged();
  try {
    localStorage.setItem("maxsave.wallet.language", language.value);
  } catch {
    // The choice still applies to the current tab.
  }
  if (sessionExpired) showExpiredSession();
  else call("status", {});
});
call("status", {});
setInterval(async () => {
  if (!sendQueued || checkingSend || sessionExpired) return;
  checkingSend = true;
  try {
    const requestAtStart = activeRequestId;
    const data = await request("send-status", requestAtStart ? {request_id: requestAtStart} : {});
    if (requestAtStart !== activeRequestId) return;
    if (data.send_job && (!requestAtStart || data.send_job.request_id === requestAtStart)) {
      if (data.send_job.state !== "queued") {
        revision++;
        if (data.wallet_status) show(data.wallet_status);
      }
      showSendJob(data.send_job);
    } else {
      sendQueued = false;
      activeRequestId = undefined;
      updateTransferButtons();
      showSendNotice("failed", t("Status antrean hilang. Periksa riwayat sebelum mengirim ulang.",
                                 "Queue status is unavailable. Check history before sending again."));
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
