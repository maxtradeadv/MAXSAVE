"""Compare legacy online block replay with the inactive upgrade candidate."""

import argparse
from base64 import b64decode
from contextlib import closing, contextmanager
from functools import lru_cache
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "engine-v2")]

from maxsave.online_wallet import ensure_native
from online_node import GENESIS, GENESIS_TIME, INITIAL_TARGET, POW_LIMIT, Verifier
from peer_v2 import MAX_PAGE, PeerClient
from pow_header_candidate import FORMAT, ResearchHeader
from pow_journal import IndexedConsensusChain, ResearchJournal
from verify_archive_bootstrap import https_archive_url

from maxsave.versioned_spend import apply_versioned_transaction


class InactiveUpgradeChain(IndexedConsensusChain):
    def apply_transaction(self, coins, transaction, height):
        apply_versioned_transaction(coins, transaction, height, self.anchor_id, None)


@contextmanager
def journal_rows(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source:
        yield source.execute("SELECT seq,block_id,raw,payload FROM lab_blocks ORDER BY seq")


def unpack_row(row):
    frame = b64decode(row["data"], validate=True)
    return row["seq"], bytes.fromhex(row["id"]), frame[:FORMAT.size], frame[FORMAT.size:]


def archive_rows(path):
    for row in json.loads(path.read_bytes()):
        yield unpack_row(row)


def endpoint_rows(endpoint):
    peer = PeerClient([endpoint], GENESIS, timeout=15)
    status = peer.request(endpoint, "status")
    if (status.get("genesis") != GENESIS.hex() or status.get("database_ok") is not True
            or status.get("emission_version") != 4):
        raise ValueError("peer reports a different chain or unavailable database")
    count = status.get("cached_blocks", status.get("journal_sequence"))
    if type(count) is not int or not 1 <= count < 10000:
        raise ValueError("peer reports no bounded archive to verify")

    cursor = 0
    while cursor < count:
        rows = peer.request(endpoint, f"blocks?after={cursor}").get("blocks")
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_PAGE:
            raise ValueError(f"online archive ended early at frame {cursor}")
        for row in rows[:count - cursor]:
            cursor += 1
            yield unpack_row(row)


def compare_history(rows, verifier, *, min_height):
    # Both journals derive and check each header's proof target. Reuse the
    # native digest only when both validators independently request it.
    cached_verifier = lru_cache(maxsize=1)(verifier)
    config = dict(pow_limit=POW_LIMIT, disk_index=True)
    common = (GENESIS, GENESIS_TIME, INITIAL_TARGET, cached_verifier)
    with TemporaryDirectory(prefix="maxsave-online-rule-compare-") as directory:
        folder = Path(directory)
        with ResearchJournal(folder / "legacy.sqlite3", *common, **config) as legacy, ResearchJournal(
            folder / "candidate.sqlite3", *common, chain_type=InactiveUpgradeChain, **config,
        ) as candidate:
            count = 0
            for count, (seq, block_id, raw, payload) in enumerate(rows, start=1):
                header = ResearchHeader.decode(raw)
                if seq != count or header.block_id != block_id or block_id in legacy.chain.entries:
                    raise ValueError(f"invalid or repeated online frame at sequence {count}")
                before = legacy.accept(raw, payload, local_time=header.timestamp)
                after = candidate.accept(raw, payload, local_time=header.timestamp)
                if before != after or legacy.chain.tip != candidate.chain.tip:
                    raise ValueError(f"candidate ledger diverged at online frame {count}")

            tip = legacy.chain.entries[legacy.chain.tip]
            if tip.height < min_height:
                raise ValueError(f"verified height {tip.height} is below required {min_height}")
            return {
                "result": "PASS",
                "genesis": GENESIS.hex(),
                "frames": count,
                "tip": tip.block_id.hex(),
                "height": tip.height,
                "issued_atoms": str(tip.state.issued if tip.state else 0),
                "cumulative_work": str(tip.cumulative_work),
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--journal", type=Path, help="Existing peer SQLite journal, opened read-only")
    source.add_argument("--frames", type=Path, help="JSON array exported from the online block endpoint")
    source.add_argument("--endpoint", type=https_archive_url, help="Read the archive from an HTTPS peer")
    parser.add_argument("--native", type=Path)
    parser.add_argument("--min-height", type=int, default=378)
    args = parser.parse_args()
    if args.min_height < 1:
        parser.error("--min-height must be positive")
    try:
        with Verifier(args.native or ensure_native()) as verifier:
            if args.journal is not None:
                with journal_rows(args.journal) as rows:
                    result = compare_history(rows, verifier, min_height=args.min_height)
            elif args.frames is not None:
                result = compare_history(archive_rows(args.frames), verifier, min_height=args.min_height)
            else:
                result = compare_history(endpoint_rows(args.endpoint), verifier, min_height=args.min_height)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        parser.exit(1, f"Online history comparison failed: {error}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
