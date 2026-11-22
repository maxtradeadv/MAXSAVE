"use strict";

const platformButtons = document.querySelectorAll("[data-platform]");
const status = document.querySelector("#status");
let platform = "posix";

function render() {
  const python = platform === "windows" ? ".\\.venv\\Scripts\\python.exe" : ".venv/bin/python";
  const create = platform === "windows" ? "py -3" : "python3";
  document.querySelector("#install-command").textContent = [
    "git clone --branch prototype/queue-wallet-transfers https://github.com/maxtradeadv/MAXSAVE.git",
    "cd MAXSAVE",
    create + " -m venv .venv",
    python + " -m pip install --upgrade pip",
    python + " -m pip install --only-binary=:all: -r requirements-local.txt"
  ].join("\n");
  document.querySelector("#wallet-app-command").textContent = python + " -m maxsave.wallet_ui";
  document.querySelector("#wallet-command").textContent = python + " -m maxsave.local wallet-create";
  document.querySelector("#mine-command").textContent = [
    python + " -m maxsave.local mine",
    python + " -m maxsave.local mine --blocks 3",
    python + " -m maxsave.local balance"
  ].join("\n");
  document.querySelector("#send-command").textContent = [
    python + " -m maxsave.local send ALAMAT_PENERIMA 1",
    python + " -m maxsave.local mine",
    python + " -m maxsave.local balance ALAMAT_PENERIMA"
  ].join("\n");
  const store = platform === "windows" ? "$env:USERPROFILE\\.maxsave-local\\blocks.sqlite3" : "~/.maxsave-local/blocks.sqlite3";
  document.querySelector("#lan-receive").textContent = python + " -m maxsave.node --store " + store + " --bind IP_MACBOOK --port 18765";
  document.querySelector("#lan-send").textContent = python + " -m maxsave.local chain-push IP_MACBOOK 18765";
  const desktop = platform === "windows" ? "$env:USERPROFILE\\Desktop\\maxsave-trial.msv" : "~/Desktop/maxsave-trial.msv";
  const downloads = platform === "windows" ? "$env:USERPROFILE\\Downloads\\maxsave-trial.msv" : "~/Downloads/maxsave-trial.msv";
  document.querySelector("#export-command").textContent = python + " -m maxsave.local chain-export " + desktop;
  document.querySelector("#import-command").textContent = python + " -m maxsave.local chain-import " + downloads;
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
      status.textContent = "Perintah disalin.";
    } catch {
      status.textContent = "Salin perintah secara manual dari kotak kode.";
    }
  });
}

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("./sw.js").catch(() => {
    status.textContent = "Panduan tetap bisa dibaca. Penyimpanan offline belum aktif.";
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
