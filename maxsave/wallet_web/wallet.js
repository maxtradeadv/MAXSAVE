"use strict";

const token = document.querySelector('meta[name="maxsave-session"]').content;
const status = document.querySelector("#status");
const forms = document.querySelectorAll("form");
const atoms = (value) => value.replace(/\B(?=(\d{3})+(?!\d))/g, ".");

function show(data) {
  document.querySelector("#setup").hidden = data.wallet_exists;
  document.querySelector("#restore").hidden = !data.needs_open;
  document.querySelector("#account").hidden = !data.address;
  if (!data.address) return;
  document.querySelector("#address").textContent = data.address;
  document.querySelector("#spendable").textContent = atoms(data.spendable_next_block_atoms) + " atom";
  document.querySelector("#immature").textContent = atoms(data.immature_atoms) + " atom";
  document.querySelector("#height").textContent = data.height;
  const block = document.querySelector("#block");
  if (data.last_block) {
    block.textContent = "Blok terakhir " + data.last_block;
    block.hidden = false;
  }
  const receipt = document.querySelector("#receipt");
  if (data.recipient_balance) {
    receipt.textContent = "Transfer masuk ke blok " + data.height +
      ". Saldo penerima yang tersedia: " + atoms(data.recipient_balance.spendable_next_block_atoms) + " atom.";
    receipt.hidden = false;
  }
}

async function call(action, body) {
  for (const button of document.querySelectorAll("button")) button.disabled = true;
  status.textContent = "Memproses…";
  try {
    const response = await fetch("/api/" + action, {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-MAXSAVE-Session": token},
      body: JSON.stringify(body)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Operasi gagal.");
    if (action !== "password") show(data);
    status.textContent = {
      status: "", create: "Wallet tersimpan.", open: "Alamat wallet dipulihkan.",
      mine: data.blocks_mined + " blok tersimpan.", send: "Transfer tersimpan pada rantai lokal.",
      password: "Kata sandi diganti. Buat cadangan wallet baru."
    }[action];
  } catch (error) {
    status.textContent = error.message;
    if (action !== "status") {
      // A multi-block mining request may have committed a prefix before failing.
      try {
        const response = await fetch("/api/status", {
          method: "POST",
          headers: {"Content-Type": "application/json", "X-MAXSAVE-Session": token},
          body: "{}"
        });
        if (response.ok) show(await response.json());
      } catch {
        // Keep the original diagnostic visible.
      }
    }
  } finally {
    for (const button of document.querySelectorAll("button")) button.disabled = false;
  }
}

for (const form of forms) {
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    if (data.blocks !== undefined) data.blocks = Number(data.blocks);
    for (const field of form.querySelectorAll('input[type="password"]')) field.value = "";
    call(form.id, data);
  });
}
document.querySelector("#copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(document.querySelector("#address").textContent);
    status.textContent = "Alamat disalin.";
  } catch {
    status.textContent = "Salin alamat langsung dari layar.";
  }
});
call("status", {});
