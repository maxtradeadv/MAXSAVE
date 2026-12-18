"""Reproduce a release checkpoint from ordered public frames using real RandomX.

Usage: python scripts/build-mining-checkpoint.py --native PATH checkpoint.json rebuilt.json
The input supplies public frames and transport ordering only. Compare the output SHA-256 with the release pin.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "engine-v2")]
from online_node import GENESIS, GENESIS_TIME, INITIAL_TARGET, POW_LIMIT
from randomx_native_session import NativeSession
from pow_chain_candidate import ConsensusChain
from pow_header_candidate import ResearchHeader


def build(frames, verify, cursor, backup_order):
    chain = ConsensusChain(GENESIS, GENESIS_TIME, INITIAL_TARGET, verify, pow_limit=POW_LIMIT)
    entries = []
    for data in frames:
        block = base64.b64decode(data, validate=True)
        header = ResearchHeader.decode(block[:120])
        if header.block_id in chain.entries:
            raise ValueError("duplicate block")
        entry = chain.accept(block[:120], block[120:], local_time=int(time.time()))
        previous = chain.entries[entry.parent].state
        before = previous.coins if previous else {}
        state = entry.state
        spent = sorted(set(before) - set(state.coins))
        added = [[k, v.owner, str(v.atoms), v.unlock_height] for k,v in sorted(state.coins.items())
                 if before.get(k) != v]
        entries.append([entry.block_id.hex(), entry.parent.hex(), header.payload_hash.hex(),
                        str(entry.timestamp), str(entry.target), str(header.nonce),
                        str(entry.cumulative_work), str(state.issued), state.pending_miner, spent, added])
    if not 1 <= cursor <= len(entries) or sorted(backup_order) != list(range(len(entries))):
        raise ValueError("invalid archive order")
    snapshot = dict(schema=1, genesis=GENESIS.hex(), cursor=cursor, tip=chain.tip.hex(),
                    lastId=entries[cursor-1][0], entries=entries, frames=frames, backupOrder=backup_order)
    return json.dumps(snapshot, separators=(",", ":")).encode("ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", required=True)
    parser.add_argument("--secure-jit",action="store_true")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    archive = json.loads(args.source.read_bytes())
    session = None
    def verify(key, raw):
        global session
        if session is None or session.key != key:
            if session is not None:
                session.close()
            session = NativeSession(args.native, key, secure_jit=args.secure_jit)
        return session(key, raw)
    try:
        result = build(archive["frames"], verify, archive["cursor"], archive["backupOrder"])
    finally:
        if session is not None:
            session.close()
    with args.output.open("xb") as stream:
        stream.write(result)
    print(hashlib.sha256(result).hexdigest())
