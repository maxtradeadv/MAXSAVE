"""Verify a rolling ledger against a pinned release and locally checked suffix.

Read-only with respect to the mining journal. A matching file is evidence for
this chain only, not authority for chain selection or a new release pin.
"""
import argparse
import base64
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"engine-v2")]
from archive_io import read_small
from ledger_snapshot import HEADER, describe
from online_node import GENESIS, GENESIS_TIME, INITIAL_TARGET, POW_LIMIT, Verifier
from pow_journal import ResearchJournal
from release_checkpoint import read_release, install
from rolling_state import LinearAudit, encode, INTERVAL, LIMIT
from peer_v2 import PeerClient, PUBLIC_BACKUP_URL, MAX_PAGE


def trusted_base(verify):
    release = read_release(GENESIS)
    if not release:
        raise ValueError("missing or altered release")
    with TemporaryDirectory() as tmp, ResearchJournal(
            Path(tmp)/"base.sqlite3", GENESIS, GENESIS_TIME, INITIAL_TARGET,
            verify, pow_limit=POW_LIMIT, disk_index=True) as journal:
        if not install(journal, release, local_only=True):
            raise ValueError("release cannot be installed")
        raw = encode(journal.chain, journal.chain.tip)
    return LinearAudit.from_verified(raw, verify)


def extend(chain, request, target, max_blocks):
    if not chain.head.height <= target <= chain.head.height + max_blocks:
        raise ValueError("outside verification budget")
    while chain.head.height < target:
        page = request("branch?id="+chain.tip.hex())
        if (not isinstance(page, dict) or page.get("genesis") != GENESIS.hex()
                or page.get("common") != chain.tip.hex()):
            raise ValueError("wrong branch")
        rows = page.get("blocks")
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_PAGE:
            raise ValueError("incomplete or oversized suffix")
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("data"),str) or len(row["data"]) > 87600:
                raise ValueError("invalid frame")
            frame = base64.b64decode(row["data"], validate=True)
            if not 120 <= len(frame) <= 65656:
                raise ValueError("invalid frame length")
            entry = chain.accept(frame[:120], frame[120:], local_time=int(time.time()))
            if entry.block_id.hex() != row.get("id"):
                raise ValueError("wrong block identity")
            if entry.height == target:
                break
    return chain


def verify_snapshot(blob, request, verify, max_blocks=10000):
    if not HEADER.size < len(blob) <= HEADER.size + LIMIT:
        raise ValueError("invalid snapshot size")
    height, tip, size, _ = HEADER.unpack_from(blob)
    if not height or height % INTERVAL or size != len(blob)-HEADER.size:
        raise ValueError("invalid snapshot bounds")
    chain = extend(trusted_base(verify), request, height, max_blocks)
    raw = encode(chain, chain.tip)
    if chain.tip != tip or describe(chain, raw) + raw != blob:
        raise ValueError("snapshot differs from local ledger")
    return chain


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("snapshot",type=Path)
    p.add_argument("--native",type=Path,required=True)
    p.add_argument("--max-blocks",type=int,default=10000)
    source = p.add_mutually_exclusive_group()
    source.add_argument("--peer")
    source.add_argument("--via-mobile",action="store_true")
    a = p.parse_args()
    if a.via_mobile:
        from advance_mining_release import mobile_request
        def request(route):
            return mobile_request(PUBLIC_BACKUP_URL,route)
    else:
        client = PeerClient([a.peer or "http://127.0.0.1:18444/api/v2/"], GENESIS,
                            public_only=bool(a.peer))
        def request(route):
            return client.request(client.urls[0],route)
    with Verifier(a.native) as backend:
        chain = verify_snapshot(read_small(a.snapshot,HEADER.size+LIMIT),request,backend,a.max_blocks)
        print("verified",chain.head.height,chain.tip.hex())


if __name__ == "__main__":
    main()
