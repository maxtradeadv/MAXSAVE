"""Rehearse, back up and reload the default macOS user archive follower."""
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.check_progress import inspect_progress, ROOT
from maxsave.local import wallet_writer
from scripts.archive_service import LABEL


def backup(root):
    folder = Path(tempfile.mkdtemp(prefix=".maxsave-archive-backup-", dir=root.parent))
    print("Backup privat", folder, flush=True)
    with wallet_writer(root, timeout=15), wallet_writer(root/"release-candidates", timeout=15):
        shutil.copytree(root, folder/"archive", symlinks=True)
    return folder/"archive"


def main():
    if sys.platform != "darwin" or os.getuid() == 0:
        raise SystemExit("Run as the macOS user who installed the archive LaunchAgent")
    import zstandard
    domain = "gui/%d" % os.getuid()
    service = domain+"/"+LABEL
    root = Path.home()/".maxsave-archive"
    native = ROOT/"maxsave-rx-light"
    plist = Path.home()/"Library"/"LaunchAgents"/(LABEL+".plist")
    job = plistlib.loads(plist.read_bytes())
    args = job["ProgramArguments"]
    if (job["Label"] != LABEL or not os.access(native, os.X_OK)
            or args[1:] != ["-B", "-u", str(ROOT/"scripts"/"archive_service.py"), "run",
                            "--root", str(root), "--native", str(native)]
            or not os.path.samefile(args[0], sys.executable)):
        raise SystemExit("Unexpected LaunchAgent configuration")
    print("Rehearsal", inspect_progress(root, native, True, rehearse=True))
    log = root/"archive.log"
    launch = "/bin/launchctl"
    reload_follower(launch, service, domain, plist, root, native, log)


def reload_follower(launch, service, domain, plist, root, native, log):
    subprocess.run([launch, "bootout", service], check=True)
    try:
        saved = backup(root)
        before = inspect_progress(saved, native, True, rehearse=True)
        offset = log.stat().st_size if log.exists() else 0
    except BaseException:
        print("Backup not verified. Follower remains stopped. Keep original archive.", file=sys.stderr)
        raise
    subprocess.run([launch, "bootstrap", domain, str(plist)], check=True)
    for _ in range(90):
        time.sleep(1)
        if not log.exists():
            continue
        with log.open("rb") as stream:
            stream.seek(offset)
            lines = stream.read(16384).splitlines()
        if any(line.startswith(b"archive paused") for line in lines):
            break
        if any(line.startswith(b"archive ") for line in lines):
            after = inspect_progress(root, native, True)
            if after[0] < before[0] or (after[0] == before[0] and after[2] != before[2]):
                raise SystemExit("Unexpected archive change, keep backup for review")
            print("Archive verified", after)
            return
    raise SystemExit("Restart not confirmed. Check archive.log and archive-error.log")


if __name__ == "__main__":
    main()
