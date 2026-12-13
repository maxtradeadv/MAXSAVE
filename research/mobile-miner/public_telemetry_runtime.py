"""Automatic desktop telemetry adapter. No wallet address or bearer token."""
import importlib.util
import os
import platform
import subprocess
from pathlib import Path

PUBLIC_RELAYS = ["https://mobile.maxsave.workers.dev", "https://coin.maxsave.workers.dev"]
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
    if not allow_cloudflare:
        return None
    protocol = _load("maxsave_public_telemetry", HERE / "public-telemetry.py")
    transport_module = _load("maxsave_public_telemetry_https", HERE / "public-telemetry-https.py")
    key = protocol.identity(Path(data_dir) / "public-telemetry-ed25519.key")
    transport = transport_module.PublicHTTPS(PUBLIC_RELAYS)
    return protocol.DesktopReporter(key, PUBLIC_RELAYS, transport, device=device_label(), wallet=wallet)
