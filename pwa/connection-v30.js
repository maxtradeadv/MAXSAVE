"use strict";

const connection = document.querySelector("#connection");
const networkId = "c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389";
let connectionRequest;
let nextCheck = 0;

function showConnection(online) {
  connection.dataset.online = String(online);
  connection.textContent = online ? "ON" : "OFF";
}

async function healthy(url, request, deadline) {
  const probe = new AbortController();
  const cancel = () => probe.abort();
  request.signal.addEventListener("abort", cancel);
  const timer = setTimeout(cancel, deadline);
  try {
    const response = await fetch(url, {
      credentials: "omit", cache: "no-store", redirect: "error", signal: probe.signal
    });
    if (!response.ok) return false;
    const state = await response.json();
    return state.genesis === networkId && state.database_ok === true && state.emission_version === 4;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
    request.signal.removeEventListener("abort", cancel);
  }
}

async function checkConnection() {
  if (!navigator.onLine) {
    connectionRequest?.abort();
    connectionRequest = undefined;
    nextCheck = 0;
    showConnection(false);
    return;
  }
  if (document.hidden || connectionRequest || Date.now() < nextCheck) return;
  const request = new AbortController();
  connectionRequest = request;
  let online = await healthy("/api/v2/status", request, 4500);
  if (!online && !request.signal.aborted) {
    online = await healthy("https://mobile.maxsave.workers.dev/backup/api/v2/status", request, 9500);
  }
  if (connectionRequest !== request) return;
  connectionRequest = undefined;
  nextCheck = Date.now() + (online ? 300000 : 60000);
  showConnection(online);
}

for (const event of ["offline","online","pageshow"]) window.addEventListener(event, checkConnection);
document.addEventListener("visibilitychange", checkConnection);
setInterval(checkConnection, 30000);
checkConnection();
