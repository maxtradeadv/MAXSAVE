"""Check local audit progress and rehearse the archive upgrade on a private copy."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"engine-v2")]
from chainstate_store import rules_fingerprint
from history_audit import AuditStore
from rolling_state import INTERVAL, LIMIT
from scripts.archive_service import publish_verified
from scripts.archive_transition import upgrade
import ledger_snapshot


def no_replay(*args):
    raise RuntimeError("inspection cannot validate new blocks")


def inspect_progress(root, native, archive=False, *, rehearse=False, on_verified=None):
    directory = root / ("archive-audit" if archive else "historical-audit")
    if (directory/"mismatch").exists():
        raise ValueError("audit mismatch, preserve the original files")
    key = root/"chainstate"/"chainstate.key"
    if key.is_symlink() or not key.is_file() or (os.name != "nt" and key.stat().st_mode & 0o077):
        raise ValueError("missing or unsafe chainstate key")
    with key.open("rb") as handle:
        secret = handle.read(33)
    if len(secret) != 32:
        raise ValueError("invalid key length")
    uri = (directory/"audit.sqlite3").resolve().as_uri()+"?mode=ro"
    with TemporaryDirectory() as tmp, closing(AuditStore(Path(tmp), secret, rules_fingerprint(native))) as store:
        # Copy only the bounded checkpoint records in one consistent read transaction.
        with closing(sqlite3.connect(uri, uri=True)) as source, store.db:
            source.execute("BEGIN")
            for slot in ("progress", "candidate", "archive"):
                row = source.execute("SELECT data FROM slots WHERE name=? AND length(data)<=?",
                                     (slot, LIMIT+32)).fetchone()
                if row:
                    store.db.execute("INSERT INTO slots VALUES(?,?)", (slot, row[0]))
            receipt = source.execute("SELECT data FROM last_receipt WHERE id=1 AND length(data)=?",
                                     (32+ledger_snapshot.HEADER.size,)).fetchone()
            if receipt:
                store.db.execute("INSERT INTO last_receipt VALUES(1,?)", receipt)
            if archive and source.execute("SELECT 1 FROM sqlite_master WHERE name='archive_upgrades'").fetchone():
                if source.execute("SELECT 1 FROM archive_upgrades WHERE version='229'").fetchone():
                    store.db.execute("CREATE TABLE archive_upgrades(version TEXT PRIMARY KEY)")
                    store.db.execute("INSERT INTO archive_upgrades VALUES ('229')")
        if archive and rehearse:
            upgrade(store, no_replay, native)
        chain = store.load(no_replay)
        if chain is None:
            raise ValueError("no saved progress yet, check again after the first checkpoint")
        candidate = store.load(no_replay, "candidate")
        if chain.head.height >= INTERVAL:
            if not candidate or candidate.head.height != chain.head.height // INTERVAL * INTERVAL:
                raise ValueError("missing or inconsistent checkpoint")
            if chain.ancestor_header(chain.tip, candidate.head.height).block_id != candidate.tip:
                raise ValueError("checkpoint branch mismatch")
        if archive:
            # Verify publication against the authenticated receipt.
            publish_verified(store, chain, Path(tmp))
        if on_verified is not None:
            on_verified(store, chain, candidate)
        return chain.head.height, candidate.head.height if candidate else 0, chain.tip.hex()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["miner", "archive"])
    parser.add_argument("--root", type=Path)
    parser.add_argument("--native", type=Path, default=ROOT/("maxsave-rx-light.exe" if os.name == "nt" else "maxsave-rx-light"))
    args = parser.parse_args()
    archive = args.mode == "archive"
    root = args.root or Path.home()/(".maxsave-archive" if archive else ".maxsave-online")
    height, candidate, tip = inspect_progress(root, args.native, archive)
    print(f"{args.mode} · progress {height} · checkpoint {candidate} · tip {tip[:12]} · MAC valid")


if __name__ == "__main__":
    main()
