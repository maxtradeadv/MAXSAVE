"""Run a loopback test node with explicit checkpoint recovery."""
import argparse
import json
from pathlib import Path
import signal
import sqlite3
from threading import Event

from .block_store import BlockStore
from .checkpoint import load_checkpoint, save_accepted_blocks
from .peer import HOST, LocalPeer, local_host


def _report(event, peer, **fields):
    tip = peer.tip
    print(json.dumps({"event": event, "height": tip.height,
                      "tip": tip.block.header.block_id.hex(), **fields}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    storage = parser.add_mutually_exclusive_group(required=True)
    storage.add_argument("--store", type=Path, help="SQLite block store")
    storage.add_argument("--checkpoint", type=Path, help="legacy replay checkpoint")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--bind", default=HOST, help="explicit local IPv4 address")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")

    try:
        host = local_host(args.bind)
    except ValueError as exc:
        parser.error(str(exc))

    try:
        if args.store is not None:
            store = BlockStore(args.store)
            peer = store.restore()
            persist = store.append
        else:
            try:
                peer = load_checkpoint(args.checkpoint)
            except FileNotFoundError:
                peer = LocalPeer()
            accepted = list(peer.accepted_blocks())

            def persist(block):
                updated = accepted + [block]
                save_accepted_blocks(args.checkpoint, updated)
                accepted.append(block)
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Cannot load {'store' if args.store else 'checkpoint'}: {exc}\n")

    stopping = Event()

    def stop(signum, frame):
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    try:
        with peer.listen(args.port, persist=persist, host=host) as port:
            _report("ready", peer, port=port, host=host)
            stopping.wait()
    except OSError as exc:
        parser.exit(1, f"Local node failed: {exc}\n")
    _report("stopped", peer)


if __name__ == "__main__":
    main()
