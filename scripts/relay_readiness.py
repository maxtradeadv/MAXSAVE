"""Read-only MSV relay delivery and announcement observations."""
import argparse
import base64
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from time import monotonic, sleep
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "engine-v2")]
from online_node import GENESIS
from peer_discovery import public_peer_url
from peer_v2 import PeerClient
from pow_header_candidate import FORMAT, ResearchHeader

NETWORK = GENESIS.hex()
LOCAL = "http://127.0.0.1:18449/api/v2/"


def endpoint(value):
    url = public_peer_url(value)
    if urlsplit(url).path not in ("/api/v2/", "/backup/api/v2/"):
        raise ValueError("invalid API path")
    return url


def read(client, url, route):
    try:
        data = client.request(url, route)
        if data.get("genesis") != NETWORK:
            return None, "wrong_network"
        return data, "ok"
    except TimeoutError:
        return None, "timeout"
    except (OSError, ValueError, RecursionError, RuntimeError):
        return None, "unavailable"


def status(client, url):
    data, reason = read(client, url, "status")
    if data is None:
        return None, reason
    return check_status(data)


def check_status(data):
    if not isinstance(data, dict) or data.get("genesis") != NETWORK:
        return None, "wrong_network"
    if (data.get("database_ok") is not True or data.get("emission_version") != 4
            or data.get("branch_locator") is not True):
        return None, "incompatible"
    height, tip = data.get("local_height"), data.get("local_tip")
    if (type(height) is not int or not 0 <= height < 2**63 or not isinstance(tip, str)
            or not re.fullmatch("[0-9a-f]{64}", tip)):
        return None, "invalid_tip"
    if not height or tip == NETWORK:
        return None, "starting"
    return (height, tip), "ok"


def listing(client, url, target):
    data, reason = read(client, url, "peers")
    if data is None:
        return reason
    peers = data.get("peers")
    if not isinstance(peers, list) or len(peers) > 32:
        return "invalid_list"
    try:
        urls = {endpoint(peer) for peer in peers}
    except ValueError:
        return "invalid_list"
    return "listed" if target in urls else "not_listed"


def sample(client, target, tip):
    started = monotonic()
    row, reason = read(client, target, "block?id=" + tip)
    elapsed = round((monotonic() - started) * 1000)
    if row is None:
        return reason, 0, elapsed
    try:
        raw = base64.b64decode(row["data"], validate=True)
        header = ResearchHeader.decode(raw[:FORMAT.size])
        payload = raw[FORMAT.size:]
        if (row["id"] == tip == header.block_id.hex() and payload
                and header.payload_hash == sha256(payload).digest()):
            return "ok", len(raw), elapsed
    except (KeyError, ValueError, TypeError):
        pass
    return "invalid_block", 0, elapsed


def inspect(target, witnesses=(), minimum=1):
    target = endpoint(target)
    urls = [endpoint(url) for url in witnesses]
    hosts = {urlsplit(url).hostname for url in [target] + urls}
    if len(urls) > 3 or len(hosts) != len(urls) + 1 or minimum < 1:
        raise ValueError("use up to three distinct witness hosts and a positive height")
    client = PeerClient([target] + urls, GENESIS, timeout=5, public_only=True)
    head, reason = status(client, target)
    result = dict(status=reason, delivery="not_checked", witnesses=[], result="unavailable")
    if not head:
        return result
    height, tip = head
    delivery, size, elapsed = sample(client, target, tip)
    result.update(height=height, tip=tip, delivery=delivery, block_bytes=size, block_ms=elapsed)
    if delivery != "ok":
        return result
    for url in urls:
        ref, state = status(client, url)
        result["witnesses"].append(dict(status=state, height=ref[0] if ref else None,
                                        same_tip=ref == head if ref else None,
                                        announcement=listing(client, url, target)))
    checks = result["witnesses"]
    if height < minimum:
        result["result"] = "below_minimum"
    elif any(r["same_tip"] is False for r in checks):
        result["result"] = "tip_differs"
    elif checks and all(r["same_tip"] and r["announcement"] == "listed" for r in checks):
        result["result"] = "listed_and_aligned"
    else:
        result["result"] = "serving_only"
    return result


def startup(target, proxy=False):
    """Bounded launcher observation. Never block the daemon or claim external reachability."""
    local = PeerClient([LOCAL], GENESIS, timeout=3)
    for delay in (10, 20, 40, 80, 150):
        sleep(delay)
        head, state = status(local, LOCAL)
        if head and (proxy or listing(local, LOCAL, target) == "listed"):
            result = inspect(target)
            result["matches_local"] = (result.get("height"), result.get("tip")) == head
            print("Relay self-check ·", json.dumps(result), flush=True)
            if result["delivery"] == "ok" and result["matches_local"]:
                return
        else:
            print("Relay local ·", state if not head else "awaiting_publication", flush=True)
    print("Relay self-check incomplete. Repeat from a second network.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", type=endpoint)
    parser.add_argument("--witness", type=endpoint, action="append", default=[])
    parser.add_argument("--min-height", type=int, default=1)
    args = parser.parse_args()
    try:
        result = inspect(args.url, args.witness, args.min_height)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result))
    return 0 if result["result"] in ({"listed_and_aligned"} if args.witness else {"serving_only"}) else 1


if __name__ == "__main__":
    sys.exit(main())
