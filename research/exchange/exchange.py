"""Read-only MAXSAVE archive observer and isolated payment exercise."""
import argparse
import json
import sqlite3
import sys
import tempfile
import time
from contextlib import closing, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "engine-v2")]
from online_node import GENESIS, GENESIS_TIME, INITIAL_TARGET, POW_LIMIT, Verifier
from pow_journal import ResearchJournal
from maxsave.ledger import _payload
from maxsave.versioned_spend import transaction_fields, transaction_id, validate_owner


def observe(blocks, addresses, depth, genesis):
    """Consume an already validated path, in order from height one."""
    if type(depth) is not int or depth < 1 or not addresses:
        raise ValueError("positive review depth and addresses required")
    watched = set(addresses)
    for address in watched:
        validate_owner(address)
    tip = genesis
    height = 0
    events = {}
    for height, (tip, payload) in enumerate(blocks, 1):
        for tx in _payload(payload)[2]:
            outputs = transaction_fields(tx)[1]
            for index, (owner, atoms) in enumerate(outputs):
                if owner not in watched:
                    continue
                key = genesis.hex() + ":" + transaction_id(tx, genesis) + ":" + str(index)
                if key in events:
                    raise ValueError("duplicate output on active path")
                events[key] = dict(address=owner, atoms=str(atoms), block=tip.hex(), height=height)
    if not height:
        raise ValueError("empty path")
    for row in events.values():
        confirmations = height - row["height"] + 1
        row.update(confirmations=confirmations,
                   status="review" if confirmations >= depth else "pending")
    return dict(genesis=genesis.hex(), tip=tip.hex(), height=height, depth=depth,
                addresses=sorted(watched), outputs=events)


def reconcile(previous, current):
    """Report exceptions only. Never post credits, debits or withdrawal retries."""
    if any(previous[k] != current[k] for k in ("genesis", "addresses", "depth")):
        raise ValueError("snapshot scope changed")
    old, new = previous["outputs"], current["outputs"]
    changes = {}
    for key in sorted(old.keys() | new.keys()):
        if key not in new:
            changes[key] = "missing_hold"
        elif key not in old:
            changes[key] = new[key]["status"]
        elif any(old[key][k] != new[key][k] for k in ("address", "atoms")):
            raise ValueError("output identity conflict")
        elif old[key]["block"] != new[key]["block"]:
            changes[key] = "reincluded_hold"
        elif old[key]["status"] != new[key]["status"]:
            changes[key] = new[key]["status"] if new[key]["status"] == "review" else "depth_hold"
    return changes


def snapshot(source, target):
    # Copy only the block rows. Never restore an operator's checkpoint or load keys.
    with closing(sqlite3.connect(source.resolve(strict=True).as_uri() + "?mode=ro",
                                 uri=True)) as src, closing(sqlite3.connect(target)) as dst:
        with dst:
            dst.execute("CREATE TABLE lab_blocks(seq INTEGER PRIMARY KEY, block_id BLOB UNIQUE NOT NULL, raw BLOB NOT NULL, payload BLOB NOT NULL)")
            rows = src.execute("SELECT seq,block_id,raw,payload FROM lab_blocks ORDER BY seq")
            count = 0
            for count, row in enumerate(rows, 1):
                if row[0] != count:
                    raise ValueError("journal sequence gap")
                dst.execute("INSERT INTO lab_blocks VALUES(?,?,?,?)", row)
            if not count:
                raise ValueError("empty journal")
    return count


def scan(args):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "copy.sqlite3"
        count = snapshot(args.journal, path)

        def progress(seq):
            if seq % 100 == 0 or seq == count:
                print("Replay {}/{}".format(seq, count), file=sys.stderr, flush=True)

        with Verifier(args.native.resolve(strict=True)) as verify, ResearchJournal(
                path, GENESIS, GENESIS_TIME, INITIAL_TARGET, verify,
                pow_limit=POW_LIMIT, disk_index=True, replay_progress=progress) as journal:
            chain = journal.chain
            tip = chain._header_entry(chain.tip)
            if tip.height < args.min_height or tip.timestamp > int(time.time()):
                raise ValueError("check minimum height and block time")
            def blocks():
                for key in chain.active_path():
                    row = journal.db.execute("SELECT payload FROM lab_blocks WHERE block_id=?", (key,)).fetchone()
                    yield key, row[0]
            result = observe(blocks(), args.address, args.depth, GENESIS)
            if result["tip"] != tip.block_id.hex() or result["height"] != tip.height:
                raise ValueError("active path mismatch")
            result.update(frames=count, cumulative_work=str(tip.cumulative_work),
                          freshness="unknown", mode="offline_review_only")
            if args.previous:
                result["changes"] = reconcile(json.loads(args.previous.read_text()), result)
            return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--journal", required=True, type=Path)
    p.add_argument("--native", required=True, type=Path)
    p.add_argument("--address", action="append", required=True)
    p.add_argument("--depth", required=True, type=int)
    p.add_argument("--min-height", required=True, type=int)
    p.add_argument("--previous", type=Path)
    a = p.parse_args()
    if min(a.depth, a.min_height) < 1:
        p.error("depth and min-height must be positive")
    for owner in a.address:
        validate_owner(owner)
    with redirect_stdout(sys.stderr):
        result = scan(a)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
