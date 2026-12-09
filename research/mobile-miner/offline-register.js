if (window.isSecureContext && navigator.serviceWorker) {
 navigator.serviceWorker.register("./offline-sw.js").catch(console.error);
}
