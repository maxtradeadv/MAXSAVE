"""Offline maintenance. Default is inspection. Retain all replay and delivery data."""
import argparse
import json
import time
from contextlib import closing, nullcontext
from pathlib import Path
import shutil
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from maxsave.local import WalletWriterBusy, wallet_writer

BATCH = 1000
RESERVE = 128 * 1024**2


def footprint(root):
    """File lengths, including SQLite sidecars. No database contents."""
    if not (root / "v2.sqlite3").is_file():
        raise ValueError("no miner journal")
    sizes = {}
    for name in ("v2.sqlite3", "verified-proof-cache/proof-cache.sqlite3",
                 "historical-audit/audit.sqlite3", "public-device-history.sqlite3"):
        for suffix in ("", "-wal", "-shm", "-journal"):
            path = root / (name + suffix)
            try:
                sizes[name + suffix] = path.stat().st_size
            except FileNotFoundError:
                sizes[name + suffix] = 0
    return {"timestamp": int(time.time()), "files": sizes,
            "total_bytes": sum(sizes.values()), "free_bytes": shutil.disk_usage(root).free}



def prune_file(path, table, predicate, params, apply, compact, scheduled, report=None):
    if not path.is_file() or path.is_symlink():
        raise ValueError("expected a regular existing database")
    mode = "rw" if apply else "ro"
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode="+mode, uri=True, timeout=0)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if scheduled:
            if apply and shutil.disk_usage(path.parent).free < RESERVE:
                raise ValueError("insufficient space for scheduled maintenance")
            # Restrict the DELETE itself, not just the reported count.
            predicate = ("rowid IN (SELECT rowid FROM " + table + " WHERE " +
                         predicate + " ORDER BY rowid LIMIT ?)")
            params += (BATCH,)
        if apply:
            db.execute("PRAGMA synchronous=FULL")
        with db:
            db.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='trigger'").fetchone():
                raise ValueError("unexpected database triggers")
            if scheduled and any(r[1].lower() == "rowid" for r in db.execute("PRAGMA table_info("+table+")")):
                raise ValueError("shadowed rowid")
            if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("database integrity check failed")
            if apply:
                count = db.execute("DELETE FROM "+table+" WHERE "+predicate, params).rowcount
            else:
                count = db.execute("SELECT count(*) FROM "+table+" WHERE "+predicate, params).fetchone()[0]
        if compact and apply and db.execute("PRAGMA freelist_count").fetchone()[0]:
            if shutil.disk_usage(path.parent).free < 2*path.stat().st_size + 128*1024**2:
                raise ValueError("insufficient space for VACUUM")
            db.execute("VACUUM")
        if report is not None:
            pages = db.execute("PRAGMA freelist_count").fetchone()[0]
            page_size = db.execute("PRAGMA page_size").fetchone()[0]
            report["reusable_bytes"][path.name] = pages * page_size
        return count


def maintain(root, keep=10000, apply=False, compact=False, scheduled=False, *, report=None):
    if scheduled and compact:
        raise ValueError("scheduled maintenance cannot compact")
    if type(keep) is not int or keep < 10000:
        raise ValueError("retain at least 10000 cached proofs")
    journal = root/"v2.sqlite3"
    cache = root/"verified-proof-cache"/"proof-cache.sqlite3"
    if cache.parent.is_symlink() or cache.is_symlink():
        raise ValueError("unexpected cache symlink")
    if not journal.is_file():
        raise ValueError("no miner journal")
    with wallet_writer(root) if apply else nullcontext():
        if report is not None:
            report.update(before_bytes=footprint(root)["total_bytes"], reusable_bytes={})
        stale = prune_file(journal, "peer_delivery_ack",
                           "NOT EXISTS (SELECT 1 FROM peer_outbox o WHERE o.block_id=peer_delivery_ack.block_id)",
                           (),apply,compact,scheduled,report)
        expired = 0
        if cache.exists():
            expired = prune_file(cache, "proofs",
                                 "rowid < (SELECT rowid FROM proofs ORDER BY rowid DESC LIMIT 1 OFFSET ?)",
                                 (keep-1,),apply,compact,scheduled,report)
        if report is not None:
            report.update(footprint(root))
            report["change_bytes"] = report["total_bytes"] - report["before_bytes"]
        return stale, expired


def periodic(root, hours, days, *, apply=False, keep=10000, emit=print, wait=time.sleep):
    """Run one bounded pass per sample, never queue missed passes."""
    if hours not in (1, 6, 12, 24) or days not in (7, 30):
        raise ValueError("unsupported sampling interval or duration")
    for index in range(days * 24 // hours + 1):
        if index:
            wait(hours * 3600)
        sample = footprint(root)
        if apply:
            try:
                stale, expired = maintain(root, keep, apply=True, scheduled=True)
                sample = footprint(root)
                sample.update(removed_acks=stale, removed_proofs=expired, status="removed")
            except WalletWriterBusy:
                sample.update(status="busy")
            except sqlite3.OperationalError as exc:
                from maxsave.local import is_sqlite_busy
                if not is_sqlite_busy(exc):
                    raise
                sample.update(status="busy")
        else:
            sample.update(status="sample")
        emit(json.dumps(sample), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--keep", type=int, default=10000)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--compact", action="store_true")
    parser.add_argument("--scheduled", action="store_true",
                        help="one bounded pass, skip busy miner, no VACUUM")
    parser.add_argument("--report", action="store_true", help="emit JSON storage metrics")
    parser.add_argument("--sample", action="store_true", help="only stat files, no SQLite access")
    parser.add_argument("--days", type=int, choices=(7, 30), help="periodic stat samples to stdout")
    parser.add_argument("--hours", type=int, choices=(1, 6, 12, 24), help="sample interval, default 24")
    args = parser.parse_args()
    if args.days:
        if args.compact or args.report or args.sample or args.scheduled != args.apply:
            parser.error("--days accepts sampling alone or --scheduled --apply")
        periodic(args.root, args.hours or 24, args.days, apply=args.apply, keep=args.keep)
        sys.exit(0)
    if args.hours:
        parser.error("--hours requires --days")
    if args.sample:
        if args.apply or args.compact or args.scheduled:
            parser.error("--sample cannot run maintenance")
        print(json.dumps(footprint(args.root)))
        sys.exit(0)
    if args.scheduled and args.compact:
        parser.error("--scheduled cannot be combined with --compact")
    report = {} if args.report else None
    try:
        stale, expired = maintain(args.root, args.keep, args.apply, args.compact, args.scheduled,
                                  report=report)
        status = "removed" if args.apply else "eligible"
    except WalletWriterBusy:
        if not args.scheduled:
            raise
        status, stale, expired = "busy", None, None
    if args.report:
        if status == "busy":
            report = dict(footprint(args.root), before_bytes=None, change_bytes=None, reusable_bytes=None)
        print(json.dumps(dict(report, status=status, stale_acks=stale,
                              old_proofs=expired, batch_limit=BATCH if args.scheduled else None)))
    else:
        print(status, "stale acks", stale, "old proofs", expired)
