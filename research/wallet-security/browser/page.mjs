import {verifyStagingArchive} from "./archive.mjs";

const button = document.querySelector("#verify");
const result = document.querySelector("#result");

button.addEventListener("click", async () => {
  button.disabled = true;
  result.textContent = "Memeriksa blok dan tanda tangan…";
  try {
    if (!isSecureContext) throw new Error("Buka halaman melalui HTTPS.");
    const report = await verifyStagingArchive(async path => {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 10000);
      try {
        const response = await fetch("/api/v2/" + path, {cache: "no-store", signal: controller.signal});
        if (!response.ok) throw new Error("Peer mengembalikan HTTP " + response.status);
        return await response.json();
      } finally {
        clearTimeout(timer);
      }
    });
    result.textContent = JSON.stringify(report, null, 2);
  } catch (error) {
    result.textContent = "Uji gagal: " + error.message;
  } finally {
    button.disabled = false;
  }
});
