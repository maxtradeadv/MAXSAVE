"""Start an opt-in public community relay from an installed MAXSAVE checkout."""
import argparse
from pathlib import Path
from threading import Thread
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "engine-v2")]


def funnel():
    from peer_funnel import tailscale_binary, tailscale_state
    from scripts.relay_readiness import endpoint
    binary = tailscale_binary()
    state = tailscale_state(binary, "status")
    if state.get("BackendState") != "Running":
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
    host = (state.get("Self") or {}).get("DNSName", "").rstrip(".")
    if not host.endswith(".ts.net"):
        raise RuntimeError("Missing Tailscale DNS name")
    url = endpoint(f"https://{host}:{port}/api/v2/")
    return url, port


def main():
    if sys.version_info < (3, 12) or platform.machine().lower() not in ("amd64", "x86_64"):
        raise SystemExit("Requires Python 3.12+ and x64.")
    from scripts.relay_readiness import endpoint, startup
    from maxsave.online_wallet import ensure_native, native_path
    from maxsave.hashed_spend import ensure_ml_dsa_backend
    import peer_daemon

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proxy-url", type=endpoint, help="existing HTTPS reverse proxy to local port 18449")
    parser.add_argument("--peer-seeds", type=Path, help="operator-managed upstream JSON file")
    options = parser.parse_args()
    if options.proxy_url:
        url = options.proxy_url
        publication = ["--discover-peers"]
    else:
        url, port = funnel()
        publication = ["--publish-funnel", "--funnel-port", port]
    ensure_ml_dsa_backend()
    ensure_native()
    args = [str(ROOT/"engine-v2/peer_daemon.py"),
            "--native", str(native_path()), "--data-dir", str(Path.home()/".maxsave-public-relay"),
            "--port", "18449", "--secure-resume", *publication]
    if options.peer_seeds:
        args.extend(["--peer-seeds", str(options.peer_seeds)])
    print("Engine checked. Verify from another network after synchronization:", flush=True)
    print(f"python -B scripts/relay_readiness.py {url} --witness {peer_daemon.PUBLIC_BACKUP_URL}",
          flush=True)
    # Keep the daemon in the foreground so it owns Ctrl+C and Funnel cleanup.
    sys.argv = args
    Thread(target=startup, args=(url, bool(options.proxy_url)), daemon=True).start()
    peer_daemon.main()


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
