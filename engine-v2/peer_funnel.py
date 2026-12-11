"""Opt-in HTTPS publication for a loopback-only MAXSAVE peer."""
import json
import os
from contextlib import contextmanager
from pathlib import Path
import shutil
import subprocess
import time

from peer_discovery import public_peer_url

FUNNEL_PORTS = (443, 8443, 10000)


def tailscale_binary():
    existing = shutil.which("tailscale")
    if existing:
        return existing
    for path in (
        Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale"),
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe",
    ):
        if path.is_file():
            return str(path)
    raise RuntimeError("Tailscale belum terpasang atau belum tersedia di PATH.")


def tailscale_state(binary, *args):
    raw = subprocess.check_output([binary, *args, "--json"], timeout=5)
    return json.loads(raw) or {}


@contextmanager
def publish_funnel(local_port, https_port):
    if https_port not in FUNNEL_PORTS or not 1024 <= local_port <= 65535:
        raise ValueError("invalid relay port")
    binary = tailscale_binary()
    status = tailscale_state(binary, "status")
    host = status.get("Self", {}).get("DNSName", "").rstrip(".")
    if status.get("BackendState") != "Running" or not host.endswith(".ts.net"):
        raise RuntimeError("Hubungkan Tailscale sebelum menerbitkan relay.")
    url = public_peer_url(f"https://{host}:{https_port}/api/v2/")
    address = f"{host}:{https_port}"
    target = f"http://127.0.0.1:{local_port}"
    config = tailscale_state(binary, "serve", "status")
    active = [config, *config.get("Foreground", {}).values()]
    if any(str(https_port) in entry.get("TCP", {}) or address in entry.get("Web", {}) for entry in active):
        raise RuntimeError(f"Port Tailscale {https_port} sudah dipakai. Pilih port Funnel lain.")

    # A foreground Funnel is bound to this process. Existing Serve and Funnel
    # routes are left alone, including on keyboard interruption.
    child = subprocess.Popen([binary, "funnel", f"--https={https_port}", target],
                             stdin=subprocess.DEVNULL)
    try:
        for _ in range(10):
            if child.poll() is not None:
                raise RuntimeError("Tailscale Funnel berhenti. Periksa izin Funnel pada tailnet.")
            config = tailscale_state(binary, "serve", "status")
            foreground = config.get("Foreground", {})
            states = [config, *foreground.values()]
            if any(entry.get("AllowFunnel", {}).get(address)
                   and entry.get("Web", {}).get(address, {}).get("Handlers", {})
                   .get("/", {}).get("Proxy") == target for entry in states):
                break
            time.sleep(1)
        else:
            raise RuntimeError("Tailscale Funnel belum menerbitkan rute. Periksa izin pada tailnet.")
        yield url
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
