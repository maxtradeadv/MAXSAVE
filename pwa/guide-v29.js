"use strict";

const platformButtons = document.querySelectorAll("[data-platform]");
const status = document.querySelector("#status");
let platform = "posix";
const language = document.querySelector("#language");
const localized = Array.from(document.querySelectorAll("[data-message]"), element => ({
  element,
  original: Array.from(element.childNodes, node => node.cloneNode(true))
}));

function message(key, fallback) {
  return messages[key][languages.indexOf(language.value)] ?? fallback;
}

function setLanguage(value) {
  language.value = languages.includes(value) ? value : "id";
  document.documentElement.lang = language.value;
  document.documentElement.dir = language.value === "ar" ? "rtl" : "ltr";
  document.title = "MAXSAVE (MSV) — " + message("title", "Koin untuk semua");
  for (const {element, original} of localized) {
    const translation = message(element.dataset.message, null);
    if (translation === null) {
      element.replaceChildren(...original.map(node => node.cloneNode(true)));
    } else {
      element.textContent = translation;
    }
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
  const python = platform === "windows" ? ".\\.venv\\Scripts\\python.exe" : ".venv/bin/python";
  const create = platform === "windows" ? "py -3" : "python3";
  document.querySelector("#install-command").textContent = [
    "git clone --branch fix/online-readiness https://github.com/maxtradeadv/MAXSAVE.git",
    "cd MAXSAVE",
    create + " -m venv .venv",
    python + " -m pip install --upgrade pip",
    python + " -m pip install --only-binary=:all: -r requirements-local.txt"
  ].join("\n");
  document.querySelector("#update-command").textContent = [
    "git fetch origin",
    "git switch fix/online-readiness",
    "git merge --ff-only origin/fix/online-readiness",
    python + " -m pip install --upgrade pip",
    python + " -m pip install --only-binary=:all: -r requirements-local.txt"
  ].join("\n");
  document.querySelector("#wallet-app-command").textContent = python + " -m maxsave.wallet_ui --open-browser";
  document.querySelector("#discovery-command").textContent =
    python + ' -m maxsave.wallet_ui --network discovery --data-dir "FOLDER_DATA_DISCOVERY" --port 8767 --open-browser';
  document.querySelector("#wallet-command").textContent = python + " -m maxsave.local wallet-create";
  document.querySelector("#mine-command").textContent = python + " -m maxsave.local mine-cpu ALAMAT_WALLET";
  document.querySelector("#send-command").textContent = [
    python + " -m maxsave.local send ALAMAT_PENERIMA 1",
    python + " -m maxsave.local balance ALAMAT_PENERIMA"
  ].join("\n");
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

for (const button of document.querySelectorAll("[data-copy]")) {
  button.addEventListener("click", async () => {
    const text = document.getElementById(button.dataset.copy).textContent;
    try {
      await navigator.clipboard.writeText(text);
      status.textContent = message("copied", "Perintah disalin.");
    } catch {
      status.textContent = message("copyManual", "Salin perintah secara manual dari kotak kode.");
    }
  });
}

const walletPort = document.querySelector("#wallet-port");
const walletLink = document.querySelector("#open-wallet");
document.querySelector("#wallet-port-label").hidden = false;
walletPort.addEventListener("input", () => {
  if (walletPort.validity.valid) {
    walletLink.href = "http://127.0.0.1:" + walletPort.valueAsNumber + "/";
    walletLink.removeAttribute("aria-disabled");
  } else {
    walletLink.removeAttribute("href");
    walletLink.setAttribute("aria-disabled", "true");
  }
});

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
