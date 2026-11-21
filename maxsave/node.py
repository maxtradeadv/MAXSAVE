"""Run a loopback test node with explicit checkpoint recovery."""
import argparse
import json
from pathlib import Path
import signal
from threading import Event

from .checkpoint import load_checkpoint, save_accepted_blocks
from .peer import LocalPeer


def _report(event, peer, **fields):
    tip = peer.tip
    print(json.dumps({"event": event, "height": tip.height,
                      "tip": tip.block.header.block_id.hex(), **fields}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")

    try:
        peer = load_checkpoint(args.checkpoint)
    except FileNotFoundError:
        peer = LocalPeer()
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Cannot load checkpoint: {exc}\n")

    stopping = Event()

    def stop(signum, frame):
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    def persist(blocks):
        save_accepted_blocks(args.checkpoint, blocks)

    try:
        with peer.listen(args.port, persist=persist) as port:
            _report("ready", peer, port=port)
            stopping.wait()
    except OSError as exc:
        parser.exit(1, f"Local node failed: {exc}\n")
    _report("stopped", peer)


if __name__ == "__main__":
    main()
