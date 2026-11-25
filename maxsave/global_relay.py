"""Opt-in authenticated Discovery pilot over outbound WebSocket (no wallet exposure)."""
import argparse
import base64
import binascii
import json
import os
from pathlib import Path
import sqlite3
import time
from urllib.parse import urlsplit

from .block_store import BlockStore
from .core import Block
from .local import wallet_writer
from .network import DISCOVERY_GENESIS, default_data_dir

GENESIS = DISCOVERY_GENESIS.header.block_id.hex()
MAX_FRAME = 90000
BATCH = 8


def locator(peer):
    ids = [b.header.block_id.hex() for b in peer.active_blocks()]
    return list(reversed(ids[-63:])) + [GENESIS]


def request(peer):
    return json.dumps({"type": "want", "genesis": GENESIS, "locator": locator(peer)})


def announcements(peer, previous_tip):
    """Publish recent active blocks on connect or tip change, even without peers."""
    blocks = peer.active_blocks()
    tip = blocks[-1].header.block_id.hex() if blocks else GENESIS
    if tip == previous_tip:
        return tip, []
    recent = blocks[-BATCH:]
    for i, block in enumerate(recent):
        if block.header.block_id.hex() == previous_tip:
            recent = recent[i+1:]
            break
    return tip, [json.dumps({"type":"block", "genesis":GENESIS,
                    "data":base64.b64encode(block.encode()).decode("ascii")})
                 for block in recent]


def handle(store, raw):
    """Yield responses or validate received blocks; never trust remote balances."""
    if not isinstance(raw, str) or len(raw) > MAX_FRAME:
        raise ValueError("invalid relay frame")
    msg = json.loads(raw)
    if not isinstance(msg, dict) or msg.get("genesis") != GENESIS:
        raise ValueError("wrong genesis")
    if msg.get("type") == "want":
        ids = msg.get("locator")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 64:
            raise ValueError("invalid locator")
        if any(not isinstance(x, str) or len(x) != 64 for x in ids):
            raise ValueError("invalid locator")
        blocks = store.restore_cached().active_blocks()
        positions = {b.header.block_id.hex(): i + 1 for i, b in enumerate(blocks)}
        positions[GENESIS] = 0
        start = next((positions[x] for x in ids if x in positions), None)
        if start is not None:
            for block in blocks[start:start + BATCH]:
                yield json.dumps({"type":"block", "genesis":GENESIS,
                                  "data":base64.b64encode(block.encode()).decode("ascii")})
    elif msg.get("type") == "block":
        encoded = msg.get("data")
        if not isinstance(encoded, str) or len(encoded) > 87600:
            raise ValueError("invalid block frame")
        block = Block.decode(base64.b64decode(encoded, validate=True))
        with wallet_writer(store.path.parent, timeout=1):
            peer = store.restore_cached(for_write=True)
            # Validate even duplicate payloads through the normal validator.
            peer.add(block, persist=store.append)
    else:
        raise ValueError("unknown message")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="wss://coin.maxsave.workers.dev/v1/discovery")
    parser.add_argument("--data-dir", type=Path, default=default_data_dir("discovery"))
    args = parser.parse_args()
    url = urlsplit(args.url)
    if (url.scheme != "wss" or not url.hostname or url.username or url.password
            or url.query or url.fragment or url.path != "/v1/discovery"):
        parser.error("use an explicit wss:// relay URL ending in /v1/discovery")
    token = os.environ.get("MAXSAVE_RELAY_TOKEN", "")
    if len(token) < 32 or "\r" in token or "\n" in token:
        parser.error("set MAXSAVE_RELAY_TOKEN securely in the environment")
    import websocket
    args.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    store = BlockStore(args.data_dir / "blocks.sqlite3", genesis=DISCOVERY_GENESIS)
    while True:
        ws = None
        try:
            ws = websocket.create_connection(args.url, timeout=5,
                header=["Authorization: Bearer " + token, "User-Agent: MAXSAVE-Node/1.0"], redirect_limit=0)
            ws.settimeout(1)
            print("Discovery relay connected", flush=True)
            next_request = 0
            previous_tip = None
            while True:
                if time.monotonic() >= next_request:
                    peer = store.restore_cached()
                    tip, messages = announcements(peer, previous_tip)
                    for message in messages:
                        ws.send(message)
                    if messages:
                        print("Published %d block(s), tip %s" % (len(messages), tip), flush=True)
                    previous_tip = tip
                    ws.send(request(peer))
                    next_request = time.monotonic() + 10
                try:
                    raw = ws.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                if not raw:
                    break
                try:
                    for response in handle(store, raw):
                        ws.send(response)
                except (ValueError, OSError, sqlite3.Error, binascii.Error):
                    # Invalid or contended blocks are retried through the next locator.
                    continue
        except (OSError, websocket.WebSocketException, sqlite3.Error):
            print("Discovery relay disconnected; retrying", flush=True)
        except KeyboardInterrupt:
            return
        finally:
            if ws is not None:
                ws.close()
        time.sleep(5)


if __name__ == "__main__":
    main()
