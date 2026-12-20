"""Use multiple explicit HTTPS peers for verified audit or archive recovery."""
import argparse
import base64
from pathlib import Path
import sys
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"engine-v2")]
import archive_node
import rolling_archive
from archive_io import CHUNK
from peer_discovery import public_peer_url


class Ranges:
    """Add one mixed attempt before unmodified single-source verification retries."""
    mixed = object()

    def __init__(self, client, end=None):
        self.client = client
        self.failed = set()
        peers = tuple(client.urls)
        if not 2 <= len(peers) <= 8 or len(set(peers)) != len(peers):
            raise ValueError("supply 2..8 distinct peers")
        index = 0 if end is None else end//rolling_archive.SEGMENT-1
        start = index % len(peers)
        self.sources = peers[start:]+peers[:start]
        # recover_segment rotates its attempts by segment number. Arrange the
        # mixed attempt first and preserve the complete original fallback order.
        attempts = (self.mixed,) + self.sources
        shift = index % len(attempts)
        self.urls = attempts[-shift:]+attempts[:-shift]

    def request(self, source, route):
        if source is not self.mixed:
            return self.client.request(source, route)
        path = urlsplit(route)
        if path.path not in ("archive", "ledger-snapshot") or path.netloc or path.scheme:
            raise ValueError("recovery reads only")
        query = parse_qs(path.query, strict_parsing=True, max_num_fields=3)
        if path.path == "archive" and set(query) == {"end"}:
            return self.client.request(self.sources[0], route)
        if "digest" not in query or "offset" not in query:
            raise ValueError("missing range identity")
        offset = int(query["offset"][0])
        if offset < 0 or offset % CHUNK:
            raise ValueError("unaligned range")
        start = offset//CHUNK % len(self.sources)
        for url in self.sources[start:]+self.sources[:start]:
            if url in self.failed:
                continue
            try:
                page = self.client.request(url, route)
                if (not isinstance(page, dict) or type(page.get("offset")) is not int
                        or page["offset"] != offset or not isinstance(page.get("data"), str)
                        or len(page["data"]) > 4*((CHUNK+2)//3)
                        or not 0 < len(base64.b64decode(page["data"], validate=True)) <= CHUNK):
                    raise ValueError("bad range")
                return page
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                self.failed.add(url)
        raise ValueError("range unavailable")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("restore-audit","recover"))
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--native", required=True, type=Path)
    parser.add_argument("--peer", action="append", type=public_peer_url, required=True)
    parser.add_argument("--end", type=int)
    parser.add_argument("--parent")
    parser.add_argument("--tip")
    args = parser.parse_args()
    if not 2 <= len(set(args.peer)) == len(args.peer) <= 8:
        parser.error("supply 2..8 distinct HTTPS peers")
    if args.action == "recover":
        if (not args.end or args.end <= 0 or args.end % rolling_archive.SEGMENT
                or not args.parent or not args.tip):
            parser.error("supply a verified segment boundary, parent and tip")
    elif any(value is not None for value in (args.end, args.parent, args.tip)):
        parser.error("restore-audit uses only the local receipt")
    args.pages = 16
    original = archive_node.clients
    # Keep original writer lock, receipt checks, quarantine and full replay.
    def clients(options):
        return Ranges(original(options), options.end)
    with archive_node.wallet_writer(args.root), archive_node.Verifier(args.native) as backend:
        with patch.object(archive_node, "clients", clients):
            result = archive_node.run(args, backend)
    print(args.action, result.head.height, result.tip.hex())


if __name__ == "__main__":
    main()
