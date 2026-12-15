"""Frozen desktop entry. No arguments opens the existing loopback wallet."""
import os
import sys
from pathlib import Path


def main():
    if not getattr(sys, "frozen", False):
        raise SystemExit("Use python -m maxsave.online in source checkouts")
    if os.name != "nt":
        os.umask(0o077)
    from maxsave.online_wallet import ensure_native, native_path
    from maxsave.hashed_spend import ensure_ml_dsa_backend
    from maxsave.online import main as online
    ensure_ml_dsa_backend()
    if sys.argv[1:] == ["--self-test"]:
        from chainstate_store import rules_fingerprint
        from public_telemetry_runtime import LocalClaimRecorder
        from tempfile import TemporaryDirectory
        from maxsave.wallet_ui import ROOT
        with TemporaryDirectory() as d:
            LocalClaimRecorder(Path(d)).close()
        (ROOT / "index.html").read_bytes()
        print("MAXSAVE desktop OK", rules_fingerprint(ensure_native()).hex())
        return 0
    if sys.argv[1:2] == ["relay"]:
        import peer_daemon
        if any("--native".startswith(x.split("=")[0]) for x in sys.argv[2:] if x.startswith("--")):
            raise SystemExit("The desktop engine is fixed")
        sys.argv[1:2] = ["--native", str(native_path())]
        if "--help" not in sys.argv:
            ensure_native()
        return peer_daemon.main()
    return online(sys.argv[1:] or ["--open"])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
