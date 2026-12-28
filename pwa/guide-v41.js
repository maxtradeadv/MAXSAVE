"use strict";

const platformButtons = document.querySelectorAll("[data-platform]");
const status = document.querySelector("#status");
let platform = /Win/i.test(navigator.userAgentData?.platform || navigator.platform || "") ? "windows" : "posix";
const language = document.querySelector("#language");
const localized = Array.from(document.querySelectorAll("[data-message]"), element => ({
  element,
  original: Array.from(element.childNodes, node => node.cloneNode(true))
}));
const localizedAttributes = ["aria-label", "alt"].flatMap(attribute =>
  Array.from(document.querySelectorAll(`[data-message-${attribute}]`), element => ({
    element, attribute, key: element.getAttribute(`data-message-${attribute}`),
    original: element.getAttribute(attribute)
  }))
);

function message(key, fallback) {
  return messages[key]?.[languages.indexOf(language.value)] ?? fallback;
}

function localizedNodes(translation, original) {
  if (translation === null) return original.map(node => node.cloneNode(true));
  const slots = original.filter(node => node.nodeType === Node.ELEMENT_NODE);
  return translation.split(/\{(\d+)\}/).map((part, index) => {
    if (index % 2 === 0) return part;
    const node = slots[Number(part)].cloneNode(true);
    if (node.dataset.inlineMessage) node.textContent = message(node.dataset.inlineMessage, node.textContent);
    return node;
  });
}

function setLanguage(value) {
  language.value = languages.includes(value) ? value : "id";
  document.documentElement.lang = language.value;
  document.documentElement.dir = language.value === "ar" ? "rtl" : "ltr";
  const title = message("title", "Koin untuk semua").replace("{0}", " ").replace("{1}", "");
  document.title = "MAXSAVE (MSV) — " + title;
  for (const {element, original} of localized) {
    element.replaceChildren(...localizedNodes(message(element.dataset.message, null), original));
  }
  for (const {element, attribute, key, original} of localizedAttributes) {
    element.setAttribute(attribute, message(key, original));
  }
  status.textContent = "";
}

try {
  setLanguage(localStorage.getItem("maxsave.pwa.language"));
} catch {
  setLanguage("id");
}
language.addEventListener("change", () => {
  setLanguage(language.value);
  try {
    localStorage.setItem("maxsave.pwa.language", language.value);
  } catch {
    // Keep the current choice for this page.
  }
});

function render() {
  for (const option of platformButtons) option.setAttribute("aria-pressed", String(option.dataset.platform === platform));
  for (const panel of document.querySelectorAll("[data-os-panel]")) panel.hidden = panel.dataset.osPanel !== platform;
  const windows = platform === "windows";
  const python = windows ? ".\\.venv\\Scripts\\python.exe" : ".venv/bin/python";
  document.querySelector("#exchange-tests").textContent = python + " -m unittest discover -s research/exchange -v";
  document.querySelector("#exchange-nodes").textContent = python + " -I -u research/exchange/two_nodes.py";
  document.querySelector("#mobile-kit-package").textContent = python +
    " research/mobile-miner/package-mesh.py --compiled ./mobile-preview --output ./mobile-kit-site" +
    " --gateway https://relay-a.example --operator tim_a --gateway https://relay-b.example --operator tim_b" +
    " --session-mib 64";
  document.querySelector("#backfill-check").textContent = python + ' -I scripts/relay_backfill.py --port 18449 --journal "~/.maxsave-public-relay/v2.sqlite3"';
  const create = windows ? "py -3" : "python3";
  const engine = windows ? ".\\maxsave-rx-light.exe" : "./maxsave-rx-light";
  document.querySelector("#install-command").textContent = [
    "git clone https://github.com/maxtradeadv/MAXSAVE.git",
    "cd MAXSAVE",
    create + " -m venv .venv",
    python + " -m pip install --upgrade pip",
    python + " -m pip install --only-binary=:all: -r requirements-online.txt"
  ].join("\n");
  document.querySelector("#update-command").textContent = [
    "git fetch origin",
    "git switch main",
    "git pull --ff-only origin main",
    python + " -m pip install --upgrade pip",
    python + " -m pip install --only-binary=:all: -r requirements-online.txt"
  ].join("\n");
  document.querySelector("#wallet-app-command").textContent = python + " -m maxsave.online --open";
  document.querySelector("#wallet-command").textContent = python + " -m maxsave.online --open";
  document.querySelector("#mine-command").textContent = python + " -m maxsave.online --mine ALAMAT_WALLET";
  document.querySelector("#community-relay-command").textContent = [
    python + ' -c "from maxsave.online_wallet import ensure_native; ensure_native()"',
    python + " engine-v2/peer_daemon.py --native " + engine + " --data-dir ./community-relay-data --port 18445 --peer https://coin.maxsave.workers.dev/api/v2/"
  ].join("\n");
  document.querySelector("#community-relay-verify").textContent = python + " engine-v2/verify_archive_bootstrap.py https://HOST_RELAY/api/v2/ --min-height TINGGI_BLOK";
  document.querySelector("#send-command").textContent = "";
}

for (const button of platformButtons) {
  button.addEventListener("click", () => {
    platform = button.dataset.platform;
    for (const option of platformButtons) {
      option.setAttribute("aria-pressed", String(option === button));
    }
    render();
  });
}

let copyTimer;
for (const button of document.querySelectorAll("[data-copy]")) {
  button.addEventListener("click", async () => {
    const text = document.getElementById(button.dataset.copy).textContent;
    try {
      await navigator.clipboard.writeText(text);
      clearTimeout(copyTimer);
      const notice = message("copied", "Perintah disalin.");
      status.textContent = notice;
      copyTimer = setTimeout(() => {
        if (status.textContent === notice) status.textContent = "";
      }, 2200);
    } catch {
      status.textContent = message("copyManual", "Salin perintah secara manual dari kotak kode.");
    }
  });
}

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("./sw.js").catch(() => {
    status.textContent = message("offlineError", "Panduan tetap bisa dibaca. Penyimpanan offline belum aktif.");
  });
}

const install = document.querySelector("#install-app");
let pendingInstall;
window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  pendingInstall = event;
  install.hidden = false;
});
install.addEventListener("click", async () => {
  if (!pendingInstall) return;
  const prompt = pendingInstall;
  pendingInstall = undefined;
  install.hidden = true;
  await prompt.prompt();
});
render();
