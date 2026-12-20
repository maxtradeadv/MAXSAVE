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


def registered(launch, service, domain):
    result = subprocess.run([launch, "print", service], capture_output=True, text=True)
    if result.returncode == 0:
        return True
    # Reject permission errors and missing GUI sessions. Some macOS versions
    # use ESRCH instead of launchd's service-not-found status.
    missing = result.returncode == 113 or (
        result.returncode == 3 and "Could not find service" in result.stderr)
    if not missing:
        raise SystemExit(f"Cannot check {service} ({result.returncode}): {result.stderr.strip()}")
    subprocess.run([launch, "print", domain], stdout=subprocess.DEVNULL, check=True)
    return False


def stop_follower(launch, service, domain):
    if not registered(launch, service, domain):
        return  # An earlier invocation may already have completed bootout.
    result = subprocess.run([launch, "bootout", service], capture_output=True, text=True)
    if result.returncode not in (0, 36, 113):
        raise SystemExit(f"Bootout failed ({result.returncode}): {result.stderr.strip()}")
    # Darwin EINPROGRESS may return before launchd unregisters the service.
    # Backup also acquires the writer lock before copying any files.
    for _ in range(60):
        if not registered(launch, service, domain):
            return
        time.sleep(1)
    raise SystemExit("Follower still registered after 60s. No backup or restart attempted.")


def reload_follower(launch, service, domain, plist, root, native, log):
    stop_follower(launch, service, domain)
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
