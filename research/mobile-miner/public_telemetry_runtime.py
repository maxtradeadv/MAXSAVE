"""Optional desktop telemetry and local device claims; no wallet secrets or bearer token."""
from contextvars import ContextVar
import importlib.util
import hashlib
import bisect
import os
import platform
import subprocess
from pathlib import Path

mesh_monitor_opt_in = ContextVar("mesh_monitor_opt_in", default=None)
PUBLIC_RELAYS = ["https://mobile.maxsave.workers.dev"]
HERE = Path(__file__).resolve().parent

def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Telemetry module unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def device_label():
    configured = os.environ.get("MAXSAVE_TELEMETRY_DEVICE", "")
    allowed = {"iMac", "MacBook", "macOS", "Windows", "Linux", "Android", "iPhone", "iPad", "iOS", "Other"}
    if configured in allowed:
        return configured
    system = platform.system()
    if system == "Darwin":
        try:
            model = subprocess.run(["/usr/sbin/sysctl","-n","hw.model"],capture_output=True,text=True,timeout=1,check=True).stdout.strip()
            if model.startswith("iMac"):
                return "iMac"
            if model.startswith("MacBook"):
                return "MacBook"
        except (OSError,subprocess.SubprocessError):
            pass
        return "macOS"
    return {"Windows":"Windows", "Linux":"Linux"}.get(system, "Other")

def monitor_origins(values):
    if not values:
        return tuple(PUBLIC_RELAYS)
    protocol = _load("maxsave_public_telemetry", HERE / "public-telemetry.py")
    if not isinstance(values, list) or len(values) > 256:
        raise ValueError("invalid monitor directory")
    origins = [protocol.relay_seeds([value])[0] for value in values]
    if len(set(origins)) != len(origins):
        raise ValueError("invalid monitor origins")
    return tuple(origins)


def relay_ring(origins):
    # Virtual nodes keep placement stable when the operator list changes.
    return sorted((hashlib.sha256(f"{origin}/{i}".encode()).digest(), origin)
                  for origin in origins for i in range(128))


def nearest_origins(ring, identity):
    if not ring:
        raise ValueError("empty monitor ring")
    index = bisect.bisect_left(ring, (identity,))
    chosen = []
    for offset in range(len(ring)):
        origin = ring[(index + offset) % len(ring)][1]
        if origin not in chosen:
            chosen.append(origin)
            if len(chosen) == 4:
                break
    return chosen


def create_reporter(data_dir, *, allow_cloudflare=True, wallet=None):
    # Explicit peer-only mining must never silently contact Cloudflare for telemetry.
    if not allow_cloudflare and not mesh_monitor_opt_in.get():
        return None
    protocol = _load("maxsave_public_telemetry", HERE / "public-telemetry.py")
    transport_module = _load("maxsave_public_telemetry_https", HERE / "public-telemetry-https.py")
    key = protocol.identity(Path(data_dir) / "public-telemetry-ed25519.key")
    seeds = list(mesh_monitor_opt_in.get() or PUBLIC_RELAYS)
    if len(seeds) > 4:
        seeds = nearest_origins(relay_ring(seeds), key.public_key().public_bytes_raw())
    transport = transport_module.PublicHTTPS(seeds)
    return protocol.DesktopReporter(key, seeds, transport, device=device_label(), wallet=wallet)


class LocalClaimRecorder:
    """Persist accepted local block identities, independent of hashrate expiry."""
    def __init__(self,data_dir):
        import sqlite3
        directory=Path(data_dir)
        self.history=_load("maxsave_local_claim_history",HERE/"public-telemetry-history.py")
        self.key=self.history.p.identity(directory/"public-telemetry-ed25519.key")
        self.db=sqlite3.connect(directory/"public-device-history.sqlite3",timeout=0.25)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS claims(block_id TEXT,identity TEXT,envelope BLOB,PRIMARY KEY(block_id,identity)) WITHOUT ROWID")
        self.db.commit()
    def record(self,block_id,address):
        import json
        envelope=self.history.sign_block_claim(self.key,block_id,address)
        with self.db:
            return self.db.execute("INSERT OR IGNORE INTO claims VALUES(?,?,?)",(block_id,envelope["report"]["identity"],
                json.dumps(envelope,separators=(",",":")).encode("ascii"))).rowcount==1
    def close(self):
        self.db.close()
