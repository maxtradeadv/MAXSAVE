"""Pinned MAXSAVE Online release snapshot. No URLs, keys or executable SQL from peers."""
import base64
import hashlib
import json
from pathlib import Path
import sys

PIN = "466a6273172526e6346ea4e410f08e725364c5e7b25e8f9dd85d09343f47ed42"
COIN_SEQUENCE = 3203
BACKUP_SEQUENCE = 3206
ROOT = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
FILE = ROOT / "maxsave" / "mining-checkpoint-v1.json"


def read_release(genesis):
    try:
        with FILE.open("rb") as stream:
            data = stream.read(4 * 1024 * 1024 + 1)
    except OSError:
        return None
    if hashlib.sha256(data).hexdigest() != PIN:
        return None
    snapshot = json.loads(data)
    if snapshot["genesis"] != genesis.hex() or snapshot["schema"] != 1:
        return None
    return snapshot


def matches(snapshot, row, seq, index):
    return (isinstance(row, dict) and type(row.get("seq")) is int and row["seq"] == seq
            and row.get("id") == snapshot["entries"][index][0]
            and row.get("parent") == snapshot["entries"][index][1]
            and row.get("data") == snapshot["frames"][index])


def install(journal, snapshot, url=None, *, local_only=False):
    """Merge missing release entries in one transaction. Keep local forks and outbox."""
    db, chain = journal.db, journal.chain
    store = chain.entries
    work = store.metadata(chain.tip).cumulative_work
    heights = {chain.anchor_id: 0}
    prefix = []
    additions = 0
    if len(store) + sum(bytes.fromhex(r[0]) not in store for r in snapshot["entries"]) > chain.max_entries:
        return False
    with db:
        for seq, (row, frame) in enumerate(zip(snapshot["entries"], snapshot["frames"]), 1):
            ident, parent, _, stamp, target, _, total, issued, miner, spent, added = row
            ident, parent = bytes.fromhex(ident), bytes.fromhex(parent)
            heights[ident] = heights[parent] + 1
            if url and seq <= COIN_SEQUENCE:
                prefix.append((url,seq,ident))
            if ident in store:
                continue
            raw = base64.b64decode(frame, validate=True)
            if not local_only:
                db.execute("INSERT INTO lab_blocks(block_id,raw,payload) VALUES (?,?,?)",
                           (ident,raw[:120],raw[120:]))
            db.execute("INSERT INTO verified_entries VALUES (?,?,?,?,?,?,?,?)",
                       (ident,parent,heights[ident],stamp,target,total,issued,miner))
            db.executemany("INSERT INTO verified_delta VALUES (?,?,?,?,?)",
                           [(ident,key,None,None,None) for key in spent] +
                           [(ident,*coin) for coin in added])
            db.execute("INSERT INTO verified_jump VALUES (?,0,?)", (ident,parent))
            additions += 1
        # Binary lifting uses the same level recurrence as DiskEntries.
        for level in range(max(heights.values()).bit_length()-1):
            db.execute("INSERT OR IGNORE INTO verified_jump "
                       "SELECT a.id,?,b.ancestor FROM verified_jump a JOIN verified_jump b "
                       "ON a.ancestor=b.id WHERE a.level=? AND b.level=?", (level+1,level,level))
        if url:
            db.execute("DELETE FROM coin_prefix WHERE url=?", (url,))
            db.executemany("INSERT INTO coin_prefix VALUES (?,?,?)", prefix)
    store.count += additions
    candidate = bytes.fromhex(snapshot["tip"])
    if store.metadata(candidate).cumulative_work > work:
        chain.tip = candidate
    if not local_only:
        journal.maybe_checkpoint(force=True)
    return True

def restore_local_prefix(journal):
    """After a validator build change, reuse only byte-exact local release history."""
    if not journal.db.execute("SELECT 1 FROM lab_blocks LIMIT 1").fetchone():
        return 0
    snapshot = read_release(journal.chain.anchor_id)
    if snapshot is None:
        return 0
    expected = {bytes.fromhex(row[0]): (row, frame) for row, frame in
                zip(snapshot["entries"], snapshot["frames"])}
    rows = journal.db.execute("SELECT seq,block_id,raw,payload FROM lab_blocks ORDER BY seq LIMIT ?",
                              (len(expected),))
    # Coin and backup can contain different side branches. Keep local order
    # (including ties in cumulative work) and never skip an unknown row.
    seen = {journal.chain.anchor_id}
    entries, frames = [], []
    boundary = best = 0
    tip = journal.chain.anchor_id.hex()
    try:
        for seq, ident, raw, payload in rows:
            if ident not in expected or seq <= boundary:
                break
            row, frame = expected[ident]
            data = base64.b64decode(frame, validate=True)
            if raw != data[:120] or payload != data[120:] or bytes.fromhex(row[1]) not in seen:
                break
            entries.append(row)
            frames.append(frame)
            seen.add(ident)
            boundary = seq
            if int(row[6]) > best:
                best, tip = int(row[6]), row[0]
    finally:
        rows.close()
    prefix = dict(entries=entries, frames=frames, tip=tip)
    if not entries or not install(journal, prefix, local_only=True):
        return 0
    return boundary
