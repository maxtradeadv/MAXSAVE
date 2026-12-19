"""Offline maintenance. Default is inspection. Retain all replay and delivery data."""
import argparse
from contextlib import closing, nullcontext
from pathlib import Path
import shutil
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from maxsave.local import wallet_writer


def prune_file(path, table, predicate, params, apply, compact):
    if not path.is_file() or path.is_symlink():
        raise ValueError("expected a regular existing database")
    mode = "rw" if apply else "ro"
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode="+mode, uri=True, timeout=0)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='trigger'").fetchone():
            raise ValueError("unexpected database triggers")
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("database integrity check failed")
        if apply:
            db.execute("BEGIN IMMEDIATE")
        with db:
            count = db.execute("SELECT count(*) FROM "+table+" WHERE "+predicate, params).fetchone()[0]
            if apply and count:
                db.execute("DELETE FROM "+table+" WHERE "+predicate, params)
        if compact and apply and db.execute("PRAGMA freelist_count").fetchone()[0]:
            if shutil.disk_usage(path.parent).free < 2*path.stat().st_size + 128*1024**2:
                raise ValueError("insufficient space for VACUUM")
            db.execute("VACUUM")
        return count


def maintain(root, keep=10000, apply=False, compact=False):
    if type(keep) is not int or keep < 10000:
        raise ValueError("retain at least 10000 cached proofs")
    journal = root/"v2.sqlite3"
    cache = root/"verified-proof-cache"/"proof-cache.sqlite3"
    if not journal.is_file():
        raise ValueError("no miner journal")
    with wallet_writer(root) if apply else nullcontext():
        stale = prune_file(journal, "peer_delivery_ack",
                           "NOT EXISTS (SELECT 1 FROM peer_outbox o WHERE o.block_id=peer_delivery_ack.block_id)",
                           (),apply,compact)
        expired = 0
        if cache.exists():
            expired = prune_file(cache, "proofs",
                                 "rowid < (SELECT rowid FROM proofs ORDER BY rowid DESC LIMIT 1 OFFSET ?)",
                                 (keep-1,),apply,compact)
        return stale, expired


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--keep", type=int, default=10000)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--compact", action="store_true")
    args = parser.parse_args()
    stale, expired = maintain(args.root,args.keep,args.apply,args.compact)
    print("removed" if args.apply else "eligible", "stale acks", stale, "old proofs", expired)
