"""Verify a configured HTTPS peer from a fresh MAXSAVE research journal."""

import argparse
import json
from pathlib import Path
import tempfile
import time
from urllib.parse import urlsplit

from online_node import GENESIS, GENESIS_TIME, INITIAL_TARGET, POW_LIMIT, Verifier
from maxsave.online_wallet import ensure_native
from peer_v2 import MAX_PAGE, PeerClient, peer_url
from pow_journal import ResearchJournal


def https_archive_url(value):
    try:
        endpoint = peer_url(value)
        if urlsplit(endpoint).scheme != "https":
            raise ValueError("HTTPS is required")
    except ValueError as error:
        raise argparse.ArgumentTypeError("expected an HTTPS peer URL ending in /api/v2/") from error
    return endpoint


def positive_int(value):
    try:
        number = int(value)
        if number < 1:
            raise ValueError("expected a positive integer")
    except ValueError as error:
        raise argparse.ArgumentTypeError("expected a positive integer") from error
    return number


def verify_archive(endpoint, verify, *, min_height, max_pages, timeout):
    """Accept only blocks validated by the local verifier and journal."""
    client = PeerClient([endpoint], GENESIS, timeout=timeout)
    with tempfile.TemporaryDirectory(prefix="maxsave-archive-check-") as directory:
        with ResearchJournal(
            Path(directory) / "fresh.sqlite3", GENESIS, GENESIS_TIME, INITIAL_TARGET,
            verify, pow_limit=POW_LIMIT, disk_index=True,
        ) as journal:
            ready = client.sync(journal, int(time.time()), max_pages=max_pages)
            tip = journal.chain._header_entry(journal.chain.tip)
            cursor = client.cursors[endpoint]
            if ready != 1:
                raise ValueError("archive sync incomplete at block {} (cursor {})".format(tip.height, cursor))
            if tip.height < min_height:
                raise ValueError("verified height {} is below required {}".format(tip.height, min_height))
            return {
                "endpoint": endpoint,
                "genesis": GENESIS.hex(),
                "verified_height": tip.height,
                "tip": tip.block_id.hex(),
                "cumulative_work": str(tip.cumulative_work),
                "archive_cursor": cursor,
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("endpoint", type=https_archive_url)
    parser.add_argument("--min-height", type=positive_int, default=378)
    # Allow a full relay cache plus the empty page that confirms completion.
    parser.add_argument("--max-pages", type=positive_int, default=4096 // MAX_PAGE + 4)
    parser.add_argument("--timeout", type=positive_int, default=15, help="Per-request timeout in seconds")
    parser.add_argument("--native", type=Path, help="Use an independently verified native RandomX executable")
    args = parser.parse_args()
    try:
        with Verifier(args.native if args.native is not None else ensure_native()) as verify:
            result = verify_archive(
                args.endpoint, verify, min_height=args.min_height,
                max_pages=args.max_pages, timeout=args.timeout,
            )
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, "Archive verification failed: " + str(error) + "\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
