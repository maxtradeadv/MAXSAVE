"""Stage the Safari trial dashboard and serve it on loopback for Tailscale Serve."""
import argparse
from functools import partial
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
# Assets from the official Mobile Worker checked for this trial.
ASSETS = {
    "mobile-probe.js": "3c7f8406fe623b74505920e3424f5b5aa5c6755e6b8432303bcdbe1085aa876e",
    "mobile-probe.wasm": "cf9496194dcf72495cd52401e0215de9dbc149d8b8cc770525d1f907175d6fbe",
    "online-wallet-policy.mjs": "807e46fa1fee931d09d70a3e478da5063459b0e251b9229d8da7855149c71f11",
    "RandomX-LICENSE": "7d85758a95990168395d0940b2a103b6be0c2eba3995f00cbb59d23a86c2214e",
    "SoftFloat-LICENSE": "145ea96b4a4a04a1a7738d2a2bf9e830f861971e69606187b018d9e8fc0b95c7",
    "icon-180.png": "a9d3f3a4eccd345dc703e0b7e8e45f23266b45a52e509c42c00a22d30370358b",
}


def prepare(directory, gateways):
    compiled = directory / "compiled"
    compiled.mkdir()
    for name, digest in ASSETS.items():
        asset = compiled / name
        subprocess.run(["curl", "--fail", "--silent", "--show-error", "--max-time", "20",
                        "--max-filesize", "2097152", "--output", str(asset),
                        "https://mobile.maxsave.workers.dev/" + name], check=True)
        if sha256(asset.read_bytes()).hexdigest() != digest:
            raise ValueError("Official asset changed: " + name)
    site = directory / "site"
    command = [sys.executable, str(ROOT / "research/mobile-miner/package-mesh.py"),
               "--compiled", str(compiled), "--output", str(site), "--rtc-audit"]
    for gateway in gateways:
        command.extend(("--gateway", gateway, "--operator", "maxsave"))
    subprocess.run(command, check=True)
    # A separate page skips the cached dashboard navigation while retaining
    # the trial's own module URLs and security headers.
    dashboard = (site / "index.html").read_text(encoding="utf8")
    scripts = '<script type="module" src="online-miner.mjs"></script><script src="offline-register.js"></script>'
    if scripts not in dashboard:
        raise ValueError("Unexpected trial dashboard entry point")
    (site / "safari-check.html").write_text(
        dashboard.replace(scripts, '<script src="safari-check.js"></script>'), encoding="utf8")
    (site / "safari-check.js").write_text("""var statusLine = document.getElementById("online-status");
var startButton = document.getElementById("online-start");
startButton.disabled = true;
statusLine.textContent = "Memuat modul miner di Safari...";
import("./online-miner.mjs?safari-check=1").then(function () {
 if (!window.isSecureContext || !window.crypto || !window.crypto.subtle) {
  statusLine.textContent = "Safari tidak menyediakan Web Crypto. Periksa HTTPS dan sertifikat.";
  return;
 }
 if (typeof startButton.onclick !== "function") {
  statusLine.textContent = "Modul termuat tanpa handler Start.";
  return;
 }
 startButton.disabled = false;
 statusLine.textContent = "Siap · modul miner termuat";
}).catch(function (error) {
 statusLine.textContent = "Gagal memuat modul miner · " + (error.message || String(error));
});
""", encoding="utf8")
    return site


def load_headers(site):
    routes = {}
    for line in (site / "_headers").read_text(encoding="utf8").splitlines():
        if line.startswith("/"):
            route = line.strip()
            routes[route] = []
        elif line.strip():
            routes[route].append(line.strip().split(": ", 1))
    return routes


class Handler(SimpleHTTPRequestHandler):
    extensions_map = dict(SimpleHTTPRequestHandler.extensions_map, **{
        ".mjs": "text/javascript", ".js": "text/javascript",
        ".wasm": "application/wasm", ".webmanifest": "application/manifest+json",
    })

    def end_headers(self):
        path = urlsplit(self.path).path
        if path in ("/index.html", "/safari-check.html"):
            path = "/"
        for route, headers in self.server.trial_headers.items():
            if path == route or route.endswith("/*") and path.startswith(route[:-1]):
                for key, value in headers:
                    self.send_header(key, value)
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway", action="append", required=True)
    args = parser.parse_args()
    if len(args.gateway) != 2:
        parser.error("Supply the staging primary and fallback HTTPS gateway origins")
    with TemporaryDirectory(prefix="msv-safari-trial-") as tmp:
        site = prepare(Path(tmp), args.gateway)
        handler = partial(Handler, directory=str(site))
        with ThreadingHTTPServer(("127.0.0.1", 18451), handler) as server:
            server.trial_headers = load_headers(site)
            print("Trial site ready on 127.0.0.1:18451", flush=True)
            server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
