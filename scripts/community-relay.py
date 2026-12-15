"""Start an opt-in public community relay from an installed MAXSAVE checkout."""
from pathlib import Path
import os
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "engine-v2")]


def main():
    if sys.version_info < (3, 12) or platform.machine().lower() not in ("amd64", "x86_64"):
        raise SystemExit("Requires Python 3.12+ and x64.")
    from peer_funnel import tailscale_binary, tailscale_state
    from maxsave.online_wallet import ensure_native, native_path
    from maxsave.hashed_spend import ensure_ml_dsa_backend
    binary = tailscale_binary()
    if tailscale_state(binary, "status").get("BackendState") != "Running":
        raise SystemExit("Connect Tailscale first.")
    config = tailscale_state(binary, "serve", "status")
    routes = [config, *(config.get("Foreground") or {}).values()]
    for port in ("8443", "10000", "443"):
        if all(port not in (r.get("TCP") or {}) and
               not any(key.endswith(":" + port) for key in (r.get("Web") or {}))
               for r in routes):
            break
    else:
        raise SystemExit("No free Funnel port. Existing routes unchanged.")
    ensure_ml_dsa_backend()
    ensure_native()
    args = [sys.executable, "-B", str(ROOT/"engine-v2/peer_daemon.py"),
        "--native", str(native_path()), "--data-dir", str(Path.home()/".maxsave-public-relay"),
        "--port", "18449", "--secure-resume", "--publish-funnel", "--funnel-port", port]
    if os.name == "nt":
        try:
            sys.exit(subprocess.call(args))
        except KeyboardInterrupt:
            sys.exit(130)
    os.execv(sys.executable, args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
