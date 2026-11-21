"use strict";

const platformButtons = document.querySelectorAll("[data-platform]");
const status = document.querySelector("#status");
const addressField = document.querySelector("#address");
let platform = "posix";

function render() {
  const python = platform === "windows" ? ".\\.venv\\Scripts\\python.exe" : ".venv/bin/python";
  const create = platform === "windows" ? "py -3" : "python3";
  const candidate = addressField.value.trim();
  const valid = /^[a-f0-9]{64}$/.test(candidate);
  const address = valid ? candidate : "ALAMAT_WALLET";
  addressField.setAttribute("aria-invalid", String(Boolean(candidate) && !valid));
  document.querySelector("#address-help").textContent = candidate && !valid
    ? "Gunakan 64 karakter heksadesimal huruf kecil."
    : "Isi alamat untuk menyisipkannya ke perintah, atau ganti ALAMAT_WALLET di terminal.";
  document.querySelector("#install-command").textContent = [
    "git clone --branch prototype/first-mining-guide https://github.com/maxtradeadv/MAXSAVE.git",
    "cd MAXSAVE",
    create + " -m venv .venv",
    python + " -m pip install --only-binary=:all: -r requirements-local.txt"
  ].join("\n");
  document.querySelector("#wallet-command").textContent = python + " -m maxsave.local wallet-create";
  document.querySelector("#mine-command").textContent = [
    python + " -m maxsave.local mine " + address,
    python + " -m maxsave.local mine " + address + " --blocks 3",
    python + " -m maxsave.local balance " + address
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
addressField.addEventListener("input", render);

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
