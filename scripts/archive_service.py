"""Quiet, single-writer archive follower for the local iMac relay."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import time
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"engine-v2")]
import archive_node as node
import ledger_snapshot
from archive_io import atomic, read_small
from rolling_state import encode, LIMIT, INTERVAL

LABEL = "work.maxsave.archive"


def publish_verified(store, chain, directory):
    """Repair a missed publication only from the authenticated follower candidate."""
    height = chain.head.height // INTERVAL * INTERVAL
    if not height:
        return None
    candidate = store.load(chain.backend, "candidate")
    if (not candidate or candidate.head.height != height
            or chain.ancestor_header(chain.tip, height).block_id != candidate.tip):
        raise ValueError("missing or conflicting archive candidate")
    raw = encode(candidate, candidate.tip)
    header = ledger_snapshot.describe(candidate, raw)
    receipt = store.db.execute("SELECT data FROM last_receipt WHERE id=1").fetchone()
    if not receipt or ledger_snapshot.authenticate(store.secret, store.rules, receipt[0]) != ledger_snapshot.HEADER.unpack(header):
        raise ValueError("candidate receipt mismatch")
    path = directory / ledger_snapshot.FILE
    try:
        if read_small(path, LIMIT + len(header)) == header + raw:
            return height
    except (FileNotFoundError, ValueError):
        pass
    ledger_snapshot.publish(directory, header, raw)
    if read_small(path, LIMIT + len(header)) != header + raw:
        raise ValueError("published ledger verification failed")
    return height


def monitor(step, sleep=time.sleep, emit=print):
    last = None
    while True:
        try:
            height, tip, published = step()
            event = ("archive", height, tip, "snapshot", published or "-")
        except (ValueError, OSError, zlib.error) as error:
            cause = error.__cause__ or error
            event = ("archive paused", type(cause).__name__, str(cause)[:160], "retry in 60s")
        if event != last:
            emit(*event, flush=True)
            last = event
        sleep(60)


def run(args):
    import zstandard  # Fail before polling if compression is unavailable.
    from types import SimpleNamespace
    client = node.clients(SimpleNamespace(local_relay=True))
    directory = args.root/"archive-audit"
    public = args.root/"public-rolling"
    with node.wallet_writer(args.root), node.Verifier(args.native) as backend:
        directory.mkdir(mode=0o700, exist_ok=True)
        auth = node.runtime_checkpoint(args.root/"chainstate", args.native, True)
        with closing(node.AuditStore(directory, *auth, publish_dir=public)) as store:
            node.upgrade(store, backend, args.native)
            def step():
                chain = node.follow_once(client, store, backend, public/"archive", 16)
                return chain.head.height, chain.tip.hex(), publish_verified(store, chain, public)
            monitor(step)


def config(root, native, python, user=None, publisher=False):
    job = dict(Label=LABEL, ProgramArguments=[str(python), "-B", "-u", str(Path(__file__).resolve()),
               "run", "--root", str(root), "--native", str(native)],
               WorkingDirectory=str(ROOT), RunAtLoad=True, KeepAlive=True,
               ProcessType="Background", ThrottleInterval=60, Umask=0o077,
               StandardOutPath=str(root/"archive.log"), StandardErrorPath=str(root/"archive-error.log"))
    if publisher:
        job.pop("KeepAlive")
        job.update(Label=LABEL+".publisher", StartInterval=600,
                   ProgramArguments=[str(python), "-B", "-u", str(ROOT/"scripts"/"advance_mining_release.py"),
                                     "--native", str(native), "--via-mobile",
                                     "--publish-dir", str(root/"release-candidates")],
                   StandardOutPath=str(root/"publisher.log"), StandardErrorPath=str(root/"publisher-error.log"))
    if user:
        job["UserName"] = user
    return job


def manage(args):
    if sys.platform != "darwin" or os.getuid() == 0:
        raise SystemExit("Run as the regular macOS relay user")
    domain = "gui/%d" % os.getuid()
    label = LABEL+".publisher" if args.publisher else LABEL
    plist = Path.home()/"Library"/"LaunchAgents"/(label+".plist")
    def launch(*cmd, **kwargs):
        return subprocess.run(["/bin/launchctl", *cmd], **kwargs)
    if args.action == "status":
        raise SystemExit(launch("print", domain+"/"+label).returncode)
    if args.action == "remove":
        if launch("print", domain+"/"+label, capture_output=True).returncode == 0:
            launch("bootout", domain+"/"+label, check=True)
        if plist.exists():
            plist.unlink()
        return
    import zstandard
    import pwd
    if not args.native.is_file() or not os.access(args.native, os.X_OK):
        raise SystemExit("missing executable")
    args.root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.action == "boot-plist":
        sys.stdout.buffer.write(plistlib.dumps(config(args.root, args.native, sys.executable,
                                                     pwd.getpwuid(os.getuid()).pw_name, args.publisher)))
        return
    if launch("print", domain+"/"+label, capture_output=True).returncode == 0:
        raise SystemExit("Already installed. Use status or remove first.")
    lock = args.root/"release-candidates" if args.publisher else args.root
    with node.wallet_writer(lock):
        atomic(plist, plistlib.dumps(config(args.root, args.native, sys.executable, publisher=args.publisher)))
    launch("bootstrap", domain, str(plist), check=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["install","remove","status","run","boot-plist"])
    p.add_argument("--root", type=Path, default=Path.home()/".maxsave-archive")
    p.add_argument("--native", type=Path, default=ROOT/"maxsave-rx-light")
    p.add_argument("--publisher",action="store_true",help="manage the separate candidate publication job")
    args = p.parse_args()
    if args.publisher and args.action == "run":
        p.error("use advance_mining_release.py for a one-shot publication")
    args.root, args.native = args.root.resolve(), args.native.resolve()
    if args.action == "run":
        run(args)
    else:
        manage(args)


if __name__ == "__main__":
    main()
