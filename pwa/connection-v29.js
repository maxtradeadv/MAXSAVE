"use strict";

const connection = document.querySelector("#connection");
let connectionRequest;

function showConnection(online) {
  const label = online ? "ON" : "OFF";
  if (connection.textContent === label) return;
  connection.dataset.online = String(online);
  connection.textContent = label;
}

async function checkConnection() {
  if (!navigator.onLine) {
    connectionRequest?.abort();
    connectionRequest = undefined;
    showConnection(false);
    return;
  }
  if (connectionRequest) return;

  const request = new AbortController();
  connectionRequest = request;
  const timeout = setTimeout(() => request.abort(), 2500);
  let online = false;
  try {
    const response = await fetch("./manifest.webmanifest", {
      method: "HEAD",
      cache: "no-store",
      signal: request.signal
    });
    online = response.ok;
  } catch {
    // The browser can report a network connection even when the site is unreachable.
  } finally {
    clearTimeout(timeout);
  }
  if (connectionRequest !== request) return;
  connectionRequest = undefined;
  showConnection(online);
}

window.addEventListener("offline", checkConnection);
window.addEventListener("online", checkConnection);
window.addEventListener("pageshow", checkConnection);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) checkConnection();
});
setInterval(() => {
  if (!document.hidden) checkConnection();
}, 15000);
