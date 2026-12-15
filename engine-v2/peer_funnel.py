"""Opt-in HTTPS publication for a loopback-only MAXSAVE peer."""
import json
import os
from contextlib import contextmanager
from pathlib import Path
import shutil
import subprocess
import time
from threading import Event, Thread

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
def _session(local_port, https_port, expected=None, stop=None):
    if https_port not in FUNNEL_PORTS or not 1024 <= local_port <= 65535:
        raise ValueError("invalid relay port")
    binary = tailscale_binary()
    status = tailscale_state(binary, "status")
    host = (status.get("Self") or {}).get("DNSName", "").rstrip(".")
    if status.get("BackendState") != "Running" or not host.endswith(".ts.net"):
        raise RuntimeError("Hubungkan Tailscale sebelum menerbitkan relay.")
    url = public_peer_url(f"https://{host}:{https_port}/api/v2/")
    if expected and url != expected:
        raise RuntimeError("Tailscale identity changed")
    address = f"{host}:{https_port}"
    target = f"http://127.0.0.1:{local_port}"
    def healthy():
        if child.poll() is not None:
            return False
        config = tailscale_state(binary, "serve", "status")
        return any((entry.get("AllowFunnel") or {}).get(address)
                   and (entry.get("Web") or {}).get(address, {}).get("Handlers", {})
                   .get("/", {}).get("Proxy") == target
                   for entry in [config, *(config.get("Foreground") or {}).values()])

    config = tailscale_state(binary, "serve", "status")
    active = [config, *(config.get("Foreground") or {}).values()]
    if any(str(https_port) in (entry.get("TCP") or {}) or address in (entry.get("Web") or {}) for entry in active):
        raise RuntimeError(f"Port Tailscale {https_port} sudah dipakai. Pilih port Funnel lain.")

    # A foreground Funnel is bound to this process. Existing Serve and Funnel
    # routes are left alone, including on keyboard interruption.
    child = subprocess.Popen([binary, "funnel", f"--https={https_port}", target],
                             stdin=subprocess.DEVNULL)
    try:
        for _ in range(10):
            if child.poll() is not None:
                raise RuntimeError("Tailscale Funnel berhenti. Periksa izin Funnel pada tailnet.")
            if healthy():
                break
            if stop is None:
                time.sleep(1)
            elif stop.wait(1):
                raise RuntimeError("Stopping Funnel")
        else:
            raise RuntimeError("Tailscale Funnel belum menerbitkan rute. Periksa izin pada tailnet.")
        yield url, healthy
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def _supervise(local_port, https_port, stop, online, initial, url, healthy):
    session = initial
    delay = 5
    try:
        while not stop.wait(10):
            try:
                if healthy():
                    delay = 5
                    continue
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            online.clear()
            print("Funnel disconnected · local relay continues", flush=True)
            session.__exit__(None, None, None)
            session = None
            while not stop.wait(delay):
                candidate = _session(local_port, https_port, expected=url, stop=stop)
                try:
                    _, healthy = candidate.__enter__()
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                    delay = min(120, delay * 2)
                    print(f"Funnel unavailable · {exc} · retry in {delay}s", flush=True)
                    continue
                session = candidate
                online.set()
                print(f"Funnel recovered · {url}", flush=True)
                break
    finally:
        online.clear()
        if session is not None:
            session.__exit__(None, None, None)


@contextmanager
def publish_funnel(local_port, https_port, online=None):
    # Hand ownership of the foreground child to a single supervisor. Never
    # stop a background route or restart on a different Tailscale hostname.
    stop = Event()
    if online is None:
        online = Event()
    initial = _session(local_port, https_port)
    url, healthy = initial.__enter__()
    online.set()
    worker = Thread(target=_supervise, args=(local_port, https_port, stop, online,
                    initial, url, healthy), daemon=True)
    try:
        worker.start()
    except BaseException:
        initial.__exit__(None, None, None)
        raise
    try:
        yield url
    finally:
        stop.set()
        worker.join()
