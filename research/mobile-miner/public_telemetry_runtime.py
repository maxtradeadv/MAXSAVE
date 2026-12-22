"""Optional desktop telemetry and local device claims; no wallet secrets or bearer token."""
from contextvars import ContextVar
import importlib.util
import os
import platform
import subprocess
from pathlib import Path

mesh_monitor_opt_in = ContextVar("mesh_monitor_opt_in", default=False)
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

def create_reporter(data_dir, *, allow_cloudflare=True, wallet=None):
    # Explicit peer-only mining must never silently contact Cloudflare for telemetry.
    if not allow_cloudflare and not mesh_monitor_opt_in.get():
        return None
    protocol = _load("maxsave_public_telemetry", HERE / "public-telemetry.py")
    transport_module = _load("maxsave_public_telemetry_https", HERE / "public-telemetry-https.py")
    key = protocol.identity(Path(data_dir) / "public-telemetry-ed25519.key")
    transport = transport_module.PublicHTTPS(PUBLIC_RELAYS)
    return protocol.DesktopReporter(key, PUBLIC_RELAYS, transport, device=device_label(), wallet=wallet)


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
