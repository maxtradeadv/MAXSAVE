"""Exercise #157 migration on a private temporary copy. Never restart launchd."""
import os
import plistlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    os.umask(0o077)
    plist = Path.home() / "Library/LaunchAgents/org.maxsave.community-relay.plist"
    args = plistlib.loads(plist.read_bytes())["ProgramArguments"]
    old = next(Path(arg).resolve(strict=True).parents[1] for arg in args if arg.endswith("/peer_daemon.py"))
    data = Path(args[args.index("--data-dir") + 1]).resolve(strict=True)
    native = Path(args[args.index("--native") + 1]).resolve(strict=True)
    if "--secure-resume" not in args:
        raise SystemExit("Secure resume inactive. Existing relay left running.")
    source = (data / "v2.sqlite3").resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="maxsave-check-") as folder:
        trial = Path(folder)
        (trial / "chainstate").mkdir()
        shutil.copyfile(data / "chainstate/chainstate.key", trial / "chainstate/chainstate.key")
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src, closing(
            sqlite3.connect(trial / "v2.sqlite3")
        ) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise SystemExit("Temporary copy failed SQLite check")
            print("Frames:", dst.execute("SELECT COUNT(*) FROM lab_blocks").fetchone()[0], flush=True)
        command = [sys.executable, "-B", str(ROOT / "research/mobile-miner/migrate-monitor-checkpoint.py"),
                   "--community-upgrade", "--old-root", str(old), "--data-dir", folder, "--native", str(native)]
        for flags in ([], ["--apply"], ["--rollback", "--apply"], []):
            subprocess.run(command + flags, check=True, cwd=ROOT)
    print("PASS checkpoint upgrade and rollback on copy. Live relay unchanged.")


if __name__ == "__main__":
    main()
