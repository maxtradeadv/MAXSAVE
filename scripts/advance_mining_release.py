"""Prepare ONE 60-height release candidate. No remote ledger or automatic pin changes."""
import base64
import hashlib
import json
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "engine-v2")]
from online_node import GENESIS, URL
from peer_v2 import MAX_PAGE, PUBLIC_BACKUP_URL, PeerClient
from pow_header_candidate import ResearchHeader
from release_checkpoint import read_release
from rolling_state import INTERVAL

LIMIT = 4 * 1024 * 1024


def height(snapshot):
    heights = {snapshot["genesis"]: 0}
    for ident, parent, *_ in snapshot["entries"]:
        heights[ident] = heights[parent] + 1
    return heights[snapshot["tip"]]


def suffix(fetch, sequence, boundary, parent, count):
    """Recheck the old cursor and consume only contiguous direct descendants."""
    after = sequence - 1
    frames = []
    while len(frames) < count:
        rows = fetch("blocks?after=" + str(after))["blocks"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_PAGE:
            raise ValueError("checkpoint not ready or invalid page")
        for row in rows:
            after += 1
            if type(row["seq"]) is not int or row["seq"] != after:
                raise ValueError("noncontiguous cursor")
            data = row["data"]
            if not isinstance(data, str) or len(data) > 87600:
                raise ValueError("invalid frame")
            raw = base64.b64decode(data, validate=True)
            header = ResearchHeader.decode(raw[:120])
            if (len(raw) > 65656 or row["id"] != header.block_id.hex()
                    or header.payload_hash != hashlib.sha256(raw[120:]).digest()):
                raise ValueError("frame identity mismatch")
            if after == sequence:
                if data != boundary:
                    raise ValueError("relay boundary changed")
                continue
            if header.parent.hex() != parent:
                raise ValueError("fork or reordered relay requires manual review")
            frames.append(data)
            parent = row["id"]
            if len(frames) == count:
                break
    return frames, parent


def advance(snapshot, request, rebuild, verify):
    cursor = snapshot["cursor"]
    order = snapshot["backupOrder"]
    old = snapshot["frames"]
    start = height(snapshot)
    count = INTERVAL - start % INTERVAL
    if cursor + count > 4096:
        raise ValueError("Coin capacity exceeded, review archive ordering")
    frames, tip = suffix(lambda path: request(URL, path), cursor,
                         old[cursor-1], snapshot["tip"], count)
    backup = suffix(lambda path: request(PUBLIC_BACKUP_URL, path), len(order),
                    old[order[-1]], snapshot["tip"], count)
    if (frames, tip) != backup:
        raise ValueError("relay suffixes disagree")
    # Keep backup-only side branches after the contiguous Coin prefix.
    indexes = [i if i < cursor else i + count for i in order]
    indexes.extend(range(cursor, cursor + count))
    combined = old[:cursor] + frames + old[cursor:]
    if sum(map(len, combined)) > LIMIT:
        raise ValueError("frames exceed release limit")
    result = rebuild(combined, verify, cursor + count, indexes)
    if len(result) > LIMIT:
        raise ValueError("candidate exceeds release limit")
    candidate = json.loads(result)
    if candidate["tip"] != tip or height(candidate) != start + count:
        raise ValueError("unexpected verified checkpoint")
    return result


def main():
    import argparse
    from contextlib import ExitStack
    from randomx_native_session import NativeSession

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", required=True)
    parser.add_argument("--secure-jit", action="store_true")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    snapshot = read_release(GENESIS)
    if not snapshot or args.output.exists():
        parser.error("need a valid pinned release and unused output path")
    client = PeerClient((URL, PUBLIC_BACKUP_URL), GENESIS, timeout=20)
    rebuild = runpy.run_path(str(ROOT / "scripts/build-mining-checkpoint.py"))["build"]
    with ExitStack() as resources:
        session = None

        def verify(key, raw):
            nonlocal session
            if session is None or session.key != key:
                resources.close()
                session = NativeSession(args.native, key, secure_jit=args.secure_jit)
                resources.callback(session.close)
            return session(key, raw)

        result = advance(snapshot, client.request, rebuild, verify)
    data = json.loads(result)
    with args.output.open("xb") as output:
        output.write(result)
    print("height", height(data), "tip", data["tip"], "Coin", data["cursor"],
          "backup", len(data["backupOrder"]), "SHA256", hashlib.sha256(result).hexdigest())


if __name__ == "__main__":
    main()
